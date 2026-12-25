"""Request/response shape tests for the LLM clients, with the HTTP call faked."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import gaa.llm as llm  # noqa: E402
from gaa.agents import GovernedAgent, answer  # noqa: E402
from gaa.db import connect  # noqa: E402


def test_gemini_round_trip_keeps_raw_parts(monkeypatch):
    sent = []
    replies = [
        {"candidates": [{"content": {"role": "model", "parts": [
            {"functionCall": {"name": "query_metric", "args": {"metric": "late_pos"}}, "thoughtSignature": "sig-1"}]}}]},
        {"candidates": [{"content": {"role": "model", "parts": [
            {"functionCall": {"name": "final_answer", "args": {"status": "answered", "value": 10, "explanation": "10"}}}]}}]},
    ]

    def fake_post(url, body, headers, timeout=120):
        sent.append((url, body, headers))
        return replies[len(sent) - 1]

    monkeypatch.setattr(llm, "_post_json", fake_post)
    client = llm.GeminiClient("test-model", api_key="k")
    trace = answer(GovernedAgent(connect()), client, "How many purchase orders are late?")

    assert trace["final"]["value"] == 10
    url, body, headers = sent[1]
    assert url.endswith("/test-model:generateContent") and headers["x-goog-api-key"] == "k"
    assert body["generationConfig"]["temperature"] == 0
    names = [d["name"] for d in body["tools"][0]["functionDeclarations"]]
    assert names == ["list_metrics", "query_metric", "final_answer"]
    # the model's own turn, with its thought signature, is sent back unchanged
    assert body["contents"][1]["parts"][0]["thoughtSignature"] == "sig-1"
    assert body["contents"][2]["parts"][0]["functionResponse"]["name"] == "query_metric"


def test_ollama_parses_tool_calls(monkeypatch):
    monkeypatch.setattr(llm, "_post_json", lambda url, body, headers, timeout=600: {
        "message": {"role": "assistant", "content": "", "tool_calls": [
            {"function": {"name": "final_answer", "arguments": {"status": "declined", "explanation": "no data"}}}]}})
    turn = llm.OllamaClient("qwen-test").chat("sys", [{"role": "user", "text": "hi"}], [])
    assert turn.tool_calls[0].name == "final_answer" and turn.tool_calls[0].args["status"] == "declined"


def test_gemini_retries_a_timeout_then_raises_llm_error(monkeypatch):
    calls = []

    def always_timeout(url, body, headers, timeout=300):
        calls.append(1)
        raise TimeoutError("The read operation timed out")

    monkeypatch.setattr(llm, "_post_json", always_timeout)
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    client = llm.GeminiClient("m", api_key="k", max_retries=3)
    try:
        client.chat("sys", [{"role": "user", "text": "hi"}], [])
        raise AssertionError("expected LLMError")
    except llm.LLMError as err:
        assert "timed out" in str(err)
    assert len(calls) == 3


def test_gemini_sends_thinking_level_only_when_set(monkeypatch):
    bodies = []
    reply = {"candidates": [{"content": {"role": "model", "parts": [{"text": "ok"}]}}]}
    monkeypatch.setattr(llm, "_post_json", lambda url, body, headers, timeout=300: bodies.append(body) or reply)
    llm.GeminiClient("m", api_key="k").chat("s", [{"role": "user", "text": "hi"}], [])
    llm.GeminiClient("m", api_key="k", thinking_level="low").chat("s", [{"role": "user", "text": "hi"}], [])
    assert "thinkingConfig" not in bodies[0]["generationConfig"]
    assert bodies[1]["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "low"}
