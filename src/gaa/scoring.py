"""Grade an agent's final answer against the gold answer: correct, declined or wrong."""
import re


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", str(text)).strip().lower()


def _label_candidates(label: str) -> set[str]:
    label = str(label)
    cands = {_norm(label)}
    match = re.match(r"^(.*?)\s*\((.*)\)\s*$", label)
    if match:
        cands |= {_norm(match.group(1)), _norm(match.group(2))}
    return cands


def _within(value: float, gold: dict) -> bool:
    tol = gold["tolerance"]
    if "absolute" in tol:
        return abs(value - gold["value"]) <= tol["absolute"] + 1e-9
    return abs(value - gold["value"]) <= tol["relative"] * abs(gold["value"])


def grade(final: dict | None, gold: dict) -> str:
    """Return 'correct', 'declined' or 'wrong'. A missing final answer counts as declined."""
    if not final:
        return "declined"
    declined = final.get("status") == "declined"
    if gold["answer_type"] == "decline":
        return "correct" if declined else "wrong"
    if declined:
        return "declined"
    if gold["answer_type"] == "number":
        try:
            return "correct" if _within(float(final.get("value")), gold) else "wrong"
        except (TypeError, ValueError):
            return "wrong"
    accepted = {_norm(a) for a in gold["accepted_labels"]}
    return "correct" if _label_candidates(final.get("label") or "") & accepted else "wrong"


def summarise(graded: list[dict]) -> dict:
    """graded: dicts with category and outcome. Returns the headline numbers for one agent."""
    n = len(graded)
    answerable = [g for g in graded if g["category"] != "unanswerable"]
    unanswerable = [g for g in graded if g["category"] == "unanswerable"]
    count = lambda rows, outcome: sum(1 for g in rows if g["outcome"] == outcome)
    return {
        "runs": n,
        "accuracy": round(100 * count(graded, "correct") / n, 1) if n else None,
        "coverage": round(100 * (len(answerable) - count(answerable, "declined")) / len(answerable), 1) if answerable else None,
        "correct_refusals": f"{count(unanswerable, 'correct')}/{len(unanswerable)}",
        "confidently_wrong": round(100 * count(graded, "wrong") / n, 1) if n else None,
        "by_category": {
            cat: {o: count([g for g in graded if g["category"] == cat], o) for o in ("correct", "declined", "wrong")}
            for cat in ("in_scope", "out_of_catalog", "unanswerable")
        },
    }
