"""Item delegates providing in-cell editors for the studio table."""

import re

from PyQt6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PyQt6.QtGui import QValidator
from PyQt6.QtWidgets import QComboBox, QLineEdit, QStyledItemDelegate, QWidget

from ..settings import FasciaScale, read_fascia_scale


class LimitValidator(QValidator):
    def __init__(self, credits: bool, maximum: float, parent: QWidget | None = None):
        super().__init__(parent)
        self.credits = credits
        self.maximum = maximum

    def validate(self, text: str, pos: int) -> tuple:
        pattern = r"\d*" if self.credits else r"\d*(?:[.,]\d?)?"
        if not re.fullmatch(pattern, text):
            return self.State.Invalid, text, pos
        if text in ("", ".", ",") or text.endswith((".", ",")):
            return self.State.Intermediate, text, pos
        if float(text.replace(",", ".")) > self.maximum:
            return self.State.Invalid, text, pos
        return self.State.Acceptable, text, pos


class FasciaDelegate(QStyledItemDelegate):
    def __init__(
        self,
        fascia_scale: FasciaScale | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._fascia_scale = (
            fascia_scale if fascia_scale is not None else read_fascia_scale()
        )

    def createEditor(
        self, parent: QWidget, option: object, index: QModelIndex
    ) -> QComboBox:
        editor = QComboBox(parent)
        for value, label in self._fascia_scale.labels.items():
            editor.addItem(label, value)
        return editor

    def setEditorData(self, editor: QWidget, index: QModelIndex) -> None:
        if isinstance(editor, QComboBox):
            editor.setCurrentIndex(
                editor.findData(index.data(Qt.ItemDataRole.EditRole))
            )

    def setModelData(
        self, editor: QWidget, model: QAbstractTableModel, index: QModelIndex
    ) -> None:
        if isinstance(editor, QComboBox):
            model.setData(index, editor.currentData(), Qt.ItemDataRole.EditRole)


class NumericDelegate(QStyledItemDelegate):
    def __init__(
        self,
        credits: bool,
        maximum: float,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.credits = credits
        self.maximum = maximum

    def createEditor(
        self, parent: QWidget, option: object, index: QModelIndex
    ) -> QLineEdit:
        editor = QLineEdit(parent)
        editor.setValidator(LimitValidator(self.credits, self.maximum, editor))
        return editor

    def setEditorData(self, editor: QWidget, index: QModelIndex) -> None:
        if isinstance(editor, QLineEdit):
            editor.setText(str(index.data(Qt.ItemDataRole.EditRole)))

    def setModelData(
        self, editor: QWidget, model: QAbstractTableModel, index: QModelIndex
    ) -> None:
        if isinstance(editor, QLineEdit) and editor.hasAcceptableInput():
            model.setData(
                index, editor.text().replace(",", "."), Qt.ItemDataRole.EditRole
            )
