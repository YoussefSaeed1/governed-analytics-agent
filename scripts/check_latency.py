"""Time single Gemini requests to see where the slowness comes from. Never prints the key.

    py scripts/check_latency.py --model gemini-3.8-flash

Sends (1) a one-word prompt with no tools and (2) the governed agent's real first request,
once with the model's default thinking and once with --thinking (default: low).
"""
import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from gaa.agents import GovernedAgent  # noqa: E402
from gaa.db import connect  # noqa: E402
from gaa.llm import GeminiClient, LLMError, load_env  # noqa: E402


def timed(label, client, system, history, tools):
    start = time.time()
    try:
        turn = client.chat(system, history, tools)
    except LLMError as err:
        print(f"{label:38s} FAILED after {time.time() - start:6.1f}s: {str(err)[:150]}")
        return
    u = turn.usage
    calls = ", ".join(c.name for c in turn.tool_calls) or "(text)"
    print(f"{label:38s} {time.time() - start:6.1f}s  prompt {u.get('promptTokenCount')}  "
          f"thinking {u.get('thoughtsTokenCount', 0)}  output {u.get('candidatesTokenCount')}  -> {calls}")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--model", required=True)
    p.add_argument("--thinking", default="low")
    args = p.parse_args()
    load_env(ROOT / ".env")

    agent = GovernedAgent(connect())
    question = [{"role": "user", "text": "How many purchase orders are late?"}]
    for level in (None, args.thinking):
        client = GeminiClient(args.model, max_retries=1, thinking_level=level)
        name = level or "model default"
        timed(f"tiny prompt, thinking {name}", client, "Reply with one word.", [{"role": "user", "text": "Hi"}],
              [{"name": "noop", "description": "unused", "parameters": {"type": "object", "properties": {}}}])
        timed(f"agent B first step, thinking {name}", client, agent.system, question, agent.tools)


if __name__ == "__main__":
    main()
