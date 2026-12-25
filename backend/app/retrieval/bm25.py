import math
import re
from collections import Counter

TOKEN_RE = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    return TOKEN_RE.findall(text.lower())


def bm25_rank(
    query: str,
    documents: list[tuple[str, str]],
    k1: float = 1.5,
    b: float = 0.75,
) -> list[tuple[str, float]]:
    tokenized = [(doc_id, tokenize(text)) for doc_id, text in documents]
    if not tokenized:
        return []
    avgdl = sum(len(tokens) for _, tokens in tokenized) / len(tokenized)
    df: Counter[str] = Counter()
    for _, tokens in tokenized:
        df.update(set(tokens))
    query_terms = tokenize(query)
    n_docs = len(tokenized)
    scored: list[tuple[str, float]] = []
    for doc_id, tokens in tokenized:
        tf = Counter(tokens)
        score = 0.0
        doc_len = len(tokens) or 1
        for term in query_terms:
            if term not in tf:
                continue
            idf = math.log(1 + (n_docs - df[term] + 0.5) / (df[term] + 0.5))
            freq = tf[term]
            denom = freq + k1 * (1 - b + b * doc_len / (avgdl or 1))
            score += idf * (freq * (k1 + 1) / denom)
        scored.append((doc_id, score))
    scored.sort(key=lambda item: item[1], reverse=True)
    return scored
