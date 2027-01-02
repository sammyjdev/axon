"""A number that names an entity is part of the fact key (I-01, F1 of the Rita's review).

Fase 4 S3 (crit 9) decided it by a list of nouns; axon-i01-estrutural S2 (criteria 5 to 9)
decides it by the number's position in the sentence, with closed lists of function words
only. Pure functions, no database.
"""

from __future__ import annotations

import importlib
import random
import string

import pytest

from axon.validity import facts
from axon.validity.facts import FUNCTION_WORDS, UNITS, VALUE_WORDS, fact_of


def _entity(a: str, b: str) -> bool:
    return fact_of(a).key != fact_of(b).key


# --- criterion 8: the Fase 4 cases that keep their outcome ---------------------------


@pytest.mark.parametrize(("a", "b"), [
    ("PR #254 waits for Sammy's merge", "PR #255 waits for Sammy's merge"),
    ("Fase 0 done", "Fase 1 done"),
    ("port 5432", "port 55432"),
    ("issue 12 is open", "issue 13 is open"),
    ("Versão 2 publicada", "Versão 3 publicada"),
    ("step 4 failed", "step 5 failed"),
    ("Chamado 88 encerrado", "Chamado 91 encerrado"),
    ("task 7 blocked on review", "task 8 blocked on review"),
    ("Etapa 2 concluída", "Etapa 3 concluída"),
    ("Pedido 4410 entregue", "Pedido 4411 entregue"),
    ("server 3 restarted", "server 4 restarted"),
    ("Capítulo 5 revisado", "Capítulo 6 revisado"),
])
def test_an_entity_number_makes_another_fact(a, b):
    assert _entity(a, b)


@pytest.mark.parametrize(("a", "b"), [
    ("timeout 30 s", "timeout 60 s"),
    ("5 replicas", "7 replicas"),
    ("cache de 512 MB", "cache de 2 GB"),
])
def test_any_other_number_stays_a_value(a, b):
    fa, fb = fact_of(a), fact_of(b)
    assert fa.key == fb.key
    assert fa.values != fb.values


def test_a_hash_number_at_the_start_is_a_word():
    fact = fact_of("#254 merged")
    assert fact.key == "254 merged" and fact.values == ()


def test_a_number_glued_to_a_word_is_a_word():
    assert fact_of("fase1 done").key != fact_of("fase2 done").key


# --- criterion 8: the four cases that invert by design (Q2) --------------------------


@pytest.mark.parametrize(("a", "b"), [
    ("report 5 pages", "report 6 pages"),
    ("transport 5", "transport 6"),
    ("entrega no dia 10", "entrega no dia 12"),
    ("fase  1 done", "fase  2 done"),
])
def test_the_position_decides_not_the_noun(a, b):
    # A content word that opens the clause or follows a function word, right before the
    # number: the number names it. Two facts, both current; nothing is hidden (Q2).
    assert _entity(a, b)
    assert fact_of(a).values == fact_of(b).values == ()


# --- criterion 6: the zones -----------------------------------------------------------


@pytest.mark.parametrize(("a", "b"), [
    # value zone: a function word before, nothing before, a unit after
    ("blocos de 125 linhas", "blocos de 250 linhas"),
    ("o peso é 0.35", "o peso é 0.5"),
    ("caps uploads at 64 mb", "caps uploads at 128 mb"),
    ("3 nodes in the pool", "5 nodes in the pool"),
    ("Retenção: 30 dias.", "retencao 45 DIAS"),
    # the value zone wins over the entity zone
    ("Ticket 5 mb", "Ticket 9 mb"),
    # ambiguous zone (content, W, number, content): a value
    ("the pool keeps 24 warm connections", "the pool keeps 32 warm connections"),
    ("o cluster sobe 18 instâncias novas", "o cluster sobe 20 instâncias novas"),
])
def test_value_zone_and_ambiguous_zone_are_values(a, b):
    assert not _entity(a, b)


def test_the_ambiguous_zone_reads_an_entity_as_a_value_the_known_limit():
    # Rita's F1 on PR #259: in content, W, number, content the number is a value for every
    # W (criterion 7), so a number that names a thing there is read as a value. The two
    # items below are one fact and validity/table.py marks the older one superseded. The
    # plan leaves this zone to the builder's choice, pinned by criterion 10; reading it as
    # an entity fails three M3 gates (dev run, PR #259 body). Write "job #4410" to keep it.
    fa, fb = fact_of("Build job 4410 failed"), fact_of("Build job 4411 failed")
    assert fa.key == fb.key == "build job <v> failed"
    assert (fa.values, fb.values) == (("4410",), ("4411",))
    assert _entity("Build job #4410 failed", "Build job #4411 failed")


@pytest.mark.parametrize(("a", "b"), [
    ("Postgres listens on port 5432", "Postgres listens on port 55432"),
    ("closed widget 12, then left", "closed widget 13, then left"),
    ("moved widget 12 to the backlog", "moved widget 13 to the backlog"),
    ("fechamos o lote #12 ontem", "fechamos o lote #13 ontem"),
    ("revisamos (gadget 7) ontem", "revisamos (gadget 8) ontem"),
])
def test_entity_zone_keeps_the_number(a, b):
    assert _entity(a, b)


def test_a_clause_breaks_at_each_punctuation_sign():
    for sign in ".;:!?,()—–":
        # the sign ends the clause before the number: it opens a clause, so it is a value
        a, b = f"the pool keeps{sign} 24 warm", f"the pool keeps{sign} 32 warm"
        assert not _entity(a, b), sign


# --- criterion 5: no list of content nouns ----------------------------------------------


def test_the_entity_word_list_is_gone():
    with pytest.raises(ImportError):
        exec("from axon.validity.facts import ENTITY_WORDS", {})  # noqa: S102
    module = importlib.import_module("axon.validity.facts")
    assert not hasattr(module, "ENTITY_WORDS")
    assert not hasattr(module, "_ENTITY_BEFORE")


def test_the_only_word_lists_are_values_units_and_function_words():
    allowed = {
        "VALUE_WORDS", "UNITS", "FUNCTION_WORDS", "_ARTICLES", "_PREPOSITIONS",
        "_CONTRACTIONS", "_CONJUNCTIONS", "_PRONOUNS", "_COPULAS", "_AUXILIARIES",
        "_PUNCTUATION",
    }
    lists = {
        name
        for name, value in vars(facts).items()
        if isinstance(value, frozenset | set | tuple | list)
        and value
        and all(isinstance(item, str) for item in value)
    }
    assert lists == allowed
    assert all(len(sign) == 1 and not sign.isalnum() for sign in facts._PUNCTUATION)
    assert all(w == w.lower() and w.isascii() and w.isalpha() for w in FUNCTION_WORDS)


# --- criterion 7: the outcome does not depend on the word --------------------------------

_FRAMES = [
    # (frame, entity?) - {w} is the invented word, {n} the number
    ("{w} {n} closed", True),  # W opens the clause
    ("Chamado aberto; {w} {n} encerrado", True),  # W opens a clause after punctuation
    ("o time revisou a {w} {n} hoje", True),  # W after an article
    ("Postgres listens {w} {n}", True),  # the number ends the clause
    ("movemos {w} {n}, depois fechamos", True),  # the number before punctuation
    ("the team moved {w} {n} to the backlog", True),  # the number before a function word
    ("fechamos {w} #{n} ontem", True),  # "#"
    ("{w} de {n} linhas", False),  # a function word before the number
    ("{n} {w} per node", False),  # the number opens its clause
    ("the {w} {n} mb", False),  # a unit after: the value zone wins
    ("{w}: {n} itens por lote", False),  # punctuation before the number
    ("the pool {w} {n} warm connections", False),  # ambiguous zone
    ("o cluster {w} {n} instâncias novas", False),  # ambiguous zone, pt-BR
]


def _invented_words(count: int) -> list[str]:
    taken = FUNCTION_WORDS | VALUE_WORDS | UNITS
    rng = random.Random(20261215)  # noqa: S311 - a fixed sample, not a secret
    words: list[str] = []
    while len(words) < count:
        word = "".join(rng.choice(string.ascii_lowercase) for _ in range(rng.randint(3, 10)))
        if word not in taken and word not in words:
            words.append(word)
    return words


def test_two_hundred_invented_words_get_one_outcome_per_frame():
    words = _invented_words(200)
    assert len(words) == 200
    assert {entity for _, entity in _FRAMES} == {True, False} and len(_FRAMES) >= 6
    for frame, entity in _FRAMES:
        for case in (str.lower, str.title):
            outcomes = {
                _entity(frame.format(w=case(w), n=12), frame.format(w=case(w), n=13))
                for w in words
            }
            assert outcomes == {entity}, frame


# --- criterion 9: a text with no number keeps the key and values of 6f7a437 -----------

_NO_NUMBER = [
    ("Retenção de logs desabilitada no ambiente de homologação",
     "retencao de logs desabilitada no ambiente de homologacao", ()),
    ("Feature flag X is enabled", "feature flag x is <v>", ("enabled",)),
    ("Cache habilitado no proxy", "cache <v> no proxy", ("habilitado",)),
    ("O deploy usa canário: sim", "o deploy usa canario <v>", ("sim",)),
    ("Retries are on; backoff is off.", "retries are <v> backoff is <v>", ("on", "off")),
    ("strict mode true", "strict mode <v>", ("true",)),
    ("Squash is never used on master", "squash is <v> used <v> master", ("never", "on")),
    ("Freeze until 2026-11-30", "freeze until <v>", ("2026-11-30",)),
    ("Congelamento válido até 2026-12-15, depois libera",
     "congelamento valido ate <v> depois libera", ("2026-12-15",)),
    ("Release saiu em 2026-12-01 (sexta)", "release saiu em <v> sexta", ("2026-12-01",)),
    ("Expires on 2027-01-31: renew the token", "expires <v> <v> renew the token",
     ("on", "2027-01-31")),
    ("api v2 is the default", "api v2 is the default", ()),
    ("see dec-0042 for the reason", "see dec 0042 for the reason", ()),
    ("ADR-12 replaces ADR-11", "adr 12 replaces adr 11", ()),
    ("fase1 done, fase2 next", "fase1 done fase2 next", ()),
    ("cache TTL in MB per node", "cache ttl in mb per node", ()),
    ("Tempo em dias e horas, não em semanas", "tempo em dias e horas <v> em semanas",
     ("nao",)),
    ("graph backend is neo4j", "graph backend is neo4j", ()),
    ("dropped neo4j for qdrant", "dropped neo4j for qdrant", ()),
    ("fica a cargo do time alfa", "fica a cargo do time alfa", ()),
    ("O banco não aceita conexões sem TLS", "o banco <v> aceita conexoes sem tls", ("nao",)),
    ("Nunca usar --force no ramo principal!", "<v> usar force no ramo principal",
     ("nunca",)),
    ("limit_3 and it_4 are identifiers", "limit_3 and it_4 are identifiers", ()),
    ("Ticket de suporte fechado; cliente avisado.",
     "ticket de suporte fechado cliente avisado", ()),
    ("O pedido do Sammy: revisar — sem pressa", "o pedido do sammy revisar sem pressa",
     ()),
]


@pytest.mark.parametrize(("text", "key", "values"), _NO_NUMBER)
def test_a_text_with_no_number_keeps_the_key_of_6f7a437(text, key, values):
    fact = fact_of(text)
    assert (fact.key, fact.values) == (key, values)


def test_the_public_names_do_not_change():
    import axon.validity as validity

    assert validity.__all__ == [
        "CONFLICT", "CURRENT", "EXPIRED", "SUPERSEDED", "VALUE_WORDS", "Fact", "Item",
        "Validity", "classify", "fact_of", "fold", "label", "validity_limit",
    ]
    assert facts.MASK == "<v>"
