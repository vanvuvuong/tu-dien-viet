#!/usr/bin/env python3
"""Export public build sources, excluding private books, OCR, notes and tool caches."""
import argparse
import gzip
from pathlib import Path
import tarfile

ROOT = Path(__file__).resolve().parents[1]
FILES = {"LICENSE", "NOTICE", "README.md", "CHANGELOG.md", ".gitignore", "build.gradle.kts",
         "settings.gradle.kts", "gradle.properties", "gradlew", "gradlew.bat", "app/build.gradle.kts",
          "app/src/main/AndroidManifest.xml", "app/src/admin/AndroidManifest.xml"}
DIRECTORIES = ["LICENSES", "gradle", "app/src/main/java", "app/src/main/res", "app/src/common",
               "app/src/test", "app/src/admin/java", "app/src/admin/res", "app/src/testAdmin", "app/src/androidTestAdmin",
               "tools", "data/open", "docs", "fdroid", "fastlane"]


def source_files(root=ROOT):
    root = Path(root).resolve()
    selected = {root / name for name in FILES if (root / name).is_file()}
    for name in DIRECTORIES:
        for path in (root / name).rglob("*"):
            if path.is_file() and not path.is_symlink() and "__pycache__" not in path.parts:
                if path.suffix not in {".pyc", ".sqlite", ".db", ".apk", ".png", ".pdf", ".zip", ".gz", ".jks", ".keystore"}:
                    selected.add(path)
    return sorted(path for path in selected if not path.is_symlink() and path.resolve().is_relative_to(root))


def export_source(target, root=ROOT):
    root, target = Path(root).resolve(), Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + ".tmp")
    with temporary.open("wb") as output:
        with gzip.GzipFile(filename="", mode="wb", fileobj=output, mtime=0) as compressed:
            with tarfile.open(fileobj=compressed, mode="w") as archive:
                for path in source_files(root):
                    info = archive.gettarinfo(str(path), arcname="tu-dien-viet/" + path.relative_to(root).as_posix())
                    info.uid = info.gid = info.mtime = 0
                    info.uname = info.gname = ""
                    info.mode = 0o755 if path.name == "gradlew" else 0o644
                    with path.open("rb") as stream:
                        archive.addfile(info, stream)
    temporary.replace(target)
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "dist/tu-dien-viet-source.tar.gz")
    args = parser.parse_args()
    print(export_source(args.output))
