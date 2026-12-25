"""Summarise a runs file: headline numbers per agent, per-question outcomes and stability."""
import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from gaa.scoring import summarise  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("runs", type=Path)
    args = p.parse_args()
    all_records = [json.loads(l) for l in args.runs.read_text(encoding="utf-8").splitlines() if l.strip()]
    latest = {}
    for r in all_records:
        if r["outcome"] != "error":
            latest[(r["qid"], r["agent_key"], r["repeat"])] = r
    records = list(latest.values())
    provider_errors = sum(1 for r in all_records if r["outcome"] == "error")

    by_agent = defaultdict(list)
    per_question = defaultdict(lambda: defaultdict(list))
    for r in records:
        by_agent[r["agent_key"]].append({"category": r["category"], "outcome": r["outcome"]})
        per_question[r["qid"]][r["agent_key"]].append(r["outcome"])

    summary = {
        "model": sorted({r["model"] for r in records}),
        "provider": sorted({r["provider"] for r in records}),
        "run_dates": [min(r["run_at"] for r in records), max(r["run_at"] for r in records)],
        "provider_errors_excluded": provider_errors,
        "agents": {k: summarise(v) for k, v in sorted(by_agent.items())},
        "unstable_questions": {
            k: sorted(q for q, a in per_question.items() if len(set(a.get(k, []))) > 1) for k in sorted(by_agent)
        },
        "per_question": {q: dict(a) for q, a in sorted(per_question.items())},
    }
    if provider_errors:
        print(f"{provider_errors} provider error(s) excluded; re-run run_eval.py to redo them")
    out = args.runs.with_name(args.runs.stem + "_summary.json")
    out.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    for k, s in summary["agents"].items():
        print(f"{k}: accuracy {s['accuracy']}% · coverage {s['coverage']}% · refusals {s['correct_refusals']} · "
              f"confidently wrong {s['confidently_wrong']}%")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
