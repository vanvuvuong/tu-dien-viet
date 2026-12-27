#!/usr/bin/env python3
"""Build the optional local Vietnamese syllable lexicon for spelling review.

The committed cspell dictionary is the baseline. This script supplements it
with syllables from the two reference dictionaries and high-confidence OCR
headwords. The generated file is local review data, not part of the app.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sqlite3

from spelling import BASE_DICTIONARY, DEFAULT_LEXICON, read_word_list, normalized_word

ROOT = Path(__file__).resolve().parents[1]
REFS = Path(os.environ.get("TU_DIEN_VIET_REFS", Path.home() / "tu-dien-viet-refs"))


def syllables(value: str):
    from spelling import PART_RE, WORD_RE
    for match in WORD_RE.finditer(value or ""):
        for part in PART_RE.finditer(match.group(0)):
            word = normalized_word(part.group(0))
            # Keep short native syllables and anything carrying Vietnamese
            # diacritics. Long ASCII tokens from the reference databases are
            # usually English/foreign words and would hide real OCR errors.
            if len(word) >= 1 and (not word.isascii() or len(word) <= 5):
                yield word


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vntk", type=Path, default=REFS / "vntk-dictionary/data/Viet74K.txt")
    parser.add_argument("--minhqnd", type=Path, default=REFS / "dictionary.db")
    parser.add_argument("--ocr", type=Path, default=ROOT / "data/processed/entries.jsonl")
    parser.add_argument("--output", type=Path, default=DEFAULT_LEXICON)
    args = parser.parse_args()

    words = set(read_word_list(BASE_DICTIONARY))
    if args.vntk.is_file():
        for line in args.vntk.read_text(encoding="utf-8").splitlines():
            words.update(syllables(line))
    if args.minhqnd.is_file():
        with sqlite3.connect(f"file:{args.minhqnd}?mode=ro", uri=True) as db:
            for (word,) in db.execute("SELECT word FROM words WHERE lang_code='vi'"):
                words.update(syllables(word))
    if args.ocr.is_file():
        with args.ocr.open(encoding="utf-8") as stream:
            for line in stream:
                record = json.loads(line)
                if (record.get("headword_confidence") or 0) >= 90:
                    words.update(syllables(record.get("headword", "")))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("\n".join(sorted(words)) + "\n", encoding="utf-8")
    print(f"Wrote {len(words):,} syllables to {args.output}")


if __name__ == "__main__":
    main()
