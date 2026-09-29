import json
import tempfile
import unittest
from pathlib import Path

from myfanta.settings import (
    FasciaScale,
    list_config_files,
    read_config_object,
    read_fascia_scale,
    read_league_budget,
    read_team_composition,
    write_config_object,
)
from myfanta.ui.config_editor import format_config_value, parse_config_value


class ConfigObjectTests(unittest.TestCase):
    def test_write_then_read_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "conf.json"
            data = {"budget": 500, "nome": "Lega", "quota": 1.5, "attiva": True}

            write_config_object(path, data)

            self.assertEqual(read_config_object(path), data)
            self.assertEqual(
                path.read_text(encoding="utf-8"),
                json.dumps(data, ensure_ascii=False, indent=4),
            )

    def test_write_creates_parent_directories(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "sotto" / "conf.json"
            write_config_object(path, {"a": 1})
            self.assertEqual(read_config_object(path), {"a": 1})

    def test_read_rejects_invalid_json(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "conf.json"
            path.write_text("{non valido", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "JSON valido"):
                read_config_object(path)

    def test_read_rejects_non_object(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "conf.json"
            path.write_text("[1, 2]", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "oggetto JSON"):
                read_config_object(path)


class TeamCompositionTests(unittest.TestCase):
    def write(self, directory: str, data: object) -> Path:
        path = Path(directory) / "composizione.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def test_valid_composition(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = self.write(temp_dir, {"Portieri": 3, "Attaccanti": 6})
            self.assertEqual(
                read_team_composition(path), {"Portieri": 3, "Attaccanti": 6}
            )

    def test_rejects_invalid_values(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            for data in (
                {},
                {"Portieri": -1},
                {"Portieri": 1.5},
                {"Portieri": True},
                {"Portieri": "tre"},
            ):
                with self.subTest(data=data):
                    with self.assertRaises(ValueError):
                        read_team_composition(self.write(temp_dir, data))

    def test_default_file_loads(self) -> None:
        composition = read_team_composition()
        self.assertEqual(composition["Portieri"], 3)
        self.assertEqual(composition["Attaccanti"], 6)


class LeagueBudgetTests(unittest.TestCase):
    def test_valid_budget(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "regole.json"
            path.write_text('{"budget": 500}', encoding="utf-8")
            self.assertEqual(read_league_budget(path), 500.0)

    def test_rejects_invalid_budget(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "regole.json"
            for content in (
                "{}",
                '{"budget": 0}',
                '{"budget": -5}',
                '{"budget": "500"}',
                '{"budget": true}',
            ):
                with self.subTest(content=content):
                    path.write_text(content, encoding="utf-8")
                    with self.assertRaises(ValueError):
                        read_league_budget(path)

    def test_default_file_loads(self) -> None:
        self.assertGreater(read_league_budget(), 0)


class FasciaScaleTests(unittest.TestCase):
    def write(self, directory: str, data: object) -> Path:
        path = Path(directory) / "fasce.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def test_valid_scale(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = self.write(temp_dir, {"1": "altro", "12": "top"})
            scale = read_fascia_scale(path)
            self.assertEqual(scale, FasciaScale({1: "altro", 12: "top"}))
            self.assertEqual(scale.values, (1, 12))

    def test_rejects_invalid_scale(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            for data in (
                {},
                {"uno": "altro"},
                {"1.5": "altro"},
                {"01": "altro", "1": "top"},
                {"1": ""},
                {"1": 3},
            ):
                with self.subTest(data=data):
                    with self.assertRaises(ValueError):
                        read_fascia_scale(self.write(temp_dir, data))

    def test_default_file_loads(self) -> None:
        scale = read_fascia_scale()
        self.assertEqual(scale.values, tuple(scale.labels))
        self.assertTrue(scale.values)
        self.assertTrue(all(isinstance(value, int) for value in scale.values))


class ListConfigFilesTests(unittest.TestCase):
    def test_lists_only_json_sorted(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_dir = Path(temp_dir)
            (config_dir / "b.json").write_text("{}", encoding="utf-8")
            (config_dir / "a.json").write_text("{}", encoding="utf-8")
            (config_dir / "c.txt").write_text("testo", encoding="utf-8")
            (config_dir / "sotto").mkdir()
            (config_dir / "sotto" / "d.json").write_text("{}", encoding="utf-8")

            names = [path.name for path in list_config_files(config_dir)]
            self.assertEqual(names, ["a.json", "b.json"])

    def test_missing_directory_returns_empty(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            self.assertEqual(list_config_files(Path(temp_dir) / "assente"), [])

    def test_default_directory_lists_league_files(self) -> None:
        names = [path.name for path in list_config_files()]
        self.assertIn("composizione_squadra.json", names)
        self.assertIn("regole_lega.json", names)
        self.assertIn("fasce.json", names)


class ConfigValueParsingTests(unittest.TestCase):
    def test_parse_config_value(self) -> None:
        self.assertEqual(parse_config_value("500"), 500)
        self.assertEqual(parse_config_value("1.5"), 1.5)
        self.assertIs(parse_config_value("true"), True)
        self.assertEqual(parse_config_value("testo"), "testo")
        self.assertEqual(parse_config_value('"con virgolette"'), "con virgolette")
        self.assertEqual(parse_config_value(""), "")

    def test_format_config_value(self) -> None:
        self.assertEqual(format_config_value("testo"), "testo")
        self.assertEqual(format_config_value(500), "500")
        self.assertEqual(format_config_value(1.5), "1.5")
        self.assertEqual(format_config_value(True), "true")

    def test_format_parse_roundtrip(self) -> None:
        for value in (500, 1.5, True, "testo"):
            with self.subTest(value=value):
                self.assertEqual(parse_config_value(format_config_value(value)), value)


if __name__ == "__main__":
    unittest.main()
