"""Recover bold-headword evidence from the original scan, not spellcheck."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / ".tooling/python"))
import pymupdf
from PIL import Image, ImageFilter


class Scan:
    def __init__(self, path):
        self.document = pymupdf.open(path)

    def page(self, page):
        source = self.document[page.number - 1]
        width, height = page.box[2:]
        pixels = source.get_pixmap(matrix=pymupdf.Matrix(width / source.rect.width, height / source.rect.height),
                                   colorspace=pymupdf.csGRAY, alpha=False)
        image = Image.frombytes("L", (pixels.width, pixels.height), pixels.samples)
        if image.size != (width, height):
            image = image.resize((width, height))
        return InkPage(image)


class InkPage:
    def __init__(self, image):
        self.image = image
        self.mask = image.point(lambda value: 255 if value < 160 else 0)
        self.cache = {}

    def weight(self, token):
        if token.box not in self.cache:
            crop = self.mask.crop(token.box)
            histogram = crop.histogram()
            ink = histogram[255]
            core = crop.filter(ImageFilter.MinFilter(3)).histogram()[255]
            self.cache[token.box] = (core / ink if ink else 0, ink / max(1, crop.width * crop.height))
        return self.cache[token.box]


if __name__ == "__main__":
    import argparse
    from hocr_reader import read_pages
    parser = argparse.ArgumentParser()
    parser.add_argument("html")
    parser.add_argument("pdf")
    parser.add_argument("--pages", default="23,24,25,119")
    args = parser.parse_args()
    selected = {int(n) for n in args.pages.split(",")}
    scan = Scan(args.pdf)
    for page in read_pages(args.html):
        if page.number in selected:
            ink = scan.page(page)
            print(f"\nPAGE {page.number}: PDF {scan.document[page.number-1].rect}, hOCR {page.box}")
            for line in page.lines:
                if any(s in line.text for s in ["ánh sáng", "áp đảo", "cài đặt", "anh hùng", "anh vũ", "làm rể", "ào ạt", "ảo ảnh"]):
                    print(line.box, line.text)
                    print([(token.text, tuple(round(v, 3) for v in ink.weight(token))) for token in line.tokens[:9]])
            output = ROOT / "data/reports"
            output.mkdir(parents=True, exist_ok=True)
            ink.image.save(output / f"scan-{page.number}.png")
        if page.number >= max(selected):
            break
