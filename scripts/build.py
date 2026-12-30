"""Stage the current platform's runnable folder. No live settings or applications are used."""
import argparse
import os
from pathlib import Path
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
NAME = "PIA to qB Port"


def build(output, pwsh_home=None, *, windows=None):
    if windows is None:
        windows = os.name == "nt"
    if not windows and not sys.platform.startswith("linux"):
        raise SystemExit("Run this on Windows or Linux.")
    if pwsh_home:
        if windows:
            raise SystemExit("--pwsh-home is for Linux only.")
        for name in ("pwsh", "LICENSE.txt", "ThirdPartyNotices.txt"):
            if not (pwsh_home / name).is_file():
                raise SystemExit(f"Missing {name} in the Linux PowerShell runtime.")
    target = output / NAME
    if target.exists():
        raise SystemExit(f"{target} already exists. Choose a fresh --output directory.")
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output) as staging:
        folder = Path(staging) / NAME
        app = folder / "app"
        app.mkdir(parents=True)
        for file in ("README.md", "LICENSE"):
            shutil.copyfile(ROOT / file, app / file)
        images = app / "docs/screenshots"
        images.mkdir(parents=True)
        for name in ("monitor.png", "settings.png", "linux-settings.png", "themes.png", "linux-themes.png",
                     "manage-themes.png"):
            shutil.copyfile(ROOT / "docs/screenshots" / name, images / name)
        src = ROOT / "src"
        (app / "assets").mkdir()
        shutil.copyfile(src / "app/assets/JAM Themes.json", app / "assets/JAM Themes.json")
        for name in ("monitor.ps1", "legacy-theme-ids.sha256"):
            shutil.copyfile(src / "app" / name, app / name)
        if windows:
            shutil.copyfile(src / f"{NAME}.bat", folder / f"{NAME}.bat")
            for name in ("windows.ps1", "Palettes.cs", "Picker.cs", "Picker.xaml", "Manager.xaml"):
                shutil.copyfile(src / "app" / name, app / name)
            shortcut = (src / "Settings.bat").read_bytes()
            (app / "Settings.bat").write_bytes(shortcut.replace(b"%~dp0", b"%~dp0..\\"))
        else:
            shutil.copyfile(src / NAME, folder / NAME)
            for name in ("Settings", "linux.ps1", "settings.py", "palettes.py", "picker.py"):
                shutil.copyfile(src / "app" / name, app / name)
            for executable in (folder / NAME, app / "Settings"):
                executable.chmod(0o755)
            if pwsh_home:
                shutil.copytree(pwsh_home, app / "pwsh")
                (app / "pwsh/pwsh").chmod(0o755)
        folder.rename(target)
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path,
                        default=ROOT / "dist" / ("windows" if os.name == "nt" else "linux"))
    parser.add_argument("--pwsh-home", type=Path,
                        help="Bundle a clean, extracted Linux PowerShell runtime with its notices.")
    args = parser.parse_args()
    print(build(args.output, args.pwsh_home))
