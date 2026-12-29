// SPDX-FileCopyrightText: 2026 JramJAM
// SPDX-License-Identifier: LicenseRef-MIT-Plus-Commons-Clause-1.0
// Adapted from JAM Theme Builder's WPF picker for Windows PowerShell 5.1.
using System;
using System.IO;
using System.Collections.Generic;
using System.Linq;
using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Markup;
using System.Windows.Media;
using System.Windows.Media.Animation;
using Microsoft.Win32;

namespace Pia
{
public sealed class Appearance
{
    [DllImport("dwmapi.dll")]
    private static extern int DwmSetWindowAttribute(IntPtr hwnd, int attribute, ref int value, int size);

    private readonly Window main;
    private readonly string folder;
    private readonly Button toggle;
    private readonly Func<bool, Color> systemAccent;
    private readonly Dictionary<string, Color> colors = new Dictionary<string, Color>();
    private string signature;
    private double scale;
    private Palette active;
    public PaletteLibrary Library { get; private set; }
    public bool Dark { get; private set; }
    internal event Action Updated;

    public Appearance(Window window, string profile, string support, Func<bool, Color> accent)
    {
        main = window;
        folder = support;
        systemAccent = accent;
        Library = new PaletteLibrary(profile, Path.Combine(support, "assets", "JAM Themes.json"));
        toggle = (Button)window.FindName("AppearanceButton");
        toggle.Click += delegate { Toggle(Keyboard.Modifiers.HasFlag(ModifierKeys.Shift)); };
        toggle.PreviewMouseRightButtonDown += (s, e) => { e.Handled = true; Toggle(true); };
        var open = (Button)window.FindName("PaletteButton");
        open.Click += delegate
        {
            var picker = new Picker(this);
            Show(main, picker.Dialog);
            open.Focus();
        };
        Refresh();
    }

    private void Toggle(bool reset)
    {
        Library.ToggleAppearance(Dark, reset);
        Refresh();
    }

    internal Window Load(string file)
    {
        var window = (Window)XamlReader.Parse(File.ReadAllText(Path.Combine(folder, file)));
        ShareStyles(window);
        window.SourceInitialized += delegate { StyleWindow(window); };
        return window;
    }

    public void ShareStyles(Window dialog)
    {
        foreach (var type in new[] { typeof(Button), typeof(ToolTip), typeof(ScrollBar) })
            dialog.Resources[type] = main.Resources[type];
        StyleWindow(dialog);
    }

    internal void Show(Window owner, Window dialog)
    {
        dialog.Owner = owner;
        if (!owner.ShowActivated && !owner.ShowInTaskbar &&
            owner.WindowStartupLocation == WindowStartupLocation.Manual)
        {
            dialog.ShowActivated = false;
            dialog.WindowStartupLocation = WindowStartupLocation.Manual;
            dialog.Left = owner.Left;
            dialog.Top = owner.Top;
        }
        SetDimmed(owner, true);
        try { dialog.ShowDialog(); }
        finally { SetDimmed(owner, false); }
    }

    public void SetDimmed(Window window, bool dim)
    {
        var scrim = (Border)window.FindName("Scrim");
        if (scrim == null) return;
        scrim.Background = dim && active != null ? new SolidColorBrush(Role("modalScrim")) : null;
        scrim.Opacity = active == null ? 0 : active.ScrimOpacity;
    }

    private static Color Parse(string hex) { return (Color)ColorConverter.ConvertFromString(hex); }
    private static double Lum(Color c) { return .2126*c.ScR + .7152*c.ScG + .0722*c.ScB; }
    private static double Ratio(Color a, Color b)
    {
        double x = Lum(a) + .05, y = Lum(b) + .05;
        return Math.Max(x / y, y / x);
    }

    private Color Role(string key) { return Parse(active.Color(key)); }

    // Keep original colors in the sample. Guard actual text and keyboard focus
    // against very low contrast in user-defined themes.
    private Color Ink(string role, Color fill, double min = 4.5)
    {
        var ink = Role(role);
        if (Ratio(ink, fill) >= min) return ink;
        ink = Enumerable.Range(1, 5).Select(i => Parse(active.Swatch("s" + i)))
            .OrderByDescending(c => Ratio(c, fill)).First();
        if (Ratio(ink, fill) >= min) return ink;
        return Ratio(Colors.Black, fill) > Ratio(Colors.White, fill) ? Colors.Black : Colors.White;
    }

    private void Pair(string key, string ink, string fillRole, string inkRole)
    {
        colors[key] = Role(fillRole);
        colors[ink] = Ink(inkRole, colors[key]);
    }

    private void PaletteColors()
    {
        Pair("Canvas", "Text", "appBackground", "primaryText");
        var bg = colors["Canvas"];
        colors["Muted"] = Ink("secondaryText", bg);
        var panel = Role("surface");
        colors["Panel"] = Ratio(colors["Text"], panel) >= 4.5 && Ratio(colors["Muted"], panel) >= 4.5 ? panel : bg;
        colors["Edge"] = Ink("controlBorder", bg, 1.1);
        colors["DividerBrush"] = Role("decorativeBorder");
        colors["InputEdge"] = Ink("inputBorder", bg, 1.1);
        colors["Focus"] = Ink("focusIndicator", bg, 3);
        colors["InputFocus"] = Ink("focusIndicator", Role("inputBackground"), 3);
        colors["SelectionBrush"] = Ink("selectedBackground", Role("inputBackground"), 1.2);
        colors["Disabled"] = Ink("disabledText", colors["Panel"], 3);
        colors["Link"] = Ink("linkText", bg);
        colors["LinkHover"] = Ink("linkHover", bg);
        colors["ErrorText"] = Ink("errorForeground", bg);
        Pair("FieldFill", "InputText", "inputBackground", "inputText");
        Pair("Accent", "OnAccent", "primaryAction", "onPrimaryAction");
        Pair("PrimaryHover", "PrimaryHoverText", "primaryHover", "onPrimaryHover");
        Pair("Pressed", "PressedText", "primaryPressed", "onPrimaryPressed");
        Pair("Secondary", "SecondaryText", "secondaryAction", "onSecondaryAction");
        Pair("Hover", "HoverText", "alternateSurface", "primaryText");
        Pair("Floating", "FloatingText", "elevatedSurface", "primaryText");
    }

    private void SystemPalette(bool contrast, Color accent)
    {
        var bg = contrast ? SystemColors.WindowColor : Parse(Dark ? "#202020" : "#FCFCFC");
        var text = contrast ? SystemColors.WindowTextColor : Parse(Dark ? "#FFFFFF" : "#191919");
        var panel = contrast ? bg : Parse(Dark ? "#2B2B2B" : "#F3F3F3");
        var field = contrast ? bg : Parse(Dark ? "#373737" : "#FFFFFF");
        var onAccent = contrast ? SystemColors.HighlightTextColor : Dark ? Colors.Black : Colors.White;
        if (!contrast)
        {
            float target = Dark ? 1 : 0;
            accent.A = 255;
            while (Ratio(accent, bg) < 4.5 || Ratio(accent, onAccent) < 4.5)
                accent = Color.FromScRgb(1, .8f*accent.ScR+.2f*target,
                    .8f*accent.ScG+.2f*target, .8f*accent.ScB+.2f*target);
        }
        colors["Canvas"] = bg;
        colors["Text"] = colors["InputText"] = colors["SecondaryText"] = colors["FloatingText"] = text;
        colors["Panel"] = colors["Floating"] = panel;
        colors["FieldFill"] = colors["Secondary"] = field;
        colors["Edge"] = colors["InputEdge"] = colors["DividerBrush"] = contrast ? text : Parse(Dark ? "#858585" : "#888888");
        colors["Muted"] = colors["Disabled"] = contrast ? text : Parse(Dark ? "#CDCDCD" : "#575757");
        colors["ErrorText"] = contrast ? text : Parse(Dark ? "#FF9999" : "#B42318");
        colors["Link"] = colors["Focus"] = colors["InputFocus"] = contrast ? text : accent;
        colors["LinkHover"] = text;
        colors["SelectionBrush"] = accent;
        colors["Accent"] = colors["PrimaryHover"] = colors["Pressed"] = accent;
        colors["OnAccent"] = colors["PrimaryHoverText"] = colors["PressedText"] = onAccent;
        colors["Hover"] = contrast ? accent : panel;
        colors["HoverText"] = contrast ? onAccent : text;
    }

    public void Refresh()
    {
        const string key = @"HKEY_CURRENT_USER\Software\Microsoft\";
        bool contrast = SystemParameters.HighContrast;
        active = contrast ? null : Library.Selected;
        scale = Math.Max(100, Convert.ToInt32(Registry.GetValue(key + "Accessibility", "TextScaleFactor", 100))) / 100.0;
        Dark = contrast ? Lum(SystemColors.WindowColor) < .3 : active != null ? active.Dark :
            Library.Mode == "System" ? Convert.ToInt32(Registry.GetValue(key + @"Windows\CurrentVersion\Themes\Personalize",
                "AppsUseLightTheme", 1)) == 0 : Library.Mode == "Dark";
        var accent = contrast || active != null ? SystemColors.HighlightColor : systemAccent(Dark);
        // Adding or removing just the partner changes the toolbar help and
        // selection label without changing the selected ID or manual mode.
        string next = string.Join("|", contrast, accent, scale, Dark, SystemColors.WindowColor,
            SystemColors.WindowTextColor, SystemColors.HighlightTextColor, Library.Mode, Library.Warning,
            SystemParameters.ClientAreaAnimation, Library.Themes.Length, Library.Selected == null ? null : Library.Selected.Id);
        if (next == signature) return;
        signature = next;
        if (active == null) SystemPalette(contrast, accent);
        else PaletteColors();
        StyleTree(main);
        toggle.Content = Dark ? "\uE708" : "\uE706";
        string source = contrast ? "Windows contrast theme" : active != null ? active.Name :
            Library.Mode == "System" ? "System Default" : "Manual";
        string label = "App appearance: " + (Dark ? "Dark" : "Light") + " (" + source + ")";
        string help = Library.ToggleHelp(Dark) + (contrast ? " Windows contrast takes precedence." : "");
        toggle.ToolTip = label + "\n" + help;
        AutomationProperties.SetName(toggle, label);
        AutomationProperties.SetHelpText(toggle, help);
        var status = (TextBlock)main.FindName("AppearanceStatus");
        status.Text = Library.Warning ?? (contrast ? source : Library.SelectionLabel);
        status.ToolTip = status.Text;
        if (Updated != null) Updated();
    }

    private void StyleTree(Window w)
    {
        StyleWindow(w);
        foreach (Window child in w.OwnedWindows) StyleTree(child);
        if (w.OwnedWindows.Count > 0) SetDimmed(w, true);
    }

    public void StyleWindow(Window window)
    {
        foreach (var entry in colors)
        {
            var old = window.Resources[entry.Key] as SolidColorBrush;
            if (old != null && old.Color == entry.Value && !old.HasAnimatedProperties) continue;
            var brush = new SolidColorBrush(entry.Value);
            if (old != null && window.IsVisible && !SystemParameters.HighContrast && SystemParameters.ClientAreaAnimation)
                brush.BeginAnimation(SolidColorBrush.ColorProperty,
                    new ColorAnimation(old.Color, entry.Value, TimeSpan.FromMilliseconds(200)) { FillBehavior = FillBehavior.Stop });
            window.Resources[entry.Key] = brush;
        }
        window.Resources["HintSize"] = 13.0 * scale;
        window.Resources["TitleSize"] = 23.0 * scale;
        window.Resources["NameSize"] = 15.0 * scale;
        window.FontSize = 14 * scale;
        var heading = window.FindName("Heading") as TextBlock;
        if (heading != null) heading.FontSize = 24 * scale;
        window.MaxHeight = SystemParameters.WorkArea.Height;
        window.MaxWidth = SystemParameters.WorkArea.Width;
        var hwnd = new WindowInteropHelper(window).Handle;
        if (hwnd == IntPtr.Zero) return;
        int flag = Dark && !SystemParameters.HighContrast ? 1 : 0;
        DwmSetWindowAttribute(hwnd, 20, ref flag, 4);
        foreach (int attribute in new[] { 35, 36 })
        {
            var c = colors[attribute == 35 ? "Canvas" : "Text"];
            int rgb = active == null ? -1 : c.R | c.G << 8 | c.B << 16;
            DwmSetWindowAttribute(hwnd, attribute, ref rgb, 4);
        }
    }
}

internal sealed class Picker
{
    internal readonly Window Dialog;
    private readonly Appearance app;
    private readonly PaletteLibrary library;
    private readonly ScrollViewer viewport;
    private readonly Grid choices;
    private readonly List<Card> cards = new List<Card>();
    private bool dark;

    private sealed class Card
    {
        public FrameworkElement Root;
        public RadioButton Option;
        public Button Toggle;
        public PalettePreview Preview;
        public Palette Theme { get { return Preview == null ? null : Preview.Current; } }
    }

    internal Picker(Appearance app)
    {
        this.app = app;
        library = app.Library;
        Dialog = app.Load("Picker.xaml");
        viewport = (ScrollViewer)Dialog.FindName("Viewport");
        choices = (Grid)Dialog.FindName("Choices");
        bool compact = library.Themes.Length == 0;
        if (compact) { Dialog.Width = 640; Dialog.Height = 310; }
        var manage = (Button)Dialog.FindName("Manage");
        manage.Click += delegate
        {
            var manager = new Manager(app);
            app.Show(Dialog, manager.Dialog);
            Populate();
            if (compact && library.Themes.Length > 0)
            {
                compact = false;
                var area = SystemParameters.WorkArea;
                double w = Math.Min(area.Width, 1056), h = Math.Min(area.Height, 730);
                Dialog.Left = Math.Max(area.Left, Math.Min(area.Right - w, Dialog.Left + (Dialog.ActualWidth - w) / 2));
                Dialog.Top = Math.Max(area.Top, Math.Min(area.Bottom - h, Dialog.Top + (Dialog.ActualHeight - h) / 2));
                Dialog.Width = w;
                Dialog.Height = h;
            }
            manage.Focus();
        };
        ((Button)Dialog.FindName("Done")).Click += delegate { Dialog.Close(); };
        Dialog.PreviewKeyDown += Navigate;
        viewport.ScrollChanged += (s,e) => { if (e.ViewportWidthChange != 0) Reflow(); };
        Populate();
        Dialog.Loaded += delegate
        {
            app.Updated += Refresh;
            Reflow();
            Focus(cards.FirstOrDefault(c => c.Option.IsChecked == true) ?? cards[0], false);
        };
        Dialog.Closed += delegate { app.Updated -= Refresh; };
    }

    private void Populate()
    {
        dark = app.Dark;
        var previews = library.CreatePreviews(dark, cards.Select(c => c.Preview).ToArray());
        var previous = cards.Where(c => c.Theme != null).ToDictionary(c => c.Theme.Id);
        var system = cards.FirstOrDefault() ?? Create();
        cards.Clear();
        cards.Add(system);
        Render(system);
        foreach (var preview in previews)
        {
            Card card;
            if (!previous.TryGetValue(preview.Current.Id, out card) &&
                (preview.Alternate == null || !previous.TryGetValue(preview.Alternate.Id, out card)) ||
                cards.Contains(card)) card = Create();
            card.Preview = preview;
            cards.Add(card);
            Render(card);
        }
        if (!choices.Children.Cast<UIElement>().SequenceEqual(cards.Select(c => c.Root)))
        {
            choices.Children.Clear();
            foreach (var card in cards) choices.Children.Add(card.Root);
            choices.ColumnDefinitions.Clear();
            Reflow();
        }
        Refresh();
    }

    private Card Create()
    {
        var root = (FrameworkElement)((DataTemplate)Dialog.FindResource("PaletteCard")).LoadContent();
        var card = new Card
        {
            Root = root, Option = (RadioButton)root.FindName("Option"), Toggle = (Button)root.FindName("Switch")
        };
        card.Option.Click += delegate { Apply(card); };
        card.Toggle.Click += delegate
        {
            var oldName = card.Theme.Name;
            card.Preview.Toggle();
            if (card.Theme.Name != oldName) Populate();
            else { Render(card); Refresh(); }
            Focus(card, true);
        };
        return card;
    }

    private static SolidColorBrush Brush(string color)
    {
        return new SolidColorBrush((Color)ColorConverter.ConvertFromString(color));
    }

    private FrameworkElement Sample(Palette theme)
    {
        var content = new StackPanel { IsHitTestVisible = false };
        var sample = (FrameworkElement)((DataTemplate)Dialog.FindResource("Sample")).LoadContent();
        foreach (var role in ("appBackground controlBorder navigationBackground navigationText selectedBackground " +
            "selectedForeground successBackground successForeground primaryText surface decorativeBorder secondaryText " +
            "inputBackground inputBorder inputText secondaryAction onSecondaryAction primaryAction onPrimaryAction").Split(' '))
            sample.Resources[role] = Brush(theme.Color(role));
        var cover = new AlbumCover();
        cover.Update(theme.Swatch, theme.Color);
        ((Border)sample.FindName("Landscape")).Child = cover;
        content.Children.Add(sample);
        var chips = new UniformGrid { Rows = 1, Height = 15, Margin = new Thickness(-1, 9, -1, 6) };
        for (int i = 1; i <= 5; i++)
        {
            var chip = new Border { Margin = new Thickness(1, 0, 1, 0), CornerRadius = new CornerRadius(3),
                BorderThickness = new Thickness(1), Background = Brush(theme.Swatch("s"+i)) };
            chip.SetResourceReference(Border.BorderBrushProperty, "Edge");
            chips.Children.Add(chip);
        }
        content.Children.Add(chips);
        return content;
    }

    private static Visibility Visible(bool show) { return show ? Visibility.Visible : Visibility.Collapsed; }

    private void Render(Card card)
    {
        var theme = card.Theme;
        string name = theme == null ? "System Default" : theme.Name;
        string description = theme == null ? "" : theme.Description;
        string label = theme == null ? name : name + ", " + theme.Mode;
        bool paired = theme != null && card.Preview.Alternate != null;
        AutomationProperties.SetName(card.Option, label);
        AutomationProperties.SetHelpText(card.Option, theme == null ? "Follow Windows colors and appearance." : description);
        card.Option.ToolTip = description.Length == 0 ? label : label + "\n" + description;
        card.Root.DataContext = new
        {
            Name = name, Description = description, Sample = theme == null ? null : Sample(theme),
            Mode = theme == null ? "" : theme.Mode, Glyph = theme != null && theme.Dark ? "\uE708" : "\uE706",
            ToggleHelp = paired ? card.Preview.ToggleHelp : "", SwitchVisibility = Visible(paired),
            SystemVisibility = Visible(theme == null), BadgeVisibility = Visible(theme != null && !paired),
            DetailVisibility = Visible(description.Length > 0)
        };
    }

    private void Apply(Card card)
    {
        library.Select(card.Theme == null ? null : card.Theme.Id);
        app.Refresh();
        Refresh();
        Focus(card, false);
    }

    private void Focus(Card card, bool preview)
    {
        Dialog.UpdateLayout();
        if (preview) card.Toggle.Focus();
        else card.Option.Focus();
        card.Root.BringIntoView();
    }

    private void Refresh()
    {
        if (dark != app.Dark) { Populate(); return; }
        foreach (var card in cards)
            card.Option.IsChecked = library.Mode == "System" && (card.Theme == null ? library.Selected == null :
                library.Selected != null && card.Theme.Id == library.Selected.Id);
        ((TextBlock)Dialog.FindName("Hint")).Text = SystemParameters.HighContrast ?
            "Windows contrast is active. Your choice will apply when it ends." :
            cards.Count == 1 ? "Use Add/remove themes to import a JSON theme or collection." :
            cards.Skip(1).Any(c => c.Preview.Alternate != null) ? "Use the sun or moon to preview. Select a card to apply it." :
            library.Mode != "System" ? "Choose System Default to follow Windows." : "Choose a theme to apply it immediately.";
        var selection = (TextBlock)Dialog.FindName("Selection");
        selection.Text = library.SelectionLabel + " selected.";
        selection.ToolTip = selection.Text;
        var warning = (TextBlock)Dialog.FindName("Warning");
        warning.Text = library.Warning ?? "";
        warning.Visibility = Visible(library.Warning != null);
        Reflow();
    }

    private void Reflow()
    {
        double width = viewport.ViewportWidth * 14 / Dialog.FontSize;
        DockPanel.SetDock((UIElement)Dialog.FindName("Actions"), width < 470 ? Dock.Bottom : Dock.Right);
        int columns = Math.Max(1, Math.Min(3, (int)(width / 300)));
        if (columns == choices.ColumnDefinitions.Count) return;
        choices.ColumnDefinitions.Clear();
        choices.RowDefinitions.Clear();
        for (int i = 0; i < columns; i++) choices.ColumnDefinitions.Add(new ColumnDefinition());
        Grid.SetColumnSpan(cards[0].Root, columns);
        choices.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        for (int i = 1; i < cards.Count; i++)
        {
            int col = (i - 1) % columns;
            if (col == 0) choices.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            Grid.SetColumn(cards[i].Root, col);
            Grid.SetRow(cards[i].Root, 1 + (i - 1) / columns);
        }
        var focused = cards.FirstOrDefault(c => c.Root.IsKeyboardFocusWithin);
        if (focused != null) Dialog.Dispatcher.InvokeAsync(delegate
        {
            if (focused.Root.IsKeyboardFocusWithin) focused.Root.BringIntoView();
        });
    }

    private void Navigate(object sender, KeyEventArgs e)
    {
        if (e.Key == Key.Escape) { e.Handled = true; Dialog.Close(); return; }
        int index = cards.FindIndex(c => c.Option == e.OriginalSource);
        if (index < 0) return;
        int columns = choices.ColumnDefinitions.Count;
        int last = cards.Count - 1;
        switch (e.Key)
        {
            case Key.Home: index = 0; break;
            case Key.End: index = last; break;
            case Key.Left: index--; break;
            case Key.Right: index++; break;
            case Key.Up: index = Math.Max(0, index - columns); break;
            case Key.Down:
                if (index == 0) index = 1;
                else if (Grid.GetRow(cards[index].Root) < choices.RowDefinitions.Count - 1) index = Math.Min(last, index + columns);
                break;
            case Key.Enter: break;
            default: return;
        }
        e.Handled = true;
        if (index >= 0 && index <= last) Apply(cards[index]);
    }
}

internal sealed class Manager
{
    internal readonly Window Dialog;
    private readonly Appearance app;
    private readonly PaletteLibrary library;
    private readonly StackPanel rows;
    private Palette pending;
    private const string Filter = "JSON files (*.json)|*.json";

    private Button Button(string name) { return (Button)Dialog.FindName(name); }

    internal Manager(Appearance app)
    {
        this.app = app;
        library = app.Library;
        Dialog = app.Load("Manager.xaml");
        rows = (StackPanel)Dialog.FindName("Rows");
        Dialog.Loaded += delegate { Button("Add").Focus(); };
        Dialog.SizeChanged += delegate
        {
            Dialog.Resources["RowActionsWidth"] = Dialog.ActualWidth < Dialog.FontSize*30 ?
                Dialog.FontSize*8 : double.PositiveInfinity;
        };
        Dialog.PreviewKeyDown += (s,e) =>
        {
            if (e.Key != Key.Escape) return;
            e.Handled = true;
            if (pending == null) Dialog.Close();
            else Reset(null);
        };
        Button("Add").Click += delegate
        {
            var open = new OpenFileDialog { Title = "Add themes", Filter = Filter };
            if (open.ShowDialog(Dialog) == true) Populate(library.Import(open.FileName));
        };
        Button("Dismiss").Click += delegate { Dialog.Close(); };
        Button("Cancel").Click += delegate { Reset(null); };
        Button("Remove").Click += delegate { if (pending != null) Populate(library.Remove(pending.Id)); };
        Button("ExportAll").Click += delegate { Export("all"); };
        Button("Single").Click += delegate { Export("single"); };
        Button("Together").Click += delegate { Export("pair"); };
        Button("Split").Click += delegate { Export("split"); };
        Populate(library.Warning);
    }

    private void Populate(string message)
    {
        app.Refresh();
        rows.Children.Clear();
        var template = (DataTemplate)rows.FindResource("ThemeRow");
        foreach (var theme in library.Themes)
        {
            var row = (FrameworkElement)template.LoadContent();
            string label = theme.Name + ", " + theme.Mode + " (" + theme.Id + ")";
            row.DataContext = new { theme.Name, Id = theme.Mode + " \u00b7 " + theme.Id,
                Action = "Remove " + label, ExportAction = "Export " + label };
            ((Button)row.FindName("Request")).Click += delegate { Confirm(theme, true); };
            ((Button)row.FindName("Export")).Click += delegate { Confirm(theme, false); };
            rows.Children.Add(row);
        }
        Reset(message);
    }

    private void Confirm(Palette theme, bool removal)
    {
        pending = theme;
        bool linked = library.Partner(theme) != null;
        var prompt = (TextBlock)Dialog.FindName("Prompt");
        prompt.Text = removal ? "Remove " + theme.Label + " from your color themes?" +
            (theme == library.Selected ? " This will restore System Default." : "") : "Export " + theme.Label;
        prompt.ToolTip = prompt.Text;
        Button("Remove").Visibility = removal ? Visibility.Visible : Visibility.Collapsed;
        Button("Single").Visibility = removal ? Visibility.Collapsed : Visibility.Visible;
        Button("Together").Visibility = Button("Split").Visibility =
            !removal && linked ? Visibility.Visible : Visibility.Collapsed;
        ((FrameworkElement)Dialog.FindName("Confirm")).Visibility = Visibility.Visible;
        ((TextBlock)Dialog.FindName("Status")).Text = "";
        rows.IsEnabled = Button("Add").IsEnabled = Button("ExportAll").IsEnabled = false;
        Button(removal ? "Cancel" : "Single").Focus();
    }

    private void Reset(string message)
    {
        pending = null;
        ((FrameworkElement)Dialog.FindName("Confirm")).Visibility = Visibility.Collapsed;
        rows.IsEnabled = Button("Add").IsEnabled = Button("ExportAll").IsEnabled = true;
        var status = (TextBlock)Dialog.FindName("Status");
        status.Text = message ?? (rows.Children.Count == 0 ? "No themes added yet." : "");
        status.ToolTip = status.Text;
        if (Dialog.IsLoaded) Button("Add").Focus();
    }

    private sealed class Owner : System.Windows.Forms.IWin32Window
    {
        public IntPtr Handle { get; set; }
    }

    private void Export(string kind)
    {
        string id = pending == null ? null : pending.Id;
        string path;
        if (kind == "split")
        {
            using (var folder = new System.Windows.Forms.FolderBrowserDialog())
            {
                folder.Description = "Choose a folder for the light and dark files. Existing files are protected.";
                var owner = new Owner { Handle = new WindowInteropHelper(Dialog).Handle };
                if (folder.ShowDialog(owner) != System.Windows.Forms.DialogResult.OK) return;
                path = folder.SelectedPath;
            }
        }
        else
        {
            var save = new SaveFileDialog { Title = "Export to a new JSON file", Filter = Filter,
                DefaultExt = ".json", FileName = library.SuggestedName(id, kind), OverwritePrompt = false };
            if (save.ShowDialog(Dialog) != true) return;
            path = save.FileName;
        }
        Reset(library.Export(id, kind, path));
    }
}

internal sealed class AlbumCover : FrameworkElement
{
    private readonly DrawingGroup sky = new DrawingGroup(), landscape = new DrawingGroup();
    private readonly SolidColorBrush s1 = new SolidColorBrush(), s2 = new SolidColorBrush(), s4 = new SolidColorBrush(), s5 = new SolidColorBrush();
    private readonly SolidColorBrush accent = new SolidColorBrush(), snow = new SolidColorBrush(), background = new SolidColorBrush();
    private readonly LinearGradientBrush dusk = new LinearGradientBrush(Colors.Transparent, Colors.Transparent, 90);
    private readonly LinearGradientBrush lake = new LinearGradientBrush(Colors.Transparent, Colors.Transparent, 90);

    internal AlbumCover()
    {
        AutomationProperties.SetName(this, "Mountain lake at sunset, drawn with the theme colors");
        dusk.GradientStops.Insert(1, new GradientStop(Colors.Transparent, .63));

        // Keep the same sequence as the design so each theme shows the same stars, ripples and trees.
        long seed = 1945;
        Func<double> Sample = () => (seed = seed * 16807 % 2147483647) / 2147483647.0;

        using (var dc = sky.Open())
        {
            dc.DrawRectangle(dusk, null, new Rect(0, 0, 600, 211));
            for (int i = 0; i < 43; i++)
            {
                var center = new Point(Sample() * 600, Sample() * 108);
                double radius = Sample() * .95 + .4;
                dc.PushOpacity(Sample() * .45 + .4);
                dc.DrawEllipse(s1, null, center, radius, radius);
                dc.Pop();
            }
            dc.PushOpacity(.8);
            dc.DrawGeometry(null, new Pen(s1, 1.8), Geometry.Parse("M305 46h9m-4.5-4.5v9M523 27h6m-3-3v6M129 55h7m-3.5-3.5v7"));
            dc.Pop();
        }

        using (var scene = landscape.Open())
        {
            Action<Brush, double, string> Fill = (brush, opacity, path) =>
            {
                if (opacity < 1) scene.PushOpacity(opacity);
                scene.DrawGeometry(brush, null, Geometry.Parse("F1 " + path));
                if (opacity < 1) scene.Pop();
            };

            Fill(s1, .37, "M308 107l37-3 21-4 21 2 76 5zM38 83l57-7 28 3 49 4zM449 74l44-5 23 2 29 3z");
            Fill(s4, 1, "M0 156l61-40 67 42 60-40 43 26 88-55 37 37 18-10 34 25 79-51 22 11 48-35 43 17v124H0Z");
            Fill(s5, .54, "M0 164l80-28 68 35 63-53 23 21 78-39-20 34 23-7 30 34 62-16 61-34 19-21 14 31 42-20 57-48v154H0Z");
            Fill(s5, 1, "M0 178l45-45 28 8 42-39 22 17 76-63 25 25 21 6 33 33 15-7 80 57 26-9 45 30v17H0Z");
            Fill(snow, 1, "M82 132l33-30 22 17 76-63 25 25 21 6 33 33-39-24-4 10-15-9-13-16-7 19-9-6-15 22 1-11-32 22-2-11-23 15-16-18-7 12-5-4z");
            Fill(s4, .56, "M213 56l-28 44-28 16-23 15 29-33zm2 8 23 17 21 6 33 33-39-24-4 10-15-9z");
            Fill(s2, .58, "M0 130l92 30 36-9 70 25 22-8 87 32 18 5H0ZM600 106l-38-7-75 48-23-5-95 36-37 18-30 10h298z");
            scene.DrawRectangle(lake, null, new Rect(0, 203, 600, 97));
            Fill(s5, .55, "M0 203h600l-53 15-66-4-93 27 16-17-46-5-51-12-35 19-49 22-43-19-65-1L0 274z");

            Action<double, double, double, double, Brush, double> Ripple = (x, y, length, width, brush, opacity) =>
            {
                scene.PushOpacity(opacity);
                scene.DrawLine(new Pen(brush, width), new Point(x, y), new Point(x + length, y));
                scene.Pop();
            };
            for (int i = 0; i < 65; i++)
                Ripple(Sample() * 600, 204 + Sample() * 94, Sample() * 52, Sample() * 1.5, s1, .3);
            for (int i = 0; i < 24; i++)
                Ripple(386 + Sample() * 34, 205 + i * 3, Sample() * 50, 2.3 - i * .07, accent, .9);

            var pine = Geometry.Parse("F1 M0 0v-75l-5 18h2l-5 12h3l-6 16h4l-9 19 6-1-7 10zM0 0v-75l6 20-3-1 6 15-4-1 7 16-5-1 8 16-6-1 8 11z");
            Action<int, int, int, int, double> Trees = (x, count, spacing, y, scale) =>
            {
                for (int i = 0; i < count; i++)
                {
                    double size = scale * (.25 + Sample() * .8) * (1 - (double)i / count * .63);
                    scene.PushTransform(new MatrixTransform(size, 0, 0, size, x + spacing * i, y + i * .48));
                    scene.DrawGeometry(s2, null, pine);
                    scene.Pop();
                }
            };

            Fill(s2, 1, "M0 171l54 6 45 16 33-1 54 11 71 6-257 6zm600-32-42 12-25 15-26 4-41 16-57 5-48 9-51 4 290 1z");
            Trees(0, 52, 4, 182, .9);
            Trees(600, 58, -4, 172, 1.05);
            Fill(s2, 1, "M0 214l71 8 82 32 50 5 74 29 44 12H0zm600 12-66 14-33 24-47 7-66 29h212z");
            Trees(0, 40, 4, 250, 1.13);
            Trees(600, 36, -4, 254, 1.22);
            Fill(s2, 1, "M0 219l65 16 52 17 60 10 41 19 46 19H0Zm600 17-80 10-39 16-37 6-43 27-36 5h235Z");
        }
    }

    internal void Update(Func<string, string> swatch, Func<string, string> role)
    {
        Func<string, Color> Parse = hex => (Color)ColorConverter.ConvertFromString(hex);
        s1.Color = Parse(swatch("s1"));
        s2.Color = Parse(swatch("s2"));
        s4.Color = Parse(swatch("s4"));
        s5.Color = Parse(swatch("s5"));
        accent.Color = Parse(role("graphicAccent"));
        background.Color = Parse(role("alternateSurface"));
        snow.Color = Parse(role("primaryText"));
        dusk.GradientStops[0].Color = background.Color;
        dusk.GradientStops[1].Color = lake.GradientStops[0].Color = s4.Color;
        dusk.GradientStops[2].Color = accent.Color;
        lake.GradientStops[1].Color = s5.Color;
    }

    protected override void OnRender(DrawingContext dc)
    {
        double w = RenderSize.Width, h = RenderSize.Height;
        if (w <= 0 || h <= 0) return;

        var scale = new ScaleTransform(w / 600, h / 300);
        dc.PushClip(new RectangleGeometry(new Rect(RenderSize), 4, 4));
        dc.DrawRectangle(background, null, new Rect(RenderSize));
        dc.PushTransform(scale);
        dc.DrawDrawing(sky);
        dc.Pop();

        // Paint in display coordinates to keep the sun round as the preview changes shape.
        double radius = Math.Min(.175 * h, .135 * w);
        dc.DrawEllipse(accent, null, new Point(.6835 * w, .3133 * h), radius, radius);

        dc.PushTransform(scale);
        dc.DrawDrawing(landscape);
        dc.Pop();
        dc.Pop();
    }
}
}
