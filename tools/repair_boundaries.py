#!/usr/bin/env python3
"""Apply scan-verified entry boundaries to the workbench, with backup and undo."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3

from review_store import ReviewStore

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corrections", type=Path, help="Private JSON list of scan-verified boundaries")
    parser.add_argument("--input", type=Path, default=ROOT / "data/processed/entries.jsonl")
    parser.add_argument("--workdb", type=Path, default=ROOT / "data/review/workbench.sqlite")
    parser.add_argument("--assets", type=Path, help="Also export corrected JSONL/SQLite and update these app assets")
    args = parser.parse_args()
    fixes = json.loads(args.corrections.read_text(encoding="utf-8"))
    if not isinstance(fixes, list) or not fixes:
        parser.error("Correction file must be a nonempty JSON list")
    store = ReviewStore(args.input, args.workdb)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    backup = args.workdb.with_name(args.workdb.stem + ".before-boundaries-" + stamp + ".sqlite")
    with store.connect() as db, sqlite3.connect(backup) as target:
        db.backup(target)
    restored, renamed = [], []
    for fix in fixes:
        with store.connect() as db:
            row = store._row(db, fix["id"])
            record = json.loads(row["record"])
        if "splits" in fix:
            restored.extend(store.restore_boundaries(fix["id"], row["revision"], fix["splits"]))
        elif "headword" in fix:
            if record["headword"] == fix["headword"]:
                continue
            if record["headword"] != fix["expected_headword"]:
                raise ValueError("Headword no longer matches the scan-verified correction")
            store.save([dict(id=fix["id"], revision=row["revision"], headword=fix["headword"],
                             body=record["body"], homonym=record.get("homonym", 0),
                             eligible=record.get("eligible", False), note=fix["note"])])
            renamed.append(fix["headword"])
        else:
            raise ValueError("Each correction needs splits or a headword")
    result = dict(backup=str(backup), restored=restored, renamed=renamed, stats=store.stats())
    if args.assets:
        result["export"] = store.export(args.workdb.parent / "export", args.assets)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
