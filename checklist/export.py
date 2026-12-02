"""Export the checklist: on-screen table, Markdown, Excel, calendar (.ics)."""
import hashlib
import io
from datetime import date, datetime, timedelta, timezone

import pandas as pd
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

from .dates import KST, dday, now_kst, parse_date, parse_time
from .verify import CATEGORIES, Row

# '원문 대조' (source check) sits near the front, so the result stays visible when the wide table overflows sideways.
COLUMNS = ["구분", "항목", "원문 대조", "날짜", "시간", "D-day", "제출 시점", "제출 대상", "근거 문장", "쪽"]
CATEGORY_COLUMNS = {
    "일정": ["항목", "날짜", "시간", "D-day", "원문 대조", "근거 문장", "쪽"],
    "신청 자격": ["항목", "원문 대조", "근거 문장", "쪽"],
    "지원 제외 대상": ["항목", "원문 대조", "근거 문장", "쪽"],
    "제출 서류": ["항목", "제출 시점", "제출 대상", "원문 대조", "근거 문장", "쪽"],
}
SECTION_TITLES = {
    "일정": "일정",
    "신청 자격": "신청 자격",
    "지원 제외 대상": "지원 제외 대상 (해당하지 않는지 확인)",
    "제출 서류": "제출 서류",
}
DOCUMENT_GROUPS = [("신청 시", "신청 시"), ("선정 후", "선정 후"), ("미기재", "제출 시점 미기재")]


def _dday_text(row: Row, today: date) -> str:
    day = parse_date(row.date)
    return dday(day, today) if day else ""


def rows_dataframe(rows: list[Row], today: date, category: str | None = None) -> pd.DataFrame:
    """Table for the screen and Excel. With a category, only the columns that fit that category are kept."""
    records = [
        {
            "구분": r.category,
            "항목": r.item,
            "제출 시점": r.when,
            "제출 대상": r.required,
            "날짜": r.date,
            "시간": r.time,
            "D-day": _dday_text(r, today),
            "근거 문장": r.evidence,
            "쪽": r.page,
            "원문 대조": r.status_label,
        }
        for r in rows
        if category is None or r.category == category
    ]
    frame = pd.DataFrame(records, columns=COLUMNS)
    return frame[CATEGORY_COLUMNS[category]] if category else frame


# ---------------------------------------------------------------- Markdown

def _md_line(row: Row, today: date) -> str:
    text = f"- [ ] {row.item}"
    if row.category == "일정":
        when = " ".join(x for x in (row.date or "날짜 미정", row.time) if x)
        left = _dday_text(row, today)
        text += f" — {when}" + (f" ({left})" if left else "")
    if row.category == "제출 서류" and row.required not in ("", "미기재"):
        text += f" ({row.required})"
    mark = "✅" if row.verified else row.status_label
    return f"{text} — 「{row.evidence}」 p.{row.page} {mark}"


def to_markdown(result, today: date | None = None) -> str:
    today = today or now_kst().date()
    lines = [f"# {result.title} — 신청 체크리스트", ""]
    if result.organization:
        lines.append(f"- 공고 기관: {result.organization}")
    lines.append(
        f"- 원문 대조: 항목 {len(result.rows)}개 중 {result.verified_count}개 원문 확인, "
        f"{result.review_count}개 직접 확인 필요"
    )
    lines.append(f"- 만든 때: {result.created_at} · 모델: {result.model} · 처리 시간: {result.seconds:.1f}초")
    lines += ["", "> 「」 안은 공고문 원문 근거, p.N은 쪽 번호예요. ✅가 아닌 항목은 공고문에서 직접 확인하세요.", ""]

    for category in CATEGORIES:
        rows = [r for r in result.rows if r.category == category]
        lines += [f"## {SECTION_TITLES[category]}", ""]
        if not rows:
            lines += ["- 공고문에서 찾은 항목 없음", ""]
            continue
        if category != "제출 서류":
            lines += [_md_line(r, today) for r in rows] + [""]
            continue
        for key, heading in DOCUMENT_GROUPS:
            group = [r for r in rows if (r.when or "미기재") == key]
            if group:
                lines += [f"### {heading}", ""] + [_md_line(r, today) for r in group] + [""]
    return "\n".join(lines).rstrip() + "\n"


# ---------------------------------------------------------------- Excel

_WIDTHS = {"완료": 6, "구분": 13, "항목": 34, "제출 시점": 10, "제출 대상": 10, "날짜": 12,
           "시간": 8, "D-day": 11, "근거 문장": 60, "쪽": 5, "원문 대조": 30}


def to_excel(result, today: date | None = None) -> bytes:
    today = today or now_kst().date()
    table = rows_dataframe(result.rows, today)
    table.insert(0, "완료", "")
    info = pd.DataFrame(
        [
            ("사업명", result.title),
            ("공고 기관", result.organization),
            ("원본 파일", result.source_name),
            ("원문 대조", f"{len(result.rows)}개 중 {result.verified_count}개 확인, {result.review_count}개 직접 확인 필요"),
            ("모델", result.model),
            ("처리 시간(초)", result.seconds),
            ("만든 때", result.created_at),
        ],
        columns=["항목", "내용"],
    )
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        table.to_excel(writer, index=False, sheet_name="체크리스트")
        info.to_excel(writer, index=False, sheet_name="정보")
        sheet = writer.sheets["체크리스트"]
        for number, column in enumerate(table.columns, start=1):
            sheet.column_dimensions[get_column_letter(number)].width = _WIDTHS.get(column, 12)
        for cells in sheet.iter_rows(min_row=2):
            for cell in cells:
                cell.alignment = Alignment(vertical="top", wrap_text=True)
        for cell in sheet[1]:
            cell.font = Font(bold=True)
        sheet.freeze_panes = "B2"
        writer.sheets["정보"].column_dimensions["B"].width = 60
    return buffer.getvalue()


# ---------------------------------------------------------------- Calendar (.ics)

def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _fold(line: str) -> str:
    """RFC 5545: a line is at most 75 bytes. Fold without cutting a multi-byte character (Hangul is 3 bytes) in half."""
    parts, current, size = [], "", 0
    for char in line:
        width = len(char.encode("utf-8"))
        limit = 75 if not parts else 74  # continuation lines lose 1 byte to the leading space
        if size + width > limit:
            parts.append(current)
            current, size = char, width
        else:
            current += char
            size += width
    parts.append(current)
    return "\r\n ".join(parts)


def _utc(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def dated_rows(result) -> list[Row]:
    return [r for r in result.rows if r.category == "일정" and parse_date(r.date)]


def to_ics(result, now: datetime | None = None) -> str:
    """Dated schedule rows → calendar events. Rows with '마감' (deadline) in the item get a reminder one day before."""
    stamp = _utc(now or now_kst())
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//grant-notice-checklist//KO",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{_escape(result.title)}",
    ]
    for row in dated_rows(result):
        day = parse_date(row.date)
        uid = hashlib.sha1(f"{result.title}|{row.item}|{row.date}|{row.time}".encode()).hexdigest()[:20]
        summary = f"{row.item} · {result.title}"
        if not row.verified:
            summary = "[확인 필요] " + summary
        description = f"근거(p.{row.page}): {row.evidence}\n원문 대조: {row.status_label}"
        lines += ["BEGIN:VEVENT", f"UID:{uid}@grant-notice-checklist", f"DTSTAMP:{stamp}"]
        clock = parse_time(row.time)
        if clock:
            start = datetime(day.year, day.month, day.day, *clock, tzinfo=KST)
            lines += [f"DTSTART:{_utc(start)}", f"DTEND:{_utc(start + timedelta(minutes=30))}"]
            trigger = "-P1D"  # same time one day before
        else:
            lines += [f"DTSTART;VALUE=DATE:{day:%Y%m%d}", f"DTEND;VALUE=DATE:{day + timedelta(days=1):%Y%m%d}"]
            trigger = "-PT15H"  # all-day event: 9 a.m. the day before
        lines += [f"SUMMARY:{_escape(summary)}", f"DESCRIPTION:{_escape(description)}"]
        if "마감" in row.item:
            lines += ["BEGIN:VALARM", "ACTION:DISPLAY", f"TRIGGER:{trigger}",
                      f"DESCRIPTION:{_escape('내일 ' + row.item)}", "END:VALARM"]
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(line) for line in lines) + "\r\n"
