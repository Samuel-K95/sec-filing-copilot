from __future__ import annotations

import json
from typing import Any

from app.agent.xbrl import XbrlFact
from app.indexing.models import RetrievedChunk


def empty_memory() -> dict[str, Any]:
    return {
        "tickers": [],
        "jobs": [],
        "notes": [],
        "concepts": [],
        "critic_notes": [],
        "parser_version": "",
        "primary_ticker": "",
    }


def parse_memory(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        payload = raw
    elif isinstance(raw, str) and raw.strip():
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            return empty_memory()
    else:
        return empty_memory()
    if not isinstance(payload, dict):
        return empty_memory()
    memory = empty_memory()
    memory.update({key: payload.get(key, memory[key]) for key in memory})
    if not isinstance(memory["notes"], list):
        memory["notes"] = []
    if not isinstance(memory["tickers"], list):
        memory["tickers"] = []
    if not isinstance(memory["jobs"], list):
        memory["jobs"] = []
    if not isinstance(memory["concepts"], list):
        memory["concepts"] = []
    if not isinstance(memory["critic_notes"], list):
        memory["critic_notes"] = []
    return memory


def memory_is_usable(
    memory: dict[str, Any] | None,
    *,
    primary_ticker: str,
    parser_version: str,
) -> bool:
    if not memory:
        return False
    parsed = parse_memory(memory)
    if not parsed.get("notes") and not parsed.get("concepts"):
        return False
    stored_parser = str(parsed.get("parser_version") or "")
    if stored_parser and stored_parser != parser_version:
        return False
    stored_primary = str(parsed.get("primary_ticker") or "").upper()
    if stored_primary and stored_primary != primary_ticker.upper():
        return False
    return True


def memory_accessions(memory: dict[str, Any], ticker: str) -> list[str]:
    accessions: list[str] = []
    for note in parse_memory(memory).get("notes") or []:
        if not isinstance(note, dict):
            continue
        if str(note.get("ticker") or "").upper() != ticker.upper():
            continue
        accession = str(note.get("accession_no") or "").strip()
        if accession and accession not in accessions:
            accessions.append(accession)
    return accessions


def memory_sections(memory: dict[str, Any], ticker: str) -> list[str]:
    sections: list[str] = []
    for note in parse_memory(memory).get("notes") or []:
        if not isinstance(note, dict):
            continue
        if str(note.get("ticker") or "").upper() != ticker.upper():
            continue
        section = str(note.get("section") or "").strip()
        if section and section not in sections:
            sections.append(section)
    return sections


def memory_concepts(memory: dict[str, Any]) -> list[str]:
    concepts: list[str] = []
    for item in parse_memory(memory).get("concepts") or []:
        value = str(item).strip()
        if value and value not in concepts:
            concepts.append(value)
    return concepts


def build_research_memory(
    *,
    primary_ticker: str,
    tickers: list[str],
    jobs: list[dict[str, Any]],
    chunks: list[RetrievedChunk],
    facts: list[XbrlFact],
    critic_notes: list[str],
    parser_version: str,
) -> dict[str, Any]:
    notes: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for chunk in chunks:
        key = (chunk.ticker.upper(), chunk.accession_no, chunk.section)
        if key in seen:
            continue
        seen.add(key)
        notes.append(
            {
                "ticker": chunk.ticker.upper(),
                "cik": chunk.cik,
                "accession_no": chunk.accession_no,
                "form_type": chunk.form_type,
                "filing_date": str(chunk.filing_date),
                "section": chunk.section,
            }
        )
    concepts: list[str] = []
    for fact in facts:
        label = fact.label or fact.concept
        if label and label not in concepts:
            concepts.append(label)
        ticker = (fact.ticker or primary_ticker).upper()
        key = (ticker, fact.accession_no or "", fact.concept)
        if key in seen:
            continue
        seen.add(key)
        notes.append(
            {
                "ticker": ticker,
                "cik": fact.cik,
                "accession_no": fact.accession_no,
                "form_type": fact.form_type,
                "filing_date": str(fact.period_end),
                "section": None,
                "concept": fact.concept,
                "period_end": str(fact.period_end),
            }
        )
    return {
        "tickers": [item.upper() for item in tickers],
        "jobs": [
            {
                "id": job.get("id"),
                "kind": job.get("kind"),
                "sections": job.get("sections") or [],
                "concepts": job.get("concepts") or [],
                "compare_prior": bool(job.get("compare_prior")),
            }
            for job in jobs
        ],
        "notes": notes,
        "concepts": concepts,
        "critic_notes": list(critic_notes)[:8],
        "parser_version": parser_version,
        "primary_ticker": primary_ticker.upper(),
    }


def memory_fingerprint(memory: dict[str, Any] | None) -> str:
    parsed = parse_memory(memory or {})
    compact = {
        "tickers": parsed.get("tickers") or [],
        "notes": [
            {
                "ticker": note.get("ticker"),
                "accession_no": note.get("accession_no"),
                "section": note.get("section"),
                "concept": note.get("concept"),
            }
            for note in parsed.get("notes") or []
            if isinstance(note, dict)
        ],
        "parser_version": parsed.get("parser_version") or "",
    }
    return json.dumps(compact, sort_keys=True, separators=(",", ":"))
