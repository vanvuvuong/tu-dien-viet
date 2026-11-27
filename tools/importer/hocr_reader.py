"""Read hOCR one page at a time, keeping word boxes and OCR confidence."""
from dataclasses import dataclass
import re
import xml.etree.ElementTree as ET


def bbox(title):
    match = re.search(r"\bbbox\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)", title)
    return tuple(map(int, match.groups())) if match else (0, 0, 0, 0)


def number(title, field, default=0.0):
    match = re.search(r"\b" + field + r"\s+([-\d.]+)", title)
    return float(match.group(1)) if match else default


@dataclass
class Token:
    text: str
    box: tuple
    confidence: float
    font_size: float


@dataclass
class Line:
    tokens: list
    box: tuple
    paragraph: str
    paragraph_box: tuple
    identifier: str = ""

    @property
    def text(self):
        return " ".join(token.text for token in self.tokens)


@dataclass
class Page:
    number: int
    box: tuple
    lines: list


def read_pages(path):
    with open(path, "rb") as stream:
        yield from _read_stream(stream)


def _read_stream(stream):
    page, tokens = None, None
    paragraph, paragraph_box = "", (0, 0, 0, 0)
    sequence = 0
    for event, element in ET.iterparse(stream, events=("start", "end")):
        classes = element.get("class", "").split()
        title = element.get("title", "")
        if event == "start":
            if "ocr_page" in classes:
                sequence += 1
                identifier = re.search(r"(\d+)$", element.get("id", ""))
                page = Page(int(identifier.group(1)) if identifier else sequence, bbox(title), [])
            elif "ocr_par" in classes:
                paragraph = element.get("id", "")
                paragraph_box = bbox(title)
            elif "ocr_line" in classes:
                tokens = []
        else:
            if "ocrx_word" in classes and tokens is not None:
                text = "".join(element.itertext()).strip()
                if text:
                    tokens.append(Token(text, bbox(title), number(title, "x_wconf", -1), number(title, "x_fsize")))
                element.clear()
            elif "ocr_line" in classes and tokens is not None:
                if page is not None and tokens:
                    page.lines.append(Line(tokens, bbox(title), paragraph, paragraph_box, element.get("id", "")))
                tokens = None
                element.clear()
            elif "ocr_page" in classes:
                if page is not None:
                    yield page
                page = None
                element.clear()
