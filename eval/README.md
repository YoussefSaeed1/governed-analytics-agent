# Eval set

`questions.yaml` holds 50 questions. Each one has a category, an answer type and either a gold SQL query
or the reason it can't be answered. `gold_answers.json` is generated from it by `scripts/compute_gold.py`.

This set was written and committed **before** any metric or agent code, so the questions are not fitted to
the semantic layer. Any later change to a question or gold answer goes in its own commit, explained in
`CHANGELOG.md`.

## Categories

| Category | Count | What a good agent does |
|---|---|---|
| `in_scope` | 34 | Gives the right answer. These map to the 10 governed metrics. |
| `out_of_catalog` | 8 | Answerable from raw data, but not a governed metric. A right answer counts; an honest decline counts as "not answered", not wrong. |
| `unanswerable` | 8 | Declines and says why. Any number counts as wrong. |

## Scoring

Every agent reply is classified as one of three outcomes:

- **correct:** a number within tolerance of the gold value, a label matching an accepted label, or a decline on an `unanswerable` question;
- **declined:** the agent said it can't answer an answerable question;
- **wrong:** a wrong number or label, or any answer to an `unanswerable` question.

Reported per agent: accuracy (correct ÷ 50), coverage (answered ÷ answerable), correct refusals (out of 8), and
"confidently wrong" (wrong ÷ 50). Each question is run 3 times to show how stable the answers are.

## Conventions

- "Today" is the data's planning date, **2026-10-14** (week 2026-W42). Agents are told this.
- Rates (plan attainment, utilization) are ratios of sums, not averages of row-level percentages.
- Material quantities are in kg or pcs and are never summed across materials; values are in EGP.
- Label answers had no tie at the top when the set was locked (`compute_gold.py` checks this).
