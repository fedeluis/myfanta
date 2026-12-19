"""Shared constants: column layouts, filesystem paths and UI values."""

from pathlib import Path

POSITION_SHEETS = ("Portieri", "Difensori", "Centrocampisti", "Attaccanti")
PLAYER_COLUMNS = ("Nome", "Squadra", "Qt.A", "FVM")
STUDIO_COLUMNS = (*PLAYER_COLUMNS, "Fascia", "Massimo", "Appunti")
CSV_COLUMNS = (*PLAYER_COLUMNS, "Fascia", "Massimo", "Massimo_crediti", "Appunti", "Id")
ROSTER_COLUMNS = ("Ruolo", "Nome", "Spesa")
CALLED_COLUMNS = ("Ruolo", "Nome")

PROJECT_DIR = Path(__file__).resolve().parent.parent
CONFIG_DIR = PROJECT_DIR / "conf"
TEAM_COMPOSITION_PATH = CONFIG_DIR / "composizione_squadra.json"
LEAGUE_RULES_PATH = CONFIG_DIR / "regole_lega.json"
FASCIA_LABELS_PATH = CONFIG_DIR / "fasce.json"
DATA_DIR = PROJECT_DIR / "data"
PURCHASED_PLAYERS_PATH = DATA_DIR / "giocatori_acquistati.csv"
CALLED_PLAYERS_PATH = DATA_DIR / "giocatori_chiamati.csv"

MIN_MAXIMO_PERCENT = 0
MAX_MAXIMO_PERCENT = 100
FVM_SOURCE_BUDGET = 1000

PURCHASED_ROW_BACKGROUND = "#556B2F"
PURCHASED_ROW_FOREGROUND = "#FFFFFF"
ELIMINATED_ROW_BACKGROUND = "#C62828"
ELIMINATED_ROW_FOREGROUND = "#FFFFFF"
