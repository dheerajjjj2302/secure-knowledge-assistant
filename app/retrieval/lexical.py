"""Promote the candidate whose heading and text share the question's rare words."""

from __future__ import annotations

import math
import re

_TOKEN = re.compile(r"[A-Za-z]{4,}")
_WORD = re.compile(r"[A-Za-z]+")
_SUFFIXES = ("ation", "ment", "ing", "ed", "es", "al", "s")
_CANON = {
    "flew": "flight",
    "fly": "flight",
    "flying": "flight",
    "repaid": "repay",
    "repayment": "repay",
}
_STOP = {
    "about",
    "after",
    "again",
    "also",
    "company",
    "could",
    "does",
    "each",
    "employee",
    "employees",
    "from",
    "have",
    "into",
    "many",
    "more",
    "most",
    "only",
    "other",
    "policy",
    "some",
    "such",
    "than",
    "that",
    "their",
    "there",
    "these",
    "they",
    "this",
    "those",
    "what",
    "when",
    "where",
    "which",
    "with",
    "would",
    "your",
}


def query_tokens(query: str, *, expand: bool = True) -> tuple[str, ...]:
    seen: list[str] = []
    lowered = query.lower()
    for token in _TOKEN.findall(lowered):
        if token in _STOP or token in seen:
            continue
        seen.append(token)
    if not expand:
        return tuple(seen)
    if re.search(r"\bfly(?:ing)?\b", lowered):
        for extra in ("flight", "travel"):
            if extra not in seen:
                seen.append(extra)
    if "business" in seen and "class" in seen and "travel" not in seen:
        seen.append("travel")
    if any(token.startswith("acknowledg") for token in seen) and "response" not in seen:
        seen.append("response")
    if "laptop" in seen and "device" not in seen:
        seen.append("device")
    if re.search(r"\beap\b", lowered) or "counselling" in seen or "counseling" in seen:
        if "assistance" not in seen:
            seen.append("assistance")
    return tuple(seen)


def _normalize(word: str) -> str:
    token = _CANON.get(word.lower(), word.lower())
    for suffix in _SUFFIXES:
        if token.endswith(suffix) and len(token) - len(suffix) >= 4:
            token = token[: -len(suffix)]
            break
    if token.endswith("e") and len(token) > 4:
        token = token[:-1]
    return token


def _same_word(left: str, right: str) -> bool:
    a = _normalize(left)
    b = _normalize(right)
    if a == b:
        return len(a) >= 4
    if len(a) < 4 or len(b) < 4:
        return False
    if a.startswith(b) or b.startswith(a):
        return abs(len(a) - len(b)) <= 2
    return False


def contains_token(text: str, token: str) -> bool:
    """Whole-word match, with a light stem so approval matches approve."""
    return any(_same_word(word, token) for word in _WORD.findall(text.lower()))


def lexical_bonuses(query: str, texts: list[tuple[str, str]]) -> list[float]:
    """Bonus per candidate. ``texts`` is ``(heading, body)`` in candidate order.

    A word that appears in only one heading outranks a high cross-encoder score
    on a nearby section that merely shares common words.
    """
    tokens = query_tokens(query)
    if not tokens or not texts:
        return [0.0 for _ in texts]
    document_frequency = []
    for token in tokens:
        frequency = sum(
            1 for heading, body in texts if contains_token(f"{heading} {body}", token)
        )
        document_frequency.append(frequency)
    count = len(texts)
    bonuses: list[float] = []
    for heading, body in texts:
        bonus = 0.0
        for token, frequency in zip(tokens, document_frequency, strict=True):
            if frequency <= 0:
                continue
            idf = math.log((1 + count) / (1 + frequency)) + 1
            if contains_token(heading, token):
                bonus += 3 * idf
            elif contains_token(body, token):
                bonus += 1.5 * idf
        bonuses.append(bonus)
    return bonuses
