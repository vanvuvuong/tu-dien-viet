#!/usr/bin/env python3
"""Attach generated reference-review notes to the bundled dictionary database."""
import argparse
import hashlib
import json
import sqlite3
from pathlib import Path


def database_sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def refresh_manifest(database_path):
    database_path = Path(database_path)
    manifest = database_path.with_suffix(".json")
    if not manifest.exists():
        return None
    checksum = database_sha256(database_path)
    metadata = json.loads(manifest.read_text(encoding="utf-8"))
    metadata["sha256"] = checksum
    temporary = manifest.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(manifest)
    return checksum


def apply_notes(database, notes):
    columns = {row[1] for row in database.execute("PRAGMA table_info(entries)")}
    if "admin_note" not in columns:
        database.execute("ALTER TABLE entries ADD COLUMN admin_note TEXT NOT NULL DEFAULT ''")
    if "admin_reviewed" not in columns:
        database.execute("ALTER TABLE entries ADD COLUMN admin_reviewed INTEGER NOT NULL DEFAULT 0")
    updated = skipped = 0
    missing = []
    for item in notes:
        uid, headword, note = item.get("id"), item.get("headword"), item.get("note")
        if not uid or not headword or not note:
            skipped += 1
            continue
        row = database.execute("SELECT headword FROM entries WHERE uid=?", (uid,)).fetchone()
        if row is None:
            missing.append(uid)
            continue
        if row[0] != headword:
            skipped += 1
            continue
        cursor = database.execute(
            "UPDATE entries SET admin_note=? WHERE uid=? AND admin_reviewed=0 "
            "AND TRIM(COALESCE(admin_note,''))=''", (note, uid))
        updated += cursor.rowcount
        skipped += 0 if cursor.rowcount else 1
    return dict(total=len(notes), updated=updated, skipped=skipped, missing=missing)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=Path("app/src/main/assets/dictionary.sqlite"))
    parser.add_argument("--notes", type=Path, default=Path("data/review/reference_notes.json"))
    args = parser.parse_args()

    payload = json.loads(args.notes.read_text(encoding="utf-8"))
    database = sqlite3.connect(args.database)
    try:
        result = apply_notes(database, payload.get("notes", []))
        database.commit()
        print(f"notes {result['total']} updated {result['updated']} "
              f"skipped {result['skipped']} missing {len(result['missing'])}")
        if result["missing"]:
            print("missing:", ", ".join(result["missing"][:20]))
    finally:
        database.close()
    checksum = refresh_manifest(args.database)
    if checksum:
        print(f"database sha256 {checksum}")


if __name__ == "__main__":
    main()
