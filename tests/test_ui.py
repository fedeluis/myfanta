import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pandas as pd
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import (
    QApplication, QDialog, QLineEdit, QPushButton, QStyleOptionViewItem
)

from myfanta.constants import CSV_COLUMNS, STUDIO_COLUMNS
from myfanta.data.studio import read_studio_csv
from myfanta.ui.auction import AuctionCsvDialog
from myfanta.settings import read_config_object
from myfanta.ui.config_editor import ConfigFileEditorDialog, ConfigFilesDialog
from myfanta.ui.main_window import MyFantaWindow


def setUpModule() -> None:
    global app  # noqa: PLW0603 - keep a single QApplication for the Qt tests
    app = QApplication.instance() or QApplication([])


class MainWindowTests(unittest.TestCase):
    def test_home_page_offers_studio_auction_and_config(self) -> None:
        window = MyFantaWindow()
        self.assertEqual(window.studio_button.text(), "Studio")
        self.assertEqual(window.auction_button.text(), "Asta")
        self.assertEqual(window.config_button.text(), "Configurazione")

    def test_auction_page_has_a_column_per_role(self) -> None:
        window = MyFantaWindow()
        self.assertEqual(
            set(window.auction_column_headers), set(window.composition)
        )
        for role, slots in window.composition.items():
            self.assertEqual(
                window.auction_column_headers[role].text(), f"{role} (0/{slots})"
            )

    def test_studio_resumes_and_saves_existing_csv(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "studio.CSV"
            pd.DataFrame(
                [["Giocatore", "ABC", 7, 12, 1, 1, 5, "precedente"]],
                columns=CSV_COLUMNS,
            ).to_csv(path, index=False)
            window = MyFantaWindow()
            with patch(
                "myfanta.ui.main_window.QFileDialog.getOpenFileName",
                return_value=(str(path), ""),
            ) as file_dialog, patch(
                "myfanta.ui.main_window.create_studio_csvs"
            ) as create_csvs:
                window.start_studio()

            create_csvs.assert_not_called()
            file_dialog.assert_called_once()
            self.assertIn("*.csv", file_dialog.call_args.args[3])
            self.assertEqual(window.pages.currentWidget(), window.studio_page)
            self.assertEqual(window.current_csv, path)
            self.assertEqual(window.table_model.to_dataframe().loc[0, "Appunti"], "precedente")
            index = window.table_model.index(0, STUDIO_COLUMNS.index("Appunti"))
            self.assertTrue(window.table_model.setData(index, "aggiornato", Qt.ItemDataRole.EditRole))
            window.save_or_close()
            self.assertEqual(pd.read_csv(path).loc[0, "Appunti"], "aggiornato")

    def test_studio_excel_generates_then_selects_csv(self) -> None:
        for extension in (".xlsx", ".xlsm"):
            with self.subTest(extension=extension), tempfile.TemporaryDirectory() as temp_dir:
                workbook = Path(temp_dir) / f"quotazioni{extension}"
                csv_path = Path(temp_dir) / "MyFanta_Portieri_test.csv"
                pd.DataFrame(
                    [["Giocatore", "ABC", 7, 12, 1, 1, 5, ""]],
                    columns=CSV_COLUMNS,
                ).to_csv(csv_path, index=False)
                window = MyFantaWindow()
                with patch(
                    "myfanta.ui.main_window.QFileDialog.getOpenFileName",
                    side_effect=[(str(workbook), ""), (str(csv_path), "")],
                ) as file_dialog, patch(
                    "myfanta.ui.main_window.create_studio_csvs",
                    return_value=[csv_path],
                ) as create_csvs:
                    window.start_studio()

                create_csvs.assert_called_once_with(workbook, window.fascia_scale)
                self.assertEqual(file_dialog.call_count, 2)
                self.assertEqual(file_dialog.call_args.args[2], temp_dir)
                self.assertEqual(window.current_csv, csv_path)
                self.assertEqual(window.pages.currentWidget(), window.studio_page)

    def test_studio_invalid_csv_can_be_reselected_or_cancelled(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            invalid_path = Path(temp_dir) / "invalid.csv"
            invalid_path.write_text("invalid\n1\n", encoding="utf-8")
            window = MyFantaWindow()
            with patch(
                "myfanta.ui.main_window.QFileDialog.getOpenFileName",
                side_effect=[(str(invalid_path), ""), ("", "")],
            ) as file_dialog, patch(
                "myfanta.ui.main_window.QMessageBox.critical"
            ) as critical, patch(
                "myfanta.ui.main_window.create_studio_csvs"
            ) as create_csvs:
                window.start_studio()

            critical.assert_called_once()
            create_csvs.assert_not_called()
            self.assertEqual(file_dialog.call_count, 2)
            self.assertEqual(file_dialog.call_args.args[2], temp_dir)
            self.assertEqual(window.pages.currentWidget(), window.home_page)

    def test_studio_cancel_does_nothing(self) -> None:
        window = MyFantaWindow()
        with patch(
            "myfanta.ui.main_window.QFileDialog.getOpenFileName",
            return_value=("", ""),
        ), patch("myfanta.ui.main_window.create_studio_csvs") as create_csvs:
            window.start_studio()
        create_csvs.assert_not_called()
        self.assertEqual(window.pages.currentWidget(), window.home_page)

    def test_studio_limit_controls_and_bulk_apply(self) -> None:
        window = MyFantaWindow()
        frame = pd.DataFrame(
            [["Giocatore", "ABC", 7, 12, 1, 1, 4, ""]], columns=CSV_COLUMNS
        )
        window.show_studio_csv(Path("studio.csv"), frame, budget=350)
        window.table.selectRow(0)
        field = window.bulk_massimo_input
        self.assertEqual(field.placeholderText(), "Inserisci percentuale")
        QTest.keyClicks(field, "0,57")
        self.assertEqual(field.text(), "0,5")
        window.apply_selected_massimo()
        self.assertEqual(field.text(), "")
        self.assertEqual(window.table_model.to_dataframe().loc[0, "Massimo"], 0.5)
        self.assertEqual(window.table_model.to_dataframe().loc[0, "Massimo_crediti"], 2)
        window.limit_mode_combo.setCurrentIndex(1)
        self.assertEqual(field.placeholderText(), "Inserisci crediti")
        self.assertEqual(window.table_model.headerData(5, Qt.Orientation.Horizontal), "Val. massimo")
        QTest.keyClicks(field, "31.5")
        self.assertEqual(field.text(), "315")
        field.clear()
        QTest.keyClicks(field, "12")
        window.apply_selected_massimo()
        self.assertEqual(field.text(), "")
        self.assertEqual(window.table_model.to_dataframe().loc[0, "Massimo_crediti"], 12)

    def test_cell_editors_validate_both_modes(self) -> None:
        window = MyFantaWindow()
        frame = pd.DataFrame(
            [["Giocatore", "ABC", 7, 12, 1, 1, 4, ""]], columns=CSV_COLUMNS
        )
        window.show_studio_csv(Path("studio.csv"), frame, budget=350)
        index = window.table_model.index(0, STUDIO_COLUMNS.index("Massimo"))
        delegate = window.table.itemDelegateForColumn(index.column())
        editor = delegate.createEditor(window.table, QStyleOptionViewItem(), index)
        self.assertIsInstance(editor, QLineEdit)
        QTest.keyClicks(editor, "12.57")
        self.assertEqual(editor.text(), "12.5")
        delegate.setModelData(editor, window.table_model, index)
        self.assertEqual(window.table_model.to_dataframe().loc[0, "Massimo"], 12.5)
        window.limit_mode_combo.setCurrentIndex(1)
        delegate = window.table.itemDelegateForColumn(index.column())
        editor = delegate.createEditor(window.table, QStyleOptionViewItem(), index)
        QTest.keyClicks(editor, "350")
        delegate.setModelData(editor, window.table_model, index)
        self.assertEqual(window.table_model.to_dataframe().loc[0, "Massimo"], 100)

    def test_auction_displays_saved_credits_not_recomputed(self) -> None:
        frame = pd.DataFrame(
            [["Giocatore", "ABC", 7, 12, 1, 2.5, 9, ""]], columns=CSV_COLUMNS
        )
        roster = pd.DataFrame(columns=["Ruolo", "Nome", "Spesa"])
        dialog = AuctionCsvDialog(
            "Portieri", 3, Path("studio.csv"), frame, roster, Path("roster.csv"),
            1000, lambda _: None,
        )
        credit_column = 2 + CSV_COLUMNS.index("Massimo_crediti")
        self.assertEqual(dialog.table.item(0, credit_column).text(), "9")
        self.assertTrue(dialog.table.isColumnHidden(2 + CSV_COLUMNS.index("Massimo")))
        self.assertEqual(dialog.table.horizontalHeaderItem(credit_column).text(), "Val. massimo")

    def test_saving_in_selected_mode_uses_current_budget(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "MyFanta_Portieri_test.csv"
            frame = pd.DataFrame(
                [["Giocatore", "ABC", 7, 12, 1, 2.5, 9, ""]], columns=CSV_COLUMNS
            )
            window = MyFantaWindow()
            window.show_studio_csv(path, frame, budget=350)
            window.limit_mode_combo.setCurrentIndex(1)
            with patch("myfanta.ui.main_window.read_league_budget", return_value=500):
                window.save_or_close()
            saved = read_studio_csv(path)
            self.assertEqual(saved.loc[0, "Massimo_crediti"], 9)
            self.assertEqual(saved.loc[0, "Massimo"], 1.8)
            roster = pd.DataFrame(columns=["Ruolo", "Nome", "Spesa"])
            dialog = AuctionCsvDialog(
                "Portieri", 3, path, saved, roster, Path(temp_dir) / "roster.csv",
                1000, lambda _: None,
            )
            self.assertEqual(
                dialog.table.item(0, 2 + CSV_COLUMNS.index("Massimo_crediti")).text(),
                "9",
            )

    def test_studio_save_and_close_returns_home(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "studio.csv"
            frame = pd.DataFrame(
                [["Giocatore", "ABC", 7, 12, 1, 1, 4, ""]], columns=CSV_COLUMNS
            )
            window = MyFantaWindow()
            window.show_studio_csv(path, frame, budget=350)
            self.assertTrue(window.save_open_other_button.isHidden())
            window.save_button.click()
            self.assertEqual(window.save_button.text(), "Salva e chiudi")
            self.assertFalse(window.save_open_other_button.isHidden())
            with patch("myfanta.ui.main_window.QFileDialog.getOpenFileName") as dialog:
                window.save_button.click()
            dialog.assert_not_called()
            self.assertEqual(window.pages.currentWidget(), window.home_page)
            self.assertIsNone(window.current_csv)
            self.assertIsNone(window.table_model)
            self.assertTrue(path.exists())

    def test_studio_save_and_open_other_or_cancel(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            directory = Path(temp_dir)
            first = directory / "MyFanta_Primo.csv"
            second = directory / "MyFanta_Secondo.csv"
            frame = pd.DataFrame(
                [["Giocatore", "ABC", 7, 12, 1, 1, 4, ""]], columns=CSV_COLUMNS
            )
            frame.to_csv(second, index=False)
            window = MyFantaWindow()
            window.show_studio_csv(first, frame, budget=350)
            window.save_button.click()
            with patch(
                "myfanta.ui.main_window.QFileDialog.getOpenFileName",
                return_value=(str(second), ""),
            ) as dialog:
                window.save_open_other_button.click()
            self.assertEqual(dialog.call_args.args[2], temp_dir)
            self.assertEqual(window.current_csv, second)
            self.assertEqual(window.pages.currentWidget(), window.studio_page)
            self.assertEqual(window.save_button.text(), "Salva")
            self.assertTrue(window.save_open_other_button.isHidden())
            window.save_button.click()
            with patch(
                "myfanta.ui.main_window.QFileDialog.getOpenFileName",
                return_value=("", ""),
            ):
                window.save_open_other_button.click()
            self.assertEqual(window.pages.currentWidget(), window.home_page)
            self.assertIsNone(window.current_csv)
            self.assertIsNone(window.table_model)

    def test_studio_save_controls_handle_edits_and_save_errors(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "studio.csv"
            frame = pd.DataFrame(
                [["Giocatore", "ABC", 7, 12, 1, 1, 4, ""]], columns=CSV_COLUMNS
            )
            window = MyFantaWindow()
            window.show_studio_csv(path, frame, budget=350)
            window.save_button.click()
            index = window.table_model.index(0, STUDIO_COLUMNS.index("Appunti"))
            window.table_model.setData(index, "nota", Qt.ItemDataRole.EditRole)
            self.assertEqual(window.save_button.text(), "Salva")
            self.assertTrue(window.save_open_other_button.isHidden())
            window.save_button.click()
            self.assertEqual(pd.read_csv(path).loc[0, "Appunti"], "nota")
            with patch(
                "myfanta.ui.main_window.write_dataframe_csv",
                side_effect=OSError("errore"),
            ), patch("myfanta.ui.main_window.QMessageBox.critical") as error, patch(
                "myfanta.ui.main_window.QFileDialog.getOpenFileName"
            ) as dialog:
                window.save_open_other_button.click()
            error.assert_called_once()
            dialog.assert_not_called()
            self.assertEqual(window.pages.currentWidget(), window.studio_page)
            self.assertEqual(window.current_csv, path)

    def test_bulk_input_clears_after_unsuccessful_apply(self) -> None:
        window = MyFantaWindow()
        frame = pd.DataFrame(
            [["Giocatore", "ABC", 7, 12, 1, 1, 4, ""]], columns=CSV_COLUMNS
        )
        window.show_studio_csv(Path("studio.csv"), frame, budget=350)
        QTest.keyClicks(window.bulk_massimo_input, "2,5")
        with patch("myfanta.ui.main_window.QMessageBox.information") as message:
            window.apply_selected_massimo()
        message.assert_called_once()
        self.assertEqual(window.bulk_massimo_input.text(), "")
        self.assertEqual(window.table_model.to_dataframe().loc[0, "Massimo"], 1)


class ConfigFilesDialogTests(unittest.TestCase):
    def test_lists_config_files_as_buttons(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_dir = Path(temp_dir)
            (config_dir / "uno_due.test.json").write_text("{}", encoding="utf-8")
            (config_dir / "fasce.json").write_text("{}", encoding="utf-8")

            dialog = ConfigFilesDialog(config_dir)
            labels = sorted(
                button.text()
                for button in dialog.findChildren(QPushButton)
            )
            self.assertEqual(labels, ["Fasce", "Uno due.test"])
            with patch.object(dialog, "open_editor") as open_editor:
                next(
                    button for button in dialog.findChildren(QPushButton)
                    if button.text() == "Uno due.test"
                ).click()
            open_editor.assert_called_once_with(config_dir / "uno_due.test.json")

    def test_empty_directory_shows_message(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            dialog = ConfigFilesDialog(Path(temp_dir))
            labels = [button.text() for button in dialog.findChildren(QPushButton)]
            self.assertEqual(labels, [])


class ConfigFileEditorDialogTests(unittest.TestCase):
    def make_dialog(self, directory: str, data: dict) -> ConfigFileEditorDialog:
        path = Path(directory) / "conf.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return ConfigFileEditorDialog(path)

    def test_loads_existing_pairs(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            dialog = self.make_dialog(temp_dir, {"budget": 500, "nome": "Lega"})

            self.assertEqual(dialog.table.rowCount(), 2)
            self.assertEqual(dialog.table.item(0, 0).text(), "budget")
            self.assertEqual(dialog.table.item(0, 1).text(), "500")
            self.assertEqual(dialog.table.item(1, 0).text(), "nome")
            self.assertEqual(dialog.table.item(1, 1).text(), "Lega")

    def test_save_modifies_and_adds_pairs(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "conf.json"
            dialog = self.make_dialog(temp_dir, {"budget": 500})

            dialog.table.item(0, 1).setText("600")
            dialog.add_row()
            dialog.table.item(1, 0).setText("nuova")
            dialog.table.item(1, 1).setText("valore")
            dialog.save()

            self.assertEqual(dialog.result(), QDialog.DialogCode.Accepted)
            self.assertEqual(
                read_config_object(path), {"budget": 600, "nuova": "valore"}
            )

    def test_save_rejects_duplicate_and_empty_keys(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "conf.json"
            original = {"a": 1}
            dialog = self.make_dialog(temp_dir, original)

            dialog.add_row()
            dialog.table.item(1, 0).setText("a")
            dialog.table.item(1, 1).setText("2")

            import unittest.mock

            with unittest.mock.patch(
                "myfanta.ui.config_editor.QMessageBox.warning"
            ) as warning:
                dialog.save()
            warning.assert_called_once()
            self.assertEqual(read_config_object(path), original)

            dialog.table.item(1, 0).setText("")
            with unittest.mock.patch(
                "myfanta.ui.config_editor.QMessageBox.warning"
            ) as warning:
                dialog.save()
            warning.assert_called_once()
            self.assertEqual(read_config_object(path), original)

    def test_value_types_are_preserved(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "conf.json"
            dialog = self.make_dialog(temp_dir, {"intero": 1, "testo": "x"})

            dialog.table.item(0, 1).setText("2.5")
            dialog.table.item(1, 1).setText("42")
            dialog.save()

            self.assertEqual(read_config_object(path), {"intero": 2.5, "testo": 42})


if __name__ == "__main__":
    unittest.main()
