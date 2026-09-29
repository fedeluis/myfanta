import json
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication, QDialog, QPushButton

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


class ConfigFilesDialogTests(unittest.TestCase):
    def test_lists_config_files_as_buttons(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_dir = Path(temp_dir)
            (config_dir / "uno.json").write_text("{}", encoding="utf-8")
            (config_dir / "due.json").write_text("{}", encoding="utf-8")

            dialog = ConfigFilesDialog(config_dir)
            labels = sorted(
                button.text()
                for button in dialog.findChildren(QPushButton)
                if button.text().endswith(".json")
            )
            self.assertEqual(labels, ["due.json", "uno.json"])

    def test_empty_directory_shows_message(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            dialog = ConfigFilesDialog(Path(temp_dir))
            json_buttons = [
                button
                for button in dialog.findChildren(QPushButton)
                if button.text().endswith(".json")
            ]
            self.assertEqual(json_buttons, [])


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
