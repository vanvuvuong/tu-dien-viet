# Changelog

## Unreleased

- Cross-check OCR headwords against the vntk and minhqnd references; apply
  1,891 high-confidence headword fixes and 14 OCR-noise trims while keeping all
  entries unreviewed and preserving homonym groups.
- Add 1,472 high-priority reference notes to the bundled Admin database, plus a
  "Có ghi chú" filter and note preview in the Admin list.
- Add deterministic, full-candidate reference checking, an exact-headword batch
  fix API with target-collision guards, and note-injection tooling/tests.
- Refresh the embedded `dictionary.json` SHA-256 after note injection so the
  reader and Admin database integrity check accepts the packaged dictionary.
- Add Admin priority queues for entries to check now or later, priority/flag
  labels, queue counts, and a random-entry button. Queue metadata is preserved
  through exports and phone-edit imports.


## 0.3.0 — 2026-11-21

- Add a separately installed, offline Admin app (`vn.offline.tudien.admin`) for
  editing individual headwords, definitions, source/page, homonyms and notes.
- Autosave edits on the phone; add entries, split at the cursor, merge into a
  selected entry, delete, and undo/redo. The writable workspace survives APK updates.
- Export a compact corrections JSON or the entire dictionary as JSONL through
  Android's document picker; import corrections back into Admin.
- Add a phone-export importer for rebuilding dictionary assets. Stable entry IDs,
  workspace revisions and three-way merging support repeated exports and phone
  undo while preserving unrelated edits and original scan metadata.
- Add Admin model, mobile round-trip and isolated Android SQLite test coverage.

## 0.2.3 — 2026-11-20

- Recognize the OCR-misread verb marker “đp.” when finding entry boundaries.
- Restore the separate local entries “ăn bám”, “cậu ấm” and “cây” from original
  line traces; preserve all six numbered senses and the cross-page continuation
  of “cây”. Correct the crab headword “cáy”, previously misread as “cây”.
- Retain saved parent text, notes and review states; back up the workbench and
  audit boundary recovery for undo/redo. Local data now contains 36,779 entries.
- Add a reusable scan-verified boundary repair tool and regression tests for
  missing headwords, edited parents, stale revisions and repeated recovery.

## 0.2.2 — 2026-11-20

- Stop old speech when switching entries, closing a definition or leaving the app;
  reject stale engine initialization and completion callbacks.
- Add a direct “Đọc giải nghĩa / Dừng đọc” button to cards and definitions.
  Automatic speech reads only the headword; remove the old definition checkbox.
- Keep guide/license menus open beneath their pages and add “Quay lại” controls,
  including nested OCR page navigation.
- Separate Back history, Random jumps and ordered Next navigation; persist up to
  200 visits and migrate the current card from older shuffled-deck preferences.

## 0.2.1 — 2026-11-20

- Make navigation visibly actionable: outlined buttons, icons, chevrons and touch
  feedback in the structure guide, OCR pages, licenses, history and saved words.
- Keep explanations and abbreviation-table rows visually non-interactive.
- Give alphabet-index cells clear button-like borders and navigation labels.

## 0.2.0 — 2026-11-19

- Renamed the daily tab to “Từ của ngày”; added menu/tab icons.
- Native settings: font slider, light/dark theme, optional offline system TTS,
  alphabet index and user dictionary import.
- Notes per headword, searchable notes list, JSON backup/restore.
- Dictionary construction guide, verified 23-symbol abbreviation table and
  private OCR reference pages 10–16.
- Local review workbench with grouped queues, scan crops, autosave, review,
  defer/exclude, merge/split, undo/redo and JSONL/SQLite export.
- AGPL-3.0-or-later code licensing, CC0 starter vocabulary, F-Droid flavor,
  metadata template and public source export.

## 0.1.0 — 2026-11-19

- Initial native offline reader, SQLite search, daily word, shuffled cards,
  favorites, history and private OCR importer.
