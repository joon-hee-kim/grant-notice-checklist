import hashlib

import pymupdf
import pytest
from fastapi.testclient import TestClient

import api
from checklist.extract import ExtractError
from conftest import MOCK_JSON, SAMPLE_PDF


@pytest.fixture
def client(tmp_path, monkeypatch):
    """A client that calls the server in-process. Runs go to a database file of their own and the answers come
    from the mock response, so no test reaches the real API or data/checklist.db, whatever is set in the shell."""
    monkeypatch.setattr(api, "DB_PATH", tmp_path / "test.db")
    monkeypatch.setattr(api, "MOCK_PATH", str(MOCK_JSON))
    monkeypatch.setattr(api, "API_KEY", None)
    return TestClient(api.app)


def upload(client, pdf_bytes: bytes | None = None, name: str = "sample_notice.pdf"):
    """POST /runs with a file, the way a browser form or `curl -F file=@...` sends it."""
    content = SAMPLE_PDF.read_bytes() if pdf_bytes is None else pdf_bytes
    return client.post("/runs", files={"file": (name, content, "application/pdf")})


def other_pdf() -> bytes:
    """A second PDF with enough text to be read. The quotes of the mock response are not in it."""
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 100), "Another notice, made for the tests. " * 3)
    return doc.tobytes()


def test_health(client):
    response = client.get("/health")
    assert (response.status_code, response.json()) == (200, {"status": "ok"})


def test_upload_is_run_saved_and_returned(client, sample_result):
    response = upload(client)
    assert response.status_code == 201
    body = response.json()
    assert (body["id"], body["items"], body["verified"], body["needs_review"]) == (1, 21, 18, 3)
    assert body["sha256"] == hashlib.sha256(SAMPLE_PDF.read_bytes()).hexdigest()
    # Same PDF and same mock response as the sample_result fixture, so everything but the clock must be equal:
    # the JSON of the API has every field of result.json.
    expected = sample_result.to_dict()
    differs_per_run = {"seconds", "created_at"}
    assert {key: body[key] for key in expected if key not in differs_per_run} == {
        key: value for key, value in expected.items() if key not in differs_per_run
    }
    assert differs_per_run <= body.keys()
    assert client.get("/runs/1").json() == body  # reading the saved run gives the same JSON again


def test_list_is_newest_first_and_leaves_out_the_rows(client):
    assert client.get("/runs").json() == []
    for _ in range(3):
        upload(client)
    listed = client.get("/runs").json()
    assert [run["id"] for run in listed] == [3, 2, 1]
    assert "rows" not in listed[0] and listed[0]["items"] == 21
    assert [run["id"] for run in client.get("/runs", params={"limit": 1, "offset": 1}).json()] == [2]
    for limit in (0, 101):  # FastAPI checks the range (1 to 100) itself
        assert client.get("/runs", params={"limit": limit}).status_code == 422
    for offset in (-1, 2**63):  # below zero, or too large a number for SQLite: turned away, not a crash
        assert client.get("/runs", params={"offset": offset}).status_code == 422


def test_same_pdf_under_another_name_is_the_same_notice(client):
    first = upload(client).json()
    renamed = upload(client, name="공고문(최종).pdf").json()
    other = upload(client, other_pdf()).json()
    assert (first["notice_id"], renamed["notice_id"], other["notice_id"]) == (1, 1, 2)
    assert first["sha256"] == renamed["sha256"] != other["sha256"]
    assert renamed["source_name"] == "공고문(최종).pdf"
    assert (other["items"], other["verified"]) == (21, 0)  # the mock answer's quotes are not in the other PDF


def test_file_that_is_not_a_pdf_is_400_and_nothing_is_saved(client):
    response = upload(client, b"not a pdf", name="notes.txt")
    assert response.status_code == 400
    assert "PDF 파일을 열 수 없어요" in response.json()["detail"]
    assert client.get("/runs").json() == []


def test_file_over_the_size_limit_is_413(client, monkeypatch):
    monkeypatch.setattr(api, "MAX_BYTES", 1000)  # the sample PDF is larger than this
    response = upload(client)
    assert response.status_code == 413
    assert client.get("/runs").json() == []


def test_run_that_does_not_exist_is_404(client):
    response = client.get("/runs/7")
    assert (response.status_code, response.json()) == (404, {"detail": "7번 실행 기록이 없어요."})
    assert client.get("/runs/abc").status_code == 422  # not a number: FastAPI answers before our code runs
    assert client.get(f"/runs/{2**63}").status_code == 422  # too large for SQLite: also turned away, not a crash
    assert client.get("/runs/0").status_code == 422  # ids start at 1


def test_missing_api_key_is_500(client, monkeypatch):
    monkeypatch.setattr(api, "MOCK_PATH", None)  # no mock response and (from the fixture) no key
    response = upload(client)
    assert response.status_code == 500
    assert "API 키" in response.json()["detail"]


def test_failed_model_call_is_502_and_nothing_is_saved(client, monkeypatch):
    import checklist.pipeline as pipeline

    def no_model_answers(prompt_text, api_key, models):
        raise ExtractError("체크리스트를 만들지 못했어요. 모델별 오류:\n- m1: 503 UNAVAILABLE high demand (1.9초)")

    monkeypatch.setattr(pipeline, "extract_with_gemini", no_model_answers)
    monkeypatch.setattr(api, "MOCK_PATH", None)
    monkeypatch.setattr(api, "API_KEY", "test-key")
    response = upload(client)
    assert response.status_code == 502
    assert "m1: 503 UNAVAILABLE" in response.json()["detail"]
    assert client.get("/runs").json() == []


def test_key_and_models_reach_the_model_call_and_skipped_models_reach_the_json(client, monkeypatch):
    import checklist.pipeline as pipeline
    from checklist.extract import extract_from_mock

    def answered_by_second_model(prompt_text, api_key, models):
        assert (api_key, models) == ("test-key", ["m1", "m2"])  # the server's settings, passed on unchanged
        checklist, _, _ = extract_from_mock(MOCK_JSON)
        return checklist, "m2", ["m1: 503 UNAVAILABLE high demand"]

    monkeypatch.setattr(pipeline, "extract_with_gemini", answered_by_second_model)
    monkeypatch.setattr(api, "MOCK_PATH", None)
    monkeypatch.setattr(api, "API_KEY", "test-key")
    monkeypatch.setattr(api, "MODELS", ["m1", "m2"])
    body = upload(client).json()
    assert (body["model"], body["skipped"]) == ("m2", ["m1: 503 UNAVAILABLE high demand"])
    assert client.get("/runs").json()[0]["skipped"] == ["m1: 503 UNAVAILABLE high demand"]


def test_docs_page_lists_the_endpoints_and_the_shape_of_a_run(client):
    schema = client.get("/openapi.json").json()
    assert set(schema["paths"]) == {"/health", "/runs", "/runs/{run_id}"}
    assert "rows" in schema["components"]["schemas"]["RunDetail"]["properties"]
    assert client.get("/docs").status_code == 200
