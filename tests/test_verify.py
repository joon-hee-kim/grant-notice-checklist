from checklist.schema import Checklist
from checklist.verify import Row, SourceIndex, flatten, is_time_only, locate, normalize, numbers_in, verify_rows

PAGES = [
    "○ 공고일 현재 대표자가 만 39 세 이하인 창업기업\n○ 본점 소재지가 한빛시인 기업",
    "○ 접수 기간: 2027. 1. 5.(화) ~ 1. 26.(화) 24:00 까지\n○ 최종 선정 발표: 2027. 2. 26.(금) 예정\n"
    "○ 사업계획서 1부를 작성하",
    "여 온라인으로 제출합니다.\n○ 개인정보 수집·이용 동의서 1\n부\n붙임 서식 2",
]
INDEX = SourceIndex(PAGES)


def test_normalize_ignores_spaces_line_breaks_and_symbols():
    assert normalize("만 39 세 이하\n(공고일 기준)") == "만39세이하공고일기준"
    assert normalize("① 가나") == "1가나"


def test_found_on_stated_page():
    assert locate(INDEX, "대표자가 만 39세 이하인 창업기업", 1) == ("ok", 1, 100.0)


def test_page_number_is_corrected():
    assert locate(INDEX, "본점 소재지가 한빛시인 기업", 3) == ("page_fixed", 1, 100.0)


def test_quote_running_onto_next_page():
    assert locate(INDEX, "사업계획서 1부를 작성하여 온라인으로 제출", 2) == ("ok", 2, 100.0)


def test_table_cell_split_by_line_break():
    assert locate(INDEX, "개인정보 수집·이용 동의서 1부", 3)[0] == "ok"


def test_slightly_changed_quote_is_partial():
    status, page, score = locate(INDEX, "공고일 현재 대표자가 만 39세 이하의 창업기업", 1)
    assert (status, page) == ("partial", 1)
    assert 90 <= score < 100


def test_made_up_quote_is_not_found():
    status, _, score = locate(INDEX, "청년 창업기업 대표자는 만 34세 이하여야 한다", 1)
    assert status == "not_found"
    assert score < 90


def test_short_or_empty_quote():
    assert locate(INDEX, "필수", 1)[0] == "too_short"
    assert locate(INDEX, "  ", 1)[0] == "empty"


def test_short_date_cell_is_accepted_only_as_an_exact_match():
    index = SourceIndex(["현장밋업\n§ 참가기업 현황 검토\n1/22(금)\n", "제122금고 안내\n"])
    assert locate(index, "1/22(금)", 1) == ("ok", 1, 100.0)  # 4 letters and digits, but 7 characters as written
    assert locate(index, "1/22(금)", 2) == ("page_fixed", 1, 100.0)  # page 2 has '122금' only inside other words
    assert locate(index, "1/23(금)", 1)[0] == "too_short"  # not in the source as written: still not judged
    assert locate(index, "1/22", 1)[0] == "too_short"  # too short even as written


def test_neighbors_are_the_lines_around_a_quote_that_fills_whole_lines():
    first, second, third = [line.strip() for line in PAGES[1].split("\n")]
    assert INDEX.neighbors(second, 2) == (first, [third])
    assert INDEX.neighbors("선정 발표: 2027. 2. 26.(금)", 2) == ("", [])  # starts and stops inside a line
    assert INDEX.neighbors(first, 2) == ("", [second, third])  # nothing before the first line of the page


def test_numbers_in():
    assert numbers_in("2027. 1. 26.(화) 18:00") == {2027, 1, 26, 18, 0}
    assert numbers_in("①2026년 예비창업패키지") == {1, 2026}  # the circled 1 is not a digit of 2026


def test_circled_number_next_to_a_number_does_not_hide_it():
    pages = ["* 예비창업자의 경우, ①2026년 예비창업패키지에 협약체결 한 자에 한하여 신청 가능\n"]
    item, quote = "예비창업자는 2026년 예비창업패키지 협약 체결자", "①2026년 예비창업패키지에 협약체결 한 자"
    assert verify_rows([Row("신청 자격", item, quote, 1, 1)], pages)[0].status == "ok"


def _schedule(date: str, time: str = "") -> Row:
    return Row("일정", "최종 선정 발표", "최종 선정 발표: 2027. 2. 26.(금) 예정", 2, 2, date=date, time=time)


def test_wrong_date_in_item_is_flagged():
    assert verify_rows([_schedule("2027-02-25")], PAGES)[0].status == "number_mismatch"
    assert verify_rows([_schedule("2027-02-26")], PAGES)[0].status == "ok"


def test_24_hour_deadline_matches():
    row = Row("일정", "접수 마감", "1. 26.(화) 24:00 까지", 2, 2, date="2027-01-26", time="24:00")
    assert verify_rows([row], PAGES)[0].status == "ok"


def test_wrong_number_in_condition_is_flagged():
    row = Row("신청 자격", "대표자 만 34세 이하", "대표자가 만 39 세 이하인 창업기업", 1, 1)
    assert verify_rows([row], PAGES)[0].status == "number_mismatch"


# a table as PDF text: the first document name wraps inside its cell ('...각' / '1 부'),
# and the note column of a row comes out as the line after the document name
TABLE = ["필수\n국세 및 지방세 납세증명서 각 \n1 부\n협약일 기준 유효한 것\n필수\n중소기업 확인서 1 부\n"
         "○ 발표 평가: 2027. 2. 16.(화) ~ 2. 18.(목)\n"
         "◦부가가치세 과세표준증명원\n직전 3개년(24/25/26년)\n◦사업계획서\n1\n일반유흥주점업"]


def _document(item: str, evidence: str) -> Row:
    return verify_rows([Row("제출 서류", item, evidence, 1, 1)], TABLE)[0]


def test_quote_cut_at_a_line_break_in_a_table_cell_is_completed():
    for trailing_space in ["", " "]:  # the model's quote may or may not end with the space before the line break
        row = _document("국세 및 지방세 납세증명서 각 1 부", "국세 및 지방세 납세증명서 각" + trailing_space)
        assert (row.status, row.evidence) == ("ok", "국세 및 지방세 납세증명서 각 1 부")


def test_note_column_on_the_next_line_completes_a_quote_when_the_item_repeats_it():
    row = _document("부가가치세 과세표준증명원(직전 3개년(24/25/26년))", "◦부가가치세 과세표준증명원")
    assert (row.status, row.evidence) == ("ok", "◦부가가치세 과세표준증명원 직전 3개년(24/25/26년)")


def test_completing_a_quote_does_not_hide_a_wrong_number():
    row = _document("국세 및 지방세 납세증명서 각 3 부", "국세 및 지방세 납세증명서 각")
    assert (row.status, row.evidence) == ("number_mismatch", "국세 및 지방세 납세증명서 각")


def test_quote_that_stops_inside_a_line_is_not_completed():
    assert _document("국세 및 지방세 납세증명서 각 1 부", "국세 및 지방세").status == "number_mismatch"


def test_note_that_runs_over_two_lines_is_joined_while_the_item_repeats_it():
    first, second = "- 여성대표기업, 장애인 대표기업", "- 임직원 중 다둥이(자녀 2인이상) 부모를 포함한 기업"
    pages = [f"◦ 아래 사항 중 택1\n{first}\n{second}\n해당 증빙\n◦ 기관 추천서\n"]
    item = "해당 증빙(가점: 여성대표기업, 장애인 대표기업 또는 임직원 중 다둥이(자녀 2인이상) 부모를 포함한 기업)"
    row = verify_rows([Row("제출 서류", item, "◦ 아래 사항 중 택1", 1, 1)], pages)[0]
    assert row.status == "ok"  # the 2 of the item is on the second line after the quote
    assert row.evidence == f"◦ 아래 사항 중 택1 {first} {second}"  # '해당 증빙' is not added: the numbers are complete


def test_next_line_that_the_item_does_not_repeat_is_not_used():
    # the line after '중소기업 확인서 1 부' holds 2 and 16, but it is a sentence of its own, not a part of this item
    assert _document("중소기업 확인서 1 부(2월 16일까지)", "중소기업 확인서 1 부").status == "number_mismatch"
    # the '1' after '사업계획서' is the number of the next table row: one character could be in any item by chance
    assert _document("사업계획서 1부", "◦사업계획서").status == "number_mismatch"


def test_bullet_between_a_document_and_its_note_no_longer_blocks_the_note():
    item, quote = "개인정보 수집 및 이용 동의서([붙임1] 지정 양식 준용)", "② 개인정보 수집 및 이용 동의서"
    # a table whose note column starts with a bullet drawn in a symbol font: pdf_text now reads it as '•'
    row = verify_rows([Row("제출 서류", item, quote, 1, 1)], [f"{quote}\n•\n[붙임1] 지정 양식 준용\n"])[0]
    assert (row.status, row.evidence) == ("ok", f"{quote} [붙임1] 지정 양식 준용")
    # read as the letter 'y', as before, the bullet is a line of text between the name and its note
    row = verify_rows([Row("제출 서류", item, quote, 1, 1)], [f"{quote}\ny\n[붙임1] 지정 양식 준용\n"])[0]
    assert row.status == "number_mismatch"


# cells of schedule tables as PDF text: a date with its time of day on the next line, then dates of other steps
CELLS = ["2차 발표심사\n2026.12.21.(월)~22.(화)\n13:00~17:00 예정\n※10분 발표, 5분 질의\n"
         "서류평가\n2027. 2. 5.\n2027. 2. 16. ~ 2. 18.\n온라인 접수 마감\n1. 26.(화) 18:00\n"]


def _step(date: str, time: str, evidence: str) -> Row:
    return verify_rows([Row("일정", "단계", evidence, 1, 1, date=date, time=time)], CELLS)[0]


def test_time_of_day_on_the_next_line_belongs_to_the_date_before_it():
    joined = "2026.12.21.(월)~22.(화) 13:00~17:00 예정"
    start = _step("2026-12-21", "13:00", "2026.12.21.(월)~22.(화)")  # the quote is the date line
    assert (start.status, start.evidence) == ("ok", joined)
    end = _step("2026-12-22", "17:00", "13:00~17:00 예정")  # the quote is the time line
    assert (end.status, end.evidence) == ("ok", joined)


def test_joining_the_time_line_does_not_hide_a_wrong_time():
    assert _step("2026-12-21", "15:00", "2026.12.21.(월)~22.(화)").status == "number_mismatch"


def test_schedule_quote_never_borrows_a_date_from_the_next_line():
    # the next line holds the day the item claims, but it is another step's date
    assert _step("2027-02-16", "", "2027. 2. 5.").status == "number_mismatch"
    # a quote of the step name alone is not completed with the date under it: a date must be in the quote itself
    assert _step("2027-01-26", "18:00", "온라인 접수 마감").status == "number_mismatch"


def test_is_time_only():
    for text in ["13:00~17:00 예정", "18시까지", "오후 2시", "14：00"]:
        assert is_time_only(text), text
    for text in ["2026.12.21.(월)~22.(화)", "1. 26.(화) 18:00", "매월 3~4주차", "17", ""]:
        assert not is_time_only(text), text


# a flow diagram as PDF text: the step names of a row come first, the cells under them follow
FLOW = ["- 합격자는 2차 발표심사 참석 필수\n접수기간\n1차 서류심사\n2차 발표심사\n2026.11.30.(월)~12.11.(금)\n"
        "※구글폼/이메일 모두 제출 필수\n2026.12.16.(수) 14시\n※내 외부 전문가\n"
        "2026.12.21.(월)~22.(화)\n13:00~17:00 예정\n"
        "입주\n오리엔테이션\n결과 발표\n2027.1.1.(금)\n2026.12.28.(월) 오후 예정\n2026.12.23.(수)\n",
        "입주기간 : 2027. 1. 1.~2027. 12. 31.\n"]


def _flow_step(date: str, time: str, evidence: str) -> Row:
    return verify_rows([Row("일정", "단계", evidence, 1, 1, date=date, time=time)], FLOW)[0]


def test_quote_built_from_lines_that_are_apart_is_found_and_shows_the_gap():
    row = _flow_step("2026-12-16", "14:00", "1차 서류심사\n2026.12.16.(수) 14시")
    assert (row.status, row.evidence) == ("ok", "1차 서류심사 … 2026.12.16.(수) 14시")
    # pieces that are next to each other in the source are joined with a space
    row = _flow_step("2026-12-21", "13:00", "2차 발표심사\n2026.12.21.(월)~22.(화)\n13:00~17:00 예정")
    assert (row.status, row.evidence) == ("ok", "2차 발표심사 … 2026.12.21.(월)~22.(화) 13:00~17:00 예정")
    # a piece of fewer than 5 letters and digits counts if it is a whole source line ('입주', '결과 발표')
    row = _flow_step("2026-12-28", "", "입주\n오리엔테이션\n2026.12.28.(월) 오후 예정")
    assert (row.status, row.evidence) == ("ok", "입주 오리엔테이션 … 2026.12.28.(월) 오후 예정")
    assert _flow_step("2026-12-23", "", "결과 발표\n2026.12.23.(수)").status == "ok"


def test_short_piece_must_be_made_of_whole_lines():
    index = SourceIndex(["구분\n비고\n필수\n사업계획서 1부\n"])
    assert index.whole_lines(1, "비고", 0) == 2  # the second line starts after the 2 characters of '구분'
    assert index.whole_lines(1, "비고필수", 0) == 2  # two whole lines in a row
    assert index.whole_lines(1, "고필", 0) == -1  # parts of two lines
    assert index.whole_lines(1, "사업", 0) == -1  # only the start of a line
    assert index.whole_lines(1, "비고", 3) == -1  # nothing at or after position 3


def test_quote_in_pieces_is_not_found_when_a_piece_is_wrong_or_out_of_place():
    for evidence, date in [
        ("1차 서류평가\n2026.12.16.(수) 14시", "2026-12-16"),  # one piece was altered
        ("2026.12.16.(수) 14시\n1차 서류심사", "2026-12-16"),  # the pieces are not in this order in the source
        ("발표\n2026.12.23.(수)", "2026-12-23"),  # a short piece that is only a part of a source line
        ("결과 발표\n2027. 12. 31.", "2027-12-31"),  # the pieces are on two different pages
    ]:
        assert _flow_step(date, "", evidence).status in ("partial", "not_found"), evidence


def test_quote_that_leaves_out_words_inside_a_sentence_is_not_verified():
    # Why a quote is cut into pieces only at its own line breaks and '…', not wherever the source stops matching:
    # this quote leaves out '하지 아니' and so says the opposite. Cut that way, it would pass as two pieces.
    pages = ["- 사업자등록을 하지 아니한 예비창업자는 협약 후 등록\n"]
    row = verify_rows([Row("신청 자격", "사업자등록을 한 예비창업자", "사업자등록을 한 예비창업자", 1, 1)], pages)[0]
    assert not row.verified
    # the price: pieces joined by a space are not recognized (two rows of the third run on real notices)
    assert not _flow_step("2027-01-01", "", "• 입주 2027.1.1.(금)").verified


def test_quote_in_pieces_still_needs_the_numbers_of_the_item():
    assert _flow_step("2026-12-17", "14:00", "1차 서류심사\n2026.12.16.(수) 14시").status == "number_mismatch"


def test_checked_evidence_is_on_one_line_and_checks_the_same_again():
    rows = [_flow_step("2026-12-16", "14:00", "1차 서류심사\n2026.12.16.(수) 14시"),
            _flow_step("2026-12-21", "13:00", "2026.12.21.(월)~22.(화)\n  13:00~17:00 예정")]  # two lines in a row
    assert rows[1].evidence == "2026.12.21.(월)~22.(화) 13:00~17:00 예정"
    again = verify_rows([Row("일정", "단계", row.evidence, 1, 1, date=row.date, time=row.time) for row in rows], FLOW)
    assert [(row.status, row.evidence) for row in again] == [(row.status, row.evidence) for row in rows]


def test_flatten_keeps_one_row_for_an_item_written_twice():
    twice = {"item": "예비 창업자 또는 창업 3년 미만", "page": 1}
    step = {"item": "발표 평가", "time": "", "evidence": "발표 평가 기간", "page": 1}
    rows = flatten(Checklist.model_validate({
        "program_name": "", "organization": "", "exclusions": [], "documents": [],
        "eligibility": [twice | {"evidence": "예비 창업자"}, twice | {"evidence": "또는 창업 3년 미만"}],
        "schedule": [step | {"date": "2027-02-16"}, step | {"date": "2027-02-18"}],
    }))
    assert [(row.item, row.date, row.evidence) for row in rows] == [
        ("발표 평가", "2027-02-16", "발표 평가 기간"),  # the same name with another date is another row
        ("발표 평가", "2027-02-18", "발표 평가 기간"),
        ("예비 창업자 또는 창업 3년 미만", "", "예비 창업자"),  # written twice: the first one is kept
    ]
