import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

SAMPLE_PDF = ROOT / "samples" / "sample_notice.pdf"
MOCK_JSON = ROOT / "tests" / "fixtures" / "sample_mock_response.json"
IDEAL_JSON = ROOT / "tests" / "fixtures" / "sample_ideal_response.json"  # the answer key for the sample notice


@pytest.fixture(scope="session")
def sample_result():
    """Result built from the fictional notice PDF and a mock response with deliberately wrong items."""
    from checklist.pipeline import run

    return run(SAMPLE_PDF.read_bytes(), "sample_notice.pdf", mock_path=str(MOCK_JSON))
