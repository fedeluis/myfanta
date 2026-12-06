"""Auction state and persistence, independent of the user interface."""

from collections.abc import Callable
from pathlib import Path

import pandas as pd

from ..constants import CSV_COLUMNS, ROSTER_COLUMNS
from .storage import write_dataframe_csv


class AuctionSaveError(Exception):
    """A save failed; the message describes any unsuccessful rollback."""


class AuctionSession:
    def __init__(
        self, role: str, max_slots: int, frame: pd.DataFrame, roster: pd.DataFrame
    ) -> None:
        self.role = role
        self.max_slots = max_slots
        self.frame = frame.loc[:, CSV_COLUMNS].reset_index(drop=True).copy()
        self.roster = roster.copy()
        self.row_ids = list(range(len(self.frame)))
        self.pending_purchases: dict[int, int] = {}
        self.has_unsaved_changes = False
        self.saved_once = False

    @staticmethod
    def _player_key(role: str, name: str) -> tuple[str, str]:
        return role.strip().casefold(), name.strip().casefold()

    def row_name(self, row_id: int) -> str:
        return str(self.frame.iloc[self.row_ids.index(row_id)]["Nome"]).strip()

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

    def purchase(self, row_id: int, price: int) -> bool:
        name = self.row_name(row_id)
        if (
            not name
            or self.is_acquired(name)
            or self.acquired_count >= self.max_slots
            or isinstance(price, bool)
            or not isinstance(price, int)
            or price < 1
        ):
            return False
        self.pending_purchases[row_id] = price
        self.has_unsaved_changes = True
        return True

    def delete(self, row_id: int) -> None:
        position = self.row_ids.index(row_id)
        self.frame = self.frame.drop(self.frame.index[position]).reset_index(drop=True)
        self.row_ids.pop(position)
        self.pending_purchases.pop(row_id, None)
        self.has_unsaved_changes = True

    def save(
        self,
        roster_path: Path,
        csv_path: Path,
        writer: Callable[[pd.DataFrame, Path], None] = write_dataframe_csv,
    ) -> None:
        purchases = [
            {
                "Ruolo": self.role,
                "Nome": self.row_name(row_id),
                "Spesa": self.pending_purchases[row_id],
            }
            for row_id in self.row_ids
            if row_id in self.pending_purchases
        ]
        updated_roster = self.roster.copy()
        if purchases:
            updated_roster = pd.concat(
                [updated_roster, pd.DataFrame(purchases, columns=ROSTER_COLUMNS)],
                ignore_index=True,
            )

        try:
            writer(updated_roster, roster_path)
        except (OSError, ValueError) as error:
            raise AuctionSaveError(
                f"Impossibile salvare la lista giocatori:\n{error}"
            ) from error
        try:
            writer(self.frame, csv_path)
        except (OSError, ValueError) as error:
            try:
                writer(self.roster, roster_path)
            except (OSError, ValueError) as rollback_error:
                raise AuctionSaveError(
                    f"Impossibile salvare il file CSV dei giocatori:\n{error}\n\n"
                    "Inoltre non è stato possibile ripristinare la lista "
                    f"giocatori:\n{rollback_error}"
                ) from error
            raise AuctionSaveError(
                f"Impossibile salvare il file CSV:\n{error}"
            ) from error

        self.roster = updated_roster
        self.pending_purchases.clear()
        self.has_unsaved_changes = False
        self.saved_once = True
