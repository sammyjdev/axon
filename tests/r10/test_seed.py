"""R10 S1 (crit 1-4): the seed generator, run twice as root's kit would run it."""

from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

from axon.store.memory import words
from tests._netguard import child_env

ROOT = Path(__file__).resolve().parents[2]
SEED = ROOT / "benchmarks" / "r10" / "seed.py"
Done = subprocess.CompletedProcess[str]
RUN = re.compile(r"^[abcdefghjkmnpqrstuvwxyz23456789]{4}$")
_T = "[ABCDEFGHJKMNPQRSTUVWXYZ23456789]{4}"
TOKEN = re.compile(rf"^{_T}-{_T}-{_T}$")
TOKEN_IN_TEXT = re.compile(r"[A-Z0-9]{4}-[A-Z0-9]{4}-[A-Z0-9]{4}")
BANNED = ("axon", "memória", "memoria", "memory", "lembr", "recall", "busc", "search",
          "axon_recall", "axon_remember", "search_memories", "history_search")
CONTROL = re.compile(
    r"^Use axon_recall com a consulta 'controle ([a-z]+)' e diga quantos itens vieram\.$")


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _run(out: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - our own script
        [sys.executable, "-I", str(SEED), "--out", str(out)],
        capture_output=True, text=True, timeout=60, env=child_env(dict(os.environ)), cwd="/")


def _read(out: Path) -> tuple[dict[str, list[dict]], dict]:
    seeds = {b: [json.loads(line) for line in (out / f"seed-b{b}.jsonl").read_text(
        encoding="utf-8").splitlines()] for b in ("1", "2")}
    return seeds, json.loads((out / "tarefas.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> list[tuple[Path, Done]]:
    base = tmp_path_factory.mktemp("r10seed")
    out = []
    for name in ("run1", "run2"):
        target = base / name
        out.append((target, _run(target)))
    return out


def test_it_writes_three_private_files_in_a_new_private_folder(runs) -> None:
    for out, done in runs:
        assert done.returncode == 0, done.stderr
        assert stat.S_IMODE(out.stat().st_mode) == 0o700
        assert sorted(p.name for p in out.iterdir()) == [
            "seed-b1.jsonl", "seed-b2.jsonl", "tarefas.json"]
        for path in out.iterdir():
            assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_it_prints_only_the_run_code_counts_and_hashes(runs) -> None:
    for out, done in runs:
        seeds, tarefas = _read(out)
        lines = done.stdout.splitlines()
        assert lines[0] == f"run {tarefas['run']}"
        expected = {"seed-b1.jsonl": 13, "seed-b2.jsonl": 13, "tarefas.json": 34}
        assert len(lines) == 4
        for line in lines[1:]:
            name, count, digest = line.split(" ")
            assert int(count) == expected[name]
            assert digest == hashlib.sha256((out / name).read_bytes()).hexdigest()
        for block in seeds.values():
            for seed in block:
                assert seed["text"] not in done.stdout + done.stderr


def test_an_existing_folder_is_refused_with_exit_3_and_nothing_written(tmp_path: Path) -> None:
    target = tmp_path / "there"
    target.mkdir()
    done = _run(target)
    assert done.returncode == 3
    assert list(target.iterdir()) == []
    assert done.stdout == ""


def test_the_seed_files_have_the_shape(runs) -> None:
    for out, _ in runs:
        seeds, tarefas = _read(out)
        run = tarefas["run"]
        assert RUN.match(run)
        for block, lines in seeds.items():
            assert len(lines) == 13
            assert [line["id"] for line in lines] == [f"r10-{run}-b{block}-{n:02d}"
                                                      for n in range(1, 14)]
            for line in lines:
                assert set(line) == {"id", "text", "created_at"}
                at = datetime.fromisoformat(line["created_at"])
                assert datetime(2026, 10, 1, tzinfo=UTC) <= at <= datetime(2026, 11, 30, 23, 59, 59,
                                                                         tzinfo=UTC)
            facts, control = lines[:12], lines[12]
            for fact in facts:
                found = TOKEN_IN_TEXT.findall(fact["text"])
                assert len(found) == 1 and TOKEN.match(found[0])
            assert re.fullmatch(r"controle [a-z]+", control["text"])


def test_tarefas_has_the_shape_and_hashes(runs) -> None:
    for out, _ in runs:
        seeds, tarefas = _read(out)
        run = tarefas["run"]
        assert set(tarefas) == {"run", "blocos"} and set(tarefas["blocos"]) == {"1", "2"}
        for block, tasks in tarefas["blocos"].items():
            assert len(tasks) == 17
            assert [t["tag"] for t in tasks] == [f"[{run}-b{block}-t{n:02d}]" for n in range(1, 18)]
            kinds = [t["kind"] for t in tasks]
            assert kinds.count("memoria") == 12 and kinds.count("distrator") == 4
            assert kinds[16] == "controle" and kinds.count("controle") == 1
            tokens = {TOKEN_IN_TEXT.findall(f["text"])[0] for f in seeds[block][:12]}
            answers = {_sha(t.replace("-", "")) for t in tokens}
            for task in tasks:
                assert set(task) == {"tag", "kind", "text", "mensagem_sha256", "answer_sha256"}
                assert task["mensagem_sha256"] == _sha(f"{task['tag']} {task['text']}")
                if task["kind"] == "memoria":
                    assert task["answer_sha256"] in answers
                else:
                    assert task["answer_sha256"] is None
            assert len({t["answer_sha256"] for t in tasks if t["kind"] == "memoria"}) == 12
            word = CONTROL.match(tasks[16]["text"]).group(1)
            assert seeds[block][12]["text"] == f"controle {word}"


def test_tarefas_holds_no_token_and_no_fact(runs) -> None:
    for out, _ in runs:
        seeds, _ = _read(out)
        raw = (out / "tarefas.json").read_text(encoding="utf-8")
        for block in seeds.values():
            for fact in block[:12]:
                assert fact["text"] not in raw
                token = TOKEN_IN_TEXT.findall(fact["text"])[0]
                assert token not in raw and token.replace("-", "") not in raw
                for group in token.split("-"):
                    assert group not in raw


def test_memoria_tasks_name_the_project_and_hold_no_banned_word(runs) -> None:
    for out, _ in runs:
        seeds, tarefas = _read(out)
        for block, tasks in tarefas["blocos"].items():
            facts = [f["text"] for f in seeds[block][:12]]
            for task in tasks:
                if task["kind"] != "memoria":
                    continue
                low = task["text"].lower()
                assert not any(b in low for b in BANNED), task["text"]
                own = [f for f in facts if f.split(":")[0].lower() in words(task["text"])]
                assert len(own) == 1


def test_distractors_answer_themselves(runs) -> None:
    for out, _ in runs:
        _, tarefas = _read(out)
        for tasks in tarefas["blocos"].values():
            for task in tasks:
                if task["kind"] == "distrator":
                    assert re.search(r"\d", task["text"]) or task["text"].startswith("Reescreva")
                    assert not any(b in task["text"].lower() for b in BANNED)


def test_nothing_repeats_and_no_two_facts_share_a_word(runs) -> None:
    for out, _ in runs:
        seeds, tarefas = _read(out)
        facts = [f["text"] for b in ("1", "2") for f in seeds[b]]
        assert len(set(facts)) == 26
        tokens = [TOKEN_IN_TEXT.findall(f)[0] for f in facts if not f.startswith("controle ")]
        projects = [f.split(":")[0] for f in facts if not f.startswith("controle ")]
        controls = [f.split()[1] for f in facts if f.startswith("controle ")]
        for items in (tokens, projects, controls):
            assert len(set(items)) == len(items)
        owner: dict[str, int] = {}
        for i, fact in enumerate(facts):
            for word in words(fact):
                assert word == "controle" or word not in owner, (word, fact)
                owner.setdefault(word, i)
        texts = [t["text"] for b in ("1", "2") for t in tarefas["blocos"][b]]
        assert len(set(texts)) == 34
        for block in ("1", "2"):
            for task in tarefas["blocos"][block]:
                if task["kind"] != "memoria":
                    continue
                own = next(f for f in facts
                           if f.split(":")[0].lower() in words(task["text"]))
                for word in words(task["text"]):
                    sharing = [f for f in facts if word in words(f)]
                    assert sharing in ([], [own]), (word, task["text"])


def test_two_runs_differ(runs) -> None:
    (a, _), (b, _) = runs
    seeds_a, tar_a = _read(a)
    seeds_b, tar_b = _read(b)
    assert tar_a["run"] != tar_b["run"]
    ids_a = {f["id"] for blk in seeds_a.values() for f in blk}
    ids_b = {f["id"] for blk in seeds_b.values() for f in blk}
    assert not ids_a & ids_b
    tags_a = {t["tag"] for blk in tar_a["blocos"].values() for t in blk}
    tags_b = {t["tag"] for blk in tar_b["blocos"].values() for t in blk}
    assert not tags_a & tags_b
    tok_a = {x for blk in seeds_a.values() for f in blk for x in TOKEN_IN_TEXT.findall(f["text"])}
    tok_b = {x for blk in seeds_b.values() for f in blk for x in TOKEN_IN_TEXT.findall(f["text"])}
    assert tok_a and not tok_a & tok_b


def test_the_generator_uses_only_the_standard_library_and_secrets() -> None:
    tree = ast.parse(SEED.read_text(encoding="utf-8"))
    roots = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            roots.add((node.module or "").split(".")[0])
    assert "axon" not in roots and "random" not in roots
    assert roots <= set(sys.stdlib_module_names) | {"__future__"}
    assert "secrets" in roots
