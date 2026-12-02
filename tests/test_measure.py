from conftest import ROOT  # noqa: F401  (sets sys.path)
from measure.summarize import summarize

RUNS = """run_at,file,pages,chars,model,tool_sec,items,verified,needs_review
2026-11-26 10:00,a.pdf,12,9000,gemini-x,30,40,38,2
2026-11-26 10:05,b.pdf,20,15000,gemini-x,45,55,50,5
2026-11-26 10:09,b.pdf,20,15000,gemini-x,60,55,52,3
"""
TIMING = """file,order,manual_min,review_min,missed_items,wrong_items,notes
a.pdf,manual_first,30,5.5,1,2,
b.pdf,tool_first,40,9,0,1,memo
c.pdf,manual_first,25,4,0,0,no run record
"""


def test_summary_table(tmp_path):
    (tmp_path / "runs.csv").write_text(RUNS, encoding="utf-8")
    (tmp_path / "timing.csv").write_text(TIMING, encoding="utf-8")
    text = summarize(tmp_path / "timing.csv", tmp_path / "runs.csv")
    # a: 0.5 min run + 5.5 min review = 6 min (80% saved); b: last run 1 min + 9 min = 10 min (75% saved)
    assert "| a.pdf | 12 | 30.0 | 0.5 | 5.5 | 6.0 | 80% | 40 | 1 | 2 |" in text
    assert "| b.pdf | 20 | 40.0 | 1.0 | 9.0 | 10.0 | 75% | 55 | 0 | 1 |" in text
    assert "| **Average (n=2)** | | **35.0** | 0.8 | 7.2 | **8.0** | **77%** | 95 | 1 | 3 |" in text
    assert "c.pdf: left out because runs.csv has no run" in text


def test_empty_timing(tmp_path):
    (tmp_path / "timing.csv").write_text("file,order,manual_min,review_min,missed_items,wrong_items,notes\n",
                                         encoding="utf-8")
    assert "no records to summarize" in summarize(tmp_path / "timing.csv", tmp_path / "runs.csv")
