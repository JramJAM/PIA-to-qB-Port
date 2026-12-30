"""Offline Theme Builder interoperability and upgrade checks using only disposable profiles."""

from decimal import Decimal
import fcntl
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src" / "app"))
import palettes


def sample_pair(name):
    light, dark = name.lower() + "-light", name.lower() + "-dark"
    swatches = [f"#{i * 0x303030:06X}" for i in range(5)]
    roles = {r: palettes.SWATCHES[i % 5] for i, r in enumerate(palettes.ROLES)}
    return [dict(name=name, id=key, appearance=kind, pairedThemeId=other,
                 swatches=dict(zip(palettes.SWATCHES, swatches if kind == "dark" else swatches[::-1])),
                 roles=roles, scrimOpacity=.34)
            for key, other, kind in ((light, dark, "light"), (dark, light, "dark"))]


class PaletteTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        isolated = patch.dict(os.environ, XDG_CONFIG_HOME=temp.name)
        isolated.start()
        self.addCleanup(isolated.stop)
        self.folder = Path(temp.name)
        self.import_file = self.folder / "import.json"
        self.shipped = palettes.BUNDLE
        self.defaults = sample_pair("Sample")
        self.bundle = json.dumps({"themes": self.defaults, "vendor": "sample"}).encode()
        catalog = self.folder / "JAM Themes.json"
        catalog.write_bytes(self.bundle)
        bundle_patch = patch.object(palettes, "BUNDLE", catalog)
        bundle_patch.start()
        self.addCleanup(bundle_patch.stop)
        self.single = dict(self.defaults[0], id="My-ID", name="Example", pairedThemeId="other",
                           extra={"Source": "nested", "preserved": True})

    def test_standalone_catalog_and_inactive_old_library(self):
        folder = palettes.profile()
        folder.mkdir(parents=True)
        old = folder / "color-themes.json"
        old.write_text(json.dumps({"themes": [self.single], "extra": "leave alone"}))
        unrelated = folder.parent / "settings.id"
        unrelated.write_bytes(b"synthetic")
        before = old.read_bytes()
        with patch.object(palettes, "BUNDLE", self.shipped):
            expected = palettes.decode(self.shipped.read_bytes())
            library = palettes.Library()
            self.assertFalse(library.warning)
            self.assertEqual(library.themes, sorted(expected["themes"], key=lambda t: t["name"].casefold()))
            self.assertEqual(library.path, folder / "User Themes.json")
            self.assertFalse(library.path.exists())
            self.assertEqual(library.add(self.shipped), (0, len(expected["themes"])))
            self.assertFalse(library.path.exists())
        palettes.BUNDLE.unlink()
        library.reload()
        self.assertEqual(library.themes, [])
        self.import_file.write_text(json.dumps(self.single))
        self.assertEqual(library.add(self.import_file), (1, 0))
        self.assertEqual(library.themes[0]["id"], "My-ID")
        self.assertFalse(palettes.BUNDLE.exists())
        self.assertEqual(old.read_bytes(), before)
        self.assertEqual(unrelated.read_bytes(), b"synthetic")

    def test_swap_defaults_and_restore(self):
        ten = [t for name in ("One", "Two", "Three", "Four", "Five") for t in sample_pair(name)]
        original = json.dumps({"themes": ten, "vendor": {"value": 1}, "Source": "other"}).encode()
        palettes.BUNDLE.write_bytes(original)
        library = palettes.Library()
        self.assertEqual(len(library.themes), 10)
        self.assertFalse(library.path.exists())
        mine = sample_pair("Amber") + [self.single]
        self.import_file.write_text(json.dumps({"themes": mine}))
        self.assertEqual(library.add(self.import_file), (3, 0))
        self.assertEqual(library.add(self.import_file), (0, 3))
        self.assertEqual(len(library.themes), 13)
        self.assertEqual(palettes.BUNDLE.read_bytes(), original)
        library.choose("theme:My-ID")
        personal = library.path.read_bytes()
        self.assertEqual(json.loads(personal)["themes"], mine)
        library.remove(library.index["one-light"])
        self.assertIsNone(library.partner(library.index["one-dark"]))
        library.remove(library.index["one-dark"])
        self.assertEqual(len(library.themes), 11)
        self.assertEqual(json.loads(palettes.BUNDLE.read_bytes()), {
            "Source": palettes.SOURCE, "vendor": {"value": 1}, "themes": ten[2:]})
        self.assertEqual(library.path.read_bytes(), personal)
        four = sample_pair("Willow") + sample_pair("Birch")
        palettes.BUNDLE.write_text(json.dumps({"themes": four}))
        library.reload()
        self.assertEqual(len(library.themes), 7)
        self.assertEqual([t["name"] for t in library.themes],
                         ["Amber", "Amber", "Birch", "Birch", "Example", "Willow", "Willow"])
        self.assertEqual(library.selection, "theme:My-ID")
        self.assertEqual(library.path.read_bytes(), personal)
        palettes.BUNDLE.write_bytes(original)
        library = palettes.Library()
        self.assertEqual(len(library.themes), 13)
        self.assertIn("one-light", library.index)
        self.assertIn("one-dark", library.index)
        self.assertEqual(library.selected["extra"], self.single["extra"])
        self.assertEqual(library.path.read_bytes(), personal)

    def test_replaced_metadata_color_and_selection(self):
        library = palettes.Library()
        library.choose("theme:sample-dark")
        edited = dict(self.defaults[1], name="Changed", id="Sample-DARK",
                      swatches=dict(self.defaults[1]["swatches"], s1="#123456"))
        palettes.BUNDLE.write_text(json.dumps({"themes": [edited]}))
        library.reload()
        self.assertEqual(library.selected["name"], "Changed")
        self.assertEqual(library.selected["swatches"]["s1"], "#123456")
        self.assertIsNone(library.partner(library.selected))
        palettes.BUNDLE.unlink()
        library.reload()
        self.assertEqual(library.selection, "System")
        self.assertFalse(library.themes)
        self.assertFalse(library.path.exists())
        self.assertFalse(palettes.BUNDLE.exists())

    def test_personal_priority_casefold_and_identical_names(self):
        library = palettes.Library()
        replacement = dict(self.defaults[0], id="SAMPLE-Light", name="Override")
        same_name = dict(self.single, name="Sample")
        self.import_file.write_text(json.dumps({"themes": [replacement, same_name]}))
        self.assertEqual(library.add(self.import_file), (2, 0))
        self.assertEqual(library.add(palettes.BUNDLE), (0, 2))
        self.assertEqual(palettes.BUNDLE.read_bytes(), self.bundle)
        self.assertEqual(len(library.themes), 3)
        self.assertEqual(len(list(library.groups())), 2)
        self.assertEqual(library.index["sample-light"]["name"], "Override")
        library.choose("theme:SAMPLE-Light")
        library.reload()
        self.assertIs(library.owner(library.selected), library.personal)
        self.assertIs(library.owner(library.partner(library.selected)), library.defaults)
        library.remove(library.selected)
        self.assertEqual(library.selection, "System")
        self.assertEqual(library.index["sample-light"]["name"], "Sample")
        self.assertEqual(palettes.BUNDLE.read_bytes(), self.bundle)
        self.assertEqual(json.loads(library.path.read_bytes())["themes"], [same_name])
        library.remove(library.index["my-id"])
        self.assertEqual(json.loads(library.path.read_bytes()), {"Source": palettes.SOURCE, "themes": []})

    def test_bad_bundle_does_not_block_personal_choices(self):
        library = palettes.Library()
        self.import_file.write_text(json.dumps(self.single))
        library.add(self.import_file)
        library.choose("theme:My-ID")
        before = library.path.read_bytes()
        for data in (None, b"invalid", b'{"themes":[{}]}', b'{"themes":[]}'):
            if data is None:
                palettes.BUNDLE.unlink()
            else:
                palettes.BUNDLE.write_bytes(data)
            library = palettes.Library()
            self.assertEqual(bool(library.defaults.error), data in (b"invalid", b'{"themes":[{}]}'))
            self.assertEqual(library.selection, "theme:My-ID")
            self.assertEqual(len(library.themes), 1)
            self.assertEqual(library.path.read_bytes(), before)
        palettes.BUNDLE.write_bytes(b"bad")
        library.reload()
        self.import_file.write_text(json.dumps({"themes": self.defaults}))
        self.assertEqual(library.add(self.import_file), (2, 0))
        library.remove(library.index["sample-dark"])
        self.assertEqual(palettes.BUNDLE.read_bytes(), b"bad")
        self.assertEqual(library.selection, "theme:My-ID")

    def test_stale_windows_and_ownership_change(self):
        first, second = palettes.Library(), palettes.Library()
        self.import_file.write_text(json.dumps(dict(self.defaults[0], name="Override")))
        first.add(self.import_file)
        with self.assertRaises(palettes.CollectionError):
            second.remove(second.index["sample-light"])
        self.assertEqual(palettes.BUNDLE.read_bytes(), self.bundle)
        before = first.path.read_bytes()
        self.import_file.write_text(json.dumps(self.single))
        with self.assertRaises(palettes.CollectionError):
            second.add(self.import_file)
        self.assertEqual(first.path.read_bytes(), before)
        second.reload()
        first.add(self.import_file)
        with self.assertRaises(palettes.CollectionError):
            second.remove(second.index["sample-light"])
        self.assertEqual(len(palettes.Library().personal.document["themes"]), 2)
        palettes.BUNDLE.write_text('{"themes":[]}')
        with self.assertRaises(palettes.CollectionError):
            first.remove(first.index["sample-dark"])
        self.assertEqual(palettes.BUNDLE.read_text(), '{"themes":[]}')

    def test_read_only_files_and_busy_directory(self):
        library = palettes.Library()
        fd = os.open(palettes.BUNDLE.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            with self.assertRaisesRegex(palettes.CollectionError, "busy"):
                library.remove(library.themes[0])
        finally:
            os.close(fd)
        palettes.BUNDLE.chmod(0o444)
        with self.assertRaisesRegex(palettes.CollectionError, "read-only"):
            library.remove(library.themes[0])
        self.assertEqual(palettes.BUNDLE.read_bytes(), self.bundle)
        self.assertFalse(library.path.exists())
        self.import_file.write_text(json.dumps(self.single))
        library.add(self.import_file)
        library.path.chmod(0o444)
        with self.assertRaisesRegex(palettes.CollectionError, "read-only"):
            library.remove(library.index["my-id"])
        palettes.BUNDLE.chmod(0o640)
        library.remove(library.index["sample-light"])
        self.assertEqual(palettes.BUNDLE.stat().st_mode & 0o777, 0o640)
        self.assertEqual(json.loads(library.path.read_bytes())["themes"], [self.single])

    def test_import_metadata_normalization_and_order(self):
        library = palettes.Library()
        library.personal.document["local"] = {"Source": "untouched"}
        first = dict(self.single, sourceOrder=4, description="", schemaVersion=2,
                     treatments={"hover": "old", "pressed": "legacy", "scrimOpacity": 0, "future": "keep"})
        del first["scrimOpacity"]
        second = dict(self.defaults[1], id="Other", pairedThemeId="my-ID", description="   ", scrimOpacity=.48)
        collection = dict(Source="foreign", schemaVersion=2, collectionVersion="old", private="original",
                          themes=[first, self.defaults[0], second])
        raw = json.dumps(collection).encode("utf-8-sig")
        self.import_file.write_bytes(raw)
        self.assertEqual(library.add(self.import_file), (2, 1))
        self.assertEqual(library.add(self.import_file), (0, 3))
        self.assertEqual(self.import_file.read_bytes(), raw)
        saved = json.loads(library.path.read_bytes())
        self.assertEqual(saved["Source"], palettes.SOURCE)
        self.assertEqual(saved["local"], library.personal.document["local"])
        self.assertNotIn("private", saved)
        first, second = library.personal.document["themes"]
        self.assertIs(library.partner(first), second)
        self.assertEqual(first["scrimOpacity"], 0)
        self.assertEqual(first["treatments"], {"future": "keep"})
        self.assertFalse({"sourceOrder", "description", "schemaVersion"}.intersection(first))
        self.assertNotIn("scrimOpacity", second)
        self.assertEqual(second["description"], "   ")
        self.assertEqual(palettes.colors(first)["navigationText"], first["swatches"][first["roles"]["navigationText"]])
        self.assertEqual(len(palettes.colors(first)), 40)
        self.assertEqual(palettes.decode(library.path.read_bytes()), library.personal.document)

    def test_export_and_reimport_all_formats_cross_source(self):
        palettes.BUNDLE.write_text(json.dumps({"themes": self.defaults[:1], "installed": True}))
        library = palettes.Library()
        library.personal.document["extension"] = {"Source": "unrelated", "precise": Decimal("0.123456789123456789")}
        self.import_file.write_text(json.dumps(self.defaults[1]))
        library.add(self.import_file)
        light, dark = library.themes
        for mode in ("whole", "single", "pair"):
            output = self.folder / f"{mode}.json"
            library.export(output, mode, dark)
            raw = output.read_bytes()
            self.assertEqual(raw.count(b'"Source":"https://github.com/JramJAM"'), 1)
            data = palettes.decode(raw)
            self.assertEqual(data["extension"], library.personal.document["extension"])
            self.assertEqual("installed" in data, mode != "single")
            self.assertEqual(data["themes"], {"whole": library.themes, "single": [dark],
                                              "pair": [light, dark]}[mode])
            with self.assertRaises(FileExistsError):
                library.export(output, mode, dark)
        library.export(self.folder, "split", dark)
        light_file, dark_file = self.folder / "Sample Light.json", self.folder / "Sample Dark.json"
        self.assertEqual(json.loads(light_file.read_bytes()),
                         {"Source": palettes.SOURCE, "installed": True, "themes": [self.defaults[0]]})
        self.assertEqual(palettes.decode(dark_file.read_bytes()), library.personal.document)
        library.remove(light)
        library.remove(dark)
        library.add(light_file)
        self.assertIsNone(library.partner(library.themes[-1]))
        library.add(dark_file)
        self.assertEqual(library.partner(library.themes[-1]), light)
        dark_file.unlink()
        with self.assertRaises(FileExistsError):
            library.export(self.folder, "split", library.themes[-1])
        self.assertFalse(dark_file.exists())
        for name in ("../outside", "CON.txt", "abc\\def", "nul", "COM1", "x" * 251):
            with self.assertRaises(ValueError):
                palettes.filename(name)

    def test_exports_cannot_create_either_missing_collection(self):
        palettes.BUNDLE.unlink()
        library = palettes.Library()
        for target in (palettes.BUNDLE, library.path):
            with self.assertRaises(palettes.CollectionError):
                library.export(target, "whole")
            self.assertFalse(target.exists())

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
        self.assertFalse(library.path.exists())
        self.assertEqual(len(library.themes), len(self.defaults))

    def test_corruption_missing_selection_and_external_changes(self):
        library = palettes.Library()
        library.preference.parent.mkdir(parents=True)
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
        self.assertTrue(broken.personal.error)
        self.assertEqual(len(broken.themes), len(self.defaults))
        broken.remove(broken.themes[0])
        self.assertEqual(len(broken.themes), 1)
        with self.assertRaises(ValueError):
            broken.add(palettes.BUNDLE)
        self.assertEqual(library.path.read_bytes(), b"unreadable")

    def test_no_reseed_after_clear_and_no_one_way_or_same_mode_pair(self):
        library = palettes.Library()
        for theme in library.themes:
            library.remove(theme)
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
