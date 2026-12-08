"""What "the same fact" means (I-01, criterion 2), and the explicit validity limit (criterion 5).

Two texts are the same fact only when they are identical after one fixed normalisation: lower
case, accents and punctuation removed, and every value masked. Values are numbers (with or
without a unit after them), ISO dates and a closed word list. Nothing else - no file, symbol,
topic or similarity - makes two items the same fact. Pure functions, standard library only
(D6: no model, no embedder).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date

# The closed word list of criterion 2, after lower case and accent removal.
VALUE_WORDS = frozenset(
    {
        "on",
        "off",
        "enabled",
        "disabled",
        "true",
        "false",
        "sim",
        "nao",
        "habilitado",
        "desabilitado",
        "not",
        "never",
        "nunca",
    }
)

# One pass over the folded text. Order matters: an ISO date before a number; a number only when
# it does not continue an identifier ("v2", "dec-0042", "it_3" are words, not values).
_TOKEN = re.compile(
    r"(?P<date>(?<![a-z0-9_])\d{4}-\d{2}-\d{2}(?![0-9]))"
    r"|(?P<num>(?<![a-z0-9_\-])\d+(?:[.,]\d+)*)"
    r"|(?P<word>[a-z0-9_]+)"
)

# An explicit ISO limit: "até", "válido até", "until", "valid until", "expira em" or
# "expires (on)", followed by YYYY-MM-DD.
_LIMIT = re.compile(r"\b(?:ate|until|expira em|expires(?: on)?)\s+(\d{4}-\d{2}-\d{2})(?![0-9])")

MASK = "<v>"


def fold(text: str) -> str:
    """Lower case with accents removed (NFKD, combining marks dropped)."""
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


@dataclass(frozen=True)
class Fact:
    """``key``: the normalised text with values masked; ``values``: the masked values, in order."""

    key: str
    values: tuple[str, ...]


def fact_of(text: str) -> Fact:
    tokens: list[str] = []
    values: list[str] = []
    for m in _TOKEN.finditer(fold(text)):
        kind = m.lastgroup
        tok = m.group(kind)  # type: ignore[arg-type]
        if kind in ("date", "num"):
            tokens.append(MASK)
            values.append(tok.replace(",", "."))
        elif tok in VALUE_WORDS:
            tokens.append(MASK)
            values.append(tok)
        else:
            tokens.append(tok)
    return Fact(" ".join(tokens), tuple(values))


def validity_limit(text: str) -> date | None:
    """The earliest explicit ISO validity limit in ``text``, or None. Relative or non-ISO dates give
    None."""
    found: list[date] = []
    for m in _LIMIT.finditer(fold(text)):
        try:
            found.append(date.fromisoformat(m.group(1)))
        except ValueError:
            continue
    return min(found) if found else None
