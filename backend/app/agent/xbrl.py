from datetime import date
from typing import Any

from pydantic import BaseModel

REVENUE_ALIASES = [
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "Revenues",
    "SalesRevenueNet",
]
CONCEPT_ALIASES = {
    "revenue": REVENUE_ALIASES,
    "sales": REVENUE_ALIASES,
    "net_income": ["NetIncomeLoss"],
    "net income": ["NetIncomeLoss"],
    "cash": [
        "CashAndCashEquivalentsAtCarryingValue",
        "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
        "CashAndDueFromBanks",
        "Cash",
    ],
    "assets": ["Assets"],
    "liabilities": ["Liabilities"],
    "operating_cash_flow": ["NetCashProvidedByUsedInOperatingActivities"],
    "operating cash flow": ["NetCashProvidedByUsedInOperatingActivities"],
    "long_term_debt": [
        "LongTermDebtNoncurrent",
        "LongTermDebt",
        "LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities",
        "LongTermDebtAndCapitalLeaseObligations",
    ],
    "debt": [
        "LongTermDebtNoncurrent",
        "LongTermDebt",
        "LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities",
        "LongTermDebtAndCapitalLeaseObligations",
    ],
}
CONCEPT_SYNONYMS = {
    "revenue": "revenue",
    "revenues": "revenue",
    "sales": "revenue",
    "net sales": "revenue",
    "net_sales": "revenue",
    "total revenue": "revenue",
    "total_revenue": "revenue",
    "net income": "net_income",
    "net_income": "net_income",
    "earnings": "net_income",
    "cash": "cash",
    "assets": "assets",
    "liabilities": "liabilities",
    "operating cash flow": "operating_cash_flow",
    "operating_cash_flow": "operating_cash_flow",
    "long term debt": "long_term_debt",
    "long_term_debt": "long_term_debt",
    "debt": "long_term_debt",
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
    ticker: str = ""
    cik: str = ""


class XbrlLookupResult(BaseModel):
    facts: list[XbrlFact]
    missing: list[str]


def canonical_concept(name: str) -> str | None:
    raw = name.strip().lower().replace("-", " ")
    underscored = raw.replace(" ", "_")
    if raw in CONCEPT_SYNONYMS:
        return CONCEPT_SYNONYMS[raw]
    if underscored in CONCEPT_SYNONYMS:
        return CONCEPT_SYNONYMS[underscored]
    if "revenue" in raw or raw.endswith(" sales") or raw == "sales":
        return "revenue"
    if "net income" in raw or raw == "earnings":
        return "net_income"
    if "cash flow" in raw:
        return "operating_cash_flow"
    if raw == "cash" or raw.endswith(" cash"):
        return "cash"
    if "long term debt" in raw or raw == "debt":
        return "long_term_debt"
    if raw in CONCEPT_ALIASES or underscored in CONCEPT_ALIASES:
        return underscored if underscored in CONCEPT_SYNONYMS else raw.replace(" ", "_")
    return None


def resolve_concepts(question: str, requested: list[str] | None = None) -> list[str]:
    found: list[str] = []
    if requested:
        for item in requested:
            canonical = canonical_concept(str(item))
            if canonical and canonical not in found:
                found.append(canonical)
        if found:
            return found
    haystack = question.lower()
    detected: list[str] = []
    for alias, canonical in CONCEPT_SYNONYMS.items():
        token = alias.replace("_", " ")
        if token in haystack and canonical not in detected:
            detected.append(canonical)
    return detected


def lookup_facts(
    company_facts: dict[str, Any],
    concepts: list[str],
    include_prior: bool = False,
    ticker: str = "",
    cik: str = "",
) -> XbrlLookupResult:
    us_gaap = company_facts.get("facts", {}).get("us-gaap", {})
    facts: list[XbrlFact] = []
    missing: list[str] = []
    resolved = resolve_concepts("", concepts) or [
        canonical_concept(concept) or concept for concept in concepts
    ]
    for concept in resolved:
        aliases = CONCEPT_ALIASES.get(concept, CONCEPT_ALIASES.get(concept.replace("_", " "), []))
        matched = _latest_facts(us_gaap, aliases, concept, include_prior=include_prior)
        if not matched:
            missing.append(concept)
        else:
            facts.extend(matched)
    stamped = [
        fact.model_copy(update={"ticker": ticker.upper(), "cik": cik}) if ticker or cik else fact
        for fact in facts
    ]
    return XbrlLookupResult(facts=stamped, missing=missing)


def _latest_facts(
    us_gaap: dict[str, Any],
    aliases: list[str],
    label: str,
    include_prior: bool = False,
) -> list[XbrlFact]:
    candidates: list[tuple[XbrlFact, int | None]] = []
    for alias in aliases:
        node = us_gaap.get(alias)
        if not isinstance(node, dict):
            continue
        units = node.get("units", {})
        unit_names = ["USD"] if "USD" in units else list(units)
        for unit in unit_names:
            rows = units.get(unit)
            if not isinstance(rows, list):
                continue
            for row in rows:
                if not isinstance(row, dict) or "val" not in row or "end" not in row:
                    continue
                form = str(row.get("form") or "")
                if form and not form.startswith(("10-K", "10-Q")):
                    continue
                candidates.append(
                    (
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
                        ),
                        _duration_days(row),
                    )
                )
    annual = [
        item
        for item in candidates
        if _is_annual(item[0], item[1])
    ]
    quarterly = [
        item
        for item in candidates
        if _is_quarter(item[0], item[1])
    ]
    selected: list[XbrlFact] = []
    if annual:
        latest_annual = _best_fact(annual)
        selected.append(latest_annual)
        if include_prior:
            prior_annual = [
                item for item in annual if item[0].period_end < latest_annual.period_end
            ]
            if prior_annual:
                selected.append(_best_fact(prior_annual))
    if quarterly:
        latest_q = _best_fact(quarterly)
        if not selected or latest_q.period_end != selected[0].period_end:
            selected.append(latest_q)
    if not selected and candidates:
        selected.append(_best_fact(candidates))
    return selected


def _duration_days(row: dict[str, Any]) -> int | None:
    start = row.get("start")
    end = row.get("end")
    if not start or not end:
        return None
    try:
        return (date.fromisoformat(str(end)) - date.fromisoformat(str(start))).days
    except ValueError:
        return None


def _is_annual(fact: XbrlFact, duration: int | None) -> bool:
    annual_form = (fact.fp or "").upper() == "FY" or (fact.form_type or "").startswith("10-K")
    if not annual_form:
        return False
    return duration is None or duration >= 300


def _is_quarter(fact: XbrlFact, duration: int | None) -> bool:
    if not (fact.form_type or "").startswith("10-Q"):
        return False
    return duration is None or duration <= 120


def _best_fact(items: list[tuple[XbrlFact, int | None]]) -> XbrlFact:
    def sort_key(item: tuple[XbrlFact, int | None]) -> tuple:
        fact, duration = item
        return (fact.period_end, duration or 0, fact.value)

    return max(items, key=sort_key)[0]
