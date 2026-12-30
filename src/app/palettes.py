"""Private appearance preferences and Theme Builder JSON transfer for GTK."""

from copy import deepcopy
from decimal import Decimal, InvalidOperation
import errno
import fcntl
import json
import os
from pathlib import Path
import re
import stat
import tempfile

BUNDLE = Path(__file__).resolve().parent / "assets" / "JAM Themes.json"
USER_THEMES = "User Themes.json"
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


def encode(document):
    data = _normalize(deepcopy(document))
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


class CollectionError(ValueError):
    """An actionable, path-free message for the theme manager."""


def _save(path, raw, expected, guard=None):
    # Serialize the final check and replace across app windows. Lock the
    # directory so the lock survives file replacement without a sidecar.
    if path.parent.is_symlink():
        raise CollectionError("Choose the original folder instead of a symbolic link.")
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not path.parent.stat().st_mode & 0o222:
        raise PermissionError()
    temp = _stage(path, raw)
    try:
        fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if guard:
                guard()
            if expected is None:
                os.link(temp, path)
            else:
                mode = path.stat().st_mode
                if not mode & 0o222 or not os.access(path, os.W_OK):
                    raise PermissionError()
                temp.chmod(mode & 0o777)
                if _read(path) != expected:
                    raise CollectionError(f"{path.name} changed. Reopen Color themes before editing.")
                temp.replace(path)
        finally:
            os.close(fd)
    finally:
        temp.unlink(missing_ok=True)


def profile():
    config = Path(os.environ.get("XDG_CONFIG_HOME", ""))
    if not config.is_absolute():
        config = Path.home() / ".config"
    return config / "PIA to qB Port" / "appearance-v1"


def filename(name):
    stem = name.split(".")[0].rstrip(" ").upper()
    if (len(name.encode()) > 250 or re.search(r'[\x00-\x1f<>:"/\\|?*]', name)
            or re.fullmatch(r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³]", stem)):
        raise ValueError("Invalid file name. Export the variants individually.")
    return name + ".json"


def colors(theme):
    return {role: theme["swatches"][theme["roles"][role]] for role in ROLES}


class _Collection:
    """An independent file snapshot. A failed read never becomes a writable empty file."""

    def __init__(self, path):
        self.path = path
        self.original = self.error = None
        self.document = {"themes": []}
        try:
            if path.parent.is_symlink():
                raise ValueError()
            self.original = _read(path)
            self.document = decode(self.original)
        except FileNotFoundError:
            pass
        except (ValueError, OSError):
            self.error = f"Cannot read {path.name}. Repair the file and reopen Color themes."

    def check_current(self):
        # A personal override created in another window can change the owner.
        try:
            raw = _read(self.path)
        except FileNotFoundError:
            raw = None
        except (ValueError, OSError):
            if self.error:
                return
            raise
        if self.path.parent.is_symlink() or raw != self.original:
            raise CollectionError(f"{self.path.name} changed. Reopen Color themes before editing.")

    def save(self, themes, guard=None):
        if self.error:
            raise CollectionError(self.error)
        document = {**self.document, "themes": themes}
        raw = encode(document)
        try:
            _save(self.path, raw, self.original, guard)
        except (FileNotFoundError, FileExistsError, BlockingIOError) as exc:
            raise CollectionError(f"{self.path.name} changed or is busy. Reopen Color themes.") from exc
        except OSError as exc:
            if isinstance(exc, PermissionError) or exc.errno == errno.EROFS:
                raise CollectionError(f"{self.path.name} or its folder is read-only.") from exc
            raise
        self.document, self.original = document, raw


class Library:
    def __init__(self):
        folder = profile()
        self.path, self.preference = folder / USER_THEMES, folder / "appearance.dat"
        self.reload()

    def reload(self):
        self.defaults = _Collection(BUNDLE)
        self.personal = _Collection(self.path)
        self._merge()
        self.selection = "System"
        self.saved = self.notice = None
        try:
            if self.preference.parent.is_symlink():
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
            self.notice = "The selected appearance is unavailable. Using System Default."

    @property
    def warning(self):
        return " ".join(filter(None, (self.defaults.error, self.personal.error, self.notice)))

    def _merge(self):
        self.index = {}
        self.owners = {}
        for source in (self.defaults, self.personal):
            for item in source.document["themes"]:
                key = item["id"].casefold()
                self.index[key] = item
                self.owners[key] = source
        self.themes = sorted(self.index.values(), key=lambda t: t["name"].casefold())

    def owner(self, theme):
        key = theme["id"].casefold()
        if self.index.get(key) is not theme:
            raise CollectionError("Choose a theme in the current library.")
        return self.owners[key]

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
            raw = selection.encode()
            _save(self.preference, raw, self.saved)
            self.saved = raw
            self.notice = None
        except (OSError, ValueError):
            self.notice = "Could not remember the appearance. It applies only to this session."

    def add(self, path):
        if self.personal.error:
            raise CollectionError(self.personal.error)
        incoming = decode(_read(path), single=True)["themes"]
        personal = self.personal.document["themes"]
        known = {item["id"].casefold() for item in personal}
        # Identical defaults stay installed only. A distinct personal version
        # takes priority without modifying or duplicating the installed file.
        new = [t for t in incoming if t["id"].casefold() not in known
               and t != self.index.get(t["id"].casefold())]
        if new:
            self.personal.save(personal + new)
            self._merge()
        return len(new), len(incoming) - len(new)

    def remove(self, theme):
        active = self.selected is theme
        source = self.owner(theme)
        guard = self.personal.check_current if source is self.defaults else None
        source.save([t for t in source.document["themes"] if t is not theme], guard)
        self._merge()
        if active:
            self.choose("System")

    def export(self, destination, mode, theme=None):
        document = {**self.defaults.document, **self.personal.document}
        if mode == "whole":
            items = self.themes
        elif mode == "single":
            items = [theme]
            document = self.owner(theme).document
        else:
            other = self.partner(theme)
            if not other or mode not in ("pair", "split"):
                raise ValueError("Choose a linked pair.")
            items = sorted((theme, other), key=lambda t: t["appearance"] == "dark")
            if self.owner(theme) is self.owner(other):
                document = self.owner(theme).document
        if mode != "split":
            files = {destination: encode({**document, "themes": items})}
        else:
            shared = items[0]["name"].casefold() == items[1]["name"].casefold()
            files = {}
            for item in items:
                suffix = " " + item["appearance"].title() if shared else ""
                target = destination / filename(item["name"] + suffix)
                files[target] = encode({**self.owner(item).document, "themes": [item]})
        for target in files:
            if target.resolve() in (self.path.resolve(), BUNDLE.resolve()):
                raise CollectionError("Choose a file outside the installed and personal collections.")
            if target.exists() or target.is_symlink():
                raise FileExistsError("Choose a different destination.")
        staged = {}
        try:
            for path, data in files.items():
                staged[path] = _stage(path, data)
            for path, temp in staged.items():
                os.link(temp, path)
        finally:
            for temp in staged.values():
                temp.unlink(missing_ok=True)
