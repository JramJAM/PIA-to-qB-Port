"""Offline Theme Builder interoperability and upgrade checks using only disposable profiles."""

from decimal import Decimal
import hashlib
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


def fingerprint(theme):
    return hashlib.sha256(theme["id"].casefold().encode()).hexdigest()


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

    def test_standalone_catalog(self):
        with patch.object(palettes, "BUNDLE", self.shipped):
            expected = palettes.decode(self.shipped.read_bytes())
            library = palettes.Library()
            self.assertIsNone(library.error)
            self.assertIsNone(library.warning)
            self.assertEqual(library.themes, expected["themes"])
            self.assertEqual(library.offered, set(map(fingerprint, library.themes)))

    def test_replacement_collision_partial_pair_and_clear(self):
        library = palettes.Library()
        library.remove(library.themes[0])
        self.import_file.write_text(json.dumps(self.single))
        library.add(self.import_file)
        library.choose("theme:My-ID")
        original = json.loads(library.path.read_bytes())
        original["themes"][0]["name"] = "Edited"
        original["local"] = {"preserve": True}
        library.path.write_text(json.dumps(original))

        pair = sample_pair("New")
        collision = dict(self.single, id="MY-id", name="Different")
        catalog = [dict(t, id=t["id"].upper()) for t in self.defaults] + [collision] + pair
        palettes.BUNDLE.write_text(json.dumps({"themes": catalog, "vendor": "changed",
                                               "piaOfferedThemeIds": ["invalid"]}))
        updated = palettes.Library()
        self.assertIsNone(updated.error)
        saved = json.loads(updated.path.read_bytes())
        self.assertEqual(saved["themes"], original["themes"] + pair)
        self.assertEqual(saved["vendor"], "sample")
        self.assertEqual(saved["local"], original["local"])
        self.assertEqual(saved["piaOfferedThemeIds"], sorted(map(fingerprint, catalog)))
        self.assertEqual(updated.selection, "theme:My-ID")
        self.assertIsNone(updated.partner(updated.themes[0]))
        self.assertIs(updated.partner(updated.themes[-1]), updated.themes[-2])
        with patch.object(palettes, "_save", side_effect=AssertionError("Unneeded rewrite")):
            self.assertEqual(palettes.Library().document, updated.document)
        for theme in updated.themes:
            updated.remove(theme)
        palettes.BUNDLE.write_text('{"themes":[]}')
        self.assertFalse(palettes.Library().themes)
        palettes.BUNDLE.write_text(json.dumps({"themes": catalog}))
        self.assertFalse(palettes.Library().themes)
        palettes.BUNDLE.write_text(json.dumps({"themes": catalog + sample_pair("Future")[:1]}))
        self.assertEqual([t["id"] for t in palettes.Library().themes], ["future-light"])

    def test_removed_id_uses_same_case_matching_as_library(self):
        palettes.BUNDLE.write_text(json.dumps({"themes": [dict(self.single, id="Straße")]}))
        library = palettes.Library()
        library.remove(library.themes[0])
        palettes.BUNDLE.write_text(json.dumps({"themes": [dict(self.single, id="STRASSE")]}))
        self.assertFalse(palettes.Library().themes)

    def test_pre_tracking_profile_with_already_expanded_bundle(self):
        old = self.folder / "legacy.sha256"
        old.write_text("\n".join(map(fingerprint, self.defaults)))
        path = palettes.profile() / "color-themes.json"
        path.parent.mkdir(parents=True)
        path.write_bytes(b'{"themes":[],"extension":1}')
        new = sample_pair("Added")
        palettes.BUNDLE.write_text(json.dumps({"themes": self.defaults + new}))
        with patch.object(palettes, "LEGACY_IDS", old):
            migrated = palettes.Library()
            self.assertIsNone(migrated.error)
            self.assertEqual(json.loads(path.read_bytes())["themes"], new)
            self.assertEqual(migrated.document["extension"], 1)
            old.unlink()
            reopened = palettes.Library()
            self.assertIsNone(reopened.error)
            self.assertEqual(reopened.document, migrated.document)

    def test_bad_bundle_recovery_and_private_metadata(self):
        palettes.BUNDLE.unlink()
        fresh = palettes.Library()
        self.assertTrue(fresh.warning)
        self.assertFalse(fresh.path.exists())
        palettes.BUNDLE.write_text(json.dumps({"themes": self.defaults, "piaOfferedThemeIds": ["f" * 64]}))
        library = palettes.Library()
        self.assertEqual(library.offered, set(map(fingerprint, self.defaults)))
        library.choose("theme:sample-dark")
        for data in (None, b"invalid", b'{"themes":[{}]}'):
            if data is None:
                palettes.BUNDLE.unlink()
            else:
                palettes.BUNDLE.write_bytes(data)
            before = library.path.read_bytes()
            library = palettes.Library()
            self.assertTrue(library.warning)
            self.assertIsNone(library.error)
            self.assertEqual(library.selection, "theme:sample-dark")
            self.assertEqual(library.path.read_bytes(), before)
        library.remove(library.themes[0])
        palettes.BUNDLE.write_text(json.dumps({"themes": self.defaults + sample_pair("Restored")}))
        restored = palettes.Library()
        self.assertIsNone(restored.warning)
        self.assertEqual([t["id"] for t in restored.themes], ["sample-dark", "restored-light", "restored-dark"])

    def test_invalid_history_cannot_be_overwritten(self):
        library = palettes.Library()
        for invalid in (None, {}, "string", [False], ["bad"], ["g" * 64]):
            raw = json.dumps({"themes": [], "piaOfferedThemeIds": invalid}).encode()
            library.path.write_bytes(raw)
            damaged = palettes.Library()
            self.assertTrue(damaged.error)
            with self.assertRaises(ValueError):
                damaged.add(palettes.BUNDLE)
            self.assertEqual(library.path.read_bytes(), raw)

    def test_upgrade_once_and_reopen(self):
        legacy = palettes.profile().parent
        legacy.mkdir()
        old_collection = json.dumps({"themes": [self.single]}).encode()
        (legacy / "color-themes.json").write_bytes(old_collection)
        (legacy / "appearance.dat").write_bytes(b"theme:My-ID")
        (legacy / "settings.id").write_bytes(b"synthetic")
        library = palettes.Library()
        self.assertIsNone(library.error)
        saved = json.loads(library.path.read_bytes())
        self.assertEqual(saved["themes"], self.defaults)
        self.assertEqual(saved["vendor"], "sample")
        self.assertEqual(saved["Source"], palettes.SOURCE)
        self.assertEqual(saved["piaOfferedThemeIds"], sorted(map(fingerprint, self.defaults)))
        for left, right in library.groups():
            self.assertIs(library.partner(right), left)
        self.assertEqual(library.selection, "System")
        self.assertIsNone(library.selected)
        library.remove(library.themes[0])
        self.import_file.write_text(json.dumps(self.single))
        self.assertEqual(library.add(self.import_file), (1, 0))
        library.choose("theme:My-ID")
        reopened = palettes.Library()
        self.assertEqual(len(reopened.themes), len(self.defaults))
        self.assertEqual(reopened.selected["name"], "Example")
        self.assertEqual(reopened.themes[-1]["extra"], self.single["extra"])
        self.assertIsNone(reopened.partner(reopened.themes[0]))
        self.assertEqual(reopened.preference.read_bytes(), b"theme:My-ID")
        self.assertEqual(reopened.add(palettes.BUNDLE), (1, len(self.defaults) - 1))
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
            self.assertNotIn("piaOfferedThemeIds", data)
            self.assertEqual(data["extension"], library.document["extension"])
            self.assertEqual(data["themes"], {"whole": library.themes, "single": [dark],
                                              "pair": [light, dark]}[mode])
            with self.assertRaises(FileExistsError):
                library.export(output, mode, dark)
        library.export(self.folder, "split", dark)
        light_file, dark_file = self.folder / "Sample Light.json", self.folder / "Sample Dark.json"
        for path in (light_file, dark_file):
            self.assertNotIn("piaOfferedThemeIds", json.loads(path.read_bytes()))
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
        original = library.path.read_bytes()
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
        self.assertEqual(library.path.read_bytes(), original)
        self.assertEqual(len(library.themes), len(self.defaults))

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
