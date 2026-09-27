import sys
import math
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
from PyQt6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QHeaderView,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QStyledItemDelegate,
    QTableView,
    QVBoxLayout,
    QWidget,
)


POSITION_SHEETS = ("Portieri", "Difensori", "Centrocampisti", "Attaccanti")
PLAYER_COLUMNS = ("Nome", "Squadra", "Qt.A", "FVM")
CSV_COLUMNS = (*PLAYER_COLUMNS, "Fascia", "Appunti", "Massimo", "Budget")
FASCIA_LABELS = {
    1:  "altro",
    2:  "low cost 2",
    3:  "low cost 1",
    4:  "jolly 2",
    5:  "buono",
    6:  "scommessa",
    7:  "medio",
    8:  "sorpresa",
    9:  "jolly 1",
    10: "ottimo",
    11: "semitop",
    12: "top",
}
FASCIA_VALUES = tuple(FASCIA_LABELS)


def create_studio_csvs(excel_path: Path) -> list[Path]:
    """Import all player sheets and save normalized CSV files beside the workbook."""
    frames: dict[str, pd.DataFrame] = {}

    with pd.ExcelFile(excel_path) as workbook:
        missing_sheets = [sheet for sheet in POSITION_SHEETS if sheet not in workbook.sheet_names]
        if missing_sheets:
            raise ValueError(
                f"Nel file Excel mancano i fogli: {', '.join(missing_sheets)}."
            )

        for sheet in POSITION_SHEETS:
            source = workbook.parse(sheet_name=sheet, header=1)
            missing_columns = [column for column in PLAYER_COLUMNS if column not in source.columns]
            if missing_columns:
                raise ValueError(
                    f"Nel foglio {sheet} mancano le colonne: {', '.join(missing_columns)}."
                )

            frame = source.loc[:, PLAYER_COLUMNS].copy()
            frame["Fascia"] = pd.Categorical(
                [1] * len(frame), categories=FASCIA_VALUES, ordered=True
            )
            frame["Appunti"] = pd.Series("", index=frame.index, dtype="string")
            frame["Massimo"] = 1
            frame["Budget"] = 500
            frames[sheet] = frame.loc[:, CSV_COLUMNS]

    output_dir = Path(excel_path).resolve().parent
    timestamp = datetime.now()
    while any(
        (output_dir / f"MyFanta_{sheet}_{timestamp:%y%m%d_%H%M%S}.csv").exists()
        for sheet in POSITION_SHEETS
    ):
        timestamp += timedelta(seconds=1)

    output_paths = []
    for sheet, frame in frames.items():
        output_path = output_dir / f"MyFanta_{sheet}_{timestamp:%y%m%d_%H%M%S}.csv"
        frame.to_csv(output_path, index=False, encoding="utf-8")
        output_paths.append(output_path)
    return output_paths


def read_studio_csv(csv_path: Path) -> pd.DataFrame:
    """Read and validate a MyFanta CSV, restoring the Fascia enum column."""
    frame = pd.read_csv(csv_path, keep_default_na=False)
    missing_columns = [column for column in CSV_COLUMNS if column not in frame.columns]
    if missing_columns:
        raise ValueError(f"Nel file CSV mancano le colonne: {', '.join(missing_columns)}.")

    frame = frame.loc[
        :, [column for column in CSV_COLUMNS if column in frame.columns]
    ].copy()
    try:
        numeric_values = pd.to_numeric(frame["Fascia"], errors="raise")
        fascia_values = numeric_values.astype("int64")
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError("La colonna Fascia deve contenere valori da 1 a 4.") from error

    if not (numeric_values == fascia_values).all() or not fascia_values.isin(FASCIA_VALUES).all():
        raise ValueError("La colonna Fascia deve contenere valori da 1 a 4.")

    frame["Fascia"] = pd.Categorical(
        fascia_values, categories=FASCIA_VALUES, ordered=True
    )
    frame["Appunti"] = frame["Appunti"].astype("string")

    for column, default in (("Massimo", 1), ("Budget", 500)):
        if column not in frame.columns:
            frame[column] = default
        else:
            try:
                frame[column] = pd.to_numeric(frame[column], errors="raise")
            except (TypeError, ValueError, OverflowError) as error:
                raise ValueError(f"La colonna {column} deve contenere numeri.") from error
            if not all(math.isfinite(float(value)) for value in frame[column]):
                raise ValueError(f"La colonna {column} deve contenere numeri validi.")

    if not frame["Massimo"].between(0, 100).all():
        raise ValueError("La colonna Massimo deve contenere percentuali da 0 a 100.")
    if not frame["Budget"].ge(0).all():
        raise ValueError("La colonna Budget non può contenere valori negativi.")
    if frame["Budget"].nunique(dropna=False) > 1:
        raise ValueError("La colonna Budget deve avere lo stesso valore su tutte le righe.")

    frame = frame.loc[:, CSV_COLUMNS]
    return frame


class StudioTableModel(QAbstractTableModel):
    def __init__(self, frame: pd.DataFrame, parent: QWidget | None = None) -> None:
        super().__init__(parent)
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
            if column in ("Massimo", "Budget"):
                return float(value)
            return str(value)
        if role == Qt.ItemDataRole.DisplayRole:
            if column == "Fascia":
                return FASCIA_LABELS[int(value)]
            if column in ("Massimo", "Budget"):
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
                return "Percentuale massima per la singola riga (da 0 a 100)."
            if column == "Budget":
                return "Budget complessivo; la modifica aggiorna tutta la colonna."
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
            "Budget",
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
        changed_range = index
        if column == "Fascia":
            if isinstance(value, bool) or (
                isinstance(value, float) and not value.is_integer()
            ):
                return False
            try:
                fascia = int(value)
            except (TypeError, ValueError):
                return False
            if fascia not in FASCIA_VALUES:
                return False
            self._frame.iat[index.row(), index.column()] = fascia
        elif column == "Appunti":
            self._frame.iat[index.row(), index.column()] = str(value)
        elif column in ("Massimo", "Budget"):
            try:
                number = float(value)
            except (TypeError, ValueError):
                return False
            if not math.isfinite(number):
                return False
            if column == "Massimo" and not 0 <= number <= 100:
                return False
            if column == "Budget" and number < 0:
                return False

            if column == "Budget":
                self._frame[column] = int(number) if number.is_integer() else number
                if self.rowCount():
                    changed_range = self.index(0, index.column()), self.index(
                        self.rowCount() - 1, index.column()
                    )
            else:
                if (
                    not number.is_integer()
                    and pd.api.types.is_integer_dtype(self._frame[column].dtype)
                ):
                    self._frame[column] = self._frame[column].astype("float64")
                stored_value = int(number) if number.is_integer() else number
                self._frame.iat[index.row(), index.column()] = stored_value
        else:
            return False

        if isinstance(changed_range, tuple):
            top_left, bottom_right = changed_range
        else:
            top_left = bottom_right = changed_range
        self.dataChanged.emit(
            top_left,
            bottom_right,
            [Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.EditRole],
        )
        return True

    def to_dataframe(self) -> pd.DataFrame:
        return self._frame.copy()


class FasciaDelegate(QStyledItemDelegate):
    def createEditor(
        self, parent: QWidget, option: object, index: QModelIndex
    ) -> QComboBox:
        editor = QComboBox(parent)
        for value, label in FASCIA_LABELS.items():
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
    def __init__(self, maximum: float, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.maximum = maximum

    def createEditor(
        self, parent: QWidget, option: object, index: QModelIndex
    ) -> QDoubleSpinBox:
        editor = QDoubleSpinBox(parent)
        editor.setRange(0, self.maximum)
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


class MyFantaWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("MyFanta")
        self.resize(1100, 700)
        self.setMinimumSize(760, 480)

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
        for button in (self.studio_button, self.auction_button):
            button.setMinimumSize(220, 52)
            layout.addWidget(button, alignment=Qt.AlignmentFlag.AlignCenter)
        self.studio_button.clicked.connect(self.start_studio)
        self.auction_button.clicked.connect(
            lambda: self.pages.setCurrentWidget(self.auction_page)
        )

        layout.addStretch()
        return page

    def _create_auction_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        label = QLabel("Modalità asta")
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setStyleSheet("font-size: 28px; font-weight: 600;")
        layout.addWidget(label)
        return page

    def _create_studio_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)

        self.csv_title = QLabel()
        self.csv_title.setStyleSheet("font-size: 18px; font-weight: 600;")
        layout.addWidget(self.csv_title)

        self.table = QTableView()
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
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
            output_paths = create_studio_csvs(Path(excel_name))
        except (
            OSError,
            ValueError,
            KeyError,
            ImportError,
            zipfile.BadZipFile,
        ) as error:
            QMessageBox.critical(self, "Errore", f"Impossibile importare il file Excel:\n{error}")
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
                frame = read_studio_csv(csv_path)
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
        self.table_model = StudioTableModel(frame, self.table)
        self.table_model.dataChanged.connect(self.mark_unsaved)
        self.table.setModel(self.table_model)
        fascia_column = frame.columns.get_loc("Fascia")
        self.table.setItemDelegateForColumn(fascia_column, FasciaDelegate(self.table))
        self.table.setItemDelegateForColumn(
            frame.columns.get_loc("Massimo"), NumericDelegate(100, self.table)
        )
        self.table.setItemDelegateForColumn(
            frame.columns.get_loc("Budget"), NumericDelegate(1_000_000_000, self.table)
        )
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(
            frame.columns.get_loc("Appunti"), QHeaderView.ResizeMode.Stretch
        )
        self.csv_title.setText(csv_path.name)
        self.save_close_ready = False
        self.save_button.setText("Salva")
        self.pages.setCurrentWidget(self.studio_page)

    def mark_unsaved(self, *_: object) -> None:
        if self.save_close_ready:
            self.save_close_ready = False
            self.save_button.setText("Salva")

    def save_or_close(self) -> None:
        if self.current_csv is None or self.table_model is None:
            return

        try:
            self.table_model.to_dataframe().to_csv(
                self.current_csv, index=False, encoding="utf-8"
            )
        except (OSError, ValueError) as error:
            QMessageBox.critical(self, "Errore", f"Impossibile salvare il file CSV:\n{error}")
            return

        if self.save_close_ready:
            directory = self.current_csv.parent
            self.current_csv = None
            self.table_model = None
            self.select_csv(directory)
            return

        self.save_close_ready = True
        self.save_button.setText("Salva e chiudi")


def main() -> int:
    application = QApplication(sys.argv)
    window = MyFantaWindow()
    window.show()
    return application.exec()


if __name__ == "__main__":
    raise SystemExit(main())
