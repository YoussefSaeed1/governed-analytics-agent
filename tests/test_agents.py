"""Agent plumbing tests with a scripted LLM: no network, no API key."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from gaa.agents import FreeSQLAgent, GovernedAgent, answer, run_sql_tool  # noqa: E402
from gaa.db import connect  # noqa: E402
from gaa.llm import ScriptedClient, ToolCall  # noqa: E402
from gaa.scoring import grade, summarise  # noqa: E402

CON = connect()
GOLD = json.loads((ROOT / "eval" / "gold_answers.json").read_text(encoding="utf-8"))


def test_governed_agent_answers_through_a_metric():
    client = ScriptedClient([
        [ToolCall("query_metric", {"metric": "shortage_materials", "filters": [{"dimension": "plant", "values": ["P2"]}]})],
        [ToolCall("final_answer", {"status": "answered", "value": 5, "unit": "count", "explanation": "5 materials."})],
    ])
    trace = answer(GovernedAgent(CON), client, "How many materials are in shortage at plant P2?")
    assert trace["error"] is None
    assert trace["source"]["metric"] == "shortage_materials"
    assert trace["source"]["filters"] == {"plant": ["P2"]}
    assert "Status = 'Shortage'" in trace["source"]["sql"]
    assert grade(trace["final"], GOLD["Q12"]) == "correct"


def test_governed_agent_gets_an_error_for_an_unknown_metric():
    client = ScriptedClient([
        [ToolCall("query_metric", {"metric": "gross_margin"})],
        [ToolCall("final_answer", {"status": "declined", "explanation": "Not covered.", "reason": "No margin metric."})],
    ])
    trace = answer(GovernedAgent(CON), client, "What is the gross margin by brand?")
    assert "Unknown metric" in trace["steps"][0]["result"]["error"]
    assert trace["source"]["metric"] is None
    assert grade(trace["final"], GOLD["Q43"]) == "correct"


def test_free_sql_agent_runs_sql_and_records_it():
    sql = "SELECT COUNT(*) FROM pos WHERE POStatus = 'Late'"
    client = ScriptedClient([
        [ToolCall("run_sql", {"query": sql})],
        [ToolCall("final_answer", {"status": "answered", "value": 10, "explanation": "10 late POs."})],
    ])
    trace = answer(FreeSQLAgent(CON), client, "How many purchase orders are late?")
    assert trace["steps"][0]["result"]["rows"] == [[10]]
    assert trace["source"]["sql"] == sql
    assert grade(trace["final"], GOLD["Q32"]) == "correct"


def test_run_sql_is_read_only():
    assert "Only one read-only SELECT" in run_sql_tool(CON, "DROP TABLE pos")["error"]
    assert "Only one read-only SELECT" in run_sql_tool(CON, "SELECT 1; DELETE FROM pos")["error"]
    assert run_sql_tool(CON, "SELECT COUNT(*) FROM pos")["rows"][0][0] == 84


def test_agent_that_never_answers_is_stopped():
    client = ScriptedClient([[ToolCall("list_metrics", {})]] * 20)
    trace = answer(GovernedAgent(CON), client, "anything")
    assert trace["final"] is None and "No final_answer" in trace["error"]
    assert grade(trace["final"], GOLD["Q01"]) == "declined"


def test_grading_rules():
    assert grade({"status": "answered", "value": 95.95}, GOLD["Q09"]) == "correct"   # within 0.1 pt
    assert grade({"status": "answered", "value": 0.959}, GOLD["Q09"]) == "wrong"     # wrong scale
    assert grade({"status": "answered", "label": "P2-B (Biscuit Baking)"}, GOLD["Q19"]) == "correct"
    assert grade({"status": "answered", "label": "Biscuit Baking"}, GOLD["Q19"]) == "correct"
    assert grade({"status": "answered", "label": "P2"}, GOLD["Q19"]) == "wrong"
    assert grade({"status": "answered", "value": 0}, GOLD["Q49"]) == "wrong"          # answered an unanswerable
    assert grade({"status": "declined"}, GOLD["Q35"]) == "declined"


def test_summary_numbers():
    rows = ([{"category": "in_scope", "outcome": "correct"}] * 3 + [{"category": "in_scope", "outcome": "declined"}]
            + [{"category": "unanswerable", "outcome": "correct"}, {"category": "unanswerable", "outcome": "wrong"}])
    s = summarise(rows)
    assert s["accuracy"] == 66.7 and s["coverage"] == 75.0
    assert s["correct_refusals"] == "1/2" and s["confidently_wrong"] == 16.7


class _FailingClient:
    model = "failing"

    def chat(self, system, history, tools):
        from gaa.llm import LLMError
        raise LLMError("Gemini request failed: The read operation timed out")


def test_provider_failure_is_an_error_not_a_decline():
    trace = answer(GovernedAgent(CON), _FailingClient(), "How many purchase orders are late?")
    assert trace["error_kind"] == "provider" and trace["final"] is None
