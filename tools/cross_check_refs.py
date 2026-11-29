#!/usr/bin/env python3
"""Cross-check OCR headwords against the vntk and minhqnd references."""
import argparse
import collections
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import unicodedata

try:
    from rapidfuzz import process
    from rapidfuzz.distance import Levenshtein
except ImportError:
    sys.exit("Cần rapidfuzz: python3 -m pip install --target .tooling/python -r tools/requirements-crosscheck.txt")

ROOT = Path(__file__).resolve().parents[1]
REFS = Path(os.environ.get("TU_DIEN_VIET_REFS", str(Path.home() / "tu-dien-viet-refs")))
sys.path.insert(0, str(ROOT / "tools"))
from review_store import ReviewStore

TONES = {"\u0300", "\u0301", "\u0303", "\u0309", "\u0323"}
POS = {"d", "dg", "dgt", "t", "x", "cv", "dt", "tt", "p", "c", "k", "v", "l", "dtu", "dta",
       "đg", "đt", "đ", "đại"}
FLAG_LABELS = {
    "low_headword_confidence": "đầu mục không chắc",
    "low_text_confidence": "phần nghĩa không chắc",
    "weak_boundary": "ranh giới yếu",
    "missing_body": "thiếu phần nghĩa",
    "long_headword": "đầu mục dài",
    "long_entry_check_for_missing_boundaries": "mục dài, kiểm tra ranh giới",
    "headword_noise": "đầu mục nhiễu",
    "homonym_or_ocr_collision": "trùng/đồng âm OCR",
}
HIGH_FLAGS = {"low_headword_confidence", "weak_boundary", "missing_body", "long_headword",
              "long_entry_check_for_missing_boundaries", "headword_noise", "homonym_or_ocr_collision"}


def canon(value):
    value = unicodedata.normalize("NFD", value.strip().lower())
    tones, base = [], []
    for char in value:
        (tones if char in TONES else base).append(char)
    return unicodedata.normalize("NFC", "".join(base).replace("đ", "d")) + "|" + "".join(sorted(tones))


def fold_key(value):
    value = unicodedata.normalize("NFD", value.strip().lower())
    tones, base = [], []
    for char in value:
        (tones if char in TONES else base).append(char)
    return unicodedata.normalize("NFC", "".join(base).replace("đ", "d")) + "|" + "".join(sorted(tones))


def folded_tokens(value):
    value = unicodedata.normalize("NFD", value.lower())
    value = "".join(char for char in value if not unicodedata.category(char).startswith("M")).replace("đ", "d")
    return re.findall(r"[a-z0-9]+", value)


def case_kind(value):
    letters = "".join(char for char in value if char.isalpha())
    if not letters:
        return "other"
    if letters.isupper():
        return "upper"
    if letters[0].isupper() and letters[1:].islower():
        return "title"
    if letters.islower():
        return "lower"
    return "mixed"


def body_hit(body, spelling):
    match = re.search(r"(?<!\w)" + re.escape(spelling.casefold()) + r"(?!\w)", body)
    return match.start() if match else None


def choose_spelling(group, old, body, both_canons):
    best = None
    for canonical, variant in group["variants"].items():
        for spelling in variant["spellings"]:
            position = body_hit(body, spelling)
            item = (position is not None, position is not None and -position or 0, bool(variant["defs"]),
                    canonical in both_canons, case_kind(spelling) == case_kind(old), -len(spelling), spelling)
            if best is None or item > best[0]:
                best = (item, spelling, position)
    if best:
        return best[1], best[2]
    spelling = sorted(group["spellings"])[0]
    return spelling, None


def definition_score(group, body_tokens):
    best = None
    for definition in group["defs"]:
        tokens = set(folded_tokens(definition))
        if not tokens:
            continue
        item = (len(tokens & body_tokens), round(len(tokens & body_tokens) / len(tokens), 3), len(tokens), definition)
        if best is None or item[:3] > best[:3]:
            best = item
    return best


def leading_body_word(body):
    remaining = body
    for _ in range(4):
        match = re.match(r"\s*([^\s.,;:!?()\[\]{}\"'“”«»]+)\s*[.,;:]\s*", remaining)
        if not match:
            return None
        word = match.group(1)
        remaining = remaining[match.end():]
        if word.lower() in POS or len(word) < 2:
            continue
        return word
    return None


def load_references(vntk_dir, minhqnd_db):
    vntk_dir = Path(vntk_dir)
    words = set()
    for line in (vntk_dir / "data/Viet74K.txt").read_text(encoding="utf-8").splitlines():
        word = line.strip()
        if word:
            words.add(word)
    dictionary = json.loads((vntk_dir / "data/dictionary.json").read_text(encoding="utf-8"))
    words.update(dictionary)
    database = sqlite3.connect(f"file:{Path(minhqnd_db).resolve()}?mode=ro", uri=True)
    minhqnd_words = collections.defaultdict(set)
    for (word,) in database.execute("SELECT word FROM words WHERE lang_code='vi'"):
        minhqnd_words[canon(word)].add(word)
    vntk_defs = collections.defaultdict(list)
    for word, definitions in dictionary.items():
        for definition in definitions:
            if definition.get("definition"):
                vntk_defs[canon(word)].append(definition["definition"])
    minhqnd_defs = collections.defaultdict(list)
    for word, definition in database.execute(
            "SELECT w.word,d.definition FROM words w "
            "JOIN word_definitions wd ON wd.word_id=w.id "
            "JOIN definitions d ON d.id=wd.definition_id "
            "WHERE w.lang_code='vi' AND d.definition_lang='vi'"):
        minhqnd_defs[canon(word)].append(definition)
    database.close()

    groups = collections.defaultdict(lambda: dict(
        spellings=set(), defs=[], in_vntk=False, in_minhqnd=False,
        variants=collections.defaultdict(lambda: dict(spellings=set(), defs=[], in_vntk=False, in_minhqnd=False))))
    for word in words:
        group = groups[fold_key(word)]
        group["spellings"].add(word)
        group["in_vntk"] = True
        canonical = canon(word)
        variant = group["variants"][canonical]
        variant["spellings"].add(word)
        variant["in_vntk"] = True
        for definition in vntk_defs.get(canonical, []):
            group["defs"].append(definition)
            variant["defs"].append(definition)
    for canonical, spellings in minhqnd_words.items():
        for word in spellings:
            group = groups[fold_key(word)]
            group["spellings"].add(word)
            group["in_minhqnd"] = True
            variant = group["variants"][canonical]
            variant["spellings"].add(word)
            variant["in_minhqnd"] = True
            for definition in minhqnd_defs.get(canonical, []):
                group["defs"].append(definition)
                variant["defs"].append(definition)
    vntk_canons = {canon(word) for word in words}
    minhqnd_canons = set(minhqnd_words)
    buckets = collections.defaultdict(list)
    for key in groups:
        buckets[len(key)].append(key)
    return dict(groups=groups, buckets=buckets, vntk_canons=vntk_canons,
                minhqnd_canons=minhqnd_canons, both_canons=vntk_canons & minhqnd_canons,
                all_canons=vntk_canons | minhqnd_canons,
                counts=dict(vntk_words=len(words), vntk_definitions=sum(len(v) for v in vntk_defs.values()),
                            minhqnd_words=sum(len(v) for v in minhqnd_words.values()),
                            minhqnd_definitions=sum(len(v) for v in minhqnd_defs.values())))


def load_entries(workdb):
    database = sqlite3.connect(f"file:{Path(workdb).resolve()}?mode=ro", uri=True)
    records = []
    for identifier, record in database.execute(
            "SELECT id,record FROM entries WHERE state<>'excluded' ORDER BY ordinal"):
        item = json.loads(record)
        item["id"] = identifier
        records.append(item)
    database.close()
    return records


def classify(records, references):
    byword = collections.defaultdict(list)
    for record in records:
        byword[record["headword"]].append(record)
    ocr_canons = {canon(word) for word in byword}
    absent = sorted(word for word in byword if canon(word) not in references["all_canons"])
    fixes, trims, ambiguous, suggestions, weak, dups = [], [], [], [], [], []
    for word in absent:
        group_records = byword[word]
        body = " ".join(record.get("body", "") for record in group_records)
        body_cf = unicodedata.normalize("NFC", body).casefold()
        body_tokens = set(folded_tokens(body))
        flags = set().union(*(set(record.get("review_flags", [])) for record in group_records))
        ids = [record["id"] for record in group_records]
        current_key = fold_key(word)
        candidates = {}
        for distance in (1, 2):
            for length in range(max(1, len(current_key) - distance), len(current_key) + distance + 1):
                for group_key, candidate_distance, _ in process.extract(
                        current_key, references["buckets"].get(length, []),
                        scorer=Levenshtein.distance, score_cutoff=distance, limit=None):
                    candidates.setdefault(group_key, candidate_distance)
            if candidates:
                break
        scored = []
        for group_key, distance in candidates.items():
            group = references["groups"][group_key]
            evidence = definition_score(group, body_tokens)
            if not evidence:
                continue
            display, position = choose_spelling(group, word, body_cf, references["both_canons"])
            scored.append(dict(fold=group_key, dist=distance, word=display, matched=evidence[0],
                               contain=evidence[1], ntok=evidence[2], definition=evidence[3],
                               in_vntk=group["in_vntk"], in_minhqnd=group["in_minhqnd"],
                               body=position is not None, pos=position if position is not None else 10**9))
        scored.sort(key=lambda item: (-item["contain"], -item["matched"], not item["body"],
                                      -(item["in_vntk"] and item["in_minhqnd"]), item["dist"], item["pos"]))
        best = scored[0] if scored else None
        stripped = re.sub(r"\s+", " ", word).strip()
        stripped = re.sub(r"^[^\wÀ-ỹ]+|[^\wÀ-ỹ]+$", "", stripped).strip()
        trim_ok = bool(stripped and stripped != word and canon(stripped) in references["all_canons"]
                       and len(stripped) >= 2 and not any(char.isdigit() for char in stripped)
                       and re.fullmatch(r"[^\W\d_]+(?:[ -][^\W\d_]+)*", stripped, re.UNICODE))
        strong, tie, reason = False, False, ""
        if best:
            body_ok = best["body"]
            strong = ((best["contain"] >= 0.95 and best["matched"] >= 6)
                      or (best["contain"] == 1.0 and best["matched"] >= 4)
                      or (best["contain"] >= 0.85 and best["matched"] >= 8 and body_ok))
            if strong:
                rivals = [item for item in scored[1:]
                          if item["contain"] >= max(0.9, best["contain"] - 0.02)
                          and item["matched"] >= best["matched"]
                          and item["in_vntk"] and item["in_minhqnd"]]
                rivals = [item for item in rivals if not (body_ok and not item["body"])]
                if rivals:
                    strong, tie, reason = False, True, "rival"
            if strong and flags & {"long_entry_check_for_missing_boundaries", "missing_body",
                                   "long_headword", "headword_noise"}:
                strong, reason = False, "flag"
            if strong and canon(best["word"]) in ocr_canons and canon(best["word"]) != canon(word):
                strong, reason = False, "collision"
            if strong and "(" in word and best["word"].replace("(", "").replace(")", "").strip() == \
                    word.replace("(", "").replace(")", "").strip():
                strong, reason = False, "parentheses"
            if strong:
                lead = leading_body_word(body)
                if lead and canon(lead) in references["all_canons"] and canon(lead) != canon(best["word"]):
                    if Levenshtein.distance(current_key, fold_key(lead)) <= best["dist"] + 1:
                        strong, reason = False, f"leading:{lead}"
        row = dict(word=word, ids=ids, flags=sorted(flags), trim_ok=trim_ok, stripped=stripped,
                   best=best, reason=reason,
                   rivals=[{key: item[key] for key in ("word", "matched", "contain", "ntok",
                                                       "in_vntk", "in_minhqnd", "body", "pos")}
                           for item in scored[1:4]])
        if trim_ok and not strong:
            trims.append(row)
        elif strong:
            fixes.append(row)
        elif tie:
            ambiguous.append(row)
        elif best:
            suggestions.append(row)
        else:
            weak.append(row)

    fix_targets = {fold_key(row["best"]["word"]) for row in fixes}
    counts = collections.Counter(fold_key(row["best"]["word"]) for row in fixes)
    duplicates = [row for row in fixes if counts[fold_key(row["best"]["word"])] > 1]
    fixes = [row for row in fixes if counts[fold_key(row["best"]["word"])] == 1]
    trim_targets = collections.Counter(canon(row["stripped"]) for row in trims)
    kept_trims, rejected_trims = [], []
    for row in trims:
        target = canon(row["stripped"])
        collision = target in ocr_canons or target in fix_targets or trim_targets[target] > 1
        (rejected_trims if collision else kept_trims).append(row)
    for row in rejected_trims:
        row = dict(row, reason="trim_collision", trim_ok=False)
        (suggestions if row["best"] else weak).append(row)
    return dict(absent=absent, byword=byword, ocr_canons=ocr_canons, fixes=fixes,
                trims=kept_trims, rejected_trims=rejected_trims, ambiguous=ambiguous,
                suggestions=suggestions, weak=weak, dups=duplicates)


def is_high_priority(row, category):
    best = row.get("best")
    if category in {"ambiguous", "dups"}:
        return True
    if row.get("reason") == "trim_collision":
        return False
    if row.get("reason"):
        return True
    if set(row["flags"]) & HIGH_FLAGS:
        return True
    return bool(best and best["matched"] >= 4 and best["contain"] >= 0.7)


def format_note(row, category):
    best = row.get("best")
    flags = [FLAG_LABELS.get(flag, flag) for flag in row["flags"]]
    parts = []
    if category == "ambiguous" and best:
        rivals = [item["word"] for item in row["rivals"][:3]]
        parts.append(f'Cần chọn: "{best["word"]}"' + (f' hoặc {", ".join(chr(34) + item + chr(34) for item in rivals)}' if rivals else "")
                     + f' (khớp {best["matched"]}/{best["ntok"]} từ định nghĩa).')
    elif category == "dups" and best:
        parts.append(f'Có thể trùng với "{best["word"]}" (nhiều mục cùng gợi ý); kiểm tra/gộp.')
    elif row.get("reason") == "collision" and best:
        parts.append(f'Có thể trùng với mục "{best["word"]}" đã có; kiểm tra/gộp.')
    elif str(row.get("reason", "")).startswith("leading:") and best:
        lead = row["reason"].split(":", 1)[1]
        parts.append(f'Có thể đầu mục là "{best["word"]}"; phần nghĩa bắt đầu bằng "{lead}" — kiểm tra ranh giới.')
    elif row.get("reason") == "parentheses" and best:
        parts.append(f'Đầu mục có ngoặc; gợi ý "{best["word"]}" — kiểm tra cách ghi.')
    elif row.get("reason") == "flag" and best:
        parts.append(f'Chưa tự sửa do cờ OCR; gợi ý "{best["word"]}" (khớp {best["matched"]}/{best["ntok"]}).')
    elif best and best["matched"] >= 4 and best["contain"] >= 0.7:
        parts.append(f'Gợi ý: "{best["word"]}" (khớp {best["matched"]}/{best["ntok"]} từ định nghĩa).')
    if flags:
        parts.append("Cờ: " + ", ".join(flags) + ".")
    if not parts:
        parts.append("Chưa đối chiếu được; cần xem bản scan.")
    return "[Cao] " + " ".join(parts)


def build_notes(result):
    notes = []
    for category in ("ambiguous", "dups", "suggestions", "weak"):
        for row in result[category]:
            if not is_high_priority(row, category):
                continue
            note = format_note(row, category)
            for identifier in row["ids"]:
                notes.append(dict(id=identifier, headword=row["word"], note=note,
                                  category=category, flags=row["flags"]))
    return notes


def serializable(result):
    keys = ("word", "ids", "flags", "trim_ok", "stripped", "best", "reason", "rivals")
    output = {}
    for category in ("fixes", "trims", "rejected_trims", "ambiguous", "suggestions", "weak", "dups"):
        output[category] = [{key: row.get(key) for key in keys} for row in result[category]]
    output["absent"] = result["absent"]
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workdb", default=str(ROOT / "data/review/workbench.sqlite"))
    parser.add_argument("--source", default=str(ROOT / "data/processed/entries.jsonl"))
    parser.add_argument("--vntk-dir", default=str(REFS / "vntk-dictionary"))
    parser.add_argument("--minhqnd-db", default=str(REFS / "dictionary.db"))
    parser.add_argument("--report", default=str(ROOT / "data/reports/reference_check.json"))
    parser.add_argument("--notes", default=str(ROOT / "data/review/reference_notes.json"))
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    references = load_references(args.vntk_dir, args.minhqnd_db)
    records = load_entries(args.workdb)
    result = classify(records, references)
    notes = build_notes(result)
    report = dict(generated_at=datetime.now(timezone.utc).isoformat(),
                  references=references["counts"],
                  counts={key: len(result[key]) for key in
                          ("absent", "fixes", "trims", "rejected_trims", "ambiguous",
                           "suggestions", "weak", "dups")},
                  notes=len(notes), data=serializable(result))
    report_path = Path(args.report)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    notes_path = Path(args.notes)
    notes_path.parent.mkdir(parents=True, exist_ok=True)
    notes_path.write_text(json.dumps(dict(generated_at=report["generated_at"], notes=notes),
                                     ensure_ascii=False, indent=1), encoding="utf-8")
    print("absent", len(result["absent"]), "fix", len(result["fixes"]), "trim", len(result["trims"]),
          "ambig", len(result["ambiguous"]), "suggest", len(result["suggestions"]),
          "weak", len(result["weak"]), "dups", len(result["dups"]), "notes", len(notes))
    print("rejected trims", len(result["rejected_trims"]))
    if not args.apply:
        return
    changes = [dict(old=row["word"], headword=row["best"]["word"], source="vntk+minhqnd",
                    reason="definition_overlap") for row in result["fixes"]]
    changes += [dict(old=row["word"], headword=row["stripped"], source="vntk+minhqnd",
                     reason="strip_ocr_noise") for row in result["trims"]]
    store = ReviewStore(args.source, args.workdb)
    applied = store.apply_headword_fixes(changes)
    print("applied", applied["updated"], "skipped", len(applied["skipped"]))


if __name__ == "__main__":
    main()
