"""Studio mode: Excel import, MyFanta CSV validation and sorting."""

import math
from datetime import datetime, timedelta
from decimal import ROUND_FLOOR, ROUND_HALF_UP, Decimal
from pathlib import Path

import numpy as np
import pandas as pd

from ..constants import (
    CSV_COLUMNS,
    FVM_SOURCE_BUDGET,
    MAX_MAXIMO_PERCENT,
    MIN_MAXIMO_PERCENT,
    PLAYER_COLUMNS,
    POSITION_SHEETS,
)
from ..settings import FasciaScale, read_fascia_scale, read_league_budget
from .storage import write_dataframe_csv


def credits_from_percent(percent: float, budget: float) -> int:
    budget_value = Decimal(str(budget))
    result = (Decimal(str(percent)) * budget_value / 100).quantize(
        Decimal("1"), rounding=ROUND_HALF_UP
    )
    return int(min(result, budget_value.to_integral_value(rounding=ROUND_FLOOR)))


def percent_from_credits(credits: int, budget: float) -> float:
    return float(
        (Decimal(credits) * 100 / Decimal(str(budget))).quantize(
            Decimal("0.1"), rounding=ROUND_HALF_UP
        )
    )


def prepare_studio_save(
    frame: pd.DataFrame, budget: float, credit_mode: bool
) -> pd.DataFrame:
    """Recalculate the inactive limit using the budget at save time."""
    frame = frame.copy()
    if credit_mode:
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


def _scale_fvm_for_budget(values: pd.Series, budget: float) -> pd.Series:
    """Rescale FVM values from the source budget to the league budget.

    Non-numeric values raise an error; missing values stay missing and every
    other value is rounded up after scaling.
    """
    try:
        numeric_values = pd.to_numeric(values, errors="raise")
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError("La colonna FVM deve contenere valori numerici.") from error

    scaled_values = (
        numeric_values.to_numpy(dtype="float64", na_value=np.nan)
        * budget
        / FVM_SOURCE_BUDGET
    )
    present = ~np.isnan(scaled_values)
    if not bool(np.isfinite(scaled_values[present]).all()):
        raise ValueError("La colonna FVM contiene valori numerici non validi.")

    ceiled = np.ceil(scaled_values)
    if present.all():
        return pd.Series(ceiled.astype("int64"), index=values.index)
    return pd.Series(pd.array(ceiled, dtype="Int64"), index=values.index)


def create_studio_csvs(
    excel_path: Path,
    fascia_scale: FasciaScale | None = None,
    budget: float | None = None,
) -> list[Path]:
    """Import all player sheets and save normalized CSV files beside the workbook."""
    if fascia_scale is None:
        fascia_scale = read_fascia_scale()
    if budget is None:
        budget = read_league_budget()
    frames: dict[str, pd.DataFrame] = {}

    with pd.ExcelFile(excel_path) as workbook:
        missing_sheets = [
            sheet for sheet in POSITION_SHEETS if sheet not in workbook.sheet_names
        ]
        if missing_sheets:
            raise ValueError(
                f"Nel file Excel mancano i fogli: {', '.join(missing_sheets)}."
            )

        for sheet in POSITION_SHEETS:
            source = workbook.parse(sheet_name=sheet, header=1, dtype={"Id": "string"})
            missing_columns = [
                column
                for column in (*PLAYER_COLUMNS, "Id")
                if column not in source.columns
            ]
            if missing_columns:
                raise ValueError(
                    f"Nel foglio {sheet} mancano le colonne: {', '.join(missing_columns)}."
                )

            frame = source.loc[:, [*PLAYER_COLUMNS, "Id"]].copy()
            try:
                frame["FVM"] = _scale_fvm_for_budget(frame["FVM"], budget)
            except ValueError as error:
                raise ValueError(f"Nel foglio {sheet}: {error}") from error
            frame["Fascia"] = pd.Categorical(
                [1] * len(frame), categories=fascia_scale.values, ordered=True
            )
            frame["Appunti"] = pd.Series("", index=frame.index, dtype="string")
            frame["Massimo"] = 1
            frame["Massimo_crediti"] = credits_from_percent(1, budget)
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
        try:
            write_dataframe_csv(frame, output_path)
        except (OSError, ValueError) as error:
            if not output_paths:
                raise
            created = "\n".join(str(path) for path in output_paths)
            raise OSError(
                f"Impossibile creare {output_path}: {error}\n"
                f"File già creati, da verificare o rimuovere:\n{created}"
            ) from error
        output_paths.append(output_path)
    return output_paths


def _invalid_fascia_message(fascia_scale: FasciaScale) -> str:
    values = fascia_scale.values
    if values and list(values) == list(range(values[0], values[-1] + 1)):
        return f"La colonna Fascia deve contenere valori da {values[0]} a {values[-1]}."
    return (
        "La colonna Fascia deve contenere uno dei valori: "
        + ", ".join(str(value) for value in values)
        + "."
    )


def read_studio_csv(
    csv_path: Path,
    fascia_scale: FasciaScale | None = None,
) -> pd.DataFrame:
    """Read and validate a MyFanta CSV, restoring the Fascia enum column."""
    if fascia_scale is None:
        fascia_scale = read_fascia_scale()

    frame = pd.read_csv(csv_path, keep_default_na=False, dtype={"Id": str})
    missing_columns = [column for column in CSV_COLUMNS if column not in frame.columns]
    if missing_columns:
        raise ValueError(
            f"Nel file CSV mancano le colonne: {', '.join(missing_columns)}."
        )

    frame = frame.loc[:, CSV_COLUMNS].copy()
    try:
        numeric_values = pd.to_numeric(frame["Fascia"], errors="raise")
        fascia_values = numeric_values.astype("int64")
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError(_invalid_fascia_message(fascia_scale)) from error

    if (
        not (numeric_values == fascia_values).all()
        or not fascia_values.isin(fascia_scale.values).all()
    ):
        raise ValueError(_invalid_fascia_message(fascia_scale))

    frame["Fascia"] = pd.Categorical(
        fascia_values, categories=fascia_scale.values, ordered=True
    )
    frame["Appunti"] = frame["Appunti"].astype("string")

    for column in ("Massimo", "Massimo_crediti"):
        try:
            frame[column] = pd.to_numeric(frame[column], errors="raise")
        except (TypeError, ValueError, OverflowError) as error:
            raise ValueError(f"La colonna {column} deve contenere numeri.") from error
        if not all(math.isfinite(float(value)) for value in frame[column]):
            raise ValueError(f"La colonna {column} deve contenere numeri validi.")

    if not frame["Massimo"].between(MIN_MAXIMO_PERCENT, MAX_MAXIMO_PERCENT).all():
        raise ValueError("La colonna Massimo deve contenere percentuali da 0 a 100.")

    credits = frame["Massimo_crediti"]
    if not ((credits >= 0) & (credits % 1 == 0)).all():
        raise ValueError(
            "La colonna Massimo_crediti deve contenere interi non negativi."
        )
    frame["Massimo_crediti"] = credits.astype("int64")
    frame = frame.loc[:, CSV_COLUMNS]
    return frame


def sort_studio_frame(frame: pd.DataFrame) -> pd.DataFrame:
    """Sort studio rows by descending Fascia and then descending numeric FVM."""
    sorted_frame = frame.copy()
    sorted_frame["_FVM_sort"] = pd.to_numeric(sorted_frame["FVM"], errors="coerce")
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


def save_studio_csv(
    path: Path, frame: pd.DataFrame, budget: float, credit_mode: bool
) -> pd.DataFrame:
    """Recalculate limits, sort, and persist the studio frame."""
    saved = sort_studio_frame(prepare_studio_save(frame, budget, credit_mode))
    write_dataframe_csv(saved, path)
    return saved
