import math
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication

from myfanta.constants import CSV_COLUMNS, POSITION_SHEETS
from myfanta.data.studio import (
    create_studio_csvs,
    credits_from_percent,
    percent_from_credits,
    read_studio_csv,
    save_studio_csv,
    sort_studio_frame,
)
from myfanta.settings import FasciaScale, read_league_budget
from myfanta.ui.models import StudioTableModel

FASCIA_SCALE = FasciaScale(
    {
        1: "altro",
        2: "low cost 2",
        3: "low cost 1",
        4: "jolly 2",
        5: "buono",
        6: "scommessa",
        7: "medio",
        8: "sorpresa",
        9: "jolly 1",
        10: "ottimo",
        11: "semitop",
        12: "top",
    }
)


def setUpModule() -> None:
    global app  # noqa: PLW0603 - keep a single QApplication for Qt model tests
    app = QApplication.instance() or QApplication([])


def make_studio_frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "Nome": ["Giocatore", "Altro"],
            "Id": ["5116", "2170"],
            "Squadra": ["ABC", "DEF"],
            "Qt.A": [7, 8],
            "FVM": [12, 10],
            "Fascia": pd.Categorical(
                [1, 1], categories=FASCIA_SCALE.values, ordered=True
            ),
            "Massimo": [1, 1],
            "Massimo_crediti": [1, 1],
            "Appunti": pd.Series(["", ""], dtype="string"),
        }
    )


class StudioDataTests(unittest.TestCase):
    def test_excel_import_creates_csv_for_each_position(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            workbook_path = Path(temp_dir) / "quotazioni.xlsx"
            with pd.ExcelWriter(workbook_path, engine="openpyxl") as writer:
                for sheet in POSITION_SHEETS:
                    pd.DataFrame([["Riga da ignorare"]]).to_excel(
                        writer, sheet_name=sheet, header=False, index=False
                    )
                    pd.DataFrame(
                        [
                            {
                                "Id": 5116,
                                "Nome": "Giocatore",
                                "Squadra": "ABC",
                                "Qt.A": 7,
                                "FVM": 12.5,
                                "Colonna extra": "da escludere",
                            }
                        ]
                    ).to_excel(writer, sheet_name=sheet, startrow=1, index=False)

            csv_paths = create_studio_csvs(workbook_path, FASCIA_SCALE)

            expected_fvm = math.ceil(12.5 * read_league_budget() / 1000)
            self.assertEqual(len(csv_paths), 4)
            for sheet, csv_path in zip(POSITION_SHEETS, csv_paths):
                self.assertRegex(
                    csv_path.name,
                    rf"^MyFanta_{sheet}_\d{{6}}_\d{{6}}\.csv$",
                )
                frame = read_studio_csv(csv_path, FASCIA_SCALE)
                self.assertEqual(list(frame.columns), list(CSV_COLUMNS))
                self.assertEqual(frame.loc[0, "Nome"], "Giocatore")
                self.assertEqual(frame.loc[0, "Id"], "5116")
                self.assertEqual(frame.loc[0, "Squadra"], "ABC")
                self.assertEqual(frame.loc[0, "Qt.A"], 7)
                self.assertEqual(int(frame.loc[0, "FVM"]), expected_fvm)
                self.assertEqual(int(frame.loc[0, "Fascia"]), 1)
                self.assertEqual(frame.loc[0, "Appunti"], "")
                self.assertEqual(frame.loc[0, "Massimo"], 1)
                self.assertEqual(
                    frame.loc[0, "Massimo_crediti"],
                    credits_from_percent(1, read_league_budget()),
                )

    def test_limit_conversions_round_half_up(self) -> None:
        self.assertEqual(credits_from_percent(2.5, 350), 9)
        self.assertEqual(credits_from_percent(1, 250), 3)
        self.assertEqual(credits_from_percent(100, 9.9), 9)
        self.assertEqual(percent_from_credits(1, 350), 0.3)

    def test_save_prepares_and_sorts_without_mutating_input(self) -> None:
        frame = make_studio_frame()
        frame.loc[1, "Fascia"] = 3
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "studio.csv"
            saved = save_studio_csv(path, frame, 500, credit_mode=False)
            self.assertEqual(saved["Nome"].tolist(), ["Altro", "Giocatore"])
            self.assertEqual(saved["Id"].tolist(), ["2170", "5116"])
            self.assertEqual(saved["Massimo_crediti"].tolist(), [5, 5])
            self.assertEqual(frame["Massimo_crediti"].tolist(), [1, 1])
            self.assertEqual(
                read_studio_csv(path, FASCIA_SCALE)["Nome"].tolist(),
                ["Altro", "Giocatore"],
            )

    def test_import_reports_files_created_before_write_failure(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            workbook_path = Path(temp_dir) / "quotazioni.xlsx"
            with pd.ExcelWriter(workbook_path, engine="openpyxl") as writer:
                for sheet in POSITION_SHEETS:
                    pd.DataFrame([["ignorare"]]).to_excel(
                        writer, sheet_name=sheet, header=False, index=False
                    )
                    pd.DataFrame(
                        [{"Id": 1, "Nome": "A", "Squadra": "B", "Qt.A": 1, "FVM": 2}]
                    ).to_excel(writer, sheet_name=sheet, startrow=1, index=False)
            from myfanta.data.storage import write_dataframe_csv

            calls = 0

            def fail_second(frame: pd.DataFrame, path: Path) -> None:
                nonlocal calls
                calls += 1
                if calls == 2:
                    raise OSError("disco pieno")
                write_dataframe_csv(frame, path)

            with patch(
                "myfanta.data.studio.write_dataframe_csv", side_effect=fail_second
            ):
                with self.assertRaisesRegex(OSError, "File già creati") as error:
                    create_studio_csvs(workbook_path, FASCIA_SCALE)
            created = list(Path(temp_dir).glob("MyFanta_*.csv"))
            self.assertEqual(len(created), 1)
            self.assertIn(str(created[0]), str(error.exception))

    def test_table_model_edits_fascia_massimo_appunti(self) -> None:
        model = StudioTableModel(make_studio_frame(), FASCIA_SCALE)
        headers = [
            model.headerData(column, Qt.Orientation.Horizontal)
            for column in range(model.columnCount())
        ]
        self.assertNotIn("Id", headers)
        fascia_index = model.index(0, 4)
        massimo_index = model.index(0, 5)
        appunti_index = model.index(0, 6)

        self.assertTrue(model.setData(fascia_index, 3, Qt.ItemDataRole.EditRole))
        self.assertEqual(model.data(fascia_index), "low cost 1")
        self.assertTrue(model.setData(fascia_index, 5, Qt.ItemDataRole.EditRole))
        self.assertEqual(model.data(fascia_index), "buono")
        self.assertFalse(model.setData(fascia_index, 13, Qt.ItemDataRole.EditRole))
        self.assertFalse(model.setData(fascia_index, 1.5, Qt.ItemDataRole.EditRole))

        self.assertTrue(model.setData(massimo_index, 1.5, Qt.ItemDataRole.EditRole))
        self.assertEqual(model.to_dataframe().loc[0, "Massimo"], 1.5)
        self.assertFalse(model.setData(massimo_index, 101, Qt.ItemDataRole.EditRole))
        self.assertTrue(model.setData(massimo_index, 0, Qt.ItemDataRole.EditRole))
        self.assertFalse(model.setData(massimo_index, -0.01, Qt.ItemDataRole.EditRole))
        self.assertEqual(
            model.headerData(5, Qt.Orientation.Horizontal), "Perc. massima"
        )

        self.assertTrue(
            model.setData(appunti_index, "Da osservare", Qt.ItemDataRole.EditRole)
        )
        self.assertEqual(model.to_dataframe().loc[0, "Appunti"], "Da osservare")

        self.assertFalse(
            model.setData(model.index(0, 0), "Altro", Qt.ItemDataRole.EditRole)
        )

    def test_apply_value_to_rows(self) -> None:
        model = StudioTableModel(make_studio_frame(), FASCIA_SCALE)

        self.assertTrue(model.apply_value_to_rows([0, 1], "Fascia", 7))
        frame = model.to_dataframe()
        self.assertEqual([int(value) for value in frame["Fascia"]], [7, 7])

        self.assertTrue(model.apply_value_to_rows([0, 1], "Massimo", 25))
        self.assertEqual(model.to_dataframe()["Massimo"].tolist(), [25, 25])

        self.assertTrue(model.apply_value_to_rows([0, 1], "Massimo", 0.5))
        self.assertEqual(model.to_dataframe()["Massimo"].tolist(), [0.5, 0.5])
        self.assertFalse(model.apply_value_to_rows([0], "Massimo", -1))
        self.assertFalse(model.apply_value_to_rows([5], "Fascia", 7))
        self.assertFalse(model.apply_value_to_rows([0], "Nome", "X"))
        self.assertFalse(model.apply_value_to_rows([], "Fascia", 7))

    def test_limit_modes_and_save_use_selected_mode_and_budget(self) -> None:
        model = StudioTableModel(make_studio_frame(), FASCIA_SCALE, budget=350)
        index = model.index(0, 5)
        self.assertTrue(model.setData(index, 2.5))
        self.assertEqual(model.to_dataframe().loc[0, "Massimo_crediti"], 9)
        self.assertFalse(model.setData(index, 2.55))
        model.set_credit_mode(True)
        self.assertEqual(model.headerData(5, Qt.Orientation.Horizontal), "Val. massimo")
        self.assertTrue(model.setData(index, 1))
        self.assertEqual(model.to_dataframe().loc[0, "Massimo"], 0.3)
        self.assertFalse(model.setData(index, 1.5))
        self.assertFalse(model.setData(index, 351))
        self.assertEqual(model.dataframe_for_save(500).loc[0, "Massimo"], 0.2)
        model.set_credit_mode(False)
        self.assertEqual(model.dataframe_for_save(500).loc[0, "Massimo_crediti"], 2)

    def test_csv_import_rejects_invalid_credits(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "studio.csv"
            for value in (-1, 1.5, "abc"):
                with self.subTest(value=value):
                    frame = make_studio_frame()
                    frame["Massimo_crediti"] = value
                    frame.to_csv(path, index=False)
                    with self.assertRaisesRegex(ValueError, "Massimo_crediti"):
                        read_studio_csv(path, FASCIA_SCALE)

    def test_legacy_csv_without_credits_is_rejected(self) -> None:
        legacy_columns = [
            column for column in CSV_COLUMNS if column != "Massimo_crediti"
        ]
        with tempfile.TemporaryDirectory() as temp_dir:
            csv_path = Path(temp_dir) / "MyFanta_Portieri_legacy.csv"
            pd.DataFrame(
                [["Giocatore", "ABC", 7, 12.5, 1, 1, "", 5116]],
                columns=legacy_columns,
            ).to_csv(csv_path, index=False)

            with self.assertRaisesRegex(ValueError, "Massimo_crediti"):
                read_studio_csv(csv_path, FASCIA_SCALE)

    def test_legacy_csv_without_id_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "legacy.csv"
            make_studio_frame().drop(columns="Id").to_csv(path, index=False)
            with self.assertRaisesRegex(ValueError, "Id"):
                read_studio_csv(path, FASCIA_SCALE)

    def test_excel_without_id_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "quotazioni.xlsx"
            with pd.ExcelWriter(path, engine="openpyxl") as writer:
                for sheet in POSITION_SHEETS:
                    pd.DataFrame(
                        [{"Nome": "A", "Squadra": "B", "Qt.A": 1, "FVM": 2}]
                    ).to_excel(writer, sheet_name=sheet, startrow=1, index=False)
            with self.assertRaisesRegex(ValueError, "Id"):
                create_studio_csvs(path, FASCIA_SCALE)
            self.assertEqual(list(Path(temp_dir).glob("MyFanta_*.csv")), [])

    def test_csv_import_rejects_invalid_fascia(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            csv_path = Path(temp_dir) / "MyFanta_Portieri_test.csv"
            for invalid_value in (13, 0, 1.5, "non valida"):
                with self.subTest(fascia=invalid_value):
                    pd.DataFrame(
                        [["Giocatore", "ABC", 7, 12.5, invalid_value, 1, 1, "", 5116]],
                        columns=CSV_COLUMNS,
                    ).to_csv(csv_path, index=False)

                    with self.assertRaisesRegex(ValueError, "Fascia"):
                        read_studio_csv(csv_path, FASCIA_SCALE)

    def test_csv_import_rejects_out_of_range_massimo(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            csv_path = Path(temp_dir) / "MyFanta_Portieri_test.csv"
            for invalid_value in (-0.01, 101):
                with self.subTest(massimo=invalid_value):
                    pd.DataFrame(
                        [["Giocatore", "ABC", 7, 12.5, 1, invalid_value, 1, "", 5116]],
                        columns=CSV_COLUMNS,
                    ).to_csv(csv_path, index=False)

                    with self.assertRaisesRegex(ValueError, "Massimo"):
                        read_studio_csv(csv_path, FASCIA_SCALE)

    def test_csv_import_accepts_zero_and_fractional_massimo(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            csv_path = Path(temp_dir) / "studio.csv"
            pd.DataFrame(
                [
                    ["Giocatore", "ABC", 7, 12, 1, 0, 0, "", 1],
                    ["Altro", "DEF", 8, 10, 1, 0.5, 2, "", 2],
                ],
                columns=CSV_COLUMNS,
            ).to_csv(csv_path, index=False)
            frame = read_studio_csv(csv_path, FASCIA_SCALE)
            self.assertEqual(frame["Massimo"].tolist(), [0, 0.5])

    def test_sort_studio_frame_orders_by_fascia_then_fvm(self) -> None:
        frame = make_studio_frame()
        frame.loc[0, "Fascia"] = 3
        frame.loc[1, "Fascia"] = 9
        extra = pd.DataFrame(
            {
                "Nome": ["Terzo", "Quarto"],
                "Squadra": ["GHI", "JKL"],
                "Qt.A": [5, 4],
                "FVM": [20, 30],
                "Fascia": pd.Categorical(
                    [9, 1], categories=FASCIA_SCALE.values, ordered=True
                ),
                "Massimo": [1, 1],
                "Massimo_crediti": [1, 1],
                "Appunti": pd.Series(["", ""], dtype="string"),
            }
        )
        frame = pd.concat([frame, extra], ignore_index=True)

        sorted_frame = sort_studio_frame(frame)

        self.assertEqual(
            sorted_frame["Nome"].tolist(), ["Terzo", "Altro", "Giocatore", "Quarto"]
        )


if __name__ == "__main__":
    unittest.main()
