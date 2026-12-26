"""Offline Linux UI tests. Run with GDK_BACKEND=wayland python3 -I -B tests/test_settings_gtk.py."""

import io
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
if sys.platform.startswith("linux"):
    sys.path.insert(0, str(ROOT / "src" / "app"))
    import settings
    from settings import Gdk, GLib, Gtk


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux only")
class SettingsTests(unittest.TestCase):
    def setUp(self):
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
