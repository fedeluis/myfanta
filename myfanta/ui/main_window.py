"""Main window with home, studio and auction pages."""

import zipfile
from collections.abc import Callable
from pathlib import Path

import pandas as pd
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from ..constants import (
    CONFIG_DIR,
    CSV_COLUMNS,
    DATA_DIR,
    MAX_MAXIMO_PERCENT,
    MIN_MAXIMO_PERCENT,
    PLAYER_LIST_PATH,
    PURCHASED_ROW_BACKGROUND,
    PURCHASED_ROW_FOREGROUND,
)
from ..data.storage import read_player_list, write_dataframe_csv
from ..data.studio import create_studio_csvs, read_studio_csv, sort_studio_frame
from ..formatting import format_credits
from ..settings import read_fascia_scale, read_league_budget, read_team_composition
from .auction import AuctionCsvDialog
from .config_editor import ConfigFilesDialog
from .delegates import FasciaDelegate, NumericDelegate
from .models import StudioTableModel


class MyFantaWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("MyFanta")
        self.resize(1100, 700)
        self.setMinimumSize(760, 480)
        self.composition = read_team_composition()
        self.fascia_scale = read_fascia_scale()
        self.auction_column_headers: dict[str, QLabel] = {}
        self.auction_spending_labels: dict[str, QLabel] = {}
        self.auction_slot_layouts: dict[str, QVBoxLayout] = {}

        self.pages = QStackedWidget()
        self.setCentralWidget(self.pages)
        self.home_page = self._create_home_page()
        self.auction_page = self._create_auction_page()
        self.studio_page = self._create_studio_page()
        self.pages.addWidget(self.home_page)
        self.pages.addWidget(self.auction_page)
        self.pages.addWidget(self.studio_page)

        self.current_csv: Path | None = None
        self.table_model: StudioTableModel | None = None
        self.save_close_ready = False

    def _create_home_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(48, 48, 48, 48)
        layout.addStretch()

        title = QLabel("MyFanta")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet("font-size: 34px; font-weight: 700;")
        layout.addWidget(title)

        subtitle = QLabel("Scegli la modalità")
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(subtitle)

        self.studio_button = QPushButton("Studio")
        self.auction_button = QPushButton("Asta")
        self.config_button = QPushButton("Configurazione")
        for button in (self.studio_button, self.auction_button, self.config_button):
            button.setMinimumSize(220, 52)
            layout.addWidget(button, alignment=Qt.AlignmentFlag.AlignCenter)
        self.studio_button.clicked.connect(self.start_studio)
        self.auction_button.clicked.connect(self.start_auction)
        self.config_button.clicked.connect(self.open_config_editor)

        layout.addStretch()
        return page

    def open_config_editor(self) -> None:
        ConfigFilesDialog(CONFIG_DIR, self).exec()

    def _create_auction_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)

        title_layout = QHBoxLayout()
        label = QLabel("Modalità asta")
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setStyleSheet("font-size: 28px; font-weight: 600;")
        title_layout.addWidget(label, stretch=1)
        home_button = QPushButton("Torna alla home")
        home_button.clicked.connect(
            lambda: self.pages.setCurrentWidget(self.home_page)
        )
        title_layout.addWidget(home_button)
        layout.addLayout(title_layout)

        self.auction_total_spent_label = QLabel("Crediti spesi totali: 0")
        self.auction_total_spent_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.auction_total_spent_label.setStyleSheet(
            "font-size: 16px; font-weight: 600;"
        )
        layout.addWidget(self.auction_total_spent_label)

        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        columns_widget = QWidget()
        columns_layout = QHBoxLayout(columns_widget)
        columns_layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        def open_role_csv(current_role: str) -> Callable[[], None]:
            def open_csv() -> None:
                self.open_auction_csv(current_role)

            return open_csv

        for role, slots in self.composition.items():
            column = QFrame()
            column.setFrameShape(QFrame.Shape.StyledPanel)
            column.setMinimumWidth(220)
            column_layout = QVBoxLayout(column)

            role_header = QLabel(f"{role} (0/{slots})")
            role_header.setAlignment(Qt.AlignmentFlag.AlignCenter)
            role_header.setStyleSheet("font-size: 18px; font-weight: 600;")
            column_layout.addWidget(role_header)

            spending_label = QLabel(
                "Spesa: 0 crediti\nBudget utilizzato: 0.0%"
            )
            spending_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            spending_label.setWordWrap(True)
            column_layout.addWidget(spending_label)

            slot_layout = QVBoxLayout()
            slot_layout.setSpacing(6)
            column_layout.addLayout(slot_layout)
            column_layout.addStretch()

            open_button = QPushButton("Apri CSV")
            open_button.setMinimumHeight(40)
            open_button.clicked.connect(open_role_csv(role))
            column_layout.addWidget(open_button)
            columns_layout.addWidget(column)
            self.auction_column_headers[role] = role_header
            self.auction_spending_labels[role] = spending_label
            self.auction_slot_layouts[role] = slot_layout

        scroll_area.setWidget(columns_widget)
        layout.addWidget(scroll_area)
        return page

    def start_auction(self) -> None:
        try:
            roster = read_player_list(PLAYER_LIST_PATH, set(self.composition))
            budget = read_league_budget()
        except (OSError, ValueError, pd.errors.ParserError) as error:
            QMessageBox.critical(
                self,
                "Errore",
                f"Impossibile caricare i dati dell'asta:\n{error}",
            )
            return

        self.refresh_auction_page(roster, budget)
        self.pages.setCurrentWidget(self.auction_page)

    def refresh_auction_page(self, roster: pd.DataFrame, budget: float) -> None:
        total_spent = float(roster["Spesa"].sum())
        total_budget_percentage = total_spent / budget * 100
        self.auction_total_spent_label.setText(
            f"Crediti spesi totali: {format_credits(total_spent)} / "
            f"{format_credits(budget)} "
            f"({total_budget_percentage:.1f}% del budget)"
        )

        for role, slots in self.composition.items():
            role_players = roster.loc[roster["Ruolo"] == role]
            self.auction_column_headers[role].setText(
                f"{role} ({len(role_players)}/{slots})"
            )
            role_spent = float(role_players["Spesa"].sum())
            role_budget_percentage = role_spent / budget * 100
            self.auction_spending_labels[role].setText(
                f"Spesa: {format_credits(role_spent)} crediti\n"
                f"Budget utilizzato: {role_budget_percentage:.1f}%"
            )

            slot_layout = self.auction_slot_layouts[role]
            while slot_layout.count():
                item = slot_layout.takeAt(0)
                widget = item.widget()
                if widget is not None:
                    widget.deleteLater()

            for _, player in role_players.iterrows():
                player_label = QLabel(
                    f"{player['Nome']} — {format_credits(player['Spesa'])} crediti"
                )
                player_label.setMinimumHeight(34)
                player_label.setStyleSheet(
                    "padding: 5px; "
                    f"color: {PURCHASED_ROW_FOREGROUND}; "
                    f"background-color: {PURCHASED_ROW_BACKGROUND}; "
                    f"border: 1px solid {PURCHASED_ROW_BACKGROUND};"
                )
                slot_layout.addWidget(player_label)

            for _ in range(max(slots - len(role_players), 0)):
                empty_slot = QLabel("—")
                empty_slot.setMinimumHeight(34)
                empty_slot.setAlignment(Qt.AlignmentFlag.AlignCenter)
                empty_slot.setStyleSheet(
                    "padding: 5px; background-color: #f2f2f2; "
                    "border: 1px dashed #b8b8b8;"
                )
                slot_layout.addWidget(empty_slot)

    def open_auction_csv(self, role: str) -> None:
        file_pattern = f"MyFanta_{role}_*.csv"
        while True:
            csv_name, _ = QFileDialog.getOpenFileName(
                self,
                f"Seleziona il CSV per {role}",
                str(DATA_DIR),
                f"CSV {role} ({file_pattern})",
            )
            if not csv_name:
                return

            csv_path = Path(csv_name)
            try:
                if (
                    csv_path.suffix.lower() != ".csv"
                    or not csv_path.name.startswith(f"MyFanta_{role}_")
                ):
                    raise ValueError(
                        f"Seleziona un CSV di studio del ruolo {role} "
                        f"({file_pattern})."
                    )
                frame = read_studio_csv(csv_path, self.fascia_scale)
                budget = read_league_budget()
                roster = read_player_list(PLAYER_LIST_PATH, set(self.composition))
            except (
                OSError,
                ValueError,
                pd.errors.ParserError,
                pd.errors.EmptyDataError,
            ) as error:
                QMessageBox.critical(
                    self,
                    "Errore",
                    f"Impossibile aprire il CSV per l'asta:\n{error}",
                )
                continue

            self.refresh_auction_page(roster, budget)
            dialog = AuctionCsvDialog(
                role=role,
                max_slots=self.composition[role],
                csv_path=csv_path,
                frame=frame,
                roster=roster,
                roster_path=PLAYER_LIST_PATH,
                budget=budget,
                on_saved=lambda updated_roster: self.refresh_auction_page(
                    updated_roster, budget
                ),
                fascia_scale=self.fascia_scale,
                parent=self,
            )
            dialog.exec()

    def _create_studio_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)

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
        bulk_edit_layout.addWidget(QLabel("Massimo:"))
        self.bulk_massimo_spinbox = QDoubleSpinBox()
        self.bulk_massimo_spinbox.setRange(
            MIN_MAXIMO_PERCENT, MAX_MAXIMO_PERCENT
        )
        self.bulk_massimo_spinbox.setDecimals(2)
        self.bulk_massimo_spinbox.setKeyboardTracking(False)
        bulk_edit_layout.addWidget(self.bulk_massimo_spinbox)
        apply_massimo_button = QPushButton("Applica alle selezionate")
        apply_massimo_button.clicked.connect(self.apply_selected_massimo)
        bulk_edit_layout.addWidget(apply_massimo_button)
        bulk_edit_layout.addStretch()
        layout.addLayout(bulk_edit_layout)

        self.table = QTableView()
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection
        )
        self.table.setWordWrap(False)
        layout.addWidget(self.table)

        self.save_button = QPushButton("Salva")
        self.save_button.setMinimumHeight(42)
        self.save_button.clicked.connect(self.save_or_close)
        layout.addWidget(self.save_button, alignment=Qt.AlignmentFlag.AlignRight)
        return page

    def start_studio(self) -> None:
        excel_name, _ = QFileDialog.getOpenFileName(
            self,
            "Seleziona il file Excel",
            str(Path.home()),
            "File Excel (*.xlsx *.xlsm)",
        )
        if not excel_name:
            return

        try:
            output_paths = create_studio_csvs(Path(excel_name), self.fascia_scale)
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

    def select_csv(self, directory: Path) -> None:
        while True:
            csv_name, _ = QFileDialog.getOpenFileName(
                self,
                "Seleziona il file CSV da aprire",
                str(directory),
                "File MyFanta (MyFanta_*.csv)",
            )
            if not csv_name:
                self.pages.setCurrentWidget(self.home_page)
                return

            csv_path = Path(csv_name)
            try:
                frame = read_studio_csv(csv_path, self.fascia_scale)
            except (OSError, ValueError, pd.errors.ParserError) as error:
                QMessageBox.critical(
                    self, "Errore", f"Impossibile aprire il file CSV:\n{error}"
                )
                directory = csv_path.parent
                continue

            self.show_studio_csv(csv_path, frame)
            return

    def show_studio_csv(self, csv_path: Path, frame: pd.DataFrame) -> None:
        self.current_csv = csv_path
        self.table_model = StudioTableModel(frame, self.fascia_scale, self.table)
        self.table_model.dataChanged.connect(self.mark_unsaved)
        self.table.setModel(self.table_model)
        fascia_column = frame.columns.get_loc("Fascia")
        self.table.setItemDelegateForColumn(
            fascia_column, FasciaDelegate(self.fascia_scale, self.table)
        )
        self.table.setItemDelegateForColumn(
            frame.columns.get_loc("Massimo"),
            NumericDelegate(
                MAX_MAXIMO_PERCENT, self.table, minimum=MIN_MAXIMO_PERCENT
            ),
        )
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(
            frame.columns.get_loc("Appunti"), QHeaderView.ResizeMode.Stretch
        )
        self.csv_title.setText(csv_path.name)
        self.studio_search_input.clear()
        self.filter_studio_rows(self.studio_search_input.text())
        self.save_close_ready = False
        self.save_button.setText("Salva")
        self.pages.setCurrentWidget(self.studio_page)

    def filter_studio_rows(self, text: str) -> None:
        if self.table_model is None:
            return

        selection_model = self.table.selectionModel()
        if selection_model is not None:
            selection_model.clearSelection()

        query = text.strip().casefold()
        name_column = CSV_COLUMNS.index("Nome")
        for row in range(self.table_model.rowCount()):
            name_index = self.table_model.index(row, name_column)
            value = self.table_model.data(name_index, Qt.ItemDataRole.DisplayRole)
            name = "" if value is None else str(value).casefold()
            self.table.setRowHidden(row, query not in name)

    def _apply_studio_value_to_selected_rows(
        self, column: str, value: object
    ) -> None:
        if self.table_model is None:
            QMessageBox.information(
                self, "Studio", "Apri prima un CSV di Studio."
            )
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
            QMessageBox.critical(
                self,
                "Errore",
                f"Impossibile applicare {column} alle righe selezionate.",
            )

    def apply_selected_fascia(self) -> None:
        value = self.bulk_fascia_combo.currentData()
        if value is not None:
            self._apply_studio_value_to_selected_rows("Fascia", value)

    def apply_selected_massimo(self) -> None:
        self._apply_studio_value_to_selected_rows(
            "Massimo", self.bulk_massimo_spinbox.value()
        )

    def mark_unsaved(self, *_: object) -> None:
        if self.save_close_ready:
            self.save_close_ready = False
            self.save_button.setText("Salva")

    def save_or_close(self) -> None:
        if self.current_csv is None or self.table_model is None:
            return

        frame = sort_studio_frame(self.table_model.to_dataframe())
        try:
            write_dataframe_csv(frame, self.current_csv)
        except (OSError, ValueError) as error:
            QMessageBox.critical(self, "Errore", f"Impossibile salvare il file CSV:\n{error}")
            return

        self.table_model.replace_frame(frame)
        self.filter_studio_rows(self.studio_search_input.text())
        if self.save_close_ready:
            directory = self.current_csv.parent
            self.current_csv = None
            self.select_csv(directory)
            return

        self.save_close_ready = True
        self.save_button.setText("Salva e chiudi")
