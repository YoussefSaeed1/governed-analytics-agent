"""Run agents A and B on the eval questions and save every trace.

Example (key in a local .env file as GEMINI_API_KEY=..., never committed):
    python scripts/run_eval.py --provider gemini --model <model-id> --repeats 3

Re-running the same command resumes: finished (question, agent, repeat) runs are skipped.
"""
import argparse
import datetime as dt
import json
import sys
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from gaa.agents import AGENTS, answer  # noqa: E402
from gaa.db import connect  # noqa: E402
from gaa.llm import load_env, make_client  # noqa: E402
from gaa.scoring import grade  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--provider", required=True, choices=["gemini", "ollama"])
    p.add_argument("--model", required=True, help="exact model id, recorded with every run")
    p.add_argument("--agents", default="A,B")
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--questions", default="all", help="all, or ids like Q01,Q12")
    p.add_argument("--sleep", type=float, default=4.0, help="seconds between questions, to stay under free limits")
    p.add_argument("--thinking", default="low", choices=["minimal", "low", "medium", "high", "default"],
                   help="Gemini 3+ thinking level, same for both agents (default: low)")
    p.add_argument("--out", type=Path)
    args = p.parse_args()

    load_env(ROOT / ".env")
    thinking = None if args.thinking == "default" else args.thinking
    client = make_client(args.provider, args.model, thinking)
    questions = yaml.safe_load((ROOT / "eval" / "questions.yaml").read_text(encoding="utf-8"))["questions"]
    gold = json.loads((ROOT / "eval" / "gold_answers.json").read_text(encoding="utf-8"))
    if args.questions != "all":
        wanted = set(args.questions.split(","))
        questions = [q for q in questions if q["id"] in wanted]

    safe_model = args.model.replace("/", "_").replace(":", "_")
    out = (args.out or ROOT / "results" / "runs" / f"{args.provider}_{safe_model}.jsonl").resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    done = set()
    if out.exists():
        text = out.read_text(encoding="utf-8")
        if text and not text.endswith("\n"):
            # a run killed mid-write leaves a cut last line: drop it so that run is redone
            text = text[: text.rfind("\n") + 1]
            out.write_text(text, encoding="utf-8")
            print("Removed a half-written last line; that run will be redone.")
        for line in text.splitlines():
            r = json.loads(line)
            if r["outcome"] != "error":  # provider failures are redone on the next run
                done.add((r["qid"], r["agent_key"], r["repeat"]))

    con = connect()
    agents = {k: AGENTS[k](con) for k in args.agents.split(",")}
    todo = [(q, k, rep) for rep in range(1, args.repeats + 1) for q in questions for k in agents
            if (q["id"], k, rep) not in done]
    try:
        shown = out.relative_to(ROOT)
    except ValueError:  # an --out path outside the repo
        shown = out
    print(f"{len(todo)} runs to do, {len(done)} already in {shown}")

    with out.open("a", encoding="utf-8") as fh:
        for i, (q, key, rep) in enumerate(todo, 1):
            trace = answer(agents[key], client, q["question"])
            if trace["error_kind"] == "daily_quota":
                print(f"[{i}/{len(todo)}] Free daily quota reached. Nothing was saved for this run. "
                      "Run the same command after the daily reset (midnight Pacific time) to continue.")
                break
            # a provider failure (timeout, quota, server) is not the agent's answer: never graded
            outcome = "error" if trace["error_kind"] == "provider" else grade(trace["final"], gold[q["id"]])
            record = {
                "qid": q["id"], "category": q["category"], "agent_key": key, "repeat": rep,
                "provider": args.provider, "model": args.model, "thinking": args.thinking,
                "run_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                "outcome": outcome, **trace,
            }
            fh.write(json.dumps(record, default=str, ensure_ascii=False) + "\n")
            fh.flush()
            note = f" ({trace['error'][:80]})" if trace["error"] else ""
            print(f"[{i}/{len(todo)}] {q['id']} {key} r{rep}: {outcome} in {trace['seconds']}s{note}")
            time.sleep(args.sleep)


if __name__ == "__main__":
    main()
