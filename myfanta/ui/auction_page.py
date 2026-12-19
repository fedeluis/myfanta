"""Auction overview and navigation to the auction dialog."""

from collections.abc import Callable
from pathlib import Path

import pandas as pd
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..constants import (
    PURCHASED_ROW_BACKGROUND,
    PURCHASED_ROW_FOREGROUND,
)
from ..data.storage import read_called_players, read_player_list
from ..data.studio import read_studio_csv
from ..formatting import format_credits
from ..paths import ApplicationPaths
from ..settings import FasciaScale, read_league_budget
from .auction import AuctionCsvDialog
from .auction_management import AuctionManagementDialog


class AuctionPage(QWidget):
    home_requested = pyqtSignal()
    opened = pyqtSignal()

    def __init__(
        self,
        paths: ApplicationPaths,
        composition: dict[str, int],
        fascia_scale: FasciaScale,
    ) -> None:
        super().__init__()
        self.paths = paths
        self.composition = composition
        self.fascia_scale = fascia_scale
        self.auction_column_headers: dict[str, QLabel] = {}
        self.auction_spending_labels: dict[str, QLabel] = {}
        self.auction_slot_layouts: dict[str, QVBoxLayout] = {}
        self._create_auction_page()

    def _create_auction_page(self) -> None:
        layout = QVBoxLayout(self)

        title_layout = QHBoxLayout()
        label = QLabel("Modalità asta")
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setStyleSheet("font-size: 28px; font-weight: 600;")
        title_layout.addWidget(label, stretch=1)
        home_button = QPushButton("Torna alla home")
        home_button.clicked.connect(self.home_requested.emit)
        title_layout.addWidget(home_button)
        layout.addLayout(title_layout)

        self.auction_total_spent_label = QLabel("Crediti spesi totali: 0")
        self.auction_total_spent_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.auction_total_spent_label.setStyleSheet(
            "font-size: 16px; font-weight: 600;"
        )
        spending_layout = QHBoxLayout()
        spending_layout.addWidget(QLabel(), stretch=1)
        spending_layout.addWidget(self.auction_total_spent_label)
        management_area = QHBoxLayout()
        management_area.addStretch()
        self.management_button = QPushButton("Gestione asta")
        self.management_button.clicked.connect(self.open_auction_management)
        management_area.addWidget(self.management_button)
        spending_layout.addLayout(management_area, stretch=1)
        layout.addLayout(spending_layout)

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

            spending_label = QLabel("Spesa: 0 crediti\nBudget utilizzato: 0.0%")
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

    def start_auction(self) -> None:
        try:
            roster = read_player_list(
                self.paths.purchased_players, set(self.composition)
            )
            read_called_players(self.paths.called_players, set(self.composition))
            budget = read_league_budget(self.paths.league_rules)
        except (OSError, ValueError, pd.errors.ParserError) as error:
            QMessageBox.critical(
                self,
                "Errore",
                f"Impossibile caricare i dati dell'asta:\n{error}",
            )
            return

        self.refresh_auction_page(roster, budget)
        self.opened.emit()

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

    def open_auction_management(self) -> None:
        try:
            roles = set(self.composition)
            roster = read_player_list(self.paths.purchased_players, roles)
            called = read_called_players(self.paths.called_players, roles)
            budget = read_league_budget(self.paths.league_rules)
        except (OSError, ValueError, pd.errors.ParserError) as error:
            QMessageBox.critical(
                self, "Errore", f"Impossibile caricare i dati dell'asta:\n{error}"
            )
            return

        dialog = AuctionManagementDialog(
            roster,
            called,
            self.paths.purchased_players,
            self.paths.called_players,
            self,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.refresh_auction_page(dialog.roster, budget)

    def open_auction_csv(self, role: str) -> None:
        file_pattern = f"MyFanta_{role}_*.csv"
        while True:
            csv_name, _ = QFileDialog.getOpenFileName(
                self,
                f"Seleziona il CSV per {role}",
                str(self.paths.data_dir),
                f"CSV {role} ({file_pattern})",
            )
            if not csv_name:
                return

            csv_path = Path(csv_name)
            try:
                if csv_path.suffix.lower() != ".csv" or not csv_path.name.startswith(
                    f"MyFanta_{role}_"
                ):
                    raise ValueError(
                        f"Seleziona un CSV di studio del ruolo {role} ({file_pattern})."
                    )
                frame = read_studio_csv(csv_path, self.fascia_scale)
                budget = read_league_budget(self.paths.league_rules)
                roster = read_player_list(
                    self.paths.purchased_players, set(self.composition)
                )
                called = read_called_players(
                    self.paths.called_players, set(self.composition)
                )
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
                roster_path=self.paths.purchased_players,
                budget=budget,
                on_saved=lambda updated_roster: self.refresh_auction_page(
                    updated_roster, budget
                ),
                fascia_scale=self.fascia_scale,
                parent=self,
                called=called,
                called_path=self.paths.called_players,
            )
            dialog.exec()
            return
