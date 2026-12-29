"""GTK appearance controller, Color themes picker and variant manager."""

from functools import lru_cache
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango

from palettes import Library, colors, filename


def column(spacing=6, margin=0):
    return Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing,
                   margin_start=margin, margin_end=margin, margin_top=margin, margin_bottom=margin)


def text(value, style=None, expand=False):
    label = Gtk.Label(label=value, xalign=0, hexpand=expand, ellipsize=Pango.EllipsizeMode.END)
    if style:
        label.add_css_class(style)
    return label


def display(value):
    return " ".join(value.replace("\0", "�").splitlines())


def title(theme):
    return f"{display(theme['name'])} ({theme['appearance'].title()})"


def describe(button, detail):
    button.set_tooltip_text(detail)
    button.update_property([Gtk.AccessibleProperty.LABEL], [detail])


def command(name, callback, primary=False):
    button = Gtk.Button(label=name)
    if primary:
        button.add_css_class("suggested-action")
    button.connect("clicked", lambda _: callback())
    return button


def set_content(owner, content):
    overlay = Gtk.Overlay(child=content)
    owner.shade = Gtk.Box(can_target=False, visible=False)
    owner.shade.add_css_class("modal-shade")
    overlay.add_overlay(owner.shade)
    owner.set_child(overlay)


def dim_parent(window, owner):
    window.connect("map", lambda _: owner.shade.set_visible(True))
    window.connect("unmap", lambda _: owner.shade.set_visible(False))


def _brightness(color):
    def channel(i):
        s = int(color[i:i + 2], 16) / 255
        return s / 12.92 if s <= .04045 else ((s + .055) / 1.055) ** 2.4

    return .2126 * channel(1) + .7152 * channel(3) + .0722 * channel(5) + .05


def ink(fg, bg, minimum=4.5):
    a, b = _brightness(fg), _brightness(bg)
    if max(a, b) / min(a, b) >= minimum:
        return fg
    return "#000000" if b / .05 >= 4.5 else "#FFFFFF"


def style(theme):
    c = colors(theme)

    def pair(bg, fg):
        return f"background: {c[bg]}; color: {ink(c[fg], c[bg])};"

    edge = ink(c["selectedBorder"], c["surface"], 3)
    focus = ink(c["focusIndicator"], c["appBackground"], 3)
    return f"""
    window, window.background, window headerbar {{ {pair('appBackground', 'primaryText')} text-shadow: none; }}
    window separator {{ background: {c['decorativeBorder']}; }}
    window .modal-shade {{ background: {c['modalScrim']}; opacity: {float(theme.get('scrimOpacity', .48)):.8f}; }}
    window popover contents, window listview, window.dialog {{ {pair('elevatedSurface', 'primaryText')} }}
    window button {{ {pair('secondaryAction', 'onSecondaryAction')} border-color: {c['controlBorder']};
        text-shadow: none; box-shadow: none; -gtk-icon-shadow: none; }}
    window button:hover {{ {pair('alternateSurface', 'primaryText')} border-color: {edge}; }}
    window button.suggested-action {{ {pair('primaryAction', 'onPrimaryAction')} }}
    window button.suggested-action:hover {{ {pair('primaryHover', 'onPrimaryHover')} }}
    window button:active, window button.suggested-action:active {{ {pair('primaryPressed', 'onPrimaryPressed')} }}
    window button:disabled {{ {pair('surface', 'disabledText')} }}
    window button:focus-visible, window entry:focus-within, window textview:focus-within,
    window row:focus-visible {{ outline: 2px solid {focus}; outline-offset: 1px; }}
    window entry, window textview, window textview text {{ {pair('inputBackground', 'inputText')}
        border-color: {c['inputBorder']}; caret-color: {ink(c['inputText'], c['inputBackground'])}; }}
    window entry placeholder {{ color: {ink(c['placeholder'], c['inputBackground'])}; }}
    window row:selected, window selection {{ {pair('selectedBackground', 'selectedForeground')} }}
    window scrollbar, window scrollbar trough {{ background: {c['surface']}; }}
    window scrollbar slider {{ background: {ink(c['graphicAccent'], c['surface'], 3)}; }}
    window .dim-label {{ color: {ink(c['secondaryText'], c['appBackground'])}; opacity: 1; }}
    window label.error {{ {pair('errorBackground', 'errorForeground')} padding: 6px; border-radius: 6px; }}
    window button.palette-card, window .palette-item {{ {pair('surface', 'primaryText')}
        border-color: {c['decorativeBorder']}; }}
    window button.palette-card:hover {{ border-color: {edge}; }}
    window button.palette-card:checked {{ {pair('surface', 'primaryText')}
        border-color: {edge}; box-shadow: inset 0 0 0 1.5px {edge}; }}
    window button.palette-card:checked .palette-check {{ background: {ink(c['primaryText'], c['surface'])};
        color: {c['surface']}; }}
    """


BASE_STYLE = """
button.palette-card, .palette-item { padding: 10px; border: 1px solid alpha(currentColor, .25); border-radius: 10px; }
button.palette-card:checked { border-color: currentColor; box-shadow: inset 0 0 0 1px currentColor; }
.palette-check { min-width: 22px; min-height: 22px; border-radius: 12px; font-weight: bold; }
.palette-variant { min-height: 20px; padding: 3px 8px; }
.palette-name { font-size: 1.12em; font-weight: bold; }
.palette-id { font-size: 0.88em; }
"""
FADE = """
window, window headerbar, window button, window entry, window textview text, window row:selected,
window .palette-check, window .palette-item, window .modal-shade, window separator, window scrollbar,
window scrollbar trough, window scrollbar slider {
    transition-property: color, background-color, background-image, border-color, box-shadow;
    transition-duration: 200ms; transition-timing-function: ease-out;
}
"""


class Appearance:
    def __init__(self, owner):
        self.owner, self.library = owner, Library()
        self.settings = Gtk.Settings.get_default()
        self.picker = self.fade = self.desktop = None
        self.providers = []
        self.toggle = Gtk.Button()
        self.palette = Gtk.Button(icon_name="applications-graphics-symbolic")
        describe(self.palette, "Color themes")
        self.palette.connect("clicked", self.show_picker)
        self.toggle.connect("clicked", self._clicked)
        reset = Gtk.GestureClick(button=Gdk.BUTTON_SECONDARY)
        reset.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        reset.connect("pressed", self._reset)
        self.toggle.add_controller(reset)
        self.toolbar = Gtk.Box(spacing=6, margin_start=16, margin_end=16, margin_top=12)
        self.toolbar.append(self.toggle)
        self.toolbar.append(self.palette)
        self.status = text("", "dim-label", True)
        self.status.set_margin_start(6)
        self.toolbar.append(self.status)
        schema = Gio.SettingsSchemaSource.get_default()
        if schema:
            interface = schema.lookup("org.gnome.desktop.interface", True)
            if interface and interface.has_key("color-scheme"):
                self.desktop = Gio.Settings.new("org.gnome.desktop.interface")
                self.desktop_handler = self.desktop.connect("changed::color-scheme", self.update)
        self.handler = self.settings.connect("notify", self._setting_changed)
        self.owner.connect("unrealize", self._dispose)
        self.update()

    def _clicked(self, button):
        seat = button.get_display().get_default_seat()
        keyboard = seat.get_keyboard() if seat else None
        self.switch(bool(keyboard and keyboard.get_modifier_state() & Gdk.ModifierType.SHIFT_MASK))

    def _reset(self, gesture, *args):
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        self.switch(True)

    def switch(self, reset=False):
        other = self.library.partner(self.library.selected)
        target = "theme:" + other["id"] if other else ("Light" if self.dark else "Dark")
        self.choose("System" if reset else target)

    def choose(self, selection):
        if selection != self.library.selection:
            self.begin_fade()
        self.library.choose(selection)
        self.update()

    def show_picker(self, *_):
        if self.picker is None:
            self.picker = Picker(self)
            self.picker.connect("unrealize", self._closed)
        self.picker.present()

    def _closed(self, *_):
        self.picker = None
        self.palette.grab_focus()

    def _setting_changed(self, settings, prop):
        if prop.name in ("gtk-theme-name", "gtk-interface-contrast", "gtk-interface-color-scheme",
                         "gtk-enable-animations"):
            self.update()

    def _install(self, css, priority=599):
        provider = Gtk.CssProvider()
        if isinstance(css, str):
            provider.load_from_data(css.encode())
        else:
            provider.load_named(*css)
        Gtk.StyleContext.add_provider_for_display(self.owner.get_display(), provider, priority)
        return provider

    def _remove(self, provider):
        Gtk.StyleContext.remove_provider_for_display(self.owner.get_display(), provider)

    def _clear(self):
        for provider in self.providers:
            self._remove(provider)
        self.providers.clear()

    def _dispose(self, *_):
        self.settings.disconnect(self.handler)
        if self.desktop:
            self.desktop.disconnect(self.desktop_handler)
        self.end_fade()
        self._clear()
        self.settings.reset_property("gtk-application-prefer-dark-theme")

    def begin_fade(self):
        if self.high or not self.settings.props.gtk_enable_animations or not self.toggle.get_mapped():
            return
        self.end_fade()
        self.fade = self._install(FADE, 600)
        self.timer = GLib.timeout_add(220, self.end_fade)

    def end_fade(self):
        if self.fade:
            GLib.source_remove(self.timer)
            self._remove(self.fade)
            self.fade = None
        return GLib.SOURCE_REMOVE

    def update(self, *_):
        self._clear()
        prefs = self.settings.props
        modern = Gtk.get_minor_version() >= 22
        self.high = ("highcontrast" in (prefs.gtk_theme_name or "").lower() or
                     (modern and prefs.gtk_interface_contrast == Gtk.InterfaceContrast.MORE))
        if self.high or not prefs.gtk_enable_animations:
            self.end_fade()
        library = self.library
        selected = library.selected
        other = library.partner(selected)
        scheme = self.desktop.get_string("color-scheme") if self.desktop else ""
        if modern:
            scheme = {Gtk.InterfaceColorScheme.DARK: "prefer-dark",
                      Gtk.InterfaceColorScheme.LIGHT: "prefer-light"}.get(prefs.gtk_interface_color_scheme, scheme)
        requested = (selected["appearance"] == "dark" if selected else
                     library.selection == "Dark" if library.selection != "System" else
                     {"prefer-dark": True, "prefer-light": False}.get(scheme))
        if requested is None or self.high:
            self.settings.reset_property("gtk-application-prefer-dark-theme")
        else:
            prefs.gtk_application_prefer_dark_theme = requested
        probe = Gtk.Label()
        context = probe.get_style_context()
        found, bg = context.lookup_color("theme_base_color")
        self.dark = (.299 * bg.red + .587 * bg.green + .114 * bg.blue < .5
                     if found else bool(prefs.gtk_application_prefer_dark_theme))
        if not self.high and requested is not None and self.dark != requested:
            self.providers.append(self._install(("Adwaita", "dark" if requested else None), 401))
            self.dark = requested
        self.providers.append(self._install(BASE_STYLE))
        if selected and not self.high:
            self.providers.append(self._install(style(selected)))
        self.toggle.set_icon_name("weather-clear-night-symbolic" if self.dark else "weather-clear-symbolic")
        label = ((title(selected) if other else display(selected["name"])) if selected else
                 "System Default" if library.selection == "System" else library.selection + " mode")
        target = title(other) if other else "light mode" if self.dark else "dark mode"
        suffix = " High contrast takes priority." if self.high else ""
        describe(self.toggle, f"{'Dark' if self.dark else 'Light'} mode ({label}). Click to switch to {target}. "
                 "Right-click or Shift-click to restore System Default." + suffix)
        self.message = library.error or library.warning or (label + " selected." + suffix)
        self.status.set_text(library.error or library.warning or (label + suffix))
        self.status.set_tooltip_text(self.message)
        if self.picker:
            self.picker.refresh()


def sample(theme):
    swatches = tuple((key, theme["swatches"][key]) for key in ("s1", "s2", "s3", "s4", "s5"))
    return _render_sample(tuple(colors(theme).items()), swatches)


@lru_cache(maxsize=32)
def _render_sample(roles, swatches):
    # Only validated hex values enter the image. The Gallery sample is independent
    # of every setting, including the user's URL, name and sign-in fields.
    c, s = dict(roles), dict(swatches)
    bars = "".join(f'<rect x="{1 + 58 * i}" y="125" width="54" height="14" rx="3" '
                   f'fill="{s[key]}" stroke="#888" stroke-opacity=".65"/>'
                   for i, key in enumerate(("s1", "s2", "s3", "s4", "s5")))
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="576" height="280" viewBox="0 0 288 140"
                   font-family="sans-serif" font-weight="bold" font-size="9" fill="{c['primaryText']}">
    <defs>
      <linearGradient id="sky" x2="0" y2="1">
        <stop stop-color="{c['alternateSurface']}"/><stop offset="1" stop-color="{c['graphicAccent']}"/>
      </linearGradient>
      <path id="pine" d="M0,0 L-3,8 -1,7 -4,12 -2,11 -5,16 5,16 2,11 4,12 1,7 3,8 Z"/>
    </defs>
    <rect width="288" height="116" rx="6" fill="{c['appBackground']}"/>
    <text x="9" y="17" font-size="12">Live preview</text>
    <rect x="223" y="5" width="58" height="16" rx="8" fill="{c['selectedBackground']}"/>
    <text x="233" y="16" fill="{c['selectedForeground']}">Normal</text>
    <rect x="6" y="26" width="276" height="84" rx="5" fill="{c['surface']}"/>
    <rect x="6" y="26" width="64" height="84" rx="4" fill="{c['navigationBackground']}"/>
    <g fill="{c['navigationText']}">
      <text x="14" y="43" font-size="11">Gallery</text>
      <text x="14" y="61">Library</text><text x="14" y="98">Favorites</text>
    </g>
    <rect x="10" y="66" width="55" height="17" rx="4" fill="{c['selectedBackground']}"/>
    <text x="14" y="78" fill="{c['selectedForeground']}">Albums</text>
    <text x="75" y="43" font-size="11">Edit album</text>
    <g transform="translate(75 49)">
      <rect width="103" height="54" fill="url(#sky)"/>
      <circle cx="70" cy="14" r="7" fill="{c['graphicAccent']}"/>
      <path d="M0 24L14 18 27 22 55 11 69 24 88 13 103 9 V39 H0Z" fill="{s['s4']}"/>
      <path d="M0 32L36 7 79 37H0Z" fill="{s['s5']}"/>
      <path d="M17 20L36 7 57 22 43 16 41 18 36 12 31 19 29 16Z" fill="{c['primaryText']}"/>
      <rect y="36" width="103" height="18" fill="{s['s4']}"/>
      <path d="M60 37h20l-12 2 9 2-9 1 5 2h-9l7-3z" fill="{c['graphicAccent']}"/>
      <g fill="{s['s2']}">
        <path d="M0 30L47 38 15 38 55 54H0ZM103 26L61 36 103 37ZM103 40L70 54H103Z"/>
        <use href="#pine" x="6" y="19"/><use href="#pine" x="13" y="23"/>
        <use href="#pine" x="97" y="16"/><use href="#pine" x="91" y="20"/>
      </g>
    </g>
    <text x="185" y="59" fill="{c['secondaryText']}">Album name</text>
    <rect x="185" y="64" width="90" height="17" rx="4" fill="{c['inputBackground']}"/>
    <text x="190" y="76" fill="{c['inputText']}">Weekend away</text>
    <rect x="229" y="86" width="46" height="17" rx="4" fill="{c['primaryAction']}"/>
    <text x="239" y="98" font-size="10" fill="{c['onPrimaryAction']}">Save</text>
    {bars}</svg>"""
    try:
        loader = GdkPixbuf.PixbufLoader.new_with_type("svg")
        loader.write(svg.encode())
        loader.close()
        return Gdk.Texture.new_for_pixbuf(loader.get_pixbuf())
    except GLib.Error:
        # A minimal desktop without SVG support still gets the authored swatches.
        raw = b"".join(bytes.fromhex(s[f"s{i}"][1:]) for i in range(1, 6))
        return Gdk.MemoryTexture.new(5, 1, Gdk.MemoryFormat.R8G8B8, GLib.Bytes.new(raw), 15)


class Card:
    def __init__(self, picker, order, current=None, other=None):
        self.picker, self.order = picker, order
        self.current, self.other = current, other
        self.button = Gtk.ToggleButton()
        self.button.add_css_class("palette-card")
        self.button.connect("clicked", lambda _: self.apply())
        self.cell = self.button
        content = column()
        self.button.set_child(content)
        row = Gtk.Box(spacing=8)
        self.name = text("", "palette-name", bool(current))
        self.check = text("", "palette-check")
        self.check.set_xalign(.5)
        self.check.set_valign(Gtk.Align.CENTER)
        self.description = text("", expand=True)
        self.variant = self.picture = None
        if current is None:
            row.append(Gtk.Image(icon_name="video-display-symbolic"))
            row.append(self.name)
            row.append(self.description)
            row.append(self.check)
            content.append(row)
        else:
            self.picture = Gtk.Picture(height_request=140, can_shrink=True, hexpand=True)
            content.append(self.picture)
            content.append(row)
            row.append(self.name)
            if not other:
                row.append(text(current["appearance"].title(), "dim-label"))
            row.append(self.check)
            content.append(self.description)
            if other:
                # Separate targets so keyboard activation never applies a preview.
                self.cell = Gtk.Overlay(child=self.button)
                self.variant = command("", self.preview)
                self.variant.add_css_class("palette-variant")
                spacer = Gtk.Box()
                size = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.BOTH)
                size.add_widget(spacer)
                size.add_widget(self.variant)
                row.append(spacer)
                self.variant.set_halign(Gtk.Align.END)
                self.variant.set_valign(Gtk.Align.END)
                self.variant.set_margin_end(11)
                self.cell.add_overlay(self.variant)
                self.cell.connect("get-child-position", self._place_variant)
        self.render()

    def _place_variant(self, overlay, widget, rect):
        rect.width = widget.measure(Gtk.Orientation.HORIZONTAL, -1).natural
        rect.height = widget.measure(Gtk.Orientation.VERTICAL, -1).natural
        desc = self.description.measure(Gtk.Orientation.VERTICAL, -1).natural
        rect.x = overlay.get_width() - rect.width
        rect.y = overlay.get_height() - rect.height - 11 - 6 - desc
        return True

    def render(self):
        theme = self.current
        if theme:
            name = display(theme["name"])
            desc = display(theme.get("description", ""))
            self.picture.set_paintable(sample(theme))
            detail = title(theme)
        else:
            name = "System Default"
            desc = "Follow desktop colors and appearance."
            detail = name + " (Automatic)"
        self.name.set_text(name)
        self.description.set_text(desc)
        self.description.set_visible(bool(desc or self.other))
        describe(self.button, detail + ("\n" + desc if desc else ""))
        if self.other:
            mode = theme["appearance"]
            badge = Gtk.Box(spacing=5)
            badge.append(Gtk.Image(icon_name="weather-clear-night-symbolic" if mode == "dark"
                                   else "weather-clear-symbolic"))
            badge.append(text(mode.title()))
            self.variant.set_child(badge)
            describe(self.variant, f"Preview {title(self.other)}. Select the card to apply it.")
        self.mark()

    def mark(self):
        library = self.picker.library
        active = library.selected is self.current if self.current else library.selection == "System"
        self.button.set_active(active)
        self.check.set_text("✓" if active else "")
        if self.picture:
            self.picture.set_visible(not self.picker.app.high)

    def preview(self):
        self.current, self.other = self.other, self.current
        self.render()
        self.picker.position()

    def apply(self):
        self.picker.app.choose("theme:" + self.current["id"] if self.current else "System")


class Dialog(Gtk.Window):
    def __init__(self, owner, name, width, height):
        super().__init__(title=name, transient_for=owner, modal=True, destroy_with_parent=True)
        self.size_for_owner(owner, width, height)
        self.layout = column(12, 20)
        set_content(self, self.layout)
        dim_parent(self, owner)
        self.keys = Gtk.EventControllerKey()
        self.keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        self.keys.connect("key-pressed", lambda _, key, *args: self.key(key))
        self.add_controller(self.keys)
        self.status = Gtk.Label(xalign=0, hexpand=True, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR,
                                lines=3, ellipsize=Pango.EllipsizeMode.END, accessible_role=Gtk.AccessibleRole.STATUS)

    def size_for_owner(self, owner, width, height):
        if owner.get_surface():
            monitor = owner.get_display().get_monitor_at_surface(owner.get_surface())
            if monitor:
                bounds = monitor.get_geometry()
                width = min(width, int(bounds.width * .95))
                height = min(height, int(bounds.height * .9))
        self.set_default_size(width, height)

    def feedback(self, message):
        self.status.set_text(message)
        self.status.set_tooltip_text(message)
        if self.status.get_mapped() and Gtk.get_minor_version() >= 14:
            self.status.announce(message, Gtk.AccessibleAnnouncementPriority.MEDIUM)

    def key(self, key):
        if key == Gdk.KEY_Escape:
            self.close()
            return True
        return False


class Picker(Dialog):
    def __init__(self, app):
        self.app, self.library = app, app.library
        self.compact = not self.library.themes
        dimensions = (660, 238) if self.compact else (1040, 680)
        super().__init__(app.owner, "Color themes", *dimensions)
        self.manager = self.catalog = self.mode = None
        self.cards = []
        self.columns = 1
        self.heading = Gtk.Box(spacing=14)
        self.heading.append(text("Color themes", "title-2"))
        self.hint = text("", expand=True)
        self.heading.append(self.hint)
        self.layout.append(self.heading)
        self.grid = Gtk.Grid(column_homogeneous=True, row_spacing=14, column_spacing=14,
                             valign=Gtk.Align.START, margin_end=6, margin_start=4, margin_top=4, margin_bottom=4)
        self.grid.update_property([Gtk.AccessibleProperty.LABEL], ["Color themes"])
        # Do not let the previous three-column minimum constrain a resize to one column.
        self.scroll = Gtk.ScrolledWindow(child=self.grid, hscrollbar_policy=Gtk.PolicyType.EXTERNAL,
                                         min_content_height=90, vexpand=True)
        self.scroll.get_vadjustment().connect("changed", self.reveal)
        self.layout.append(self.scroll)
        self.footer = Gtk.Box(spacing=8)
        self.footer.append(self.status)
        commands = Gtk.Box(spacing=8, halign=Gtk.Align.END)
        self.manage = command("Add/remove themes", self.show_manager)
        commands.append(self.manage)
        done = command("Done", self.close, primary=True)
        done.set_size_request(84, -1)
        commands.append(done)
        self.footer.append(commands)
        self.layout.append(self.footer)
        self.connect("realize", lambda _: self.get_surface().connect("layout", self.arrange))
        self.refresh()
        self.set_focus(next((c.button for c in self.cards if c.button.get_active()), self.cards[0].button))

    def show_manager(self):
        if self.manager is None:
            self.manager = Manager(self)
            self.manager.connect("unrealize", self._closed)
        self.manager.present()

    def _closed(self, *_):
        self.manager = None
        self.manage.grab_focus()

    def refresh(self):
        mode = "dark" if self.app.dark else "light"
        if self.catalog is not self.library.themes:
            self.catalog = self.library.themes
            if self.compact and self.catalog:
                self.compact = False
                self.size_for_owner(self.app.owner, 1040, 680)
            overrides = {c.current["id"] for c in self.cards if c.other and self.mode == mode
                         and c.current["appearance"] != mode}
            for card in self.cards:
                self.grid.remove(card.cell)
            self.cards = [Card(self, 0)]
            for i, (theme, other) in enumerate(self.library.groups(), 1):
                if other and theme["appearance"] != mode:
                    theme, other = other, theme
                if other and other["id"] in overrides:
                    theme, other = other, theme
                self.cards.append(Card(self, i, theme, other))
            for i, card in enumerate(self.cards):
                self.grid.attach(card.cell, 0, i, 1, 1)
            hint = ("Use Add/remove themes to import a JSON theme or collection." if not self.catalog else
                    "Use the sun or moon to preview. Select a card to apply it." if any(c.other for c in self.cards)
                    else "Choose a theme to apply it immediately.")
            self.hint.set_text(hint)
            self.hint.set_tooltip_text(hint)
        for card in self.cards:
            if self.mode != mode and card.other and card.current["appearance"] != mode:
                card.current, card.other = card.other, card.current
                card.render()
            else:
                card.mark()
        self.mode = mode
        self.position()
        self.feedback(self.app.message)

    def arrange(self, surface, width, height):
        em = self.grid.create_pango_layout("M").get_pixel_size()[0]
        narrow = width < max(540, 46 * em)
        for container in (self.heading, self.footer):
            container.set_orientation(Gtk.Orientation.VERTICAL if narrow else Gtk.Orientation.HORIZONTAL)
        self.heading.set_spacing(4 if narrow else 14)
        count = max(1, min(3, (width - 40) // max(300, 20 * em)))
        if count != self.columns:
            self.columns = count
            self.position()

    def position(self):
        self.cards.sort(key=lambda c: (c.current["name"].casefold() if c.current else "", c.order))
        for i, card in enumerate(self.cards):
            child = self.grid.get_layout_manager().get_layout_child(card.cell)
            if not i:
                child.props.column_span = self.columns
            else:
                child.props.column = (i - 1) % self.columns
                child.props.row = 1 + (i - 1) // self.columns
        self.reveal()

    def reveal(self, *_):
        def scroll():
            if self.get_mapped():
                for card in self.cards:
                    if self.get_focus() in (card.button, card.variant) and self.get_focus():
                        valid, rect = card.cell.compute_bounds(self.grid)
                        if valid:
                            self.scroll.get_vadjustment().clamp_page(rect.get_y(), rect.get_y() + rect.get_height())
                        break
            return GLib.SOURCE_REMOVE
        GLib.idle_add(scroll)

    def key(self, key):
        i = next((i for i, c in enumerate(self.cards) if c.button == self.get_focus()), None)
        if i is None:
            return super().key(key)
        last = len(self.cards) - 1
        down = 1 if not i else i if (i - 1) // self.columns == (last - 1) // self.columns else i + self.columns
        dest = {Gdk.KEY_Home: 0, Gdk.KEY_End: last, Gdk.KEY_Left: i - 1, Gdk.KEY_Right: i + 1,
                Gdk.KEY_Up: i - self.columns, Gdk.KEY_Down: down, Gdk.KEY_Return: i, Gdk.KEY_space: i,
                Gdk.KEY_KP_Enter: i}.get(key)
        if dest is None:
            return super().key(key)
        card = self.cards[max(0, min(last, dest))]
        card.button.grab_focus()
        card.apply()
        self.reveal()
        return True


class Manager(Dialog):
    def __init__(self, picker):
        super().__init__(picker, "Add/remove themes", 640, 520)
        self.app, self.library = picker.app, picker.library
        self.chooser = self.confirmation = None
        self.layout.append(text("Your themes", "title-2"))
        hint = Gtk.Label(xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR,
                         label="Add a JSON theme or collection. PIA to qB Port skips existing IDs "
                               "and leaves the original file unchanged.")
        self.layout.append(hint)
        actions = Gtk.Box(spacing=8)
        self.add = command("Add themes…", lambda: self.choose("add"), primary=True)
        actions.append(self.add)
        actions.append(command("Export collection…", lambda: self.choose("whole")))
        self.layout.append(actions)
        self.rows = column()
        scroll = Gtk.ScrolledWindow(child=self.rows, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                    min_content_height=70, vexpand=True)
        scroll.update_property([Gtk.AccessibleProperty.LABEL], ["Imported themes"])
        self.layout.append(scroll)
        self.layout.append(self.status)
        close = command("Close", self.close)
        close.set_halign(Gtk.Align.END)
        close.set_size_request(88, -1)
        self.layout.append(close)
        self.populate()
        self.feedback(self.library.error or self.library.warning or "")
        self.set_focus(self.add)

    def populate(self):
        while self.rows.get_first_child():
            self.rows.remove(self.rows.get_first_child())
        if not self.library.themes:
            self.rows.append(text("No themes added yet.", "dim-label"))
        for theme in self.library.themes:
            row = Gtk.Box(spacing=8, margin_end=8)
            row.add_css_class("palette-item")
            caption = column(3)
            caption.append(text(display(theme["name"]), "heading", True))
            identifier = text(theme["appearance"].title() + " · " + display(theme["id"]), "palette-id", True)
            identifier.add_css_class("dim-label")
            caption.append(identifier)
            caption.set_tooltip_text(title(theme) + "\n" + display(theme["id"]))
            row.append(caption)
            if self.library.partner(theme):
                export = Gtk.MenuButton(label="Export…")
                popover = Gtk.Popover()
                actions = column(4)
                for mode, label in (("single", "Export theme…"), ("pair", "Export light and dark together…"),
                                    ("split", "Export light and dark separately…")):
                    def select(t=theme, action=mode, menu=popover):
                        menu.popdown()
                        self.choose(action, t)
                    actions.append(command(label, select))
                popover.set_child(actions)
                export.set_popover(popover)
            else:
                export = command("Export…", lambda t=theme: self.choose("single", t))
            remove = command("Remove…", lambda t=theme: self.confirm(t))
            for button, verb in ((export, "Export"), (remove, "Remove")):
                describe(button, f"{verb} {title(theme)} ({display(theme['id'])})")
                button.set_valign(Gtk.Align.CENTER)
                row.append(button)
            self.rows.append(row)

    def confirm(self, theme):
        active = self.library.selected is theme
        detail = display(theme["id"]) + "\nThe original file stays unchanged."
        if active:
            detail += " PIA to qB Port will use System Default."
        dialog = Gtk.MessageDialog(transient_for=self, modal=True, destroy_with_parent=True,
                                   text=f"Remove {title(theme)}?", secondary_text=detail)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Remove", Gtk.ResponseType.ACCEPT)
        dialog.set_default_response(Gtk.ResponseType.CANCEL)
        dim_parent(dialog, self)

        def response(window, action):
            self.confirmation = None
            window.destroy()
            if action != Gtk.ResponseType.ACCEPT:
                return
            try:
                self.library.remove(theme)
                if active:
                    self.app.begin_fade()
                self.app.update()
                self.populate()
                self.feedback("Theme removed." + (" System Default selected." if active else ""))
            except (ValueError, OSError):
                self.feedback("Could not remove theme. Check the library and reopen Settings.")
            self.add.grab_focus()

        dialog.connect("response", response)
        self.confirmation = dialog
        dialog.present()

    def choose(self, mode, theme=None):
        action = {"add": Gtk.FileChooserAction.OPEN, "split": Gtk.FileChooserAction.SELECT_FOLDER}.get(
            mode, Gtk.FileChooserAction.SAVE)
        chooser = Gtk.FileChooserNative.new("Add themes" if mode == "add" else "Export themes",
                                            self, action, None, None)
        if mode != "split":
            pattern = Gtk.FileFilter()
            pattern.set_name("JSON themes")
            pattern.add_pattern("*.[jJ][sS][oO][nN]")
            chooser.add_filter(pattern)
        if action == Gtk.FileChooserAction.SAVE:
            try:
                name = filename(theme["name"]) if theme else "Color themes.json"
            except ValueError:
                name = "theme.json"
            chooser.set_current_name(name)

        def response(dialog, result):
            file = dialog.get_file()
            self.shade.set_visible(False)
            self.chooser = None
            dialog.destroy()
            if result == Gtk.ResponseType.ACCEPT:
                if not file or not file.get_path():
                    self.feedback("Choose a local file or folder.")
                else:
                    self.transfer(mode, Path(file.get_path()), theme)
            self.add.grab_focus()

        chooser.connect("response", response)
        self.chooser = chooser
        self.shade.set_visible(True)
        chooser.show()

    def transfer(self, mode, path, theme=None):
        try:
            if mode == "add":
                added, skipped = self.library.add(path)
                if added:
                    self.populate()
                    self.app.update()
                message = f"Added {added} theme{'s' if added != 1 else ''}."
                if skipped:
                    message += f" Skipped {skipped} existing ID{'s' if skipped != 1 else ''}."
                self.feedback(message if added or skipped else "This collection has no themes.")
            else:
                self.library.export(path, mode, theme)
                self.feedback("Exported both variants separately." if mode == "split" else "Exported themes.")
        except FileExistsError:
            self.feedback("A file already exists. Choose another name or folder.")
        except (ValueError, OSError):
            self.feedback("Could not add themes. Check the file and library." if mode == "add" else
                          "Could not export themes. Check the destination and file name.")
