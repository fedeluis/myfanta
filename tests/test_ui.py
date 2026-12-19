import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pandas as pd
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import (
    QApplication,
    QDialog,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QStyleOptionViewItem,
)

from myfanta.constants import (
    CALLED_COLUMNS,
    CSV_COLUMNS,
    ELIMINATED_ROW_BACKGROUND,
    ELIMINATED_ROW_FOREGROUND,
    ROSTER_COLUMNS,
    STUDIO_COLUMNS,
)
from myfanta.data.auction import AuctionSession
from myfanta.data.storage import read_called_players, read_player_list
from myfanta.data.studio import read_studio_csv
from myfanta.fileio import atomic_write
from myfanta.paths import ApplicationPaths
from myfanta.settings import FasciaScale, read_config_object
from myfanta.ui.auction import AuctionCsvDialog, player_url
from myfanta.ui.auction_management import AuctionManagementDialog
from myfanta.ui.config_editor import ConfigFileEditorDialog, ConfigFilesDialog
from myfanta.ui.main_window import MyFantaWindow


def setUpModule() -> None:
    global app  # noqa: PLW0603 - keep a single QApplication for the Qt tests
    app = QApplication.instance() or QApplication([])


class AuctionManagementTests(unittest.TestCase):
    def test_remove_confirm_updates_files_and_auction_page(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            config = root / "config"
            config.mkdir()
            (config / "composizione_squadra.json").write_text('{"Portieri": 3}')
            (config / "fasce.json").write_text('{"1": "uno"}')
            (config / "regole_lega.json").write_text('{"budget": 100}')
            paths = ApplicationPaths(config, root / "data")
            paths.data_dir.mkdir()
            pd.DataFrame(
                [["Portieri", "Acquisto vecchio", 10], ["Portieri", "Acquisto", 20]],
                columns=ROSTER_COLUMNS,
            ).to_csv(paths.purchased_players, index=False)
            pd.DataFrame(
                [["Portieri", "Chiamato vecchio"], ["Portieri", "Chiamato"]],
                columns=CALLED_COLUMNS,
            ).to_csv(paths.called_players, index=False)
            window = MyFantaWindow(paths)
            window.auction_button.click()
            observations = {}

            def manage(dialog: AuctionManagementDialog) -> int:
                observations["rows"] = [
                    (dialog.table.item(i, 0).text(), dialog.table.item(i, 1).text())
                    for i in range(dialog.table.rowCount())
                ]
                dialog.table.cellWidget(0, 2).click()
                dialog.table.cellWidget(1, 2).click()
                observations["called_before_save"] = len(
                    pd.read_csv(paths.called_players)
                )
                observations["roster_before_save"] = len(
                    pd.read_csv(paths.purchased_players)
                )
                dialog.confirm_button.click()
                return dialog.result()

            with patch.object(AuctionManagementDialog, "exec", manage):
                window.auction_page.management_button.click()
            self.assertEqual(
                observations["rows"],
                [
                    ("Chiamato", "Chiamato"),
                    ("Chiamato", "Chiamato vecchio"),
                    ("Acquistato", "Acquisto"),
                    ("Acquistato", "Acquisto vecchio"),
                ],
            )
            self.assertEqual(observations["called_before_save"], 2)
            self.assertEqual(observations["roster_before_save"], 2)
            self.assertEqual(
                pd.read_csv(paths.called_players)["Nome"].tolist(), ["Chiamato vecchio"]
            )
            self.assertEqual(
                pd.read_csv(paths.purchased_players)["Nome"].tolist(),
                ["Acquisto vecchio"],
            )
            self.assertIn(
                "10 / 100", window.auction_page.auction_total_spent_label.text()
            )
            self.assertEqual(
                window.auction_page.auction_column_headers["Portieri"].text(),
                "Portieri (1/3)",
            )
            frame = pd.DataFrame(
                [
                    [name, "ABC", 1, 2, 1, 1, 5, "", index]
                    for index, name in enumerate(["Chiamato", "Acquisto"])
                ],
                columns=CSV_COLUMNS,
            )
            session = AuctionSession(
                "Portieri",
                3,
                frame,
                read_player_list(paths.purchased_players, {"Portieri"}),
                read_called_players(paths.called_players, {"Portieri"}),
            )
            self.assertTrue(session.purchase(0, 3))
            self.assertTrue(session.purchase(1, 4))
            auction = AuctionCsvDialog(
                "Portieri",
                3,
                Path("studio.csv"),
                frame,
                read_player_list(paths.purchased_players, {"Portieri"}),
                paths.purchased_players,
                100,
                lambda _: None,
                fascia_scale=window.auction_page.fascia_scale,
                called=read_called_players(paths.called_players, {"Portieri"}),
                called_path=paths.called_players,
            )
            for row in range(2):
                self.assertEqual(auction.table.cellWidget(row, 0).text(), "Acquista")
                self.assertTrue(auction.table.cellWidget(row, 0).isEnabled())

    def test_failed_save_rolls_back_both_lists_and_allows_retry(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            roster_path = Path(temp_dir) / "roster.csv"
            called_path = Path(temp_dir) / "called.csv"
            roster = pd.DataFrame([["Portieri", "Uno", 5]], columns=ROSTER_COLUMNS)
            called = pd.DataFrame([["Portieri", "Due"]], columns=CALLED_COLUMNS)
            roster.to_csv(roster_path, index=False)
            called.to_csv(called_path, index=False)
            dialog = AuctionManagementDialog(roster, called, roster_path, called_path)
            dialog.show()
            dialog.table.cellWidget(0, 2).click()
            dialog.table.cellWidget(0, 2).click()

            def fail_called(path, write):
                if path == called_path:
                    raise OSError("disco pieno")
                atomic_write(path, write)

            with (
                patch(
                    "myfanta.data.storage.atomic_write",
                    side_effect=fail_called,
                ),
                patch("myfanta.ui.auction_management.QMessageBox.critical") as critical,
            ):
                dialog.confirm_button.click()
            critical.assert_called_once()
            self.assertIn("disco pieno", critical.call_args.args[2])
            self.assertTrue(dialog.isVisible())
            self.assertEqual(dialog.table.rowCount(), 0)
            pd.testing.assert_frame_equal(pd.read_csv(roster_path), roster)
            pd.testing.assert_frame_equal(pd.read_csv(called_path), called)
            dialog.confirm_button.click()
            self.assertEqual(dialog.result(), QDialog.DialogCode.Accepted)
            self.assertTrue(pd.read_csv(roster_path).empty)
            self.assertTrue(pd.read_csv(called_path).empty)

    def test_close_without_saving_discards_removals(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            roster_path = Path(temp_dir) / "roster.csv"
            called_path = Path(temp_dir) / "called.csv"
            roster = pd.DataFrame([["Portieri", "Uno", 5]], columns=ROSTER_COLUMNS)
            called = pd.DataFrame([["Portieri", "Due"]], columns=CALLED_COLUMNS)
            roster.to_csv(roster_path, index=False)
            called.to_csv(called_path, index=False)
            for close in ("button", "window"):
                with self.subTest(close=close):
                    dialog = AuctionManagementDialog(
                        roster, called, roster_path, called_path
                    )
                    dialog.show()
                    dialog.table.cellWidget(0, 2).click()
                    dialog.table.cellWidget(0, 2).click()
                    if close == "button":
                        dialog.close_button.click()
                    else:
                        dialog.close()
                    self.assertEqual(dialog.result(), QDialog.DialogCode.Rejected)
                    self.assertFalse(dialog.isVisible())
                    pd.testing.assert_frame_equal(pd.read_csv(roster_path), roster)
                    pd.testing.assert_frame_equal(pd.read_csv(called_path), called)

    def test_removal_targets_only_the_selected_row(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            roster_path = Path(temp_dir) / "roster.csv"
            called_path = Path(temp_dir) / "called.csv"
            roster = pd.DataFrame(
                [["Portieri", "Rossi", 5], ["Difensori", "Rossi", 8]],
                columns=ROSTER_COLUMNS,
            )
            called = pd.DataFrame(
                [["Portieri", "Rossi"], ["Difensori", "Rossi"]],
                columns=CALLED_COLUMNS,
            )
            roster.to_csv(roster_path, index=False)
            called.to_csv(called_path, index=False)
            dialog = AuctionManagementDialog(roster, called, roster_path, called_path)
            dialog.table.cellWidget(0, 2).click()
            dialog.table.cellWidget(1, 2).click()
            dialog.confirm_button.click()
            self.assertEqual(
                pd.read_csv(called_path).to_dict("records"),
                [{"Ruolo": "Portieri", "Nome": "Rossi"}],
            )
            self.assertEqual(
                pd.read_csv(roster_path).to_dict("records"),
                [{"Ruolo": "Portieri", "Nome": "Rossi", "Spesa": 5}],
            )

    def test_empty_list_confirms_without_writing(self) -> None:
        roster = pd.DataFrame(columns=ROSTER_COLUMNS)
        called = pd.DataFrame(columns=CALLED_COLUMNS)
        dialog = AuctionManagementDialog(roster, called, Path("r"), Path("c"))
        with patch("myfanta.ui.auction_management.save_auction_lists") as save:
            dialog.confirm_button.click()
        save.assert_not_called()
        self.assertEqual(dialog.result(), QDialog.DialogCode.Accepted)


class MainWindowTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        config = root / "config"
        config.mkdir()
        (config / "composizione_squadra.json").write_text(
            '{"Portieri": 3, "Difensori": 8, "Centrocampisti": 8, "Attaccanti": 6}',
            encoding="utf-8",
        )
        (config / "fasce.json").write_text(
            json.dumps({str(value): f"fascia {value}" for value in range(1, 13)}),
            encoding="utf-8",
        )
        (config / "regole_lega.json").write_text('{"budget": 500}', encoding="utf-8")
        self.paths = ApplicationPaths(config, root / "data")
        patcher = patch(
            "myfanta.ui.auction.read_fascia_scale",
            return_value=FasciaScale(
                {value: f"fascia {value}" for value in range(1, 13)}
            ),
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def make_window(self) -> MyFantaWindow:
        return MyFantaWindow(self.paths)

    def test_uses_injected_configuration_and_data_paths(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            config = root / "config"
            config.mkdir()
            (config / "composizione_squadra.json").write_text(
                '{"Portieri": 1}', encoding="utf-8"
            )
            (config / "fasce.json").write_text('{"1": "uno"}', encoding="utf-8")
            (config / "regole_lega.json").write_text('{"budget": 25}', encoding="utf-8")
            paths = ApplicationPaths(config, root / "data")
            window = MyFantaWindow(paths)
            window.auction_button.click()
            self.assertEqual(window.auction_page.composition, {"Portieri": 1})
            self.assertEqual(window.pages.currentWidget(), window.auction_page)
            self.assertTrue(paths.purchased_players.exists())
            self.assertTrue(paths.called_players.exists())
            self.assertIn("25", window.auction_page.auction_total_spent_label.text())
            home_button = next(
                button
                for button in window.auction_page.findChildren(QPushButton)
                if button.text() == "Torna alla home"
            )
            home_button.click()
            self.assertEqual(window.pages.currentWidget(), window.home_page)

    def test_home_page_offers_studio_auction_and_config(self) -> None:
        window = self.make_window()
        self.assertEqual(window.studio_button.text(), "Studio")
        self.assertEqual(window.auction_button.text(), "Asta")
        self.assertEqual(window.config_button.text(), "Configurazione")

    def test_auction_page_has_a_column_per_role(self) -> None:
        window = self.make_window()
        self.assertEqual(
            set(window.auction_page.auction_column_headers),
            set(window.auction_page.composition),
        )
        for role, slots in window.auction_page.composition.items():
            self.assertEqual(
                window.auction_page.auction_column_headers[role].text(),
                f"{role} (0/{slots})",
            )

    def test_studio_resumes_and_saves_existing_csv(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "studio.CSV"
            pd.DataFrame(
                [["Giocatore", "ABC", 7, 12, 1, 1, 5, "precedente", 5116]],
                columns=CSV_COLUMNS,
            ).to_csv(path, index=False)
            window = self.make_window()
            with (
                patch(
                    "myfanta.ui.studio_page.QFileDialog.getOpenFileName",
                    return_value=(str(path), ""),
                ) as file_dialog,
                patch("myfanta.ui.studio_page.create_studio_csvs") as create_csvs,
            ):
                window.studio_button.click()

            create_csvs.assert_not_called()
            file_dialog.assert_called_once()
            self.assertIn("*.csv", file_dialog.call_args.args[3])
            self.assertEqual(window.pages.currentWidget(), window.studio_page)
            self.assertEqual(window.studio_page.current_csv, path)
            self.assertEqual(
                window.studio_page.table_model.to_dataframe().loc[0, "Appunti"],
                "precedente",
            )
            index = window.studio_page.table_model.index(
                0, STUDIO_COLUMNS.index("Appunti")
            )
            self.assertTrue(
                window.studio_page.table_model.setData(
                    index, "aggiornato", Qt.ItemDataRole.EditRole
                )
            )
            window.studio_page.save_or_close()
            self.assertEqual(pd.read_csv(path).loc[0, "Appunti"], "aggiornato")

    def test_studio_excel_generates_then_selects_csv(self) -> None:
        for extension in (".xlsx", ".xlsm"):
            with (
                self.subTest(extension=extension),
                tempfile.TemporaryDirectory() as temp_dir,
            ):
                workbook = Path(temp_dir) / f"quotazioni{extension}"
                csv_path = Path(temp_dir) / "MyFanta_Portieri_test.csv"
                pd.DataFrame(
                    [["Giocatore", "ABC", 7, 12, 1, 1, 5, "", 5116]],
                    columns=CSV_COLUMNS,
                ).to_csv(csv_path, index=False)
                window = self.make_window()
                with (
                    patch(
                        "myfanta.ui.studio_page.QFileDialog.getOpenFileName",
                        side_effect=[(str(workbook), ""), (str(csv_path), "")],
                    ) as file_dialog,
                    patch(
                        "myfanta.ui.studio_page.create_studio_csvs",
                        return_value=[csv_path],
                    ) as create_csvs,
                ):
                    window.studio_page.start_studio()

                create_csvs.assert_called_once_with(
                    workbook, window.studio_page.fascia_scale, 500.0
                )
                self.assertEqual(file_dialog.call_count, 2)
                self.assertEqual(file_dialog.call_args.args[2], temp_dir)
                self.assertEqual(window.studio_page.current_csv, csv_path)
                self.assertEqual(window.pages.currentWidget(), window.studio_page)

    def test_studio_invalid_csv_can_be_reselected_or_cancelled(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            invalid_path = Path(temp_dir) / "invalid.csv"
            invalid_path.write_text("invalid\n1\n", encoding="utf-8")
            window = self.make_window()
            with (
                patch(
                    "myfanta.ui.studio_page.QFileDialog.getOpenFileName",
                    side_effect=[(str(invalid_path), ""), ("", "")],
                ) as file_dialog,
                patch("myfanta.ui.studio_page.QMessageBox.critical") as critical,
                patch("myfanta.ui.studio_page.create_studio_csvs") as create_csvs,
            ):
                window.studio_page.start_studio()

            critical.assert_called_once()
            create_csvs.assert_not_called()
            self.assertEqual(file_dialog.call_count, 2)
            self.assertEqual(file_dialog.call_args.args[2], temp_dir)
            self.assertEqual(window.pages.currentWidget(), window.home_page)

    def test_studio_cancel_does_nothing(self) -> None:
        window = self.make_window()
        with (
            patch(
                "myfanta.ui.studio_page.QFileDialog.getOpenFileName",
                return_value=("", ""),
            ),
            patch("myfanta.ui.studio_page.create_studio_csvs") as create_csvs,
        ):
            window.studio_page.start_studio()
        create_csvs.assert_not_called()
        self.assertEqual(window.pages.currentWidget(), window.home_page)

    def test_studio_limit_controls_and_bulk_apply(self) -> None:
        window = self.make_window()
        frame = pd.DataFrame(
            [["Giocatore", "ABC", 7, 12, 1, 1, 4, "", 5116]], columns=CSV_COLUMNS
        )
        window.studio_page.show_studio_csv(Path("studio.csv"), frame, budget=350)
        window.studio_page.table.selectRow(0)
        field = window.studio_page.bulk_massimo_input
        self.assertEqual(field.placeholderText(), "Inserisci percentuale")
        QTest.keyClicks(field, "0,57")
        self.assertEqual(field.text(), "0,5")
        window.studio_page.apply_selected_massimo()
        self.assertEqual(field.text(), "")
        self.assertEqual(
            window.studio_page.table_model.to_dataframe().loc[0, "Massimo"], 0.5
        )
        self.assertEqual(
            window.studio_page.table_model.to_dataframe().loc[0, "Massimo_crediti"], 2
        )
        window.studio_page.limit_mode_combo.setCurrentIndex(1)
        self.assertEqual(field.placeholderText(), "Inserisci crediti")
        self.assertEqual(
            window.studio_page.table_model.headerData(5, Qt.Orientation.Horizontal),
            "Val. massimo",
        )
        QTest.keyClicks(field, "31.5")
        self.assertEqual(field.text(), "315")
        field.clear()
        QTest.keyClicks(field, "12")
        window.studio_page.apply_selected_massimo()
        self.assertEqual(field.text(), "")
        self.assertEqual(
            window.studio_page.table_model.to_dataframe().loc[0, "Massimo_crediti"], 12
        )

    def test_cell_editors_validate_both_modes(self) -> None:
        window = self.make_window()
        frame = pd.DataFrame(
            [["Giocatore", "ABC", 7, 12, 1, 1, 4, "", 5116]], columns=CSV_COLUMNS
        )
        window.studio_page.show_studio_csv(Path("studio.csv"), frame, budget=350)
        index = window.studio_page.table_model.index(0, STUDIO_COLUMNS.index("Massimo"))
        delegate = window.studio_page.table.itemDelegateForColumn(index.column())
        editor = delegate.createEditor(
            window.studio_page.table, QStyleOptionViewItem(), index
        )
        self.assertIsInstance(editor, QLineEdit)
        QTest.keyClicks(editor, "12.57")
        self.assertEqual(editor.text(), "12.5")
        delegate.setModelData(editor, window.studio_page.table_model, index)
        self.assertEqual(
            window.studio_page.table_model.to_dataframe().loc[0, "Massimo"], 12.5
        )
        window.studio_page.limit_mode_combo.setCurrentIndex(1)
        delegate = window.studio_page.table.itemDelegateForColumn(index.column())
        editor = delegate.createEditor(
            window.studio_page.table, QStyleOptionViewItem(), index
        )
        QTest.keyClicks(editor, "350")
        delegate.setModelData(editor, window.studio_page.table_model, index)
        self.assertEqual(
            window.studio_page.table_model.to_dataframe().loc[0, "Massimo"], 100
        )

    def test_auction_displays_saved_credits_not_recomputed(self) -> None:
        frame = pd.DataFrame(
            [["Giocatore", "ABC", 7, 12, 1, 2.5, 9, "", 5116]], columns=CSV_COLUMNS
        )
        roster = pd.DataFrame(columns=["Ruolo", "Nome", "Spesa"])
        dialog = AuctionCsvDialog(
            "Portieri",
            3,
            Path("studio.csv"),
            frame,
            roster,
            Path("roster.csv"),
            1000,
            lambda _: None,
        )
        credit_column = 2 + CSV_COLUMNS.index("Massimo_crediti")
        self.assertEqual(dialog.table.item(0, credit_column).text(), "9")
        self.assertTrue(dialog.table.isColumnHidden(2 + CSV_COLUMNS.index("Massimo")))
        self.assertEqual(
            dialog.table.horizontalHeaderItem(credit_column).text(), "Val. massimo"
        )

    def test_player_urls(self) -> None:
        base = "https://www.fantacalcio.it/serie-a/squadre/"
        cases = [
            (5116, "Martinez Jo.", "Inter", "inter/martinez-jo/5116"),
            (2170, "Milinkovic-Savic V.", "Napoli", "napoli/milinkovic-savic-v/2170"),
            (2517, "De Bruyne", "Napoli", "napoli/de-bruyne/2517"),
            (5792, "Ederson D.S.", "Atalanta", "atalanta/ederson-d-s/5792"),
            ("001", " A... B.! ", "Inter", "inter/a-b/001"),
        ]
        for player_id, name, team, suffix in cases:
            with self.subTest(name=name):
                self.assertEqual(player_url(player_id, name, team), base + suffix)
        for values in [("", "Nome", "Inter"), (1, "...", "Inter"), (1, "Nome", "")]:
            self.assertIsNone(player_url(*values))

    def test_auction_link_tracks_row_after_filter_and_elimination(self) -> None:
        frame = pd.DataFrame(
            [
                ["Martinez Jo.", "Inter", 7, 12, 1, 1, 4, "", "5116"],
                ["De Bruyne", "Napoli", 7, 12, 1, 1, 4, "", "2517"],
                ["Altro", "Napoli", 7, 12, 1, 1, 4, "", ""],
            ],
            columns=CSV_COLUMNS,
        )
        dialog = AuctionCsvDialog(
            "Portieri",
            3,
            Path("studio.csv"),
            frame,
            pd.DataFrame(columns=["Ruolo", "Nome", "Spesa"]),
            Path("giocatori_acquistati.csv"),
            100,
            lambda _: None,
        )
        link_column = 2 + CSV_COLUMNS.index("Appunti")
        self.assertEqual(
            dialog.table.horizontalHeaderItem(link_column + 1).text(), "Appunti"
        )
        self.assertTrue(dialog.table.isColumnHidden(3 + CSV_COLUMNS.index("Id")))
        self.assertFalse(dialog.table.cellWidget(2, link_column).isEnabled())
        dialog.search_input.setText("De Bruyne")
        dialog.delete_row(0)
        with patch("myfanta.ui.auction.QDesktopServices.openUrl") as open_url:
            dialog.table.cellWidget(1, link_column).click()
        self.assertEqual(
            open_url.call_args.args[0].toString(),
            "https://www.fantacalcio.it/serie-a/squadre/napoli/de-bruyne/2517",
        )

    def test_auction_eliminate_restore_and_preserve_studio_csv(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            directory = Path(temp_dir)
            roster_path = directory / "giocatori_acquistati.csv"
            called_path = directory / "giocatori_chiamati.csv"
            studio_path = directory / "MyFanta_Portieri_test.csv"
            frame = pd.DataFrame(
                [
                    ["Rossi", "ABC", 7, 12, 1, 2.5, 9, "", 5116],
                    ["Bianchi", "DEF", 6, 10, 2, 1.5, 5, "", 5117],
                ],
                columns=CSV_COLUMNS,
            )
            frame.to_csv(studio_path, index=False)
            original_studio_csv = studio_path.read_text(encoding="utf-8")
            roster = pd.DataFrame(columns=["Ruolo", "Nome", "Spesa"])
            called = pd.DataFrame(columns=CALLED_COLUMNS)
            dialog = AuctionCsvDialog(
                "Portieri",
                1,
                studio_path,
                frame,
                roster,
                roster_path,
                100,
                lambda _: None,
                called=called,
                called_path=called_path,
            )

            dialog.delete_row(0)
            self.assertEqual(dialog.table.rowCount(), 2)
            self.assertEqual(dialog.table.cellWidget(0, 0).text(), "Ripristina")
            self.assertTrue(dialog.table.cellWidget(0, 0).isEnabled())
            self.assertEqual(dialog.table.cellWidget(0, 1).text(), "Eliminato")
            self.assertFalse(dialog.table.cellWidget(0, 1).isEnabled())
            name_item = dialog.table.item(0, 2 + CSV_COLUMNS.index("Nome"))
            self.assertEqual(
                name_item.background().color(), QColor(ELIMINATED_ROW_BACKGROUND)
            )
            self.assertEqual(
                name_item.foreground().color(), QColor(ELIMINATED_ROW_FOREGROUND)
            )

            dialog.save_or_close()
            self.assertEqual(
                studio_path.read_text(encoding="utf-8"), original_studio_csv
            )
            saved_called = pd.read_csv(called_path, keep_default_na=False)
            self.assertEqual(saved_called["Nome"].tolist(), ["Rossi"])

            # Reopen dialog with saved called list and restore the player
            reopened = AuctionCsvDialog(
                "Portieri",
                1,
                studio_path,
                frame,
                pd.read_csv(roster_path, keep_default_na=False),
                roster_path,
                100,
                lambda _: None,
                called=saved_called,
                called_path=called_path,
            )
            self.assertEqual(reopened.table.cellWidget(0, 0).text(), "Ripristina")
            reopened.table.cellWidget(0, 0).click()
            self.assertEqual(reopened.table.cellWidget(0, 0).text(), "Acquista")
            self.assertEqual(reopened.table.cellWidget(0, 1).text(), "Elimina")
            self.assertTrue(reopened.table.cellWidget(0, 1).isEnabled())
            self.assertNotEqual(
                reopened.table.item(0, 2 + CSV_COLUMNS.index("Nome"))
                .background()
                .color(),
                QColor(ELIMINATED_ROW_BACKGROUND),
            )
            reopened.save_or_close()
            self.assertTrue(pd.read_csv(called_path, keep_default_na=False).empty)

    def test_auction_purchase_save_and_close(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            directory = Path(temp_dir)
            roster_path = directory / "giocatori_acquistati.csv"
            called_path = directory / "giocatori_chiamati.csv"
            studio_path = directory / "studio.csv"
            frame = pd.DataFrame(
                [["Giocatore", "ABC", 7, 12, 1, 2.5, 9, "", 5116]],
                columns=CSV_COLUMNS,
            )
            roster = pd.DataFrame(columns=["Ruolo", "Nome", "Spesa"])
            on_saved = unittest.mock.Mock()
            dialog = AuctionCsvDialog(
                "Portieri",
                1,
                studio_path,
                frame,
                roster,
                roster_path,
                100,
                on_saved,
                called=pd.DataFrame(columns=CALLED_COLUMNS),
                called_path=called_path,
            )
            with patch(
                "myfanta.ui.auction.QInputDialog.getInt", return_value=(12, True)
            ):
                dialog.confirm_purchase(0)
            self.assertFalse(dialog.table.cellWidget(0, 0).isEnabled())
            self.assertEqual(dialog.table.cellWidget(0, 0).text(), "Acquistato")
            self.assertFalse(dialog.table.cellWidget(0, 1).isEnabled())
            self.assertEqual(dialog.table.cellWidget(0, 1).text(), "")
            dialog.save_or_close()
            self.assertEqual(pd.read_csv(roster_path).loc[0, "Spesa"], 12)
            self.assertTrue(called_path.exists())
            self.assertFalse(studio_path.exists())
            on_saved.assert_called_once()
            self.assertEqual(dialog.save_button.text(), "Salva e chiudi")
            dialog.save_or_close()
            self.assertEqual(dialog.result(), QDialog.DialogCode.Accepted)

    def test_auction_open_csv_returns_to_auction_page_after_close(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            config = root / "config"
            config.mkdir()
            (config / "composizione_squadra.json").write_text(
                '{"Portieri": 1}', encoding="utf-8"
            )
            (config / "fasce.json").write_text('{"1": "uno"}', encoding="utf-8")
            (config / "regole_lega.json").write_text('{"budget": 25}', encoding="utf-8")
            data_dir = root / "data"
            data_dir.mkdir()
            csv_path = data_dir / "MyFanta_Portieri_test.csv"
            pd.DataFrame(
                [["Giocatore", "ABC", 7, 12, 1, 1, 5, "", 5116]], columns=CSV_COLUMNS
            ).to_csv(csv_path, index=False)

            window = MyFantaWindow(ApplicationPaths(config, data_dir))
            window.auction_button.click()
            with (
                patch(
                    "myfanta.ui.auction_page.QFileDialog.getOpenFileName",
                    return_value=(str(csv_path), ""),
                ) as file_dialog,
                patch("myfanta.ui.auction_page.AuctionCsvDialog.exec") as exec_dialog,
            ):
                window.auction_page.open_auction_csv("Portieri")

            file_dialog.assert_called_once()
            exec_dialog.assert_called_once()
            self.assertEqual(window.pages.currentWidget(), window.auction_page)

    def test_auction_close_confirms_unsaved_purchase(self) -> None:
        frame = pd.DataFrame(
            [["Giocatore", "ABC", 7, 12, 1, 2.5, 9, "", 5116]],
            columns=CSV_COLUMNS,
        )
        roster = pd.DataFrame(columns=["Ruolo", "Nome", "Spesa"])
        dialog = AuctionCsvDialog(
            "Portieri",
            1,
            Path("studio.csv"),
            frame,
            roster,
            Path("roster.csv"),
            100,
            lambda _: None,
        )
        with patch("myfanta.ui.auction.QInputDialog.getInt", return_value=(12, True)):
            dialog.confirm_purchase(0)
        dialog.show()
        from PyQt6.QtWidgets import QMessageBox

        with patch(
            "myfanta.ui.auction.QMessageBox.question",
            return_value=QMessageBox.StandardButton.No,
        ):
            self.assertFalse(dialog.close())
        with patch(
            "myfanta.ui.auction.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Yes,
        ):
            self.assertTrue(dialog.close())

    def test_saving_in_selected_mode_uses_current_budget(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "MyFanta_Portieri_test.csv"
            frame = pd.DataFrame(
                [["Giocatore", "ABC", 7, 12, 1, 2.5, 9, "", 5116]], columns=CSV_COLUMNS
            )
            window = self.make_window()
            window.studio_page.show_studio_csv(path, frame, budget=350)
            window.studio_page.limit_mode_combo.setCurrentIndex(1)
            with patch("myfanta.ui.studio_page.read_league_budget", return_value=500):
                window.studio_page.save_or_close()
            saved = read_studio_csv(path, window.studio_page.fascia_scale)
            self.assertEqual(saved.loc[0, "Massimo_crediti"], 9)
            self.assertEqual(saved.loc[0, "Massimo"], 1.8)
            roster = pd.DataFrame(columns=["Ruolo", "Nome", "Spesa"])
            dialog = AuctionCsvDialog(
                "Portieri",
                3,
                path,
                saved,
                roster,
                Path(temp_dir) / "roster.csv",
                1000,
                lambda _: None,
            )
            self.assertEqual(
                dialog.table.item(0, 2 + CSV_COLUMNS.index("Massimo_crediti")).text(),
                "9",
            )

    def test_studio_save_and_close_returns_home(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "studio.csv"
            frame = pd.DataFrame(
                [["Giocatore", "ABC", 7, 12, 1, 1, 4, "", 5116]], columns=CSV_COLUMNS
            )
            window = self.make_window()
            window.studio_page.show_studio_csv(path, frame, budget=350)
            self.assertTrue(window.studio_page.save_open_other_button.isHidden())
            window.studio_page.save_button.click()
            self.assertEqual(window.studio_page.save_button.text(), "Salva e chiudi")
            self.assertFalse(window.studio_page.save_open_other_button.isHidden())
            with patch("myfanta.ui.studio_page.QFileDialog.getOpenFileName") as dialog:
                window.studio_page.save_button.click()
            dialog.assert_not_called()
            self.assertEqual(window.pages.currentWidget(), window.home_page)
            self.assertIsNone(window.studio_page.current_csv)
            self.assertIsNone(window.studio_page.table_model)
            self.assertTrue(path.exists())

    def test_studio_save_and_open_other_or_cancel(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            directory = Path(temp_dir)
            first = directory / "MyFanta_Primo.csv"
            second = directory / "MyFanta_Secondo.csv"
            frame = pd.DataFrame(
                [["Giocatore", "ABC", 7, 12, 1, 1, 4, "", 5116]], columns=CSV_COLUMNS
            )
            frame.to_csv(second, index=False)
            window = self.make_window()
            window.studio_page.show_studio_csv(first, frame, budget=350)
            window.studio_page.save_button.click()
            with patch(
                "myfanta.ui.studio_page.QFileDialog.getOpenFileName",
                return_value=(str(second), ""),
            ) as dialog:
                window.studio_page.save_open_other_button.click()
            self.assertEqual(dialog.call_args.args[2], temp_dir)
            self.assertEqual(window.studio_page.current_csv, second)
            self.assertEqual(window.pages.currentWidget(), window.studio_page)
            self.assertEqual(window.studio_page.save_button.text(), "Salva")
            self.assertTrue(window.studio_page.save_open_other_button.isHidden())
            window.studio_page.save_button.click()
            with patch(
                "myfanta.ui.studio_page.QFileDialog.getOpenFileName",
                return_value=("", ""),
            ):
                window.studio_page.save_open_other_button.click()
            self.assertEqual(window.pages.currentWidget(), window.home_page)
            self.assertIsNone(window.studio_page.current_csv)
            self.assertIsNone(window.studio_page.table_model)

    def test_studio_save_controls_handle_edits_and_save_errors(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "studio.csv"
            frame = pd.DataFrame(
                [["Giocatore", "ABC", 7, 12, 1, 1, 4, "", 5116]], columns=CSV_COLUMNS
            )
            window = self.make_window()
            window.studio_page.show_studio_csv(path, frame, budget=350)
            window.studio_page.save_button.click()
            index = window.studio_page.table_model.index(
                0, STUDIO_COLUMNS.index("Appunti")
            )
            window.studio_page.table_model.setData(
                index, "nota", Qt.ItemDataRole.EditRole
            )
            self.assertEqual(window.studio_page.save_button.text(), "Salva")
            self.assertTrue(window.studio_page.save_open_other_button.isHidden())
            window.studio_page.save_button.click()
            self.assertEqual(pd.read_csv(path).loc[0, "Appunti"], "nota")
            with (
                patch(
                    "myfanta.data.studio.write_dataframe_csv",
                    side_effect=OSError("errore"),
                ),
                patch("myfanta.ui.studio_page.QMessageBox.critical") as error,
                patch("myfanta.ui.studio_page.QFileDialog.getOpenFileName") as dialog,
            ):
                window.studio_page.save_open_other_button.click()
            error.assert_called_once()
            dialog.assert_not_called()
            self.assertEqual(window.pages.currentWidget(), window.studio_page)
            self.assertEqual(window.studio_page.current_csv, path)

    def test_bulk_input_clears_after_unsuccessful_apply(self) -> None:
        window = self.make_window()
        frame = pd.DataFrame(
            [["Giocatore", "ABC", 7, 12, 1, 1, 4, "", 5116]], columns=CSV_COLUMNS
        )
        window.studio_page.show_studio_csv(Path("studio.csv"), frame, budget=350)
        QTest.keyClicks(window.studio_page.bulk_massimo_input, "2,5")
        with patch("myfanta.ui.studio_page.QMessageBox.information") as message:
            window.studio_page.apply_selected_massimo()
        message.assert_called_once()
        self.assertEqual(window.studio_page.bulk_massimo_input.text(), "")
        self.assertEqual(
            window.studio_page.table_model.to_dataframe().loc[0, "Massimo"], 1
        )


class ConfigFilesDialogTests(unittest.TestCase):
    def test_lists_config_files_and_reset_auction_button(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_dir = Path(temp_dir)
            (config_dir / "uno_due.test.json").write_text("{}", encoding="utf-8")
            (config_dir / "fasce.json").write_text("{}", encoding="utf-8")

            dialog = ConfigFilesDialog(config_dir)
            labels = sorted(
                button.text() for button in dialog.findChildren(QPushButton)
            )
            self.assertEqual(labels, ["Fasce", "Ripristina asta", "Uno due.test"])
            with patch.object(dialog, "open_editor") as open_editor:
                next(
                    button
                    for button in dialog.findChildren(QPushButton)
                    if button.text() == "Uno due.test"
                ).click()
            open_editor.assert_called_once_with(config_dir / "uno_due.test.json")

    def test_empty_directory_shows_message(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            dialog = ConfigFilesDialog(Path(temp_dir))
            labels = [button.text() for button in dialog.findChildren(QPushButton)]
            self.assertEqual(labels, ["Ripristina asta"])

    def test_reset_auction_deletes_files_after_confirmation(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            config_dir = root / "config"
            data_dir = root / "data"
            config_dir.mkdir()
            data_dir.mkdir()
            paths = ApplicationPaths(config_dir, data_dir)
            paths.purchased_players.write_text("Ruolo,Nome,Spesa\n", encoding="utf-8")
            paths.called_players.write_text("Ruolo,Nome\n", encoding="utf-8")

            dialog = ConfigFilesDialog(config_dir, paths=paths)
            reset_button = next(
                button
                for button in dialog.findChildren(QPushButton)
                if button.text() == "Ripristina asta"
            )
            with patch(
                "myfanta.ui.config_editor.QMessageBox.question",
                return_value=QMessageBox.StandardButton.No,
            ):
                reset_button.click()
            self.assertTrue(paths.purchased_players.exists())
            self.assertTrue(paths.called_players.exists())

            with (
                patch(
                    "myfanta.ui.config_editor.QMessageBox.question",
                    return_value=QMessageBox.StandardButton.Yes,
                ),
                patch("myfanta.ui.config_editor.QMessageBox.information") as info,
            ):
                reset_button.click()
            info.assert_called_once()
            self.assertFalse(paths.purchased_players.exists())
            self.assertFalse(paths.called_players.exists())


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
