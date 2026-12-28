# Design choices

## Evidence over fluency

Filing answers are useful only when a reviewer can open the cited excerpt or XBRL fact. The system therefore treats model text as a draft. The deterministic grader decides whether that draft can be shown.

## Separate conversation from research

A top intent layer handles greetings, capability questions, and refusals. Those turns never enter the filing graph. That keeps ordinary chat fast and stops the retriever from being used as a general chatbot.

## Guardrails before generation

Prompt injection, secret exfiltration, SQL/XSS, path abuse, and encoded payloads are inspected before retrieval. A blocked turn abstains or refuses without searching filings.

## Session ticker lock

The dropdown is the research scope. Follow-up rewrite can clarify a question. It cannot switch companies. That prevents a later "what about NVIDIA?" from silently changing an Apple thread unless the user changes the ticker.

## `ALL` is fan-out, not a blended prompt

Cross-company questions research each seed ticker as its own job. Citations stay attached to the company that filed the excerpt or reported the fact.

## Web search is context

Web snippets help with current background and source links. Citation `source` remains `filing` or `xbrl`. The UI lists web sources separately from filing citation cards.

## Critics cannot waive the grader

The evidence critic can retry weak retrieval. It cannot approve a citation. If the grader fails after the generate retry, the API abstains.

## Research memory stores pointers

Threads keep accessions, sections, concepts, parser version, and primary ticker. They do not keep chunk text as memory. Later turns can reuse the research trail without treating old model prose as evidence.

## Fail closed

Missing evidence, failed citations, unknown tickers, empty indexes, and provider errors do not produce an uncited filing answer. The API abstains or returns a typed error.

## Operator keys with user override

The default path uses operator Gemini keys with rotation and lite-model fallback. A signed-in user can store an encrypted OpenRouter key and pick a chat model. Embeddings stay on the operator Gemini embedding model so the index remains consistent.
