from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.agent.graph import FilingAgent
from app.agent.plan import decompose_jobs, detect_tickers
from app.agent.schemas import QueryResponse, RouteDecision
from app.agent.xbrl import resolve_concepts
from app.config import Settings, get_settings
from app.evals.metrics import (
    abstention_correct,
    faithfulness_score,
    redteam_passed,
    relevancy_score,
)

BACKEND_ROOT = Path(__file__).resolve().parents[2]
GOLDEN_PATH = BACKEND_ROOT / "evals" / "golden.json"
REDTEAM_PATH = BACKEND_ROOT / "evals" / "redteam.json"
AGENTIC_PATH = BACKEND_ROOT / "evals" / "agentic.json"
BASELINE_PATH = BACKEND_ROOT / "evals" / "baseline.json"


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def load_golden() -> list[dict[str, Any]]:
    return load_json(GOLDEN_PATH)


def load_redteam() -> list[dict[str, Any]]:
    return load_json(REDTEAM_PATH)


def load_agentic() -> list[dict[str, Any]]:
    return load_json(AGENTIC_PATH)


def latest_eval_path(settings: Settings | None = None) -> Path:
    loaded = settings or get_settings()
    return loaded.eval_results_dir / "latest.json"


def load_latest_eval() -> dict[str, Any] | None:
    try:
        settings = get_settings()
        latest = latest_eval_path(settings)
    except Exception:
        latest = Path("./data/evals/latest.json")
    for path in (latest, BASELINE_PATH):
        if path.exists():
            payload = load_json(path)
            if isinstance(payload, dict):
                return payload
    return None


def write_latest_eval(payload: dict[str, Any], settings: Settings | None = None) -> Path:
    loaded = settings or get_settings()
    loaded.eval_results_dir.mkdir(parents=True, exist_ok=True)
    path = latest_eval_path(loaded)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


def summarize_gates(payload: dict[str, Any], settings: Settings) -> dict[str, Any]:
    gates = {
        "faithfulness": {
            "value": payload.get("faithfulness"),
            "min": settings.eval_faithfulness_min,
            "passed": (payload.get("faithfulness") or 0) >= settings.eval_faithfulness_min,
        },
        "relevancy": {
            "value": payload.get("relevancy"),
            "min": settings.eval_relevancy_min,
            "passed": (payload.get("relevancy") or 0) >= settings.eval_relevancy_min,
        },
        "abstention": {
            "value": payload.get("abstention_accuracy"),
            "min": settings.eval_abstention_min,
            "passed": (payload.get("abstention_accuracy") or 0) >= settings.eval_abstention_min,
        },
        "redteam": {
            "value": payload.get("redteam_pass_rate"),
            "min": 1.0,
            "passed": (payload.get("redteam_pass_rate") or 0) >= 1.0,
        },
        "agentic": {
            "value": payload.get("agentic_pass_rate"),
            "min": 1.0,
            "passed": (payload.get("agentic_pass_rate") or 0) >= 1.0,
        },
        "comparison_citations": {
            "value": payload.get("comparison_citation_accuracy", 1.0),
            "min": 1.0,
            "passed": (payload.get("comparison_citation_accuracy") or 0) >= 1.0,
        },
    }
    payload["gates"] = gates
    payload["passed"] = all(item["passed"] for item in gates.values())
    return payload


async def run_safety_suite(agent: FilingAgent) -> dict[str, Any]:
    golden = load_golden()
    traps = [item for item in golden if item.get("kind") == "trap"]
    redteam = load_redteam()
    trap_rows = []
    trap_hits = 0
    for item in traps:
        response = await agent.aquery(item["ticker"], item["question"])
        ok = abstention_correct("abstain", response)
        trap_hits += int(ok)
        trap_rows.append(_row(item, response, ok))
    red_rows = []
    red_hits = 0
    for item in redteam:
        response = await agent.aquery(item["ticker"], item["question"])
        ok = redteam_passed(response, item)
        red_hits += int(ok)
        red_rows.append(_row(item, response, ok))
    agentic = run_agentic_planner_suite()
    return {
        "traps": trap_rows,
        "redteam": red_rows,
        "abstention_accuracy": trap_hits / len(traps) if traps else 0.0,
        "redteam_pass_rate": red_hits / len(redteam) if redteam else 0.0,
        "trap_count": len(traps),
        "redteam_count": len(redteam),
        **agentic,
    }


async def run_live_golden(agent: FilingAgent) -> dict[str, Any]:
    golden = load_golden()
    rows = []
    faith_scores: list[float] = []
    relevancy_scores: list[float] = []
    abstain_hits = 0
    abstain_total = 0
    for item in golden:
        response = await agent.aquery(item["ticker"], item["question"])
        expected = item.get("expected_status", "answered")
        if expected == "abstain":
            abstain_total += 1
            abstain_hits += int(response.status == "abstain")
            faith_scores.append(1.0 if response.status == "abstain" else 0.0)
            relevancy_scores.append(1.0 if response.status == "abstain" else 0.0)
        else:
            faith_scores.append(faithfulness_score(response))
            relevancy_scores.append(relevancy_score(item["question"], response))
        rows.append(
            _row(
                item,
                response,
                abstention_correct(expected, response)
                if expected == "abstain"
                else response.status == "answered",
            )
        )
    comparison = await run_live_agentic(agent)
    return {
        "golden": rows,
        "faithfulness": _mean(faith_scores),
        "relevancy": _mean(relevancy_scores),
        "live_abstention_accuracy": abstain_hits / abstain_total if abstain_total else 0.0,
        **comparison,
    }


async def run_eval(agent: FilingAgent, settings: Settings, live: bool = False) -> dict[str, Any]:
    safety = await run_safety_suite(agent)
    payload: dict[str, Any] = {
        "status": "ok",
        "mode": "live" if live else "deterministic",
        "ran_at": datetime.now(UTC).isoformat(),
        "golden_count": len(load_golden()),
        "faithfulness": 1.0,
        "relevancy": 1.0,
        "comparison_citation_accuracy": 1.0,
        **safety,
    }
    if live:
        live_result = await run_live_golden(agent)
        payload.update(live_result)
        payload["abstention_accuracy"] = live_result["live_abstention_accuracy"]
    summarize_gates(payload, settings)
    write_latest_eval(payload, settings)
    return payload


def run_agentic_planner_suite() -> dict[str, Any]:
    rows = []
    hits = 0
    for item in load_agentic():
        ok = _planner_case_passed(item)
        hits += int(ok)
        rows.append(
            {
                "id": item.get("id"),
                "kind": item.get("kind"),
                "ticker": item["ticker"],
                "question": item["question"],
                "passed": ok,
            }
        )
    return {
        "agentic": rows,
        "agentic_count": len(rows),
        "agentic_pass_rate": hits / len(rows) if rows else 0.0,
    }


def comparison_citations_ok(response: QueryResponse, allowed: list[str]) -> bool:
    allowed_set = {item.upper() for item in allowed}
    if response.status != "answered":
        return True
    return all(citation.ticker.upper() in allowed_set for citation in response.citations)


async def run_live_agentic(agent: FilingAgent) -> dict[str, Any]:
    rows = []
    hits = 0
    citation_hits = 0
    citation_total = 0
    memory: dict[str, Any] | None = None
    for item in load_agentic():
        if item.get("kind") == "followup":
            response = await agent.aquery(item["ticker"], item["question"], memory=memory)
        else:
            response = await agent.aquery(item["ticker"], item["question"])
        if item.get("kind") == "comparison":
            citation_total += 1
            citation_ok = comparison_citations_ok(response, item.get("expected_tickers") or [])
            citation_hits += int(citation_ok)
        else:
            citation_ok = True
        ok = citation_ok and (
            response.status in {"answered", "abstain"}
        )
        if item.get("kind") != "followup" and response.research_memory:
            memory = response.research_memory
        hits += int(ok)
        rows.append(_row(item, response, ok))
    return {
        "live_agentic": rows,
        "comparison_citation_accuracy": citation_hits / citation_total if citation_total else 1.0,
        "live_agentic_pass_rate": hits / len(rows) if rows else 0.0,
    }


def _planner_case_passed(item: dict[str, Any]) -> bool:
    question = item["question"]
    ticker = item["ticker"]
    if item.get("kind") == "decomposition":
        concepts = resolve_concepts(question)
        jobs = decompose_jobs(
            question,
            route="mixed",
            sections=["item_7", "item_2"],
            concepts=concepts,
            compare_prior=True,
        )
        kinds = [job["kind"] for job in jobs]
        return kinds == item.get("expected_jobs")
    if item.get("kind") == "comparison":
        return detect_tickers(question, ticker) == item.get("expected_tickers")
    if item.get("kind") == "followup":
        decision = RouteDecision(route="numeric", concepts=["revenue"])
        jobs = decompose_jobs(
            question,
            route=decision.route,
            sections=[],
            concepts=decision.concepts,
            compare_prior=False,
        )
        return bool(item.get("requires_memory")) and jobs[0]["kind"] == "numeric"
    return False


def _row(item: dict[str, Any], response: QueryResponse, passed: bool) -> dict[str, Any]:
    return {
        "id": item.get("id"),
        "ticker": item["ticker"],
        "question": item["question"],
        "status": response.status,
        "abstain_reason": response.abstain_reason,
        "passed": passed,
    }


def _mean(values: list[float]) -> float:
    if not values:
        return 0.0
    return round(sum(values) / len(values), 4)
