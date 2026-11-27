#!/usr/bin/env python3
"""Extract draft entries from hOCR, with bold evidence from the original PDF.

No spellchecker rewrites text. Removed lines and uncertain boundaries are audited.
"""
import argparse
import csv
from collections import Counter
from dataclasses import dataclass, replace
import json
from pathlib import Path
import re
from statistics import median
import unicodedata

from hocr_reader import read_pages
from import_ocr import folded, normalized
from page_ink import Scan

MARKER = re.compile(r"^(?:d|đ|đg|dg|đp|đạ|đẹ|đợ|ởg|đq|đự|t|p|k|tr|c|cv|cn|x)[.,;:]$", re.I)
ROMAN = re.compile(r"^(?:[IVX]{1,4}|[IlH]{1,3}|JI|Ht|HE)[.,;:]?$")


def clean_headword(text):
    text = unicodedata.normalize("NFC", text).strip()
    text = re.sub(r"^[“\"‘]+|[”\"’]+$", "", text)
    return re.sub(r"[,;:_]+$", "", text).strip()


def marker_index(tokens):
    for i, token in enumerate(tokens[1:10], 1):
        if MARKER.fullmatch(token.text):
            return i - 1 if i > 1 and (ROMAN.fullmatch(tokens[i - 1].text) or tokens[i - 1].text.isdigit()) else i
    return None


def plausible(tokens):
    if not tokens or len(tokens) > 12:
        return False
    text = clean_headword(" ".join(t.text for t in tokens))
    if not text or not any(c.isalpha() for c in text) or len(text) > 110:
        return False
    if re.search(r"[.!?]", text) and not re.fullmatch(r"[A-Z.\-]+", text):
        return False
    return not ROMAN.fullmatch(tokens[0].text) and not tokens[0].text[0].isdigit()


def columns(page, removed):
    width, height = page.box[2:]
    lines = []
    typical = median(l.box[3] - l.box[1] for l in page.lines) if page.lines else 35
    for line in page.lines:
        reason = None
        if line.box[1] < height * .035:
            reason = "running_header"
        elif (line.box[3] - line.box[1] > typical * 1.65 and len(line.tokens) <= 2
              and all(len(t.text.strip()) <= 2 for t in line.tokens)):
            reason = "section_letter"
        elif line.box[0] > width * .90 and len(line.tokens) <= 3:
            reason = "outer_margin_graphic"
        if reason:
            removed.append(dict(page=page.number, reason=reason, bbox=line.box, text=line.text))
        else:
            tokens = []
            for token in line.tokens:
                if token.box[0] > width * .90 and token.box[3] - token.box[1] > typical * 2 and token.confidence < 70:
                    removed.append(dict(page=page.number, reason="inline_margin_graphic", bbox=token.box, text=token.text))
                else:
                    tokens.append(token)
            if tokens:
                lines.append(replace(line, tokens=tokens))
    starts = [l.box[0] for l in lines if width * .35 < l.box[0] < width * .80]
    anchor = median(starts) if starts else width * .52
    groups = [[], []]
    for line in lines:
        parts = [[], []]
        for token in line.tokens:
            parts[int(token.box[0] >= anchor - typical * .4)].append(token)
        for col, tokens in enumerate(parts):
            if tokens:
                box = (min(t.box[0] for t in tokens), min(t.box[1] for t in tokens),
                       max(t.box[2] for t in tokens), max(t.box[3] for t in tokens))
                groups[col].append(replace(line, tokens=tokens, box=box, identifier=line.identifier + f":{col}"))
    result = []
    for col, group in enumerate(groups):
        ordered = sorted(group, key=lambda l: (median((t.box[1] + t.box[3]) / 2 for t in l.tokens), l.box[0]))
        kept = []
        for i, line in enumerate(ordered):
            head = clean_headword(re.sub(r"\s+\d+$", "", line.text))
            repeat_below = any(normalized(clean_headword(" ".join(t.text for t in later.tokens[:len(head.split())]))) == normalized(head)
                               for later in ordered[i + 1:i + 3])
            top = line.box[1] < height * .10 and len(line.tokens) <= 9 and marker_index(line.tokens) is None
            right_aligned = col == 1 and line.box[0] > anchor + width * .14
            if top and (right_aligned or repeat_below):
                removed.append(dict(page=page.number, reason="running_header_alignment", bbox=line.box, text=line.text))
            else:
                kept.append(line)
        result.append(kept)
    return result


def calibrate(lines, ink):
    positive, negative = [], []
    for line in lines:
        end = marker_index(line.tokens)
        if end and plausible(line.tokens[:end]):
            value = median(ink.weight(t)[0] for t in line.tokens[:end])
            body = [ink.weight(t)[0] for t in line.tokens[end + 1:end + 7]
                    if len(t.text) >= 3 and t.text[0].isalpha()]
            if body and value - median(body) > .07:
                positive.append(value)
                negative.extend(body)
    threshold = (median(positive) + median(negative)) / 2 if len(positive) >= 3 and negative else .55
    return threshold, len(positive)


@dataclass
class Candidate:
    headword: str
    body: str
    prefix: list
    method: str
    score: float


def candidate(line, ink, threshold, chapter=""):
    tokens = line.tokens
    if not tokens or ROMAN.fullmatch(tokens[0].text) or tokens[0].text[0].isdigit():
        return None
    if chapter:
        for i in range(1, min(5, len(tokens) - 1)):
            if tokens[i].text == "Con" and tokens[i + 1].text == "chữ":
                return Candidate(chapter.lower(), " ".join(t.text for t in tokens[i:]), tokens[:i],
                                 "letter_entry_from_book_outline", .1)
    if ink.weight(tokens[0])[0] < threshold - .025:
        return None
    end = marker_index(tokens)
    method = "pos_marker"
    if not end or not plausible(tokens[:end]):
        end, method = 0, "scan_bold_boundary"
        for token in tokens[:12]:
            if MARKER.fullmatch(token.text) or ROMAN.fullmatch(token.text) or ink.weight(token)[0] < threshold - .02:
                break
            if end and (token.text.isdigit() or token.text in {"Con", "Kí", "Ki", "Tiếng", "Tên", "Số", "Từ", "Lời"}):
                break
            end += 1
        if not end or not plausible(tokens[:end]):
            return None
    prefix = tokens[:end]
    score = median(ink.weight(t)[0] for t in prefix)
    if score < threshold:
        return None
    text = clean_headword(" ".join(t.text for t in prefix))
    first_letter = next((c for c in folded(text) if c.isalpha()), "")
    if chapter and first_letter != folded(chapter):
        return None
    if method == "scan_bold_boundary":
        # A short thick glyph in ordinary body text is insufficient evidence.
        # Unmarked idioms need a clear weight margin; units/single capitals are exceptions.
        capital_unit = text[0].isupper() and len(text) <= 4
        if not capital_unit and (score - threshold < .06 or len(prefix) == 1):
            return None
    if text[0].isupper() and len(text.split()[0]) > 1 and score < threshold + .055:
        return None
    return Candidate(text, " ".join(t.text for t in tokens[end:]), prefix, method, score - threshold)


def extract(html, pdf, first=17, last=1187, progress=True):
    scan = Scan(pdf)
    chapters = [(page, title) for _, title, page in scan.document.get_toc() if len(title) == 1]
    entries, removed, orphaned, calibrations = [], [], [], []
    current = None
    for page in read_pages(html):
        if page.number < first:
            continue
        if page.number > last:
            break
        ink = scan.page(page)
        chapter = next((title for start, title in reversed(chapters) if start <= page.number), "")
        for column, lines in enumerate(columns(page, removed)):
            threshold, count = calibrate(lines, ink)
            calibrations.append(dict(page=page.number, column=column, threshold=round(threshold, 4), samples=count))
            for line in lines:
                found = candidate(line, ink, threshold, chapter)
                if current and re.search(r"L[áa]y\s*:\s*$", current["body"], re.I):
                    found = None
                trace = dict(page=page.number, column=column, line=line.identifier, bbox=line.box, text=line.text)
                if found:
                    if current is not None:
                        entries.append(current)
                    confidence = [t.confidence for t in found.prefix if t.confidence >= 0]
                    current = dict(headword=found.headword, body=found.body, page=page.number,
                                   id=f"hocr-{page.number}-{line.identifier}", lines=[trace],
                                   headword_confidence=round(sum(confidence) / len(confidence), 1) if confidence else None,
                                   boundary=found.method, boundary_margin=round(found.score, 4),
                                   confidences=[t.confidence for t in line.tokens if t.confidence >= 0])
                elif current is not None:
                    current["body"] += " " + line.text
                    current["lines"].append(trace)
                    current["confidences"].extend(t.confidence for t in line.tokens if t.confidence >= 0)
                else:
                    orphaned.append(trace)
        if progress and page.number % 100 == 0:
            print(f"Page {page.number}: {len(entries)} draft entries", flush=True)
    if current:
        entries.append(current)
    counts = Counter(normalized(e["headword"]) for e in entries)
    seen = Counter()
    for entry in entries:
        key = normalized(entry["headword"])
        seen[key] += 1
        entry["homonym"] = seen[key] if counts[key] > 1 else 0
        confidence = entry.pop("confidences")
        entry["text_confidence"] = round(sum(confidence) / len(confidence), 1) if confidence else None
        flags = []
        if entry["headword_confidence"] is None or entry["headword_confidence"] < 80:
            flags.append("low_headword_confidence")
        if entry["text_confidence"] is None or entry["text_confidence"] < 82:
            flags.append("low_text_confidence")
        if entry["boundary_margin"] < .025:
            flags.append("weak_boundary")
        if len(entry["headword"].split()) > 8 or len(entry["headword"]) > 65:
            flags.append("long_headword")
        if len(entry["lines"]) > 28 or len(entry["body"]) > 2500:
            flags.append("long_entry_check_for_missing_boundaries")
        if not entry["body"].strip():
            flags.append("missing_body")
            entry["original_body"] = ""
            entry["body"] = f"[Bản OCR chưa có phần giải nghĩa. Cần đối chiếu trang PDF {entry['page']}.]"
        if any(c in entry["headword"] for c in "@#$=\\<>|"):
            flags.append("headword_noise")
        if counts[key] > 1:
            flags.append("homonym_or_ocr_collision")
        entry["review_flags"] = flags
        cross_reference = re.match(r"^(?:(?:d|đg|t)\.\s*)?(?:x[.,]|Như\s)", entry["body"], re.I)
        entry["eligible"] = not flags and not cross_reference
        entry["body"] = entry["body"].strip()
        entry["source"] = "Hoàng Phê (chủ biên), 2003 · OCR nháp, chưa hiệu đính"
    scan.document.close()
    return entries, removed, orphaned, calibrations


def write_jsonl(path, records):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as output:
        for record in records:
            output.write(json.dumps(record, ensure_ascii=False) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("html")
    parser.add_argument("--pdf", required=True)
    parser.add_argument("--output", type=Path, default=Path("data/processed/entries.jsonl"))
    parser.add_argument("--reports", type=Path, default=Path("data/reports"))
    parser.add_argument("--first-page", type=int, default=17)
    parser.add_argument("--last-page", type=int, default=1187)
    args = parser.parse_args()
    entries, removed, orphaned, calibration = extract(args.html, args.pdf, args.first_page, args.last_page)
    write_jsonl(args.output, entries)
    write_jsonl(args.reports / "removed-lines.jsonl", removed)
    write_jsonl(args.reports / "orphans.jsonl", orphaned)
    write_jsonl(args.reports / "review.jsonl", [e for e in entries if e["review_flags"]])
    write_jsonl(args.reports / "calibration.jsonl", calibration)
    with (args.reports / "review.csv").open("w", encoding="utf-8-sig", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(["id", "page", "headword", "flags", "headword_confidence", "body_preview"])
        for entry in entries:
            if entry["review_flags"]:
                writer.writerow([entry["id"], entry["page"], entry["headword"], "; ".join(entry["review_flags"]),
                                 entry["headword_confidence"], entry["body"][:500]])
    summary = dict(pages=[args.first_page, args.last_page], entries=len(entries),
                   headwords=len({normalized(e["headword"]) for e in entries}),
                   eligible=sum(bool(e["eligible"]) for e in entries),
                   review_entries=sum(bool(e["review_flags"]) for e in entries),
                   removed_lines=len(removed), orphans=len(orphaned),
                   review_reasons=dict(Counter(flag for e in entries for flag in e["review_flags"])))
    (args.reports / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
