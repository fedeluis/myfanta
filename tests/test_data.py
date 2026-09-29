import math
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from myfanta.constants import ROSTER_COLUMNS
from myfanta.data.storage import read_player_list, write_dataframe_csv
from myfanta.data.studio import _scale_fvm_for_budget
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
        values = pd.Series(
            [0, 1, 12.5, 100, 333.33, 999.9, 0.4, 7, 55.55, 1000] * 5
        )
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
            path.write_text(
                "Ruolo,Nome,Spesa\nPortieri,Rossi,10.5\n", encoding="utf-8"
            )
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


class FormatCreditsTests(unittest.TestCase):
    def test_integer_and_decimal_formatting(self) -> None:
        self.assertEqual(format_credits(10), "10")
        self.assertEqual(format_credits(10.0), "10")
        self.assertEqual(format_credits(10.5), "10.5")
        self.assertEqual(format_credits(10.25), "10.25")
        self.assertEqual(format_credits(0), "0")


if __name__ == "__main__":
    unittest.main()
