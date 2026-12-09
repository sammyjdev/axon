"""Pure rules over memory texts (Fase 4, crit 23, 25, 32).

- `is_dated_status`: R11. A memory that holds a date or a word of status ages: it is the
  kind of memory that goes wrong when kept. One function, used by `axon pilot r11`, the
  daily report of `axon db dump` and the meter of `benchmarks.pilot` on native memories.
- `matching_terms`: the triage scan of `axon import openbot-memories --check`.
- `sha8`: the short hash printed instead of a text.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable

from axon.validity.facts import fold

#: Words and phrases of a status that ages, folded (crit 25).
STATUS_WORDS = (
    "hoje", "ontem", "amanha", "agora", "atualmente", "em andamento", "pendente",
    "aguardando", "concluido", "status", "today", "yesterday", "tomorrow", "currently",
    "in progress", "pending", "waiting", "done",
)

_ISO_DATE = r"\d{4}-\d{2}-\d{2}"
_DAY_MONTH = r"(?:0?[1-9]|[12]\d|3[01])/(?:0?[1-9]|1[0-2])(?:/\d{4})?"
_WORDS = "|".join(re.escape(w).replace(r"\ ", r"\s+") for w in STATUS_WORDS)
_DATED = re.compile(
    rf"(?<![0-9a-z])(?:{_ISO_DATE}|{_DAY_MONTH})(?![0-9a-z/])|(?<![0-9a-z])(?:{_WORDS})(?![0-9a-z])"
)


def is_dated_status(text: str) -> bool:
    """True when the folded text holds an ISO date, a `dd/mm` or `dd/mm/aaaa` date, or a
    status word (crit 25). `Digest às 09:00` is not dated: a time is no date."""
    return _DATED.search(fold(text or "")) is not None


def sha8(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:8]


def load_terms(lines: Iterable[str]) -> list[str]:
    """The terms of a terms file: one per line, folded; blank lines and `#` comments out."""
    terms: list[str] = []
    for raw in lines:
        term = fold(raw.split("#", 1)[0]).strip()
        if term and term not in terms:
            terms.append(term)
    return terms


def matching_terms(text: str, terms: Iterable[str]) -> list[str]:
    """The terms that `text` holds as a whole word (or phrase) after `fold`."""
    folded = fold(text or "")
    found = []
    for term in terms:
        pattern = r"\s+".join(re.escape(part) for part in term.split())
        if re.search(rf"(?<![0-9a-z]){pattern}(?![0-9a-z])", folded):
            found.append(term)
    return found
