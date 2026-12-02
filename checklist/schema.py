"""Checklist structure that the LLM fills in.

The JSON schema of these Pydantic models is passed as-is to Gemini structured output,
so the model returns only JSON that fits this shape.
"""
from typing import Literal

from pydantic import BaseModel, Field

When = Literal["신청 시", "선정 후", "미기재"]
Required = Literal["필수", "해당자", "선택", "미기재"]

EVIDENCE_DESC = "공고문 텍스트에서 글자를 바꾸지 않고 그대로 복사한 근거 구절(한 줄 또는 한 문장 이내)"
PAGE_DESC = "근거가 나온 쪽 번호([p.N] 표시의 N)"


class Condition(BaseModel):
    item: str = Field(description="신청자가 확인할 조건을 짧게 쓴 것")
    evidence: str = Field(description=EVIDENCE_DESC)
    page: int = Field(description=PAGE_DESC)


class Document(BaseModel):
    item: str = Field(description="제출할 서류 이름. 발급일·유효기간 같은 조건이 붙어 있으면 괄호로 함께 적는다")
    when: When = Field(description="제출 시점")
    required: Required = Field(description="제출 대상")
    evidence: str = Field(description=EVIDENCE_DESC)
    page: int = Field(description=PAGE_DESC)


class ScheduleItem(BaseModel):
    item: str = Field(description="일정 이름(예: 접수 마감, 최종 선정 발표)")
    date: str = Field(description="YYYY-MM-DD. 날짜가 정해지지 않았으면 빈 문자열")
    time: str = Field(description="HH:MM(24시간). 시각이 없으면 빈 문자열")
    evidence: str = Field(description=EVIDENCE_DESC)
    page: int = Field(description=PAGE_DESC)


class Checklist(BaseModel):
    program_name: str = Field(description="공고문 제목의 사업명. 없으면 빈 문자열")
    organization: str = Field(description="공고한 기관. 없으면 빈 문자열")
    eligibility: list[Condition] = Field(description="신청 자격")
    exclusions: list[Condition] = Field(description="지원 제외 대상")
    documents: list[Document] = Field(description="제출 서류")
    schedule: list[ScheduleItem] = Field(description="일정")
