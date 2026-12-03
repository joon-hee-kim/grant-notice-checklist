"""API server: uvicorn api:app   (the `app` object in this file, api.py)

POST /runs        upload a notice PDF: the pipeline runs on it, and the result is saved and returned as JSON
GET  /runs        saved runs, newest first, without their rows
GET  /runs/{id}   one saved run with its rows
GET  /health      {"status": "ok"}: a quick check that the server is up

FastAPI builds a page from this file where every endpoint can be tried in the browser: http://127.0.0.1:8000/docs
"""
import os
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi import Path as PathParam  # describes a value in the URL; pathlib's Path above is a file path
from pydantic import BaseModel

from checklist import store
from checklist.extract import ExtractError, parse_models
from checklist.pdf_text import PdfError
from checklist.pipeline import run

ROOT = Path(__file__).parent
API_KEY = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
MODELS = parse_models(os.environ.get("GEMINI_MODEL"))
MOCK_PATH = os.environ.get("CHECKLIST_MOCK")  # response JSON to use instead of the API (tests, trying it out)
DB_PATH = Path(os.environ.get("CHECKLIST_DB") or ROOT / "data" / "checklist.db")
MAX_MB = 20  # the same limit as the web app (app.py)
MAX_BYTES = MAX_MB * 1024 * 1024
MAX_INT = 2**63 - 1  # the largest whole number SQLite can hold; sqlite3 raises an error for a larger one


# The shape of the JSON that goes out. FastAPI drops anything that is not listed here, checks the types,
# and shows these shapes on the /docs page.
class RowOut(BaseModel):
    """One checklist row, with the same fields as a row of result.json."""

    category: str
    item: str
    evidence: str
    page: int
    model_page: int
    when: str
    required: str
    date: str
    time: str
    status: str
    score: float
    status_label: str


class RunSummary(BaseModel):
    """One saved run without its rows."""

    id: int
    notice_id: int  # runs of the same PDF file share this number
    sha256: str  # hash of the PDF file
    source_name: str
    program_name: str
    organization: str
    model: str
    seconds: float
    pages: int
    chars: int
    created_at: str
    skipped: list[str]
    items: int  # number of rows
    verified: int
    needs_review: int


class RunDetail(RunSummary):
    """One saved run with its rows: everything in result.json, plus the ids and the counts."""

    rows: list[RowOut]


app = FastAPI(
    title="Grant Notice Checklist API",
    description="Grant notice PDF → application checklist with evidence quotes and a source check. Runs are saved.",
)


# The endpoints are plain `def`, not `async def`, on purpose. FastAPI runs a plain function in a worker thread,
# so a run that waits several seconds for the model does not keep the server from answering other requests.
@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/runs", response_model=RunDetail, status_code=201)
def create_run(file: Annotated[UploadFile, File(description="The notice PDF")]) -> dict:
    """Upload a notice PDF. The pipeline runs on it; the result is saved and returned (201 Created).

    Errors: 400 the file cannot be read as a PDF with text · 413 the file is over 20 MB ·
    500 the server has no API key · 502 no model gave a usable answer.
    """
    if not API_KEY and not MOCK_PATH:
        raise HTTPException(500, "서버에 Gemini API 키가 설정되지 않았어요. GEMINI_API_KEY 환경 변수를 확인해 주세요.")
    # The upload is already on the server by now (anything over 1 MB is kept in a temporary file, not in memory).
    # Reading one byte more than the limit is enough to tell that a file is too large without loading all of it.
    pdf_bytes = file.file.read(MAX_BYTES + 1)
    if len(pdf_bytes) > MAX_BYTES:
        raise HTTPException(413, f"{MAX_MB}MB가 넘는 파일은 올릴 수 없어요.")
    try:
        result = run(pdf_bytes, file.filename or "notice.pdf", api_key=API_KEY, models=MODELS, mock_path=MOCK_PATH)
    except PdfError as exc:  # not a PDF, password-protected, scanned, too many pages: the sender has to change the file
        raise HTTPException(400, str(exc)) from exc
    except ExtractError as exc:  # the service behind this server (the Gemini API) failed: 502 Bad Gateway
        raise HTTPException(502, str(exc)) from exc
    # The database is opened only now, after the slow call to the model, so it is never held open while waiting.
    with store.open_db(DB_PATH) as db:
        run_id = store.save_run(db, result, pdf_bytes)
        return store.get_run(db, run_id)  # read back from the database: the response is what was really saved


@app.get("/runs", response_model=list[RunSummary])
def list_runs(
    limit: Annotated[int, Query(ge=1, le=100, description="How many runs to return")] = 20,
    offset: Annotated[int, Query(ge=0, le=MAX_INT, description="How many of the newest runs to skip")] = 0,
) -> list[dict]:
    """Saved runs, newest first, without their rows. Page through them with `limit` and `offset`."""
    with store.open_db(DB_PATH) as db:
        return store.list_runs(db, limit, offset)


@app.get("/runs/{run_id}", response_model=RunDetail)
def read_run(run_id: Annotated[int, PathParam(ge=1, le=MAX_INT)]) -> dict:
    """One saved run with its rows. 404 if there is no run with this id."""
    with store.open_db(DB_PATH) as db:
        saved = store.get_run(db, run_id)
    if saved is None:
        raise HTTPException(404, f"{run_id}번 실행 기록이 없어요.")
    return saved
