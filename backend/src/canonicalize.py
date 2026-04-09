"""Pure-function string canonicalization for tag deduplication.

Given a free-form string like "T-Series" or "T  series!" or "T.Series",
produce a canonical_key that can be used as a database-level uniqueness
constraint for the brands and topics dictionaries.

Rules:
  - Lowercase everything
  - Strip all Unicode punctuation (P* category)
  - Collapse all whitespace (space, tab, newline) by removing it entirely
  - Preserve alphanumeric characters in any script (Latin, Devanagari, etc.)

The result is a compact string that treats "T-Series", "T Series", and
"tseries" as the same canonical value.
"""
from __future__ import annotations

import unicodedata


def canonical_key(text: str) -> str:
    """Normalize a string to its canonical form for dictionary dedup.

    Examples:
        "T-Series"   -> "tseries"
        "T Series"   -> "tseries"
        "NETFLIX IN" -> "netflixin"
        "Channel 4"  -> "channel4"
        "  Music  "  -> "music"
        ""           -> ""
    """
    if not text:
        return ""
    result: list[str] = []
    for ch in text.lower():
        cat = unicodedata.category(ch)
        if cat.startswith(("Z", "P", "C")):
            continue
        if ch.isspace():
            continue
        result.append(ch)
    return "".join(result)
