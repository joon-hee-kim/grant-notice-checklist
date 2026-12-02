import pymupdf

from checklist.pdf_text import line_text, page_text
from conftest import SAMPLE_PDF


def _line(*spans) -> dict:
    """A line as PyMuPDF's 'rawdict' gives it. Each span is (font, size, [(character, x0, x1), ...])."""
    return {"spans": [
        {"font": font, "size": size, "chars": [{"c": c, "bbox": (x0, 0, x1, size)} for c, x0, x1 in chars]}
        for font, size, chars in spans
    ]}


def test_sample_pdf_needs_no_repair_and_reads_like_plain_text():
    with pymupdf.open(SAMPLE_PDF) as doc:
        for page in doc:
            assert page_text(page) == page.get_text("text")


def test_wide_gap_between_characters_becomes_a_space():
    # '청년이' and '중심' are set 6.5 apart with no space character in between (font size 10, so the limit is 3)
    chars = [("청", 0, 10), ("년", 10, 20), ("이", 20, 30), ("중", 36.5, 46.5), ("심", 46.5, 56.5)]
    assert line_text(_line(("T2", 10, chars))) == "청년이 중심"


def test_small_gap_or_existing_space_adds_nothing():
    justified = [("청", 0, 10), ("년", 11, 21), ("이", 22, 32)]  # letters spread a little to fill the line
    assert line_text(_line(("T2", 10, justified))) == "청년이"
    spaced = [("가", 0, 10), (" ", 10, 13), ("나", 20, 30)]  # the PDF already stores the space
    assert line_text(_line(("T2", 10, spaced))) == "가 나"


def test_letter_in_a_symbol_font_becomes_a_bullet():
    bullet = ("Wingdings-Regular", 10, [("y", 0, 5)])
    words = ("MalgunGothic", 10, [("y", 12, 17), ("e", 17, 22), ("s", 22, 27)])
    assert line_text(_line(bullet, words)) == "• yes"  # only the symbol font's 'y' is a bullet
    assert line_text(_line(("Wingdings-Regular", 10, [("§", 0, 5)]))) == "§"  # not a letter: harmless, so kept


def test_symbol_font_bullet_in_a_generated_pdf():
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 100), "y", fontname="zadb")  # ZapfDingbats: drawn as a symbol, stored as the letter 'y'
    page.insert_text((72, 120), "yes", fontname="helv")
    assert page.get_text("text") == "y\nyes\n"  # what plain extraction reads
    assert page_text(page) == "•\nyes\n"
