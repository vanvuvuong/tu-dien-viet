#!/usr/bin/env python3
"""Preserve the book's reference/introduction pages for the private local build."""
import argparse
import hashlib
import json
from pathlib import Path

from hocr_reader import read_pages


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("html", type=Path)
    parser.add_argument("--output", type=Path, default=Path("app/src/main/assets/book_guide_ocr.json"))
    parser.add_argument("--pdf", type=Path)
    args = parser.parse_args()
    pages = []
    for page in read_pages(args.html):
        if 10 <= page.number <= 16:
            paragraphs = []
            previous = None
            for line in page.lines:
                if line.paragraph != previous:
                    paragraphs.append([])
                    previous = line.paragraph
                paragraphs[-1].append(line.text)
            pages.append(dict(page=page.number, text="\n\n".join(" ".join(p) for p in paragraphs)))
        if page.number > 16:
            break
    with args.html.open("rb") as stream:
        checksum = hashlib.file_digest(stream, "sha256").hexdigest()
    result = dict(source=args.html.name, source_sha256=checksum, license="LicenseRef-Private-Book",
                  status="OCR nguyên văn, cần đối chiếu scan", pages=pages)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.pdf:
        from page_ink import ROOT, Scan
        scan = Scan(args.pdf)
        output = ROOT / "data/reports/guide"
        output.mkdir(parents=True, exist_ok=True)
        for index in [10, 11, 12, 13, 14, 15, 16]:
            page = scan.document[index - 1]
            pixels = page.get_pixmap(matrix=__import__("pymupdf").Matrix(2, 2))
            pixels.save(str(output / f"page-{index}.png"))
        scan.document.close()
    print(f"Preserved {len(pages)} reference pages: {args.output}")
    print(next(p["text"] for p in pages if p["page"] == 16))


if __name__ == "__main__":
    main()
