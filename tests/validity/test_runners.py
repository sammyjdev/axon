"""The blind-measure runners of axon-i01-estrutural (criteria 11 and 12).

`entnum.py` is the Fase 4 runner, byte for byte; `valnum.py` runs synthetic templates
written here, in a throwaway git repo, and must write the result's shape or refuse before
writing anything.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import axon
from tests._netguard import child_env

REPO = Path(__file__).resolve().parents[2]
RUNNERS = REPO / "benchmarks" / "validity"
ENTNUM_SHA256 = "17c2633f179b96cec1ca6499158a22f98bdd2805be3ac4b9b16e4df0cba901f1"
SRC = Path(axon.__file__).resolve().parent.parent


def test_entnum_is_the_fase4_runner_byte_for_byte():
    assert hashlib.sha256((RUNNERS / "entnum.py").read_bytes()).hexdigest() == ENTNUM_SHA256


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(  # noqa: S603
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid",  # noqa: S607
         *args],
        capture_output=True, text=True, check=True,
    ).stdout.strip()


@pytest.fixture
def rules_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "rules"
    (repo / "src" / "axon" / "validity").mkdir(parents=True)
    (repo / "src" / "axon" / "validity" / "rules.py").write_text("RULES = 1\n", encoding="utf-8")
    _git(repo, "init", "-q")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "rules")
    return repo


def _templates(count: int = 12, **override: object) -> dict:
    texts = [
        "o lote de importação tem {n} linhas",
        "the retry budget is {n}",
        "Retenção: {n} dias",
        "{n} workers serve the queue",
        "caps uploads at {n} mb",
        "a fila aceita até {n} pedidos",
        "the pool holds {n} warm connections",
        "o peso do ranking é {n}",
        "logs are kept for {n} days",
        "the job runs with {n} threads",
        "o limite por usuário é {n}",
        "{n} replicas por região",
        "the cache keeps {n} entries",
    ]
    data = {
        "author": "test",
        "class": "pos-value-num",
        "templates": [{"text": texts[i % len(texts)], "numbers": ["10", "20", "30"]}
                      for i in range(count)],
    }
    data.update(override)
    return data


def _run(tmp_path: Path, repo: Path, data: dict) -> tuple[subprocess.CompletedProcess[str], Path]:
    tpath = tmp_path / "templates.json"
    tpath.write_text(json.dumps(data), encoding="utf-8")
    out = tmp_path / "out"
    inherited = os.pathsep.join([str(SRC), os.environ.get("PYTHONPATH", "")])
    env = child_env({**os.environ, "PYTHONPATH": inherited})
    done = subprocess.run(  # noqa: S603
        [sys.executable, str(RUNNERS / "valnum.py"), "--templates", str(tpath),
         "--seed", "test-seed", "--rules-repo", str(repo), "--out", str(out)],
        capture_output=True, text=True, env=env, timeout=120, check=False,
    )
    return done, out


def test_valnum_writes_the_result_shape(tmp_path: Path, rules_repo: Path):
    data = _templates(13)
    done, out = _run(tmp_path, rules_repo, data)
    assert done.returncode == 0, done.stderr[-2000:]

    result = json.loads((out / "result.json").read_text(encoding="utf-8"))
    assert {"n", "right", "share", "wilson_lb95", "rules_sha", "templates_sha256"} <= set(result)
    assert result["class"] == "pos-value-num" and result["seed"] == "test-seed"
    assert result["n"] == max(60, 5 * 13) == 65
    assert 0 <= result["right"] <= result["n"]
    assert result["share"] == round(result["right"] / result["n"], 4)
    assert 0 <= result["wilson_lb95"] <= result["share"]
    assert result["rules_sha"] == _git(rules_repo, "log", "-1", "--format=%H")
    tbytes = (tmp_path / "templates.json").read_bytes()
    assert result["templates_sha256"] == hashlib.sha256(tbytes).hexdigest()

    cases = [json.loads(x) for x in (out / "cases.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(cases) == 65
    for case in cases:
        assert case["partition"] == "personal"
        older, newer = case["items"]
        assert older["text"] != newer["text"]
        assert older["day"] < newer["day"]
    per_case = (out / "per-case.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(per_case) == 65
    assert sum(json.loads(x)["right"] for x in per_case) == result["right"]


# The message each refusal gives: the run stops for the reason under test, not another.
_REFUSAL = {
    "class": "class must be 'pos-value-num'",
    "few": "at least 12 templates are needed",
    "no-n": "{n} must appear exactly once",
    "two-n": "{n} must appear exactly once",
    "one-number": "at least 2 different numbers are needed",
    "dirty": "src/axon/validity has uncommitted changes",
}


@pytest.mark.parametrize("why", ["class", "few", "no-n", "two-n", "one-number", "dirty"])
def test_valnum_refuses_before_writing(why: str, tmp_path: Path, rules_repo: Path):
    data = _templates(12)
    if why == "class":
        data["class"] = "neg-entity-num"
    elif why == "few":
        data = _templates(11)
    elif why == "no-n":
        data["templates"][3]["text"] = "the retry budget is fixed"
    elif why == "two-n":
        data["templates"][3]["text"] = "{n} workers and {n} queues"
    elif why == "one-number":
        data["templates"][3]["numbers"] = ["10", "10"]
    else:
        (rules_repo / "src" / "axon" / "validity" / "rules.py").write_text(
            "RULES = 2\n", encoding="utf-8"
        )
    done, out = _run(tmp_path, rules_repo, data)
    assert done.returncode != 0
    assert _REFUSAL[why] in done.stderr, done.stderr[-2000:]
    assert "Traceback" not in done.stderr
    assert not out.exists()
