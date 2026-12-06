"""Studio page for importing and editing player data."""

import zipfile
from pathlib import Path

import pandas as pd
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from ..constants import (
    MAX_MAXIMO_PERCENT,
    STUDIO_COLUMNS,
)
from ..data.studio import create_studio_csvs, read_studio_csv, save_studio_csv
from ..paths import ApplicationPaths
from ..settings import (
    FasciaScale,
    read_league_budget,
)
from .delegates import FasciaDelegate, LimitValidator, NumericDelegate
from .models import StudioTableModel


class StudioPage(QWidget):
    home_requested = pyqtSignal()
    opened = pyqtSignal()

    def __init__(self, paths: ApplicationPaths, fascia_scale: FasciaScale) -> None:
        super().__init__()
        self.paths = paths
        self.fascia_scale = fascia_scale
        self.current_csv: Path | None = None
        self.table_model: StudioTableModel | None = None
        self.save_close_ready = False
        self._create_studio_page()

    def _create_studio_page(self) -> None:
        layout = QVBoxLayout(self)

        self.csv_title = QLabel()
        self.csv_title.setStyleSheet("font-size: 18px; font-weight: 600;")
        title_layout = QHBoxLayout()
        title_layout.addWidget(self.csv_title, stretch=1)
        title_layout.addWidget(QLabel("Cerca per nome:"))
        self.studio_search_input = QLineEdit()
        self.studio_search_input.setPlaceholderText("Inserisci il nome del giocatore")
        self.studio_search_input.setClearButtonEnabled(True)
        self.studio_search_input.textChanged.connect(self.filter_studio_rows)
        title_layout.addWidget(self.studio_search_input, stretch=1)
        layout.addLayout(title_layout)

        bulk_edit_layout = QHBoxLayout()
        bulk_edit_layout.addWidget(QLabel("Fascia:"))
        self.bulk_fascia_combo = QComboBox()
        for value, label in self.fascia_scale.labels.items():
            self.bulk_fascia_combo.addItem(label, value)
        bulk_edit_layout.addWidget(self.bulk_fascia_combo)
        apply_fascia_button = QPushButton("Applica alle selezionate")
        apply_fascia_button.clicked.connect(self.apply_selected_fascia)
        bulk_edit_layout.addWidget(apply_fascia_button)

        bulk_edit_layout.addSpacing(16)
        self.limit_mode_combo = QComboBox()
        self.limit_mode_combo.addItem("Perc. massima", False)
        self.limit_mode_combo.addItem("Val. massimo", True)
        self.limit_mode_combo.currentIndexChanged.connect(self.update_limit_mode)
        bulk_edit_layout.addWidget(self.limit_mode_combo)
        self.bulk_massimo_input = QLineEdit()
        self.bulk_massimo_input.setPlaceholderText("Inserisci percentuale")
        self.bulk_massimo_input.setValidator(
            LimitValidator(False, MAX_MAXIMO_PERCENT, self.bulk_massimo_input)
        )
        bulk_edit_layout.addWidget(self.bulk_massimo_input)
        apply_massimo_button = QPushButton("Applica alle selezionate")
        apply_massimo_button.clicked.connect(self.apply_selected_massimo)
        bulk_edit_layout.addWidget(apply_massimo_button)
        bulk_edit_layout.addStretch()
        layout.addLayout(bulk_edit_layout)

        self.table = QTableView()
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setWordWrap(False)
        layout.addWidget(self.table)

        self.save_button = QPushButton("Salva")
        self.save_button.setMinimumHeight(42)
        self.save_button.clicked.connect(self.save_or_close)
        self.save_open_other_button = QPushButton("Salva e apri altro")
        self.save_open_other_button.setMinimumHeight(42)
        self.save_open_other_button.clicked.connect(self.save_and_open_other)
        self.save_open_other_button.hide()
        save_layout = QHBoxLayout()
        save_layout.addStretch()
        save_layout.addWidget(self.save_button)
        save_layout.addWidget(self.save_open_other_button)
        layout.addLayout(save_layout)

    def start_studio(self) -> None:
        file_name, _ = QFileDialog.getOpenFileName(
            self,
            "Seleziona il file Excel o CSV",
            str(Path.home()),
            "File Excel e CSV (*.xlsx *.xlsm *.csv)",
        )
        if not file_name:
            return

        path = Path(file_name)
        if path.suffix.lower() == ".csv":
            self.select_csv(path.parent, path)
            return
        if path.suffix.lower() not in {".xlsx", ".xlsm"}:
            QMessageBox.critical(
                self, "Errore", "Seleziona un file Excel o CSV valido."
            )
            return

        try:
            budget = read_league_budget(self.paths.league_rules)
            output_paths = create_studio_csvs(path, self.fascia_scale, budget)
        except (
            OSError,
            ValueError,
            KeyError,
            ImportError,
            zipfile.BadZipFile,
        ) as error:
            QMessageBox.critical(
                self, "Errore", f"Impossibile generare i CSV Studio:\n{error}"
            )
            return

        self.select_csv(output_paths[0].parent)

    def select_csv(self, directory: Path, initial_path: Path | None = None) -> None:
        while True:
            if initial_path is None:
                csv_name, _ = QFileDialog.getOpenFileName(
                    self,
                    "Seleziona il file CSV da aprire",
                    str(directory),
                    "File MyFanta (MyFanta_*.csv)",
                )
                if not csv_name:
                    self.home_requested.emit()
                    return
                csv_path = Path(csv_name)
            else:
                csv_path = initial_path
                initial_path = None
            try:
                frame = read_studio_csv(csv_path, self.fascia_scale)
                budget = read_league_budget(self.paths.league_rules)
            except (OSError, ValueError, pd.errors.ParserError) as error:
                QMessageBox.critical(
                    self, "Errore", f"Impossibile aprire il file CSV:\n{error}"
                )
                directory = csv_path.parent
                continue

            self.show_studio_csv(csv_path, frame, budget)
            return

    def show_studio_csv(
        self, csv_path: Path, frame: pd.DataFrame, budget: float | None = None
    ) -> None:
        if budget is None:
            budget = read_league_budget(self.paths.league_rules)
        self.current_csv = csv_path
        self.table_model = StudioTableModel(
            frame, self.fascia_scale, self.table, budget
        )
        self.table_model.edited.connect(self.mark_unsaved)
        self.table.setModel(self.table_model)
        fascia_column = STUDIO_COLUMNS.index("Fascia")
        self.table.setItemDelegateForColumn(
            fascia_column, FasciaDelegate(self.fascia_scale, self.table)
        )
        self.update_limit_mode()
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(
            STUDIO_COLUMNS.index("Appunti"), QHeaderView.ResizeMode.Stretch
        )
        self.csv_title.setText(csv_path.name)
        self.studio_search_input.clear()
        self.filter_studio_rows(self.studio_search_input.text())
        self.save_close_ready = False
        self.save_button.setText("Salva")
        self.save_open_other_button.hide()
        self.opened.emit()

    def filter_studio_rows(self, text: str) -> None:
        if self.table_model is None:
            return

        selection_model = self.table.selectionModel()
        if selection_model is not None:
            selection_model.clearSelection()

        query = text.strip().casefold()
        name_column = STUDIO_COLUMNS.index("Nome")
        for row in range(self.table_model.rowCount()):
            name_index = self.table_model.index(row, name_column)
            value = self.table_model.data(name_index, Qt.ItemDataRole.DisplayRole)
            name = "" if value is None else str(value).casefold()
            self.table.setRowHidden(row, query not in name)

    def _apply_studio_value_to_selected_rows(self, column: str, value: object) -> None:
        if self.table_model is None:
            QMessageBox.information(self, "Studio", "Apri prima un CSV di Studio.")
            return

        selection_model = self.table.selectionModel()
        selected_rows = (
            []
            if selection_model is None
            else sorted({index.row() for index in selection_model.selectedRows()})
        )
        if not selected_rows:
            QMessageBox.information(
                self,
                "Nessuna riga selezionata",
                "Seleziona una o più righe da modificare.",
            )
            return

        if not self.table_model.apply_value_to_rows(selected_rows, column, value):
            label = (
                self.limit_mode_combo.currentText() if column == "Massimo" else column
            )
            QMessageBox.critical(
                self,
                "Errore",
                f"Impossibile applicare {label} alle righe selezionate.",
            )

    def apply_selected_fascia(self) -> None:
        value = self.bulk_fascia_combo.currentData()
        if value is not None:
            self._apply_studio_value_to_selected_rows("Fascia", value)

    def apply_selected_massimo(self) -> None:
        valid = self.bulk_massimo_input.hasAcceptableInput()
        value = self.bulk_massimo_input.text().replace(",", ".")
        self.bulk_massimo_input.clear()
        if not valid:
            QMessageBox.information(self, "Studio", "Inserisci un valore valido.")
            return
        self._apply_studio_value_to_selected_rows("Massimo", value)

    def update_limit_mode(self, *_: object) -> None:
        credits = bool(self.limit_mode_combo.currentData())
        self.bulk_massimo_input.clear()
        self.bulk_massimo_input.setPlaceholderText(
            "Inserisci crediti" if credits else "Inserisci percentuale"
        )
        budget = self.table_model.budget if self.table_model is not None else 0
        maximum = budget if credits else MAX_MAXIMO_PERCENT
        self.bulk_massimo_input.setValidator(
            LimitValidator(credits, maximum, self.bulk_massimo_input)
        )
        if self.table_model is not None:
            self.table_model.set_credit_mode(credits)
            self.table.setItemDelegateForColumn(
                STUDIO_COLUMNS.index("Massimo"),
                NumericDelegate(credits, maximum, self.table),
            )

    def mark_unsaved(self, *_: object) -> None:
        if self.save_close_ready:
            self.save_close_ready = False
            self.save_button.setText("Salva")
            self.save_open_other_button.hide()

    def save_or_close(self) -> None:
        close = self.save_close_ready
        if not self._save_studio():
            return
        if close:
            self._close_studio()
            self.home_requested.emit()
            return

        self.save_close_ready = True
        self.save_button.setText("Salva e chiudi")
        self.save_open_other_button.show()

    def save_and_open_other(self) -> None:
        if self.current_csv is None or not self._save_studio():
            return
        directory = self.current_csv.parent
        self._close_studio()
        self.select_csv(directory)

    def _close_studio(self) -> None:
        self.current_csv = None
        self.table.setModel(None)
        self.table_model = None
        self.save_close_ready = False
        self.save_button.setText("Salva")
        self.save_open_other_button.hide()

    def _save_studio(self) -> bool:
        if self.current_csv is None or self.table_model is None:
            return False

        try:
            budget = read_league_budget(self.paths.league_rules)
            frame = save_studio_csv(
                self.current_csv,
                self.table_model.to_dataframe(),
                budget,
                self.table_model.credit_mode,
            )
        except (OSError, ValueError) as error:
            QMessageBox.critical(
                self, "Errore", f"Impossibile salvare il file CSV:\n{error}"
            )
            return False

        self.table_model.replace_frame(frame)
        self.table_model.budget = budget
        self.update_limit_mode()
        self.filter_studio_rows(self.studio_search_input.text())
        return True
