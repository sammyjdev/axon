"""What "the same fact" means (I-01, criterion 2), and the explicit validity limit (criterion 5).

Two texts are the same fact only when they are identical after one fixed normalisation: lower
case, accents and punctuation removed, and every value masked. Values are numbers (with a
unit from a closed list right after them, if any), ISO dates and a closed word list. Nothing
else - no file, symbol, topic or similarity - makes two items the same fact. Pure functions,
standard library only (D6: no model, no embedder).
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

# The closed unit list of criterion 2 ("numbers with units"), after lower case and accent
# removal. A unit is part of the value only right after a number ("512 MB", "2GB", "30 dias");
# any other word after a number stays in the key ("5 replicas", "60 requests").
UNITS = frozenset(
    {
        # size
        "kb", "mb", "gb", "tb", "kib", "mib", "gib", "tib", "byte", "bytes",
        # time
        "ns", "us", "ms", "s", "sec", "secs", "second", "seconds", "segundo", "segundos",
        "min", "mins", "minute", "minutes", "minuto", "minutos",
        "h", "hr", "hrs", "hour", "hours", "hora", "horas",
        "d", "day", "days", "dia", "dias", "week", "weeks", "semana", "semanas",
        "month", "months", "mes", "meses", "year", "years", "ano", "anos",
        # share
        "%",
    }
)  # fmt: skip

# Fase 4, S3 (crit 9): a number that names an entity is part of the key, not a value: right
# after "#", or after one of these words (folded), with one space at most. "PR #254" and
# "PR #255" are two facts; "timeout 30 s" and "timeout 60 s" stay one.
# The plan's list, then (Q-M2, Settled mid-build) general nouns that name a numbered thing,
# pt-BR and English. Out on purpose: a day, a week, a product name ("node 20"): their number
# is a value of one fact.
ENTITY_WORDS = (
    "pr", "issue", "fase", "phase", "porta", "port", "slice", "fatia", "item", "passo", "step",
    "rodada", "round", "versao", "version", "dec", "adr",
    # work items
    "ticket", "chamado", "tarefa", "task", "epico", "epic", "story", "historia", "bug",
    "incidente", "incident", "sprint", "milestone", "marco", "criterio", "criterion",
    "requisito", "requirement", "pergunta", "question", "achado", "finding", "caso", "case",
    "teste", "test", "regra", "rule", "portao", "gate", "cadeia", "chain", "etapa", "stage",
    # software
    "migracao", "migration", "release", "build", "job", "pipeline", "commit", "branch", "ramo",
    "modulo", "module", "tabela", "table", "servidor", "server", "host", "cluster", "shard",
    "particao", "partition", "sessao", "session", "ambiente", "environment",
    # documents and things
    "capitulo", "chapter", "secao", "section", "pagina", "page", "linha", "line", "anexo",
    "appendix", "nota", "note", "pedido", "order", "fatura", "invoice", "contrato", "contract",
    "projeto", "project", "lote", "batch", "sala", "room", "card", "cartao",
)
_ENTITY_BEFORE = re.compile(
    r"(?:#|(?<![a-z0-9_])(?:" + "|".join(ENTITY_WORDS) + r")) ?$"
)

_UNIT = "|".join(re.escape(u) for u in sorted(UNITS, key=len, reverse=True))

# One pass over the folded text. Order matters: an ISO date before a number; a number only when
# it does not continue an identifier ("v2", "dec-0042", "it_3" are words, not values); a unit
# from UNITS right after a number, with or without a space, belongs to that number's value.
_TOKEN = re.compile(
    r"(?P<date>(?<![a-z0-9_])\d{4}-\d{2}-\d{2}(?![0-9]))"
    r"|(?P<num>(?<![a-z0-9_\-])\d+(?:[.,]\d+)*)(?:\s*(?P<unit>(?:" + _UNIT + r")(?![a-z0-9_])))?"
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


def _names_entity(folded: str, start: int) -> bool:
    """The number at `start` comes right after "#" or an entity word (crit 9)."""
    return _ENTITY_BEFORE.search(folded[max(0, start - 12):start]) is not None


def fact_of(text: str) -> Fact:
    tokens: list[str] = []
    values: list[str] = []
    folded = fold(text)
    for m in _TOKEN.finditer(folded):
        if m.group("date") is not None:
            tokens.append(MASK)
            values.append(m.group("date"))
            continue
        if m.group("num") is not None and _names_entity(folded, m.start("num")):
            tokens.append(m.group("num"))
            if m.group("unit"):
                tokens.append(m.group("unit"))
            continue
        if m.group("num") is not None:
            tokens.append(MASK)
            num = m.group("num").replace(",", ".")
            unit = m.group("unit")
            values.append(f"{num} {unit}" if unit else num)
            continue
        tok = m.group("word")
        if tok in VALUE_WORDS:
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
