# Governed Analytics Agent

**Question:** does a semantic layer make an AI agent's answers more trustworthy?

A user asks a business question in plain language. Two agents answer it with the same LLM and the same prompt:

- **A, free SQL:** writes its own SQL against the raw tables.
- **B, governed:** can only pick from 10 predefined metrics, with allowed filters, and must say when the data can't answer.

Both are scored on the same 50 questions with known answers, and every result is published, including the mistakes.

> **Synthetic data only.** The tables come from a fictional manufacturer in
> [supply-chain-planning-control-tower](https://github.com/YoussefSaeed1/supply-chain-planning-control-tower).
> No real company's data is used. See `data/SOURCE.md`.

## Status

| Step | State |
|---|---|
| Data loaded into DuckDB | done |
| 50 questions and gold answers locked (`eval/`) | done |
| 10 governed metrics, checked against gold | in progress |
| Agents A and B, runs with a free LLM | not started |
| Recorded demo page | not started |

## Run it

```bash
pip install -r requirements.txt
python scripts/compute_gold.py   # recomputes eval/gold_answers.json from the gold SQL
```
