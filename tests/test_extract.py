from types import SimpleNamespace

import pytest
from google.genai import errors

import checklist.extract as extract
from checklist.schema import Checklist
from conftest import MOCK_JSON


class FakeModels:
    """Fake API that returns a preset response (a string) or raises a preset error for each model."""

    def __init__(self, behaviors):
        self.behaviors = behaviors
        self.calls = []

    def generate_content(self, *, model, contents, config):
        self.calls.append(model)
        behavior = self.behaviors[model]
        if isinstance(behavior, Exception):
            raise behavior
        return SimpleNamespace(text=behavior)


def use_fake(monkeypatch, behaviors) -> FakeModels:
    models = FakeModels(behaviors)
    monkeypatch.setattr(extract.genai, "Client", lambda **kwargs: SimpleNamespace(models=models))
    return models


def quota_error():
    return errors.ClientError(429, {"error": {"code": 429, "message": "quota", "status": "RESOURCE_EXHAUSTED"}})


def test_falls_back_until_a_model_answers(monkeypatch):
    good = MOCK_JSON.read_text(encoding="utf-8")
    fake = use_fake(monkeypatch, {"m1": quota_error(), "m2": "not json", "m3": good})
    checklist, used, skipped = extract.extract_with_gemini("공고문", "key", ["m1", "m2", "m3"])
    assert used == "m3"
    assert fake.calls == ["m1", "m2", "m3"]
    assert checklist.program_name.startswith("2027년")
    assert [note.split(":")[0] for note in skipped] == ["m1", "m2"]  # one note per skipped model, in order
    assert "429 RESOURCE_EXHAUSTED" in skipped[0] and "형식에 맞지 않음" in skipped[1]


def test_skip_note_shows_how_long_each_model_took_to_fail(monkeypatch):
    use_fake(monkeypatch, {"m1": quota_error(), "m2": "not json", "m3": MOCK_JSON.read_text(encoding="utf-8")})
    ticks = iter([0.0, 71.2, 100.0, 100.4, 200.0])  # the clock when each model starts and when it fails
    monkeypatch.setattr(extract, "time", SimpleNamespace(perf_counter=lambda: next(ticks)))
    _, _, skipped = extract.extract_with_gemini("공고문", "key", ["m1", "m2", "m3"])
    assert skipped[0] == "m1: 429 RESOURCE_EXHAUSTED quota (71.2초)"
    assert skipped[1].endswith("(0.4초)")


def test_nothing_is_skipped_when_the_first_model_answers(monkeypatch):
    use_fake(monkeypatch, {"m1": MOCK_JSON.read_text(encoding="utf-8")})
    _, used, skipped = extract.extract_with_gemini("공고문", "key", ["m1"])
    assert (used, skipped) == ("m1", [])


def test_error_lists_every_model(monkeypatch):
    use_fake(monkeypatch, {"m1": quota_error(), "m2": TimeoutError("느림")})
    with pytest.raises(extract.ExtractError) as info:
        extract.extract_with_gemini("공고문", "key", ["m1", "m2"])
    assert "- m1: 429" in str(info.value) and "- m2: TimeoutError" in str(info.value)


def test_missing_key():
    with pytest.raises(extract.ExtractError, match="API 키"):
        extract.extract_with_gemini("공고문", None, ["m1"])


def test_parse_models():
    assert extract.parse_models(" a , b ,") == ["a", "b"]
    assert extract.parse_models(None) == extract.DEFAULT_MODELS


def test_schema_keeps_to_simple_json_schema():
    schema = Checklist.model_json_schema()
    assert set(schema["required"]) == set(Checklist.model_fields)
    document = schema["$defs"]["Document"]["properties"]
    assert document["when"]["enum"] == ["신청 시", "선정 후", "미기재"]
    assert "anyOf" not in str(schema)  # the schema stays simple: no Optional fields
