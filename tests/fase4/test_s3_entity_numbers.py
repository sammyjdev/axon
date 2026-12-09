"""S3 (Fase 4, crit 9): a number that names an entity is part of the fact key (I-01, F1
of the Rita's review). Pure functions, no database."""

from __future__ import annotations

import pytest

from axon.validity.facts import ENTITY_WORDS, fact_of


@pytest.mark.parametrize(("a", "b"), [
    ("PR #254 waits for Sammy's merge", "PR #255 waits for Sammy's merge"),
    ("Fase 0 done", "Fase 1 done"),
    ("port 5432", "port 55432"),
    ("issue 12 is open", "issue 13 is open"),
    ("Versão 2 publicada", "Versão 3 publicada"),
    ("step 4 failed", "step 5 failed"),
    # Q-M2 (Settled mid-build): a general list of entity nouns, pt-BR and English.
    ("Chamado 88 encerrado", "Chamado 91 encerrado"),
    ("task 7 blocked on review", "task 8 blocked on review"),
    ("Etapa 2 concluída", "Etapa 3 concluída"),
    ("Pedido 4410 entregue", "Pedido 4411 entregue"),
    ("server 3 restarted", "server 4 restarted"),
    ("Capítulo 5 revisado", "Capítulo 6 revisado"),
])
def test_an_entity_number_makes_another_fact(a, b):
    assert fact_of(a).key != fact_of(b).key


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


def test_one_space_at_most():
    assert fact_of("fase  1 done").key == fact_of("fase  2 done").key
    assert fact_of("fase1 done").key != fact_of("fase2 done").key  # a word already


def test_the_word_must_stand_alone():
    # "report 5" ends in "port" but is not the word "port"
    assert fact_of("report 5 pages").key == fact_of("report 6 pages").key
    assert fact_of("transport 5").key == fact_of("transport 6").key


def test_the_list_holds_the_plan_list_and_the_general_nouns():
    plan = {"pr", "issue", "fase", "phase", "porta", "port", "slice", "fatia", "item", "passo",
            "step", "rodada", "round", "versao", "version", "dec", "adr"}
    assert plan <= set(ENTITY_WORDS)
    assert {"ticket", "chamado", "tarefa", "task", "etapa", "stage", "servidor", "server",
            "pedido", "order"} <= set(ENTITY_WORDS)
    assert all(w == w.lower() and w.isascii() for w in ENTITY_WORDS)  # folded


def test_value_nouns_stay_out_of_the_list():
    # A day, a week or a product version changes a value of one fact; never an entity word.
    assert not {"dia", "day", "semana", "week", "node", "python", "postgres"} & set(ENTITY_WORDS)
    assert fact_of("entrega no dia 10").key == fact_of("entrega no dia 12").key
