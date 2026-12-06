"""Application filesystem locations."""

from dataclasses import dataclass
from pathlib import Path

from .constants import CONFIG_DIR, DATA_DIR


@dataclass(frozen=True)
class ApplicationPaths:
    config_dir: Path = CONFIG_DIR
    data_dir: Path = DATA_DIR

    @property
    def team_composition(self) -> Path:
        return self.config_dir / "composizione_squadra.json"

    @property
    def league_rules(self) -> Path:
        return self.config_dir / "regole_lega.json"

    @property
    def fascia_labels(self) -> Path:
        return self.config_dir / "fasce.json"

    @property
    def player_list(self) -> Path:
        return self.data_dir / "lista_giocatori.csv"
