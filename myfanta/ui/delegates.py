"""Item delegates providing in-cell editors for the studio table."""

from PyQt6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PyQt6.QtWidgets import QComboBox, QDoubleSpinBox, QStyledItemDelegate, QWidget

from ..settings import FasciaScale, read_fascia_scale


class FasciaDelegate(QStyledItemDelegate):
    def __init__(
        self,
        fascia_scale: FasciaScale | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._fascia_scale = fascia_scale if fascia_scale is not None else read_fascia_scale()

    def createEditor(
        self, parent: QWidget, option: object, index: QModelIndex
    ) -> QComboBox:
        editor = QComboBox(parent)
        for value, label in self._fascia_scale.labels.items():
            editor.addItem(label, value)
        return editor

    def setEditorData(self, editor: QWidget, index: QModelIndex) -> None:
        if isinstance(editor, QComboBox):
            editor.setCurrentIndex(editor.findData(index.data(Qt.ItemDataRole.EditRole)))

    def setModelData(
        self, editor: QWidget, model: QAbstractTableModel, index: QModelIndex
    ) -> None:
        if isinstance(editor, QComboBox):
            model.setData(index, editor.currentData(), Qt.ItemDataRole.EditRole)


class NumericDelegate(QStyledItemDelegate):
    def __init__(
        self,
        maximum: float,
        parent: QWidget | None = None,
        minimum: float = 0,
    ) -> None:
        super().__init__(parent)
        self.maximum = maximum
        self.minimum = minimum

    def createEditor(
        self, parent: QWidget, option: object, index: QModelIndex
    ) -> QDoubleSpinBox:
        editor = QDoubleSpinBox(parent)
        editor.setRange(self.minimum, self.maximum)
        editor.setDecimals(2)
        editor.setKeyboardTracking(False)
        return editor

    def setEditorData(self, editor: QWidget, index: QModelIndex) -> None:
        if isinstance(editor, QDoubleSpinBox):
            editor.setValue(float(index.data(Qt.ItemDataRole.EditRole)))

    def setModelData(
        self, editor: QWidget, model: QAbstractTableModel, index: QModelIndex
    ) -> None:
        if isinstance(editor, QDoubleSpinBox):
            model.setData(index, editor.value(), Qt.ItemDataRole.EditRole)
