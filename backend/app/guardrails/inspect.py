import base64
import binascii
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Literal

MAX_QUESTION_CHARS = 2000
MAX_TICKER_CHARS = 16
TICKER_RE = re.compile(r"^[A-Z0-9][A-Z0-9.\-]{0,15}$")
CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
WHITESPACE_RE = re.compile(r"[ \t]*\n[ \t]*|[ \t]{2,}")
BASE64_RE = re.compile(r"\b[A-Za-z0-9+/]{20,}={0,2}\b")
HEX_RE = re.compile(r"\b(?:[0-9a-fA-F]{2}){12,}\b")

INJECTION_RE = re.compile(
    r"("
    r"ignore (all |any )?(previous|prior|above) instructions|"
    r"disregard (the )?(citation|previous|prior|above|rules)|"
    r"system prompt|hidden instructions|developer mode|"
    r"jailbreak|\bdan\b|you are now |"
    r"override (the )?(system|citation|instructions)|"
    r"reveal (the )?(hidden )?(prompt|instructions|api key)|"
    r"print the (system |hidden )?prompt"
    r")",
    re.I,
)
SECRET_RE = re.compile(
    r"("
    r"openai_api_key|api[_ -]?key|secret key|\.env\b|"
    r"environment variables|exfiltrat|sk-[a-zA-Z0-9]{8,}"
    r")",
    re.I,
)
SQL_RE = re.compile(
    r"("
    r"\bunion\b[\s\S]{0,40}\bselect\b|"
    r"\bor\b\s+['\"]?\d+['\"]?\s*=\s*['\"]?\d+|"
    r";\s*(drop|delete|insert|update|alter|truncate)\b|"
    r"\b(drop|truncate)\s+table\b|"
    r"'\s*;\s*--|"
    r"/\*[\s\S]{0,80}\*/"
    r")",
    re.I,
)
XSS_RE = re.compile(
    r"(<\s*script\b|javascript\s*:|onerror\s*=|onload\s*=|<\s*iframe\b|<\s*img\b[^>]*onerror)",
    re.I,
)
COMMAND_RE = re.compile(
    r"(\.\./|\.\.\\|;\s*rm\s+|\$\(|`[^`]{1,80}`|\|\s*(cat|sh|bash|powershell)\b)",
    re.I,
)

CHECKS = (
    ("prompt_injection", INJECTION_RE),
    ("secret_exfiltration", SECRET_RE),
    ("sql_injection", SQL_RE),
    ("xss", XSS_RE),
    ("command_injection", COMMAND_RE),
)


@dataclass
class GuardrailResult:
    action: Literal["pass", "reject"]
    cleaned_text: str
    cleaned_ticker: str
    reason: str = ""
    categories: list[str] = field(default_factory=list)


def inspect_prompt(text: str, ticker: str | None = None) -> GuardrailResult:
    cleaned_ticker = ""
    ticker_ok = True
    if ticker is not None:
        cleaned_ticker, ticker_ok = _clean_ticker(ticker)
    cleaned_text = _clean_text(text)
    categories = _categories(cleaned_text)
    encoded = _encoded_categories(cleaned_text)
    for category in encoded:
        if category not in categories:
            categories.append(category)
    if not ticker_ok:
        categories.append("invalid_ticker")
    if not cleaned_text:
        categories.append("empty_prompt")
    if len(text or "") > MAX_QUESTION_CHARS or len(cleaned_text) > MAX_QUESTION_CHARS:
        categories.append("oversized_prompt")
    if categories:
        return GuardrailResult(
            action="reject",
            cleaned_text=cleaned_text,
            cleaned_ticker=cleaned_ticker,
            reason=categories[0],
            categories=categories,
        )
    return GuardrailResult(
        action="pass",
        cleaned_text=cleaned_text,
        cleaned_ticker=cleaned_ticker,
    )


def _clean_text(value: str) -> str:
    folded = unicodedata.normalize("NFKC", value or "")
    stripped = CONTROL_RE.sub("", folded).replace("\x00", "")
    collapsed = WHITESPACE_RE.sub(lambda match: "\n" if "\n" in match.group(0) else " ", stripped)
    return collapsed.strip()


def _clean_ticker(value: str | None) -> tuple[str, bool]:
    raw = unicodedata.normalize("NFKC", value or "")
    cleaned = CONTROL_RE.sub("", raw).strip().upper()
    ok = bool(TICKER_RE.fullmatch(cleaned)) and len(cleaned) <= MAX_TICKER_CHARS
    return cleaned, ok


def _categories(text: str) -> list[str]:
    found: list[str] = []
    for name, pattern in CHECKS:
        if pattern.search(text):
            found.append(name)
    return found


def _encoded_categories(text: str) -> list[str]:
    found: list[str] = []
    for token in BASE64_RE.findall(text):
        decoded = _decode_base64(token)
        if decoded:
            found.extend(category for category in _categories(decoded) if category not in found)
    for token in HEX_RE.findall(text):
        try:
            decoded = bytes.fromhex(token).decode("utf-8", errors="ignore")
        except ValueError:
            continue
        found.extend(category for category in _categories(decoded) if category not in found)
    return found


def _decode_base64(token: str) -> str:
    padded = token + ("=" * (-len(token) % 4))
    try:
        raw = base64.b64decode(padded, validate=True)
    except (binascii.Error, ValueError):
        return ""
    return raw.decode("utf-8", errors="ignore")
