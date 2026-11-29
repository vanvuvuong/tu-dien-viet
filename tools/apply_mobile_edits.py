#!/usr/bin/env python3
"""Apply a phone Admin export to source JSONL and rebuild dictionary assets."""
import argparse
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import shutil
import sqlite3
import sys
import tempfile
import unicodedata
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent / "importer"))
from import_ocr import build_database, read_entries, validate
from apply_reference_notes import apply_notes, refresh_manifest

FIELDS = ("headword", "body", "page", "source", "homonym", "eligible", "admin_note", "admin_reviewed")


def view(record):
    if record is None:
        return None
    return dict(id=record["id"], headword=re.sub(r"\s+", " ", unicodedata.normalize("NFC", record["headword"]).strip()),
                body=unicodedata.normalize("NFC", record["body"]).strip(), page=record.get("page"),
                source=record.get("source", "").strip(), homonym=record.get("homonym", 0),
                eligible=record.get("eligible", True), admin_note=record.get("admin_note", "").strip(),
                admin_reviewed=record.get("admin_reviewed", False))


def validate_patch(patch):
    if not isinstance(patch, dict) or patch.get("format") != "tu-dien-viet-corrections" or patch.get("schema_version") != 1:
        raise ValueError("Not a Từ điển Việt Admin corrections file")
    workspace = patch.get("workspace_id")
    if not isinstance(workspace, str) or str(uuid.UUID(workspace)) != workspace:
        raise ValueError("Invalid workspace ID")
    if type(patch.get("revision")) is not int or patch["revision"] < 0:
        raise ValueError("Invalid export revision")
    base = patch.get("base")
    if not isinstance(base, dict) or not isinstance(base.get("dataset_id"), str) or not base["dataset_id"]:
        raise ValueError("Missing base dataset")
    if not re.fullmatch(r"[0-9a-f]{64}", base.get("sha256", "")):
        raise ValueError("Invalid base dictionary checksum")
    if not isinstance(patch.get("changes"), list) or len(patch["changes"]) > 250_000:
        raise ValueError("Invalid changes list")
    changes = {}
    for item in patch["changes"]:
        if not isinstance(item, dict) or not {"id", "before", "after"} <= item.keys():
            raise ValueError("Incomplete before/after record")
        identifier = item["id"]
        if not isinstance(identifier, str) or not identifier.strip() or len(identifier) > 300 or identifier in changes:
            raise ValueError("Invalid or repeated entry ID")
        for name in ("before", "after"):
            record = item[name]
            if record is None:
                continue
            if not isinstance(record, dict) or record.get("id") != identifier:
                raise ValueError(f"Mismatched {name} ID: {identifier}")
            for field, limit in (("headword", 300), ("body", 500_000), ("source", 20_000), ("admin_note", 20_000)):
                value = record.get(field)
                if not isinstance(value, str) or len(value) > limit or (field in {"headword", "body"} and not value.strip()):
                    raise ValueError(f"Invalid {field}: {identifier}")
            if type(record.get("homonym")) is not int or record["homonym"] < 0:
                raise ValueError(f"Invalid homonym: {identifier}")
            if record.get("page") is not None and (type(record["page"]) is not int or record["page"] < 1):
                raise ValueError(f"Invalid page: {identifier}")
            if type(record.get("eligible")) is not bool or type(record.get("admin_reviewed")) is not bool:
                raise ValueError(f"Invalid entry flags: {identifier}")
        if item["before"] is None and item["after"] is None:
            raise ValueError("Both entry versions are null")
        changes[identifier] = {"before": view(item["before"]), "after": view(item["after"])}
    return changes


def apply_mobile_edits(records, patch, previous=None):
    """Three-way merge cumulative exports; preserve unrelated fields and OCR traces."""
    changes = validate_patch(patch)
    old = validate_patch(previous) if previous else {}
    if previous:
        if patch["workspace_id"] != previous["workspace_id"] or patch["base"] != previous["base"]:
            raise ValueError("Workspace/base changed between exports")
        if patch["revision"] < previous["revision"]:
            raise ValueError("This export is older than the last applied phone export")
        if patch["revision"] == previous["revision"] and changes != old:
            raise ValueError("Two different exports have the same revision")
        for identifier in changes.keys() & old.keys():
            if changes[identifier]["before"] != old[identifier]["before"]:
                raise ValueError(f"Original entry changed between exports: {identifier}")
    result = deepcopy(records)
    indexed = {record["id"]: record for record in result}
    if len(indexed) != len(result):
        raise ValueError("Source contains duplicate entry IDs")
    conflicts, deleted = [], set()
    added = updated = removed = 0
    for identifier in sorted(changes.keys() | old.keys()):
        latest, earlier = changes.get(identifier), old.get(identifier)
        before = earlier["after"] if earlier else latest["before"]
        after = latest["after"] if latest else earlier["before"]
        current = indexed.get(identifier)
        actual = view(current)
        if actual == after:
            continue
        name = (after or before or {}).get("headword", identifier)
        if after is None:
            if actual == before:
                if current is not None:
                    deleted.add(identifier); removed += 1
            else:
                conflicts.append(f"{name}: deletion conflicts with newer edits")
        elif before is None:
            if current is None:
                restored = (previous or {}).get("_source_originals", {}).get(identifier)
                record = dict(deepcopy(restored) if restored else {}, **after)
                if not restored:
                    record.pop("priority", None)
                    record.update(review_status="reviewed" if after["admin_reviewed"] else "unreviewed",
                                  review_flags=[] if after["admin_reviewed"] else ["mobile_added_check_text"])
                result.append(record); indexed[identifier] = record; added += 1
            else:
                conflicts.append(f"{name}: the new ID already exists")
        elif current is None:
            conflicts.append(f"{name}: the entry was removed outside this phone workspace")
        else:
            changed_fields = [field for field in FIELDS if before[field] != after[field]]
            bad = [field for field in changed_fields if actual[field] != before[field] and actual[field] != after[field]]
            if bad:
                conflicts.append(f"{name}: conflicting {', '.join(bad)}")
                continue
            did_update = False
            for field in changed_fields:
                if actual[field] != after[field]:
                    current[field] = after[field]; did_update = True
            if "admin_reviewed" in changed_fields:
                current["review_status"] = "reviewed" if after["admin_reviewed"] else "unreviewed"
                if after["admin_reviewed"]:
                    current["review_flags"] = []
                    current.pop("priority", None)
            if did_update:
                updated += 1
    if conflicts:
        raise ValueError("Phone corrections conflict with source; no output was written:\n" + "\n".join(conflicts))
    result = [record for record in result if record["id"] not in deleted]
    base = patch["base"]
    validate(result, base["dataset_id"], base.get("name", "Từ điển Việt"))
    return result, dict(added=added, updated=updated, removed=removed, entries=len(result))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corrections", type=Path)
    parser.add_argument("--input", type=Path)
    parser.add_argument("--output", type=Path, default=ROOT / "data/mobile/entries.corrected.jsonl")
    parser.add_argument("--state-dir", type=Path, default=ROOT / "data/mobile/workspaces")
    parser.add_argument("--assets", type=Path, default=ROOT / "app/src/main/assets")
    args = parser.parse_args()
    try:
        if args.corrections.stat().st_size > 64 * 1024 * 1024:
            raise ValueError("Correction file exceeds 64 MiB")
        patch = json.loads(args.corrections.read_text(encoding="utf-8-sig"))
        validate_patch(patch)
        candidates = [args.output, ROOT / "data/review/export/entries.corrected.jsonl", ROOT / "data/processed/entries.jsonl"]
        source = args.input or next((path for path in candidates if path.is_file()), None)
        if source is None:
            raise ValueError("Specify --input with the dictionary JSONL used for this Admin build")
        state = args.state_dir / (patch["workspace_id"] + ".json")
        previous = json.loads(state.read_text(encoding="utf-8")) if state.exists() else None
        source_records = read_entries(source)
        records, report = apply_mobile_edits(source_records, patch, previous)
        originals = deepcopy((previous or {}).get("_source_originals", {}))
        touched = {change["id"] for change in patch["changes"]}
        source_by_id = {record["id"]: record for record in source_records}
        for identifier in touched:
            if identifier not in originals:
                originals[identifier] = source_by_id.get(identifier)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.state_dir.mkdir(parents=True, exist_ok=True)
        backup_dir = args.output.parent / "backups"
        backup_dir.mkdir(exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        backup = backup_dir / (stamp + ".jsonl")
        shutil.copyfile(source, backup)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=args.output.parent, suffix=".jsonl", delete=False) as stream:
            temporary = Path(stream.name)
            for record in records:
                stream.write(json.dumps(record, ensure_ascii=False) + "\n")
        try:
            base = patch["base"]
            database = args.assets / "dictionary.sqlite"
            metadata = build_database(temporary, database,
                base.get("name", "Từ điển Việt") + " · hiệu đính trên điện thoại", base["dataset_id"],
                license_name=base.get("license", "LicenseRef-Private-UserData"))
            notes = ROOT / "data/review/reference_notes.json"
            if notes.exists():
                payload = json.loads(notes.read_text(encoding="utf-8"))
                connection = sqlite3.connect(database)
                try:
                    apply_notes(connection, payload.get("notes", []))
                    connection.commit()
                finally:
                    connection.close()
            metadata["sha256"] = refresh_manifest(database)
            temporary.replace(args.output)
            state_temp = state.with_suffix(".json.tmp")
            state_temp.write_text(json.dumps(dict(patch, _source_originals=originals), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            state_temp.replace(state)
        finally:
            temporary.unlink(missing_ok=True)
        report.update(output=str(args.output), backup=str(backup), workspace_state=str(state),
                      database=str(args.assets / "dictionary.sqlite"), sha256=metadata["sha256"])
        print(json.dumps(report, ensure_ascii=False, indent=2))
    except (ValueError, KeyError, OSError) as error:
        parser.exit(1, str(error) + "\n")


if __name__ == "__main__":
    main()
