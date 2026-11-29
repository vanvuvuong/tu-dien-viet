#!/usr/bin/env python3
"""Build an Android-6-compatible SQLite dictionary from normalized JSON/JSONL."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import tempfile
import unicodedata

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = """
PRAGMA page_size=4096;
PRAGMA user_version=1;
CREATE TABLE entries (
    id INTEGER PRIMARY KEY,
    uid TEXT NOT NULL UNIQUE,
    headword TEXT NOT NULL,
    normalized TEXT NOT NULL,
    search_key TEXT NOT NULL,
    body TEXT NOT NULL,
    page INTEGER,
    source TEXT NOT NULL,
    homonym INTEGER NOT NULL DEFAULT 0,
    eligible INTEGER NOT NULL DEFAULT 1,
    priority INTEGER NOT NULL DEFAULT 5,
    review_flags TEXT NOT NULL DEFAULT '[]',
    UNIQUE(normalized, homonym)
);
CREATE INDEX entries_search ON entries(search_key);
CREATE INDEX entries_headword ON entries(normalized);
CREATE VIRTUAL TABLE entries_fts USING fts4(search_key, body_key, tokenize=unicode61);
"""


def normalized(value):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", value).strip()).lower()


def folded(value):
    return "".join(c for c in unicodedata.normalize("NFD", normalized(value))
                   if not unicodedata.category(c).startswith("M")).replace("đ", "d")


CRITICAL = {"missing_body", "headword_noise", "long_headword", "long_entry_check_for_missing_boundaries"}


def review_priority(flags):
    flags = set(flags)
    if flags & CRITICAL:
        return 0
    if "low_headword_confidence" in flags:
        return 1
    if flags - {"homonym_or_ocr_collision"}:
        return 2
    return 4 if flags else 5


def read_entries(path):
    text = Path(path).read_text(encoding="utf-8-sig")
    if Path(path).suffix.lower() == ".json":
        data = json.loads(text)
        if isinstance(data, dict):
            data = data.get("entries")
        if not isinstance(data, list):
            raise ValueError("JSON must be an array or an object containing an 'entries' array")
        return data
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def validate(records, dataset_id, name):
    result, seen_ids, seen_words = [], set(), set()
    for index, entry in enumerate(records, 1):
        if not isinstance(entry, dict):
            raise ValueError(f"Entry {index}: expected an object")
        for field in ("headword", "body"):
            if not isinstance(entry.get(field), str) or not entry[field].strip():
                raise ValueError(f"Entry {index}: '{field}' must be a nonempty string")
        headword = re.sub(r"\s+", " ", unicodedata.normalize("NFC", entry["headword"]).strip())
        body = unicodedata.normalize("NFC", entry["body"]).strip()
        homonym = entry.get("homonym", 0)
        page = entry.get("page")
        eligible = entry.get("eligible", True)
        source = entry.get("source", name)
        flags = entry.get("review_flags", [])
        priority = entry.get("priority")
        if type(homonym) is not int or homonym < 0:
            raise ValueError(f"Entry {index}: homonym must be a nonnegative integer")
        if page is not None and (type(page) is not int or page < 1):
            raise ValueError(f"Entry {index}: page must be a 1-based PDF page number")
        if type(eligible) is not bool or not isinstance(source, str):
            raise ValueError(f"Entry {index}: invalid eligible/source field")
        if not isinstance(flags, list) or not all(isinstance(flag, str) for flag in flags):
            raise ValueError(f"Entry {index}: review_flags must be a list of strings")
        if priority is None:
            priority = review_priority(flags)
        if type(priority) is not int or not 0 <= priority <= 5:
            raise ValueError(f"Entry {index}: priority must be an integer from 0 to 5")
        key = normalized(headword)
        uid = entry.get("id", hashlib.sha256(f"{dataset_id}\0{key}\0{homonym}".encode()).hexdigest()[:32])
        if not isinstance(uid, str) or not uid.strip():
            raise ValueError(f"Entry {index}: id must be a nonempty string")
        if uid in seen_ids or (key, homonym) in seen_words:
            raise ValueError(f"Entry {index}: duplicate '{headword}'; use distinct homonym numbers")
        seen_ids.add(uid)
        seen_words.add((key, homonym))
        result.append((uid, headword, key, folded(headword), body, page, source, homonym, int(eligible),
                       priority, json.dumps(flags, ensure_ascii=False)))
    if not result:
        raise ValueError("Dictionary must contain at least one entry")
    return sorted(result, key=lambda row: (row[2], row[7], row[0]))


def build_database(input_path, output_path, name="Từ điển tiếng Việt", dataset_id="hoang-phe-2003", sample=False, license_name="LicenseRef-Private-UserData"):
    records = validate(read_entries(input_path), dataset_id, name)
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=output.parent, suffix=".sqlite", delete=False) as stream:
        temporary = Path(stream.name)
    try:
        with sqlite3.connect(temporary) as db:
            db.executescript(SCHEMA)
            db.executemany("INSERT INTO entries(uid,headword,normalized,search_key,body,page,source,homonym,eligible,priority,review_flags) "
                           "VALUES(?,?,?,?,?,?,?,?,?,?,?)", records)
            db.executemany("INSERT INTO entries_fts(docid,search_key,body_key) VALUES(?,?,?)",
                           [(i, row[3], folded(row[4])) for i, row in enumerate(records, 1)])
            db.commit()
            assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        # Close SQLite before publishing the file, including on platforms with strict locks.
        db.close()
        with temporary.open("rb") as stream:
            checksum = hashlib.file_digest(stream, "sha256").hexdigest()
        metadata = dict(schema_version=1, dataset_id=dataset_id, name=name, sample=sample, license=license_name,
                        entries=len(records), headwords=len({r[2] for r in records}),
                        eligible_headwords=len({r[2] for r in records if r[8]}), sha256=checksum)
        manifest = output.with_suffix(".json")
        manifest_temp = manifest.with_suffix(".json.tmp")
        manifest_temp.write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary.replace(output)
        manifest_temp.replace(manifest)
        return metadata
    finally:
        temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="Normalized JSONL or JSON (not raw OCR engine output)")
    parser.add_argument("--output", type=Path, default=ROOT / "app/src/main/assets/dictionary.sqlite")
    parser.add_argument("--name", default="Từ điển tiếng Việt")
    parser.add_argument("--dataset-id", default="hoang-phe-2003")
    parser.add_argument("--sample", action="store_true", help="Show the sample-data label in the app")
    parser.add_argument("--license", default="LicenseRef-Private-UserData", help="License of the input data, not the application code")
    args = parser.parse_args()
    try:
        metadata = build_database(args.input, args.output, args.name, args.dataset_id, args.sample, args.license)
    except (ValueError, OSError, sqlite3.Error) as error:
        parser.exit(1, f"Import failed: {error}\n")
    print(json.dumps(metadata, ensure_ascii=False, indent=2))
    print(f"Database: {args.output}")


if __name__ == "__main__":
    main()
