"""Auction dialog: buy or delete players from a studio CSV."""

from collections.abc import Callable
from pathlib import Path

import pandas as pd
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QCloseEvent
from PyQt6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..constants import (
    CSV_COLUMNS,
    PURCHASED_ROW_BACKGROUND,
    PURCHASED_ROW_FOREGROUND,
    ROSTER_COLUMNS,
)
from ..data.storage import write_dataframe_csv
from ..formatting import format_credits
from ..settings import FasciaScale, read_fascia_scale


class AuctionCsvDialog(QDialog):
    def __init__(
        self,
        role: str,
        max_slots: int,
        csv_path: Path,
        frame: pd.DataFrame,
        roster: pd.DataFrame,
        roster_path: Path,
        budget: float,
        on_saved: Callable[[pd.DataFrame], None],
        fascia_scale: FasciaScale | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._role = role
        self._max_slots = max_slots
        self._csv_path = csv_path
        self._roster_path = roster_path
        self._budget = budget
        self._on_saved = on_saved
        self._fascia_scale = fascia_scale if fascia_scale is not None else read_fascia_scale()
        self._frame = frame.loc[:, CSV_COLUMNS].reset_index(drop=True)
        self._row_ids = list(range(len(self._frame)))
        self._row_positions = {
            row_id: position for position, row_id in enumerate(self._row_ids)
        }
        self._pending_purchases: dict[int, int] = {}
        self._roster = roster.copy()
        self._existing_player_keys = self._get_player_keys(self._roster)
        self._has_unsaved_changes = False
        self._saved_once = False

        self.setWindowTitle(f"Asta {role} - {csv_path.name}")
        self.resize(1250, 760)
        self.setMinimumSize(900, 520)

        layout = QVBoxLayout(self)
        search_layout = QHBoxLayout()
        search_layout.addWidget(QLabel("Cerca per nome:"))
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Inserisci il nome del giocatore")
        self.search_input.textChanged.connect(self.apply_filter)
        search_layout.addWidget(self.search_input, stretch=1)

        self.capacity_label = QLabel()
        self.role_spent_label = QLabel()
        self.budget_remaining_label = QLabel()
        summary_layout = QVBoxLayout()
        summary_layout.setSpacing(2)
        for summary_label in (
            self.capacity_label,
            self.role_spent_label,
            self.budget_remaining_label,
        ):
            summary_label.setAlignment(Qt.AlignmentFlag.AlignRight)
            summary_layout.addWidget(summary_label)
        search_layout.addLayout(summary_layout)
        layout.addLayout(search_layout)

        self.table = QTableWidget()
        self.table.setColumnCount(2 + len(CSV_COLUMNS))
        self.table.setHorizontalHeaderLabels(
            ["Acquisto", "Elimina", *CSV_COLUMNS]
        )
        self.table.setAlternatingRowColors(True)
        self.table.setWordWrap(False)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(
            2 + CSV_COLUMNS.index("Appunti"), QHeaderView.ResizeMode.Stretch
        )
        header_item = self.table.horizontalHeaderItem(
            2 + CSV_COLUMNS.index("Massimo")
        )
        if header_item is not None:
            header_item.setToolTip(
                "Massimo in crediti: percentuale × budget / 100."
            )
        self.table.setColumnWidth(0, 120)
        self.table.setColumnWidth(1, 80)
        layout.addWidget(self.table)

        self.save_button = QPushButton("Salva")
        self.save_button.setMinimumHeight(42)
        self.save_button.clicked.connect(self.save_or_close)
        layout.addWidget(self.save_button, alignment=Qt.AlignmentFlag.AlignRight)
        self._render_table()

    @staticmethod
    def _get_player_keys(roster: pd.DataFrame) -> set[tuple[str, str]]:
        roles = roster["Ruolo"].astype(str).str.strip().str.casefold()
        names = roster["Nome"].astype(str).str.strip().str.casefold()
        return set(zip(roles, names))

    @staticmethod
    def _player_key(role: str, name: str) -> tuple[str, str]:
        return role.strip().casefold(), name.strip().casefold()

    def _row_position(self, row_id: int) -> int:
        return self._row_positions[row_id]

    def _row_name(self, row_id: int) -> str:
        position = self._row_position(row_id)
        return str(self._frame.iloc[position]["Nome"]).strip()

    def _acquired_count(self) -> int:
        existing = int(self._roster["Ruolo"].eq(self._role).sum())
        return existing + len(self._pending_purchases)

    def _update_summary(self, acquired_count: int) -> None:
        role_spent = self._roster.loc[
            self._roster["Ruolo"].eq(self._role), "Spesa"
        ].sum()
        total_spent = self._roster["Spesa"].sum()
        remaining_budget = self._budget - float(total_spent)

        self.capacity_label.setText(
            f"Giocatori acquistati: {acquired_count}/{self._max_slots}"
        )
        self.role_spent_label.setText(
            f"Spesa {self._role}: {format_credits(role_spent)} crediti"
        )
        self.budget_remaining_label.setText(
            f"Budget residuo: {format_credits(remaining_budget)} crediti"
        )

    def _pending_player_keys(self) -> set[tuple[str, str]]:
        return {
            self._player_key(self._role, self._row_name(row_id))
            for row_id in self._pending_purchases
        }

    def _is_acquired(
        self, name: str, pending_keys: set[tuple[str, str]] | None = None
    ) -> bool:
        player_key = self._player_key(self._role, name)
        if player_key in self._existing_player_keys:
            return True
        if pending_keys is None:
            pending_keys = self._pending_player_keys()
        return player_key in pending_keys

    @staticmethod
    def _connect_row_action(
        button: QPushButton,
        callback: Callable[[int], None],
        row_id: int,
    ) -> None:
        def action() -> None:
            callback(row_id)

        button.clicked.connect(action)

    def _display_value(self, column: str, value: object) -> str:
        if pd.isna(value):
            return ""
        if column == "Fascia":
            return self._fascia_scale.labels[int(value)]
        if column == "Massimo":
            return format_credits(float(value) * self._budget / 100)
        return str(value)

    def _render_table(self) -> None:
        self.table.setRowCount(0)
        acquired_count = self._acquired_count()
        has_capacity = acquired_count < self._max_slots
        self._update_summary(acquired_count)
        pending_keys = self._pending_player_keys()

        for position, row_id in enumerate(self._row_ids):
            row = self._frame.iloc[position]
            name = str(row["Nome"]).strip()
            acquired = bool(name) and self._is_acquired(name, pending_keys)
            table_row = self.table.rowCount()
            self.table.insertRow(table_row)

            if acquired:
                button_label = "Acquistato"
            elif has_capacity:
                button_label = "Acquista"
            else:
                button_label = "Posti pieni"
            buy_button = QPushButton(button_label)
            buy_button.setEnabled(bool(name) and not acquired and has_capacity)
            if acquired:
                buy_button.setStyleSheet(
                    "QPushButton { "
                    f"background-color: {PURCHASED_ROW_BACKGROUND}; "
                    f"color: {PURCHASED_ROW_FOREGROUND}; "
                    "} "
                    "QPushButton:disabled { "
                    f"color: {PURCHASED_ROW_FOREGROUND}; "
                    "}"
                )
            elif not has_capacity:
                buy_button.setToolTip(
                    f"Raggiunto il massimo di {self._max_slots} giocatori "
                    f"per {self._role}."
                )
            self._connect_row_action(buy_button, self.confirm_purchase, row_id)
            self.table.setCellWidget(table_row, 0, buy_button)

            delete_button = QPushButton("Elimina")
            self._connect_row_action(delete_button, self.delete_row, row_id)
            self.table.setCellWidget(table_row, 1, delete_button)

            for column_index, column in enumerate(CSV_COLUMNS, start=2):
                item = QTableWidgetItem(self._display_value(column, row[column]))
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                if acquired:
                    item.setBackground(QColor(PURCHASED_ROW_BACKGROUND))
                    item.setForeground(QColor(PURCHASED_ROW_FOREGROUND))
                self.table.setItem(table_row, column_index, item)

        self.apply_filter(self.search_input.text())

    def apply_filter(self, text: str) -> None:
        query = text.strip().casefold()
        name_column = 2 + CSV_COLUMNS.index("Nome")
        for row in range(self.table.rowCount()):
            item = self.table.item(row, name_column)
            name = "" if item is None else item.text().casefold()
            self.table.setRowHidden(row, query not in name)

    def confirm_purchase(self, row_id: int) -> None:
        name = self._row_name(row_id)
        if not name or self._is_acquired(name):
            return
        if self._acquired_count() >= self._max_slots:
            QMessageBox.information(
                self,
                "Rosa completa",
                f"Non puoi acquistare altri giocatori per {self._role}: "
                f"hai raggiunto il limite di {self._max_slots}.",
            )
            self._render_table()
            return

        price, accepted = QInputDialog.getInt(
            self,
            "Conferma acquisto",
            f"Crediti spesi per acquistare {name}:",
            1,
            1,
            1_000_000_000,
        )
        if not accepted:
            return

        self._pending_purchases[row_id] = price
        self._mark_unsaved()
        self._render_table()

    def delete_row(self, row_id: int) -> None:
        position = self._row_position(row_id)
        self._frame = self._frame.drop(self._frame.index[position]).reset_index(
            drop=True
        )
        self._row_ids.pop(position)
        self._row_positions = {
            rid: pos for pos, rid in enumerate(self._row_ids)
        }
        self._pending_purchases.pop(row_id, None)
        self._mark_unsaved()
        self._render_table()

    def _mark_unsaved(self) -> None:
        self._has_unsaved_changes = True
        self.save_button.setText("Salva")

    def save_or_close(self) -> None:
        if self._saved_once and not self._has_unsaved_changes:
            self.accept()
            return

        purchases = []
        for position, row_id in enumerate(self._row_ids):
            price = self._pending_purchases.get(row_id)
            if price is not None:
                purchases.append(
                    {
                        "Ruolo": self._role,
                        "Nome": str(self._frame.iloc[position]["Nome"]).strip(),
                        "Spesa": price,
                    }
                )

        updated_roster = self._roster.copy()
        if purchases:
            updated_roster = pd.concat(
                [updated_roster, pd.DataFrame(purchases, columns=ROSTER_COLUMNS)],
                ignore_index=True,
            )

        try:
            write_dataframe_csv(updated_roster, self._roster_path)
            try:
                write_dataframe_csv(self._frame, self._csv_path)
            except (OSError, ValueError) as error:
                try:
                    write_dataframe_csv(self._roster, self._roster_path)
                except (OSError, ValueError) as rollback_error:
                    message = (
                        f"Impossibile salvare il file CSV dei giocatori:\n{error}\n\n"
                        "Inoltre non è stato possibile ripristinare la lista "
                        f"giocatori:\n{rollback_error}"
                    )
                else:
                    message = f"Impossibile salvare il file CSV:\n{error}"
                QMessageBox.critical(self, "Errore", message)
                return
        except (OSError, ValueError) as error:
            QMessageBox.critical(
                self,
                "Errore",
                f"Impossibile salvare la lista giocatori:\n{error}",
            )
            return

        self._roster = updated_roster
        self._existing_player_keys = self._get_player_keys(self._roster)
        self._pending_purchases.clear()
        self._has_unsaved_changes = False
        self._saved_once = True
        self._render_table()
        self._on_saved(self._roster.copy())
        self.save_button.setText("Salva e chiudi")

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._has_unsaved_changes:
            answer = QMessageBox.question(
                self,
                "Modifiche non salvate",
                "Le modifiche non salvate andranno perse. Vuoi chiudere?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
        event.accept()
