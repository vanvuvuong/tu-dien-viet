import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from import_ocr import build_database, folded, normalized


class ImportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def build(self, entries):
        source = self.root / "entries.jsonl"
        source.write_text("\n".join(json.dumps(e, ensure_ascii=False) for e in entries), encoding="utf-8")
        target = self.root / "dictionary.sqlite"
        info = build_database(source, target, dataset_id="test")
        return target, info

    def test_normalization_preserves_display_but_folds_vietnamese(self):
        self.assertEqual(folded("  ĐIỆN\u00a0thoại "), "dien thoai")
        self.assertEqual(normalized("hòa bình"), "hòa bình")

    def test_homonyms_fts_and_eligibility_are_preserved(self):
        path, info = self.build([
            dict(headword="án", homonym=1, body="Bàn cao."),
            dict(headword="án", homonym=2, body="Quyết định của toà án."),
            dict(headword="điện thoại", body="Thiết bị liên lạc.", eligible=False),
        ])
        with sqlite3.connect(path) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT count(*) FROM entries WHERE normalized='án'").fetchone()[0], 2)
            self.assertEqual(db.execute("SELECT eligible FROM entries WHERE search_key='dien thoai'").fetchone()[0], 0)
            matches = db.execute("SELECT e.headword FROM entries e JOIN entries_fts f ON e.id=f.docid "
                                 "WHERE entries_fts MATCH ?", ('\"lien*\" AND \"lac*\"',)).fetchall()
            self.assertEqual(matches, [("điện thoại",)])
        self.assertEqual(info["headwords"], 2)
        self.assertEqual(info["eligible_headwords"], 1)

    def test_review_priority_and_flags_are_packaged(self):
        path, _ = self.build([
            dict(headword="từ", body="Nghĩa.", review_flags=["low_headword_confidence"]),
            dict(headword="sạch", body="Nghĩa.", review_flags=[]),
        ])
        with sqlite3.connect(path) as db:
            self.assertEqual(db.execute("SELECT priority FROM entries WHERE headword='từ'").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT review_flags FROM entries WHERE headword='từ'").fetchone()[0],
                             '["low_headword_confidence"]')
            self.assertEqual(db.execute("SELECT priority FROM entries WHERE headword='sạch'").fetchone()[0], 5)
        with self.assertRaisesRegex(ValueError, "review_flags"):
            self.build([dict(headword="x", body="x", review_flags="bad")])

    def test_bad_import_does_not_replace_existing_database(self):
        target, _ = self.build([dict(headword="am", body="Chùa nhỏ.")])
        original = target.read_bytes()
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.build([dict(headword="am", body="a"), dict(headword="AM", body="b")])
        self.assertEqual(target.read_bytes(), original)

    def test_import_is_reproducible_and_keeps_stable_ids(self):
        entries = [dict(headword="am", body="Chùa nhỏ."), dict(headword="án", body="Bàn.", page=22)]
        target, first = self.build(entries)
        with sqlite3.connect(target) as db:
            first_ids = db.execute("SELECT uid FROM entries ORDER BY normalized").fetchall()
        _, second = self.build(list(reversed(entries)))
        self.assertEqual(first["sha256"], second["sha256"])
        entries[0]["body"] = "Chùa nhỏ, miếu nhỏ."
        self.build(entries)
        with sqlite3.connect(target) as db:
            self.assertEqual(db.execute("SELECT uid FROM entries ORDER BY normalized").fetchall(), first_ids)

    def test_invalid_fields_and_empty_input(self):
        for entry in [dict(headword="x", body=""), dict(headword="x", body="x", page=0),
                      dict(headword="x", body="x", page=True), dict(headword="x", body="x", eligible="false")]:
            with self.subTest(entry=entry), self.assertRaises(ValueError):
                self.build([entry])
        with self.assertRaises(ValueError):
            self.build([])


if __name__ == "__main__":
    unittest.main()
