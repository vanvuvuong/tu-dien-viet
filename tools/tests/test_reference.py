import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]


class ReferenceTests(unittest.TestCase):
    @unittest.skipUnless((ROOT / "app/src/main/assets/book_guide_local.json").exists(), "Private guide is not part of the public source")
    def test_private_guide_keeps_all_five_book_sections_separate_from_cc0(self):
        guide = json.loads((ROOT / "app/src/main/assets/book_guide_local.json").read_text())
        self.assertEqual(guide["license"], "LicenseRef-Private-Book")
        self.assertEqual(len(guide["sections"]), 5)
        self.assertTrue(guide["sections"][0]["title"].startswith("I."))
        self.assertTrue(guide["sections"][-1]["title"].startswith("V."))
        self.assertIn("hoài nghi", guide["sections"][3]["body"])
        self.assertIn("dấu hoa thị", guide["sections"][4]["body"])

    def test_abbreviation_table_keeps_similar_symbols_distinct(self):
        guide = json.loads((ROOT / "app/src/common/assets/book_guide.json").read_text())
        abbreviations = {row["symbol"]: row["meaning"] for row in guide["abbreviations"]}
        self.assertEqual(len(abbreviations), 23)
        self.assertIn("danh từ", abbreviations["d."])
        self.assertIn("đại từ", abbreviations["đ."])
        self.assertIn("động từ", abbreviations["đg."])
        self.assertIn("cũng nói", abbreviations["cn."])
        self.assertIn("cũng viết", abbreviations["cv."])
        self.assertIn("thông tục", abbreviations["thgt."])
        self.assertEqual(guide["license"], "CC0-1.0")
        self.assertGreaterEqual(len(guide["sections"]), 7)
        self.assertIn("huyền → hỏi → ngã → sắc → nặng", guide["alphabet_help"])

    def test_open_vocabulary_is_authored_and_has_no_scan_or_ocr_payload(self):
        entries = [json.loads(line) for line in (ROOT / "data/open/entries.jsonl").read_text().splitlines()]
        self.assertGreaterEqual(len(entries), 80)
        self.assertEqual(len(entries), len({e["headword"] for e in entries}))
        self.assertTrue(all(set(e) == {"headword", "body"} for e in entries))


if __name__ == "__main__":
    unittest.main()
