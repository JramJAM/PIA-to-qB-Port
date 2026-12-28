"""Create reproducible portable archives from a clean checkout, ready for extraction tests."""
import argparse
import datetime
import gzip
import hashlib
from pathlib import Path
import tarfile
import tempfile
import zipfile

from build import build, NAME


def validate_tag(tag):
    if tag != "dev":
        if len(tag) != 8 or not tag.isascii() or not tag.isdigit():
            raise ValueError("Expected YYYYMMDD")
        datetime.datetime.strptime(tag, "%Y%m%d")


def package(platform, tag, output, runtime):
    validate_tag(tag)
    windows = platform == "Windows"
    if windows == bool(runtime):
        raise ValueError("Supply a verified PowerShell runtime for Linux only")
    extension = "zip" if windows else "tar.gz"
    archive = output / f"{NAME}-{platform}-{tag}.{extension}"
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as stage:
        folder = build(Path(stage), runtime, windows=windows)
        files = sorted((p for p in folder.rglob("*") if p.is_file()),
                       key=lambda p: p.relative_to(folder).as_posix())
        if windows:
            # Stored entries also reproduce across different zlib versions.
            with zipfile.ZipFile(archive, "x") as bundle:
                for path in files:
                    entry = zipfile.ZipInfo(path.relative_to(stage).as_posix())
                    entry.create_system = 3
                    entry.external_attr = 0o100644 << 16
                    bundle.writestr(entry, path.read_bytes())
        else:
            with archive.open("xb") as raw, gzip.GzipFile(
                    filename="", mode="wb", fileobj=raw, mtime=0, compresslevel=6) as stream:
                with tarfile.open(fileobj=stream, mode="w|") as bundle:
                    for path in files:
                        entry = tarfile.TarInfo(path.relative_to(stage).as_posix())
                        entry.size = path.stat().st_size
                        entry.mode = 0o755 if path.stat().st_mode & 0o111 else 0o644
                        with path.open("rb") as source:
                            bundle.addfile(entry, source)
    print(hashlib.sha256(archive.read_bytes()).hexdigest(), archive.name, sep="  ")
    return archive


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("platform", choices=["Windows", "Linux"])
    parser.add_argument("--tag", default="dev")
    parser.add_argument("--runtime", type=Path)
    parser.add_argument("--output", type=Path, default=Path("dist/packages"))
    args = parser.parse_args()
    package(args.platform, args.tag, args.output, args.runtime)
