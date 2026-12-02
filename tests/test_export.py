import io
from datetime import date, datetime

import openpyxl

from checklist.dates import KST
from checklist.export import CATEGORY_COLUMNS, rows_dataframe, to_excel, to_ics, to_markdown

TODAY = date(2026, 11, 25)


def test_markdown_has_sections_and_flags(sample_result):
    text = to_markdown(sample_result, TODAY)
    for heading in ["## 일정", "## 신청 자격", "## 지원 제외 대상", "### 신청 시", "### 선정 후"]:
        assert heading in text
    assert "- [ ] 접수 마감 — 2027-01-26 18:00 (D-62)" in text
    assert "「청년 창업기업 대표자는 만 34세 이하여야 한다」 p.1 ❌ 원문에 없음" in text
    assert "21개 중 18개 원문 확인, 3개 직접 확인 필요" in text


def test_category_table_columns(sample_result):
    table = rows_dataframe(sample_result.rows, TODAY, "제출 서류")
    assert list(table.columns) == CATEGORY_COLUMNS["제출 서류"]
    assert len(table) == 6


def test_excel_opens_with_all_rows(sample_result):
    book = openpyxl.load_workbook(io.BytesIO(to_excel(sample_result, TODAY)))
    sheet = book["체크리스트"]
    assert [c.value for c in sheet[1]][:3] == ["완료", "구분", "항목"]
    assert sheet.max_row == 1 + len(sample_result.rows)
    assert "정보" in book.sheetnames


def test_ics_events_alarm_and_line_length(sample_result):
    ics = to_ics(sample_result, now=datetime(2026, 11, 25, 9, 0, tzinfo=KST))
    assert ics.startswith("BEGIN:VCALENDAR\r\n") and ics.endswith("END:VCALENDAR\r\n")
    assert ics.count("BEGIN:VEVENT") == 6  # 7 schedule items; the one with no date (agreement signing) is left out
    assert "DTSTART:20270126T090000Z" in ics  # 18:00 (Korea) = 09:00 (UTC)
    assert "DTSTART;VALUE=DATE:20270105" in ics
    assert ics.count("BEGIN:VALARM") == 1  # only the deadline ('마감') gets a reminder
    assert all(len(line.encode("utf-8")) <= 75 for line in ics.split("\r\n"))
    unfolded = ics.replace("\r\n ", "")
    assert "SUMMARY:접수 마감 · 2027년 한빛시 청년 창업기업 성장지원사업" in unfolded
    assert "SUMMARY:[확인 필요] 최종 선정 발표" in unfolded
