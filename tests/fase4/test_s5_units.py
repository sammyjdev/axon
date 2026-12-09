"""Fase 4, S5 without a database (crit 20-25): the dated-status rule, the triage terms,
the literal export from synthetic transcripts, and the refusals that come before any
connection. The database side is in test_s5_pg.py."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

from axon.openbot import native
from axon.openbot.rules import is_dated_status, load_terms, matching_terms, sha8

CANARY = "frase canario sete tres alfa nove"
TERMS = Path(__file__).resolve().parents[2] / "deploy" / "vps" / "triagem-termos.txt"


@pytest.fixture
def no_database(monkeypatch):
    import asyncpg

    def refuse(*_a, **_kw):
        raise AssertionError("connected to a database")

    monkeypatch.setattr(asyncpg, "connect", refuse)
    monkeypatch.setattr(asyncpg, "create_pool", refuse)


def _invoke(args, environ=None, input=None):
    from typer.testing import CliRunner

    from axon.__main__ import app

    return CliRunner().invoke(app, args, env=environ, input=input)


# --- R11 (crit 25) ----------------------------------------------------------------------


@pytest.mark.parametrize(("text", "dated"), [
    ("Status 2026-12-08: digest atrasado", True),
    ("Sammy prefere o digest em pt-BR", False),
    ("Digest às 09:00", False),
    ("Revisar contrato amanhã", True),
    ("Deploy em andamento", True),
    ("Pagamento pendente desde 05/12", True),
    ("Reunião em 05/12/2026", True),
    ("Build is in progress", True),
    ("Waiting for review", True),
    ("Feito: concluído", True),
    ("Prefere respostas curtas", False),
    ("O índice abandonado não volta", False),  # `done` inside a word is no status
    ("Versão 1.2 do kit", False),
    ("", False),
])
def test_dated_status(text, dated):
    assert is_dated_status(text) is dated


# --- triage terms (crit 23) -------------------------------------------------------------


def test_the_shipped_terms_are_the_generic_words_only():
    terms = load_terms(TERMS.read_text(encoding="utf-8").splitlines())
    assert terms == ["cliente", "client", "empregador", "employer", "contrato", "contract",
                     "salario", "salary", "cnpj", "nda", "confidencial", "confidential",
                     "fatura", "invoice"]


def test_a_term_matches_as_a_whole_word_after_fold():
    terms = ["cliente", "salario", "nda"]
    assert matching_terms("O Cliente pediu", terms) == ["cliente"]
    assert matching_terms("clientes antigos", terms) == []
    assert matching_terms("Meu SALÁRIO", terms) == ["salario"]
    assert matching_terms("agenda da semana", terms) == []
    assert matching_terms("assinou o NDA ontem", terms) == ["nda"]


# --- export-native (crit 22) ------------------------------------------------------------


def _block(items: list[dict], total: int) -> str:
    listed = json.dumps(items, ensure_ascii=False)
    return (
        "<openbot_saved_memories>\nThe following saved memories ...\n"
        f'<agent_memories count="{len(items)}">\n{listed}\n</agent_memories>\n'
        f"You have {total} saved memories; {total - len(items)} additional entries are"
        " available through search.\n</openbot_saved_memories>")


def _user(text: str) -> dict:
    return {"type": "user", "message": {"role": "user",
                                        "content": [{"type": "text", "text": text}]}}


def _search(call_id: str, items: list[dict], *, wrapped: bool = False) -> list[dict]:
    use = ({"type": "tool_use", "id": call_id, "name": "mcp__openbot__tool_call",
            "input": {"name": "openbot.search_memories", "arguments": {}}} if wrapped else
           {"type": "tool_use", "id": call_id, "name": "mcp__openbot__search_memories",
            "input": {"query": ""}})
    result = {"type": "tool_result", "tool_use_id": call_id,
              "content": [{"type": "text", "text": json.dumps({"memories": items})}]}
    return [{"type": "assistant", "message": {"role": "assistant", "content": [use]}},
            {"type": "user", "message": {"role": "user", "content": [result]}}]


def _write(folder: Path, name: str, turns: list[dict], age: float = 0) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_text("\n".join(json.dumps(t, ensure_ascii=False) for t in turns) + "\n",
                    encoding="utf-8")
    stamp = time.time() - age
    os.utime(path, (stamp, stamp))
    return path


ESSENTIAL = [{"id": "m-1", "text": f"Prefere digest às 09:00 {CANARY}", "origin": "manual"},
             {"id": "m-2", "text": "Responder em pt-BR", "origin": "automatic"}]
SEARCHED = [{"id": "m-2", "text": "Responder em pt-BR", "createdAt": "2026-12-01T10:00:00Z"},
            {"id": "m-3", "text": "Status 2026-12-07: piloto", "createdAt": "2026-12-02T10:00:00Z",
             "origin": "manual"}]


def test_export_native_merges_the_block_and_the_searches_after_it(tmp_path, no_database):
    old = _write(tmp_path, "old.jsonl", [_user(_block(ESSENTIAL[:1], 1))], age=3600)
    assert old.exists()
    turns = [
        *_search("early", [{"id": "x-0", "text": "before the block"}]),
        _user("hello " + _block(ESSENTIAL, 3)),
        *_search("s1", SEARCHED),
    ]
    _write(tmp_path, "new.jsonl", turns)
    result = _invoke(["openbot", "export-native", "--transcripts", str(tmp_path)])
    assert result.exit_code == 0, result.stderr
    lines = [json.loads(line) for line in result.stdout.splitlines()]
    assert [item["id"] for item in lines] == ["m-1", "m-2", "m-3"]
    assert lines[0] == {"id": "m-1", "text": ESSENTIAL[0]["text"], "created_at": None}
    assert lines[1]["created_at"] == "2026-12-01T10:00:00Z"
    assert result.stderr == "exported 3 of 3\n"
    assert CANARY not in result.stderr


def test_a_search_through_tool_call_counts(tmp_path, no_database):
    _write(tmp_path, "t.jsonl", [_user(_block(ESSENTIAL, 3)), *_search("w", SEARCHED,
                                                                         wrapped=True)])
    result = _invoke(["openbot", "export-native", "--transcripts", str(tmp_path)])
    assert result.exit_code == 0 and result.stderr == "exported 3 of 3\n"


def test_the_last_block_wins(tmp_path, no_database):
    _write(tmp_path, "t.jsonl", [_user(_block(ESSENTIAL, 3)), *_search("s1", SEARCHED),
                                 _user(_block(ESSENTIAL[:1], 1))])
    result = _invoke(["openbot", "export-native", "--transcripts", str(tmp_path)])
    assert result.exit_code == 0
    assert [json.loads(x)["id"] for x in result.stdout.splitlines()] == ["m-1"]


@pytest.mark.parametrize("case", ["fewer", "no_block", "no_file"])
def test_an_export_that_does_not_close_is_partial_and_writes_nothing(tmp_path, no_database,
                                                                    case):
    if case == "fewer":
        _write(tmp_path, "t.jsonl", [_user(_block(ESSENTIAL, 4)), *_search("s", SEARCHED)])
    elif case == "no_block":
        _write(tmp_path, "t.jsonl", [_user(f"no block here {CANARY}"), *_search("s", SEARCHED)])
    else:
        tmp_path.mkdir(exist_ok=True)
    result = _invoke(["openbot", "export-native", "--transcripts", str(tmp_path)])
    assert result.exit_code == 4
    assert result.stdout == ""
    assert result.stderr.startswith("partial_export")
    assert CANARY not in result.stderr


def test_the_block_parser_reads_the_literal_json():
    parsed = native.parse_block(_block(ESSENTIAL, 2))
    assert parsed is not None
    memories, total = parsed
    assert total == 2 and [m.text for m in memories] == [e["text"] for e in ESSENTIAL]


# --- import and export refusals before the database (crit 23, 24) -----------------------


def _jsonl(path: Path, items: list[dict]) -> Path:
    path.write_text("".join(json.dumps(i, ensure_ascii=False) + "\n" for i in items),
                    encoding="utf-8")
    return path


def test_import_refuses_another_origin(tmp_path, no_database):
    file = _jsonl(tmp_path / "m.jsonl", [{"id": "m-1", "text": "x", "created_at": None}])
    result = _invoke(["import", "openbot-memories", "--agent", "nora", str(file)],
                     environ={"AXON_AGENT": "nora"})
    assert result.exit_code == 1 and "wrong_origin" in result.stderr


def test_the_check_prints_for_the_triage_and_writes_nothing(tmp_path, no_database):
    file = _jsonl(tmp_path / "m.jsonl", [
        {"id": "m-1", "text": "O cliente ACME pediu o relatório", "created_at": None},
        {"id": "m-2", "text": "Prefere respostas curtas", "created_at": None},
        "not a memory",
    ])
    local = tmp_path / "local.txt"
    local.write_text("acme\n", encoding="utf-8")
    result = _invoke(["import", "openbot-memories", "--agent", "nora", "--check",
                      "--terms", str(TERMS), "--terms", str(local), "--exclude-id", "m-2",
                      str(file)], environ={"AXON_AGENT": "import-openbot"})
    assert result.exit_code == 0, result.output
    out = result.stdout
    assert f"m-1 {sha8('O cliente ACME pediu o relatório')}: O cliente ACME pediu" in out
    assert "MATCH m-1 cliente" in out and "MATCH m-1 acme" in out
    assert "MATCH m-2" not in out and "(excluded)" in out
    assert "refused line 3" in out
    assert "nothing written" in out


def test_export_refuses_an_existing_file(tmp_path, no_database):
    target = tmp_path / "out.jsonl"
    target.write_text("keep\n", encoding="utf-8")
    result = _invoke(["export", "openbot-memories", "--agent", "nora", "--origin", "nora",
                      "--since", "2026-12-01", "--out", str(target)])
    assert result.exit_code == 3
    assert target.read_text(encoding="utf-8") == "keep\n"


def test_verify_restore_refuses_another_database_before_connecting(tmp_path, no_database):
    manifest = tmp_path / "m.json"
    manifest.write_text('{"tables": {}}', encoding="utf-8")
    result = _invoke(["db", "verify-restore", "--manifest", str(manifest),
                      "--database", "axon"])
    assert result.exit_code == 3 and "database_mismatch" in result.stderr


# --- dump helpers (crit 20) -------------------------------------------------------------


def test_rotation_keeps_the_seven_newest_complete_pairs(tmp_path):
    from axon.store.dump import pairs, rotate

    for day in range(1, 10):
        stamp = f"202612{day:02d}T233000Z"
        (tmp_path / f"axon-{stamp}.dump").write_bytes(b"x")
        (tmp_path / f"axon-{stamp}.manifest.json").write_text("{}", encoding="utf-8")
    (tmp_path / "axon-20261210T233000Z.dump").write_bytes(b"incomplete, no manifest")
    gone = rotate(tmp_path)
    assert gone == ["20261202T233000Z", "20261201T233000Z"]
    assert pairs(tmp_path)[0] == "20261209T233000Z" and len(pairs(tmp_path)) == 7
    assert (tmp_path / "axon-20261210T233000Z.dump").exists()


def test_the_password_never_goes_on_the_command_line():
    from axon.store.dump import _libpq, with_database

    target, env = _libpq("postgresql://u:s3cr3t-value@db.example:6543/axon?sslmode=disable")
    assert "s3cr3t-value" not in target and env == {"PGPASSWORD": "s3cr3t-value"}
    assert target == "postgresql://u@db.example:6543/axon?sslmode=disable"
    socket, none = _libpq("postgresql://axon_app@/axon?host=/var/run/postgresql")
    assert none == {} and "host=%2Fvar%2Frun%2Fpostgresql" in socket
    assert with_database("postgresql://u@h/axon", "axon_restore_test") \
        == "postgresql://u@h/axon_restore_test"
    assert with_database("postgresql://u@/?dbname=axon&host=/run", "axon_restore_test") \
        .endswith("dbname=axon_restore_test&host=%2Frun")


def test_compare_names_each_table_that_differs():
    from axon.store.dump import compare

    expected = {"tables": {"public.a": {"rows": 1, "md5": "x"}, "public.b": {"rows": 2,
                                                                             "md5": "y"}},
                "partitions": {"public.a": {"personal": 1}}}
    same = json.loads(json.dumps(expected))
    assert compare(expected, same) == []
    same["tables"]["public.b"]["rows"] = 1
    same["partitions"]["public.a"] = {"employer": 1}
    assert compare(expected, same) == ["public.a", "public.b"]
