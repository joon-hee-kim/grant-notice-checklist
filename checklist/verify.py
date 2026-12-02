"""Check in code that the evidence the LLM attached really is in the notice.

Steps
1. Strip spaces, line breaks, and symbols (PDF text has erratic whitespace), then look on the page the model gave.
2. If not there, search the whole document; if found, just fix the page number (this also catches cross-page quotes).
3. If still not found, take the score of the most similar span on each page (rapidfuzz partial_ratio):
   90 or higher is 'partly different', otherwise 'not found'.
   A quote in several pieces (one per line, or cut by '…') is a special case: if every piece is in the source,
   one after another on one page, it counts as found and is shown with ' … ' where source text lies between them.
4. Even when the evidence is in the source, a number in the item (age, years in business, date, ...) that is
   missing from the evidence means 'number mismatch'. This catches numbers copied wrongly while summarizing.
   Before that, a quote that stops at a line break (models do this in tables) is joined with the source lines
   next to it, in the two cases described in completed_evidence.
The table rules (pieces, joined lines, short date cells) all come from checking real notices.
"""
import re
import unicodedata
from bisect import bisect_right
from dataclasses import dataclass
from itertools import accumulate

from rapidfuzz import fuzz

from .dates import parse_date, parse_time
from .schema import Checklist

MIN_EVIDENCE_LEN = 5  # shorter evidence (after normalizing) could match by chance, so it is not judged
PARTIAL_THRESHOLD = 90

STATUS_LABELS = {
    "ok": "✅ 원문 확인",
    "page_fixed": "✅ 원문 확인(쪽 바로잡음)",
    "number_mismatch": "⚠️ 숫자·날짜가 근거와 다름",
    "partial": "⚠️ 원문과 일부 다름",
    "not_found": "❌ 원문에 없음",
    "too_short": "❓ 근거가 짧아 판단 못 함",
    "empty": "❌ 근거 없음",
}
VERIFIED = {"ok", "page_fixed"}

CATEGORIES = ["일정", "신청 자격", "지원 제외 대상", "제출 서류"]

_NON_WORD = re.compile(r"[\W_]+")
_NUMBER = re.compile(r"\d+")
# a line that holds nothing but a time of day: '13:00~17:00 예정', '18시까지', '오후 2시'
_TIME_ONLY = re.compile(r"(?=.*\d\s*[:시])[\d\s:~∼〜\-–()시분오전후예정까지부터경]+")
# where a quote in pieces is cut: at each line break, or at a '…' that stands for text left out
_PIECE_BREAK = re.compile(r"\s*(?:\n|…)\s*")


def normalize(text: str) -> str:
    """NFKC-normalize (e.g. ① → 1), then keep only letters and digits."""
    text = unicodedata.normalize("NFKC", text or "").casefold()
    return _NON_WORD.sub("", text)


def compact(text: str) -> str:
    """NFKC-normalize, then drop only the whitespace: punctuation still counts ('1/22(금)' stays 7 characters)."""
    return "".join(unicodedata.normalize("NFKC", text or "").casefold().split())


def numbers_in(text: str) -> set[int]:
    """Numbers in the text. A circled number is a number of its own: '①2026년' holds 1 and 2026, not 12026."""
    apart = "".join(f" {char} " if unicodedata.category(char) == "No" else char for char in text or "")
    return {int(n) for n in _NUMBER.findall(unicodedata.normalize("NFKC", apart))}


def is_time_only(text: str) -> bool:
    return bool(_TIME_ONLY.fullmatch(unicodedata.normalize("NFKC", text or "").strip()))


@dataclass
class Row:
    category: str  # one of CATEGORIES
    item: str
    evidence: str
    page: int  # page number after the check (the model's page if not found)
    model_page: int  # page number the model gave
    when: str = ""  # documents: when to submit
    required: str = ""  # documents: who must submit
    date: str = ""  # schedule: YYYY-MM-DD
    time: str = ""  # schedule: HH:MM
    status: str = ""
    score: float = 0.0

    @property
    def status_label(self) -> str:
        return STATUS_LABELS.get(self.status, self.status)

    @property
    def verified(self) -> bool:
        return self.status in VERIFIED


class SourceIndex:
    """Normalized text of each page, where each page starts in the text of all pages joined, and each page's lines."""

    def __init__(self, pages: list[str]):
        # lines with letters or digits; the page text is built from them, so a position can be matched to a line end
        self.lines = [[line.strip() for line in page.split("\n") if normalize(line)] for page in pages]
        self.pages = ["".join(normalize(line) for line in lines) for lines in self.lines]
        self.starts = []
        position = 0
        for text in self.pages:
            self.starts.append(position)
            position += len(text)
        self.full = "".join(self.pages)
        self.exact = [compact(page) for page in pages]  # punctuation kept; used only for very short quotes
        # where each line ends in the text of its page: a quote that stops there stops at a line break
        self.line_ends = [list(accumulate(len(normalize(line)) for line in lines)) for lines in self.lines]

    def page_at(self, offset: int) -> int:
        """Position in the joined text → page number, counting from 1."""
        return bisect_right(self.starts, offset)

    def neighbors(self, evidence: str, page: int) -> tuple[str, list[str]]:
        """The source line right before the evidence, and the lines after it down to the end of the page.

        A side is empty if the evidence does not start (or stop) exactly at a line boundary, or has no line there.
        """
        query, lines, ends = normalize(evidence), self.lines[page - 1], self.line_ends[page - 1]
        offset = self.pages[page - 1].find(query)
        if offset < 0:
            return "", []
        starts = [0] + ends[:-1]
        end = offset + len(query)
        before = lines[starts.index(offset) - 1] if offset in starts[1:] else ""
        following = lines[ends.index(end) + 1:] if end in ends else []
        return before, following

    def whole_lines(self, page: int, key: str, position: int) -> int:
        """Where `key` starts in the page text, at or after `position`, if it is made of whole source lines. Else -1."""
        text, ends = self.pages[page - 1], self.line_ends[page - 1]
        starts = [0] + ends[:-1]
        found = text.find(key, position)
        while found >= 0 and not (found in starts and found + len(key) in ends):
            found = text.find(key, found + 1)
        return found


def locate(index: SourceIndex, evidence: str, page: int) -> tuple[str, int, float]:
    """(status, page number, similarity 0-100)."""
    query = normalize(evidence)
    if not query:
        return "empty", page, 0.0
    if len(query) < MIN_EVIDENCE_LEN:
        # A date cell like '1/22(금)' is short as letters and digits but long enough as written.
        # Such a quote is accepted only if it is in the source exactly, punctuation included.
        exact = compact(evidence)
        found = [number for number, text in enumerate(index.exact, start=1) if exact in text]
        if len(exact) < MIN_EVIDENCE_LEN or not found:
            return "too_short", page, 0.0
        return ("ok", page, 100.0) if page in found else ("page_fixed", found[0], 100.0)
    if 1 <= page <= len(index.pages) and query in index.pages[page - 1]:
        return "ok", page, 100.0
    offset = index.full.find(query)
    if offset >= 0:  # on another page, or the sentence runs onto the next page
        found = index.page_at(offset)
        return ("ok" if found == page else "page_fixed"), found, 100.0

    best_score, best_page = 0.0, page
    for number, text in enumerate(index.pages, start=1):
        score = fuzz.partial_ratio(query, text)
        if score > best_score:
            best_score, best_page = score, number
    if best_score >= PARTIAL_THRESHOLD:
        return "partial", best_page, best_score
    return "not_found", page, best_score


def spread_quote(index: SourceIndex, evidence: str, page: int) -> tuple[int, str]:
    """For a quote in several pieces: the page that has them all in order, and the quote with ' … ' at each gap.

    A model sometimes builds its quote from lines that are apart in the source, typically the name of a step
    and its date from different cells of a table ('1차 서류심사' / '2026.12.16.(수) 14시'). Every piece must be in
    the source word for word, one after another on one page, and a piece shorter than MIN_EVIDENCE_LEN must be
    made of whole source lines (such a short piece could be part of any word). Returns (0, '') if that is not so.

    The quote is cut only where it has a line break or a '…' of its own, so pieces joined by a space are not
    recognized and the row is flagged for a look at the notice. That is on purpose. To find such pieces, the quote
    would have to be cut wherever the source stops matching, and then a quote that leaves out words in the middle
    of a sentence ('사업자등록을 하지 아니한 예비창업자' quoted as '사업자등록을 한 예비창업자') would count as found.
    """
    pieces = [piece for piece in _PIECE_BREAK.split(evidence) if normalize(piece)]
    if len(pieces) < 2:
        return 0, ""
    for number in sorted(range(1, len(index.pages) + 1), key=lambda n: n != page):  # the stated page first
        text, position, shown = index.pages[number - 1], 0, ""
        for piece in pieces:
            key = normalize(piece)
            long_enough = len(key) >= MIN_EVIDENCE_LEN
            found = text.find(key, position) if long_enough else index.whole_lines(number, key, position)
            if found < 0:
                break
            shown += piece if not shown else (" " if found == position else " … ") + piece
            position = found + len(key)
        else:
            return number, shown
    return 0, ""


def required_numbers(row: Row) -> set[int]:
    """Numbers that must be in the evidence: month, day, hour for schedule rows; otherwise the numbers in the item."""
    if row.category == "일정":
        needed = set()
        day = parse_date(row.date)
        if day:
            needed |= {day.month, day.day}  # the year is left out: notices often do not write it
        if parse_time(row.time):  # the hour is compared as written ('24:00' stays 24)
            needed.add(int(row.time.strip().split(":")[0]))
        return needed
    return numbers_in(row.item)


def completed_evidence(index: SourceIndex, row: Row, page: int) -> str:
    """The evidence joined with neighboring source lines, if together they hold the numbers it lacks. Else ''.

    A model often ends its quote at a line break, even inside a table cell or before the next cell of the same row.
    - Schedule rows: a line that is nothing but a time of day ('13:00~17:00 예정') belongs to the date on the line
      before it. No other neighbor is used: the next line of a schedule table may be another step's date.
    - Other rows: the lines that follow are used one by one as long as the item repeats them ('1 부',
      '직전 3개년(24/25/26년)'), which shows that the model read them as part of this item.
      One character is not enough: it could be in the item by chance.
    """
    before, following = index.neighbors(row.evidence, page)
    quote, needed = row.evidence, required_numbers(row)
    if row.category == "일정":
        if is_time_only(quote):
            completed = f"{before} {quote}" if before else quote
        else:
            completed = f"{quote} {following[0]}" if following and is_time_only(following[0]) else quote
    else:
        completed = quote
        for line in following:
            tail = normalize(line)
            if needed <= numbers_in(completed) or len(tail) < 2 or tail not in normalize(row.item):
                break
            completed += f" {line}"
    return completed if completed != quote and needed <= numbers_in(completed) else ""


def verify_rows(rows: list[Row], pages: list[str]) -> list[Row]:
    index = SourceIndex(pages)
    for row in rows:
        status, page, score = locate(index, row.evidence, row.model_page)
        if status in ("partial", "not_found"):  # not in the source as one passage: is it a quote in pieces?
            found, shown = spread_quote(index, row.evidence, row.model_page)
            if found:
                status, page, score = ("ok" if found == row.model_page else "page_fixed"), found, 100.0
                row.evidence = shown
        if status in VERIFIED and not required_numbers(row) <= numbers_in(row.evidence):
            completed = completed_evidence(index, row, page)
            if completed:
                row.evidence = completed
            else:
                status = "number_mismatch"
        row.evidence = " ".join(row.evidence.split())  # on one line, for the table, the Markdown list and the calendar
        row.status, row.page, row.score = status, page, score
    return rows


def flatten(checklist: Checklist) -> list[Row]:
    """Flatten the per-category lists into one table (schedule → eligibility → exclusions → documents).

    A model sometimes writes the same item twice, once for each source line it comes from.
    Of rows that differ only in their quote, the first one is kept.
    """
    rows = [
        Row("일정", s.item, s.evidence, s.page, s.page, date=s.date, time=s.time)
        for s in checklist.schedule
    ]
    rows += [Row("신청 자격", c.item, c.evidence, c.page, c.page) for c in checklist.eligibility]
    rows += [Row("지원 제외 대상", c.item, c.evidence, c.page, c.page) for c in checklist.exclusions]
    rows += [
        Row("제출 서류", d.item, d.evidence, d.page, d.page, when=d.when, required=d.required)
        for d in checklist.documents
    ]
    first: dict[tuple, Row] = {}
    for row in rows:
        first.setdefault((row.category, row.item, row.date, row.time, row.when, row.required), row)
    return list(first.values())
