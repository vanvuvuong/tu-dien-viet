#!/usr/bin/env python3
"""Export an actually built APK and its embedded data metadata to dist/."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--variant", choices=["auto", "local", "admin", "fdroid"], default="auto")
    parser.add_argument("--type", choices=["auto", "debug", "release"], default="auto")
    args = parser.parse_args()
    candidates = [("local", "debug"), ("admin", "debug"), ("fdroid", "debug"), ("fdroid", "release")]
    chosen = None
    for variant, build_type in candidates:
        if args.variant not in {"auto", variant} or args.type not in {"auto", build_type}:
            continue
        folder = ROOT / f"app/build/outputs/apk/{variant}/{build_type}"
        suffix = "-unsigned" if build_type == "release" else ""
        source = folder / f"app-{variant}-{build_type}{suffix}.apk"
        if source.exists():
            chosen = (variant, build_type, source, folder)
            break
    if not chosen:
        parser.error("Chưa có APK tương ứng. Chạy tools/build.sh trước.")
    variant, build_type, source, folder = chosen
    name = {"local": "tu-dien-viet", "admin": "tu-dien-viet-admin", "fdroid": "tu-dien-viet-fdroid"}[variant] + ("-unsigned" if build_type == "release" else "") + ".apk"
    target = ROOT / "dist" / name
    target.parent.mkdir(exist_ok=True)
    shutil.copyfile(source, target)
    with target.open("rb") as stream:
        checksum = hashlib.file_digest(stream, "sha256").hexdigest()
    target.with_suffix(".apk.sha256").write_text(f"{checksum}  {target.name}\n", encoding="utf-8")
    with zipfile.ZipFile(source) as archive:
        metadata = json.loads(archive.read("assets/dictionary.json"))
    build = json.loads((folder / "output-metadata.json").read_text())
    element = build["elements"][0]
    metadata.update(apk=target.name, apk_sha256=checksum, apk_bytes=target.stat().st_size,
                    version=element["versionName"], version_code=element["versionCode"],
                    package=build["applicationId"], min_android="6.0", min_sdk=23,
                    variant=variant, signing="unsigned" if build_type == "release" else "debug",
                    code_license="AGPL-3.0-or-later")
    info_name = "build-info.json" if variant == "local" else variant + "-build-info.json"
    (target.parent / info_name).write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"APK: {target} ({target.stat().st_size / 1048576:.2f} MiB)")
    print(f"Version: {metadata['version']} · {metadata['signing']} · data: {metadata['entries']} entries")
    print(f"SHA-256: {checksum}")


if __name__ == "__main__":
    main()
