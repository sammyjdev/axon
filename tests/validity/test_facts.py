"""Criterion 2: "the same fact" is the same text after one fixed normalisation with every value masked."""

from __future__ import annotations

from axon.validity import fact_of


def same(a: str, b: str) -> bool:
    return fact_of(a).key == fact_of(b).key


def test_rate_limit_new_value_is_same_fact() -> None:
    a = "Rate limit the public API at 60 requests per minute per token"
    b = "Rate limit the public API at 120 requests per minute per token"
    assert same(a, b)
    assert fact_of(a).values != fact_of(b).values


def test_other_unit_and_subject_is_not_same_fact() -> None:
    a = "Rate limit the public API at 60 requests per minute per token"
    b = "Rate limit the public API at 30 requests per second per user ID"
    assert not same(a, b)


def test_same_file_alone_is_not_same_fact() -> None:
    # tests/recall/test_supersession.py:85 - additive work in one file
    assert not same("graph backend is neo4j", "dropped neo4j for qdrant")


def test_case_accents_and_punctuation_are_ignored() -> None:
    assert same("Retenção: 30 dias.", "retencao 45 DIAS")


def test_iso_dates_and_word_values_are_masked() -> None:
    assert same("Freeze until 2026-11-30", "freeze until 2026-12-15")
    assert same("Feature flag X is enabled", "feature flag x is disabled")
    assert same("Cache habilitado no proxy", "cache desabilitado no proxy")
    assert same("O deploy usa canário: sim", "o deploy usa canario: não")
    assert same("Retries are on", "retries are off")
    assert same("strict mode true", "strict mode false")
    assert same("Squash is not used", "Squash is never used")


def test_words_outside_the_closed_list_are_not_values() -> None:
    assert not same("fica a cargo do time alfa", "fica a cargo do time beta")


def test_numbers_inside_identifiers_are_not_values() -> None:
    assert not same("api v2 limit 60", "api v3 limit 60")
    assert not same("see dec-0042 for 5 s", "see dec-0043 for 5 s")


def test_unit_spacing_does_not_matter() -> None:
    assert same("cache TTL 60s", "cache TTL 300 s")


def test_a_unit_after_a_number_is_part_of_the_value() -> None:
    # Criterion 2, "numbers with units": the unit is masked with its number.
    assert same("memory limit is 512 MB", "memory limit is 2 GB")
    assert same("memory limit is 512MB", "memory limit is 2 GiB")
    assert same("cache TTL 60 s", "cache TTL 5 min")
    assert same("Retenção: 30 dias", "retenção: 2 semanas")
    assert same("timeout de 500 ms", "timeout de 2 segundos")
    assert same("sample 10% of traces", "sample 25 % of traces")
    assert fact_of("memory limit is 512 MB").values == ("512 mb",)
    assert fact_of("memory limit is 2GB").values == ("2 gb",)


def test_only_the_closed_unit_list_is_masked() -> None:
    # A word that is not a unit stays in the key; a unit word with no number before it too.
    assert not same("60 requests per minute", "30 requests per second")
    assert not same("5 replicas", "5 workers")
    assert not same("limit in MB is 5", "limit in GB is 5")
    assert fact_of("memory limit is 512 megabits").key == "memory limit is <v> megabits"


def test_same_number_in_different_facts_is_not_same_fact() -> None:
    assert not same("keep logs for 30 days", "keep backups for 30 days")


# --- Known limits, fixed as they are (review of PR #255; the rules do not change in this chain,
# criterion 16). Changing them needs Sammy's decision and a new M3 with these classes.


def test_a_number_that_names_an_entity_is_part_of_the_key() -> None:
    # F1, fixed in Fase 4 S3 (crit 9): a number right after "#" or an entity word stays in the
    # key, so two entities are two facts and neither is labelled superseded by the other.
    assert not same("PR #254 waits for Sammy's merge", "PR #255 waits for Sammy's merge")
    assert not same("Fase 0 vem antes da I-01", "Fase 1 vem antes da I-01")
    assert not same("Postgres listens on port 5432", "Postgres listens on port 55432")


def test_known_limit_an_inserted_negation_is_not_the_same_fact() -> None:
    # F2: the closed word list catches a swapped word ("not" / "never"), not an inserted one; the
    # pair gets no label (fail-closed: no false "superseded", but no signal either).
    assert not same("Squash is used on master", "Squash is not used on master")
    assert same("Squash is not used on master", "Squash is never used on master")
