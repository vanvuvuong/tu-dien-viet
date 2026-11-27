#!/usr/bin/env python3
"""Verify that the public source archive builds without private data or network."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import zipfile
import xml.etree.ElementTree as ET

from export_source import export_source

ROOT = Path(__file__).resolve().parents[1]


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main():
    (ROOT / "dist").mkdir(exist_ok=True)
    archive = export_source(ROOT / "dist/tu-dien-viet-source.tar.gz")
    with tempfile.TemporaryDirectory(prefix="tudien-fdroid-", dir=os.environ.get("TUDIEN_TEMP_DIR")) as directory:
        with tarfile.open(archive) as package:
            package.extractall(directory, filter="data")
        source = Path(directory) / "tu-dien-viet"
        env = os.environ.copy()
        env.update(JAVA_HOME=str(ROOT / ".tooling/jdk"), ANDROID_HOME=str(ROOT / ".tooling/android-sdk"),
                   ANDROID_SDK_ROOT=str(ROOT / ".tooling/android-sdk"), ANDROID_USER_HOME=str(ROOT / ".cache/android"),
                   GRADLE_USER_HOME=str(ROOT / ".cache/gradle"))
        env["PATH"] = env["JAVA_HOME"] + "/bin:" + env.get("PATH", "")
        assert not (source / "app/src/main/assets/dictionary.sqlite").exists()
        subprocess.run(["bash", str(source / "gradlew"), "--project-dir", str(source), "--offline", ":app:assembleFdroidRelease"],
                       env=env, cwd=source, check=True, timeout=300)
        apk = source / "app/build/outputs/apk/fdroid/release/app-fdroid-release-unsigned.apk"
        with zipfile.ZipFile(apk) as package:
            data = json.loads(package.read("assets/dictionary.json"))
            assert data["license"] == "CC0-1.0" and data["entries"] == 90
            assert "assets/book_guide_ocr.json" not in package.namelist()
            assert "assets/book_guide_local.json" not in package.namelist()
            for name in ["license.txt", "notice.txt", "apache-license.txt", "cc0-license.txt"]:
                assert "assets/" + name in package.namelist()
        local = ROOT / "app/build/outputs/apk/fdroid/release/app-fdroid-release-unsigned.apk"
        rebuilt_hash = checksum(apk)
        same_as_worktree = local.exists() and checksum(local) == rebuilt_hash
        custom_id = "io.github.reader.tudien"
        subprocess.run(["bash", str(source / "gradlew"), "--project-dir", str(source), "--offline",
                        ":app:processFdroidReleaseManifest", "-PfdroidApplicationId=" + custom_id],
                       env=env, cwd=source, check=True, timeout=180)
        manifests = list((source / "app/build/intermediates/merged_manifests/fdroidRelease").rglob("AndroidManifest.xml"))
        assert manifests
        manifest = ET.parse(manifests[0]).getroot()
        assert manifest.attrib["package"] == custom_id
        activity = manifest.find("application/activity")
        assert activity.attrib["{http://schemas.android.com/apk/res/android}name"] == "vn.offline.tudien.MainActivity"
        report = dict(status="passed", offline=True, source_archive=str(archive), source_sha256=checksum(archive),
                      apk_sha256=rebuilt_hash, same_unsigned_apk_as_worktree=same_as_worktree,
                      entries=data["entries"], data_license=data["license"], private_data_present=False,
                      custom_application_id_verified=custom_id)
        (ROOT / "dist/fdroid-clean-build.json").write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
