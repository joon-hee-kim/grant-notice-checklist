"""Script that regenerates the fictional demo notice (samples/sample_notice.pdf).

The notice is fictional (no real program or agency) and written in Korean, like the notices the tool reads.
Like an HWP file saved as a PDF, it mixes paragraphs and tables, and its 3 pages make the page numbers meaningful.

Requires: python-docx (pip install python-docx), LibreOffice (soffice), a Korean font
Run: python samples/make_sample_pdf.py
"""
import shutil
import subprocess
import tempfile
from pathlib import Path

from docx import Document
from docx.enum.text import WD_BREAK
from docx.oxml.ns import qn
from docx.shared import Pt

HERE = Path(__file__).parent
FONT = "Noto Sans CJK KR"
NOTICE = "※ 이 문서는 도구 시연용으로 만든 가상 공고문입니다. 실제 사업·기관과 관계없습니다."

PAGE_1 = [
    ("p", "한빛시 공고 제2027-001호"),
    ("h", "2027년 한빛시 청년 창업기업 성장지원사업 참여기업 모집 공고"),
    ("p", "지역 청년 창업기업의 초기 성장을 돕기 위해 「2027년 한빛시 청년 창업기업 성장지원사업」에 "
          "참여할 기업을 다음과 같이 모집합니다."),
    ("p", "2027. 1. 4.  한빛시장"),
    ("h", "1. 사업 개요"),
    ("p", "○ 지원 규모: 20개사 내외, 기업당 최대 3,000만 원(사업비의 80% 이내)"),
    ("p", "○ 지원 내용: 시제품 제작, 마케팅, 지식재산권 출원 비용"),
    ("p", "○ 사업 기간: 협약일부터 2027. 11. 30.까지"),
    ("h", "2. 신청 자격(아래 요건을 모두 충족하는 기업)"),
    ("p", "○ 공고일 현재 대표자가 만 39세 이하인 창업기업"),
    ("p", "○ 공고일 기준 업력 7년 이내 기업(개인사업자는 사업자등록증상 개업일, "
          "법인사업자는 법인등기부등본상 회사성립일 기준)"),
    ("p", "○ 본점 또는 주사업장 소재지가 한빛시인 기업"),
]
PAGE_2 = [
    ("h", "3. 지원 제외 대상"),
    ("p", "○ 국세 또는 지방세를 체납 중인 기업"),
    ("p", "○ 금융기관 등으로부터 채무불이행으로 규제 중인 기업"),
    ("p", "○ 동일 과제로 다른 정부지원사업에 선정되어 지원받고 있는 기업"),
    ("p", "○ 휴업 또는 폐업 중인 기업"),
    ("h", "4. 신청 방법 및 일정"),
    ("p", "○ 접수 기간: 2027. 1. 5.(화) ~ 1. 26.(화) 18:00까지"),
    ("p", "○ 접수 방법: 한빛시 창업지원센터 누리집 온라인 접수(우편·방문 접수 불가)"),
    ("p", "○ 서류 평가 결과 발표: 2027. 2. 9.(화) 예정"),
    ("p", "○ 발표 평가: 2027. 2. 16.(화) ~ 2. 18.(목)"),
    ("p", "○ 최종 선정 발표: 2027. 2. 26.(금) 예정"),
    ("p", "○ 협약 체결: 2027. 3월 중(추후 안내)"),
    ("p", "※ 일정은 사정에 따라 바뀔 수 있으며, 바뀌면 누리집에 공지합니다."),
]
DOCS_ON_APPLY = [
    ("구분", "서류명", "비고"),
    ("필수", "사업계획서 1부", "붙임 서식 1"),
    ("필수", "개인정보 수집·이용 동의서 1부", "붙임 서식 2"),
    ("필수", "사업자등록증명원 1부", "공고일 이후 발급분"),
    ("해당자", "가점 증빙서류", "가점 항목에 해당하는 기업만 제출"),
]
DOCS_AFTER = [
    ("구분", "서류명", "비고"),
    ("필수", "국세 및 지방세 납세증명서 각 1부", "협약일 기준 유효한 것"),
    ("필수", "중소기업 확인서 1부", ""),
]


def set_font(style) -> None:
    style.font.name = FONT
    style.font.size = Pt(10.5)
    style.element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), FONT)


def add_blocks(doc, blocks) -> None:
    for kind, text in blocks:
        paragraph = doc.add_paragraph()
        run = paragraph.add_run(text)
        if kind == "h":
            run.bold = True
            run.font.size = Pt(12.5)


def add_table(doc, rows) -> None:
    table = doc.add_table(rows=0, cols=3)
    table.style = "Table Grid"
    for values in rows:
        cells = table.add_row().cells
        for cell, value in zip(cells, values):
            cell.text = value


def page_break(doc) -> None:
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)


def build(path: Path) -> None:
    doc = Document()
    set_font(doc.styles["Normal"])
    footer = doc.sections[0].footer.paragraphs[0]
    footer.text = "시연용 가상 공고문 · 실제 사업이 아닙니다"

    notice = doc.add_paragraph().add_run(NOTICE)
    notice.bold = True
    add_blocks(doc, PAGE_1)
    page_break(doc)
    add_blocks(doc, PAGE_2)
    page_break(doc)
    add_blocks(doc, [("h", "5. 제출 서류"), ("p", "가. 신청 시 제출 서류")])
    add_table(doc, DOCS_ON_APPLY)
    add_blocks(doc, [("p", "나. 선정 후 제출 서류(협약 전 제출)")])
    add_table(doc, DOCS_AFTER)
    add_blocks(doc, [("h", "6. 문의처"), ("p", "○ 한빛시 창업지원센터 창업지원팀(가상) 전화 000-000-0000")])
    doc.save(path)


def main() -> None:
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        raise SystemExit("LibreOffice(soffice)가 필요해요.")
    with tempfile.TemporaryDirectory() as tmp:
        docx_path = Path(tmp) / "sample_notice.docx"
        build(docx_path)
        subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", tmp, str(docx_path)],
                       check=True, capture_output=True)
        shutil.copy(Path(tmp) / "sample_notice.pdf", HERE / "sample_notice.pdf")
    print(f"만듦: {HERE / 'sample_notice.pdf'}")


if __name__ == "__main__":
    main()
