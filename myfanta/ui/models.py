"""Table models backing the studio CSV editor."""

import math

import pandas as pd
from PyQt6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PyQt6.QtWidgets import QWidget

from ..constants import MAX_MAXIMO_PERCENT, MIN_MAXIMO_PERCENT
from ..settings import FasciaScale, read_fascia_scale


class StudioTableModel(QAbstractTableModel):
    def __init__(
        self,
        frame: pd.DataFrame,
        fascia_scale: FasciaScale | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._fascia_scale = fascia_scale if fascia_scale is not None else read_fascia_scale()
        self._frame = frame.reset_index(drop=True)

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._frame)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._frame.columns)

    def data(
        self, index: QModelIndex, role: Qt.ItemDataRole = Qt.ItemDataRole.DisplayRole
    ) -> object | None:
        if not index.isValid():
            return None

        column = self._frame.columns[index.column()]
        value = self._frame.iat[index.row(), index.column()]

        if role == Qt.ItemDataRole.EditRole:
            if column == "Fascia":
                return int(value)
            if column == "Massimo":
                return float(value)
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
            column = self._frame.columns[section]
            if column == "Massimo":
                return "Percentuale massima per la singola riga (da 1 a 100)."
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            return str(self._frame.columns[section])
        return str(section + 1)

    def flags(self, index: QModelIndex) -> Qt.ItemFlag:
        flags = super().flags(index)
        if index.isValid() and self._frame.columns[index.column()] in (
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

        column = self._frame.columns[index.column()]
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
            self._frame.iat[index.row(), index.column()] = fascia
        elif column == "Appunti":
            self._frame.iat[index.row(), index.column()] = str(value)
        elif column == "Massimo":
            try:
                number = float(value)
            except (TypeError, ValueError):
                return False
            if not math.isfinite(number):
                return False
            if not MIN_MAXIMO_PERCENT <= number <= MAX_MAXIMO_PERCENT:
                return False

            if (
                not number.is_integer()
                and pd.api.types.is_integer_dtype(self._frame[column].dtype)
            ):
                self._frame[column] = self._frame[column].astype("float64")
            stored_value = int(number) if number.is_integer() else number
            self._frame.iat[index.row(), index.column()] = stored_value
        else:
            return False

        self.dataChanged.emit(
            index,
            index,
            [Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.EditRole],
        )
        return True

    def to_dataframe(self) -> pd.DataFrame:
        return self._frame.copy()

    def apply_value_to_rows(
        self, rows: list[int], column: str, value: object
    ) -> bool:
        if column not in ("Fascia", "Massimo") or not rows:
            return False
        if any(row < 0 or row >= self.rowCount() for row in rows):
            return False

        column_index = self._frame.columns.get_loc(column)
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
