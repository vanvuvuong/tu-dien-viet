from copy import deepcopy
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
from apply_mobile_edits import apply_mobile_edits, view


def entry(identifier, headword, body):
    return dict(id=identifier, headword=headword, body=body, source="Nguồn thử", page=144,
                homonym=0, eligible=False, admin_note="", admin_reviewed=False)


def patch(changes, revision=1):
    return dict(format="tu-dien-viet-corrections", schema_version=1, workspace_id="ddbe18e2-877e-4e42-b146-209c13523a09",
                revision=revision, base=dict(dataset_id="test", sha256="a" * 64, name="Từ thử", license="CC0-1.0"), changes=changes)


def change(before, after):
    return dict(id=(before or after)["id"], before=before, after=after)


class MobileEditsTests(unittest.TestCase):
    def setUp(self):
        self.parent = entry("p", "cậu", "d. Nghĩa cha. cậu ấm d. Con trai nhà quan. cây d. 1 Thực vật. 2 Đơn vị. 3 Gỗ. 4 Người giỏi. 5 Cây số. 6 Lạng vàng.")
        self.records = [dict(self.parent, lines=[dict(page=144, line="original", text="Dấu vết gốc")]), entry("other", "từ khác", "Nghĩa khác.")]

    def test_phone_split_rename_and_full_senses_preserve_original_trace(self):
        first = dict(self.parent, body="d. Nghĩa cha.", admin_reviewed=True)
        child = entry("new", "cây", "d. 1 Thực vật. 2 Đơn vị. 3 Gỗ. 4 Người giỏi. 5 Cây số. 6 Lạng vàng.")
        changes = patch([change(self.parent, first), change(None, child)])
        result, report = apply_mobile_edits(self.records, changes)
        self.assertEqual(report["added"], 1)
        self.assertEqual(result[0]["lines"], self.records[0]["lines"])
        self.assertEqual(result[0]["review_status"], "reviewed")
        self.assertEqual(sum(e["headword"] == "cây" for e in result), 1)
        self.assertIn("6 Lạng vàng.", result[-1]["body"])
        self.assertEqual(self.records[0]["body"], self.parent["body"])

    def test_later_exports_and_phone_undo_are_applied_cumulatively(self):
        first = patch([change(self.parent, dict(self.parent, body="Lần sửa một."))], 1)
        records, _ = apply_mobile_edits(self.records, first)
        second = patch([change(self.parent, dict(self.parent, body="Lần sửa hai."))], 2)
        records, _ = apply_mobile_edits(records, second, first)
        self.assertEqual(records[0]["body"], "Lần sửa hai.")
        undo = patch([], 3)
        records, _ = apply_mobile_edits(records, undo, second)
        self.assertEqual(view(records[0]), self.parent)

    def test_same_export_is_idempotent_and_older_export_is_rejected(self):
        current = patch([change(self.parent, dict(self.parent, body="Đã sửa."))], 4)
        records, _ = apply_mobile_edits(self.records, current)
        again, report = apply_mobile_edits(records, current, current)
        self.assertEqual(again, records)
        self.assertEqual(report["updated"], 0)
        with self.assertRaisesRegex(ValueError, "older"):
            apply_mobile_edits(records, patch([], 3), current)

    def test_unrelated_edits_merge_but_conflicting_definition_never_overwrites(self):
        corrections = patch([change(self.parent, dict(self.parent, body="Nghĩa trên điện thoại."))])
        changed = deepcopy(self.records)
        changed[0]["source"] = "Nguồn đã sửa trên máy khác"
        result, _ = apply_mobile_edits(changed, corrections)
        self.assertEqual(result[0]["source"], changed[0]["source"])
        changed[0]["body"] = "Nghĩa khác vừa được sửa."
        with self.assertRaisesRegex(ValueError, "conflicting body"):
            apply_mobile_edits(changed, corrections)
        self.assertEqual(changed[0]["body"], "Nghĩa khác vừa được sửa.")

    def test_delete_and_restore_or_remove_mobile_added_entry(self):
        deleted = patch([change(self.parent, None)])
        records, _ = apply_mobile_edits(self.records, deleted)
        self.assertEqual(len(records), 1)
        records, _ = apply_mobile_edits(records, patch([], 2), deleted)
        self.assertEqual(view(next(e for e in records if e["id"] == "p")), self.parent)
        new = entry("new", "mục mới", "Nghĩa mới.")
        added = patch([change(None, new)], 3)
        records, _ = apply_mobile_edits(self.records, added)
        records, _ = apply_mobile_edits(records, patch([], 4), added)
        self.assertFalse(any(e["id"] == "new" for e in records))

    def test_bad_ids_flags_and_homonym_collision_are_rejected(self):
        duplicate = patch([change(self.parent, self.parent)] * 2)
        with self.assertRaises(ValueError):
            apply_mobile_edits(self.records, duplicate)
        bad = dict(self.parent, eligible=1)
        with self.assertRaises(ValueError):
            apply_mobile_edits(self.records, patch([change(self.parent, bad)]))
        collision = entry("new", "cậu", "Nghĩa khác.")
        with self.assertRaisesRegex(ValueError, "duplicate"):
            apply_mobile_edits(self.records, patch([change(None, collision)]))

    def test_cli_roundtrip_builds_sqlite_and_records_workspace_revision(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.jsonl"
            source.write_text("\n".join(json.dumps(e, ensure_ascii=False) for e in self.records) + "\n", encoding="utf-8")
            original = source.read_bytes()
            corrections = root / "phone.json"
            current = patch([change(self.parent, dict(self.parent, headword="cậu đã sửa", body="Nghĩa trên điện thoại."))])
            corrections.write_text(json.dumps(current, ensure_ascii=False), encoding="utf-8")
            command = [sys.executable, "-B", str(TOOLS / "apply_mobile_edits.py"), str(corrections),
                       "--input", str(source), "--output", str(root / "mobile.jsonl"),
                       "--state-dir", str(root / "states"), "--assets", str(root / "assets")]
            result = subprocess.run(command, check=True, capture_output=True, text=True)
            self.assertEqual(json.loads(result.stdout)["updated"], 1)
            with sqlite3.connect(root / "assets/dictionary.sqlite") as db:
                self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                self.assertEqual(db.execute("SELECT body FROM entries WHERE uid='p'").fetchone()[0], "Nghĩa trên điện thoại.")
                self.assertEqual(db.execute("SELECT count(*) FROM entries_fts WHERE entries_fts MATCH 'dien'").fetchone()[0], 1)
            self.assertEqual(source.read_bytes(), original)
            saved = json.loads((root / "states" / (current["workspace_id"] + ".json")).read_text())
            self.assertEqual(saved["revision"], 1)

    def test_cli_later_export_restores_deleted_record_with_its_scan_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.jsonl"
            source.write_text("\n".join(json.dumps(e, ensure_ascii=False) for e in self.records) + "\n", encoding="utf-8")
            corrections = root / "phone.json"
            output = root / "mobile.jsonl"
            command = [sys.executable, "-B", str(TOOLS / "apply_mobile_edits.py"), str(corrections),
                       "--output", str(output), "--state-dir", str(root / "states"), "--assets", str(root / "assets")]
            corrections.write_text(json.dumps(patch([change(self.parent, None)])), encoding="utf-8")
            subprocess.run(command + ["--input", str(source)], check=True, capture_output=True)
            corrections.write_text(json.dumps(patch([], 2)), encoding="utf-8")
            subprocess.run(command, check=True, capture_output=True)
            records = [json.loads(line) for line in output.read_text().splitlines()]
            restored = next(e for e in records if e["id"] == "p")
            self.assertEqual(restored["lines"], self.records[0]["lines"])
            self.assertEqual(view(restored), self.parent)


if __name__ == "__main__":
    unittest.main()
