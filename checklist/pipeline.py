"""One PDF → checklist result. Shared by the web app (app.py) and the command line (cli.py)."""
import time
from dataclasses import asdict, dataclass, field

from .dates import now_kst
from .extract import extract_from_mock, extract_with_gemini, parse_models
from .pdf_text import PdfError, extract_pages, looks_scanned, to_prompt_text
from .verify import Row, flatten, verify_rows


@dataclass
class Result:
    source_name: str
    program_name: str
    organization: str
    model: str
    seconds: float  # time taken to read the PDF, call the LLM, and run the source check
    pages: int
    chars: int
    created_at: str  # Korea time, 'YYYY-MM-DD HH:MM'
    rows: list[Row] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)  # models tried before `model`, each with why it failed

    @property
    def title(self) -> str:
        return self.program_name or self.source_name

    @property
    def verified_count(self) -> int:
        return sum(row.verified for row in self.rows)

    @property
    def review_count(self) -> int:
        return len(self.rows) - self.verified_count

    def to_dict(self) -> dict:
        data = asdict(self)
        for row, saved in zip(self.rows, data["rows"]):
            saved["status_label"] = row.status_label
        return data


def run(
    pdf_bytes: bytes,
    source_name: str,
    *,
    api_key: str | None = None,
    models: list[str] | None = None,
    mock_path: str | None = None,
) -> Result:
    started = time.perf_counter()
    pages = extract_pages(pdf_bytes)
    if looks_scanned(pages):
        raise PdfError("PDF에서 글자를 거의 찾지 못했어요. 스캔한 이미지 PDF는 아직 지원하지 않아요.")
    if mock_path:
        checklist, model, skipped = extract_from_mock(mock_path)
    else:
        checklist, model, skipped = extract_with_gemini(to_prompt_text(pages), api_key, models or parse_models(None))
    rows = verify_rows(flatten(checklist), pages)
    return Result(
        source_name=source_name,
        program_name=checklist.program_name.strip(),
        organization=checklist.organization.strip(),
        model=model,
        seconds=round(time.perf_counter() - started, 2),
        pages=len(pages),
        chars=sum(len(p) for p in pages),
        created_at=now_kst().strftime("%Y-%m-%d %H:%M"),
        rows=rows,
        skipped=skipped,
    )
