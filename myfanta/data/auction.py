"""Auction state and persistence, independent of the user interface."""

from collections.abc import Callable
from pathlib import Path

import pandas as pd

from ..constants import CALLED_COLUMNS, CSV_COLUMNS, ROSTER_COLUMNS
from .storage import write_dataframe_csv


class AuctionSaveError(Exception):
    """A save failed; the message describes any unsuccessful rollback."""


def save_auction_lists(
    roster: pd.DataFrame,
    called: pd.DataFrame,
    original_roster: pd.DataFrame,
    roster_path: Path,
    called_path: Path,
    writer: Callable[[pd.DataFrame, Path], None] = write_dataframe_csv,
) -> None:
    try:
        writer(roster, roster_path)
    except (OSError, ValueError) as error:
        raise AuctionSaveError(
            f"Impossibile salvare i giocatori acquistati:\n{error}"
        ) from error
    try:
        writer(called, called_path)
    except (OSError, ValueError) as error:
        try:
            writer(original_roster, roster_path)
        except (OSError, ValueError) as rollback_error:
            raise AuctionSaveError(
                f"Impossibile salvare i giocatori chiamati:\n{error}\n\n"
                "Inoltre non è stato possibile ripristinare i giocatori "
                f"acquistati:\n{rollback_error}"
            ) from error
        raise AuctionSaveError(
            f"Impossibile salvare i giocatori chiamati:\n{error}"
        ) from error


class AuctionSession:
    def __init__(
        self,
        role: str,
        max_slots: int,
        frame: pd.DataFrame,
        roster: pd.DataFrame,
        called: pd.DataFrame | None = None,
    ) -> None:
        self.role = role
        self.max_slots = max_slots
        self.frame = frame.loc[:, CSV_COLUMNS].reset_index(drop=True).copy()
        self.roster = roster.copy()
        self.called = (
            called.loc[:, CALLED_COLUMNS].copy()
            if called is not None
            else pd.DataFrame(columns=CALLED_COLUMNS)
        )
        self.row_ids = list(range(len(self.frame)))
        self.pending_purchases: dict[int, int] = {}
        self.pending_eliminations: dict[int, None] = {}
        self.pending_restorations: set[tuple[str, str]] = set()
        self.saved_once = False

    @staticmethod
    def _player_key(role: str, name: str) -> tuple[str, str]:
        return role.strip().casefold(), name.strip().casefold()

    def row_name(self, row_id: int) -> str:
        return str(self.frame.iloc[self.row_ids.index(row_id)]["Nome"]).strip()

    @property
    def has_unsaved_changes(self) -> bool:
        return bool(
            self.pending_purchases
            or self.pending_eliminations
            or self.pending_restorations
        )

    @property
    def acquired_count(self) -> int:
        return int(self.roster["Ruolo"].eq(self.role).sum()) + len(
            self.pending_purchases
        )

    def acquired_keys(self) -> set[tuple[str, str]]:
        keys = {
            self._player_key(str(role), str(name))
            for role, name in zip(self.roster["Ruolo"], self.roster["Nome"])
        }
        keys.update(
            self._player_key(self.role, self.row_name(row_id))
            for row_id in self.pending_purchases
        )
        return keys

    def is_acquired(
        self, name: str, acquired_keys: set[tuple[str, str]] | None = None
    ) -> bool:
        keys = self.acquired_keys() if acquired_keys is None else acquired_keys
        return self._player_key(self.role, name) in keys

    def _saved_called_keys(self) -> set[tuple[str, str]]:
        return {
            self._player_key(str(role), str(name))
            for role, name in zip(self.called["Ruolo"], self.called["Nome"])
        }

    def eliminated_keys(self) -> set[tuple[str, str]]:
        keys = self._saved_called_keys() - self.pending_restorations
        keys.update(
            self._player_key(self.role, self.row_name(row_id))
            for row_id in self.pending_eliminations
        )
        return keys

    def is_eliminated(
        self, name: str, eliminated_keys: set[tuple[str, str]] | None = None
    ) -> bool:
        keys = self.eliminated_keys() if eliminated_keys is None else eliminated_keys
        return self._player_key(self.role, name) in keys

    def purchase(self, row_id: int, price: int) -> bool:
        name = self.row_name(row_id)
        if (
            not name
            or self.is_acquired(name)
            or self.is_eliminated(name)
            or self.acquired_count >= self.max_slots
            or isinstance(price, bool)
            or not isinstance(price, int)
            or price < 1
        ):
            return False
        self.pending_purchases[row_id] = price
        return True

    def eliminate(self, row_id: int) -> bool:
        name = self.row_name(row_id)
        if not name or self.is_acquired(name) or self.is_eliminated(name):
            return False
        self.pending_eliminations[row_id] = None
        return True

    def restore(self, row_id: int) -> bool:
        name = self.row_name(row_id)
        if not name or self.is_acquired(name) or not self.is_eliminated(name):
            return False
        key = self._player_key(self.role, name)
        if row_id in self.pending_eliminations:
            del self.pending_eliminations[row_id]
        else:
            for pending_id in list(self.pending_eliminations):
                if self._player_key(self.role, self.row_name(pending_id)) == key:
                    del self.pending_eliminations[pending_id]
            if key in self._saved_called_keys():
                self.pending_restorations.add(key)
        return True

    def save(
        self,
        roster_path: Path,
        called_path: Path,
        writer: Callable[[pd.DataFrame, Path], None] = write_dataframe_csv,
    ) -> None:
        purchases = [
            {
                "Ruolo": self.role,
                "Nome": self.row_name(row_id),
                "Spesa": self.pending_purchases[row_id],
            }
            for row_id in self.pending_purchases
        ]
        updated_roster = self.roster.copy()
        if purchases:
            updated_roster = pd.concat(
                [updated_roster, pd.DataFrame(purchases, columns=ROSTER_COLUMNS)],
                ignore_index=True,
            )

        if self.pending_restorations:
            keep_mask = [
                self._player_key(str(role), str(name)) not in self.pending_restorations
                for role, name in zip(self.called["Ruolo"], self.called["Nome"])
            ]
            updated_called = self.called.loc[keep_mask, CALLED_COLUMNS].reset_index(
                drop=True
            )
        else:
            updated_called = self.called.loc[:, CALLED_COLUMNS].copy()

        existing_called_keys = {
            self._player_key(str(role), str(name))
            for role, name in zip(updated_called["Ruolo"], updated_called["Nome"])
        }
        eliminations = []
        for row_id in self.pending_eliminations:
            name = self.row_name(row_id)
            key = self._player_key(self.role, name)
            if key not in existing_called_keys:
                existing_called_keys.add(key)
                eliminations.append({"Ruolo": self.role, "Nome": name})
        if eliminations:
            updated_called = pd.concat(
                [updated_called, pd.DataFrame(eliminations, columns=CALLED_COLUMNS)],
                ignore_index=True,
            )

        save_auction_lists(
            updated_roster,
            updated_called,
            self.roster,
            roster_path,
            called_path,
            writer,
        )

        self.roster = updated_roster
        self.called = updated_called
        self.pending_purchases.clear()
        self.pending_eliminations.clear()
        self.pending_restorations.clear()
        self.saved_once = True
