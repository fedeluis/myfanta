import math
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

import numpy as np
import pandas as pd

from myfanta.constants import CALLED_COLUMNS, CSV_COLUMNS, ROSTER_COLUMNS
from myfanta.data.auction import AuctionSaveError, AuctionSession
from myfanta.data.storage import (
    read_called_players,
    read_player_list,
    write_dataframe_csv,
)
from myfanta.data.studio import _scale_fvm_for_budget
from myfanta.fileio import atomic_write
from myfanta.formatting import format_credits


def legacy_scale_fvm(values: pd.Series, budget: float) -> list:
    """Reference implementation: the original element-by-element loop."""
    numeric_values = pd.to_numeric(values, errors="raise")
    scaled_values = []
    for value in numeric_values:
        if pd.isna(value):
            scaled_values.append(pd.NA)
            continue
        scaled_value = float(value) * budget / 1000
        if not math.isfinite(scaled_value):
            raise ValueError("non valido")
        scaled_values.append(math.ceil(scaled_value))
    return scaled_values


def as_plain_list(values) -> list:
    return [None if pd.isna(value) else int(value) for value in values]


class ScaleFvmTests(unittest.TestCase):
    def test_matches_legacy_loop(self) -> None:
        values = pd.Series([0, 1, 12.5, 100, 333.33, 999.9, 0.4, 7, 55.55, 1000] * 5)
        for budget in (1, 250, 500, 1000, 777.7):
            with self.subTest(budget=budget):
                result = _scale_fvm_for_budget(values, budget)
                self.assertEqual(
                    as_plain_list(result),
                    as_plain_list(legacy_scale_fvm(values, budget)),
                )
                self.assertTrue(pd.api.types.is_integer_dtype(result.dtype))

    def test_missing_values_stay_missing(self) -> None:
        values = pd.Series([1.5, np.nan, 7, np.nan])
        result = _scale_fvm_for_budget(values, 500)
        self.assertEqual(
            as_plain_list(result), as_plain_list(legacy_scale_fvm(values, 500))
        )
        self.assertEqual(list(result.isna()), [False, True, False, True])

    def test_rejects_non_numeric(self) -> None:
        with self.assertRaisesRegex(ValueError, "FVM"):
            _scale_fvm_for_budget(pd.Series(["abc"]), 500)

    def test_rejects_non_finite(self) -> None:
        with self.assertRaisesRegex(ValueError, "FVM"):
            _scale_fvm_for_budget(pd.Series([np.inf]), 500)


class PlayerListTests(unittest.TestCase):
    def test_creates_header_only_file_when_missing(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "lista.csv"
            frame = read_player_list(path, {"Portieri"})
            self.assertTrue(path.exists())
            self.assertEqual(list(frame.columns), list(ROSTER_COLUMNS))
            self.assertEqual(len(frame), 0)

    def test_roundtrip_and_integer_expenses(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "lista.csv"
            frame = pd.DataFrame(
                [["Portieri", "Rossi", 10], ["Attaccanti", "Bianchi", 25]],
                columns=ROSTER_COLUMNS,
            )
            write_dataframe_csv(frame, path)

            loaded = read_player_list(path, {"Portieri", "Attaccanti"})
            self.assertEqual(loaded["Nome"].tolist(), ["Rossi", "Bianchi"])
            self.assertEqual(loaded["Spesa"].tolist(), [10, 25])
            self.assertTrue(pd.api.types.is_integer_dtype(loaded["Spesa"].dtype))

    def test_decimal_expenses_stay_float(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "lista.csv"
            path.write_text("Ruolo,Nome,Spesa\nPortieri,Rossi,10.5\n", encoding="utf-8")
            loaded = read_player_list(path, {"Portieri"})
            self.assertEqual(loaded["Spesa"].tolist(), [10.5])

    def test_rejects_invalid_content(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "lista.csv"
            cases = (
                ("Ruolo,Nome,Spesa\nFantasmi,Rossi,10\n", "ruoli non presenti"),
                ("Ruolo,Nome,Spesa\nPortieri,Rossi,-3\n", "negativi"),
                ("Ruolo,Nome,Spesa\nPortieri,Rossi,abc\n", "numeri"),
                ("Ruolo,Nome\nPortieri,Rossi\n", "colonne"),
                ("Ruolo,Nome,Spesa\n,Rossi,10\n", "senza ruolo"),
                ("Ruolo,Nome,Spesa\nPortieri,,10\n", "senza nome"),
            )
            for content, message in cases:
                with self.subTest(message=message):
                    path.write_text(content, encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, message):
                        read_player_list(path, {"Portieri"})


class CalledPlayersTests(unittest.TestCase):
    def test_creates_header_only_file_when_missing(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "giocatori_chiamati.csv"
            frame = read_called_players(path, {"Portieri"})
            self.assertTrue(path.exists())
            self.assertEqual(list(frame.columns), list(CALLED_COLUMNS))
            self.assertEqual(len(frame), 0)

    def test_roundtrip_and_invalid_content(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "giocatori_chiamati.csv"
            frame = pd.DataFrame([["Portieri", " Bianchi "]], columns=CALLED_COLUMNS)
            write_dataframe_csv(frame, path)

            loaded = read_called_players(path, {"Portieri"})
            self.assertEqual(loaded["Ruolo"].tolist(), ["Portieri"])
            self.assertEqual(loaded["Nome"].tolist(), ["Bianchi"])

            for content, message in (
                ("Ruolo,Nome\nFantasmi,Rossi\n", "ruoli non presenti"),
                ("Ruolo\nPortieri\n", "colonne"),
                ("Ruolo,Nome\n,Rossi\n", "senza ruolo"),
                ("Ruolo,Nome\nPortieri,\n", "senza nome"),
            ):
                with self.subTest(message=message):
                    path.write_text(content, encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, message):
                        read_called_players(path, {"Portieri"})


class AtomicWriteTests(unittest.TestCase):
    def test_write_failure_preserves_existing_file_and_removes_temporary_file(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "data.csv"
            path.write_text("originale", encoding="utf-8")

            def failing_write(file) -> None:
                file.write("parziale")
                raise OSError("disco pieno")

            with self.assertRaisesRegex(OSError, "disco pieno"):
                atomic_write(path, failing_write)
            self.assertEqual(path.read_text(encoding="utf-8"), "originale")
            self.assertEqual(list(path.parent.iterdir()), [path])


class AuctionSessionTests(unittest.TestCase):
    def make_session(self, called: pd.DataFrame | None = None) -> AuctionSession:
        frame = pd.DataFrame(
            [
                ["Rossi", "ABC", 1, 2, 1, 1, 5, "", 1],
                [" Bianchi ", "ABC", 1, 2, 1, 1, 5, "", 2],
                ["bianchi", "DEF", 1, 2, 1, 1, 5, "", 3],
            ],
            columns=CSV_COLUMNS,
        )
        roster = pd.DataFrame([["Portieri", " ROSSI ", 10]], columns=ROSTER_COLUMNS)
        return AuctionSession("Portieri", 2, frame, roster, called)

    def test_purchase_rejects_duplicates_eliminated_and_full_roster(self) -> None:
        session = self.make_session()
        self.assertFalse(session.purchase(0, 3))
        self.assertTrue(session.eliminate(1))
        self.assertFalse(session.purchase(1, 3))
        self.assertFalse(session.purchase(2, 4))
        self.assertTrue(session.restore(1))
        self.assertFalse(session.has_unsaved_changes)
        self.assertTrue(session.purchase(1, 3))
        self.assertFalse(session.purchase(2, 4))
        self.assertEqual(session.acquired_count, 2)
        self.assertFalse(session.eliminate(1))

    def test_eliminate_restore_and_save_updates_called_players(self) -> None:
        called = pd.DataFrame(
            [["Portieri", "Bianchi"], ["Attaccanti", "Verdi"]],
            columns=CALLED_COLUMNS,
        )
        session = self.make_session(called=called)
        self.assertTrue(session.is_eliminated("Bianchi"))
        self.assertTrue(session.restore(1))
        self.assertFalse(session.is_eliminated("Bianchi"))
        self.assertTrue(session.has_unsaved_changes)

        with tempfile.TemporaryDirectory() as temp_dir:
            roster_path = Path(temp_dir) / "giocatori_acquistati.csv"
            called_path = Path(temp_dir) / "giocatori_chiamati.csv"
            session.save(roster_path, called_path)

            saved_called = read_called_players(called_path, {"Portieri", "Attaccanti"})
            self.assertEqual(saved_called["Ruolo"].tolist(), ["Attaccanti"])
            self.assertEqual(saved_called["Nome"].tolist(), ["Verdi"])
            self.assertFalse(session.has_unsaved_changes)

            self.assertTrue(session.eliminate(1))
            session.save(roster_path, called_path)
            saved_called = read_called_players(called_path, {"Portieri", "Attaccanti"})
            self.assertEqual(
                list(zip(saved_called["Ruolo"], saved_called["Nome"])),
                [("Attaccanti", "Verdi"), ("Portieri", "Bianchi")],
            )

    def test_save_rollback_preserves_pending_changes(self) -> None:
        session = self.make_session()
        session.purchase(1, 3)
        roster_path, called_path = Path("purchased.csv"), Path("called.csv")
        writer = Mock(side_effect=[None, OSError("disco pieno"), None])
        with self.assertRaisesRegex(AuctionSaveError, "disco pieno"):
            session.save(roster_path, called_path, writer)
        self.assertEqual(writer.call_args_list[0].args[1], roster_path)
        self.assertEqual(writer.call_args_list[1].args[1], called_path)
        pd.testing.assert_frame_equal(writer.call_args_list[2].args[0], session.roster)
        self.assertTrue(session.has_unsaved_changes)
        self.assertEqual(session.pending_purchases, {1: 3})

    def test_save_reports_failed_rollback(self) -> None:
        session = self.make_session()
        session.purchase(1, 3)
        writer = Mock(side_effect=[None, OSError("chiamati"), OSError("ripristino")])
        with self.assertRaisesRegex(AuctionSaveError, "ripristino"):
            session.save(Path("purchased.csv"), Path("called.csv"), writer)
        self.assertTrue(session.has_unsaved_changes)

    def test_failed_called_write_restores_roster_on_disk(self) -> None:
        session = self.make_session()
        session.purchase(1, 3)
        with tempfile.TemporaryDirectory() as temp_dir:
            roster_path = Path(temp_dir) / "giocatori_acquistati.csv"
            called_path = Path(temp_dir) / "giocatori_chiamati.csv"
            write_dataframe_csv(session.roster, roster_path)

            def writer(frame: pd.DataFrame, path: Path) -> None:
                if path == called_path:
                    raise OSError("chiamati")
                write_dataframe_csv(frame, path)

            with self.assertRaises(AuctionSaveError):
                session.save(roster_path, called_path, writer)
            restored = pd.read_csv(roster_path, keep_default_na=False)
            pd.testing.assert_frame_equal(restored, session.roster)
            self.assertEqual(session.pending_purchases, {1: 3})

    def test_saves_entries_in_action_order(self) -> None:
        frame = pd.DataFrame(
            [
                [name, "ABC", 1, 2, 1, 1, 5, "", index]
                for index, name in enumerate(["Uno", "Due", "Tre", "Quattro"])
            ],
            columns=CSV_COLUMNS,
        )
        session = AuctionSession(
            "Portieri", 4, frame, pd.DataFrame(columns=ROSTER_COLUMNS)
        )
        session.purchase(1, 1)
        session.purchase(0, 2)
        session.eliminate(3)
        session.eliminate(2)
        with tempfile.TemporaryDirectory() as temp_dir:
            roster_path = Path(temp_dir) / "roster.csv"
            called_path = Path(temp_dir) / "called.csv"
            session.save(roster_path, called_path)
            self.assertEqual(
                read_player_list(roster_path, {"Portieri"})["Nome"].tolist(),
                ["Due", "Uno"],
            )
            self.assertEqual(
                read_called_players(called_path, {"Portieri"})["Nome"].tolist(),
                ["Quattro", "Tre"],
            )

    def test_calling_restored_player_moves_it_to_most_recent(self) -> None:
        called = pd.DataFrame(
            [["Portieri", "Bianchi"], ["Attaccanti", "Verdi"]],
            columns=CALLED_COLUMNS,
        )
        session = self.make_session(called=called)
        session.restore(1)
        session.eliminate(1)
        with tempfile.TemporaryDirectory() as temp_dir:
            session.save(Path(temp_dir) / "roster.csv", Path(temp_dir) / "called.csv")
        self.assertEqual(session.called["Nome"].tolist(), ["Verdi", "Bianchi"])

    def test_restore_duplicate_after_recalling_saved_player(self) -> None:
        called = pd.DataFrame([["Portieri", "Bianchi"]], columns=CALLED_COLUMNS)
        session = self.make_session(called=called)
        self.assertTrue(session.restore(1))
        self.assertTrue(session.eliminate(1))
        self.assertTrue(session.restore(2))
        self.assertFalse(session.is_eliminated("Bianchi"))
        self.assertTrue(session.purchase(2, 7))
        with tempfile.TemporaryDirectory() as temp_dir:
            roster_path = Path(temp_dir) / "roster.csv"
            called_path = Path(temp_dir) / "called.csv"
            session.save(roster_path, called_path)
            self.assertTrue(read_called_players(called_path, {"Portieri"}).empty)
            roster = read_player_list(roster_path, {"Portieri"})
            self.assertEqual(roster["Nome"].tolist(), ["ROSSI", "bianchi"])
            self.assertEqual(roster["Spesa"].tolist(), [10, 7])

    def test_purchase_rejects_non_positive_and_non_integer_prices(self) -> None:
        session = self.make_session()
        for price in (0, -1, 1.5, True, "5"):
            with self.subTest(price=price):
                self.assertFalse(session.purchase(1, price))
                self.assertFalse(session.has_unsaved_changes)
        self.assertTrue(session.purchase(1, 1))

    def test_first_write_failure_does_not_write_called_list(self) -> None:
        session = self.make_session()
        self.assertTrue(session.purchase(1, 3))
        writer = Mock(side_effect=OSError("disco pieno"))
        with self.assertRaisesRegex(AuctionSaveError, "giocatori acquistati"):
            session.save(Path("roster.csv"), Path("called.csv"), writer)
        self.assertEqual(writer.call_count, 1)
        self.assertTrue(session.has_unsaved_changes)
        self.assertFalse(session.saved_once)


class FormatCreditsTests(unittest.TestCase):
    def test_integer_and_decimal_formatting(self) -> None:
        self.assertEqual(format_credits(10), "10")
        self.assertEqual(format_credits(10.0), "10")
        self.assertEqual(format_credits(10.5), "10.5")
        self.assertEqual(format_credits(10.25), "10.25")
        self.assertEqual(format_credits(0), "0")


if __name__ == "__main__":
    unittest.main()
