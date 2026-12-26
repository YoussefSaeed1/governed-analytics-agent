# Governed Analytics Agent

**Question:** does a semantic layer make an AI agent's answers more trustworthy?

A user asks a business question in plain language. Two agents answer it with the same LLM and the same prompt:

- **A, free SQL:** writes its own SQL against the raw tables.
- **B, governed:** can only pick from 10 predefined metrics, with allowed filters, and must say when the data can't answer.

Both are scored on the same 50 questions with known answers, 3 times each, and every scored run is published, including the mistakes.

**[Open the recorded demo](https://youssefsaeed-portfolio.vercel.app/demos/governed-agent/)**: every question, both answers, and the SQL or metric behind them.

[![150 runs per agent: free SQL was confidently wrong 11 times, the governed agent once](docs/images/results.jpg)](https://youssefsaeed-portfolio.vercel.app/demos/governed-agent/)

> **Synthetic data only.** The tables come from a fictional manufacturer in
> [supply-chain-planning-control-tower](https://github.com/YoussefSaeed1/supply-chain-planning-control-tower).
> No real company's data is used. See `data/SOURCE.md`.

## Results

**Fewer confident mistakes, at the cost of fewer answers.** 150 runs per agent, `gemini-3.5-flash-lite` (free tier, thinking low), 25-26 Dec 2026.

| | A, free SQL | B, governed |
|---|---|---|
| Confidently wrong | 11 of 150 (7.3%) | **1 of 150 (0.7%)** |
| Refused questions the data can't answer | 17 of 24 | **24 of 24** |
| Coverage (answerable questions it answered) | **99.2%** | 83.3% |
| Correct overall | **138 of 150 (92.0%)** | 128 of 150 (85.3%) |

By type of question:

| Question type | Runs per agent | A, free SQL | B, governed |
|---|---|---|---|
| Covered by the metrics | 102 | 100 correct, 1 declined, 1 wrong | 101 correct, 1 wrong |
| Answerable, but not a metric | 24 | 21 correct, 3 wrong | 3 correct, 21 declined |
| Not answerable from the data | 24 | 17 refused, 7 answered anyway | 24 refused |

- On questions the metrics cover, the two agents were level. The gap in mistakes comes from the other two groups, mostly questions that should be refused: for example, agent A added kg and pcs together in all 3 repeats.
- Agent B's one mistake (Q30) came after the semantic layer rejected a wrong filter and the model drew the wrong conclusion.

**What I would do with this:** use governed metrics where a wrong number is expensive, grow the metric list from the questions it declines, and keep free SQL for exploration with a person checking the result.

### Limits

- One small model, 50 questions, one synthetic dataset. A stronger model could narrow the gap.
- 4 of the 100 agent-question pairs changed outcome between repeats: A on Q14, Q23 and Q48, B on Q30.
- 18 calls failed on the provider's side. They were run again and are not counted as answers.

## Run it

```bash
pip install -r requirements.txt
python scripts/compute_gold.py   # recomputes eval/gold_answers.json from the gold SQL
python scripts/check_metrics.py  # each in-scope question answered through the metrics layer vs gold
pip install -r requirements-dev.txt && pytest -q   # agent plumbing, no LLM or key needed
```

Run the eval with a free Gemini key (from Google AI Studio, no billing):

```bash
cp .env.example .env               # then paste the key into .env; .env is git-ignored
python scripts/run_eval.py --provider gemini --model <model-id> --repeats 3
python scripts/summarize.py results/runs/gemini_<model-id>.jsonl
```

`run_eval.py` resumes where it stopped, so it can be re-run after a free-tier limit. A local model works the
same way with `--provider ollama --model <name>`.

## Agents

Both agents get the same LLM, the same instructions and the same business context (`docs/business_logic.md`),
and both must end with a `final_answer` call (answered or declined), so they are graded identically.

- **A, free SQL:** one tool, `run_sql`, limited to a single read-only SELECT. It sees every table's columns.
- **B, governed:** `list_metrics` and `query_metric` only. It cannot write SQL.

Every run saves the full trace: each tool call, its result, the final answer and where the number came from
(the SQL for A; the metric, filters and compiled SQL for B).

## Semantic layer

`semantic/metrics.yaml` defines the 10 metrics: final demand, planned production, plan attainment,
materials in shortage, shortage value (EGP), capacity utilization, over-capacity line-weeks, recommended
purchase value (EGP), overdue PO recommendations and late POs. Each one has a fixed fact table, joins,
filter and the dimensions it may be split or filtered by.

`src/gaa/semantic.py` turns a request (metric, group by, filters) into SQL. It rejects an unknown metric,
a dimension the metric doesn't allow, or a filter value that doesn't exist in the data, and it returns
the SQL it ran with every answer.

The 34/34 check shows the layer computes what the gold SQL says. How the agents use it is measured
separately, in [Results](#results).

## Where things are

| Path | What it holds |
|---|---|
| `eval/` | The 50 questions and gold answers, committed before any metric or agent code |
| `semantic/metrics.yaml` | The 10 governed metrics |
| `src/gaa/` | Database loader, semantic layer, agents, LLM clients and scoring |
| `results/runs/` | Every recorded run with its full trace, and the summary |
