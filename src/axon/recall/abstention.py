"""I-04, rule ``abstain-v1``: say "I don't know" when nothing the search found fits.

Deterministic and standard library only. The inputs are the query text and the ordered
texts of the candidates the search already found; the output is ``keep`` or
``abstain`` with one reason from :data:`REASONS`. No model, no network, no corpus
statistics: the same input always gives the same output.

The signal is term coverage: the share of the query's content terms (accents folded,
casefolded, stopwords dropped, cut to a prefix so that inflections meet) that the best of
the first candidates contains. The parameters below are provisional defaults, not chosen
from any measurement: on the development questions (plan 20261216-axon-fase2, criterion
32) no setting abstained on more than 3 of 24 unanswered questions, 6 were needed, so the
rule did not pass and was never measured on the final set. The flag stays off.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass

RULE = "abstain-v1"
#: The closed list of reasons.
REASONS = ("no_candidates", "low_coverage")

#: How many of the first candidates are read.
TOP_K = 5
#: Terms are cut to this many characters, so "consolidar" and "consolidacao" meet.
PREFIX = 5
#: Abstain when the best candidate holds less than this share of the query terms.
MIN_COVERAGE = 0.5

_WORD = re.compile(r"[a-z0-9]+")
_STOPWORDS = frozenset(
    # English
    "a about after all also an and any are as at be been before but by can could did do "
    "does for from had has have how i if in into is it its may more most my no not now of "
    "on one or our out should so some such than that the their them then there these they "
    "this those to was we were what when where which while who why will with would you your "
    # Portuguese, accents folded
    "ao aos as com como da das de dela dele depois do dos e ela ele em entre era essa esse "
    "esta este eu foi for ha isso isto ja la mais mas me mesmo muito na nao nas nem no nos "
    "o os ou para pela pelo por qual quando que quem se sem ser seu sua sao so tambem tem "
    "um uma uns umas voce".split()
)


@dataclass(frozen=True)
class Verdict:
    action: str  # "keep" or "abstain"
    reason: str | None = None


def terms(text: str, prefix: int = PREFIX) -> frozenset[str]:
    """Content terms: accents folded, casefolded, stopwords and short words dropped."""
    folded = unicodedata.normalize("NFKD", text)
    folded = "".join(c for c in folded if not unicodedata.combining(c)).casefold()
    return frozenset(
        w[:prefix] for w in _WORD.findall(folded) if len(w) >= 3 and w not in _STOPWORDS
    )


def coverage(query_terms: frozenset[str], text: str, prefix: int = PREFIX) -> float:
    if not query_terms:
        return 1.0
    return len(query_terms & terms(text, prefix)) / len(query_terms)


def decide(
    query: str,
    candidates: Sequence[str],
    *,
    top_k: int = TOP_K,
    prefix: int = PREFIX,
    min_coverage: float = MIN_COVERAGE,
) -> Verdict:
    """``keep`` or ``abstain`` for one query and the ordered candidate texts."""
    if not candidates:
        return Verdict("abstain", "no_candidates")
    wanted = terms(query, prefix)
    if not wanted:
        return Verdict("keep")
    best = max(coverage(wanted, text, prefix) for text in candidates[:top_k])
    if best < min_coverage:
        return Verdict("abstain", "low_coverage")
    return Verdict("keep")
