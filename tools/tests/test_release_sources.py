import hashlib
import json
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from export_source import export_source, source_files
from prepare_fdroid import render


class ReleaseSourceTests(unittest.TestCase):
    def test_public_source_contains_build_inputs_but_no_private_data(self):
        paths = {p.relative_to(ROOT).as_posix() for p in source_files()}
        for required in ["LICENSE", "NOTICE", "LICENSES/CC0-1.0.txt", "LICENSES/Apache-2.0.txt", "app/build.gradle.kts",
                         "data/open/entries.jsonl", "app/src/common/assets/book_guide.json",
                          "tools/importer/import_ocr.py", "tools/review_ui/app.js", "gradle/wrapper/gradle-wrapper.jar",
                          "app/src/admin/java/vn/offline/tudien/AdminActivity.kt", "app/src/admin/AndroidManifest.xml",
                          "tools/apply_mobile_edits.py"]:
            self.assertIn(required, paths)
        for path in paths:
            self.assertFalse(path.startswith(("app/src/main/assets/", "data/processed/", "data/review/", "data/mobile/", "data/corrections/", "data/samples/", ".tooling/", ".cache/")), path)
            self.assertFalse(path.endswith((".pdf", ".sqlite", ".apk", ".jks", ".keystore")), path)

    def test_source_archive_is_deterministic(self):
        with tempfile.TemporaryDirectory() as directory:
            first = export_source(Path(directory) / "one.tar.gz")
            second = export_source(Path(directory) / "two.tar.gz")
            self.assertEqual(hashlib.sha256(first.read_bytes()).digest(), hashlib.sha256(second.read_bytes()).digest())
            with tarfile.open(first) as archive:
                self.assertIn("tu-dien-viet/data/open/entries.jsonl", archive.getnames())
                self.assertTrue(all(member.mtime == 0 for member in archive.getmembers()))

    def test_fdroid_template_requires_public_repo_and_full_commit(self):
        for url, commit in [("http://example.org/app.git", "a" * 40), ("https://user:password@example.org/app.git", "a" * 40),
                            ("https://example.org/app.git", "main")]:
            with self.assertRaises(ValueError):
                render(url, commit)
        result = render("https://example.org/app.git", "a" * 40)
        self.assertNotIn("@REPO@", result)
        self.assertNotIn("@COMMIT@", result)
        self.assertIn("License: AGPL-3.0-or-later", result)
        self.assertIn("      - fdroid", result)
        self.assertIn(json.dumps("https://example.org/app"), result)
        named = render("https://example.org/app.git", "a" * 40, "io.github.reader.tudien")
        self.assertIn("fdroidApplicationId=io.github.reader.tudien", named)
        self.assertNotIn("@APPLICATION_PROPERTY@", named)
        with self.assertRaises(ValueError):
            render("https://example.org/app.git", "a" * 40, "invalid-id")


if __name__ == "__main__":
    unittest.main()
