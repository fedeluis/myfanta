"""CSV storage helpers, including the purchased-player list."""

from pathlib import Path

import numpy as np
import pandas as pd

from ..constants import ROSTER_COLUMNS
from ..fileio import atomic_write


def write_dataframe_csv(frame: pd.DataFrame, path: Path) -> None:
    """Atomically replace a CSV file with the supplied dataframe."""
    atomic_write(path, lambda file: frame.to_csv(file, index=False))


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

    missing_columns = [
        column for column in ROSTER_COLUMNS if column not in frame.columns
    ]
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
        raise ValueError(
            f"La colonna Spesa in {path} deve contenere numeri."
        ) from error
    if not bool(np.isfinite(expenses.to_numpy()).all()):
        raise ValueError(f"La colonna Spesa in {path} contiene valori non validi.")
    if expenses.lt(0).any():
        raise ValueError(
            f"La colonna Spesa in {path} non può contenere valori negativi."
        )

    if expenses.mod(1).eq(0).all():
        frame["Spesa"] = expenses.astype("int64")
    else:
        frame["Spesa"] = expenses
    return frame
