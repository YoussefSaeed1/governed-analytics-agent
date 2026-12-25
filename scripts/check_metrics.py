"""Check that each governed metric reproduces the gold answer of its in-scope questions.

Also checks that the semantic layer rejects bad requests (unknown metric,
dimension or filter value) instead of returning a number.
"""
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from gaa.db import connect  # noqa: E402
from gaa.semantic import MetricError, list_metrics, run_metric  # noqa: E402


def within(value: float, gold: dict) -> bool:
    tol = gold["tolerance"]
    if "absolute" in tol:
        return abs(value - gold["value"]) <= tol["absolute"] + 1e-9
    return abs(value - gold["value"]) <= tol["relative"] * abs(gold["value"])


def main() -> int:
    gold = json.loads((ROOT / "eval" / "gold_answers.json").read_text(encoding="utf-8"))
    checks = yaml.safe_load((ROOT / "tests" / "metric_checks.yaml").read_text(encoding="utf-8"))
    in_scope = {k for k, v in gold.items() if v["category"] == "in_scope"}
    missing = in_scope - set(checks)
    con = connect()
    failures = [f"{q}: no metric check" for q in sorted(missing)]

    used = set()
    for qid, call in checks.items():
        call = dict(call)
        pick = call.pop("pick", "value")
        used.add(call["metric"])
        result = run_metric(con, **call)
        rows, g = result["rows"], gold[qid]
        if pick == "value":
            ok = len(rows) == 1 and within(float(rows[0]["value"]), g)
            got = rows[0]["value"] if rows else None
        elif pick == "count_rows":
            got = len(rows)
            ok = within(float(got), g)
        else:
            got = str(rows[0][result["group_by"][0]])
            ok = got in g["accepted_labels"] and abs(float(rows[0]["value"]) - g["value"]) < 1e-6 * max(1, abs(g["value"]))
        print(f"{'PASS' if ok else 'FAIL'} {qid} {call['metric']}: got {got}, gold {g.get('accepted_labels', g['value'])}")
        if not ok:
            failures.append(qid)

    unused = {m["name"] for m in list_metrics()} - used
    if unused:
        failures.append(f"metrics never checked: {sorted(unused)}")

    bad_requests = [
        dict(metric="gross_margin"),
        dict(metric="final_demand", group_by=["supplier"]),
        dict(metric="late_pos", filters={"supplier": "SinoPak"}),
        dict(metric="shortage_value_egp", filters={"plant": "P9"}),
    ]
    for req in bad_requests:
        try:
            run_metric(con, **req)
            failures.append(f"not rejected: {req}")
            print(f"FAIL reject {req}")
        except MetricError as err:
            print(f"PASS reject {req}: {err}")

    print(f"\n{len(checks) - len([f for f in failures if f in checks])}/{len(checks)} metric checks passed")
    if failures:
        print("Failures:", failures)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
