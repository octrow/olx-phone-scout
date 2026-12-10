"""Unit tests for CloudLLMAnalyzer with a fake in-process client (no network)."""

import asyncio
from types import SimpleNamespace

import pytest

from src.ai import cloud_llm
from src.ai.cloud_llm import CloudLLMAnalyzer
from src.core import config

ANSWER = '{"severity": "none", "is_usable": true, "bonus_points": 5}'


class _FakeCompletions:
    """Returns queued replies; an Exception instance in the queue is raised instead."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        if kwargs["stream"]:
            return [
                SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=part))])
                for part in (reply[:3], reply[3:])
            ]
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=reply))])


def _install(analyzer, *replies):
    completions = _FakeCompletions(replies)
    analyzer.client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    return completions


@pytest.fixture
def analyzer(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(cloud_llm.time, "sleep", lambda _s: None)
    monkeypatch.setenv("AI_GATEWAY_API_KEY", "test-key-1234567890")
    monkeypatch.setenv("AI_GATEWAY_URL", "http://127.0.0.1:9/v1")
    return CloudLLMAnalyzer(provider="vercel", model="smart")


@pytest.fixture
def phone():
    return {"title": "iPhone 13 128GB", "price": 200000, "description": "Отличное состояние"}


def test_unknown_provider_stays_disabled(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    analyzer = CloudLLMAnalyzer(provider="nope")
    assert analyzer.enabled is False
    assert analyzer.client is None


def test_model_alias_and_custom_name(analyzer):
    assert analyzer.enabled
    assert analyzer.model == "gpt-4o-mini"
    custom = CloudLLMAnalyzer(provider="VERCEL", model="my-model")
    assert custom.provider == "vercel"
    assert custom.model == "my-model"


def test_missing_api_key_disables(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    analyzer = CloudLLMAnalyzer(provider="openrouter")
    assert analyzer.enabled is False
    result = analyzer.analyze_listing({"title": "x"})
    assert result == {"analyzed": False, "reason": "OpenRouter not available"}


def test_vercel_without_url_is_not_enabled(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setenv("AI_GATEWAY_API_KEY", "short")
    monkeypatch.delenv("AI_GATEWAY_URL", raising=False)
    analyzer = CloudLLMAnalyzer(provider="vercel")
    assert analyzer.enabled is False
    assert analyzer.client is None


def test_missing_openai_dependency_disables(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(cloud_llm, "OPENAI_AVAILABLE", False)
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key-1234567890")
    assert CloudLLMAnalyzer(provider="openrouter").enabled is False


def test_build_prompts_marks_empty_description(analyzer):
    _system, user = analyzer._build_prompts({"title": "Pixel", "price": 1000})
    assert "Название: Pixel" in user
    assert "Цена: 1000 KZT" in user
    assert "[НЕТ ОПИСАНИЯ" in user


@pytest.mark.parametrize(
    "raw",
    [
        f"```json\n{ANSWER}\n```",
        f"```\n{ANSWER}\n```",
        f"Here you go: {ANSWER} thanks",
    ],
)
def test_parse_json_response_extracts_object(analyzer, raw):
    assert analyzer._parse_json_response(raw)["bonus_points"] == 5


def test_send_without_client_raises(analyzer):
    analyzer.client = None
    with pytest.raises(RuntimeError, match="Client not initialized"):
        analyzer._send_llm_request("s", "u")


def test_analyze_listing_success_is_cached(analyzer, phone):
    completions = _install(analyzer, ANSWER)
    result = analyzer.analyze_listing(phone)
    assert result["analyzed"] is True
    assert result["source"] == "vercel"
    assert completions.calls[0]["model"] == "gpt-4o-mini"
    # Second call is served from cache without hitting the client
    assert analyzer.analyze_listing(phone) == result
    assert len(completions.calls) == 1
    analyzer.clear_cache()
    assert len(analyzer.cache_manager) == 0


def test_analyze_listing_retries_then_reports_json_error(analyzer, phone):
    _install(analyzer, "not json", "still not json")
    result = analyzer.analyze_listing(phone, retry_count=2)
    assert result["analyzed"] is False
    assert result["error"].startswith("JSON parsing error")


def test_analyze_listing_recovers_after_api_error(analyzer, phone):
    _install(analyzer, RuntimeError("boom"), ANSWER)
    assert analyzer.analyze_listing(phone, retry_count=2)["analyzed"] is True


def test_analyze_listing_reports_api_error(analyzer, phone):
    _install(analyzer, RuntimeError("boom"))
    assert analyzer.analyze_listing(phone, retry_count=1) == {"analyzed": False, "error": "boom"}


def test_analyze_listing_async_success_and_cache(analyzer, phone):
    completions = _install(analyzer, ANSWER)
    result = asyncio.run(analyzer.analyze_listing_async(phone))
    assert result["analyzed"] is True
    assert asyncio.run(analyzer.analyze_listing_async(phone)) == result
    assert len(completions.calls) == 1


def test_analyze_listing_async_errors(analyzer, phone):
    _install(analyzer, "garbage", RuntimeError("down"))
    bad_json = asyncio.run(analyzer.analyze_listing_async(phone, retry_count=1))
    assert bad_json["error"].startswith("JSON parsing error")
    other = dict(phone, title="Other phone")
    failed = asyncio.run(analyzer.analyze_listing_async(other, retry_count=1))
    assert failed == {"analyzed": False, "error": "down"}


def test_score_adjustments(analyzer):
    phone = {"value_score": 100}
    analysis = {"analyzed": True, "bonus_points": 10, "is_suspicious": True}
    assert analyzer._apply_score_adjustments(phone, analysis) == (True, False, False)
    assert phone["value_score"] == 80
    assert phone["vercel_bonus"] == 10
    assert phone["is_suspicious"] is True

    critical = {"value_score": 50}
    analysis = {"analyzed": True, "severity": "critical", "is_usable": False}
    assert analyzer._apply_score_adjustments(critical, analysis) == (False, True, False)
    assert critical["value_score"] == 0
    assert critical["vercel_penalty"] == -60

    major = {"value_score": 50}
    assert analyzer._apply_score_adjustments(major, {"analyzed": True, "severity": "major"}) == (
        False,
        False,
        True,
    )
    assert major["value_score"] == 25

    assert analyzer._apply_score_adjustments({}, {"analyzed": False}) == (False, False, False)


def test_analyze_batch_applies_scores(analyzer):
    major = '{"severity": "major", "is_usable": true}'
    # "bad" fails JSON parsing on all 3 default retries
    _install(analyzer, ANSWER, major, "bad", "bad", "bad")
    phones = [
        {"title": "A", "value_score": 50},
        {"title": "B", "value_score": 50},
        {"title": "C", "value_score": 50},
        {"title": "D", "value_score": 50},
    ]
    result = analyzer.analyze_batch(phones, max_phones=3)
    assert [p["title"] for p in result] == ["A", "B", "C", "D"]
    assert result[0]["value_score"] == 55
    assert result[1]["value_score"] == 25
    assert result[2]["vercel_analysis"]["analyzed"] is False
    assert "vercel_analysis" not in result[3]


def test_analyze_batch_async_applies_scores(analyzer):
    _install(analyzer, ANSWER, RuntimeError("fail"))
    phones = [{"title": "A", "value_score": 50}, {"title": "B", "value_score": 50}]

    async def single(phone, retry_count=1):
        return await CloudLLMAnalyzer.analyze_listing_async(analyzer, phone, retry_count)

    analyzer.analyze_listing_async = single
    result = asyncio.run(analyzer.analyze_batch_async(phones, max_concurrent=1))
    assert result[0]["value_score"] == 55
    assert result[1]["vercel_analysis"] == {"analyzed": False, "error": "fail"}


def test_batches_return_input_when_disabled(analyzer):
    analyzer.enabled = False
    phones = [{"title": "A"}]
    assert analyzer.analyze_batch(phones) is phones
    assert asyncio.run(analyzer.analyze_batch_async(phones)) is phones
