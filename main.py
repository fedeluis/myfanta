import json
import math
import os
import sys
import tempfile
import zipfile
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
from PyQt6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PyQt6.QtGui import QColor, QCloseEvent
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFrame,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QStyledItemDelegate,
    QTableWidget,
    QTableWidgetItem,
    QTableView,
    QVBoxLayout,
    QWidget,
)


POSITION_SHEETS = ("Portieri", "Difensori", "Centrocampisti", "Attaccanti")
PLAYER_COLUMNS = ("Nome", "Squadra", "Qt.A", "FVM")
CSV_COLUMNS = (*PLAYER_COLUMNS, "Fascia", "Massimo", "Appunti")
ROSTER_COLUMNS = ("Ruolo", "Nome", "Spesa")
PROJECT_DIR = Path(__file__).resolve().parent
TEAM_COMPOSITION_PATH = PROJECT_DIR / "conf" / "composizione_squadra.json"
LEAGUE_RULES_PATH = PROJECT_DIR / "conf" / "regole_lega.json"
DATA_DIR = PROJECT_DIR / "data"
PLAYER_LIST_PATH = DATA_DIR / "lista_giocatori.csv"
MIN_MAXIMO_PERCENT = 1
MAX_MAXIMO_PERCENT = 100
FVM_SOURCE_BUDGET = 1000
PURCHASED_ROW_BACKGROUND = "#556B2F"
PURCHASED_ROW_FOREGROUND = "#FFFFFF"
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


def _read_json_object(path: Path) -> dict[str, object]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ValueError(f"Il file {path} non contiene JSON valido: {error}") from error
    if not isinstance(value, dict):
        raise ValueError(f"Il file {path} deve contenere un oggetto JSON.")
    return value


def read_team_composition(
    path: Path = TEAM_COMPOSITION_PATH,
) -> dict[str, int]:
    """Read role names and roster-slot counts from the league configuration."""
    settings = _read_json_object(path)
    if not settings:
        raise ValueError(f"Il file {path} non definisce alcun ruolo.")

    composition: dict[str, int] = {}
    for role, slots in settings.items():
        if not isinstance(role, str) or not role.strip():
            raise ValueError(f"Il file {path} contiene un ruolo non valido.")
        if isinstance(slots, bool) or not isinstance(slots, int) or slots < 0:
            raise ValueError(
                f"Il numero di posti per il ruolo {role} deve essere un intero "
                "maggiore o uguale a zero."
            )
        composition[role] = slots
    return composition


def read_league_budget(path: Path = LEAGUE_RULES_PATH) -> float:
    """Read and validate the league budget used to calculate auction limits."""
    settings = _read_json_object(path)
    budget = settings.get("budget")
    if isinstance(budget, bool) or not isinstance(budget, (int, float)):
        raise ValueError(f"Il file {path} deve contenere un valore numerico 'budget'.")

    value = float(budget)
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"Il valore 'budget' in {path} deve essere maggiore di zero.")
    return value


def write_dataframe_csv(frame: pd.DataFrame, path: Path) -> None:
    """Atomically replace a CSV file with the supplied dataframe."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="",
            prefix=f".{path.name}.",
            suffix=".tmp",
            dir=path.parent,
            delete=False,
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)
            frame.to_csv(temporary_file, index=False)
            temporary_file.flush()
            os.fsync(temporary_file.fileno())
        os.replace(temporary_path, path)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def read_player_list(path: Path, valid_roles: set[str]) -> pd.DataFrame:
    """Read the purchased-player list, creating its header-only file if needed."""
    if not path.exists():
        frame = pd.DataFrame(columns=ROSTER_COLUMNS)
        write_dataframe_csv(frame, path)
        return frame

    try:
        frame = pd.read_csv(path, keep_default_na=False, dtype=str)
    except pd.errors.EmptyDataError as error:
        raise ValueError(
            f"Il file {path} è vuoto; deve contenere le colonne "
            f"{', '.join(ROSTER_COLUMNS)}."
        ) from error

    missing_columns = [column for column in ROSTER_COLUMNS if column not in frame.columns]
    extra_columns = [column for column in frame.columns if column not in ROSTER_COLUMNS]
    if missing_columns or extra_columns:
        details = []
        if missing_columns:
            details.append(f"mancano: {', '.join(missing_columns)}")
        if extra_columns:
            details.append(f"non previste: {', '.join(extra_columns)}")
        raise ValueError(
            f"Il file {path} deve contenere solo le colonne "
            f"{', '.join(ROSTER_COLUMNS)} ({'; '.join(details)})."
        )

    frame = frame.loc[:, ROSTER_COLUMNS].copy()
    for column in ("Ruolo", "Nome"):
        frame[column] = frame[column].astype("string").str.strip()

    if frame["Ruolo"].eq("").any():
        raise ValueError(f"Il file {path} contiene righe senza ruolo.")
    if frame["Nome"].eq("").any():
        raise ValueError(f"Il file {path} contiene giocatori senza nome.")

    unknown_roles = sorted(set(frame["Ruolo"].astype(str)) - valid_roles)
    if unknown_roles:
        raise ValueError(
            "Il file "
            f"{path} contiene ruoli non presenti nella composizione della squadra: "
            f"{', '.join(unknown_roles)}."
        )

    try:
        expenses = pd.to_numeric(frame["Spesa"], errors="raise").astype("float64")
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError(f"La colonna Spesa in {path} deve contenere numeri.") from error
    if not all(math.isfinite(float(value)) for value in expenses):
        raise ValueError(f"La colonna Spesa in {path} contiene valori non validi.")
    if expenses.lt(0).any():
        raise ValueError(f"La colonna Spesa in {path} non può contenere valori negativi.")

    if expenses.mod(1).eq(0).all():
        frame["Spesa"] = expenses.astype("int64")
    else:
        frame["Spesa"] = expenses
    return frame


def format_credits(value: float | int) -> str:
    amount = float(value)
    nearest_integer = round(amount)
    if math.isclose(amount, nearest_integer, abs_tol=1e-9):
        return str(int(nearest_integer))
    return f"{amount:.2f}".rstrip("0").rstrip(".")


def _scale_fvm_for_budget(values: pd.Series, budget: float) -> pd.Series:
    try:
        numeric_values = pd.to_numeric(values, errors="raise")
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError("La colonna FVM deve contenere valori numerici.") from error

    scaled_values = []
    for value in numeric_values:
        if pd.isna(value):
            scaled_values.append(pd.NA)
            continue

        scaled_value = float(value) * budget / FVM_SOURCE_BUDGET
        if not math.isfinite(scaled_value):
            raise ValueError("La colonna FVM contiene valori numerici non validi.")
        scaled_values.append(math.ceil(scaled_value))
    return pd.Series(scaled_values, index=values.index)


def create_studio_csvs(excel_path: Path) -> list[Path]:
    """Import all player sheets and save normalized CSV files beside the workbook."""
    budget = read_league_budget()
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
            try:
                frame["FVM"] = _scale_fvm_for_budget(frame["FVM"], budget)
            except ValueError as error:
                raise ValueError(f"Nel foglio {sheet}: {error}") from error
            frame["Fascia"] = pd.Categorical(
                [1] * len(frame), categories=FASCIA_VALUES, ordered=True
            )
            frame["Appunti"] = pd.Series("", index=frame.index, dtype="string")
            frame["Massimo"] = 1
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
    missing_columns = [
        column
        for column in CSV_COLUMNS
        if column != "Massimo" and column not in frame.columns
    ]
    if missing_columns:
        raise ValueError(f"Nel file CSV mancano le colonne: {', '.join(missing_columns)}.")

    frame = frame.loc[
        :, [column for column in CSV_COLUMNS if column in frame.columns]
    ].copy()
    try:
        numeric_values = pd.to_numeric(frame["Fascia"], errors="raise")
        fascia_values = numeric_values.astype("int64")
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError("La colonna Fascia deve contenere valori da 1 a 12.") from error

    if not (numeric_values == fascia_values).all() or not fascia_values.isin(FASCIA_VALUES).all():
        raise ValueError("La colonna Fascia deve contenere valori da 1 a 12.")

    frame["Fascia"] = pd.Categorical(
        fascia_values, categories=FASCIA_VALUES, ordered=True
    )
    frame["Appunti"] = frame["Appunti"].astype("string")

    if "Massimo" not in frame.columns:
        frame["Massimo"] = MIN_MAXIMO_PERCENT
    else:
        try:
            frame["Massimo"] = pd.to_numeric(frame["Massimo"], errors="raise")
        except (TypeError, ValueError, OverflowError) as error:
            raise ValueError("La colonna Massimo deve contenere numeri.") from error
        if not all(math.isfinite(float(value)) for value in frame["Massimo"]):
            raise ValueError("La colonna Massimo deve contenere numeri validi.")

    if not frame["Massimo"].between(
        MIN_MAXIMO_PERCENT, MAX_MAXIMO_PERCENT
    ).all():
        raise ValueError(
            "La colonna Massimo deve contenere percentuali da 1 a 100."
        )

    frame = frame.loc[:, CSV_COLUMNS]
    return frame


def sort_studio_frame(frame: pd.DataFrame) -> pd.DataFrame:
    """Sort studio rows by descending Fascia and then descending numeric FVM."""
    sorted_frame = frame.copy()
    sorted_frame["_FVM_sort"] = pd.to_numeric(
        sorted_frame["FVM"], errors="coerce"
    )
    sorted_frame["_original_order"] = range(len(sorted_frame))
    return (
        sorted_frame.sort_values(
            by=["Fascia", "_FVM_sort", "_original_order"],
            ascending=[False, False, True],
            na_position="last",
        )
        .drop(columns=["_FVM_sort", "_original_order"])
        .reset_index(drop=True)
    )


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
            if column == "Massimo":
                return float(value)
            return str(value)
        if role == Qt.ItemDataRole.DisplayRole:
            if column == "Fascia":
                return FASCIA_LABELS[int(value)]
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
            if fascia not in FASCIA_VALUES:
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
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._role = role
        self._max_slots = max_slots
        self._csv_path = csv_path
        self._roster_path = roster_path
        self._budget = budget
        self._on_saved = on_saved
        self._frame = frame.loc[:, CSV_COLUMNS].reset_index(drop=True)
        self._row_ids = list(range(len(self._frame)))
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
        return {
            AuctionCsvDialog._player_key(str(row["Ruolo"]), str(row["Nome"]))
            for _, row in roster.iterrows()
        }

    @staticmethod
    def _player_key(role: str, name: str) -> tuple[str, str]:
        return role.strip().casefold(), name.strip().casefold()

    def _row_position(self, row_id: int) -> int:
        return self._row_ids.index(row_id)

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

    def _is_acquired(self, name: str) -> bool:
        player_key = self._player_key(self._role, name)
        if player_key in self._existing_player_keys:
            return True
        return any(
            self._player_key(self._role, self._row_name(pending_id)) == player_key
            for pending_id in self._pending_purchases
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
            return FASCIA_LABELS[int(value)]
        if column == "Massimo":
            return format_credits(float(value) * self._budget / 100)
        return str(value)

    def _render_table(self) -> None:
        self.table.setRowCount(0)
        acquired_count = self._acquired_count()
        has_capacity = acquired_count < self._max_slots
        self._update_summary(acquired_count)

        for position, row_id in enumerate(self._row_ids):
            row = self._frame.iloc[position]
            name = str(row["Nome"]).strip()
            acquired = bool(name) and self._is_acquired(name)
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


class MyFantaWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("MyFanta")
        self.resize(1100, 700)
        self.setMinimumSize(760, 480)
        self.composition = read_team_composition()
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
        for button in (self.studio_button, self.auction_button):
            button.setMinimumSize(220, 52)
            layout.addWidget(button, alignment=Qt.AlignmentFlag.AlignCenter)
        self.studio_button.clicked.connect(self.start_studio)
        self.auction_button.clicked.connect(self.start_auction)

        layout.addStretch()
        return page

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
                frame = read_studio_csv(csv_path)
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
                parent=self,
            )
            dialog.exec()
            return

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
        for value, label in FASCIA_LABELS.items():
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
            output_paths = create_studio_csvs(Path(excel_name))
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
            frame.to_csv(self.current_csv, index=False, encoding="utf-8")
        except (OSError, ValueError) as error:
            QMessageBox.critical(self, "Errore", f"Impossibile salvare il file CSV:\n{error}")
            return

        self.table_model.replace_frame(frame)
        self.filter_studio_rows(self.studio_search_input.text())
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
    try:
        window = MyFantaWindow()
    except (OSError, ValueError) as error:
        QMessageBox.critical(
            None,
            "Configurazione non valida",
            f"Impossibile avviare MyFanta:\n{error}",
        )
        return 1
    window.show()
    return application.exec()


if __name__ == "__main__":
    raise SystemExit(main())
