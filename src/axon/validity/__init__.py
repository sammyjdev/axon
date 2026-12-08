"""Validity at read time (I-01): current, superseded, expired or in conflict, by rules only (D6).

The state is computed when items are read and never stored; nothing here writes, hides or
changes a status. Standard library only - an import test holds the allow-list (stdlib,
axon.core, axon.models).
"""

from axon.validity.facts import VALUE_WORDS, Fact, fact_of, fold, validity_limit
from axon.validity.table import (
    CONFLICT,
    CURRENT,
    EXPIRED,
    SUPERSEDED,
    Item,
    Validity,
    classify,
    label,
)

__all__ = [
    "CONFLICT",
    "CURRENT",
    "EXPIRED",
    "SUPERSEDED",
    "VALUE_WORDS",
    "Fact",
    "Item",
    "Validity",
    "classify",
    "fact_of",
    "fold",
    "label",
    "validity_limit",
]
