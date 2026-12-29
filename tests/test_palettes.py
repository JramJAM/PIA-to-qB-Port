"""Offline Theme Builder interoperability and upgrade checks using only disposable profiles."""

from copy import deepcopy
from decimal import Decimal
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src" / "app"))
import palettes


class PaletteTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        isolated = patch.dict(os.environ, XDG_CONFIG_HOME=temp.name)
        isolated.start()
        self.addCleanup(isolated.stop)
        self.folder = Path(temp.name)
        self.import_file = self.folder / "import.json"
        self.bundle = palettes.BUNDLE.read_bytes()
        self.defaults = json.loads(self.bundle)["themes"]
        self.single = dict(self.defaults[0], id="My-ID", name="Example", pairedThemeId="other",
                           extra={"Source": "nested", "preserved": True})

    def test_upgrade_once_and_reopen(self):
        legacy = palettes.profile().parent
        legacy.mkdir()
        old_collection = json.dumps({"themes": [self.single]}).encode()
        (legacy / "color-themes.json").write_bytes(old_collection)
        (legacy / "appearance.dat").write_bytes(b"theme:My-ID")
        (legacy / "settings.id").write_bytes(b"synthetic")
        library = palettes.Library()
        self.assertIsNone(library.error)
        self.assertEqual(library.path.read_bytes(), self.bundle)
        self.assertEqual(len(library.themes), 26)
        self.assertEqual([t["name"] for t, _ in library.groups()],
                         ["Strawberry", "Apple", "Orange", "Pineapple", "Chocolate", "Vanilla", "Grape",
                          "Blueberry", "Passion Fruit", "Kiwi", "Dragonfruit", "Banana", "Sky"])
        for left, right in library.groups():
            self.assertIs(library.partner(right), left)
        self.assertEqual(library.selection, "System")
        self.assertIsNone(library.selected)
        library.remove(library.themes[0])
        self.import_file.write_text(json.dumps(self.single))
        self.assertEqual(library.add(self.import_file), (1, 0))
        library.choose("theme:My-ID")
        reopened = palettes.Library()
        self.assertEqual(len(reopened.themes), 26)
        self.assertEqual(reopened.selected["name"], "Example")
        self.assertEqual(reopened.themes[-1]["extra"], self.single["extra"])
        self.assertIsNone(reopened.partner(reopened.themes[0]))
        self.assertEqual(reopened.preference.read_bytes(), b"theme:My-ID")
        self.assertEqual(reopened.add(palettes.BUNDLE), (1, 25))
        self.assertIs(reopened.partner(reopened.themes[0]), reopened.themes[-1])
        reopened.remove(reopened.selected)
        self.assertEqual(palettes.Library().selection, "System")
        self.assertEqual((legacy / "color-themes.json").read_bytes(), old_collection)
        self.assertEqual((legacy / "appearance.dat").read_bytes(), b"theme:My-ID")
        self.assertEqual((legacy / "settings.id").read_bytes(), b"synthetic")
        self.assertEqual(palettes.BUNDLE.read_bytes(), self.bundle)

    def test_import_metadata_normalization_and_order(self):
        library = palettes.Library()
        library.document["local"] = {"Source": "untouched"}
        first = dict(self.single, sourceOrder=4, description="", schemaVersion=2,
                     treatments={"hover": "old", "pressed": "legacy", "scrimOpacity": 0, "future": "keep"})
        del first["scrimOpacity"]
        second = dict(self.defaults[1], id="Other", pairedThemeId="my-ID", description="   ", scrimOpacity=.48)
        collection = dict(Source="foreign", schemaVersion=2, collectionVersion="old", private="original",
                          themes=[first, dict(self.defaults[0], id=self.defaults[0]["id"].upper()), second])
        raw = json.dumps(collection).encode("utf-8-sig")
        self.import_file.write_bytes(raw)
        self.assertEqual(library.add(self.import_file), (2, 1))
        self.assertEqual(library.add(self.import_file), (0, 3))
        self.assertEqual(self.import_file.read_bytes(), raw)
        saved = json.loads(library.path.read_bytes())
        self.assertEqual(saved["Source"], palettes.SOURCE)
        self.assertEqual(saved["local"], library.document["local"])
        self.assertNotIn("private", saved)
        first, second = library.themes[-2:]
        self.assertIs(library.partner(first), second)
        self.assertEqual(first["scrimOpacity"], 0)
        self.assertEqual(first["treatments"], {"future": "keep"})
        self.assertFalse({"sourceOrder", "description", "schemaVersion"}.intersection(first))
        self.assertNotIn("scrimOpacity", second)
        self.assertEqual(second["description"], "   ")
        self.assertEqual(palettes.colors(first)["navigationText"], first["swatches"][first["roles"]["navigationText"]])
        self.assertEqual(len(palettes.colors(first)), 40)
        self.assertEqual(palettes.decode(library.path.read_bytes()), library.document)

    def test_export_and_reimport_all_formats(self):
        library = palettes.Library()
        library.document["extension"] = {"Source": "unrelated", "precise": Decimal("0.123456789123456789")}
        light, dark = library.themes[:2]
        for mode in ("whole", "single", "pair"):
            output = self.folder / f"{mode}.json"
            library.export(output, mode, dark)
            raw = output.read_bytes()
            self.assertEqual(raw.count(b'"Source":"https://github.com/JramJAM"'), 1)
            data = palettes.decode(raw)
            self.assertEqual(data["extension"], library.document["extension"])
            self.assertEqual(data["themes"], {"whole": library.themes, "single": [dark],
                                              "pair": [light, dark]}[mode])
            with self.assertRaises(FileExistsError):
                library.export(output, mode, dark)
        library.export(self.folder, "split", dark)
        light_file, dark_file = self.folder / "Strawberry Light.json", self.folder / "Strawberry Dark.json"
        library.remove(light)
        library.remove(dark)
        library.add(light_file)
        self.assertIsNone(library.partner(library.themes[-1]))
        library.add(dark_file)
        self.assertEqual(library.partner(library.themes[-1]), light)
        dark_file.unlink()
        with self.assertRaises(FileExistsError):
            library.export(self.folder, "split", dark)
        self.assertFalse(dark_file.exists())
        for name in ("../outside", "CON.txt", "abc\\def", "nul", "COM1", "x" * 251):
            with self.assertRaises(ValueError):
                palettes.filename(name)

    def test_invalid_import_is_atomic(self):
        library = palettes.Library()
        bad = [b'{"themes":[],"themes":[]}', b'{"themes":[],"x":"\\ud800"}',
               b'{"themes":[],"x":NaN}', b'{"themes":[],"schemaVersion":2.0}',
               b'{"themes":[],"collectionVersion":""}', b'{"themes":[],"schemaVersion":true}',
               b'{"themes":[],"x":' + b"[" * 64 + b"]" * 64 + b"}"]
        for change in ({"id": " my-id"}, {"id": "MY-ID"}, {"pairedThemeId": " "}, {"description": 123},
                       {"name": ""}, {"appearance": "Dark"}, {"swatches": {}}, {"roles": {}},
                       {"schemaVersion": 3}, {"sourceOrder": True}, {"sourceOrder": 0}, {"treatments": None},
                       {"treatments": {"hover": ""}}, {"treatments": {"scrimOpacity": 2}},
                       {"scrimOpacity": False}, {"scrimOpacity": -1}):
            bad.append(json.dumps({"themes": [self.single, dict(self.defaults[1], **change)]}).encode())
        bad += [json.dumps(self.single).replace("0.34", "1.00000000000000000001").encode()]
        for i, data in enumerate(bad):
            with self.subTest(i=i), self.assertRaises(ValueError):
                self.import_file.write_bytes(data)
                library.add(self.import_file)
        with self.import_file.open("wb") as stream:
            stream.truncate(palettes.MAX_BYTES + 1)
        with self.assertRaises(ValueError):
            library.add(self.import_file)
        self.assertEqual(library.path.read_bytes(), self.bundle)
        self.assertEqual(len(library.themes), 26)

    def test_corruption_missing_selection_and_external_changes(self):
        library = palettes.Library()
        library.preference.write_text("theme:missing")
        reopened = palettes.Library()
        self.assertTrue(reopened.warning)
        self.assertEqual(reopened.selection, "System")
        library.choose("Dark")
        self.assertTrue(library.warning)
        self.assertEqual(library.preference.read_text(), "theme:missing")
        library.path.write_bytes(b"unreadable")
        with self.assertRaises(ValueError):
            library.remove(library.themes[0])
        broken = palettes.Library()
        self.assertTrue(broken.error)
        self.assertFalse(broken.themes)
        with self.assertRaises(ValueError):
            broken.add(palettes.BUNDLE)
        self.assertEqual(library.path.read_bytes(), b"unreadable")

    def test_no_reseed_after_clear_and_no_one_way_or_same_mode_pair(self):
        library = palettes.Library()
        library.path.write_bytes(b'{"themes":[]}')
        library = palettes.Library()
        self.assertFalse(library.themes)
        for alternate in (dict(self.defaults[0], id="Other", pairedThemeId="My-ID"),
                          dict(self.defaults[1], id="Other", pairedThemeId="wrong")):
            self.import_file.write_text(json.dumps({"themes": [self.single, alternate]}))
            library.add(self.import_file)
            self.assertEqual(len(list(library.groups())), 2)
            for item in library.themes:
                self.assertIsNone(library.partner(item))
                library.remove(item)
        self.assertFalse(palettes.Library().themes)


if __name__ == "__main__":
    unittest.main()
