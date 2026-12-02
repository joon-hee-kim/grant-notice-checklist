from streamlit.testing.v1 import AppTest

from conftest import MOCK_JSON, ROOT

APP = str(ROOT / "app.py")


def test_sample_button_shows_checklist(monkeypatch):
    monkeypatch.setenv("CHECKLIST_MOCK", str(MOCK_JSON))
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    app = AppTest.from_file(APP, default_timeout=60)
    app.run()
    assert not app.exception
    app.button(key="sample").click().run()
    assert not app.exception
    metrics = {metric.label: metric.value for metric in app.metric}
    assert metrics == {"항목": "21개", "원문 확인": "18개", "직접 확인 필요": "3개"}
    assert len(app.tabs) == 5
    assert any("모의 응답" in w.value for w in app.warning)  # the screen says the result is a mock
    assert not any("넘어갔어요" in c.value for c in app.caption)  # nothing was skipped, so no note about it


def test_skipped_models_are_shown(monkeypatch):
    import checklist.pipeline as pipeline
    from checklist.extract import extract_from_mock

    def answered_by_second_model(prompt_text, api_key, models):
        checklist, _, _ = extract_from_mock(MOCK_JSON)
        return checklist, "m2", ["m1: 503 UNAVAILABLE high demand"]

    monkeypatch.setattr(pipeline, "extract_with_gemini", answered_by_second_model)
    monkeypatch.delenv("CHECKLIST_MOCK", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    app = AppTest.from_file(APP, default_timeout=60)
    app.run()
    app.button(key="sample").click().run()
    assert not app.exception
    assert any("넘어갔어요" in c.value and "m1: 503 UNAVAILABLE high demand" in c.value for c in app.caption)


def test_missing_api_key_shows_error(monkeypatch):
    monkeypatch.delenv("CHECKLIST_MOCK", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    app = AppTest.from_file(APP, default_timeout=60)
    app.secrets["GEMINI_API_KEY"] = ""  # a real key in .streamlit/secrets.toml must not reach this test
    app.run()
    app.button(key="sample").click().run()
    assert not app.exception
    assert any("API 키" in e.value for e in app.error)
