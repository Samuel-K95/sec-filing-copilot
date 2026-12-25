from datetime import date
from typing import Any

from pydantic import BaseModel

CONCEPT_ALIASES = {
    "revenue": [
        "Revenues",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "SalesRevenueNet",
    ],
    "sales": [
        "Revenues",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "SalesRevenueNet",
    ],
    "net_income": ["NetIncomeLoss"],
    "net income": ["NetIncomeLoss"],
    "cash": ["CashAndCashEquivalentsAtCarryingValue", "Cash"],
    "assets": ["Assets"],
    "liabilities": ["Liabilities"],
    "operating_cash_flow": ["NetCashProvidedByUsedInOperatingActivities"],
    "operating cash flow": ["NetCashProvidedByUsedInOperatingActivities"],
    "long_term_debt": ["LongTermDebt", "LongTermDebtNoncurrent"],
    "debt": ["LongTermDebt", "LongTermDebtNoncurrent"],
}


class XbrlFact(BaseModel):
    concept: str
    label: str
    unit: str
    value: float
    period_end: date
    form_type: str | None = None
    accession_no: str | None = None
    fy: int | None = None
    fp: str | None = None
    frame: str | None = None


class XbrlLookupResult(BaseModel):
    facts: list[XbrlFact]
    missing: list[str]


def resolve_concepts(question: str, requested: list[str] | None = None) -> list[str]:
    found: list[str] = []
    haystack = question.lower()
    keys = requested or list(CONCEPT_ALIASES)
    for key in keys:
        if requested or key in haystack:
            canonical = "revenue" if key == "sales" else key.replace(" ", "_")
            if canonical not in found and (requested or key in haystack):
                if canonical in CONCEPT_ALIASES or key in CONCEPT_ALIASES:
                    found.append(canonical)
                else:
                    found.append(key)
    if requested:
        normalized = []
        for item in requested:
            key = item.lower().replace(" ", "_")
            if item.lower() in CONCEPT_ALIASES or key in CONCEPT_ALIASES:
                normalized.append("revenue" if item.lower() == "sales" else key)
        return list(dict.fromkeys(normalized))
    detected = []
    for alias, _ in CONCEPT_ALIASES.items():
        if alias in haystack:
            detected.append("revenue" if alias == "sales" else alias.replace(" ", "_"))
    return list(dict.fromkeys(detected))


def lookup_facts(company_facts: dict[str, Any], concepts: list[str]) -> XbrlLookupResult:
    us_gaap = company_facts.get("facts", {}).get("us-gaap", {})
    facts: list[XbrlFact] = []
    missing: list[str] = []
    for concept in concepts:
        aliases = CONCEPT_ALIASES.get(concept, CONCEPT_ALIASES.get(concept.replace("_", " "), []))
        matched = _latest_facts(us_gaap, aliases, concept)
        if not matched:
            missing.append(concept)
        else:
            facts.extend(matched)
    return XbrlLookupResult(facts=facts, missing=missing)


def _latest_facts(us_gaap: dict[str, Any], aliases: list[str], label: str) -> list[XbrlFact]:
    candidates: list[XbrlFact] = []
    for alias in aliases:
        node = us_gaap.get(alias)
        if not isinstance(node, dict):
            continue
        units = node.get("units", {})
        for unit, rows in units.items():
            if not isinstance(rows, list):
                continue
            for row in rows:
                if not isinstance(row, dict) or "val" not in row or "end" not in row:
                    continue
                form = str(row.get("form") or "")
                if form and not form.startswith(("10-K", "10-Q")):
                    continue
                candidates.append(
                    XbrlFact(
                        concept=alias,
                        label=label,
                        unit=unit,
                        value=float(row["val"]),
                        period_end=row["end"],
                        form_type=form or None,
                        accession_no=row.get("accn"),
                        fy=row.get("fy"),
                        fp=row.get("fp"),
                        frame=row.get("frame"),
                    )
                )
        if candidates:
            break
    annual = [
        fact
        for fact in candidates
        if (fact.fp or "").upper() == "FY" or (fact.form_type or "").startswith("10-K")
    ]
    quarterly = [fact for fact in candidates if (fact.form_type or "").startswith("10-Q")]
    selected: list[XbrlFact] = []
    if annual:
        selected.append(max(annual, key=lambda fact: fact.period_end))
    if quarterly:
        latest_q = max(quarterly, key=lambda fact: fact.period_end)
        if not selected or latest_q.period_end != selected[0].period_end:
            selected.append(latest_q)
    if not selected and candidates:
        selected.append(max(candidates, key=lambda fact: fact.period_end))
    return selected
