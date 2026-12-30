"""Offline Linux UI tests. Run with GDK_BACKEND=wayland python3 -I -B tests/test_settings_gtk.py."""

import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
if sys.platform.startswith("linux"):
    sys.path.insert(0, str(ROOT / "src" / "app"))
    sys.path.insert(0, str(ROOT / "tests"))
    from test_palettes import sample_pair
    import settings
    import palettes
    import picker
    from settings import Gdk, GLib, Gtk


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux only")
class SettingsTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        isolated = patch.dict(os.environ, XDG_CONFIG_HOME=directory.name)
        isolated.start()
        self.addCleanup(isolated.stop)
        catalog = Path(directory.name) / "JAM Themes.json"
        catalog.write_text(json.dumps({"themes": sample_pair("Birch") + sample_pair("Cedar")}))
        bundle_patch = patch.object(palettes, "BUNDLE", catalog)
        bundle_patch.start()
        self.addCleanup(bundle_patch.stop)
        self.initial = dict(Url="https://example.invalid", Port=9090,
                            Username="Zoë", Password="étude☃", Notice="Sample notice")
        self.reader = io.BytesIO()
        self.writer = io.BytesIO()
        self.window = settings.SettingsWindow(self.initial, self.reader, self.writer, GLib.MainLoop())
        self.addCleanup(self.window.destroy)
        self.window.realize()
        self.fields = self.window.fields

    def test_native_display_and_layout(self):
        self.window.set_visible(True)
        surface = self.window.get_surface()
        self.assertTrue(self.window.get_mapped())
        print("GTK backend:", surface.get_display().__gtype__.name, surface.__gtype__.name)
        if os.environ.get("GDK_BACKEND") == "wayland":
            self.assertEqual(surface.__gtype__.name, "GdkWaylandToplevel")
        sections = self.window.sections
        wide = sections.measure(Gtk.Orientation.VERTICAL, 760).minimum
        narrow = sections.measure(Gtk.Orientation.VERTICAL, 390).minimum
        self.assertGreater(narrow, wide)
        self.assertIs(self.window.get_default_widget(), self.window.save)
        self.assertTrue(all(entry.props.activates_default for entry in self.fields.values()))

    def test_mask_identity_and_reset(self):
        password = self.fields["Password"]
        self.assertIsInstance(password, Gtk.PasswordEntry)
        self.assertFalse(password.props.show_peek_icon)
        self.assertEqual(self.window.notice.get_text(), self.initial["Notice"])
        for key in ("Url", "Port", "Username"):
            with self.subTest(key=key):
                self.fields[key].set_text("changed")
                self.assertEqual(password.get_text(), "")
                self.assertIn("connection changed", self.window.notice.get_text())
                password.set_text(self.initial["Password"])
                self.assertFalse(self.window.notice.get_visible())
        self.window.reset.emit("clicked")
        self.assertEqual({key: entry.get_text() for key, entry in self.fields.items()},
                         dict(Url="http://127.0.0.1", Port="8080", Username="", Password=""))
        self.assertEqual(self.writer.getvalue(), b"")

    def test_cancel(self):
        self.window.cancel.emit("clicked")
        self.assertEqual(self.writer.getvalue(), b"")
        self.assertEqual(self.fields["Password"].get_text(), "")
        self.assertFalse(self.window.failed)

    def open_picker(self):
        self.window.present()
        Gtk.test_widget_wait_for_draw(self.window)
        app = self.window.appearance
        app.palette.emit("clicked")
        dialog = app.picker
        Gtk.test_widget_wait_for_draw(dialog)
        self.addCleanup(dialog.destroy)
        return app, dialog

    def test_picker_reloads_both_sources_and_preserves_preview(self):
        app, dialog = self.open_picker()
        app.choose("theme:birch-dark")
        app.library.remove(app.library.index["cedar-light"])
        self.assertFalse(app.library.path.exists())
        dialog.close()
        palettes.BUNDLE.write_text(json.dumps({"themes": sample_pair("Cedar") + sample_pair("Willow")}))
        app.library.path.write_text(json.dumps({"themes": sample_pair("Birch")}))
        app, dialog = self.open_picker()
        self.assertEqual(app.library.selection, "theme:birch-dark")
        self.assertIn("cedar-light", app.library.index)
        self.assertEqual([c.current["name"] for c in dialog.cards[1:]], ["Birch", "Cedar", "Willow"])
        card = dialog.cards[-1]
        self.assertEqual(card.current["id"], "willow-dark")
        card.variant.emit("clicked")
        self.assertEqual(card.current["id"], "willow-light")
        self.assertEqual(app.library.selection, "theme:birch-dark")
        dialog.close()
        palettes.BUNDLE.unlink()
        app, dialog = self.open_picker()
        self.assertEqual(len(dialog.cards), 2)
        self.assertTrue(dialog.cards[1].button.get_active())
        dialog.close()
        app.library.path.unlink()
        app, dialog = self.open_picker()
        self.assertEqual(len(dialog.cards), 1)
        self.assertTrue(dialog.cards[0].button.get_active())
        self.assertEqual(app.library.selection, "System")
        app.switch()
        self.assertIn(app.library.selection, ("Light", "Dark"))
        self.assertEqual(self.writer.getvalue(), b"")

    def test_manager_independent_deletes_and_read_only_warning(self):
        app, dialog = self.open_picker()
        dialog.manage.emit("clicked")
        manager = dialog.manager
        self.addCleanup(manager.destroy)
        first = app.library.themes[0]
        palettes.BUNDLE.chmod(0o444)
        manager.confirm(first)
        self.assertIn("JAM Themes.json", manager.confirmation.props.secondary_text)
        manager.confirmation.response(Gtk.ResponseType.ACCEPT)
        self.assertIn("read-only", manager.status.get_text())
        self.assertFalse(app.library.path.exists())
        self.assertIs(app.library.themes[0], first)
        imported = palettes.BUNDLE.parent / "import.json"
        imported.write_text(json.dumps({"themes": sample_pair("Amber")}))
        manager.transfer("add", imported)
        self.assertEqual(dialog.cards[1].current["name"], "Amber")
        manager.confirm(app.library.themes[0])
        self.assertIn("User Themes.json", manager.confirmation.props.secondary_text)
        manager.confirmation.response(Gtk.ResponseType.ACCEPT)
        self.assertEqual(len(palettes.decode(app.library.path.read_bytes())["themes"]), 1)
        self.assertEqual(len(palettes.decode(palettes.BUNDLE.read_bytes())["themes"]), 4)

    def test_picker_preview_apply_keys_and_reopen(self):
        app, dialog = self.open_picker()
        library = app.library
        self.assertEqual(len(dialog.cards), 3)
        self.assertEqual(dialog.cards[1].current["name"], "Birch")
        self.assertTrue(dialog.cards[0].button.get_active())
        self.assertTrue(dialog.get_modal())
        current = dialog.cards[1]
        starting = app.dark
        for target in (current.button, current.variant):
            valid, bounds = target.compute_bounds(dialog)
            self.assertTrue(valid)
            hit = dialog.pick(bounds.get_x() + bounds.get_width() / 2,
                              bounds.get_y() + bounds.get_height() / 2, Gtk.PickFlags.DEFAULT)
            while hit and not isinstance(hit, Gtk.Button):
                hit = hit.get_parent()
            self.assertIs(hit, target)
        self.assertTrue(current.variant.grab_focus())
        self.assertFalse(dialog.key(Gdk.KEY_Return))
        report = current.picture.get_paintable()
        self.assertIsNotNone(report)
        current.variant.emit("clicked")
        self.assertIsNot(current.picture.get_paintable(), report)
        self.assertEqual(current.current["appearance"], "light" if starting else "dark")
        self.assertEqual(library.selection, "System")
        self.assertFalse(library.preference.exists())
        app.update()
        self.assertEqual(current.current["appearance"], "light" if starting else "dark")
        current.button.grab_focus()
        self.assertTrue(dialog.key(Gdk.KEY_space))
        self.assertIs(current.current, library.selected)
        self.assertTrue(current.button.get_active())
        self.assertEqual(app.dark, not starting)
        self.assertTrue(all(c.current["appearance"] == library.selected["appearance"] for c in dialog.cards[1:]))
        self.assertEqual(palettes.Library().selection, library.selection)
        self.assertIn("Birch", dialog.status.get_text())
        current.variant.emit("clicked")
        self.assertFalse(current.button.get_active())
        self.assertIs(current.other, library.selected)
        self.assertTrue(dialog.key(Gdk.KEY_Escape))
        self.assertIsNone(app.picker)
        app.show_picker()
        self.addCleanup(app.picker.destroy)
        self.assertTrue(app.picker.cards[1].button.get_active())
        self.assertIs(app.picker.get_focus(), app.picker.cards[1].button)
        for key, index in ((Gdk.KEY_End, -1), (Gdk.KEY_Home, 0), (Gdk.KEY_Down, 1),
                           (Gdk.KEY_Right, 2), (Gdk.KEY_Left, 1), (Gdk.KEY_Up, 0)):
            self.assertTrue(app.picker.key(key))
            self.assertTrue(app.picker.cards[index].button.get_active())
        self.assertEqual(self.fields["Password"].get_text(), self.initial["Password"])
        self.assertEqual(self.writer.getvalue(), b"")

    def test_manual_modes_pair_toggle_contrast_and_reset(self):
        app, dialog = self.open_picker()
        settings = app.settings
        original_theme = settings.props.gtk_theme_name
        original_animation = settings.props.gtk_enable_animations
        self.addCleanup(settings.set_property, "gtk-theme-name", original_theme)
        self.addCleanup(settings.set_property, "gtk-enable-animations", original_animation)
        settings.props.gtk_theme_name = "Adwaita"
        settings.props.gtk_enable_animations = True
        app.choose("Dark")
        self.assertTrue(app.dark)
        self.assertIsNotNone(app.fade)
        settings.props.gtk_enable_animations = False
        self.assertIsNone(app.fade)
        app.switch()
        self.assertFalse(app.dark)
        self.assertEqual(palettes.Library().selection, "Light")
        card = dialog.cards[1]
        card.button.emit("clicked")
        before = app.library.selected
        app.switch()
        self.assertIs(app.library.partner(before), app.library.selected)
        self.assertTrue(app.dark)
        settings.props.gtk_theme_name = "HighContrast"
        self.assertTrue(app.high)
        self.assertFalse(card.picture.get_visible())
        self.assertIn("High contrast", dialog.status.get_text())
        settings.props.gtk_theme_name = "Adwaita"
        self.assertTrue(card.picture.get_visible())
        self.assertTrue(app.dark)
        gesture = next(g for g in app.toggle.observe_controllers()
                       if isinstance(g, Gtk.GestureClick) and g.get_button() == Gdk.BUTTON_SECONDARY)
        with patch.object(gesture, "set_state"):
            gesture.emit("pressed", 1, 1, 1)
        self.assertEqual(app.library.selection, "System")
        self.assertEqual(palettes.Library().selection, "System")
        app.choose("Dark")
        shifted = Mock()
        keyboard = shifted.get_display().get_default_seat().get_keyboard()
        keyboard.get_modifier_state.return_value = Gdk.ModifierType.SHIFT_MASK
        app._clicked(shifted)
        self.assertEqual(palettes.Library().selection, "System")
        self.assertEqual(picker.ink("#000000", "#000000"), "#FFFFFF")
        self.assertEqual(picker.ink("#EEEEEE", "#EEEEEE"), "#000000")

    def test_preview_sort_resize_and_live_desktop(self):
        app, dialog = self.open_picker()
        settings = app.settings
        self.addCleanup(settings.set_property, "gtk-theme-name", settings.props.gtk_theme_name)
        settings.props.gtk_theme_name = "Adwaita"
        app.choose("Light")
        library = app.library
        source = library.path.parent / "pair.json"
        first = dict(library.themes[0], name="Aardvark", id="one", pairedThemeId="TWO")
        second = dict(library.themes[1], name="Zebra", id="two", pairedThemeId="ONE")
        source.write_bytes(palettes.encode({"themes": [first, second]}))
        library.add(source)
        app.update()
        card = dialog.cards[1]
        self.assertEqual(card.current["name"], "Aardvark")
        card.variant.grab_focus()
        card.variant.emit("clicked")
        self.assertIs(dialog.cards[-1], card)
        self.assertIs(dialog.get_focus(), card.variant)
        for width, count in ((405, 1), (810, 2), (1300, 3)):
            dialog.arrange(None, width, 500)
            self.assertEqual(dialog.columns, count)
            self.assertIs(dialog.get_focus(), card.variant)
        app.choose("Dark")
        self.assertEqual(dialog.cards[-1].current["name"], "Zebra")
        app.choose("Light")
        self.assertEqual(dialog.cards[1].current["name"], "Aardvark")
        app.choose("System")
        self.assertTrue(dialog.cards[0].button.get_active())
        settings.props.gtk_theme_name = "Adwaita-dark"
        self.assertTrue(all(c.current["appearance"] == ("dark" if app.dark else "light")
                            for c in dialog.cards[1:]))

    def test_manage_confirm_import_export_and_unpaired(self):
        app, dialog = self.open_picker()
        library = app.library
        card = dialog.cards[1]
        card.apply()
        active = library.selected
        dialog.manage.emit("clicked")
        manager = dialog.manager
        self.addCleanup(manager.destroy)
        self.assertTrue(manager.get_modal())
        self.assertIs(manager.get_transient_for(), dialog)
        output = library.path.parent / "single.json"
        manager.transfer("single", output, active)
        self.assertEqual(palettes.decode(output.read_bytes())["themes"], [active])
        manager.confirm(active)
        manager.confirmation.response(Gtk.ResponseType.CANCEL)
        self.assertIs(library.selected, active)
        manager.confirm(active)
        manager.confirmation.response(Gtk.ResponseType.ACCEPT)
        self.assertEqual(library.selection, "System")
        self.assertIsNone(dialog.cards[1].variant)
        dialog.cards[1].apply()
        dark = app.dark
        app.switch()
        self.assertEqual(library.selection, "Light" if dark else "Dark")
        manager.transfer("add", output)
        self.assertIn("Added 1", manager.status.get_text())
        self.assertIsNotNone(dialog.cards[1].variant)
        manager.transfer("add", output)
        self.assertIn("Skipped 1", manager.status.get_text())
        manager.key(Gdk.KEY_Escape)
        self.assertIsNone(dialog.manager)
        self.assertIs(dialog.get_focus(), dialog.manage)

    def test_escape(self):
        self.window.keys.emit("key-pressed", Gdk.KEY_Escape, 0, Gdk.ModifierType(0))
        self.assertEqual(self.writer.getvalue(), b"")
        self.assertEqual(self.fields["Password"].get_text(), "")

    def test_save_retry(self):
        self.reader.write(b'{"Saved":false,"Notice":"Check the URL."}\n{"Saved":true,"Notice":""}\n')
        self.reader.seek(0)
        self.window.save.emit("clicked")
        line = self.writer.getvalue()
        self.assertTrue(line.endswith(b"\n"))
        self.assertEqual(json.loads(line), dict(Url=self.initial["Url"], Port="9090",
                                               Username="Zoë", Password="étude☃"))
        self.assertFalse(self.window.get_sensitive())
        self.assertTrue(self.window.receive(None, GLib.IO_IN))
        self.assertEqual(self.window.notice.get_text(), "Check the URL.")
        self.assertTrue(self.window.get_sensitive())
        self.window.save.emit("clicked")
        self.assertFalse(self.window.receive(None, GLib.IO_IN))
        self.assertEqual(self.writer.getvalue(), line * 2)
        self.assertFalse(self.window.failed)
        self.assertEqual(self.fields["Password"].get_text(), "")

    def test_parent_disconnected(self):
        self.window.save.emit("clicked")
        self.assertFalse(self.window.receive(None, GLib.IO_HUP))
        self.assertTrue(self.window.failed)
        self.assertEqual(self.fields["Password"].get_text(), "")

    def test_pipe_event_loop(self):
        read_fd, write_fd = os.pipe()
        output = io.BytesIO()
        with os.fdopen(read_fd, "rb") as reader, os.fdopen(write_fd, "wb", buffering=0) as parent:
            parent.write(json.dumps(self.initial).encode() + b"\n")

            def save_and_reply():
                # Drive only the window created by main(), without desktop input.
                for window in Gtk.Window.list_toplevels():
                    if isinstance(window, settings.SettingsWindow) and window.reader is reader:
                        window.save.emit("clicked")
                        parent.write(b'{"Saved":true,"Notice":""}\n')
                        return GLib.SOURCE_REMOVE
                parent.close()
                return GLib.SOURCE_REMOVE

            GLib.idle_add(save_and_reply)
            with patch.object(sys, "stdin", Mock(buffer=reader)), patch.object(sys, "stdout", Mock(buffer=output)):
                self.assertEqual(settings.main(), 0)
        self.assertEqual(json.loads(output.getvalue())["Password"], self.initial["Password"])

    def test_license_corner(self):
        gesture = Mock()
        shift = Gdk.ModifierType.SHIFT_MASK
        for modifiers, x, y in [(0, 0, 0), (shift | Gdk.ModifierType.CONTROL_MASK, 1, 1),
                                (shift, -1, 1), (shift, 8, 0), (shift, 0, 8)]:
            gesture.get_current_event_state.return_value = modifiers
            self.window._pressed(gesture, 1, x, y)
            self.assertIsNone(self.window.press)
        gesture.get_current_event_state.return_value = shift
        self.window._pressed(gesture, 1, 1, 1)
        self.window._motion(gesture, 8, 1)
        self.window._released(gesture, 1, 1, 1)
        self.assertIsNone(self.window.dialog)
        self.window._pressed(gesture, 1, 7.9, 7.9)
        gesture.get_current_event_state.return_value = shift | Gdk.ModifierType.BUTTON1_MASK
        self.window._released(gesture, 1, 7.9, 7.9)
        dialog = self.window.dialog
        self.assertTrue(dialog.get_modal())
        self.assertIs(dialog.get_transient_for(), self.window)
        view = dialog.get_child().get_first_child().get_next_sibling().get_child()
        self.assertFalse(view.get_editable())
        self.assertEqual(view.get_buffer().props.text, (ROOT / "LICENSE").read_text(encoding="utf-8"))
        dialog.close()
        self.assertIsNone(self.window.dialog)
        with patch.object(settings, "license_text", side_effect=OSError):
            self.window._pressed(gesture, 1, 0, 0)
            self.window._released(gesture, 1, 0, 0)
        self.assertIn("Could not read LICENSE", self.window.notice.get_text())

    def test_decorated_window_input(self):
        # A client-side header can win GTK's pick at the exact shared edge.
        # Exercise the installed window controller with a real, allocated header.
        window = settings.SettingsWindow(self.initial, self.reader, self.writer, GLib.MainLoop())
        self.addCleanup(window.destroy)
        window.set_titlebar(Gtk.HeaderBar())
        window.present()
        Gtk.test_widget_wait_for_draw(window)
        valid, bounds = window.get_child().compute_bounds(window)
        self.assertTrue(valid)
        left, top = bounds.get_x(), bounds.get_y()
        self.assertGreater(top, 0)
        click = next((c for c in window.observe_controllers()
                      if isinstance(c, Gtk.GestureClick) and c.get_button() == Gdk.BUTTON_PRIMARY
                      and c.get_propagation_phase() == Gtk.PropagationPhase.CAPTURE), None)
        self.assertIsNotNone(click, "Capture presses before GTK routes them to the header")
        with patch.object(click, "get_current_event_state", return_value=Gdk.ModifierType.SHIFT_MASK), \
                patch.object(click, "set_state"):
            for x in range(9):
                for y in range(-1, 9):
                    with self.subTest(x=x, y=y):
                        click.emit("pressed", 1, left + x, top + y)
                        self.assertEqual(window.press is not None, x < 8 and 0 <= y < 8)
                        window._cancel_press()
            click.emit("pressed", 1, left, top)
            click.emit("released", 1, left, top)
            self.assertIsNotNone(window.dialog)
            window.dialog.close()
            self.assertIsNone(window.dialog)

    def test_invalid_protocol_and_display_fail_privately(self):
        command = [sys.executable, "-I", "-B", settings.__file__]
        for env, message in [(os.environ, b"invalid sample input\n"),
                             (dict(os.environ, GDK_BACKEND="wayland", WAYLAND_DISPLAY="missing-test-socket"),
                              json.dumps(self.initial).encode() + b"\n")]:
            result = subprocess.run(command, input=message, capture_output=True, env=env, timeout=20)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, b"")
            self.assertEqual(result.stderr, b"")


if __name__ == "__main__":
    unittest.main()
