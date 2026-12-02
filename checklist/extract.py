"""Extract the checklist from the notice text with the Gemini API."""
import time
from pathlib import Path

from google import genai
from google.genai import errors, types
from pydantic import ValidationError

from .schema import Checklist

# Models are tried in order; if one is unavailable (overloaded, no access, free quota used up, ...) or its response
# breaks the format, the next one is tried. Google AI Studio's Rate limit page shows the models and quotas of your key.
DEFAULT_MODELS = ["gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]
TIMEOUT_MS = 180_000

SYSTEM_PROMPT = """\
너는 한국 정부·공공기관 지원사업 공고문을 읽고, 신청을 준비하는 사람이 쓸 체크리스트를 만드는 도우미다.
입력은 공고문 PDF에서 뽑은 텍스트이고, 각 쪽 앞에 [p.쪽번호] 표시가 있다.

반드시 지킬 것
1. 공고문에 적힌 내용만 쓴다. 공고문에 없는 조건·서류·날짜를 추측하거나 일반 상식으로 채우지 않는다.
2. 모든 항목에 evidence(근거)를 단다. evidence는 공고문 텍스트에서 글자를 바꾸지 않고 그대로 복사한
   연속된 구절이다. 요약하거나 고쳐 쓰지 않는다. 한 줄 또는 한 문장 안에서 항목을 뒷받침하는 부분만
   짧게(대략 15~80자) 고른다. 표 칸 안에서 줄이 바뀐 글은 끊지 말고 이어서 복사한다.
   item에 숫자(나이, 기간, 날짜, 부수 등)를 적었으면 그 숫자가 evidence에도 들어 있어야 한다.
3. page에는 evidence가 나온 쪽의 [p.N] 번호 N을 적는다.
4. item은 신청자가 확인하거나 준비할 단위로 짧게 쓴다. 한 문장에 요건이 여러 개 섞여 있으면 나눈다.
   짧게 쓰더라도 조건의 범위를 정하는 말(예: '신청일 기준', '최근 3년간', '동일 사업으로')은 빼지 않는다.
5. 신청 자격·제외 대상에 각주(*, ※)나 '단,'으로 붙은 조건과 예외도 빠뜨리지 않는다.
   본문 item에 합치지 말고 별도 item으로 적고, 그 각주·단서 문장을 evidence로 단다.
   예외는 item을 '예외:'로 시작한다. 예: '예외: 채무조정합의서를 체결한 경우는 신청 가능'
6. 공고문에 나온 순서대로 쓰고, 같은 내용이 여러 번 나오면 한 번만 쓴다.
7. 해당 내용이 공고문에 없으면 빈 목록으로 둔다.

분류 기준
- eligibility(신청 자격): 신청할 수 있는 대상과 조건(업력, 나이, 소재지, 업종, 기업 형태 등)
- exclusions(지원 제외 대상): 신청할 수 없거나 선정에서 제외되는 경우
- documents(제출 서류): 제출해야 하는 서류. 가점이나 우대를 받으려고 내는 증빙 서류도 적는다.
  서류에 붙은 조건(발급일, 유효기간, 지정 양식 등. 표의 비고 칸이나 바로 아래 각주에 적힌 것 포함)은
  item에 괄호로 함께 적고, evidence는 서류명부터 그 조건까지 이어서 복사한다.
  예: 주민등록등본(최근 3개월 이내 발급분)
  가점용 서류는 어떤 가점인지 괄호로 적는다. 예: 여성기업 확인서(가점: 여성 대표 기업)
  when: 신청할 때 내면 '신청 시', 선정·협약 단계에서 내면 '선정 후', 알 수 없으면 '미기재'.
  required: 모두 내야 하면 '필수', 특정 조건에 해당하는 신청자만 내면(가점용 서류 포함) '해당자',
  선택이면 '선택', 알 수 없으면 '미기재'.
- schedule(일정): 접수 시작, 접수 마감, 평가, 발표, 협약 같은 진행 단계와 그 날짜.
  date: YYYY-MM-DD(공고문에 연도가 빠져 있으면 공고문에 나온 연도를 쓴다). 정해지지 않았으면 빈 문자열.
  'N월 중', '매월 3주차', '추후 공지'처럼 날짜가 하나로 정해지지 않은 단계도 빼지 말고 적되,
  날짜를 지어내지 말고 date를 빈 문자열로 둔다.
  time: 시각이 적혀 있으면 HH:MM(24시간), 없으면 빈 문자열.
  접수 기간, 평가 기간처럼 시작과 끝이 있는 단계는 모두 시작과 끝을 따로 적고, item 끝에 '시작', '종료'를
  붙인다(접수는 '접수 시작', '접수 마감'). 예: 발표 평가 시작, 발표 평가 종료
  마감이 둘 이상이면(예: 온라인 신청 마감과 서류 제출 마감) 각각 적는다.
- program_name: 공고문 제목의 사업명. organization: 공고한 기관. 없으면 빈 문자열.
"""

USER_PROMPT = "다음 공고문으로 신청 체크리스트를 만들어 줘.\n\n{text}"


class ExtractError(Exception):
    """Extraction error that can be shown to the user as-is."""


def parse_models(setting: str | None) -> list[str]:
    """Turn a setting like 'model1, model2' into a list. The default list if empty."""
    models = [m.strip() for m in (setting or "").split(",") if m.strip()]
    return models or list(DEFAULT_MODELS)


def skip_note(model: str, reason: str, started: float) -> str:
    """One line about a model that was skipped: why, and how many seconds it took to fail."""
    return f"{model}: {reason} ({time.perf_counter() - started:.1f}초)"


def extract_with_gemini(prompt_text: str, api_key: str | None, models: list[str]) -> tuple[Checklist, str, list[str]]:
    """Return the checklist, the model that actually answered, and a note for each model skipped before it."""
    if not api_key:
        raise ExtractError("Gemini API 키가 없어요. GEMINI_API_KEY를 설정해 주세요.")

    client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=TIMEOUT_MS))
    config = types.GenerateContentConfig(
        system_instruction=SYSTEM_PROMPT,
        response_mime_type="application/json",
        response_json_schema=Checklist.model_json_schema(),
    )
    contents = USER_PROMPT.format(text=prompt_text)

    failures = []
    for model in models:
        started = time.perf_counter()  # timed per model, so that a slow failure shows up in that model's note
        try:
            response = client.models.generate_content(model=model, contents=contents, config=config)
        except errors.APIError as exc:
            failures.append(skip_note(model, f"{exc.code} {exc.status or ''} {exc.message or ''}".rstrip(), started))
            continue
        except Exception as exc:  # network error, timeout, etc.
            failures.append(skip_note(model, f"{type(exc).__name__}: {exc}", started))
            continue
        try:
            return Checklist.model_validate_json(response.text or ""), model, failures
        except ValidationError as exc:
            failures.append(skip_note(model, f"응답이 체크리스트 형식에 맞지 않음({exc.error_count()}곳)", started))

    raise ExtractError("체크리스트를 만들지 못했어요. 모델별 오류:\n" + "\n".join(f"- {note}" for note in failures))


def extract_from_mock(path: str | Path) -> tuple[Checklist, str, list[str]]:
    """Use a saved response (JSON) instead of the API. For tests."""
    text = Path(path).read_text(encoding="utf-8")
    return Checklist.model_validate_json(text), "mock", []
