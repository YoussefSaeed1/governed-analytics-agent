"""Minimal chat-with-tools clients: Gemini (REST), Ollama (local) and a scripted fake for tests.

Every client takes the same neutral history and returns one LLMTurn. Assistant turns keep the
provider's raw content, so provider-specific fields (such as Gemini thought signatures) are sent
back unchanged.
"""
import json
import os
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class ToolCall:
    name: str
    args: dict


@dataclass
class LLMTurn:
    text: str = ""
    tool_calls: list = field(default_factory=list)
    raw: object = None
    usage: dict = field(default_factory=dict)


class LLMError(RuntimeError):
    """The model provider failed (network, quota, server). Not an answer from the model."""

    def __init__(self, message: str, daily_quota: bool = False):
        super().__init__(message)
        self.daily_quota = daily_quota  # True when the free daily request limit is used up


def _retry_delay(body: str) -> float | None:
    """Seconds Gemini asks us to wait, from a 429 body such as '"retryDelay": "37s"'."""
    match = re.search(r'"retryDelay"\s*:\s*"(\d+(?:\.\d+)?)s"', body)
    return float(match.group(1)) if match else None


def load_env(path: Path) -> None:
    """Read KEY=VALUE lines from a local .env file (never committed) into os.environ."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _post_json(url: str, body: dict, headers: dict, timeout: int = 300) -> dict:
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json", **headers})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


class GeminiClient:
    """Gemini API generateContent with function calling. Key from GEMINI_API_KEY."""

    BASE = "https://generativelanguage.googleapis.com/v1beta/models"

    def __init__(self, model: str, api_key: str | None = None, max_retries: int = 5,
                 thinking_level: str | None = None):
        self.model = model
        self.thinking_level = thinking_level  # Gemini 3+: minimal, low, medium or high; None = model default
        self.api_key = api_key or os.environ.get("GEMINI_API_KEY")
        if not self.api_key:
            raise LLMError("GEMINI_API_KEY is not set. Put it in a local .env file.")
        self.max_retries = max_retries

    @staticmethod
    def _tools(tools: list[dict]) -> list[dict]:
        return [{"functionDeclarations": [
            {"name": t["name"], "description": t["description"], "parameters": t["parameters"]} for t in tools
        ]}]

    @staticmethod
    def _contents(history: list[dict]) -> list[dict]:
        contents = []
        for msg in history:
            if msg["role"] == "user":
                contents.append({"role": "user", "parts": [{"text": msg["text"]}]})
            elif msg["role"] == "assistant":
                contents.append(msg["raw"])
            elif msg["role"] == "tool":
                contents.append({"role": "user", "parts": [
                    {"functionResponse": {"name": r["name"], "response": {"result": r["result"]}}}
                    for r in msg["results"]
                ]})
        return contents

    def chat(self, system: str, history: list[dict], tools: list[dict]) -> LLMTurn:
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": self._contents(history),
            "tools": self._tools(tools),
            "toolConfig": {"functionCallingConfig": {"mode": "ANY"}},
            "generationConfig": {"temperature": 0},
        }
        if self.thinking_level:
            body["generationConfig"]["thinkingConfig"] = {"thinkingLevel": self.thinking_level}
        url = f"{self.BASE}/{self.model}:generateContent"
        for attempt in range(self.max_retries):
            try:
                data = _post_json(url, body, {"x-goog-api-key": self.api_key})
                break
            except urllib.error.HTTPError as err:
                body_text = err.read().decode("utf-8", "replace")
                detail = body_text[:500]
                if err.code == 429 and "PerDay" in body_text:
                    # the free daily limit is used up: retrying only wastes time until the reset
                    raise LLMError(f"Gemini daily quota reached: {detail}", daily_quota=True) from err
                if err.code in (429, 500, 502, 503, 504) and attempt < self.max_retries - 1:
                    time.sleep(min(90, _retry_delay(body_text) or 5 * 2 ** attempt))
                    continue
                raise LLMError(f"Gemini HTTP {err.code}: {detail}") from err
            except (urllib.error.URLError, TimeoutError, ConnectionError) as err:
                if attempt < self.max_retries - 1:
                    time.sleep(min(60, 5 * 2 ** attempt))
                    continue
                raise LLMError(f"Gemini request failed: {err}") from err
        candidates = data.get("candidates") or []
        if not candidates or "content" not in candidates[0]:
            raise LLMError(f"Gemini returned no content: {json.dumps(data)[:300]}")
        content = candidates[0]["content"]
        content.setdefault("role", "model")
        turn = LLMTurn(raw=content, usage=data.get("usageMetadata", {}))
        for part in content.get("parts", []):
            if "functionCall" in part:
                call = part["functionCall"]
                turn.tool_calls.append(ToolCall(call["name"], call.get("args") or {}))
            elif "text" in part and not part.get("thought"):
                turn.text += part["text"]
        return turn


class OllamaClient:
    """Local open model through Ollama's /api/chat with tools."""

    def __init__(self, model: str, host: str | None = None):
        self.model = model
        self.host = host or os.environ.get("OLLAMA_HOST", "http://localhost:11434")

    def chat(self, system: str, history: list[dict], tools: list[dict]) -> LLMTurn:
        messages = [{"role": "system", "content": system}]
        for msg in history:
            if msg["role"] == "user":
                messages.append({"role": "user", "content": msg["text"]})
            elif msg["role"] == "assistant":
                messages.append(msg["raw"])
            else:
                for r in msg["results"]:
                    messages.append({"role": "tool", "tool_name": r["name"], "content": json.dumps(r["result"], default=str)})
        body = {
            "model": self.model, "messages": messages, "stream": False, "options": {"temperature": 0},
            "tools": [{"type": "function", "function": t} for t in tools],
        }
        try:
            data = _post_json(f"{self.host}/api/chat", body, {}, timeout=600)
        except urllib.error.URLError as err:
            raise LLMError(f"Ollama not reachable at {self.host}: {err}") from err
        message = data["message"]
        turn = LLMTurn(text=message.get("content", ""), raw=message,
                       usage={"prompt": data.get("prompt_eval_count"), "output": data.get("eval_count")})
        for call in message.get("tool_calls") or []:
            fn = call["function"]
            args = fn.get("arguments") or {}
            if isinstance(args, str):
                args = json.loads(args)
            turn.tool_calls.append(ToolCall(fn["name"], args))
        return turn


class ScriptedClient:
    """Plays back a fixed list of tool calls. Used in tests; no network."""

    model = "scripted"

    def __init__(self, script: list[list[ToolCall]]):
        self.script = list(script)

    def chat(self, system: str, history: list[dict], tools: list[dict]) -> LLMTurn:
        if not self.script:
            return LLMTurn(text="(script finished)")
        calls = self.script.pop(0)
        return LLMTurn(tool_calls=calls, raw={"role": "model", "parts": []})


def make_client(provider: str, model: str, thinking: str | None = None):
    if provider == "gemini":
        return GeminiClient(model, thinking_level=thinking)
    if provider == "ollama":
        return OllamaClient(model)
    raise LLMError(f"Unknown provider '{provider}'. Use gemini or ollama.")
