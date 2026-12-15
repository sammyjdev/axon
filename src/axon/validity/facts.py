"""What "the same fact" means (I-01, criterion 2), and the explicit validity limit (criterion 5).

Two texts are the same fact only when they are identical after one fixed normalisation: lower
case, accents and punctuation removed, and every value masked. Values are numbers (with a
unit from a closed list right after them, if any), ISO dates and a closed word list. Nothing
else - no file, symbol, topic or similarity - makes two items the same fact. Pure functions,
standard library only (D6: no model, no embedder).

A number is a value or part of the key by its position in the sentence, never by the noun
before it (axon-i01-estrutural, criterion 6): see `_number_names_entity`. The only word
lists are VALUE_WORDS, UNITS and the closed lists of function words below.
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

# Closed lists of function words, pt-BR and English, folded (lower case, no accents). They
# hold grammar only - articles, prepositions and their contractions, conjunctions, pronouns,
# copulas and auxiliaries - and never a content noun (axon-i01-estrutural, criterion 5).
_ARTICLES = frozenset(
    {
        "o", "a", "os", "as", "um", "uma", "uns", "umas",
        "the", "an",
    }
)  # fmt: skip
_PREPOSITIONS = frozenset(
    {
        "ante", "apos", "ate", "com", "contra", "de", "desde", "em", "entre", "para", "perante",
        "por", "sem", "sob", "sobre", "tras",
        "at", "by", "for", "from", "in", "into", "of", "on", "onto", "to", "with", "within",
        "without", "per", "over", "under", "above", "below", "after", "before", "between",
        "among", "about", "across", "around", "through", "during", "until", "till", "via",
        "since", "toward", "towards", "upon", "against", "behind", "beyond", "inside", "outside",
        "near",
    }
)  # fmt: skip
_CONTRACTIONS = frozenset(
    {
        "ao", "aos", "do", "da", "dos", "das", "no", "na", "nos", "nas", "num", "numa", "nuns",
        "numas", "dum", "duma", "duns", "dumas", "pelo", "pela", "pelos", "pelas", "pro", "pra",
        "pros", "pras", "deste", "desta", "destes", "destas", "desse", "dessa", "desses",
        "dessas", "daquele", "daquela", "daqueles", "daquelas", "disto", "disso", "daquilo",
        "neste", "nesta", "nestes", "nestas", "nesse", "nessa", "nesses", "nessas", "naquele",
        "naquela", "naqueles", "naquelas", "nisto", "nisso", "naquilo", "dele", "dela", "deles",
        "delas", "nele", "nela", "neles", "nelas",
    }
)  # fmt: skip
_CONJUNCTIONS = frozenset(
    {
        "e", "ou", "mas", "nem", "que", "se", "porque", "pois", "porem", "como", "quando",
        "enquanto", "embora", "portanto", "entao",
        "and", "or", "but", "nor", "so", "if", "because", "while", "when", "whereas",
        "although", "though", "than", "that", "whether", "unless", "as",
    }
)  # fmt: skip
_PRONOUNS = frozenset(
    {
        "eu", "tu", "ele", "ela", "vos", "eles", "elas", "voce", "voces", "me", "te", "lhe",
        "lhes", "meu", "minha", "meus", "minhas", "teu", "tua", "teus", "tuas", "seu", "sua",
        "seus", "suas", "nosso", "nossa", "nossos", "nossas", "este", "esta", "estes", "estas",
        "esse", "essa", "esses", "essas", "aquele", "aquela", "aqueles", "aquelas", "isto",
        "isso", "aquilo",
        "qual", "quais", "quem", "cujo", "cuja", "cujos", "cujas", "onde", "todo", "toda",
        "todos", "todas", "algum", "alguma", "alguns", "algumas", "nenhum", "nenhuma", "cada",
        "outro", "outra", "outros", "outras",
        "i", "you", "he", "she", "it", "we", "they", "him", "her", "us", "them", "my", "your",
        "his", "its", "our", "their", "mine", "yours", "ours", "theirs", "this", "these",
        "those", "which", "who", "whom", "whose", "what", "each", "every", "all", "some", "any",
    }
)  # fmt: skip
_COPULAS = frozenset(
    {
        "ser", "sou", "e", "somos", "sao", "era", "eram", "foi", "foram", "sera", "serao",
        "seria", "seriam", "seja", "sejam", "sendo", "sido", "estar", "estou", "estamos",
        "estao", "estava", "estavam", "esteve", "estiveram", "estara", "estarao", "esteja",
        "estejam", "estando", "fica", "ficam", "ficou", "ficaram", "ficara", "ficar",
        "permanece", "permanecem", "parece", "parecem",
        "be", "am", "is", "are", "was", "were", "been", "being", "become", "becomes", "became",
        "remain", "remains", "remained", "stay", "stays", "stayed", "seem", "seems", "seemed",
    }
)  # fmt: skip
_AUXILIARIES = frozenset(
    {
        "ter", "tem", "tinha", "tinham", "teve", "tiveram", "tera", "terao", "ha", "havia",
        "houve", "haver", "vai", "vao", "ia", "iam", "ir", "pode", "podem", "poderia",
        "poderiam", "deve", "devem", "deveria", "deveriam",
        "has", "have", "had", "having", "do", "does", "did", "will", "would", "shall", "should",
        "can", "could", "may", "might", "must",
    }
)  # fmt: skip
FUNCTION_WORDS = (
    _ARTICLES | _PREPOSITIONS | _CONTRACTIONS | _CONJUNCTIONS | _PRONOUNS | _COPULAS
    | _AUXILIARIES
)

# A clause starts at the start of the text or right after one of these signs (criterion 6).
# "." or "," between digits belongs to the number ("0.35", "1,5") and never reaches here.
_PUNCTUATION = frozenset(".;:!?,()—–")

_UNIT = "|".join(re.escape(u) for u in sorted(UNITS, key=len, reverse=True))

# One pass over the folded text. Order matters: an ISO date before a number; a number only when
# it does not continue an identifier ("v2", "dec-0042", "it_3" are words, not values); a unit
# from UNITS right after a number, with or without a space, belongs to that number's value.
_TOKEN = re.compile(
    r"(?P<date>(?<![a-z0-9_])\d{4}-\d{2}-\d{2}(?![0-9]))"
    r"|(?P<num>(?<![a-z0-9_\-])\d+(?:[.,]\d+)*)(?:\s*(?P<unit>(?:" + _UNIT + r")(?![a-z0-9_])))?"
    r"|(?P<word>[a-z0-9_]+)"
)
_HASH_BEFORE = re.compile(r"# ?$")

# An explicit ISO limit: "até", "válido até", "until", "valid until", "expira em" or
# "expires (on)", followed by YYYY-MM-DD.
_LIMIT = re.compile(r"\b(?:ate|until|expira em|expires(?: on)?)\s+(\d{4}-\d{2}-\d{2})(?![0-9])")

MASK = "<v>"

# The kinds of a neighbour of a number inside its clause.
_EDGE = "edge"  # the clause starts or ends here (text edge or punctuation)
_FUNCTION = "function"  # a word of FUNCTION_WORDS
_CONTENT = "content"  # any other word
_OTHER = "other"  # a number or an ISO date


def fold(text: str) -> str:
    """Lower case with accents removed (NFKD, combining marks dropped)."""
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


@dataclass(frozen=True)
class Fact:
    """``key``: the normalised text with values masked; ``values``: the masked values, in order."""

    key: str
    values: tuple[str, ...]


def _kind(match: re.Match[str] | None) -> str:
    if match is None:
        return _EDGE
    word = match.group("word")
    if word is None:
        return _OTHER
    return _FUNCTION if word in FUNCTION_WORDS else _CONTENT


def _number_names_entity(
    gap_before: str, prev: re.Match[str] | None, before_prev: re.Match[str] | None,
    after: re.Match[str] | None, has_unit: bool,
) -> bool:
    """Criterion 6: does the number stay in the key? `prev`, `before_prev` and `after` are the
    neighbour tokens inside the number's clause (None at the clause's edge).

    - "#" right before (one space at most): entity, always.
    - Value zone: a unit right after; no token before in the clause; a function word right
      before. A number or a date right before is no content word either: value.
    - Entity zone: a content word W right before, and W opens its clause or follows a function
      word; or the number ends its clause or comes right before a function word.
    - Ambiguous zone (content, W, number, content: "keeps 24 warm connections"): value, for
      every W, as the frozen M3 set reads it.

    Known limit (Rita's F1 on PR #259): a number that names a thing inside the ambiguous zone
    is read as a value too, so "Build job 4410 failed" and "Build job 4411 failed" are one
    fact and the older is labelled superseded. Without a noun list the zone cannot tell
    "job 4410" from "keeps 24"; reading it as an entity fails three M3 gates. "#4410" keeps
    the number in the key. Pinned by tests/fase4/test_s3_entity_numbers.py.
    """
    if _HASH_BEFORE.search(gap_before):
        return True
    if has_unit or _kind(prev) != _CONTENT:
        return False
    if _kind(before_prev) in (_EDGE, _FUNCTION):
        return True
    return _kind(after) in (_EDGE, _FUNCTION)


def _clauses(folded: str) -> list[list[tuple[re.Match[str], str]]]:
    """The tokens of `folded`, split into clauses; each token comes with the text between it and
    the token before (its gap)."""
    clauses: list[list[tuple[re.Match[str], str]]] = [[]]
    end = 0
    for m in _TOKEN.finditer(folded):
        gap = folded[end:m.start()]
        if clauses[-1] and _PUNCTUATION.intersection(gap):
            clauses.append([])
        clauses[-1].append((m, gap))
        end = m.end()
    return clauses


def fact_of(text: str) -> Fact:
    tokens: list[str] = []
    values: list[str] = []
    for clause in _clauses(fold(text)):
        for at, (m, gap) in enumerate(clause):
            if m.group("date") is not None:
                tokens.append(MASK)
                values.append(m.group("date"))
                continue
            if m.group("num") is not None:
                prev = clause[at - 1][0] if at >= 1 else None
                before_prev = clause[at - 2][0] if at >= 2 else None
                after = clause[at + 1][0] if at + 1 < len(clause) else None
                unit = m.group("unit")
                if _number_names_entity(gap, prev, before_prev, after, bool(unit)):
                    tokens.append(m.group("num"))
                    if unit:
                        tokens.append(unit)
                    continue
                tokens.append(MASK)
                num = m.group("num").replace(",", ".")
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
