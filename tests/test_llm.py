"""API istemcisinin hata davranışı; istekler sahte bir HTTP katmanına gider."""
import json

import httpx2
import pytest

from cv_agent import config, llm as llm_module
from cv_agent.schemas import MatchReport


def make(monkeypatch, *responses):
    seen, queue, waits = [], list(responses), []

    def handler(request):
        seen.append(json.loads(request.content))
        if queue[0] is None:
            raise httpx2.ConnectError("yok")
        status, body = queue.pop(0)
        return httpx2.Response(status, json=body)

    monkeypatch.setattr(config, "API_KEY", "test")
    monkeypatch.setattr(llm_module.time, "sleep", waits.append)
    monkeypatch.setattr(llm_module, "_transport", lambda: httpx2.MockTransport(handler))
    return llm_module.LLM(), seen, waits


def reply(text, status="completed"):
    return 200, {"id": "i", "model": "m", "status": status,
                 "steps": [{"type": "model_output", "content": [{"type": "text", "text": text}]}],
                 "usage": {"total_input_tokens": 1000, "total_output_tokens": 100, "total_thought_tokens": 50}}


def error(code, message="x", details=()):
    return code, {"error": {"code": code, "status": "S", "message": message, "details": list(details)}}


OK = reply('{"matches": []}')
PER_MINUTE = error(429, "quota", [{"quotaId": "RequestsPerMinute"}, {"retryDelay": "12s"}])
PER_DAY = error(429, "quota", [{"quotaId": "GenerateRequestsPerDayPerProject"}, {"retryDelay": "12s"}])


def test_success_and_request_shape(monkeypatch):
    llm, seen, _ = make(monkeypatch, OK)
    assert llm.ask("s", "u", MatchReport).matches == []
    assert seen[0]["store"] is False and seen[0]["system_instruction"] == "s"
    assert "matches" in json.dumps(seen[0]["response_format"])
    assert (llm.usage.input_tokens, llm.usage.output_tokens, llm.usage.calls) == (1000, 150, 1)


def test_retries_once_on_bad_schema(monkeypatch):
    llm, seen, _ = make(monkeypatch, reply('{"mat'), OK)
    llm.ask("s", "u", MatchReport)
    assert len(seen) == 2


def test_waits_as_long_as_server_says(monkeypatch):
    llm, seen, waits = make(monkeypatch, PER_MINUTE, error(503), OK)
    llm.ask("s", "u", MatchReport)
    assert waits == [13, 5] and llm.usage.waited == 18 and len(seen) == 3


@pytest.mark.parametrize("response,message", [
    (PER_DAY, "Günlük"),
    (error(429, "Rate limit exceeded (limit: 20 requests per day on Free Tier). Please retry in 11h40m21s"), "Günlük"),
    (error(400, "API key not valid. Please pass a valid API key."), "anahtarı geçersiz"),
    (error(403), "anahtarı geçersiz"),
    (error(404, "model yok"), "404"),
    (reply('{"matches": []}', "incomplete"), "çok uzun")])
def test_errors_are_readable_and_not_retried(monkeypatch, response, message):
    llm, seen, waits = make(monkeypatch, response)
    with pytest.raises(llm_module.LLMError, match=message):
        llm.ask("s", "u", MatchReport)
    assert len(seen) == 1 and waits == []


def test_connection_errors_are_retried(monkeypatch):
    llm, seen, _ = make(monkeypatch, None)
    with pytest.raises(llm_module.LLMError, match="ulaşılamadı"):
        llm.ask("s", "u", MatchReport)
    assert len(seen) == llm_module.CONNECT_ATTEMPTS


def test_gives_up_when_quota_stays_full(monkeypatch):
    llm, seen, _ = make(monkeypatch, *[PER_MINUTE] * 10)
    with pytest.raises(llm_module.LLMError, match="kota"):
        llm.ask("s", "u", MatchReport)
    assert len(seen) == llm_module.MAX_ATTEMPTS


def test_missing_key(monkeypatch):
    monkeypatch.setattr(config, "API_KEY", "")
    with pytest.raises(llm_module.LLMError, match="bulunamadı"):
        llm_module.LLM()
