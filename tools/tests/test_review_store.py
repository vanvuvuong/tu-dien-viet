import json
import hashlib
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from review_store import Conflict, ReviewStore


def database_sha256(path):
    with open(path, "rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / "entries.jsonl"
        entries = [
            dict(id="a1", headword="án", homonym=1, body="d. Bàn cao.", page=22, review_flags=["homonym_or_ocr_collision"]),
            dict(id="a2", headword="án", homonym=2, body="d. Quyết định của toà án.", page=22, review_flags=["homonym_or_ocr_collision"]),
            dict(id="b", headword="áp đảo", body="đg. Đè bẹp.\náp đặt đg. Dùng sức ép.", page=25, review_flags=["low_headword_confidence"]),
            dict(id="c", headword="cài đặt", body="[Cần đối chiếu phần nghĩa]", page=119, review_flags=["missing_body"]),
            dict(id="d", headword="anthracit", body="d. Thuật ngữ chuyên môn.", page=24, review_flags=[]),
        ]
        self.source.write_text("\n".join(json.dumps(e, ensure_ascii=False) for e in entries) + "\n", encoding="utf-8")
        self.original = self.source.read_bytes()
        self.store = ReviewStore(self.source, self.root / "work.sqlite")

    def editable(self, identifier):
        item = next(e for e in self.store.group(identifier)["entries"] if e["record"]["id"] == identifier)
        row = item["record"]
        return dict(id=identifier, revision=item["revision"], headword=row["headword"], body=row["body"],
                    homonym=row.get("homonym", 0), eligible=True, note="")

    def test_groups_reduce_queue_without_treating_homonyms_as_errors(self):
        stats = self.store.stats()
        self.assertEqual(stats["entries"], 5)
        self.assertEqual(stats["groups"], 4)
        self.assertEqual(stats["queue"], 2)
        self.assertEqual(stats["homonyms"], 1)
        result = self.store.listing(queue="homonyms")
        self.assertEqual(result["items"][0]["count"], 2)
        self.assertEqual(len(self.store.group("a1")["entries"]), 2)
        self.assertEqual(self.store.listing("cai dat", "all")["total"], 1)
        self.assertEqual(self.store.listing("chuyen mon", "all", in_body=True)["total"], 1)

    def test_edits_resume_and_original_file_remains_unchanged(self):
        edit = self.editable("b")
        edit["body"] = "đg. Bản đã hiệu đính."
        self.store.save([edit], "reviewed")
        resumed = ReviewStore(self.source, self.root / "work.sqlite")
        result = resumed.group("b")["entries"][0]
        self.assertEqual(result["record"]["body"], edit["body"])
        self.assertEqual(result["state"], "reviewed")
        self.assertIn("áp đặt", result["original"]["body"])
        self.assertEqual(self.source.read_bytes(), self.original)

    def test_export_attaches_reference_notes_from_sidecar(self):
        (self.root / "reference_notes.json").write_text(json.dumps({
            "notes": [dict(id="a1", headword="án", note="[Cao] Ghi chú tham chiếu.")]}),
            encoding="utf-8")
        result = self.store.export(self.root / "export")
        self.assertEqual(result["notes"]["updated"], 1)
        database = sqlite3.connect(result["database"])
        self.addCleanup(database.close)
        self.assertEqual(database.execute("SELECT admin_note FROM entries WHERE uid='a1'").fetchone()[0],
                         "[Cao] Ghi chú tham chiếu.")
        manifest = json.loads((self.root / "export" / "dictionary.json").read_text())
        self.assertEqual(manifest["sha256"], result["sha256"])
        self.assertEqual(manifest["sha256"], database_sha256(result["database"]))

    def test_group_with_another_error_is_not_duplicated_in_homonym_only_queue(self):
        with self.store.connect() as db:
            row = self.store._row(db, "a1")
            record = json.loads(row["record"])
            record["review_flags"].append("low_headword_confidence")
            self.store._update(db, "a1", record, "unreviewed")
        self.assertEqual(self.store.stats()["homonyms"], 0)
        self.assertEqual(self.store.listing(queue="homonyms")["total"], 0)

    def test_stale_batch_is_rejected_atomically(self):
        stale = self.editable("b")
        self.store.save([stale])
        valid = self.editable("a1")
        valid["body"] = "Không được lưu khi mục kia xung đột."
        with self.assertRaises(Conflict):
            self.store.save([valid, stale])
        self.assertEqual(self.editable("a1")["body"], "d. Bàn cao.")

    def test_merge_is_reversible_and_original_record_is_retained(self):
        before = self.editable("b")
        target = self.store.merge_previous("b", before["revision"])
        self.assertEqual(target, "a2")
        self.assertIn("áp đảo", self.editable("a2")["body"])
        self.assertEqual(self.store.group("b")["entries"][0]["state"], "excluded")
        self.store.undo()
        self.assertEqual(self.editable("b")["body"], before["body"])
        self.assertEqual(self.editable("a2")["body"], "d. Quyết định của toà án.")
        self.store.undo(redo=True)
        self.assertEqual(self.store.group("b")["entries"][0]["state"], "excluded")

    def test_split_undo_and_redo_preserve_both_meanings(self):
        before = self.editable("b")
        new_id = self.store.split("b", before["revision"], before["body"].index("áp đặt"), "áp đặt")
        self.assertEqual(self.editable("b")["body"], "đg. Đè bẹp.")
        self.assertEqual(self.editable(new_id)["body"], "đg. Dùng sức ép.")
        self.store.undo()
        self.assertEqual(self.editable("b")["body"], before["body"])
        with self.assertRaises(ValueError):
            self.store.group(new_id)
        self.store.undo(redo=True)
        self.assertEqual(self.editable(new_id)["headword"], "áp đặt")

    def test_export_is_importable_with_renamed_headwords_and_exclusions(self):
        edit = self.editable("b")
        edit.update(headword="án", homonym=1, body="Nghĩa thêm đã kiểm tra.")
        self.store.save([edit], "reviewed")
        c = self.editable("c")
        self.store.change_state("c", c["revision"], "excluded")
        result = self.store.export(self.root / "export")
        self.assertEqual(result["entries"], 4)
        with sqlite3.connect(result["database"]) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM entries WHERE normalized='án'").fetchone()[0], 3)
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(db.execute("SELECT priority FROM entries WHERE uid='a1'").fetchone()[0], 4)
            self.assertEqual(db.execute("SELECT review_flags FROM entries WHERE uid='a1'").fetchone()[0],
                             '["homonym_or_ocr_collision"]')
        records = [json.loads(line) for line in Path(result["jsonl"]).read_text().splitlines()]
        self.assertEqual(next(e for e in records if e["id"] == "b")["review_flags"], [])
        self.assertEqual(self.source.read_bytes(), self.original)

    def test_changed_source_does_not_overwrite_work(self):
        edit = self.editable("b")
        edit["body"] = "Đã sửa riêng."
        self.store.save([edit])
        self.source.write_text(self.source.read_text() + "\n")
        with self.assertRaisesRegex(ValueError, "Nguồn đã thay đổi"):
            ReviewStore(self.source, self.root / "work.sqlite")
        self.assertEqual(self.editable("b")["body"], "Đã sửa riêng.")

    def boundary_fixture(self):
        lines = [
            dict(page=144, line="line_144_82:1", text="cậu d. Nghĩa của cậu."),
            dict(page=144, line="line_144_98:1", text="ấm d. Từ thời trước dùng để gọi con trai"),
            dict(page=144, line="line_144_99:1", text="quan. Cậu đm, cô chiêu."),
            dict(page=144, line="line_144_100:1", text="d. 1 Thực vật. 2 Đơn vị vật có hình thân cây."),
            dict(page=145, line="line_145_1:0", text="3 Gỗ. 4 Người thông thạo. 5 Cây số. 6 Lạng vàng."),
        ]
        parent = dict(id="parent", headword="cậu", body="d. Nghĩa của cậu. " + " ".join(t["text"] for t in lines[1:]),
                      lines=lines, page=144, review_flags=[], eligible=False)
        with self.store.connect() as db:
            self.store._insert(db, parent, 20)
        return [dict(line="line_144_98:1", expected_text=lines[1]["text"], headword="cậu ấm", ocr_prefix="ấm"),
                dict(line="line_144_100:1", expected_text=lines[3]["text"], headword="cây", ocr_prefix="")]

    def test_reference_headword_fixes_update_groups_and_are_reversible(self):
        result = self.store.apply_headword_fixes([
            dict(old="án", headword="ân", source="test", reason="definition_overlap")])
        self.assertEqual(result["updated"], 2)
        self.assertEqual(self.editable("a1")["headword"], "ân")
        self.assertEqual(self.editable("a2")["headword"], "ân")
        self.assertEqual(self.editable("a1")["homonym"], 1)
        self.assertEqual(self.editable("a2")["homonym"], 2)
        self.assertIn("reference_fixes", self.store.group("a1")["entries"][0]["record"])
        self.store.undo()
        self.assertEqual(self.editable("a1")["headword"], "án")
        self.assertEqual(self.editable("a2")["headword"], "án")

    def test_reference_headword_fix_matches_exact_headword_not_case_variant(self):
        source = self.root / "case.jsonl"
        entries = [
            dict(id="x1", headword="sốI", homonym=1, body="t. Nói sõi.", page=1, review_flags=[]),
            dict(id="x2", headword="sối", homonym=2, body="d. Hàng sồi.", page=1, review_flags=[]),
        ]
        source.write_text("\n".join(json.dumps(e, ensure_ascii=False) for e in entries) + "\n", encoding="utf-8")
        store = ReviewStore(source, self.root / "case.sqlite")
        result = store.apply_headword_fixes([
            dict(old="sối", headword="sồi", source="test", reason="definition_overlap")])
        self.assertEqual(result["updated"], 1)
        self.assertEqual(store.group("x1")["entries"][0]["record"]["headword"], "sốI")
        self.assertEqual(store.group("x2")["entries"][0]["record"]["headword"], "sồi")

    def test_reference_headword_fix_rejects_existing_target_atomically(self):
        with self.assertRaises(Conflict):
            self.store.apply_headword_fixes([
                dict(old="áp đảo", headword="án", source="test", reason="definition_overlap")])
        self.assertEqual(self.editable("b")["headword"], "áp đảo")

    def test_restore_missing_heads_keeps_numbered_senses_and_cross_page_continuation(self):
        boundaries = self.boundary_fixture()
        ids = self.store.restore_boundaries("parent", 1, boundaries)
        self.assertEqual(self.editable("parent")["body"], "d. Nghĩa của cậu.")
        self.assertEqual(self.editable(ids[0])["headword"], "cậu ấm")
        tree = self.store.group(ids[1])["entries"][0]["record"]
        self.assertEqual(tree["headword"], "cây")
        self.assertTrue(tree["body"].startswith("d. 1 Thực vật."))
        self.assertIn("2 Đơn vị", tree["body"])
        self.assertIn("6 Lạng vàng", tree["body"])
        self.assertEqual([trace["page"] for trace in tree["lines"]], [144, 145])
        self.assertFalse(tree["eligible"])
        self.store.undo()
        self.assertIn("6 Lạng vàng", self.editable("parent")["body"])
        with self.assertRaises(ValueError):
            self.store.group(ids[1])
        self.store.undo(redo=True)
        self.assertEqual(self.editable(ids[1])["headword"], "cây")
        self.assertEqual(self.source.read_bytes(), self.original)

    def test_restore_preserves_reviewed_parent_and_later_child_edits(self):
        boundaries = self.boundary_fixture()
        edit = self.editable("parent")
        edit.update(body="d. Phần cha đã hiệu đính riêng.", note="Ghi chú đã lưu.")
        self.store.save([edit], "reviewed")
        ids = self.store.restore_boundaries("parent", 2, boundaries)
        parent = self.store.group("parent")["entries"][0]
        self.assertEqual(parent["state"], "reviewed")
        self.assertEqual(parent["record"]["body"], edit["body"])
        self.assertEqual(parent["record"]["review_note"], edit["note"])
        self.assertEqual(len(parent["record"]["lines"]), 1)
        child = self.editable(ids[0])
        child["body"] = "d. Phần con đã hiệu đính sau khi khôi phục."
        self.store.save([child], "reviewed")
        self.store.restore_boundaries("parent", parent["revision"], boundaries)
        self.assertEqual(self.editable(ids[0])["body"], child["body"])

    def test_restore_refuses_stale_revision_or_different_original_line(self):
        boundaries = self.boundary_fixture()
        with self.assertRaises(Conflict):
            self.store.restore_boundaries("parent", 99, boundaries)
        boundaries[0]["expected_text"] = "Một dòng gốc khác."
        with self.assertRaises(Conflict):
            self.store.restore_boundaries("parent", 1, boundaries)
        self.assertEqual(self.store.stats()["entries"], 6)
        self.assertEqual(self.editable("parent")["revision"], 1)


if __name__ == "__main__":
    unittest.main()
