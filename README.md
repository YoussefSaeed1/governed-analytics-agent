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
| 10 governed metrics, checked against gold (`semantic/`) | done, 34/34 |
| Agents A and B, runs with a free LLM | not started |
| Recorded demo page | not started |

## Run it

```bash
pip install -r requirements.txt
python scripts/compute_gold.py   # recomputes eval/gold_answers.json from the gold SQL
python scripts/check_metrics.py  # each in-scope question answered through the metrics layer vs gold
```

## Semantic layer

`semantic/metrics.yaml` defines the 10 metrics: final demand, planned production, plan attainment,
materials in shortage, shortage value (EGP), capacity utilization, over-capacity line-weeks, recommended
purchase value (EGP), overdue PO recommendations and late POs. Each one has a fixed fact table, joins,
filter and the dimensions it may be split or filtered by.

`src/gaa/semantic.py` turns a request (metric, group by, filters) into SQL. It rejects an unknown metric,
a dimension the metric doesn't allow, or a filter value that doesn't exist in the data, and it returns
the SQL it ran with every answer.

The 34/34 check shows the layer computes what the gold SQL says. It says nothing yet about the agents:
that is what the runs are for.
