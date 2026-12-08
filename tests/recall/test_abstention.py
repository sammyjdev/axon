"""I-04 S4 (criteria 27, 29): the flag and the rule abstain-v1, without a database."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from axon.config.runtime import recall_abstention
from axon.recall import abstention as A

SOURCE = Path(A.__file__)


def test_t27_ac27_flag_is_on_only_when_literally_true(tmp_path: Path, monkeypatch) -> None:
    """T-27 AC27: WHERE [recall] abstention is literally true THEN on; "true", 1, "", a missing key, a missing or malformed file -> off."""
    monkeypatch.setenv("AXON_CONFIG", str(tmp_path / "missing.toml"))
    assert recall_abstention() is False
    cfg = tmp_path / "axon.toml"
    monkeypatch.setenv("AXON_CONFIG", str(cfg))
    for body in ("", "[recall]\n", '[recall]\nabstention = "true"\n',
                 "[recall]\nabstention = 1\n", '[recall]\nabstention = ""\n',
                 "[recall\nabstention = true\n", "recall = true\n"):
        cfg.write_text(body, encoding="utf-8")
        assert recall_abstention() is False, body
    cfg.write_text("[recall]\nabstention = true\n", encoding="utf-8")
    assert recall_abstention() is True


def test_t29_ac29_output_is_keep_or_abstain_with_a_closed_reason() -> None:
    """T-29 AC29: the output is keep or abstain with one reason from a closed list."""
    cases = [
        ("heredoc hangs", ["shell-script the command hangs on stdin heredoc"]),
        ("heredoc kubernetes rollback strategy", ["heredoc attached to the last command"]),
        ("qualquer coisa", []),
        ("the of and", ["anything"]),
    ]
    seen = {A.decide(q, c) for q, c in cases}
    assert {v.action for v in seen} == {"keep", "abstain"}
    assert {v.reason for v in seen if v.action == "abstain"} == {"low_coverage", "no_candidates"}
    assert all(v.reason is None for v in seen if v.action == "keep")
    assert set(A.REASONS) == {"low_coverage", "no_candidates"}


def test_t29_ac29_same_input_same_output_and_order_matters_only_through_top_k() -> None:
    """T-29 AC29: deterministic: the same input always gives the same output."""
    query = "Como consolidar decisões duplicadas no repositório"
    candidates = [f"texto {n} sem relacao" for n in range(7)] + [
        "consolidação de decisões duplicadas por repositório"]
    first = A.decide(query, candidates)
    assert all(A.decide(query, list(candidates)) == first for _ in range(20))
    assert first == A.Verdict("abstain", "low_coverage")  # the good one is past top 5
    assert A.decide(query, candidates[-1:] + candidates[:-1]) == A.Verdict("keep")


def test_t29_ac29_accents_case_and_inflection_meet() -> None:
    """T-29 AC29: accents folded, casefolded, cut to a prefix: Portuguese inflections meet."""
    assert A.terms("Consolidação DECISÕES") == A.terms("consolidacao decisoes")
    assert A.coverage(A.terms("consolidar decisões"), "consolidação das decisões") == 1.0


def test_t29_ac29_only_the_standard_library() -> None:
    """T-29 AC29: the module imports only the standard library."""
    import sys

    names = set()
    for node in ast.walk(ast.parse(SOURCE.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module.split(".")[0])
    assert names - {"__future__"} <= set(sys.stdlib_module_names)


@pytest.mark.parametrize("query", ["", "   "])
def test_t29_ac29_a_query_without_terms_keeps(query: str) -> None:
    """T-29 AC29: a query with no content term cannot be judged: keep."""
    assert A.decide(query, ["x y z"]) == A.Verdict("keep")
