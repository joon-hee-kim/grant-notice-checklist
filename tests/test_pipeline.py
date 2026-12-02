import json
from collections import Counter

import pymupdf
import pytest

from checklist.pdf_text import PdfError, extract_pages
from checklist.pipeline import run
from cli import main
from conftest import IDEAL_JSON, MOCK_JSON, SAMPLE_PDF


def test_sample_pdf_text_keeps_table_cells_together():
    pages = extract_pages(SAMPLE_PDF.read_bytes())
    assert len(pages) == 3
    assert "동의서 1\n부" in pages[2]  # a line break inside a table cell is not mixed with the next cell's text


def test_mock_run_flags_planted_mistakes(sample_result):
    statuses = Counter(row.status for row in sample_result.rows)
    assert statuses == {"ok": 17, "page_fixed": 1, "partial": 1, "not_found": 1, "number_mismatch": 1}
    assert (sample_result.verified_count, sample_result.review_count) == (18, 3)
    assert sample_result.skipped == []

    plan = next(r for r in sample_result.rows if r.item == "사업계획서")
    assert (plan.model_page, plan.page, plan.status) == (2, 3, "page_fixed")
    made_up = next(r for r in sample_result.rows if r.item == "대표자 만 34세 이하")
    assert made_up.status == "not_found"


def test_answer_that_follows_the_prompt_rules_gets_no_warning():
    # the answer key: document conditions in the item, evidence running from the name to the condition,
    # both ends of a period, and the step without a fixed date kept with an empty date
    result = run(SAMPLE_PDF.read_bytes(), "sample_notice.pdf", mock_path=str(IDEAL_JSON))
    assert len(result.rows) == 20
    assert [(row.item, row.status) for row in result.rows if row.status != "ok"] == []
    undated = next(row for row in result.rows if row.item == "협약 체결")
    assert undated.date == ""


def test_quote_cut_inside_a_wrapped_table_cell_of_the_sample_is_completed():
    # what a real model returned for the sample: the cell reads '...납세증명서 각 ' / '1 부' in the PDF text
    from checklist.verify import Row, verify_rows

    row = Row("제출 서류", "국세 및 지방세 납세증명서 각 1 부(협약일 기준 유효한 것)", "국세 및 지방세 납세증명서 각", 3, 3)
    checked = verify_rows([row], extract_pages(SAMPLE_PDF.read_bytes()))[0]
    assert (checked.status, checked.evidence) == ("ok", "국세 및 지방세 납세증명서 각 1 부")


def test_not_a_pdf_is_rejected():
    with pytest.raises(PdfError):
        run(b"not a pdf", "x.pdf", mock_path=str(MOCK_JSON))


def test_pdf_without_text_is_rejected():
    doc = pymupdf.open()
    doc.new_page()
    with pytest.raises(PdfError, match="스캔"):
        run(doc.tobytes(), "blank.pdf", mock_path=str(MOCK_JSON))


def test_cli_with_mock_writes_files_and_skips_time_log(tmp_path, monkeypatch):
    import cli

    runs_csv = tmp_path / "runs.csv"
    monkeypatch.setattr(cli, "RUNS_CSV", runs_csv)
    assert main([str(SAMPLE_PDF), "--mock", str(MOCK_JSON), "--out", str(tmp_path)]) == 0
    out = tmp_path / "sample_notice"
    for name in ["checklist.md", "checklist.xlsx", "schedule.ics", "result.json"]:
        assert (out / name).exists(), name
    assert not runs_csv.exists()  # a mock run is not written to the measurement log


def test_skipped_models_reach_the_cli_output_and_result_json(tmp_path, monkeypatch, capsys):
    import checklist.pipeline as pipeline
    from checklist.extract import extract_from_mock

    def answered_by_second_model(prompt_text, api_key, models):
        checklist, _, _ = extract_from_mock(MOCK_JSON)
        return checklist, "m2", ["m1: 503 UNAVAILABLE high demand"]

    monkeypatch.setattr(pipeline, "extract_with_gemini", answered_by_second_model)
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    assert main([str(SAMPLE_PDF), "--out", str(tmp_path), "--no-log"]) == 0
    assert "건너뛴 모델 | m1: 503 UNAVAILABLE high demand" in capsys.readouterr().out
    saved = json.loads((tmp_path / "sample_notice" / "result.json").read_text(encoding="utf-8"))
    assert (saved["model"], saved["skipped"]) == ("m2", ["m1: 503 UNAVAILABLE high demand"])


def test_cli_appends_time_log(tmp_path, sample_result):
    from cli import append_run

    path = tmp_path / "runs.csv"
    append_run(sample_result, path)
    append_run(sample_result, path)
    lines = path.read_text(encoding="utf-8").splitlines()
    assert lines[0].startswith("run_at,file,pages")
    assert len(lines) == 3
