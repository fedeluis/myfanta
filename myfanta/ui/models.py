"""Table models backing the studio CSV editor."""

import math
from decimal import Decimal, InvalidOperation

import pandas as pd
from PyQt6.QtCore import QAbstractTableModel, QModelIndex, Qt, pyqtSignal
from PyQt6.QtWidgets import QWidget

from ..constants import MAX_MAXIMO_PERCENT, MIN_MAXIMO_PERCENT, STUDIO_COLUMNS
from ..data.studio import credits_from_percent, percent_from_credits
from ..settings import FasciaScale, read_fascia_scale, read_league_budget


class StudioTableModel(QAbstractTableModel):
    edited = pyqtSignal()

    def __init__(
        self,
        frame: pd.DataFrame,
        fascia_scale: FasciaScale | None = None,
        parent: QWidget | None = None,
        budget: float | None = None,
    ) -> None:
        super().__init__(parent)
        self._fascia_scale = fascia_scale if fascia_scale is not None else read_fascia_scale()
        self._frame = frame.reset_index(drop=True)
        self.budget = read_league_budget() if budget is None else budget
        self.credit_mode = False

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._frame)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(STUDIO_COLUMNS)

    def set_credit_mode(self, enabled: bool) -> None:
        self.credit_mode = enabled
        column = STUDIO_COLUMNS.index("Massimo")
        self.headerDataChanged.emit(Qt.Orientation.Horizontal, column, column)
        if self.rowCount():
            self.dataChanged.emit(self.index(0, column), self.index(self.rowCount() - 1, column))

    def data(
        self, index: QModelIndex, role: Qt.ItemDataRole = Qt.ItemDataRole.DisplayRole
    ) -> object | None:
        if not index.isValid():
            return None

        column = STUDIO_COLUMNS[index.column()]
        actual_column = "Massimo_crediti" if column == "Massimo" and self.credit_mode else column
        value = self._frame.at[index.row(), actual_column]

        if role == Qt.ItemDataRole.EditRole:
            if column == "Fascia":
                return int(value)
            if column == "Massimo":
                return int(value) if self.credit_mode else float(value)
            return str(value)
        if role == Qt.ItemDataRole.DisplayRole:
            if column == "Fascia":
                return self._fascia_scale.labels[int(value)]
            if column == "Massimo":
                number = float(value)
                return str(int(number)) if number.is_integer() else f"{number:g}"
            return "" if pd.isna(value) else str(value)
        return None

    def headerData(
        self,
        section: int,
        orientation: Qt.Orientation,
        role: Qt.ItemDataRole = Qt.ItemDataRole.DisplayRole,
    ) -> str | None:
        if (
            role == Qt.ItemDataRole.ToolTipRole
            and orientation == Qt.Orientation.Horizontal
        ):
            column = STUDIO_COLUMNS[section]
            if column == "Massimo":
                if self.credit_mode:
                    return "Crediti massimi per la singola riga."
                return "Percentuale massima per la singola riga (da 0 a 100)."
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            column = STUDIO_COLUMNS[section]
            if column == "Massimo":
                return "Val. massimo" if self.credit_mode else "Perc. massima"
            return column
        return str(section + 1)

    def flags(self, index: QModelIndex) -> Qt.ItemFlag:
        flags = super().flags(index)
        if index.isValid() and STUDIO_COLUMNS[index.column()] in (
            "Fascia",
            "Appunti",
            "Massimo",
        ):
            flags |= Qt.ItemFlag.ItemIsEditable
        return flags

    def setData(
        self,
        index: QModelIndex,
        value: object,
        role: Qt.ItemDataRole = Qt.ItemDataRole.EditRole,
    ) -> bool:
        if not index.isValid() or role != Qt.ItemDataRole.EditRole:
            return False

        column = STUDIO_COLUMNS[index.column()]
        if column == "Fascia":
            if isinstance(value, bool) or (
                isinstance(value, float) and not value.is_integer()
            ):
                return False
            try:
                fascia = int(value)
            except (TypeError, ValueError):
                return False
            if fascia not in self._fascia_scale.values:
                return False
            self._frame.at[index.row(), column] = fascia
        elif column == "Appunti":
            self._frame.at[index.row(), column] = str(value)
        elif column == "Massimo":
            try:
                number = float(value)
                decimal_value = Decimal(str(value))
            except (TypeError, ValueError, InvalidOperation):
                return False
            if not math.isfinite(number):
                return False
            if self.credit_mode:
                if not number.is_integer() or not 0 <= number <= self.budget:
                    return False
                credits = int(number)
                percent = percent_from_credits(credits, self.budget)
            else:
                if not MIN_MAXIMO_PERCENT <= number <= MAX_MAXIMO_PERCENT:
                    return False
                if decimal_value * 10 != (decimal_value * 10).to_integral_value():
                    return False
                percent = number
                credits = credits_from_percent(percent, self.budget)
            if pd.api.types.is_integer_dtype(self._frame["Massimo"].dtype):
                self._frame["Massimo"] = self._frame["Massimo"].astype("float64")
            self._frame.at[index.row(), "Massimo"] = percent
            self._frame.at[index.row(), "Massimo_crediti"] = credits
        else:
            return False

        self.dataChanged.emit(
            index,
            index,
            [Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.EditRole],
        )
        self.edited.emit()
        return True

    def to_dataframe(self) -> pd.DataFrame:
        return self._frame.copy()

    def dataframe_for_save(self, budget: float) -> pd.DataFrame:
        frame = self.to_dataframe()
        if self.credit_mode:
            if (frame["Massimo_crediti"] > budget).any():
                raise ValueError("I crediti massimi non possono superare il budget.")
            frame["Massimo"] = [
                percent_from_credits(int(value), budget)
                for value in frame["Massimo_crediti"]
            ]
        else:
            frame["Massimo_crediti"] = [
                credits_from_percent(float(value), budget) for value in frame["Massimo"]
            ]
        return frame

    def apply_value_to_rows(
        self, rows: list[int], column: str, value: object
    ) -> bool:
        if column not in ("Fascia", "Massimo") or not rows:
            return False
        if any(row < 0 or row >= self.rowCount() for row in rows):
            return False

        column_index = STUDIO_COLUMNS.index(column)
        first_index = self.index(rows[0], column_index)
        if not self.setData(first_index, value, Qt.ItemDataRole.EditRole):
            return False

        return all(
            self.setData(self.index(row, column_index), value, Qt.ItemDataRole.EditRole)
            for row in rows[1:]
        )

    def replace_frame(self, frame: pd.DataFrame) -> None:
        self.beginResetModel()
        self._frame = frame.reset_index(drop=True)
        self.endResetModel()
