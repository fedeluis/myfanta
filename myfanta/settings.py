"""Loading, validation and persistence of the JSON configuration files."""

import json
import math
from dataclasses import dataclass
from pathlib import Path

from .constants import (
    CONFIG_DIR,
    FASCIA_LABELS_PATH,
    LEAGUE_RULES_PATH,
    TEAM_COMPOSITION_PATH,
)
from .fileio import atomic_write


def read_config_object(path: Path) -> dict[str, object]:
    """Read a JSON file and require its top-level value to be an object."""
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ValueError(f"Il file {path} non contiene JSON valido: {error}") from error
    if not isinstance(value, dict):
        raise ValueError(f"Il file {path} deve contenere un oggetto JSON.")
    return value


def write_config_object(path: Path, data: dict[str, object]) -> None:
    """Atomically replace a JSON configuration file with the supplied object."""
    atomic_write(
        path,
        lambda file: file.write(json.dumps(data, ensure_ascii=False, indent=4)),
    )


def list_config_files(config_dir: Path = CONFIG_DIR) -> list[Path]:
    """Return the editable JSON configuration files, sorted by name."""
    if not config_dir.is_dir():
        return []
    return sorted(
        (path for path in config_dir.glob("*.json") if path.is_file()),
        key=lambda path: path.name,
    )


def read_team_composition(
    path: Path = TEAM_COMPOSITION_PATH,
) -> dict[str, int]:
    """Read role names and roster-slot counts from the league configuration."""
    settings = read_config_object(path)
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
    settings = read_config_object(path)
    budget = settings.get("budget")
    if isinstance(budget, bool) or not isinstance(budget, (int, float)):
        raise ValueError(f"Il file {path} deve contenere un valore numerico 'budget'.")

    value = float(budget)
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"Il valore 'budget' in {path} deve essere maggiore di zero.")
    return value


@dataclass(frozen=True)
class FasciaScale:
    """Ordered mapping from Fascia values to their display labels."""

    labels: dict[int, str]

    @property
    def values(self) -> tuple[int, ...]:
        return tuple(self.labels)


def read_fascia_scale(path: Path = FASCIA_LABELS_PATH) -> FasciaScale:
    """Read and validate the Fascia labels from the league configuration."""
    settings = read_config_object(path)
    if not settings:
        raise ValueError(f"Il file {path} non definisce alcuna fascia.")

    labels: dict[int, str] = {}
    for key, label in settings.items():
        try:
            value = int(key)
        except (TypeError, ValueError):
            raise ValueError(
                f"Il file {path} contiene una fascia non valida: {key!r}."
            ) from None
        if value in labels:
            raise ValueError(
                f"Il file {path} contiene la fascia {value} più di una volta."
            )
        if not isinstance(label, str) or not label.strip():
            raise ValueError(
                f"L'etichetta della fascia {value} in {path} deve essere "
                "un testo non vuoto."
            )
        labels[value] = label
    return FasciaScale(labels)
