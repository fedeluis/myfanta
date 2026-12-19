"""Dialogs to browse and edit the JSON configuration files."""

import json
from collections.abc import Callable
from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..constants import CONFIG_DIR
from ..paths import ApplicationPaths
from ..settings import list_config_files, read_config_object, write_config_object


def parse_config_value(text: str) -> object:
    """Interpret the text as a JSON value, falling back to a plain string."""
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


def format_config_value(value: object) -> str:
    """Render a JSON value for editing; strings are shown without quotes."""
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False)


class ConfigFilesDialog(QDialog):
    """List the available configuration files and open the editor for one."""

    def __init__(
        self,
        config_dir: Path = CONFIG_DIR,
        parent: QWidget | None = None,
        paths: ApplicationPaths | None = None,
    ) -> None:
        super().__init__(parent)
        self._config_dir = config_dir
        self._paths = (
            paths if paths is not None else ApplicationPaths(config_dir=config_dir)
        )
        self.setWindowTitle("Configurazione")
        self.setMinimumWidth(360)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Seleziona il file da modificare:"))

        config_files = list_config_files(config_dir)
        if not config_files:
            empty_label = QLabel("Nessun file di configurazione trovato.")
            empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(empty_label)

        for path in config_files:
            label = path.stem.replace("_", " ")
            button = QPushButton(label[:1].upper() + label[1:])
            button.setMinimumHeight(36)
            button.clicked.connect(self._editor_opener(path))
            layout.addWidget(button)

        layout.addStretch()

        separator = QFrame()
        separator.setFrameShape(QFrame.Shape.HLine)
        separator.setFrameShadow(QFrame.Shadow.Sunken)
        layout.addWidget(separator)

        reset_button = QPushButton("Ripristina asta")
        reset_button.setMinimumHeight(36)
        reset_button.clicked.connect(self.reset_auction)
        layout.addWidget(reset_button)

    def _editor_opener(self, path: Path) -> Callable[[], None]:
        def open_editor() -> None:
            self.open_editor(path)

        return open_editor

    def open_editor(self, path: Path) -> None:
        try:
            dialog = ConfigFileEditorDialog(path, self)
        except (OSError, ValueError) as error:
            QMessageBox.critical(
                self,
                "Errore",
                f"Impossibile aprire il file di configurazione:\n{error}",
            )
            return
        dialog.exec()

    def reset_auction(self) -> None:
        answer = QMessageBox.question(
            self,
            "Ripristina asta",
            "Vuoi davvero ripristinare l'asta?\n"
            "I file giocatori_acquistati.csv e giocatori_chiamati.csv "
            "verranno eliminati.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            self._paths.purchased_players.unlink(missing_ok=True)
            self._paths.called_players.unlink(missing_ok=True)
        except OSError as error:
            QMessageBox.critical(
                self,
                "Errore",
                f"Impossibile ripristinare i dati dell'asta:\n{error}",
            )
            return
        QMessageBox.information(
            self,
            "Ripristina asta",
            "Asta ripristinata. I file dei giocatori acquistati e chiamati "
            "sono stati eliminati.",
        )


class ConfigFileEditorDialog(QDialog):
    """Edit the key-value pairs of a single JSON configuration file."""

    def __init__(self, path: Path, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._path = path
        self._data = read_config_object(path)

        self.setWindowTitle(f"Configurazione - {path.name}")
        self.resize(520, 420)
        self.setMinimumSize(380, 260)

        layout = QVBoxLayout(self)
        hint = QLabel(
            "Modifica i valori o aggiungi nuove coppie chiave-valore. "
            "I numeri vengono salvati come numeri, gli altri contenuti "
            "come testo."
        )
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self.table = QTableWidget()
        self.table.setColumnCount(2)
        self.table.setHorizontalHeaderLabels(["Chiave", "Valore"])
        self.table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )
        self.table.verticalHeader().setVisible(False)
        for key, value in self._data.items():
            self._append_row(key, format_config_value(value))
        layout.addWidget(self.table)

        add_button = QPushButton("Aggiungi coppia")
        add_button.clicked.connect(self.add_row)
        layout.addWidget(add_button, alignment=Qt.AlignmentFlag.AlignLeft)

        buttons_layout = QHBoxLayout()
        buttons_layout.addStretch()
        cancel_button = QPushButton("Annulla")
        cancel_button.clicked.connect(self.reject)
        buttons_layout.addWidget(cancel_button)
        save_button = QPushButton("Salva")
        save_button.setDefault(True)
        save_button.clicked.connect(self.save)
        buttons_layout.addWidget(save_button)
        layout.addLayout(buttons_layout)

    def _append_row(self, key: str = "", value: str = "") -> None:
        row = self.table.rowCount()
        self.table.insertRow(row)
        self.table.setItem(row, 0, QTableWidgetItem(key))
        self.table.setItem(row, 1, QTableWidgetItem(value))

    def add_row(self) -> None:
        self._append_row()
        new_row = self.table.rowCount() - 1
        self.table.scrollToItem(self.table.item(new_row, 0))
        self.table.editItem(self.table.item(new_row, 0))

    def _cell_text(self, row: int, column: int) -> str:
        item = self.table.item(row, column)
        return "" if item is None else item.text().strip()

    def collect_data(self) -> dict[str, object]:
        """Validate the table content and return it as a JSON object."""
        data: dict[str, object] = {}
        errors: list[str] = []
        for row in range(self.table.rowCount()):
            key = self._cell_text(row, 0)
            raw_value = self._cell_text(row, 1)
            if not key and not raw_value:
                continue
            if not key:
                errors.append(f"Riga {row + 1}: la chiave è vuota.")
                continue
            if key in data:
                errors.append(f"Riga {row + 1}: chiave '{key}' duplicata.")
                continue
            data[key] = parse_config_value(raw_value)
        if errors:
            raise ValueError("\n".join(errors))
        return data

    def save(self) -> None:
        try:
            data = self.collect_data()
        except ValueError as error:
            QMessageBox.warning(self, "Dati non validi", str(error))
            return
        try:
            write_config_object(self._path, data)
        except (OSError, ValueError) as error:
            QMessageBox.critical(
                self,
                "Errore",
                f"Impossibile salvare il file di configurazione:\n{error}",
            )
            return
        self._data = data
        self.accept()
