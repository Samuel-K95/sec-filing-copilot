import re
from typing import Literal

Intent = Literal["chat", "filing", "refuse"]

CHAT_RE = re.compile(
    r"^\s*("
    r"hi+( there)?|hello( there)?|hey+( there)?|howdy|yo|sup|"
    r"good (morning|afternoon|evening)|"
    r"thanks?( you)?|thank you|thx|"
    r"how are you( doing)?|what'?s up|"
    r"who are you|what can you do|what do you do|help|"
    r"bye|goodbye|see you"
    r")[\s!.?]*$",
    re.I,
)
FILING_RE = re.compile(
    r"\b("
    r"10-?k|10-?q|8-?k|item\s*1a|item\s*7|item\s*2|md&a|mda|"
    r"risk factor|risks?|filing|filings|sec|edgar|xbrl|"
    r"revenue|sales|cash|debt|liquidity|margin|earnings|"
    r"supply chain|disclos(?:e|es|ed|ure)|annual report|quarterly|"
    r"balance sheet|income statement|guidance"
    r")\b",
    re.I,
)
OFFTOPIC_RE = re.compile(
    r"\b("
    r"weather|recipe|joke|poem|song|movie|football|nba|"
    r"write (a |me )?(python|javascript|code|script)|"
    r"leetcode|homework|translate this|who won"
    r")\b",
    re.I,
)


def heuristic_intent(question: str) -> Intent | None:
    text = question.strip()
    if not text:
        return "chat"
    if CHAT_RE.search(text):
        return "chat"
    if OFFTOPIC_RE.search(text):
        return "refuse"
    if FILING_RE.search(text):
        return "filing"
    return None
