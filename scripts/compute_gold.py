"""Run every gold SQL in eval/questions.yaml and write eval/gold_answers.json.

Fails loudly if a number question returns more or less than one value, or if a
label question has a tie at the top (an ambiguous gold answer).
"""
import json
import sys
from collections import Counter
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from gaa.db import connect  # noqa: E402


def main() -> None:
    spec = yaml.safe_load((ROOT / "eval" / "questions.yaml").read_text(encoding="utf-8"))
    questions = spec["questions"]
    ids = [q["id"] for q in questions]
    assert len(ids) == len(set(ids)) == 50, "expected 50 unique question ids"

    con = connect()
    gold = {}
    for q in questions:
        entry = {"category": q["category"], "answer_type": q["answer_type"], "unit": q.get("unit")}
        if q["answer_type"] == "decline":
            entry["decline_reason"] = q["decline_reason"]
        else:
            df = con.execute(q["gold_sql"]).fetchdf()
            if q["answer_type"] == "number":
                assert len(df) == 1 and df["value"].notna().all(), f"{q['id']}: expected one value"
                entry["value"] = round(float(df["value"].iloc[0]), 4)
                entry["tolerance"] = q["tolerance"]
            else:
                assert len(df) >= 2, f"{q['id']}: need at least two rows to rule out a tie"
                top, second = df["value"].iloc[0], df["value"].iloc[1]
                assert top != second, f"{q['id']}: tie at the top ({df['label'].iloc[0]} vs {df['label'].iloc[1]})"
                accepted = [str(df["label"].iloc[0])]
                if "alt" in df.columns:
                    accepted.append(str(df["alt"].iloc[0]))
                entry["accepted_labels"] = accepted
                entry["value"] = round(float(top), 4)
        gold[q["id"]] = entry

    out = ROOT / "eval" / "gold_answers.json"
    out.write_text(json.dumps(gold, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {out.relative_to(ROOT)}:", dict(Counter(g["category"] for g in gold.values())))


if __name__ == "__main__":
    main()
