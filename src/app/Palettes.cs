// SPDX-FileCopyrightText: 2026 JramJAM
// SPDX-License-Identifier: LicenseRef-MIT-Plus-Commons-Clause-1.0
// Compiled in memory by Windows PowerShell 5.1. Keep this compatible with C# 5.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using Map = System.Collections.Generic.Dictionary<string, object>;
using Items = System.Collections.Generic.List<object>;

namespace Pia
{
    // The built-in PowerShell 5 JSON converter folds case, drops duplicate keys
    // and changes some dates and numbers. Keep unknown JSON literals lossless.
    internal sealed class ThemeJson
    {
        internal const int Limit = 16 * 1024 * 1024;
        internal static readonly Encoding Utf8 = new UTF8Encoding(false, true);
        private static readonly Regex Literal = new Regex(
            @"\G(?:true|false|null|-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?)");
        private const string Escapes = "\"\\/bfnrt";
        private const string Decoded = "\"\\/\b\f\n\r\t";
        private readonly string text;
        private int pos;

        private sealed class Token
        {
            public string Raw;
            public override string ToString() { return Raw; }
        }

        private ThemeJson(byte[] bytes)
        {
            text = Utf8.GetString(bytes);
            if (text.Length > 0 && text[0] == '\uFEFF') pos++;
        }

        private void Space()
        {
            while (pos < text.Length && " \t\r\n".IndexOf(text[pos]) >= 0) pos++;
        }

        private bool Take(char ch)
        {
            Space();
            if (pos == text.Length || text[pos] != ch) return false;
            pos++;
            return true;
        }

        private static InvalidDataException Invalid()
        {
            return new InvalidDataException("Invalid JSON. Choose a Theme Builder file.");
        }

        private string ReadString()
        {
            if (!Take('"')) throw Invalid();
            var result = new StringBuilder();
            while (pos < text.Length)
            {
                char ch = text[pos++];
                if (ch == '"')
                {
                    string value = result.ToString();
                    Utf8.GetByteCount(value); // Reject unmatched surrogate escapes.
                    return value;
                }
                if (ch < ' ') throw Invalid();
                if (ch == '\\')
                {
                    if (pos == text.Length) throw Invalid();
                    char code = text[pos++];
                    if (code == 'u')
                    {
                        ushort hex;
                        if (pos + 4 > text.Length || !ushort.TryParse(text.Substring(pos, 4),
                            NumberStyles.AllowHexSpecifier, CultureInfo.InvariantCulture, out hex)) throw Invalid();
                        pos += 4;
                        ch = (char)hex;
                    }
                    else
                    {
                        int index = Escapes.IndexOf(code);
                        if (index < 0) throw Invalid();
                        ch = Decoded[index];
                    }
                }
                result.Append(ch);
            }
            throw Invalid();
        }

        private object Read(int depth)
        {
            if (Take('{'))
            {
                if (depth >= 64) throw Invalid();
                var obj = new Map();
                if (Take('}')) return obj;
                do
                {
                    string name = ReadString();
                    if (obj.ContainsKey(name) || !Take(':')) throw Invalid();
                    obj.Add(name, Read(depth + 1));
                } while (Take(','));
                if (!Take('}')) throw Invalid();
                return obj;
            }
            if (Take('['))
            {
                if (depth >= 64) throw Invalid();
                var list = new Items();
                if (Take(']')) return list;
                do { list.Add(Read(depth + 1)); } while (Take(','));
                if (!Take(']')) throw Invalid();
                return list;
            }
            if (pos < text.Length && text[pos] == '"') return ReadString();
            var literal = Literal.Match(text, pos);
            if (!literal.Success) throw Invalid();
            pos += literal.Length;
            return new Token { Raw = literal.Value };
        }

        private static void Write(StringBuilder output, object item)
        {
            if (item is string)
            {
                output.Append('"');
                foreach (char ch in (string)item)
                {
                    int index = Decoded.IndexOf(ch);
                    if (index >= 0 && ch != '/') output.Append('\\').Append(Escapes[index]);
                    else if (ch < ' ') output.Append("\\u").Append(((int)ch).ToString("X4"));
                    else output.Append(ch);
                }
                output.Append('"');
            }
            else if (item is Map)
            {
                output.Append('{');
                bool first = true;
                foreach (var pair in (Map)item)
                {
                    if (!first) output.Append(',');
                    first = false;
                    Write(output, pair.Key);
                    output.Append(": ");
                    Write(output, pair.Value);
                }
                output.Append('}');
            }
            else if (item is Items)
            {
                output.Append('[');
                bool first = true;
                foreach (var child in (Items)item)
                {
                    if (!first) output.Append(',');
                    first = false;
                    Write(output, child);
                }
                output.Append(']');
            }
            else output.Append(((Token)item).Raw);
        }

        internal static byte[] Serialize(Map collection, IEnumerable<Palette> themes)
        {
            var output = new Map { { "Source", "https://github.com/JramJAM" } };
            foreach (var pair in collection)
                if (pair.Key != "themes" && pair.Key != "Source") output.Add(pair.Key, pair.Value);
            output["themes"] = themes.Select(t => (object)t.Data).ToList();
            var json = new StringBuilder();
            Write(json, output);
            var bytes = Utf8.GetBytes(json.ToString());
            if (bytes.Length > Limit) throw new InvalidDataException("Collection exceeds 16 MiB.");
            return bytes;
        }

        private static readonly string[] Roles = (
            "appBackground navigationBackground surface alternateSurface elevatedSurface " +
            "primaryText secondaryText navigationText disabledText decorativeBorder " +
            "controlBorder selectedBorder focusIndicator navigationFocus primaryAction " +
            "onPrimaryAction primaryHover onPrimaryHover primaryPressed onPrimaryPressed " +
            "secondaryAction onSecondaryAction inputBackground inputText placeholder " +
            "inputBorder selectedBackground selectedForeground linkText linkHover " +
            "modalScrim graphicAccent successBackground successForeground warningBackground " +
            "warningForeground errorBackground errorForeground informationBackground informationForeground").Split(' ');

        private static string Text(Map obj, string key)
        {
            object value;
            if (!obj.TryGetValue(key, out value) || string.IsNullOrWhiteSpace(value as string))
                throw new InvalidDataException("Expected text for " + key + ".");
            return (string)value;
        }

        private static void Schema(Map obj)
        {
            if (obj == null) throw Invalid();
            if (obj.ContainsKey("schemaVersion") &&
                (!(obj["schemaVersion"] is Token) || obj["schemaVersion"].ToString() != "2"))
                throw new InvalidDataException("Unsupported schemaVersion.");
            obj.Remove("schemaVersion");
            obj.Remove("collectionVersion");
        }

        private static void Opacity(Map obj)
        {
            if (!obj.ContainsKey("scrimOpacity")) return;
            // Check the original digits at both boundaries before conversion to double.
            var number = obj["scrimOpacity"] as Token;
            if (number == null || !Regex.IsMatch(number.Raw, @"\A-?[0-9]")) throw Invalid();
            var parts = number.Raw.Split('e', 'E');
            var digits = parts[0].TrimStart('-').Split('.');
            string significant = string.Concat(digits).TrimStart('0');
            if (significant.Length == 0) return;
            int exponent = 0;
            if (parts.Length > 1 && !int.TryParse(parts[1], NumberStyles.AllowLeadingSign,
                    CultureInfo.InvariantCulture, out exponent))
                exponent = parts[1][0] == '-' ? int.MinValue : int.MaxValue;
            long places = significant.Length + (long)exponent - (digits.Length == 1 ? 0 : digits[1].Length);
            if (number.Raw[0] == '-' || places > 1 || (places == 1 && significant.TrimEnd('0') != "1"))
                throw new InvalidDataException("Dialog opacity must be between zero and one.");
            if (places == 0 && significant.TrimEnd('0') == "48") obj.Remove("scrimOpacity");
        }

        private static void Normalize(Map theme, HashSet<string> ids)
        {
            Schema(theme);
            string id = Text(theme, "id");
            if (id.Trim() != id || !ids.Add(id)) throw new InvalidDataException("Invalid or duplicate theme ID.");
            if (theme.ContainsKey("pairedThemeId"))
            {
                var other = Text(theme, "pairedThemeId");
                if (other.Trim() != other) throw Invalid();
            }
            Text(theme, "name");
            string mode = Text(theme, "appearance");
            if (mode != "light" && mode != "dark") throw Invalid();
            if (theme.ContainsKey("description"))
            {
                if (!(theme["description"] is string)) throw Invalid();
                if ((string)theme["description"] == "") theme.Remove("description");
            }
            if (theme.ContainsKey("sourceOrder"))
            {
                int order;
                if (!(theme["sourceOrder"] is Token) || !int.TryParse(theme["sourceOrder"].ToString(),
                    NumberStyles.None, CultureInfo.InvariantCulture, out order) || order <= 0) throw Invalid();
                theme.Remove("sourceOrder");
            }
            if (!theme.ContainsKey("swatches") || !(theme["swatches"] is Map) ||
                !theme.ContainsKey("roles") || !(theme["roles"] is Map)) throw Invalid();
            foreach (string key in new[] { "s1", "s2", "s3", "s4", "s5" })
                if (!Regex.IsMatch(Text((Map)theme["swatches"], key), @"\A#[a-fA-F0-9]{6}\z")) throw Invalid();
            foreach (string key in Roles)
                if (!Regex.IsMatch(Text((Map)theme["roles"], key), @"\As[1-5]\z")) throw Invalid();
            if (theme.ContainsKey("treatments"))
            {
                var states = theme["treatments"] as Map;
                if (states == null) throw Invalid();
                foreach (string key in new[] { "hover", "pressed", "selected", "focus", "disabled" })
                    if (states.ContainsKey(key)) { Text(states, key); states.Remove(key); }
                Opacity(states);
                if (states.ContainsKey("scrimOpacity") && !theme.ContainsKey("scrimOpacity"))
                    theme["scrimOpacity"] = states["scrimOpacity"];
                states.Remove("scrimOpacity");
                if (states.Count == 0) theme.Remove("treatments");
            }
            Opacity(theme);
        }

        internal static Map Parse(byte[] bytes, bool single)
        {
            var reader = new ThemeJson(bytes);
            var obj = reader.Read(0) as Map;
            reader.Space();
            if (obj == null || reader.pos != reader.text.Length) throw Invalid();
            if (single && !obj.ContainsKey("themes") && obj.ContainsKey("swatches"))
                obj = new Map { { "themes", new Items { obj } } };
            if (obj.ContainsKey("collectionVersion")) Text(obj, "collectionVersion");
            Schema(obj);
            obj.Remove("Source");
            if (!obj.ContainsKey("themes") || !(obj["themes"] is Items)) throw Invalid();
            var ids = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach (object entry in (Items)obj["themes"]) Normalize(entry as Map, ids);
            return obj;
        }
    }

    public sealed class Palette
    {
        internal readonly Map Data;
        internal Palette(Map data) { Data = data; }
        public string Id { get { return (string)Data["id"]; } }
        public string Name { get { return (string)Data["name"]; } }
        public string Mode { get { return Dark ? "Dark" : "Light"; } }
        public bool Dark { get { return (string)Data["appearance"] == "dark"; } }
        public string Description { get { return Data.ContainsKey("description") ? (string)Data["description"] : ""; } }
        public string PairedThemeId { get { return Data.ContainsKey("pairedThemeId") ? (string)Data["pairedThemeId"] : null; } }
        public double ScrimOpacity
        {
            get
            {
                if (!Data.ContainsKey("scrimOpacity")) return 0.48;
                double value;
                return double.TryParse(Data["scrimOpacity"].ToString(), NumberStyles.Float,
                    CultureInfo.InvariantCulture, out value) ? value : 0;
            }
        }
        public string Swatch(string key) { return (string)((Map)Data["swatches"])[key]; }
        public string Color(string role) { return Swatch((string)((Map)Data["roles"])[role]); }
        internal string Label { get { return Name + " (" + Mode + ")"; } }
    }

    public sealed class PalettePreview
    {
        public Palette Current { get; private set; }
        public Palette Alternate { get; private set; }
        internal readonly bool AppDark;
        internal PalettePreview(Palette current, Palette alternate, bool dark)
        {
            Current = current;
            Alternate = alternate;
            AppDark = dark;
            if (current.Dark != dark) Toggle();
        }
        public void Toggle()
        {
            if (Alternate == null) return;
            var old = Current;
            Current = Alternate;
            Alternate = old;
        }
        public string ToggleHelp
        {
            get { return Alternate == null ? "" : "Preview " + Alternate.Label + ". Select the card to apply it."; }
        }
    }

    public sealed class PaletteLibrary
    {
        private static readonly StringComparer Same = StringComparer.OrdinalIgnoreCase;
        private readonly string library, preference;
        private const string HistoryKey = "piaOfferedThemeIds";
        private Map collection = new Map();
        private HashSet<string> offered = new HashSet<string>(StringComparer.Ordinal);
        private byte[] original, savedPreference;
        private string unavailable, warning, catalogWarning;
        private Dictionary<string, Palette> index = new Dictionary<string, Palette>(Same);
        public Palette[] Themes { get; private set; }
        public Palette Selected { get; private set; }
        public string Mode { get; private set; }
        public string Warning { get { return unavailable ?? warning ?? catalogWarning; } }
        public string SelectionLabel
        {
            get
            {
                if (Selected == null) return Mode == "System" ? "System Default" : Mode + " mode";
                return Partner(Selected) == null ? Selected.Name : Selected.Label;
            }
        }

        public PaletteLibrary(string profileRoot, string bundledJsonPath)
        {
            Mode = "System";
            Themes = new Palette[0];
            // A new namespace is the migration boundary. Never consult or replace
            // old collections or selections, even when their IDs match the bundle.
            string folder = Path.Combine(profileRoot, "appearance-v1");
            library = Path.Combine(folder, "color-themes.json");
            preference = Path.Combine(folder, "appearance.dat");
            try
            {
                RejectLink(profileRoot);
                RejectLink(folder);
                RejectLink(library);
                Directory.CreateDirectory(folder);
                RejectLink(folder);
                try { original = ReadFile(library); }
                catch (FileNotFoundException) { }
                bool migrate = false;
                if (original != null)
                {
                    collection = ThemeJson.Parse(original, false);
                    SetThemes(Entries(collection));
                    migrate = !collection.ContainsKey(HistoryKey);
                    if (migrate)
                    {
                        // Old installations were offered the original IDs even if the
                        // user removed every one before installing a newer catalog.
                        string app = Path.GetDirectoryName(Path.GetDirectoryName(Path.GetFullPath(bundledJsonPath)));
                        string legacy = ThemeJson.Utf8.GetString(ReadFile(Path.Combine(app, "legacy-theme-ids.sha256")));
                        ReadHistory(legacy.Split(new[] { '\r', '\n' }, StringSplitOptions.RemoveEmptyEntries));
                        if (offered.Count == 0) throw new InvalidDataException("Missing migration history.");
                    }
                    else
                    {
                        ReadHistory(collection[HistoryKey] as Items);
                        collection.Remove(HistoryKey);
                    }
                }
                MergeCatalog(bundledJsonPath, migrate);
            }
            catch (Exception ex)
            {
                if (!FileError(ex)) throw;
                unavailable = "Cannot load your color theme library or its history. Check color-themes.json and the app files, then reopen Settings.";
            }
            try
            {
                if (File.Exists(preference))
                {
                    savedPreference = ReadFile(preference);
                    string value = ThemeJson.Utf8.GetString(savedPreference);
                    if (value == "Light" || value == "Dark" || value == "System") Mode = value;
                    else if (value.StartsWith("theme:", StringComparison.Ordinal) && Find(value.Substring(6)) != null)
                        Selected = Find(value.Substring(6));
                    else warning = "The selected color theme is unavailable. Using System Default.";
                }
            }
            catch (Exception ex)
            {
                if (!FileError(ex)) throw;
                warning = "Could not read appearance. Using System Default.";
            }
        }

        private void ReadHistory(IEnumerable<object> values)
        {
            if (values == null) throw new InvalidDataException("Invalid theme history.");
            foreach (object value in values)
            {
                var hash = value as string;
                if (hash == null || !Regex.IsMatch(hash, @"\A[0-9a-f]{64}\z"))
                    throw new InvalidDataException("Invalid theme history.");
                offered.Add(hash);
            }
        }

        private static string Fingerprint(string id)
        {
            using (var sha = SHA256.Create())
            {
                var hash = sha.ComputeHash(ThemeJson.Utf8.GetBytes(id.ToLowerInvariant()));
                return BitConverter.ToString(hash).Replace("-", "").ToLowerInvariant();
            }
        }

        private void MergeCatalog(string path, bool migrate)
        {
            // A bad catalog must never disable a healthy personal library.
            try
            {
                var bundle = ThemeJson.Parse(ReadFile(path), false);
                bundle.Remove(HistoryKey);
                if (original == null) collection = bundle;
                var history = new HashSet<string>(offered);
                foreach (var item in Themes) history.Add(Fingerprint(item.Id));
                var next = Themes.ToList();
                foreach (var item in Entries(bundle))
                    if (history.Add(Fingerprint(item.Id)) && Find(item.Id) == null) next.Add(item);
                if (original == null || migrate || history.Count != offered.Count)
                    Save(next.ToArray(), history);
            }
            catch (Exception ex)
            {
                if (!FileError(ex)) throw;
                catalogWarning = "Could not update color themes. Check JAM Themes.json and the settings folder, then reopen Settings.";
            }
        }

        private static bool FileError(Exception ex)
        {
            return ex is IOException || ex is InvalidDataException || ex is UnauthorizedAccessException ||
                ex is ArgumentException || ex is NotSupportedException || ex is System.Security.SecurityException;
        }

        private static void RejectLink(string path)
        {
            try
            {
                if ((File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0)
                    throw new IOException("Choose a file or folder that is not a link.");
            }
            catch (FileNotFoundException) { }
            catch (DirectoryNotFoundException) { }
        }

        private static byte[] ReadFile(string path)
        {
            RejectLink(path);
            using (var file = File.OpenRead(path)) return ReadBytes(file);
        }

        private static byte[] ReadBytes(Stream file)
        {
            if (file.Length > ThemeJson.Limit) throw new InvalidDataException("Choose a file no larger than 16 MiB.");
            using (var reader = new BinaryReader(file, ThemeJson.Utf8, true))
            {
                byte[] data = reader.ReadBytes((int)file.Length);
                if (data.Length != file.Length) throw new IOException("Could not read the entire file.");
                return data;
            }
        }

        private static string Stage(string path, byte[] data)
        {
            string temp = Path.Combine(Path.GetDirectoryName(path), Path.GetRandomFileName());
            var file = new FileStream(temp, FileMode.CreateNew, FileAccess.Write, FileShare.None);
            try
            {
                using (file) { file.Write(data, 0, data.Length); file.Flush(true); }
                return temp;
            }
            catch { File.Delete(temp); throw; }
        }

        private static void WriteFile(string path, byte[] data, byte[] expected)
        {
            RejectLink(Path.GetDirectoryName(path));
            RejectLink(path);
            string temp = Stage(path, data);
            try
            {
                if (expected == null) File.Move(temp, path);
                else
                {
                    using (var file = File.Open(path, FileMode.Open, FileAccess.Read, FileShare.Read | FileShare.Delete))
                    {
                        if (!expected.SequenceEqual(ReadBytes(file)))
                            throw new IOException("The library changed on disk. Reopen Settings and try again.");
                        File.Replace(temp, path, null);
                    }
                }
                temp = null;
            }
            finally { if (temp != null) File.Delete(temp); }
        }

        private static Palette[] Entries(Map document)
        {
            return ((Items)document["themes"]).Cast<Map>().Select(t => new Palette(t)).ToArray();
        }

        private void SetThemes(Palette[] next)
        {
            Themes = next;
            index = next.ToDictionary(t => t.Id, Same);
        }

        private Palette Find(string id)
        {
            Palette match;
            return id != null && index.TryGetValue(id, out match) ? match : null;
        }

        public Palette Partner(Palette theme)
        {
            if (theme == null) return null;
            var other = Find(theme.PairedThemeId);
            return other != null && other.Dark != theme.Dark && Same.Equals(other.PairedThemeId, theme.Id)
                ? other : null;
        }

        public PalettePreview[] CreatePreviews(bool dark, PalettePreview[] previous)
        {
            var manual = new HashSet<string>(Same);
            if (previous != null)
                foreach (var p in previous)
                    if (p != null && p.Alternate != null && p.AppDark == dark && p.Current.Dark != dark)
                        manual.Add(p.Current.Id);
            var cards = new List<PalettePreview>();
            var used = new HashSet<string>(Same);
            foreach (var theme in Themes)
            {
                if (!used.Add(theme.Id)) continue;
                var other = Partner(theme);
                if (other != null) used.Add(other.Id);
                var card = new PalettePreview(theme, other, dark);
                if (card.Alternate != null && manual.Contains(card.Alternate.Id)) card.Toggle();
                cards.Add(card);
            }
            return cards.OrderBy(p => p.Current.Name, StringComparer.CurrentCultureIgnoreCase).ToArray();
        }

        public void ToggleAppearance(bool dark, bool reset)
        {
            var other = Partner(Selected);
            if (reset) Switch("System");
            else if (other != null) Select(other.Id);
            else Switch(dark ? "Light" : "Dark");
        }

        public string ToggleHelp(bool dark)
        {
            var other = Partner(Selected);
            return "Click to switch to " + (other != null ? other.Label : dark ? "light mode" : "dark mode") +
                ". Right-click or Shift-click to restore System Default.";
        }

        public void Select(string id)
        {
            if (string.IsNullOrEmpty(id)) Switch("System");
            else if (Find(id) != null) Choose(Find(id), "System");
        }

        public void Switch(string mode)
        {
            if (mode == "System" || mode == "Light" || mode == "Dark") Choose(null, mode);
        }

        private void Choose(Palette selected, string mode)
        {
            Selected = selected;
            Mode = mode;
            try
            {
                string value = selected == null ? mode : "theme:" + selected.Id;
                var next = ThemeJson.Utf8.GetBytes(value);
                WriteFile(preference, next, savedPreference);
                savedPreference = next;
                warning = null;
            }
            catch (Exception ex)
            {
                if (!FileError(ex)) throw;
                warning = "Could not remember the appearance. It applies only to this session.";
            }
        }

        private void Save(Palette[] next, HashSet<string> history = null)
        {
            // Write the history and the collection in one atomic replacement.
            // Exports use the original metadata without this private field.
            if (history == null)
            {
                history = new HashSet<string>(offered);
                foreach (var item in Themes.Concat(next)) history.Add(Fingerprint(item.Id));
            }
            var profile = new Map(collection);
            profile[HistoryKey] = history.OrderBy(x => x, StringComparer.Ordinal).Cast<object>().ToList();
            var data = ThemeJson.Serialize(profile, next);
            WriteFile(library, data, original);
            original = data;
            offered = history;
            SetThemes(next);
        }

        public string Import(string path)
        {
            if (unavailable != null) return unavailable;
            try
            {
                var incoming = Entries(ThemeJson.Parse(ReadFile(path), true));
                if (incoming.Length == 0) return "This collection has no themes.";
                var added = incoming.Where(t => Find(t.Id) == null).ToArray();
                int skipped = incoming.Length - added.Length;
                if (added.Length == 0) return "Skipped " + skipped + ". All theme IDs are already in your library.";
                Save(Themes.Concat(added).ToArray());
                return (added.Length == 1 ? "Added 1 theme." : "Added " + added.Length + " themes.") +
                    (skipped == 0 ? "" : " Skipped " + skipped + " existing " + (skipped == 1 ? "ID." : "IDs."));
            }
            catch (Exception ex)
            {
                if (!FileError(ex)) throw;
                return "Could not add themes. " + ex.Message;
            }
        }

        public string Remove(string id)
        {
            if (unavailable != null) return unavailable;
            var item = Find(id);
            if (item == null) return "Choose a theme in your library.";
            try
            {
                Save(Themes.Where(t => t != item).ToArray());
                if (Selected != item) return "Theme removed.";
                Switch("System");
                return "Theme removed. System Default selected.";
            }
            catch (Exception ex)
            {
                if (!FileError(ex)) throw;
                return "Could not remove theme. " + ex.Message;
            }
        }

        private string FileName(Palette theme, bool single)
        {
            string name = theme.Name;
            var partner = Partner(theme);
            if (single && partner != null && Same.Equals(name, partner.Name)) name += " " + theme.Mode;
            if (name.Length > 250 || name.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0 ||
                Regex.IsMatch(name.Split('.')[0].TrimEnd(), @"\A(CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(COM|LPT)[1-9\u00B9\u00B2\u00B3])\z",
                    RegexOptions.IgnoreCase | RegexOptions.CultureInvariant))
                throw new InvalidDataException("Invalid filename. Export the variants individually.");
            return name + ".json";
        }

        public string SuggestedName(string id, string kind)
        {
            if (kind == "all") return "Color themes.json";
            if (Find(id) == null) return "theme.json";
            try { return FileName(Find(id), kind == "single"); }
            catch (InvalidDataException) { return "theme.json"; }
        }

        private void Split(Palette[] pair, string folder)
        {
            RejectLink(folder);
            var targets = pair.Select(t => Path.Combine(folder, FileName(t, true))).ToArray();
            if (Same.Equals(targets[0], targets[1])) throw new IOException("Choose different names.");
            foreach (var path in targets)
            {
                RejectLink(path);
                if (File.Exists(path) || Directory.Exists(path))
                    throw new IOException("A file already exists. Choose a different folder.");
            }
            string[] staged = new string[2];
            try
            {
                for (int i = 0; i < 2; i++) staged[i] = Stage(targets[i], ThemeJson.Serialize(collection, new[] { pair[i] }));
                for (int i = 0; i < 2; i++)
                {
                    File.Move(staged[i], targets[i]);
                    staged[i] = null;
                }
            }
            finally { foreach (string temp in staged) if (temp != null) File.Delete(temp); }
        }

        public string Export(string id, string kind, string path)
        {
            if (unavailable != null) return unavailable;
            try
            {
                var theme = Find(id);
                if (kind != "all" && theme == null) return "Choose a theme in your library.";
                Palette[] items;
                if (kind == "all") items = Themes;
                else if (kind == "single") items = new[] { theme };
                else
                {
                    var partner = Partner(theme);
                    if (partner == null || (kind != "pair" && kind != "split")) return "Choose a linked pair.";
                    items = theme.Dark ? new[] { partner, theme } : new[] { theme, partner };
                }
                path = Path.GetFullPath(path);
                if (kind == "split") Split(items, path);
                else WriteFile(path, ThemeJson.Serialize(collection, items), null);
                return kind == "split" ? "Exported 2 files." : "Exported 1 file.";
            }
            catch (Exception ex)
            {
                if (!FileError(ex)) throw;
                return "Could not export themes. " + ex.Message;
            }
        }
    }
}
