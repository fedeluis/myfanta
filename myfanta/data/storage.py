"""CSV storage helpers, including the purchased- and called-player lists."""

from pathlib import Path

import numpy as np
import pandas as pd

from ..constants import CALLED_COLUMNS, ROSTER_COLUMNS
from ..fileio import atomic_write


def write_dataframe_csv(frame: pd.DataFrame, path: Path) -> None:
    """Atomically replace a CSV file with the supplied dataframe."""
    atomic_write(path, lambda file: frame.to_csv(file, index=False))


def _read_role_name_csv(
    path: Path, columns: tuple[str, ...], valid_roles: set[str]
) -> pd.DataFrame:
    """Read a CSV keyed by (Ruolo, Nome), creating a header-only file if missing."""
    if not path.exists():
        frame = pd.DataFrame(columns=columns)
        write_dataframe_csv(frame, path)
        return frame

    try:
        frame = pd.read_csv(path, keep_default_na=False, dtype=str)
    except pd.errors.EmptyDataError as error:
        raise ValueError(
            f"Il file {path} è vuoto; deve contenere le colonne {', '.join(columns)}."
        ) from error

    missing_columns = [column for column in columns if column not in frame.columns]
    extra_columns = [column for column in frame.columns if column not in columns]
    if missing_columns or extra_columns:
        details = []
        if missing_columns:
            details.append(f"mancano: {', '.join(missing_columns)}")
        if extra_columns:
            details.append(f"non previste: {', '.join(extra_columns)}")
        raise ValueError(
            f"Il file {path} deve contenere solo le colonne "
            f"{', '.join(columns)} ({'; '.join(details)})."
        )

    frame = frame.loc[:, columns].copy()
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
    return frame


def read_called_players(path: Path, valid_roles: set[str]) -> pd.DataFrame:
    """Read the called/eliminated-player list, creating it if needed."""
    return _read_role_name_csv(path, CALLED_COLUMNS, valid_roles)


def read_player_list(path: Path, valid_roles: set[str]) -> pd.DataFrame:
    """Read the purchased-player list, creating its header-only file if needed."""
    frame = _read_role_name_csv(path, ROSTER_COLUMNS, valid_roles)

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
