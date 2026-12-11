"""Token count estimation for chunk sizing."""

from __future__ import annotations

import math


def estimate_tokens(text: str, tokens_per_word: float) -> int:
    """
    Approximate token count without a model-specific tokenizer.

    Uses ``ceil(word_count * tokens_per_word)`` where ``tokens_per_word`` defaults to
    1.33 (~4 characters per token for English prose).
    """
    words = text.split()
    if not words:
        return 0
    return max(1, math.ceil(len(words) * tokens_per_word))