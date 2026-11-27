from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from xml.sax.saxutils import escape

from extract_hocr import candidate, extract
from hocr_reader import Line, Token


class FakeDocument:
    def get_toc(self):
        return [[1, "A", 17]]

    def close(self):
        pass


class FakeScan:
    document = FakeDocument()

    def __init__(self, _):
        pass

    def page(self, _):
        return self

    def weight(self, token):
        return (.8 if token.font_size == 20 else .3, .4)


def line(text, x, y, bold_words=0):
    words = []
    left = x
    for index, word in enumerate(text.split()):
        width = max(20, len(word) * 12)
        words.append(f'<span class="ocrx_word" title="bbox {left} {y} {left+width} {y+35}; '
                     f'x_wconf 95; x_fsize {20 if index < bold_words else 10}">{escape(word)}</span>')
        left += width + 12
    return f'<span class="ocr_line" title="bbox {x} {y} {left} {y+35}">{"".join(words)}</span>'


class HocrRegressionTests(unittest.TestCase):
    def test_misread_verb_marker_separates_an_bam_without_splitting_numbered_senses(self):
        def row(text, bold):
            tokens = [Token(word, (i * 100, 0, i * 100 + 80, 35), 95, 20 if i < bold else 10)
                      for i, word in enumerate(text.split())]
            return Line(tokens, (0, 0, len(tokens) * 100, 35), "p", (0, 0, 1400, 300))
        found = candidate(row("ăn bám đp. Có sức lao động mà không làm việc,", 2), FakeScan(None), .55, "Ă")
        self.assertEqual(found.headword, "ăn bám")
        self.assertTrue(found.body.startswith("đp."))  # Keep original OCR, not automatic spell correction.
        self.assertIsNone(candidate(row("2 Từ dùng để chỉ từng đơn vị riêng lẻ", 0), FakeScan(None), .55, "C"))
        self.assertIsNone(candidate(row("6 (kng.). Lạng (vàng). Một cây vàng.", 0), FakeScan(None), .55, "C"))

    @patch("extract_hocr.Scan", FakeScan)
    def test_running_heads_are_removed_but_real_entries_and_continuations_survive(self):
        pages = {
            23: [line("ánh sáng", 1320, 45, 2), line("ánh sáng d. Đưa ra ánh sáng", 800, 2100, 2)],
            24: [line("ánh sáng lạnh 8", 60, 25, 3), line("(đưa ra công khai việc ám muội).", 60, 110),
                 line("ánh sáng lạnh d. Ánh sáng phát quang.", 60, 200, 3)],
            # The header and body deliberately share the same OCR paragraph.
            25: [line("áp đảo", 1360, 100, 2), line("áo nước d. Hộp chứa nước.", 800, 180, 2),
                 line("áp đảo đg. Đè bẹp và dồn vào thế", 800, 2100, 2)],
            26: [line("không thể trỗi dậy được nữa.", 60, 120),
                 line("áp đặt đợ. Dùng sức ép.", 60, 200, 2)],
        }
        html = '<html><body>' + ''.join(
            f'<div class="ocr_page" id="page_{number}" title="bbox 0 0 1613 2250">'
            f'<p class="ocr_par" id="par_{number}">{"".join(lines)}</p></div>'
            for number, lines in pages.items()) + '</body></html>'
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.html"
            source.write_text(html, encoding="utf-8")
            entries, removed, _, _ = extract(source, "unused.pdf", 23, 26, progress=False)
        for headword in ["ánh sáng", "ánh sáng lạnh", "áp đảo", "áp đặt", "áo nước"]:
            self.assertEqual(sum(e["headword"] == headword for e in entries), 1, headword)
        lookup = {e["headword"]: e for e in entries}
        self.assertIn("ám muội", lookup["ánh sáng"]["body"])
        self.assertIn("trỗi dậy", lookup["áp đảo"]["body"])
        self.assertNotIn("Dùng sức ép", lookup["áp đảo"]["body"])
        self.assertEqual({r["page"] for r in removed}, {23, 24, 25})

    @patch("extract_hocr.Scan", FakeScan)
    def test_unfamiliar_words_are_preserved_without_spellcheck(self):
        text = line("anthracit d. Một thuật ngữ chuyên môn.", 60, 200, 1)
        html = f'<html><body><div class="ocr_page" id="page_17" title="bbox 0 0 1613 2250"><p class="ocr_par">{text}</p></div></body></html>'
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "source.html"
            path.write_text(html, encoding="utf-8")
            entries, _, _, _ = extract(path, "unused.pdf", 17, 17, progress=False)
        self.assertEqual(entries[0]["headword"], "anthracit")
        self.assertIn("thuật ngữ chuyên môn", entries[0]["body"])


if __name__ == "__main__":
    unittest.main()
