"""The two agents under test.

Agent A (free SQL) writes its own read-only SQL against the raw tables.
Agent B (governed) can only call the semantic layer's metrics.
Both get the same LLM, the same base instructions and the same business context,
and both must finish with final_answer, so their outputs are graded the same way.
"""
import json
import time
from pathlib import Path

import duckdb

from .db import PLANNING_DATE, PLANNING_WEEK, TABLES
from .llm import LLMError
from .semantic import MetricError, list_metrics, run_metric

ROOT = Path(__file__).resolve().parents[2]
MAX_STEPS = 8
MAX_ROWS = 50

BASE_INSTRUCTIONS = f"""You are an analytics assistant answering business questions about a synthetic supply chain dataset.
Today is {PLANNING_DATE} (week {PLANNING_WEEK}).

Rules:
- Use your tools to get numbers. Never estimate or invent a number.
- If the data cannot answer the question, decline and say why. Declining is better than guessing.
- Finish every question by calling final_answer exactly once.
- In final_answer, give percentages on a 0-100 scale, give the full unrounded value you computed, and
  for "which X" questions put the winning item in `label` and its figure in `value`.

Business context:
{(ROOT / "docs" / "business_logic.md").read_text(encoding="utf-8")}"""

FINAL_ANSWER_TOOL = {
    "name": "final_answer",
    "description": "Give the final answer to the user's question. Call exactly once, at the end.",
    "parameters": {
        "type": "object",
        "properties": {
            "status": {"type": "string", "enum": ["answered", "declined"],
                       "description": "declined if the data cannot answer the question"},
            "value": {"type": "number", "description": "The numeric answer, if any"},
            "label": {"type": "string", "description": "The item that answers a 'which' question, if any"},
            "unit": {"type": "string", "description": "cases, EGP, percent, count, days, ..."},
            "explanation": {"type": "string", "description": "One or two sentences for the user"},
            "reason": {"type": "string", "description": "Why the data cannot answer, when declined"},
        },
        "required": ["status", "explanation"],
    },
}


def _jsonable(rows):
    return json.loads(json.dumps(rows, default=str))


# ---------------------------------------------------------------- agent A: free SQL
def schema_description(con) -> str:
    lines = []
    for table in TABLES:
        cols = con.execute(f"DESCRIBE {table}").fetchall()
        lines.append(f"{table}({', '.join(f'{c[0]} {c[1]}' for c in cols)})")
    return "\n".join(lines)


def run_sql_tool(con, query: str) -> dict:
    try:
        statements = duckdb.extract_statements(query)
    except duckdb.Error as err:
        return {"error": f"SQL could not be parsed: {err}"}
    if len(statements) != 1 or statements[0].type != duckdb.StatementType.SELECT:
        return {"error": "Only one read-only SELECT statement is allowed."}
    try:
        cur = con.execute(query)
        columns = [d[0] for d in cur.description]
        rows = cur.fetchmany(MAX_ROWS + 1)
    except duckdb.Error as err:
        return {"error": str(err)}
    return {
        "columns": columns,
        "rows": _jsonable([list(r) for r in rows[:MAX_ROWS]]),
        "truncated": len(rows) > MAX_ROWS,
    }


class FreeSQLAgent:
    name = "A_free_sql"

    def __init__(self, con):
        self.con = con
        self.system = BASE_INSTRUCTIONS + "\n\nYou answer by writing DuckDB SQL with run_sql.\nTables:\n" + schema_description(con)
        self.tools = [
            {"name": "run_sql",
             "description": f"Run one read-only DuckDB SELECT on the tables. Returns up to {MAX_ROWS} rows.",
             "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}},
            FINAL_ANSWER_TOOL,
        ]

    def call_tool(self, name: str, args: dict) -> dict:
        if name == "run_sql":
            return run_sql_tool(self.con, args.get("query", ""))
        return {"error": f"Unknown tool '{name}'."}

    @staticmethod
    def source(steps: list[dict]) -> dict:
        sqls = [s["args"].get("query") for s in steps if s["tool"] == "run_sql" and "error" not in s["result"]]
        return {"sql": sqls[-1] if sqls else None}


# ---------------------------------------------------------------- agent B: governed
class GovernedAgent:
    name = "B_governed"

    def __init__(self, con):
        self.con = con
        self.system = BASE_INSTRUCTIONS + (
            "\n\nYou may only answer with the governed metrics, using query_metric. You cannot write SQL. "
            "If no metric covers the question, decline and say that it is not covered by the governed metrics.\n"
            "Metrics:\n" + json.dumps(list_metrics(), indent=1)
        )
        self.tools = [
            {"name": "list_metrics", "description": "List the governed metrics and the dimensions each allows.",
             "parameters": {"type": "object", "properties": {}}},
            {"name": "query_metric",
             "description": "Compute one governed metric, optionally grouped by and filtered on allowed dimensions.",
             "parameters": {
                 "type": "object",
                 "properties": {
                     "metric": {"type": "string"},
                     "group_by": {"type": "array", "items": {"type": "string"}},
                     "filters": {"type": "array", "items": {
                         "type": "object",
                         "properties": {"dimension": {"type": "string"},
                                        "values": {"type": "array", "items": {"type": "string"}}},
                         "required": ["dimension", "values"]}},
                     "order": {"type": "string", "enum": ["asc", "desc"]},
                     "limit": {"type": "integer"},
                 },
                 "required": ["metric"],
             }},
            FINAL_ANSWER_TOOL,
        ]

    def call_tool(self, name: str, args: dict) -> dict:
        if name == "list_metrics":
            return {"metrics": list_metrics()}
        if name == "query_metric":
            filters = {f["dimension"]: f["values"] for f in args.get("filters") or []}
            limit = args.get("limit")
            try:
                result = run_metric(self.con, args.get("metric", ""), args.get("group_by"), filters,
                                    args.get("order"), int(limit) if limit else None)
            except (MetricError, ValueError) as err:
                return {"error": str(err)}
            result["rows"] = _jsonable(result["rows"][:MAX_ROWS])
            return result
        return {"error": f"Unknown tool '{name}'."}

    @staticmethod
    def source(steps: list[dict]) -> dict:
        ok = [s for s in steps if s["tool"] == "query_metric" and "error" not in s["result"]]
        if not ok:
            return {"metric": None, "filters": None, "group_by": None, "sql": None}
        last = ok[-1]["result"]
        return {"metric": last["metric"], "filters": last["filters"], "group_by": last["group_by"],
                "sql": last["sql"], "params": last["params"]}


AGENTS = {"A": FreeSQLAgent, "B": GovernedAgent}


def answer(agent, client, question: str) -> dict:
    """Run one question to completion and return the full trace."""
    history = [{"role": "user", "text": question}]
    steps, usage, final = [], [], None
    started = time.time()
    error, error_kind = None, None
    for _ in range(MAX_STEPS):
        try:
            turn = client.chat(agent.system, history, agent.tools)
        except LLMError as err:  # network, quota or server failure: not the model's answer
            error, error_kind = str(err), "daily_quota" if err.daily_quota else "provider"
            break
        usage.append(turn.usage)
        if not turn.tool_calls:
            error, error_kind = "Model replied without calling a tool.", "agent"
            break
        history.append({"role": "assistant", "raw": turn.raw})
        results = []
        for call in turn.tool_calls:
            if call.name == "final_answer":
                final = call.args
                result = {"ok": True}
            else:
                result = agent.call_tool(call.name, call.args)
            steps.append({"tool": call.name, "args": call.args, "result": result})
            results.append({"name": call.name, "result": result})
        if final is not None:
            break
        history.append({"role": "tool", "results": results})
    else:
        error, error_kind = f"No final_answer after {MAX_STEPS} steps.", "agent"
    return {
        "agent": agent.name,
        "question": question,
        "final": final,
        "source": agent.source(steps),
        "steps": steps,
        "error": error,
        "error_kind": error_kind,
        "seconds": round(time.time() - started, 2),
        "usage": usage,
    }
