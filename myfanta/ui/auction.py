"""Auction dialog: buy or delete players from a studio CSV."""

import re
from collections.abc import Callable
from pathlib import Path
from urllib.parse import quote

import pandas as pd
from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtGui import QCloseEvent, QColor, QDesktopServices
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
    ELIMINATED_ROW_BACKGROUND,
    ELIMINATED_ROW_FOREGROUND,
    PURCHASED_ROW_BACKGROUND,
    PURCHASED_ROW_FOREGROUND,
)
from ..data.auction import AuctionSaveError, AuctionSession
from ..formatting import format_credits
from ..settings import FasciaScale, read_fascia_scale


def player_url(player_id: object, name: object, team: object) -> str | None:
    if any(
        pd.isna(value) or not str(value).strip() for value in (player_id, name, team)
    ):
        return None
    name_slug = re.sub(r"[\W\d_]+", "-", str(name).lower()).strip("-")
    if not name_slug:
        return None
    return (
        "https://www.fantacalcio.it/serie-a/squadre/"
        f"{quote(str(team).strip().lower(), safe='')}/{quote(name_slug, safe='-')}/"
        f"{quote(str(player_id).strip(), safe='')}"
    )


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
        called: pd.DataFrame | None = None,
        called_path: Path | None = None,
    ) -> None:
        super().__init__(parent)
        self._role = role
        self._max_slots = max_slots
        self._csv_path = csv_path
        self._roster_path = roster_path
        self._called_path = (
            called_path
            if called_path is not None
            else roster_path.with_name("giocatori_chiamati.csv")
        )
        self._budget = budget
        self._on_saved = on_saved
        self._fascia_scale = (
            fascia_scale if fascia_scale is not None else read_fascia_scale()
        )
        self._session = AuctionSession(role, max_slots, frame, roster, called)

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
        self._link_column = 2 + CSV_COLUMNS.index("Appunti")
        labels = ["Acquisto", "Elimina", *CSV_COLUMNS]
        labels.insert(self._link_column, "Link")
        self.table.setColumnCount(len(labels))
        self.table.setHorizontalHeaderLabels(labels)
        self.table.setColumnHidden(2 + CSV_COLUMNS.index("Massimo"), True)
        self.table.setColumnHidden(3 + CSV_COLUMNS.index("Id"), True)
        self.table.setAlternatingRowColors(True)
        self.table.setWordWrap(False)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(
            3 + CSV_COLUMNS.index("Appunti"), QHeaderView.ResizeMode.Stretch
        )
        header_item = self.table.horizontalHeaderItem(
            2 + CSV_COLUMNS.index("Massimo_crediti")
        )
        if header_item is not None:
            header_item.setText("Val. massimo")
            header_item.setToolTip("Crediti massimi salvati nel CSV di Studio.")
        self.table.setColumnWidth(0, 120)
        self.table.setColumnWidth(1, 80)
        layout.addWidget(self.table)

        self.save_button = QPushButton("Salva")
        self.save_button.setMinimumHeight(42)
        self.save_button.clicked.connect(self.save_or_close)
        layout.addWidget(self.save_button, alignment=Qt.AlignmentFlag.AlignRight)
        self._render_table()

    def _update_summary(self, acquired_count: int) -> None:
        roster = self._session.roster
        role_spent = roster.loc[roster["Ruolo"].eq(self._role), "Spesa"].sum()
        total_spent = roster["Spesa"].sum()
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
        return str(value)

    @staticmethod
    def _status_button_stylesheet(background: str, foreground: str) -> str:
        return (
            "QPushButton { "
            f"background-color: {background}; "
            f"color: {foreground}; "
            "} "
            "QPushButton:disabled { "
            f"background-color: {background}; "
            f"color: {foreground}; "
            "}"
        )

    def _update_save_button_label(self) -> None:
        if self._session.has_unsaved_changes or not self._session.saved_once:
            self.save_button.setText("Salva")
        else:
            self.save_button.setText("Salva e chiudi")

    def _render_table(self) -> None:
        self.table.setRowCount(0)
        acquired_count = self._session.acquired_count
        has_capacity = acquired_count < self._max_slots
        self._update_summary(acquired_count)
        acquired_keys = self._session.acquired_keys()
        eliminated_keys = self._session.eliminated_keys()

        for position, row_id in enumerate(self._session.row_ids):
            row = self._session.frame.iloc[position]
            name = str(row["Nome"]).strip()
            acquired = bool(name) and self._session.is_acquired(name, acquired_keys)
            eliminated = (
                not acquired
                and bool(name)
                and self._session.is_eliminated(name, eliminated_keys)
            )
            table_row = self.table.rowCount()
            self.table.insertRow(table_row)

            if acquired:
                buy_button = QPushButton("Acquistato")
                buy_button.setEnabled(False)
                buy_button.setStyleSheet(
                    self._status_button_stylesheet(
                        PURCHASED_ROW_BACKGROUND, PURCHASED_ROW_FOREGROUND
                    )
                )
            elif eliminated:
                buy_button = QPushButton("Ripristina")
                buy_button.setEnabled(True)
                buy_button.setStyleSheet(
                    self._status_button_stylesheet(
                        ELIMINATED_ROW_BACKGROUND, ELIMINATED_ROW_FOREGROUND
                    )
                )
                self._connect_row_action(buy_button, self.restore_row, row_id)
            elif has_capacity:
                buy_button = QPushButton("Acquista")
                buy_button.setEnabled(bool(name))
                self._connect_row_action(buy_button, self.confirm_purchase, row_id)
            else:
                buy_button = QPushButton("Posti pieni")
                buy_button.setEnabled(False)
                buy_button.setToolTip(
                    f"Raggiunto il massimo di {self._max_slots} giocatori "
                    f"per {self._role}."
                )
            self.table.setCellWidget(table_row, 0, buy_button)

            if acquired:
                delete_button = QPushButton("")
                delete_button.setEnabled(False)
                delete_button.setStyleSheet(
                    self._status_button_stylesheet(
                        PURCHASED_ROW_BACKGROUND, PURCHASED_ROW_FOREGROUND
                    )
                )
            elif eliminated:
                delete_button = QPushButton("Eliminato")
                delete_button.setEnabled(False)
                delete_button.setStyleSheet(
                    self._status_button_stylesheet(
                        ELIMINATED_ROW_BACKGROUND, ELIMINATED_ROW_FOREGROUND
                    )
                )
            else:
                delete_button = QPushButton("Elimina")
                delete_button.setEnabled(bool(name))
                self._connect_row_action(delete_button, self.delete_row, row_id)
            self.table.setCellWidget(table_row, 1, delete_button)

            url = player_url(row["Id"], row["Nome"], row["Squadra"])
            link_button = QPushButton("↗")
            link_button.setToolTip(
                "Apri la scheda su Fantacalcio.it"
                if url
                else "Dati per il link mancanti"
            )
            link_button.setEnabled(url is not None)
            if url is not None:
                link_button.clicked.connect(
                    lambda checked=False, target=url: QDesktopServices.openUrl(
                        QUrl(target)
                    )
                )
            self.table.setCellWidget(table_row, self._link_column, link_button)

            for column_index, column in enumerate(CSV_COLUMNS, start=2):
                if column_index >= self._link_column:
                    column_index += 1
                item = QTableWidgetItem(self._display_value(column, row[column]))
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                if acquired:
                    item.setBackground(QColor(PURCHASED_ROW_BACKGROUND))
                    item.setForeground(QColor(PURCHASED_ROW_FOREGROUND))
                elif eliminated:
                    item.setBackground(QColor(ELIMINATED_ROW_BACKGROUND))
                    item.setForeground(QColor(ELIMINATED_ROW_FOREGROUND))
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
        name = self._session.row_name(row_id)
        if not name or self._session.is_acquired(name):
            return
        if self._session.acquired_count >= self._max_slots:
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

        if self._session.purchase(row_id, price):
            self._update_save_button_label()
            self._render_table()

    def delete_row(self, row_id: int) -> None:
        if self._session.eliminate(row_id):
            self._update_save_button_label()
            self._render_table()

    def restore_row(self, row_id: int) -> None:
        if self._session.restore(row_id):
            self._update_save_button_label()
            self._render_table()

    def save_or_close(self) -> None:
        if self._session.saved_once and not self._session.has_unsaved_changes:
            self.accept()
            return
        try:
            self._session.save(self._roster_path, self._called_path)
        except AuctionSaveError as error:
            QMessageBox.critical(self, "Errore", str(error))
            return

        self._render_table()
        self._on_saved(self._session.roster.copy())
        self.save_button.setText("Salva e chiudi")

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._session.has_unsaved_changes:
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
