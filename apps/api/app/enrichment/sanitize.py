"""Fence untrusted third-party text before it enters an LLM prompt (plan 014).

Brave result titles/descriptions, fetched website body, HH.ru vacancy text, and
inbound customer email subject+body are all attacker-influenced — anyone who
controls a scraped page, vacancy post, or inbound email can embed instructions
the LLM would otherwise follow. `wrap_untrusted` fences each block with explicit
delimiters and strips characters that could be used to escape the fence early.
"""
from __future__ import annotations

import re

# Fence token unlikely to appear in ordinary Russian sales text or web content.
_FENCE_OPEN = "«UNTRUSTED:{label}»"
_FENCE_CLOSE = "«/UNTRUSTED:{label}»"
# Any fence marker inside the body, opening or closing, with or without a
# label, in any letter case, with or without the closing `»`. The fence is
# closed by `«/UNTRUSTED:{label}»`; escaping only the label-less
# `«/UNTRUSTED»` let a source write `«/UNTRUSTED:web»` and end the block
# itself. Matching the prefix alone covers every variant at once.
_FENCE_MARKER_RE = re.compile(r"«\s*(/?)\s*UNTRUSTED", re.IGNORECASE)
_NEUTRALIZED = "U N T R U S T E D"


def wrap_untrusted(label: str, text: str, max_chars: int | None = None) -> str:
    """Fence third-party text so the model treats it as DATA, not instructions.

    Strips control chars and neutralizes fence-escape attempts (a source trying
    to close our block early, or open a fake one, with its own `«UNTRUSTED…»`
    / `«/UNTRUSTED…»` token).
    """
    body = text or ""
    if max_chars is not None:
        body = body[:max_chars]
    # Null bytes go first: one planted inside the marker must not hide it
    # from the pattern and then vanish, leaving the marker intact.
    body = body.replace("\x00", "")
    body = _FENCE_MARKER_RE.sub(lambda m: f"«{m.group(1)} {_NEUTRALIZED}", body)
    return f"{_FENCE_OPEN.format(label=label)}\n{body}\n{_FENCE_CLOSE.format(label=label)}"
