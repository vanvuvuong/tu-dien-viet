"""Offline Vietnamese spelling checks based on the cspell Vietnamese word list.

The dictionary is a monosyllabic Vietnamese word list. It is deliberately used
only as a review aid: the checker reports likely OCR/orthography problems and
suggestions, but never rewrites a word automatically.
"""
from __future__ import annotations

from functools import lru_cache
import json
import os
from pathlib import Path
import re
import unicodedata

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(__file__).resolve().parent / "spelling_data"
BASE_DICTIONARY = DATA / "vi.dic"
DEFAULT_LEXICON = ROOT / "data/review/spelling_lexicon.txt"
LEXICON_ENV = "TUDIEN_SPELLING_LEXICON"

VIETNAMESE_LETTERS = (
    "aàáảãạăằắẳẵặâầấẩẫậbcdđeèéẻẽẹêềếểễệghiìíỉĩịklmnoòóỏõọôồốổỗộơờớởỡợ"
    "pqrstuùúủũụưừứửữựvxyýỳỷỹỵ"
)
VIETNAMESE_SET = frozenset(VIETNAMESE_LETTERS + VIETNAMESE_LETTERS.upper())
WORD_RE = re.compile(r"[^\W\d_]+(?:['’\-][^\W\d_]+)*", re.UNICODE)
PART_RE = re.compile(r"[^\W\d_]+", re.UNICODE)
STRICT_PART_RE = re.compile(r"[^\W\d_]+", re.UNICODE)
STRAY_RE = re.compile(r"[@{}\\|`~^œÿï¬¿]")
BRACKETS = {"(": ")", "[": "]", "{": "}"}
MAX_ISSUES = 120
MAX_SUGGESTION_LENGTH = 24


def normalized_word(value: str) -> str:
    return unicodedata.normalize("NFC", value).strip().lower()


def _valid_vietnamese_token(word: str) -> bool:
    return bool(word) and all(char in VIETNAMESE_SET for char in word)


def read_word_list(path: Path | str) -> set[str]:
    """Read a Hunspell-style word list, ignoring affix flags and comments."""
    words: set[str] = set()
    for line in Path(path).read_text(encoding="utf-8").splitlines()[1:]:
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        word = normalized_word(line.split("/", 1)[0])
        if _valid_vietnamese_token(word):
            words.add(word)
    return words


def read_lexicon(path: Path | str) -> set[str]:
    words: set[str] = set()
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        word = normalized_word(line)
        if _valid_vietnamese_token(word):
            words.add(word)
    return words


def _edit_candidates(word: str, alphabet: str):
    """Yield strings one edit away from *word*.

    This is intentionally a small, exact neighborhood. It catches most OCR
    diacritic/letter errors without comparing every dictionary entry.
    """
    yield from (word[:i] + word[i + 1:] for i in range(len(word)))
    yield from (word[:i] + word[i + 1] + word[i] + word[i + 2:] for i in range(len(word) - 1))
    for i in range(len(word)):
        prefix, suffix = word[:i], word[i + 1:]
        for char in alphabet:
            if char != word[i]:
                yield prefix + char + suffix
    for i in range(len(word) + 1):
        prefix, suffix = word[:i], word[i:]
        for char in alphabet:
            yield prefix + char + suffix


class Checker:
    def __init__(self, base_path: Path | str = BASE_DICTIONARY, lexicon_path: Path | str | None = None):
        self.base = frozenset(read_word_list(base_path))
        extra = read_lexicon(lexicon_path) if lexicon_path and Path(lexicon_path).is_file() else set()
        self.lexicon = self.base | frozenset(extra)
        letters = set("".join(self.base))
        self.alphabet = "".join(sorted(letters | VIETNAMESE_SET))
        self._suggestions: dict[str, tuple[str, ...]] = {}

    def known(self, word: str) -> bool:
        return normalized_word(word) in self.lexicon

    def suggest(self, word: str, limit: int = 5) -> tuple[str, ...]:
        word = normalized_word(word)
        if not word or word in self._suggestions:
            return self._suggestions.get(word, ())
        if len(word) > MAX_SUGGESTION_LENGTH:
            self._suggestions[word] = ()
            return ()
        found: list[str] = []
        seen = {word}
        for candidate in _edit_candidates(word, self.alphabet):
            if candidate in seen:
                continue
            seen.add(candidate)
            if candidate in self.base:
                found.append(candidate)
        # Prefer words that preserve the unaccented skeleton; it is a good
        # signal for tone-mark OCR errors such as "mảu" -> "màu".
        def skeleton(value: str) -> str:
            return "".join(char for char in unicodedata.normalize("NFD", value) if not unicodedata.combining(char))
        target = skeleton(word)
        found.sort(key=lambda value: (skeleton(value) != target, abs(len(value) - len(word)), value))
        result = tuple(found[:limit])
        self._suggestions[word] = result
        return result

    def should_check(self, word: str) -> bool:
        word = normalized_word(word)
        if len(word) < 2 or word in self.lexicon:
            return False
        if not _valid_vietnamese_token(word):
            return False
        if word.isupper():
            return False
        if len(word) <= 4 and word.isascii():
            # Definition markers and short foreign abbreviations are common in
            # this OCR dictionary: d., đg., kng., cv., etc.
            return False
        return True

    def words(self, text: str):
        for match in WORD_RE.finditer(text or ""):
            for part in PART_RE.finditer(match.group(0)):
                yield part.group(0), match.start() + part.start(), match.start() + part.end()


def _issue(kind: str, field: str, start: int, end: int, message: str, *, suggestions=(), replacement=None,
           severity="warning", auto=False, token=None):
    return dict(kind=kind, field=field, start=start, end=end, message=message, token=token,
                suggestions=list(suggestions), replacement=replacement, severity=severity, auto=auto)


def _mechanical_issues(text: str, field: str):
    issues = []
    for match in re.finditer(r" {2,}", text):
        issues.append(_issue("double_space", field, match.start(), match.end(),
                             "Có nhiều dấu cách liên tiếp.", replacement=" ", severity="info", auto=True,
                             token=text[match.start():match.end()]))
    for match in re.finditer(r"[ \t]+(?=[,.;:!?])", text):
        issues.append(_issue("space_before_punctuation", field, match.start(), match.end(),
                             "Có dấu cách trước dấu câu.", replacement="", severity="info", auto=True,
                             token=text[match.start():match.end()]))
    for match in re.finditer(r"[,;:!?](?=[^\s\d])", text):
        issues.append(_issue("missing_space_after_punctuation", field, match.start(), match.end(),
                             "Thiếu dấu cách sau dấu câu.", replacement=match.group(0) + " ",
                             severity="info", auto=True, token=text[match.start():match.end()]))
    for match in re.finditer(r"\b([^\W\d_]+)(\s+)\1\b", text, re.IGNORECASE):
        issues.append(_issue("repeated_word", field, match.start(), match.end(),
                             f"Từ “{match.group(1)}” bị lặp.", replacement=match.group(1),
                             severity="warning", auto=False, token=match.group(0)))
    for match in re.finditer(r"[,;:!?]{2,}", text):
        if not (match.group(0).startswith("...") or set(match.group(0)) == {"."}):
            issues.append(_issue("repeated_punctuation", field, match.start(), match.end(),
                                 "Dấu câu bị lặp.", severity="warning", auto=False,
                                 token=match.group(0)))
    for match in STRAY_RE.finditer(text):
        issues.append(_issue("stray_symbol", field, match.start(), match.end(),
                             f"Ký tự lạ có thể do OCR: “{match.group(0)}”.", severity="warning", auto=False,
                             token=match.group(0)))
    # Unmatched brackets and quotes are not auto-fixed; they need a human to
    # decide which side is wrong.
    stack = []
    for index, char in enumerate(text):
        if char in BRACKETS:
            stack.append((char, index))
        elif char in BRACKETS.values():
            if stack and BRACKETS[stack[-1][0]] == char:
                stack.pop()
            else:
                issues.append(_issue("unmatched_bracket", field, index, index + 1,
                                     f"Dấu ngoặc “{char}” không có cặp.", severity="warning", token=char))
    for char, index in stack:
        issues.append(_issue("unmatched_bracket", field, index, index + 1,
                             f"Dấu ngoặc “{char}” không có cặp.", severity="warning", token=char))
    if text.count('"') % 2:
        issues.append(_issue("unmatched_quote", field, 0, len(text),
                             "Số dấu ngoặc kép không cân.", severity="warning"))
    return issues


def issues_for_text(text: str, field: str, checker: Checker | None = None) -> list[dict]:
    checker = checker or get_checker()
    text = unicodedata.normalize("NFC", text or "")
    issues = _mechanical_issues(text, field)
    for word, start, end in checker.words(text):
        if not checker.should_check(word):
            continue
        suggestions = checker.suggest(word)
        # Unknown all-ASCII tokens with no near Vietnamese match are usually
        # loanwords/technical terms (oxygen, kilomet, aminoacid), not OCR
        # errors. Keep actionable unknown words with a suggestion.
        if word.isascii() and not suggestions:
            continue
        issues.append(_issue(
            "unknown_word", field, start, end,
            f"Không thấy “{word}” trong từ điển chính tả.",
            suggestions=suggestions, severity="warning", token=word,
        ))
    issues.sort(key=lambda item: (item["field"], item["start"], item["end"]))
    # Avoid flooding the editor; keep the earliest, most actionable issues.
    return issues[:MAX_ISSUES]


def issues_for_record(record: dict, checker: Checker | None = None) -> list[dict]:
    checker = checker or get_checker()
    issues = []
    issues.extend(issues_for_text(record.get("headword", ""), "headword", checker))
    issues.extend(issues_for_text(record.get("body", ""), "body", checker))
    return issues


@lru_cache(maxsize=1)
def get_checker() -> Checker:
    lexicon = os.environ.get(LEXICON_ENV) or str(DEFAULT_LEXICON)
    return Checker(BASE_DICTIONARY, lexicon if Path(lexicon).is_file() else None)
