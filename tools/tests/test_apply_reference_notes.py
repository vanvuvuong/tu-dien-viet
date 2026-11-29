import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from apply_reference_notes import apply_notes, database_sha256, refresh_manifest


class NoteTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = sqlite3.connect(Path(self.temp.name) / "notes.sqlite")
        self.addCleanup(self.db.close)
        self.db.execute("CREATE TABLE entries(uid TEXT PRIMARY KEY,headword TEXT NOT NULL)")

    def test_notes_only_touch_matching_unreviewed_entries_and_are_idempotent(self):
        self.db.executemany("INSERT INTO entries VALUES(?,?)",
                            [("a", "án"), ("b", "bàn"), ("c", "cây")])
        notes = [
            dict(id="a", headword="án", note="[Cao] note"),
            dict(id="b", headword="bàn khác", note="[Cao] stale"),
            dict(id="c", headword="cây", note="[Cao] note"),
            dict(id="x", headword="xa", note="[Cao] missing"),
            dict(id="a", headword="án", note=""),
        ]
        first = apply_notes(self.db, notes)
        self.assertEqual(first, dict(total=5, updated=2, skipped=2, missing=["x"]))
        self.db.commit()
        rows = dict(self.db.execute("SELECT uid,admin_note FROM entries"))
        self.assertEqual(rows["a"], "[Cao] note")
        self.assertEqual(rows["b"], "")
        self.assertEqual(rows["c"], "[Cao] note")
        self.db.execute("UPDATE entries SET admin_reviewed=1 WHERE uid='b'")
        second = apply_notes(self.db, notes)
        self.assertEqual(second["updated"], 0)
        self.assertEqual(second["skipped"], 4)
        self.assertEqual(second["missing"], ["x"])
        self.assertEqual(dict(self.db.execute("SELECT uid,admin_note FROM entries"))["c"], "[Cao] note")

    def test_refresh_manifest_matches_database_file(self):
        path = Path(self.temp.name) / "dictionary.sqlite"
        self.db.execute("ATTACH DATABASE ? AS target", (str(path),))
        self.db.execute("CREATE TABLE target.entries(uid TEXT)")
        self.db.commit()
        self.db.close()
        manifest = path.with_suffix(".json")
        manifest.write_text(json.dumps(dict(sha256="0" * 64)), encoding="utf-8")
        checksum = refresh_manifest(path)
        self.assertEqual(checksum, database_sha256(path))
        self.assertEqual(json.loads(manifest.read_text())["sha256"], checksum)


if __name__ == "__main__":
    unittest.main()
