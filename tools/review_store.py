"""Persistent, reversible editing of OCR entries; never rewrites the input file."""
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import sys
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parent / "importer"))
from import_ocr import build_database, folded, normalized

STATES = {"unreviewed", "reviewed", "deferred", "excluded"}
CRITICAL = {"missing_body", "headword_noise", "long_headword", "long_entry_check_for_missing_boundaries"}


class Conflict(ValueError):
    pass


def priority(flags):
    flags = set(flags)
    if flags & CRITICAL:
        return 0
    if "low_headword_confidence" in flags:
        return 1
    if flags - {"homonym_or_ocr_collision"}:
        return 2
    return 4 if flags else 5


class ReviewStore:
    def __init__(self, source, database):
        self.source = Path(source).resolve()
        self.database = Path(database).resolve()
        self.database.parent.mkdir(parents=True, exist_ok=True)
        with self.source.open("rb") as stream:
            fingerprint = hashlib.file_digest(stream, "sha256").hexdigest()
        with self.connect() as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS entries(
                    id TEXT PRIMARY KEY,ordinal INTEGER NOT NULL,record TEXT NOT NULL,original TEXT NOT NULL,
                    group_key TEXT NOT NULL,headword TEXT NOT NULL,headword_folded TEXT NOT NULL,
                    body_folded TEXT NOT NULL,page INTEGER NOT NULL,flags TEXT NOT NULL,
                    priority INTEGER NOT NULL,state TEXT NOT NULL DEFAULT 'unreviewed',revision INTEGER NOT NULL DEFAULT 1);
                CREATE INDEX IF NOT EXISTS entry_groups ON entries(group_key);
                CREATE INDEX IF NOT EXISTS entry_queue ON entries(state,priority,ordinal);
                CREATE VIRTUAL TABLE IF NOT EXISTS search USING fts4(headword_folded,body_folded,tokenize=unicode61);
                CREATE TABLE IF NOT EXISTS changes(id INTEGER PRIMARY KEY,description TEXT NOT NULL,
                    before_json TEXT NOT NULL,after_json TEXT NOT NULL,undone INTEGER NOT NULL DEFAULT 0,at TEXT NOT NULL);
            """)
            old = db.execute("SELECT value FROM meta WHERE key='source_sha256'").fetchone()
            if old and old[0] != fingerprint:
                raise ValueError("Nguồn đã thay đổi. Dùng đường dẫn --workdb mới để giữ an toàn các bản sửa hiện có.")
            if old is None:
                with self.source.open(encoding="utf-8-sig") as source:
                    for index, line in enumerate(source):
                        if not line.strip():
                            continue
                        record = json.loads(line)
                        record.setdefault("id", f"entry-{index}")
                        self._insert(db, record, index)
                db.execute("INSERT INTO meta VALUES('source_sha256',?)", (fingerprint,))

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.database, timeout=20)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def _materialized(record):
        flags = record.get("review_flags", [])
        return dict(group_key=normalized(record["headword"]), headword=record["headword"],
                    headword_folded=folded(record["headword"]), body_folded=folded(record["body"]),
                    page=record.get("page") or 0, flags=json.dumps(flags), priority=priority(flags))

    def _insert(self, db, record, ordinal, state="unreviewed"):
        raw = json.dumps(record, ensure_ascii=False)
        values = dict(id=record["id"], ordinal=ordinal, record=raw, original=raw, state=state, revision=1,
                      **self._materialized(record))
        columns = list(values)
        db.execute(f"INSERT INTO entries({','.join(columns)}) VALUES({','.join('?' for _ in columns)})", list(values.values()))
        self._index(db, record["id"])

    @staticmethod
    def _index(db, identifier):
        row = db.execute("SELECT rowid,headword_folded,body_folded FROM entries WHERE id=?", (identifier,)).fetchone()
        if row:
            db.execute("DELETE FROM search WHERE docid=?", (row[0],))
            db.execute("INSERT INTO search(docid,headword_folded,body_folded) VALUES(?,?,?)", tuple(row))

    @staticmethod
    def _snapshot(db, identifiers):
        return {identifier: (dict(row) if (row := db.execute("SELECT * FROM entries WHERE id=?", (identifier,)).fetchone()) else None)
                for identifier in identifiers}

    @staticmethod
    def _audit(db, description, before, after):
        db.execute("DELETE FROM changes WHERE undone=1")
        db.execute("INSERT INTO changes(description,before_json,after_json,at) VALUES(?,?,?,?)",
                   (description, json.dumps(before, ensure_ascii=False), json.dumps(after, ensure_ascii=False),
                    datetime.now(timezone.utc).isoformat()))

    def _update(self, db, identifier, record, state):
        values = dict(record=json.dumps(record, ensure_ascii=False), state=state, **self._materialized(record))
        db.execute(f"UPDATE entries SET {','.join(key+'=?' for key in values)},revision=revision+1 WHERE id=?",
                   [*values.values(), identifier])
        self._index(db, identifier)

    @staticmethod
    def _row(db, identifier, revision=None):
        row = db.execute("SELECT * FROM entries WHERE id=?", (identifier,)).fetchone()
        if row is None:
            raise ValueError("Không tìm thấy mục từ.")
        if revision is not None and row["revision"] != revision:
            raise Conflict("Mục đã được sửa ở nơi khác. Tải lại trước khi lưu; bản sửa hiện tại chưa bị ghi đè.")
        return row

    def stats(self):
        with self.connect() as db:
            states = dict(db.execute("SELECT state,COUNT(*) FROM entries GROUP BY state"))
            counts = dict(db.execute("""SELECT
                COUNT(DISTINCT CASE WHEN state='unreviewed' AND priority<4 THEN group_key END) AS queue,
                COUNT(DISTINCT CASE WHEN state='unreviewed' AND priority=4 AND group_key NOT IN
                    (SELECT group_key FROM entries WHERE state='unreviewed' AND priority<4)
                    THEN group_key END) AS homonyms,
                COUNT(DISTINCT CASE WHEN state='unreviewed' AND priority=0 THEN group_key END) AS critical,
                COUNT(DISTINCT group_key) AS groups,COUNT(*) AS entries FROM entries""").fetchone())
            counts.update(states=states,
                          can_undo=bool(db.execute("SELECT 1 FROM changes WHERE undone=0 LIMIT 1").fetchone()),
                          can_redo=bool(db.execute("SELECT 1 FROM changes WHERE undone=1 LIMIT 1").fetchone()))
            return counts

    def listing(self, query="", queue="needs", offset=0, limit=40, in_body=False):
        conditions = {
            "needs": "state='unreviewed' AND priority<4", "critical": "state='unreviewed' AND priority=0",
            "homonyms": "state='unreviewed' AND priority=4 AND group_key NOT IN (SELECT group_key FROM entries WHERE state='unreviewed' AND priority<4)", "unreviewed": "state='unreviewed'",
            "reviewed": "state='reviewed'", "deferred": "state='deferred'", "excluded": "state='excluded'",
            "all": "state<>'excluded'",
        }
        where = conditions.get(queue, conditions["needs"])
        args = []
        if query.strip():
            term = folded(query)
            where += " AND (headword_folded LIKE ? ESCAPE '\\'"
            args.append("%" + term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
            tokens = re.findall(r"[^\W_]+", term)
            if in_body and tokens:
                where += " OR rowid IN (SELECT docid FROM search WHERE search MATCH ?)"
                args.append(" AND ".join('"' + token + '*"' for token in tokens[:8]))
            where += ")"
        with self.connect() as db:
            total = db.execute(f"SELECT COUNT(DISTINCT group_key) FROM entries WHERE {where}", args).fetchone()[0]
            rows = db.execute(f"""SELECT MIN(id) AS id,MIN(headword) AS headword,group_key,
                COUNT(*) AS matching_count,MIN(page) AS page,MIN(priority) AS priority,
                MIN(state) AS state,MIN(ordinal) AS ordinal FROM entries WHERE {where}
                GROUP BY group_key ORDER BY MIN(priority),MIN(ordinal)
                LIMIT ? OFFSET ?""", [*args, min(100, max(1, limit)), max(0, offset)]).fetchall()
            items = []
            for row in rows:
                item = dict(row)
                item["count"] = db.execute("SELECT COUNT(*) FROM entries WHERE group_key=? AND state<>'excluded'", (row["group_key"],)).fetchone()[0]
                items.append(item)
            return dict(total=total, offset=offset, items=items)

    def group(self, identifier):
        with self.connect() as db:
            selected = self._row(db, identifier)
            rows = db.execute("SELECT * FROM entries WHERE group_key=? ORDER BY ordinal", (selected["group_key"],)).fetchall()
            result = []
            for row in rows:
                record = json.loads(row["record"])
                previous = db.execute("SELECT id,headword FROM entries WHERE ordinal<? AND state<>'excluded' ORDER BY ordinal DESC LIMIT 1", (row["ordinal"],)).fetchone()
                result.append(dict(record=record, original=json.loads(row["original"]), state=row["state"],
                                   revision=row["revision"], previous=dict(previous) if previous else None))
            return dict(id=identifier, headword=selected["headword"], entries=result)

    def save(self, edits, state=None):
        if not isinstance(edits, list) or not edits or len(edits) > 100:
            raise ValueError("Danh sách sửa không hợp lệ.")
        identifiers = [item["id"] for item in edits]
        with self.connect() as db:
            before = self._snapshot(db, identifiers)
            for edit in edits:
                row = self._row(db, edit["id"], edit.get("revision"))
                record = json.loads(row["record"])
                headword, body = edit.get("headword"), edit.get("body")
                if not isinstance(headword, str) or not headword.strip() or len(headword) > 300:
                    raise ValueError("Đầu mục phải có chữ và không vượt 300 ký tự.")
                if not isinstance(body, str) or not body.strip() or len(body) > 500_000:
                    raise ValueError("Phần nghĩa phải có nội dung và không vượt 500.000 ký tự.")
                homonym = edit.get("homonym", 0)
                if type(homonym) is not int or homonym < 0:
                    raise ValueError("Số đồng âm phải là số nguyên không âm.")
                target_state = state or edit.get("state", row["state"])
                if target_state not in STATES:
                    raise ValueError("Trạng thái duyệt không hợp lệ.")
                record.update(headword=headword.strip(), body=body.strip(), homonym=homonym,
                              eligible=bool(edit.get("eligible", False)), review_note=str(edit.get("note", ""))[:20_000])
                self._update(db, row["id"], record, target_state)
            self._audit(db, "Duyệt nhóm" if state == "reviewed" else "Lưu sửa", before, self._snapshot(db, identifiers))
        return identifiers[0]

    def change_state(self, identifier, revision, state):
        if state not in STATES:
            raise ValueError("Trạng thái không hợp lệ.")
        with self.connect() as db:
            row = self._row(db, identifier, revision)
            before = self._snapshot(db, [identifier])
            self._update(db, identifier, json.loads(row["record"]), state)
            self._audit(db, "Đổi trạng thái", before, self._snapshot(db, [identifier]))

    def merge_previous(self, identifier, revision):
        with self.connect() as db:
            row = self._row(db, identifier, revision)
            previous = db.execute("SELECT * FROM entries WHERE ordinal<? AND state<>'excluded' ORDER BY ordinal DESC LIMIT 1", (row["ordinal"],)).fetchone()
            if previous is None:
                raise ValueError("Không có mục trước để ghép.")
            identifiers = [identifier, previous["id"]]
            before = self._snapshot(db, identifiers)
            current, target = json.loads(row["record"]), json.loads(previous["record"])
            target["body"] = target["body"].rstrip() + "\n\n" + current["headword"] + " " + current["body"]
            target["lines"] = target.get("lines", []) + current.get("lines", [])
            target["review_flags"] = sorted(set(target.get("review_flags", []) + current.get("review_flags", []) + ["manual_merge"]))
            current["merged_into"] = previous["id"]
            self._update(db, previous["id"], target, "unreviewed")
            self._update(db, identifier, current, "excluded")
            self._audit(db, "Ghép vào mục trước", before, self._snapshot(db, identifiers))
            return previous["id"]

    def split(self, identifier, revision, offset, headword):
        with self.connect() as db:
            row = self._row(db, identifier, revision)
            record = json.loads(row["record"])
            if type(offset) is not int or not 0 < offset < len(record["body"]):
                raise ValueError("Chọn vị trí nằm trong phần nghĩa để tách.")
            if not isinstance(headword, str) or not headword.strip() or len(headword) > 300:
                raise ValueError("Cần đầu mục mới hợp lệ.")
            first, rest = record["body"][:offset].strip(), record["body"][offset:].strip()
            headword = headword.strip()
            if rest.startswith(headword):
                rest = rest[len(headword):].lstrip()
            if not first or not rest:
                raise ValueError("Cả hai mục phải có phần nghĩa.")
            new_id = identifier + "-split-" + uuid.uuid4().hex[:12]
            before = self._snapshot(db, [identifier, new_id])
            new = dict(record, id=new_id, headword=headword, body=rest, homonym=0, split_from=identifier,
                       review_flags=["manual_split"], eligible=False)
            record["body"] = first
            traces = record.get("lines", [])
            match = next((i for i, line in enumerate(traces) if normalized(line.get("text", "")).startswith(normalized(headword))), None)
            if match is not None:
                record["lines"] = traces[:match] or traces[:1]
                new["lines"] = traces[match:]
                new["page"] = traces[match]["page"]
            db.execute("UPDATE entries SET ordinal=ordinal+1 WHERE ordinal>?", (row["ordinal"],))
            self._update(db, identifier, record, "unreviewed")
            self._insert(db, new, row["ordinal"] + 1)
            self._audit(db, "Tách mục", before, self._snapshot(db, [identifier, new_id]))
            return new_id

    def apply_headword_fixes(self, changes):
        """Apply audited reference-driven headword changes to whole groups."""
        if not isinstance(changes, list) or not changes or len(changes) > 5000:
            raise ValueError("Danh sách sửa đầu mục không hợp lệ.")
        prepared, seen = [], set()
        for change in changes:
            if not isinstance(change, dict):
                raise ValueError("Mỗi thay đổi phải là một đối tượng.")
            old, new = change.get("old"), change.get("headword")
            if not isinstance(old, str) or not old.strip() or not isinstance(new, str) or not new.strip():
                raise ValueError("Cần đầu mục cũ và mới.")
            if len(new) > 300:
                raise ValueError("Đầu mục mới vượt 300 ký tự.")
            old_key, new_key = old, normalized(new)
            if normalized(old) == new_key:
                raise ValueError("Đầu mục cũ và mới trùng nhau.")
            if old_key in seen:
                raise ValueError(f"Đầu mục cũ lặp: {old}")
            seen.add(old_key)
            prepared.append((old_key, new.strip(), change.get("source", "reference"),
                             change.get("reason", "")))
        targets = [normalized(new) for _, new, _, _ in prepared]
        if len(targets) != len(set(targets)):
            raise ValueError("Nhiều đầu mục cũ cùng đổi về một đầu mục mới.")
        with self.connect() as db:
            rows = db.execute("SELECT * FROM entries WHERE state<>'excluded' ORDER BY ordinal").fetchall()
            by_old, existing = {}, {}
            for row in rows:
                by_old.setdefault(row["headword"], []).append(row)
                existing.setdefault(normalized(row["headword"]), []).append(row)
            groups = []
            for old_key, new, source, reason in prepared:
                if old_key not in by_old:
                    raise ValueError(f"Không tìm thấy đầu mục: {old_key}")
                new_key = normalized(new)
                if new_key in existing:
                    raise Conflict(f"Đầu mục đích đã tồn tại: {new}")
                groups.append((old_key, new, source, reason, by_old[old_key]))
            identifiers, skipped = [], []
            changed = [row["id"] for *_, group in groups for row in group
                       if not any(item["state"] == "reviewed" for item in group)]
            before = self._snapshot(db, changed)
            for old_key, new, source, reason, group in groups:
                if any(row["state"] == "reviewed" for row in group):
                    skipped.extend(row["id"] for row in group if row["state"] == "reviewed")
                    continue
                for row in group:
                    record = json.loads(row["record"])
                    old_headword = record["headword"]
                    record["headword"] = new
                    record["reference_fixes"] = [*record.get("reference_fixes", []), dict(
                        old_headword=old_headword, source=source, reason=reason,
                        method="cross_check_refs")]
                    self._update(db, row["id"], record, row["state"])
                    identifiers.append(row["id"])
            if identifiers:
                self._audit(db, "Đối chiếu tham chiếu: sửa đầu mục", before,
                            self._snapshot(db, identifiers))
            return dict(updated=len(identifiers), skipped=skipped, ids=identifiers)

    def restore_boundaries(self, identifier, revision, boundaries):
        """Recover missing entries from original traces, retaining edited parent text."""
        if not isinstance(boundaries, list) or not boundaries:
            raise ValueError("Cần các ranh giới đã đối chiếu bản scan.")
        with self.connect() as db:
            row = self._row(db, identifier, revision)
            original = json.loads(row["original"])
            current = json.loads(row["record"])
            traces = original.get("lines", [])
            positions, identifiers = [], []
            for boundary in boundaries:
                matches = [i for i, trace in enumerate(traces) if trace.get("line") == boundary["line"]]
                if len(matches) != 1 or matches[0] == 0:
                    raise ValueError("Không tìm thấy một dòng đầu mục mới duy nhất trong dấu vết gốc.")
                index = matches[0]
                if traces[index]["text"] != boundary["expected_text"]:
                    raise Conflict("Dòng OCR gốc khác với ranh giới đã đối chiếu.")
                if not isinstance(boundary.get("headword"), str) or not boundary["headword"].strip():
                    raise ValueError("Cần đầu mục đã đối chiếu.")
                positions.append(index)
                identifiers.append(f"hocr-{traces[index]['page']}-{boundary['line']}")
            if positions != sorted(set(positions)):
                raise ValueError("Các ranh giới phải theo thứ tự và không trùng nhau.")
            existing = [db.execute("SELECT record FROM entries WHERE id=?", (key,)).fetchone() for key in identifiers]
            if all(existing) and all(json.loads(item[0]).get("restored_from") == identifier for item in existing):
                return identifiers
            if any(existing):
                raise Conflict("Một đầu mục đích đã tồn tại; cần đối chiếu trước khi khôi phục.")
            tail = " ".join(trace["text"] for trace in traces[positions[0]:])
            if not original["body"].endswith(tail):
                raise Conflict("Phần nghĩa gốc không khớp dấu vết dòng.")
            if current["body"] == original["body"]:
                current["body"] = original["body"][:-len(tail)].rstrip()
            elif any(boundary["expected_text"] in current["body"] for boundary in boundaries):
                raise Conflict("Phần nghĩa đã sửa vẫn chứa đầu mục mới; cần tách phần đã sửa trước.")
            if not current["body"].strip():
                raise ValueError("Mục cũ phải giữ phần nghĩa.")
            children = []
            for number, (boundary, index, new_id) in enumerate(zip(boundaries, positions, identifiers)):
                lines = traces[index:positions[number + 1] if number + 1 < len(positions) else len(traces)]
                text = " ".join(trace["text"] for trace in lines)
                prefix = boundary.get("ocr_prefix", boundary["headword"])
                if prefix and not text.startswith(prefix + " "):
                    raise Conflict("Tiền tố OCR không khớp đầu mục đã đối chiếu.")
                body = boundary.get("body", text[len(prefix):].lstrip())
                if not isinstance(body, str) or not body.strip():
                    raise ValueError("Mục khôi phục phải có phần nghĩa.")
                child = dict(original, id=new_id, headword=boundary["headword"].strip(), body=body.strip(),
                             page=lines[0]["page"], lines=lines, homonym=0, restored_from=identifier,
                             boundary="scan_verified_restoration", headword_confidence=None, text_confidence=None,
                             boundary_margin=0, review_flags=["restored_boundary_check_text"], eligible=False,
                             review_note=boundary.get("note", "Ranh giới đã đối chiếu scan; cần rà phần nghĩa."))
                children.append(child)
            before = self._snapshot(db, [identifier, *identifiers])
            current["lines"] = traces[:positions[0]]
            db.execute("UPDATE entries SET ordinal=ordinal+? WHERE ordinal>?", (len(children), row["ordinal"]))
            self._update(db, identifier, current, row["state"])
            for index, child in enumerate(children, 1):
                self._insert(db, child, row["ordinal"] + index)
            self._audit(db, "Khôi phục ranh giới mục từ", before, self._snapshot(db, [identifier, *identifiers]))
            return identifiers

    def undo(self, redo=False):
        with self.connect() as db:
            action = db.execute("SELECT * FROM changes WHERE undone=? ORDER BY id " + ("ASC" if redo else "DESC") + " LIMIT 1", (1 if redo else 0,)).fetchone()
            if action is None:
                return None
            snapshots = json.loads(action["after_json"] if redo else action["before_json"])
            for identifier, snapshot in snapshots.items():
                current = db.execute("SELECT rowid,revision FROM entries WHERE id=?", (identifier,)).fetchone()
                if current:
                    db.execute("DELETE FROM search WHERE docid=?", (current[0],))
                if snapshot is None:
                    db.execute("DELETE FROM entries WHERE id=?", (identifier,))
                    continue
                snapshot["revision"] = current[1] + 1 if current else snapshot["revision"] + 1
                columns = list(snapshot)
                db.execute(f"INSERT OR REPLACE INTO entries({','.join(columns)}) VALUES({','.join('?' for _ in columns)})", list(snapshot.values()))
                self._index(db, identifier)
            db.execute("UPDATE changes SET undone=? WHERE id=?", (0 if redo else 1, action["id"]))
            return next(identifier for identifier, snapshot in snapshots.items() if snapshot is not None)

    def _attach_review_metadata(self, target):
        with self.connect() as db:
            rows = db.execute("SELECT id,priority,flags FROM entries WHERE state<>'excluded'").fetchall()
        database = sqlite3.connect(target)
        try:
            columns = {row[1] for row in database.execute("PRAGMA table_info(entries)")}
            if "priority" not in columns:
                database.execute("ALTER TABLE entries ADD COLUMN priority INTEGER NOT NULL DEFAULT 5")
            if "review_flags" not in columns:
                database.execute("ALTER TABLE entries ADD COLUMN review_flags TEXT NOT NULL DEFAULT '[]'")
            database.executemany("UPDATE entries SET priority=?,review_flags=? WHERE uid=?",
                                 [(row["priority"], row["flags"], row["id"]) for row in rows])
            database.commit()
        finally:
            database.close()

    def export(self, directory, assets=None):
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        output = directory / "entries.corrected.jsonl"
        temporary = output.with_suffix(".jsonl.tmp")
        with self.connect() as db:
            groups = dict(db.execute("SELECT group_key,COUNT(*) FROM entries WHERE state<>'excluded' GROUP BY group_key"))
            used, numbers = set(), Counter()
            with temporary.open("w", encoding="utf-8") as stream:
                for row in db.execute("SELECT * FROM entries WHERE state<>'excluded' ORDER BY ordinal"):
                    record = json.loads(row["record"])
                    key = row["group_key"]
                    number = record.get("homonym", 0)
                    if (key, number) in used:
                        number = max(numbers[key] + 1, 1)
                    numbers[key] = max(numbers[key], number)
                    used.add((key, number))
                    record["homonym"] = number
                    record["review_status"] = row["state"]
                    if row["state"] == "reviewed":
                        record["review_flags"] = []
                    stream.write(json.dumps(record, ensure_ascii=False) + "\n")
            temporary.replace(output)
        target = Path(assets) / "dictionary.sqlite" if assets else directory / "dictionary.sqlite"
        metadata = build_database(output, target, "Hoàng Phê 2003 · bản hiệu đính cục bộ", "hoang-phe-2003")
        self._attach_review_metadata(target)
        notes_file = self.database.parent / "reference_notes.json"
        if notes_file.exists():
            from apply_reference_notes import apply_notes, refresh_manifest
            payload = json.loads(notes_file.read_text(encoding="utf-8"))
            database = sqlite3.connect(target)
            try:
                summary = apply_notes(database, payload.get("notes", []))
                database.commit()
            finally:
                database.close()
            metadata["notes"] = summary
        from apply_reference_notes import refresh_manifest
        metadata["sha256"] = refresh_manifest(target)
        result = dict(jsonl=str(output), database=str(target), entries=metadata["entries"], sha256=metadata["sha256"])
        if "notes" in metadata:
            result["notes"] = metadata["notes"]
        return result
