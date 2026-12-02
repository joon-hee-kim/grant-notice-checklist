"""Web app: streamlit run app.py"""
import os
import re
from pathlib import Path

import streamlit as st

from checklist.dates import today_kst
from checklist.export import dated_rows, rows_dataframe, to_excel, to_ics, to_markdown
from checklist.extract import ExtractError, parse_models
from checklist.pdf_text import PdfError
from checklist.pipeline import Result, run
from checklist.verify import CATEGORIES

ROOT = Path(__file__).parent
SAMPLE_PDF = ROOT / "samples" / "sample_notice.pdf"
MAX_MB = 20


def setting(name: str) -> str | None:
    """Read a setting from the environment first, then from .streamlit/secrets.toml."""
    value = os.environ.get(name)
    if value:
        return value
    try:
        return st.secrets.get(name)
    except Exception:  # there is no secrets.toml
        return None


API_KEY = setting("GEMINI_API_KEY")
MODELS = tuple(parse_models(setting("GEMINI_MODEL")))
MOCK_PATH = os.environ.get("CHECKLIST_MOCK")  # tests only: response JSON to use instead of the API
REPO_URL = setting("REPO_URL")


@st.cache_data(ttl=60 * 60 * 24, max_entries=200, show_spinner=False)
def cached_run(pdf_bytes: bytes, source_name: str, models: tuple[str, ...], mock_path: str | None) -> Result:
    """The API is not called again for the same PDF within a day (saves the free quota)."""
    return run(pdf_bytes, source_name, api_key=API_KEY, models=list(models), mock_path=mock_path)


def file_stem(text: str) -> str:
    return re.sub(r'[\\/:*?"<>|\s]+', "_", text).strip("_")[:60] or "checklist"


def show_result(result: Result) -> None:
    today = today_kst()
    st.divider()
    st.subheader(result.title)
    meta = [result.organization, f"{result.pages}쪽", f"모델 {result.model}",
            f"처리 {result.seconds:.1f}초({result.created_at} 실행)"]
    st.caption(" · ".join(m for m in meta if m))
    if result.skipped:
        st.caption("먼저 시도한 모델이 응답하지 못해 다음 모델로 넘어갔어요.\n\n"
                   + "\n".join(f"- {note}" for note in result.skipped))

    total, verified, review = st.columns(3)
    total.metric("항목", f"{len(result.rows)}개")
    verified.metric("원문 확인", f"{result.verified_count}개")
    review.metric("직접 확인 필요", f"{result.review_count}개")
    if result.review_count:
        st.warning("원문 대조 칸이 ⚠️·❌·❓인 항목은 근거가 원문과 다르거나 원문에서 찾지 못한 항목이에요. "
                   "공고문에서 직접 확인해 주세요.")

    tabs = st.tabs(CATEGORIES + ["전체"])
    for tab, category in zip(tabs, CATEGORIES + [None]):
        with tab:
            table = rows_dataframe(result.rows, today, category)
            if table.empty:
                st.info("공고문에서 찾은 항목이 없어요.")
                continue
            table.insert(0, "완료", False)
            # conditions are long sentences, so a wide column; normal width in the tables with many columns
            item_width = "large" if category in ("신청 자격", "지원 제외 대상") else "medium"
            st.data_editor(
                table,
                hide_index=True,
                disabled=[c for c in table.columns if c != "완료"],
                key=f"table-{category}-{result.created_at}-{result.source_name}",
                column_config={
                    "완료": st.column_config.CheckboxColumn(width="small"),
                    "구분": st.column_config.TextColumn(width=120),  # fits the longest name, '지원 제외 대상'
                    "항목": st.column_config.TextColumn(width=item_width),
                    "근거 문장": st.column_config.TextColumn(width="large"),
                    "쪽": st.column_config.NumberColumn(width="small", format="%d"),
                    "원문 대조": st.column_config.TextColumn(width="medium"),
                },
            )

    st.markdown("**내려받기**")
    md_col, xlsx_col, ics_col = st.columns(3)
    stem = file_stem(result.title)
    md_col.download_button("체크리스트(.md)", to_markdown(result, today),
                           file_name=f"{stem}_체크리스트.md", mime="text/markdown")
    xlsx_col.download_button("표(.xlsx)", to_excel(result, today), file_name=f"{stem}_체크리스트.xlsx",
                             mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    if dated_rows(result):
        ics_col.download_button("일정 캘린더(.ics)", to_ics(result),
                                file_name=f"{stem}_일정.ics", mime="text/calendar")
    else:
        ics_col.caption("날짜가 정해진 일정이 없어요.")


st.set_page_config(page_title="지원사업 공고 체크리스트", page_icon="📋", layout="wide")
st.title("📋 지원사업 공고 체크리스트")
st.markdown(
    "공고문 PDF를 올리면 **신청 자격 · 지원 제외 대상 · 제출 서류 · 일정**을 체크리스트로 정리해요. "
    "항목마다 공고문 원문 근거와 쪽 번호를 붙이고, 그 근거가 **실제로 원문에 있는지 코드로 대조**해서 "
    "AI가 잘못 옮긴 항목을 따로 표시해요."
)
st.caption("올린 PDF의 텍스트는 Google Gemini API로 전송돼요. 공개된 공고문만 올려 주세요. "
           "스캔(이미지) PDF와 HWP 파일은 아직 지원하지 않아요(HWP는 PDF로 저장해서 올려 주세요).")
if MOCK_PATH:
    st.warning("테스트용 모의 응답 모드예요(CHECKLIST_MOCK). 화면의 결과는 실제 AI 결과가 아니에요.")

upload_col, sample_col = st.columns([3, 1], vertical_alignment="bottom")
uploaded = upload_col.file_uploader("공고문 PDF", type=["pdf"])
sample_clicked = sample_col.button("예시 공고로 해 보기", key="sample",
                                   help="시연용으로 만든 가상 공고문(3쪽)으로 실행해요")

source = None
if sample_clicked:
    source = (SAMPLE_PDF.read_bytes(), "예시 공고(가상)")
elif uploaded is not None:
    if uploaded.size > MAX_MB * 1024 * 1024:
        st.error(f"{MAX_MB}MB가 넘는 파일은 올릴 수 없어요.")
    elif st.button("체크리스트 만들기", type="primary", key="run"):
        source = (uploaded.getvalue(), uploaded.name)

if source:
    if not API_KEY and not MOCK_PATH:
        st.error("Gemini API 키가 설정되지 않았어요. README의 'How to run'대로 GEMINI_API_KEY를 넣어 주세요.")
    else:
        with st.spinner("공고문을 읽고 체크리스트를 만드는 중이에요. 보통 10~60초 걸려요."):
            try:
                st.session_state["result"] = cached_run(source[0], source[1], MODELS, MOCK_PATH)
            except (PdfError, ExtractError) as exc:
                st.session_state.pop("result", None)
                st.error(str(exc))

if st.session_state.get("result"):
    show_result(st.session_state["result"])

st.divider()
footer = "근거 대조 방식과 한계는 README에 정리돼 있어요."
if REPO_URL:
    footer += f" · [GitHub]({REPO_URL})"
st.caption(footer)
