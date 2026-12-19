"""Review and remove saved auction entries."""

from pathlib import Path

import pandas as pd
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..data.auction import AuctionSaveError, save_auction_lists


class AuctionManagementDialog(QDialog):
    def __init__(
        self,
        roster: pd.DataFrame,
        called: pd.DataFrame,
        roster_path: Path,
        called_path: Path,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.roster = roster.reset_index(drop=True).copy()
        self.called = called.reset_index(drop=True).copy()
        self._original_roster = self.roster.copy()
        self._roster_path = roster_path
        self._called_path = called_path
        self._removed_roster: set[int] = set()
        self._removed_called: set[int] = set()

        self.setWindowTitle("Gestione asta")
        self.resize(600, 500)
        layout = QVBoxLayout(self)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Stato", "Giocatore", ""])
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.table)

        buttons = QHBoxLayout()
        buttons.addStretch()
        self.close_button = QPushButton("Chiudi senza salvare")
        self.close_button.clicked.connect(self.reject)
        buttons.addWidget(self.close_button)
        self.confirm_button = QPushButton("Conferma")
        self.confirm_button.clicked.connect(self.save)
        buttons.addWidget(self.confirm_button)
        layout.addLayout(buttons)
        self._render_table()

    def _render_table(self) -> None:
        self.table.setRowCount(0)
        for label, frame, removed in (
            ("Chiamato", self.called, self._removed_called),
            ("Acquistato", self.roster, self._removed_roster),
        ):
            for index in reversed(range(len(frame))):
                if index in removed:
                    continue
                player = frame.iloc[index]
                row = self.table.rowCount()
                self.table.insertRow(row)
                for column, value in enumerate((label, str(player["Nome"]))):
                    item = QTableWidgetItem(value)
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                    item.setToolTip(f"Ruolo: {player['Ruolo']}")
                    self.table.setItem(row, column, item)
                button = QPushButton("Elimina")
                button.clicked.connect(
                    lambda checked=False, target=removed, position=index: self._remove(
                        target, position
                    )
                )
                self.table.setCellWidget(row, 2, button)

    def _remove(self, removed: set[int], index: int) -> None:
        removed.add(index)
        self._render_table()

    def save(self) -> None:
        if self._removed_roster or self._removed_called:
            roster = self.roster.drop(index=list(self._removed_roster)).reset_index(
                drop=True
            )
            called = self.called.drop(index=list(self._removed_called)).reset_index(
                drop=True
            )
            try:
                save_auction_lists(
                    roster,
                    called,
                    self._original_roster,
                    self._roster_path,
                    self._called_path,
                )
            except AuctionSaveError as error:
                QMessageBox.critical(self, "Errore", str(error))
                return
            self.roster = roster
            self.called = called
        self.accept()
