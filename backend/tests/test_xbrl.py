from app.agent.xbrl import lookup_facts, resolve_concepts

STALE_REVENUE_FACTS = {
    "facts": {
        "us-gaap": {
            "Revenues": {
                "units": {
                    "USD": [
                        {
                            "val": 265595000000,
                            "start": "2017-10-01",
                            "end": "2018-09-29",
                            "fy": 2018,
                            "fp": "FY",
                            "form": "10-K",
                            "accn": "0000320193-18-000145",
                        }
                    ]
                }
            },
            "RevenueFromContractWithCustomerExcludingAssessedTax": {
                "units": {
                    "USD": [
                        {
                            "val": 478834000000,
                            "start": "2025-09-28",
                            "end": "2026-09-26",
                            "fy": 2026,
                            "fp": "FY",
                            "form": "10-K",
                            "accn": "0000320193-26-000026",
                        },
                        {
                            "val": 109417000000,
                            "start": "2026-03-29",
                            "end": "2026-06-27",
                            "fy": 2026,
                            "fp": "Q3",
                            "form": "10-Q",
                            "accn": "0000320193-26-000020",
                        },
                        {
                            "val": 364357000000,
                            "start": "2025-09-28",
                            "end": "2026-06-27",
                            "fy": 2026,
                            "fp": "Q3",
                            "form": "10-Q",
                            "accn": "0000320193-26-000020",
                        },
                    ]
                }
            },
        }
    }
}

FACTS = {
    "facts": {
        "us-gaap": {
            "Revenues": {
                "units": {
                    "USD": [
                        {
                            "val": 383285000000,
                            "end": "2023-09-30",
                            "fy": 2023,
                            "fp": "FY",
                            "form": "10-K",
                            "accn": "0000320193-23-000106",
                        },
                        {
                            "val": 90753000000,
                            "end": "2024-06-29",
                            "fy": 2024,
                            "fp": "Q3",
                            "form": "10-Q",
                            "accn": "0000320193-24-000081",
                        },
                    ]
                }
            }
        }
    }
}


def test_resolve_revenue_alias() -> None:
    assert "revenue" in resolve_concepts("What was Apple revenue last year?")
    assert resolve_concepts("", ["Revenue", "Net Sales"]) == ["revenue"]


def test_lookup_returns_annual_and_quarterly() -> None:
    result = lookup_facts(FACTS, ["revenue"])
    assert not result.missing
    values = {fact.value for fact in result.facts}
    assert 383285000000 in values
    assert 90753000000 in values


def test_missing_concept() -> None:
    result = lookup_facts(FACTS, ["cash"])
    assert result.missing == ["cash"]
    assert result.facts == []


def test_lookup_prefers_latest_revenue_alias_and_quarter_duration() -> None:
    result = lookup_facts(STALE_REVENUE_FACTS, ["Revenue"])
    values = {fact.value for fact in result.facts}
    assert 478834000000 in values
    assert 109417000000 in values
    assert 265595000000 not in values
    assert 364357000000 not in values


def test_lookup_includes_prior_annual_when_requested() -> None:
    result = lookup_facts(STALE_REVENUE_FACTS, ["revenue"], include_prior=True)
    annual = [fact for fact in result.facts if fact.fp == "FY"]
    values = {fact.value for fact in annual}
    assert 478834000000 in values
    assert 265595000000 in values
