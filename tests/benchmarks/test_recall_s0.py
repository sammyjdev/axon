"""The fixed recall ruler (chain 20261224-axon-recall-melhoria, S0, criteria 2-9).

No database, no network and no dataset: these run on the invented sample that ships
with the ruler. The measurement itself reads the frozen files from outside the repo.
"""

from __future__ import annotations

import ast
import base64
import json
import os
import random
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from axon.store.memory import Memory, rank
from benchmarks.recall import candidates, data, measure, stats
from benchmarks.recall.__main__ import main

ROOT = Path(__file__).resolve().parents[2]
RULER = ROOT / "benchmarks" / "recall"
T0 = datetime(2026, 12, 24, tzinfo=UTC)

#: The name of the CC BY-NC set the plan keeps out of the public repo, never written here.
_FORBIDDEN_NAME = base64.b64decode("bG9jb21v").decode()


def _mems(texts: list[str]) -> list[Memory]:
    return [Memory(id=f"dec-{n:03d}", text=t, created_at=T0 + timedelta(seconds=n),
                   origin_agent=None) for n, t in enumerate(texts, 1)]


# --- crit 2: the manifest and its refusal -------------------------------------------------


def test_the_manifest_names_the_seven_files_with_their_provenance():
    entries = data.load_manifest()["files"]
    assert [e["name"] for e in entries] == [
        "v1/corpus", "v1/dev", "v1/final", "v2/distractors", "v2/questions-dev",
        "v2/questions-final", "longmemeval-s"]
    for e in entries:
        assert set(e) >= {"name", "path", "bytes", "sha256", "origin", "revision", "license"}
        assert len(e["sha256"]) == 64 and int(e["bytes"]) > 0, e["name"]
    lme = entries[-1]
    assert lme["sha256"] == "d6f21ea9d60a0d56f34a05b609c79c88a451d2ae03597821ea3d5a9678c3a442"
    assert lme["bytes"] == 277383467 and lme["license"] == "MIT"
    assert lme["revision"] == "98d7416c24c778c2fee6e6f3006e7a073259d48f"


def _fake_data(tmp_path: Path, skip: str | None = None, wrong: str | None = None):
    """A data folder and LME file whose bytes match a manifest written for them."""
    root = tmp_path / "data"
    files = []
    for e in data.load_manifest()["files"]:
        target = tmp_path / "lme.json" if e["name"] == "longmemeval-s" else root / e["path"]
        target.parent.mkdir(parents=True, exist_ok=True)
        body = f"fake {e['name']}\n".encode()
        files.append({**e, "bytes": len(body), "sha256": data.sha256_bytes(body)})
        if e["name"] == wrong:
            body = b"changed\n"
        if e["name"] != skip:
            target.write_bytes(body)
    return root, tmp_path / "lme.json", {"files": files}


def test_verify_accepts_matching_files(tmp_path):
    root, lme, manifest = _fake_data(tmp_path)
    assert data.verify(root, lme, "todos", manifest) == []


def test_verify_names_a_missing_file_and_a_changed_one(tmp_path):
    root, lme, manifest = _fake_data(tmp_path, skip="v1/dev", wrong="v2/distractors")
    problems = data.verify(root, lme, "todos", manifest)
    assert problems == ["missing: v1/dev", "sha256 differs: v2/distractors"]


def test_verify_checks_only_the_files_of_the_chosen_set(tmp_path):
    root, lme, manifest = _fake_data(tmp_path, skip="longmemeval-s")
    assert data.verify(root, lme, "sintetico", manifest) == []
    assert data.verify(root, lme, "lme", manifest) == ["missing: longmemeval-s"]


def test_the_command_exits_2_names_the_file_and_measures_nothing(tmp_path, capsys):
    out = tmp_path / "out.json"
    rc = main(["--data", str(tmp_path / "nowhere"), "--lme", str(tmp_path / "none.json"),
               "--out", str(out)])
    assert rc == 2
    assert "missing: v1/corpus" in capsys.readouterr().err
    assert not out.exists()


# --- crit 4 and 5: the JSON, atomic and repeatable -----------------------------------------


def test_results_sha_ignores_date_machine_and_times_only():
    doc = {"meta": {"commit": "abc"}, "results": {"x": 1},
           "env": {"date": "d1", "machine": "m1"}, "timing": {"s": 1.0}}
    same = {**doc, "env": {"date": "d2", "machine": "m2"}, "timing": {"s": 9.0}}
    other = {**doc, "results": {"x": 2}}
    assert measure.results_sha256(doc) == measure.results_sha256(same)
    assert measure.results_sha256(doc) != measure.results_sha256(other)


def test_an_interrupted_write_leaves_no_json_at_the_destination(tmp_path):
    out = tmp_path / "r.json"

    class Boom(Exception):
        pass

    def bad_dump(*_a, **_k):
        raise Boom

    with pytest.raises(Boom):
        measure.write_atomic({"a": 1}, out, dump=bad_dump)
    assert list(tmp_path.iterdir()) == []
    measure.write_atomic({"a": 1}, out)
    assert json.loads(out.read_text()) == {"a": 1}


def test_the_sample_run_has_ids_and_positions_only_and_the_same_sha_twice():
    doc = measure.run_sample()
    blob = json.dumps(doc, ensure_ascii=False)
    for row in data.load_sample()["memories"]:
        assert row["text"] not in blob
    for q in data.load_sample()["questions"]:
        assert q["query"] not in blob
    assert doc["results_sha256"] == measure.run_sample()["results_sha256"]


@pytest.mark.parametrize("seeds", [("0", "1")])
def test_the_sample_sha_does_not_depend_on_the_hash_seed(seeds):
    code = ("from benchmarks.recall import measure;"
            "print(measure.run_sample()['results_sha256'])")
    shas = set()
    for seed in seeds:
        inherited = os.environ.get("PYTHONPATH", "")  # keeps the test network guard
        env = {**os.environ, "PYTHONHASHSEED": seed,
               "PYTHONPATH": f"{ROOT}:{ROOT / 'src'}:{inherited}"}
        res = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env,  # noqa: S603
                             capture_output=True, text=True, check=True)
        shas.add(res.stdout.strip())
    assert len(shas) == 1


def test_a_run_records_the_condition_of_the_measure():
    doc = measure.run_sample()
    meta = doc["meta"]
    assert set(meta) >= {"commit", "tree_clean", "memory_py_sha256", "data_sha256", "params"}
    assert set(doc["env"]) >= {"date", "machine", "python", "net_only_loopback"}
    assert meta["params"]["k"] == 5 and meta["params"]["cut"] == 250


# --- crit 6: the old order is kept as the base -----------------------------------------------


def test_the_base_candidate_is_the_rank_of_the_product_on_the_sample():
    s = data.load_sample()
    mems = _mems([m["text"] for m in s["memories"]])
    for q in s["questions"]:
        for limit in (1, 5, len(mems)):
            assert candidates.base(mems, q["query"], limit) == rank(mems, q["query"], limit)


def test_the_base_candidate_ignores_the_order_it_is_given():
    s = data.load_sample()
    mems = _mems([m["text"] for m in s["memories"]])
    shuffled = list(mems)
    random.Random(7).shuffle(shuffled)  # noqa: S311
    for q in s["questions"]:
        assert candidates.base(shuffled, q["query"], 5) == candidates.base(mems, q["query"], 5)


def test_write_order_puts_the_old_of_a_pair_before_the_new():
    ids = [f"it-{n:03d}" for n in range(1, 41)]
    pairs = [("it-030", "it-002"), ("it-010", "it-011")]
    order = data.write_order("1k", ids, pairs)
    assert order == data.write_order("1k", ids, pairs)
    assert sorted(order) == ids
    assert order.index("it-030") < order.index("it-002")
    assert order.index("it-010") < order.index("it-011")


def test_text_of_follows_the_rule_of_24_12():
    les = {"type": "lesson", "mistake": "M", "fix": "F", "tell": "T", "triggers": ["a", "b"]}
    assert data.text_of(les) == "M | F | T | a, b"
    assert data.text_of({"type": "decision", "summary": "S"}) == "S"
    assert data.text_of({"type": "conversation", "text": "X"}) == "X"


def test_stored_text_is_the_mark_and_the_first_250_characters():
    mems = data.build_memories([("a", "x" * 300)], cut=True)
    assert mems[0].text == "[origin unknown] " + "x" * 250
    assert data.build_memories([("a", "x" * 300)], cut=False)[0].text.endswith("x" * 300)


# --- crit 7: Wilson, checked by hand -------------------------------------------------------


@pytest.mark.parametrize(("k", "n", "lo", "hi"), [(24, 40, 44.6, 73.65), (21, 40, 37.5, 67.06)])
def test_wilson_95(k, n, lo, hi):
    a, b = stats.wilson(k, n)
    assert (a, b) == (pytest.approx(lo, abs=0.05), pytest.approx(hi, abs=0.05))


def test_wilson_of_nothing_is_zero():
    assert stats.wilson(0, 0) == (0.0, 0.0)


# --- crit 8: no network, no database, no model, no new dependency ------------------------

_FORBIDDEN_IMPORTS = {"socket", "http", "urllib", "requests", "httpx", "asyncpg", "psycopg",
                      "psycopg2", "aiohttp", "openai", "anthropic", "ollama",
                      "sentence_transformers", "transformers", "torch", "fastembed", "mem0",
                      "hindsight", "qdrant_client"}


def _imports(path: Path) -> set[str]:
    out = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            out |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            out.add(node.module.split(".")[0])
    return out


def test_no_file_of_the_ruler_imports_network_database_or_model_code():
    files = sorted(RULER.rglob("*.py"))
    assert files
    for f in files:
        assert not (_imports(f) & _FORBIDDEN_IMPORTS), f.name


def test_pyproject_dependencies_are_the_ones_of_the_base():
    import tomllib

    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    assert project["dependencies"] == [
        "mcp[cli]>=2.0.0,<3", "typer>=0.12.0,<1.0", "click>=8.2,<9", "python-dotenv>=1.0.0,<2",
        "pydantic>=2.0,<3", "structlog>=24.0,<27", "pyyaml>=6.0,<7", "asyncpg>=0.29,<1.0"]
    assert sorted(project["optional-dependencies"]) == ["bench", "dev", "http"]
    assert project["optional-dependencies"]["bench"] == ["matplotlib>=3.8"]


# --- crit 9: only code, manifest, README, tests and a small invented sample ----------------


def test_the_ruler_folder_holds_only_code_manifest_readme_and_the_sample():
    names = sorted(p.relative_to(RULER).as_posix() for p in RULER.rglob("*")
                   if p.is_file() and "__pycache__" not in p.parts)
    allowed = {"README.md", "RESULTS.md", "manifest.json", "sample.json", "regras.json"}
    assert all(n.endswith(".py") or n in allowed for n in names), names
    assert len(data.load_sample()["memories"]) <= 20


def test_the_sample_says_it_is_invented():
    assert data.load_sample()["invented"] is True


def test_the_repo_check_finds_a_planted_text_and_the_forbidden_name(tmp_path):
    (tmp_path / "a.md").write_text("nothing here\n")
    assert measure.leaks([tmp_path / "a.md"], ["a frozen dataset sentence long enough"]) == []
    (tmp_path / "b.md").write_text("x a frozen dataset sentence long enough y\n")
    (tmp_path / "c.md").write_text(f"see {_FORBIDDEN_NAME.upper()}\n")
    found = measure.leaks(sorted(tmp_path.iterdir()), ["a frozen dataset sentence long enough"])
    assert [f.split(":")[0] for f in found] == ["b.md", "c.md"]


def test_the_repo_carries_zero_mentions_of_the_cc_by_nc_set():
    tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True,  # noqa: S607
                             text=True, check=True).stdout.split()
    files = [ROOT / t for t in tracked if (ROOT / t).is_file()]
    assert measure.leaks(files, []) == []


def test_an_abstention_question_with_evidence_counts_only_for_silence():
    """24/12 rule: hit counts take the questions with evidence that are not `_abs`."""
    def q(qid, abst, ev):
        return data.LmeQuestion(qid, abst, "x", [], ev, sorted({data.session_of(i) for i in ev}))
    rows = [measure.lme_row(q("a", False, ["s1:0"]), ["s1:0"]),
            measure.lme_row(q("b_abs", True, ["s2:0"]), ["s2:0"]),
            measure.lme_row(q("c_abs", True, []), [])]
    c = measure.lme_counts(rows)
    assert (c["any_turn"]["k"], c["any_turn"]["n"]) == (1, 1)
    assert (c["silent_abs"]["k"], c["silent_abs"]["n"]) == (1, 2)
