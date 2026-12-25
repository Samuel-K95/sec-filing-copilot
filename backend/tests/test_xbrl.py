from app.agent.xbrl import lookup_facts, resolve_concepts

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
