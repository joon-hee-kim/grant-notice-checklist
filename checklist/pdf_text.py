"""Turn a PDF into text, page by page.

The source check only means something if the text given to the LLM and the text it is checked against
are the same, so the text is extracted once here and used for both.
"""
import pymupdf

MAX_PAGES = 80
WORD_GAP = 0.3  # a gap between two characters wider than this share of the font size is read as a word space
SYMBOL_FONTS = ("wingdings", "webdings", "symbol", "dingbats")  # their bullets and arrows read as letters ('y', 'è')


class PdfError(Exception):
    """PDF-related error that can be shown to the user as-is."""


def line_text(line: dict) -> str:
    """One line of a page, rebuilt character by character with two repairs.

    Both problems were seen in real notices saved as PDF from the Hangul word processor:
    1. Some PDFs set the words apart without storing a space character, so the text reads '청년이중심이되는'.
       A wide gap between two neighboring characters becomes a space.
    2. Bullets and arrows drawn with a symbol font are stored as ordinary letters ('y', 'è'), which then
       sit between a document name and the note next to it. A letter or digit in a symbol font becomes '•'.
    """
    text, last_end = "", None  # last_end: the x position where the previous character ends
    for span in line["spans"]:  # a span is a run of characters in one font and size
        is_symbol_font = any(name in span["font"].lower() for name in SYMBOL_FONTS)
        for char in span["chars"]:
            letter = "•" if is_symbol_font and char["c"].isalnum() else char["c"]
            gap = char["bbox"][0] - last_end if last_end is not None else 0
            if gap > WORD_GAP * span["size"] and not text.endswith(" ") and not letter.isspace():
                text += " "
            text += letter
            last_end = char["bbox"][2]
    return text


def page_text(page) -> str:
    """Text of one page, one line per line, in the order it is written in the PDF.

    No sorting by position: that pushes text that wraps inside a table cell behind the next cell's text
    ('동의서 1 … 붙임 서식 2 … 부'), which breaks the evidence check. In the written order a cell stays together.
    With TEXTFLAGS_TEXT the lines are the same as those of page.get_text("text"); only line_text's repairs differ.
    """
    blocks = page.get_text("rawdict", flags=pymupdf.TEXTFLAGS_TEXT)["blocks"]
    lines = [line_text(line) for block in blocks for line in block.get("lines", [])]
    return "".join(text + "\n" for text in lines if text)


def extract_pages(pdf_bytes: bytes, max_pages: int = MAX_PAGES) -> list[str]:
    try:
        doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    except Exception as exc:  # damaged file, or not a PDF
        raise PdfError("PDF 파일을 열 수 없어요. 파일이 손상되지 않았는지 확인해 주세요.") from exc
    with doc:
        if doc.needs_pass:
            raise PdfError("암호가 걸린 PDF는 읽을 수 없어요.")
        if doc.page_count > max_pages:
            raise PdfError(f"{max_pages}쪽이 넘는 PDF는 지원하지 않아요(이 파일은 {doc.page_count}쪽).")
        return [page_text(page) for page in doc]


def looks_scanned(pages: list[str]) -> bool:
    """Treat a PDF with almost no text as a scanned (image) PDF."""
    chars = sum(len(p.strip()) for p in pages)
    return chars < 50 * max(1, len(pages))


def to_prompt_text(pages: list[str]) -> str:
    """Put [p.N] before each page so that the LLM can give the page number of its evidence."""
    return "\n\n".join(f"[p.{i}]\n{text.strip()}" for i, text in enumerate(pages, start=1))
