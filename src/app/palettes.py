"""Private appearance preferences and Theme Builder JSON transfer for GTK."""

from copy import deepcopy
from decimal import Decimal, InvalidOperation
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tempfile

BUNDLE = Path(__file__).resolve().parent / "assets" / "JAM Themes.json"
LEGACY_IDS = Path(__file__).resolve().with_name("legacy-theme-ids.sha256")
HISTORY = "piaOfferedThemeIds"
MAX_BYTES = 16 * 1024 * 1024
SOURCE = "https://github.com/JramJAM"
SWATCHES = ("s1", "s2", "s3", "s4", "s5")
ROLES = """appBackground navigationBackground surface alternateSurface elevatedSurface
primaryText secondaryText navigationText disabledText decorativeBorder controlBorder
selectedBorder focusIndicator navigationFocus primaryAction onPrimaryAction primaryHover
onPrimaryHover primaryPressed onPrimaryPressed secondaryAction onSecondaryAction inputBackground
inputText placeholder inputBorder selectedBackground selectedForeground linkText linkHover
modalScrim graphicAccent successBackground successForeground warningBackground warningForeground
errorBackground errorForeground informationBackground informationForeground""".split()


def _unique(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("Duplicate JSON property.")
    return result


def _check_tree(value, depth=0):
    if isinstance(value, (dict, list)):
        if depth >= 64:
            raise ValueError("Too many nested objects.")
        for item in value:
            _check_tree(item, depth + 1)
            if isinstance(value, dict):
                _check_tree(value[item], depth + 1)
    elif isinstance(value, str):
        value.encode("utf-8")  # Reject unpaired surrogates even in extension data.


def _legacy_fields(obj):
    version = obj.pop("schemaVersion", 2)
    if type(version) is not int or version != 2:
        raise ValueError("Unsupported schema version.")
    obj.pop("collectionVersion", None)


def _nonblank(value):
    return isinstance(value, str) and bool(value.strip())


def _normalize(document):
    """Validate and migrate a detached document before exposing any entries."""
    themes = document.get("themes") if isinstance(document, dict) else None
    if not isinstance(themes, list) or not _nonblank(document.get("collectionVersion", "2")):
        raise ValueError("Expected a theme collection.")
    _legacy_fields(document)
    document.pop("Source", None)
    ids = set()
    for theme in themes:
        if not isinstance(theme, dict):
            raise ValueError("Expected a theme object.")
        _legacy_fields(theme)
        for key in ("id", "pairedThemeId"):
            if key == "pairedThemeId" and key not in theme:
                continue
            value = theme.get(key)
            if not _nonblank(value) or value.strip() != value:
                raise ValueError("Expected a nonblank ID without surrounding spaces.")
        key = theme["id"].casefold()
        if key in ids:
            raise ValueError("Duplicate theme ID.")
        ids.add(key)
        if not _nonblank(theme.get("name")) or theme.get("appearance") not in ("light", "dark"):
            raise ValueError("Each theme needs a name and light or dark appearance.")
        if not isinstance(theme.get("description", ""), str):
            raise ValueError("Expected a text description.")
        if theme.get("description") == "":
            del theme["description"]
        order = theme.pop("sourceOrder", 1)
        if type(order) is not int or not 1 <= order <= 2147483647:
            raise ValueError("Invalid source order.")
        colors, roles = theme.get("swatches"), theme.get("roles")
        if not isinstance(colors, dict) or any(
                not isinstance(colors.get(k), str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", colors[k])
                for k in SWATCHES):
            raise ValueError("Expected five #RRGGBB swatches.")
        if not isinstance(roles, dict) or any(roles.get(k) not in SWATCHES for k in ROLES):
            raise ValueError("Each color role must reference s1 through s5.")
        old = theme.get("treatments", {})
        if not isinstance(old, dict):
            raise ValueError("Invalid treatments.")
        for state in ("hover", "pressed", "selected", "focus", "disabled"):
            if not _nonblank(old.pop(state, "default")):
                raise ValueError("Invalid state treatment.")
        for obj in (theme, old):
            opacity = obj.get("scrimOpacity", 0)
            if type(opacity) not in (int, Decimal) or not 0 <= opacity <= 1:
                raise ValueError("Dialog opacity must be between 0 and 1.")
        if "scrimOpacity" in old:
            theme.setdefault("scrimOpacity", old.pop("scrimOpacity"))
        if not old:
            theme.pop("treatments", None)
        if theme.get("scrimOpacity") == Decimal("0.48"):
            del theme["scrimOpacity"]
    return document


def _reject_number(_):
    raise ValueError("Invalid JSON number.")


def decode(raw, single=False):
    if len(raw) > MAX_BYTES:
        raise ValueError("Choose a file no larger than 16 MiB.")
    try:
        data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique,
                          parse_float=Decimal, parse_constant=_reject_number)
        _check_tree(data)
    except (InvalidOperation, RecursionError, UnicodeError) as exc:
        raise ValueError("Invalid theme JSON.") from exc
    if single and isinstance(data, dict) and "themes" not in data and "swatches" in data:
        data = {"themes": [data]}
    return _normalize(data)


def _json(value):
    # The standard encoder would coerce precise extension data to binary floats.
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        return "{" + ",".join(json.dumps(k, ensure_ascii=False) + ":" + _json(v)
                              for k, v in value.items()) + "}"
    if isinstance(value, list):
        return "[" + ",".join(map(_json, value)) + "]"
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def encode(document, *, private=False):
    data = _normalize(deepcopy(document))
    if not private:
        data.pop(HISTORY, None)
    raw = _json({"Source": SOURCE, **data}).encode("utf-8")
    if len(raw) > MAX_BYTES:
        raise ValueError("The collection exceeds 16 MiB.")
    return raw


def _read(path):
    if path.is_symlink() or not stat.S_ISREG(path.stat().st_mode):
        raise ValueError("Choose a regular file.")
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Choose a file no larger than 16 MiB.")
    return raw


def _stage(path, raw):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        try:
            temp.write(raw)
            temp.flush()
            os.fsync(temp.fileno())
        except OSError:
            os.unlink(temp.name)
            raise
    return Path(temp.name)


def _save(path, raw, expected):
    temp = _stage(path, raw)
    try:
        if expected is None:
            os.link(temp, path)  # Atomic publication without clobbering another writer.
        else:
            if _read(path) != expected or not path.stat().st_mode & 0o222:
                raise ValueError("File changed or read-only. Reopen Settings.")
            temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def profile():
    config = Path(os.environ.get("XDG_CONFIG_HOME", ""))
    if not config.is_absolute():
        config = Path.home() / ".config"
    # A separate version boundary intentionally leaves every legacy file untouched.
    return config / "PIA to qB Port" / "appearance-v1"


def filename(name):
    stem = name.split(".")[0].rstrip(" ").upper()
    if (len(name.encode()) > 250 or re.search(r'[\x00-\x1f<>:"/\\|?*]', name)
            or re.fullmatch(r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³]", stem)):
        raise ValueError("Invalid file name. Export the variants individually.")
    return name + ".json"


def colors(theme):
    return {role: theme["swatches"][theme["roles"][role]] for role in ROLES}


def _fingerprint(theme):
    return hashlib.sha256(theme["id"].casefold().encode("utf-8")).hexdigest()


def _history(document):
    # Only profiles created before update tracking need the old ID fingerprints.
    if HISTORY in document:
        values = document[HISTORY]
    else:
        values = _read(LEGACY_IDS).decode("ascii").splitlines()
        if not values:
            raise ValueError("Missing legacy theme IDs.")
    if not isinstance(values, list) or any(not isinstance(v, str) or not re.fullmatch(r"[a-f0-9]{64}", v)
                                           for v in values):
        raise ValueError("Invalid theme update history.")
    return set(values)


class Library:
    def __init__(self):
        folder = profile()
        self.path, self.preference = folder / "color-themes.json", folder / "appearance.dat"
        self.selection = "System"
        self.original = self.saved = self.error = self.warning = None
        self.document = {"themes": []}
        self.offered = set()
        try:
            if folder.is_symlink():
                raise ValueError()
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            try:
                raw = _read(self.path)
            except FileNotFoundError:
                pass
            else:
                self.document = decode(raw)
                self.original = raw
                self.offered = _history(self.document)
            self._update_bundle()
        except (ValueError, OSError):
            self.error = "Cannot load or save color themes. Check JAM Themes.json and color-themes.json, then reopen Settings."
        self._index()
        try:
            if folder.is_symlink():
                raise ValueError()
            self.saved = _read(self.preference)
            value = self.saved.decode("utf-8")
            if value in ("System", "Light", "Dark"):
                self.selection = value
            elif value.startswith("theme:") and value[6:].casefold() in self.index:
                self.selection = "theme:" + self.index[value[6:].casefold()]["id"]
            else:
                raise ValueError()
        except FileNotFoundError:
            pass
        except (ValueError, OSError):
            self.warning = "The selected appearance is unavailable. Using System Default."

    def _update_bundle(self):
        try:
            bundle = decode(_read(BUNDLE))
        except (OSError, ValueError):
            self.warning = "Cannot read JAM Themes.json. Restore the file and reopen Settings."
            return
        if self.original is None:
            bundle.pop(HISTORY, None)
            self.document = bundle
            themes = self.themes
        else:
            existing = {theme["id"].casefold() for theme in self.themes}
            themes = self.themes + [theme for theme in bundle["themes"]
                                    if theme["id"].casefold() not in existing
                                    and _fingerprint(theme) not in self.offered]
        self.offered.update(map(_fingerprint, bundle["themes"]))
        self.offered.update(map(_fingerprint, self.themes))
        if len(themes) != len(self.themes) or self.document.get(HISTORY) != sorted(self.offered):
            self._commit(themes)

    @property
    def themes(self):
        return self.document["themes"]

    def _index(self):
        self.index = {t["id"].casefold(): t for t in self.themes}

    @property
    def selected(self):
        if self.selection.startswith("theme:"):
            return self.index.get(self.selection[6:].casefold())
        return None

    def partner(self, theme):
        if theme:
            other = self.index.get(theme.get("pairedThemeId", "").casefold())
            if (other and other["appearance"] != theme["appearance"]
                    and other.get("pairedThemeId", "").casefold() == theme["id"].casefold()):
                return other
        return None

    def groups(self):
        seen = set()
        for theme in self.themes:
            if theme["id"] not in seen:
                other = self.partner(theme)
                if other:
                    seen.add(other["id"])
                yield theme, other

    def choose(self, selection):
        self.selection = selection
        try:
            if self.path.parent.is_symlink():
                raise ValueError()
            raw = selection.encode()
            _save(self.preference, raw, self.saved)
            self.saved = raw
            self.warning = None
        except (OSError, ValueError):
            self.warning = "Could not remember the appearance. It applies only to this session."

    def _commit(self, themes):
        if self.error:
            raise ValueError(self.error)
        if self.path.parent.is_symlink():
            raise ValueError("Reopen Settings before editing this library.")
        offered = self.offered.union(map(_fingerprint, self.themes), map(_fingerprint, themes))
        document = {**self.document, "themes": themes, HISTORY: sorted(offered)}
        raw = encode(document, private=True)
        _save(self.path, raw, self.original)
        self.document, self.original = document, raw
        self.offered = offered
        self._index()

    def add(self, path):
        incoming = decode(_read(path), single=True)["themes"]
        new = [t for t in incoming if t["id"].casefold() not in self.index]
        if new:
            self._commit(self.themes + new)
        return len(new), len(incoming) - len(new)

    def remove(self, theme):
        active = self.selected is theme
        self._commit([t for t in self.themes if t is not theme])
        if active:
            self.choose("System")

    def export(self, destination, mode, theme=None):
        if self.error:
            raise ValueError(self.error)
        if mode == "whole":
            items = self.themes
        elif mode == "single":
            items = [theme]
        else:
            other = self.partner(theme)
            if not other or mode not in ("pair", "split"):
                raise ValueError("Choose a linked pair.")
            items = sorted((theme, other), key=lambda t: t["appearance"] == "dark")
        if mode != "split":
            _save(destination, encode({**self.document, "themes": items}), None)
            return
        shared = items[0]["name"].casefold() == items[1]["name"].casefold()
        files = {}
        for item in items:
            suffix = " " + item["appearance"].title() if shared else ""
            target = destination / filename(item["name"] + suffix)
            if target.exists() or target.is_symlink():
                raise FileExistsError("Choose a different folder.")
            files[target] = encode({**self.document, "themes": [item]})
        staged = {}
        try:
            for path, data in files.items():
                staged[path] = _stage(path, data)
            for path, temp in staged.items():
                os.link(temp, path)
        finally:
            for temp in staged.values():
                temp.unlink(missing_ok=True)
