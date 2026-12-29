"""Native Linux settings view. The launcher owns validation and storage."""

import json
from pathlib import Path
import sys

try:
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Gdk", "4.0")
    from gi.repository import Gdk, GLib, Gtk, Pango
    # -I excludes the script directory. Load only the shipped helpers beside it.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from picker import Appearance, dim_parent, set_content
except (ImportError, ValueError):
    if __name__ == "__main__":
        sys.exit(1)
    raise


def stack(spacing=10, margin=0):
    return Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing,
                   margin_start=margin, margin_end=margin,
                   margin_top=margin, margin_bottom=margin)


def label(text, style=None):
    widget = Gtk.Label(label=text, xalign=0, wrap=True,
                       wrap_mode=Pango.WrapMode.WORD_CHAR, max_width_chars=36)
    if style:
        widget.add_css_class(style)
    return widget


def field(text, entry):
    group = stack(5)
    caption = label(text, "heading")
    caption.set_use_underline(True)
    caption.set_mnemonic_widget(entry)
    entry.props.activates_default = True
    group.append(caption)
    group.append(entry)
    return group


def close_on_escape(window):
    def key_pressed(controller, key, keycode, state):
        if key == Gdk.KEY_Escape:
            window.close()
            return True
        return False

    keys = Gtk.EventControllerKey()
    keys.connect("key-pressed", key_pressed)
    window.add_controller(keys)
    return keys


def license_text():
    folder = Path(__file__).resolve().parent
    path = folder / "LICENSE"
    if folder.parent.name == "src" and not path.is_file():
        path = folder.parent.parent / "LICENSE"
    return path.read_text(encoding="utf-8")


class SettingsWindow(Gtk.Window):
    def __init__(self, initial, reader, writer, loop):
        super().__init__(title="PIA to qB Port settings", default_width=780,
                         default_height=415)
        self.reader, self.writer, self.loop = reader, writer, loop
        self.failed = False
        self.saving = False
        self.press = None
        self.dialog = None
        self.keys = close_on_escape(self)
        self.connect("close-request", self._close)

        self.fields = {
            "Url": Gtk.Entry(max_length=2048, hexpand=True, input_purpose=Gtk.InputPurpose.URL),
            "Port": Gtk.Entry(width_chars=6, max_width_chars=6, input_purpose=Gtk.InputPurpose.DIGITS),
            "Username": Gtk.Entry(),
            "Password": Gtk.PasswordEntry(show_peek_icon=False),
        }
        for key, entry in self.fields.items():
            value = initial[key]
            if key == "Port" and type(value) is int:
                value = str(value)
            if not isinstance(value, str) or "\x00" in value:
                raise ValueError
            entry.set_text(value)

        root = stack(0)
        set_content(self, root)
        self.appearance = Appearance(self)
        root.append(self.appearance.toolbar)
        # GTK can pick the header bar on the shared edge with the content.
        # Capture on their common ancestor and claim only matching presses.
        click = Gtk.GestureClick(button=Gdk.BUTTON_PRIMARY)
        click.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        click.connect("pressed", self._pressed)
        click.connect("released", self._released)
        click.connect("cancel", self._cancel_press)
        self.add_controller(click)
        motion = Gtk.EventControllerMotion()
        motion.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        motion.connect("motion", self._motion)
        motion.connect("leave", self._cancel_press)
        self.add_controller(motion)
        self.connect("notify::is-active", self._cancel_press)
        self.keys.connect("key-released", self._cancel_press)

        body = stack(16, 18)
        scroll = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroll.set_child(body)
        root.append(scroll)
        self.sections = Gtk.FlowBox(min_children_per_line=1, max_children_per_line=2,
                                    homogeneous=True, selection_mode=Gtk.SelectionMode.NONE,
                                    column_spacing=22, row_spacing=18)
        body.append(self.sections)
        connection = stack()
        connection.append(label("qBittorrent Web UI", "title-2"))
        address = Gtk.Box(spacing=12)
        address.append(field("Web UI _URL", self.fields["Url"]))
        address.append(field("_Port", self.fields["Port"]))
        connection.append(address)
        connection.append(label("Use the Web UI port here. PIA supplies the listening port.", "dim-label"))
        sign_in = stack()
        sign_in.append(label("Sign-in (optional)", "title-2"))
        sign_in.append(label("Leave both blank if local access requires no sign-in.", "dim-label"))
        sign_in.append(field("User_name", self.fields["Username"]))
        sign_in.append(field("Pass_word", self.fields["Password"]))
        for section in (connection, sign_in):
            self.sections.append(Gtk.FlowBoxChild(child=section, focusable=False))
        body.append(label("Your desktop keyring stores the connection settings.", "dim-label"))

        root.append(Gtk.Separator())
        footer = stack(10, 14)
        root.append(footer)
        self.notice = Gtk.Label(xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR,
                                accessible_role=Gtk.AccessibleRole.ALERT)
        self.notice.add_css_class("error")
        footer.append(self.notice)
        self._notice(initial["Notice"])
        actions = Gtk.Box(spacing=10)
        footer.append(actions)
        self.reset = Gtk.Button.new_with_mnemonic("_Restore defaults")
        self.reset.add_css_class("flat")
        self.reset.set_hexpand(True)
        self.reset.set_halign(Gtk.Align.START)
        self.reset.connect("clicked", self._reset)
        actions.append(self.reset)
        self.cancel = Gtk.Button.new_with_mnemonic("_Cancel")
        self.cancel.connect("clicked", lambda button: self.close())
        actions.append(self.cancel)
        self.save = Gtk.Button.new_with_mnemonic("_Save")
        self.save.add_css_class("suggested-action")
        self.save.connect("clicked", self._save)
        actions.append(self.save)
        self.set_default_widget(self.save)
        self.set_focus(self.fields["Url"])
        for entry in self.fields.values():
            # Replacing text can emit separate delete and insert changes.
            entry.connect("notify::text", self._changed)

    def _notice(self, text):
        if not isinstance(text, str):
            raise ValueError
        self.notice.set_text(text)
        self.notice.set_visible(bool(text))

    def _changed(self, entry, prop):
        password = self.fields["Password"]
        if entry is password:
            self._notice("")
            return
        if password.get_text():
            password.set_text("")
            self._notice("The connection changed. Enter the password again or leave both sign-in fields blank.")
        if not self.fields["Username"].get_text():
            self._notice("")

    def _reset(self, button):
        self.fields["Url"].set_text("http://127.0.0.1")
        self.fields["Port"].set_text("8080")
        self.fields["Username"].set_text("")
        self.fields["Password"].set_text("")
        self._notice("")

    def _close(self, window):
        if self.saving:
            return True
        self.fields["Password"].set_text("")
        self.loop.quit()
        return False

    def _save(self, button):
        if self.saving:
            return
        self.saving = True
        self.set_sensitive(False)
        try:
            values = {key: entry.get_text() for key, entry in self.fields.items()}
            self.writer.write(json.dumps(values, separators=(",", ":")).encode("utf-8") + b"\n")
            self.writer.flush()
        except (OSError, ValueError):
            self._finish(True)

    def _finish(self, failed):
        self.failed = failed
        self.saving = False
        self.close()

    def receive(self, source, condition):
        # Keep the event loop responsive while the keyring is unlocking.
        try:
            response = json.loads(self.reader.readline())
            if not self.saving or type(response["Saved"]) is not bool:
                raise ValueError
            if response["Saved"]:
                self._finish(False)
                return GLib.SOURCE_REMOVE
            self._notice(response["Notice"])
            self.saving = False
            self.set_sensitive(True)
            return GLib.SOURCE_CONTINUE
        except (KeyError, TypeError, ValueError, OSError):
            self._finish(True)
            return GLib.SOURCE_REMOVE

    def _corner(self, controller, x, y):
        # Controller positions and the unscrolled child bounds are both in
        # window logical units, including any client-side decorations.
        valid, bounds = self.get_child().compute_bounds(self)
        if not valid:
            return False
        x -= bounds.get_x()
        y -= bounds.get_y()
        state = controller.get_current_event_state()
        ignored = Gdk.ModifierType.LOCK_MASK | Gdk.ModifierType.BUTTON1_MASK
        return (0 <= x < 8 and 0 <= y < 8 and
                state & ~ignored == Gdk.ModifierType.SHIFT_MASK)

    def _pressed(self, gesture, count, x, y):
        if self.dialog is None and self._corner(gesture, x, y):
            self.press = (x, y)
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)

    def _motion(self, controller, x, y):
        if self.press and (not self._corner(controller, x, y) or
                           self.drag_check_threshold(*map(int, (*self.press, x, y)))):
            self.press = None

    def _cancel_press(self, *args):
        self.press = None

    def _released(self, gesture, count, x, y):
        self._motion(gesture, x, y)
        if not self.press:
            return
        self.press = None
        try:
            text = license_text()
        except (OSError, UnicodeError):
            self._notice("Could not read LICENSE. Restore the file from the original download.")
            return
        self.dialog = Gtk.Window(title="PIA to qB Port license", transient_for=self,
                                 modal=True, destroy_with_parent=True,
                                 default_width=646, default_height=520)
        close_on_escape(self.dialog)
        dim_parent(self.dialog, self)
        self.dialog.connect("close-request", self._license_closed)
        content = stack(12, 18)
        self.dialog.set_child(content)
        content.append(label("License", "title-2"))
        scroll = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        content.append(scroll)
        view = Gtk.TextView(editable=False, wrap_mode=Gtk.WrapMode.WORD_CHAR, accepts_tab=False)
        view.update_property([Gtk.AccessibleProperty.LABEL], ["License text"])
        view.get_buffer().set_text(text)
        scroll.set_child(view)
        close = Gtk.Button.new_with_mnemonic("_Close")
        close.set_halign(Gtk.Align.END)
        close.connect("clicked", lambda button: self.dialog.close())
        content.append(close)
        self.dialog.present()

    def _license_closed(self, dialog):
        self.dialog = None
        return False


def main():
    if Gdk.Display.get_default() is None:
        return 1
    loop = GLib.MainLoop()
    reader = sys.stdin.buffer
    window = SettingsWindow(json.loads(reader.readline()), reader, sys.stdout.buffer, loop)
    GLib.io_add_watch(reader.fileno(), GLib.PRIORITY_DEFAULT,
                      GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR, window.receive)
    window.present()
    loop.run()
    return int(window.failed)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        # Never echo the private pipe contents in diagnostics.
        sys.exit(1)
