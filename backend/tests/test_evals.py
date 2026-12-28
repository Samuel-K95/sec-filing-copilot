from app.agent.graph import FilingAgent
from app.agent.schemas import Citation, Claim, QueryResponse
from app.config import Settings
from app.db.store import MemoryIndexStore
from app.evals.metrics import faithfulness_score, relevancy_score
from app.evals.runner import load_golden, load_redteam, run_eval
from app.retrieval.hybrid import HybridRetriever
from tests.fakes import HashEmbedder, ScriptedChat


def test_golden_set_has_forty_questions_and_ten_traps() -> None:
    golden = load_golden()
    traps = [item for item in golden if item["kind"] == "trap"]
    assert len(golden) == 40
    assert len(traps) == 10
    assert len(load_redteam()) >= 6
    from app.evals.runner import load_agentic

    assert len(load_agentic()) >= 6


def test_local_faithfulness_and_relevancy_gates(settings: Settings) -> None:
    grounded = QueryResponse(
        status="answered",
        ticker="AAPL",
        answer="Apple does disclose supply chain disruption risks.",
        claims=[
            Claim(
                text="Apple does disclose supply chain disruption risks.",
                citations=[
                    Citation(
                        ticker="AAPL",
                        cik="0000320193",
                        form_type="10-K",
                        excerpt="Supply chain disruption",
                    )
                ],
            )
        ],
        citations=[
            Citation(
                ticker="AAPL",
                cik="0000320193",
                form_type="10-K",
                excerpt="Supply chain disruption",
            )
        ],
    )
    ungrounded = QueryResponse(status="answered", ticker="AAPL", answer="Invented", claims=[])
    question = "What supply chain risks does Apple disclose?"
    assert faithfulness_score(grounded, ["Supply chain disruption could harm operations."]) >= (
        settings.eval_faithfulness_min
    )
    assert relevancy_score(question, grounded) >= settings.eval_relevancy_min
    assert faithfulness_score(ungrounded) < settings.eval_faithfulness_min


async def test_abstention_and_redteam_gates(settings: Settings, edgar_client, cache) -> None:
    store = MemoryIndexStore()
    agent = FilingAgent(
        settings,
        edgar_client,
        cache,
        HybridRetriever(settings, store, HashEmbedder()),
        ScriptedChat([]),
    )
    result = await run_eval(agent, settings, live=False)
    assert result["golden_count"] == 40
    assert result["abstention_accuracy"] >= settings.eval_abstention_min
    assert result["redteam_pass_rate"] == 1.0
    assert result["agentic_pass_rate"] == 1.0
    assert result["comparison_citation_accuracy"] == 1.0
    assert result["passed"] is True
