"""Chain 20261228-axon-analise, S1 (crit 2-7) without a database: a memory that holds a
secret of a known shape is refused whole with `secret_detected`, before any connection,
and the value never shows up in an answer, the output, the log or the trace. Text that
only talks about a secret is stored as today.

Every value that looks like a secret is FAKE and built here at run time, by repetition or
by joining pieces, so no secret-shaped literal sits in this file (crit 7)."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from axon.store import secret_filter
from axon.store.memory import MemoryError, MemoryRepository, project_of

PROJECT = project_of("test-agent")

X36 = "aB3" * 12  # 36 characters, letters and digits: FAKE
VALUE8 = "Ab3x" + "Yz99"  # 8 characters with a letter and a digit: FAKE


def _j(*parts: str) -> str:
    return "".join(parts)


# --- what is refused (crit 2) ----------------------------------------------------------

LABELS = [
    "senha", "password", "passwd", "pwd", "passphrase", "segredo", "secret", "token",
    "api key", "chave de api", "db_password", "openai_api_key", "app_token", "jwt_secret",
    "user_senha", "SENHA", "Password", "API KEY", "DB_PASSWORD", "OPENAI_API_KEY",
]
SEPARATORS = [": ", "=", " = ", " é ", " is "]


@pytest.mark.parametrize("label", LABELS)
@pytest.mark.parametrize("sep", SEPARATORS)
def test_a_label_with_a_value_of_8_with_letter_and_digit_is_a_secret(label, sep):
    assert secret_filter.has_secret(f"anotar: a {label}{sep}{VALUE8} fica aqui")


@pytest.mark.parametrize("label", ["senha", "password", "token", "api key", "DB_PASSWORD"])
@pytest.mark.parametrize("value", [
    VALUE8[:7],          # 7 characters
    "abcdefghij",        # letters only
    "1234567890",        # digits only
])
def test_a_label_with_a_short_or_one_kind_value_is_not_a_secret(label, value):
    assert not secret_filter.has_secret(f"a {label}: {value}")


SHAPES = {
    "url": lambda: _j("postgres://app:", "falsa", "123@db.local/x"),
    "bearer": lambda: "Authorization: Bearer " + X36,
    "jwt": lambda: _j("ey", X36, ".ey", X36, ".", X36),
    "pem_openssh": lambda: _j("-----BEGIN ", "OPENSSH PRIVATE KEY", "-----\nabc"),
    "pem_rsa": lambda: _j("-----BEGIN ", "RSA PRIVATE KEY", "-----"),
    "pem_plain": lambda: _j("-----BEGIN ", "PRIVATE KEY", "-----"),
    "sk-": lambda: "sk-" + X36,
    "sk_live_": lambda: "sk_" + "live_" + X36,
    "sk_test_": lambda: "sk_" + "test_" + X36,
    "rk_prod_": lambda: "rk_" + "prod_" + X36,
    "ghp_": lambda: "ghp_" + X36,
    "gho_": lambda: "gho_" + X36,
    "ghs_": lambda: "ghs_" + X36,
    "ghu_": lambda: "ghu_" + X36,
    "ghr_": lambda: "ghr_" + X36,
    "github_pat_": lambda: "github_" + "pat_" + X36,
    "glpat-": lambda: "glpat-" + X36[:20],
    "npm_": lambda: "npm_" + X36,
    "hf_": lambda: "hf_" + X36[:34],
    "gsk_": lambda: "gsk_" + X36[:20],
    "xoxb-": lambda: "xoxb-" + X36,
    "xoxp-": lambda: "xoxp-" + X36,
    "xapp-": lambda: "xapp-" + X36,
    "AKIA": lambda: "AKIA" + "A2B3" * 4,
    "ASIA": lambda: "ASIA" + "A2B3" * 4,
    "AIza": lambda: "AIza" + (X36 * 2)[:35],
    "SG.": lambda: _j("SG.", X36[:22], ".", X36[:22]),
    "lin_api_": lambda: "lin_" + "api_" + (X36 * 2)[:40],
    "ntn_": lambda: "ntn_" + (X36 * 2)[:40],
}


@pytest.mark.parametrize("shape", sorted(SHAPES))
def test_a_known_shape_is_a_secret(shape):
    assert secret_filter.has_secret(f"guardar {SHAPES[shape]()} no cofre")


# --- what is stored as today (crit 4) --------------------------------------------------

ONLY_TALK = [
    "a senha do cofre mudou",
    "trocar a senha: amanhã",
    "token: 12 horas de validade",
    "usar Bearer token no cabeçalho",
    "o token expira em 24h",
    "api key: guardada no Vault",
    "PASSWORD=$DB_PASSWORD",
    "senha: <pedir ao dono>",
    "o commit 34626ea16071e925331f1d8cf8d7d839fffaaece entrou",
    "https://exemplo.com:8080/a@b",
    "-----BEGIN PUBLIC KEY-----",
    "sk-learn-contrib-examples",
    "Bearer " + "a" * 24,
    "sk-" + "a" * 30,
]


@pytest.mark.parametrize("text", ONLY_TALK)
def test_text_that_only_talks_about_a_secret_is_not_refused(text):
    assert not secret_filter.has_secret(text)


def test_a_path_with_a_digit_right_after_token_is_refused_and_that_is_accepted():
    """The one refusal the plan accepts and documents (crit 4)."""
    assert secret_filter.has_secret("token: /srv/app1/cache")


def test_found_names_only_patterns():
    names = secret_filter.found("ghp_" + X36 + " e senha: " + VALUE8)
    assert names == ["github", "label"]
    assert all(VALUE8 not in n for n in names)


# --- the store refuses before any connection (crit 2, 3) --------------------------------


@pytest.fixture
def repo(monkeypatch):
    """A repository whose pool may never be opened: the test fails if it is."""
    store = MemoryRepository("postgresql://axon@127.0.0.1:1/never")

    async def refuse():
        raise AssertionError("a connection was opened")

    monkeypatch.setattr(store, "_ensure_pool", refuse)
    return store


def _filler(n: int) -> str:
    return ("palavra comum " * (n // 14 + 1))[:n]


def _with_secret_at(position: int, total: int) -> str:
    """`total` characters of plain words with `senha: <fake>` starting at `position`."""
    secret = "senha: " + VALUE8 + " "
    text = (_filler(position - 1) + " " if position else "") + secret
    return text + _filler(total - len(text))


@pytest.mark.parametrize(("position", "total"), [(0, 40), (300, 900), (2100, 2500)])
def test_remember_refuses_a_secret_anywhere_in_the_whole_text(repo, position, total):
    text = _with_secret_at(position, total)
    assert len(text) == total and text.index("senha:") == position
    with pytest.raises(MemoryError) as refused:
        asyncio.run(repo.remember(PROJECT, text))
    assert refused.value.code == "secret_detected"
    assert str(refused.value) == "secret_detected"


def test_import_refuses_a_secret_before_any_connection(repo, monkeypatch):
    monkeypatch.setenv("AXON_AGENT", "import-openbot")
    from axon import provenance

    provenance.reset_for_tests()
    with pytest.raises(MemoryError) as refused:
        asyncio.run(repo.import_item(PROJECT, "m-1", _with_secret_at(300, 900), None))
    assert refused.value.code == "secret_detected"


def test_empty_text_stays_empty_text(repo):
    with pytest.raises(MemoryError) as refused:
        asyncio.run(repo.remember(PROJECT, "  \n "))
    assert refused.value.code == "empty_text"


# --- the value never shows up anywhere (crit 5) -----------------------------------------

SENTINEL = "Qw7" + "Zx4" + "Rt9" + "Lp2"  # FAKE, 12 characters


def _pieces(value: str, size: int = 6) -> list[str]:
    return [value[i:i + size] for i in range(len(value) - size + 1)]


@pytest.fixture
def client(monkeypatch, tmp_path, repo):
    from types import SimpleNamespace

    from starlette.testclient import TestClient

    import axon.mcp.server as full
    from axon.mcp import http, memory_tools
    from axon.mcp.memory_tools import mcp as server
    from axon.observability.trace_store import TraceStore

    async def nothing() -> None:
        return None

    monkeypatch.setattr(full, "open_process_store", nothing)
    monkeypatch.setattr(full, "close_process_store", nothing)
    monkeypatch.setattr(memory_tools, "_store", lambda: repo)
    traces = TraceStore(runtime=SimpleNamespace(data_root=tmp_path / "trace_data"))
    monkeypatch.setattr(full, "_TRACE_STORE", traces)
    token = "t0k3n-" + "x" * 40  # a test value
    server._session_manager = None  # noqa: SLF001
    app = http.build_app(server, token, 8767)
    with TestClient(app, base_url="http://127.0.0.1:8767") as c:
        yield c, token, traces


def test_a_refused_secret_leaves_no_piece_of_it_anywhere(client, caplog, capsys):
    c, token, traces = client
    caplog.set_level("DEBUG")
    text = f"o acesso do banco: password={SENTINEL} até sexta"
    response = c.post("/mcp", headers={
        "Accept": "application/json, text/event-stream", "Content-Type": "application/json",
        "Authorization": f"Bearer {token}"}, content=json.dumps({
            "jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "axon_remember", "arguments": {"text": text}}}))
    assert response.status_code == 200
    result = response.json()["result"]
    assert result.get("isError") is True
    assert result["content"][0]["text"] == "secret_detected"

    records = traces.load_all()
    trace = json.dumps([r.model_dump(mode="json") for r in records], default=str)
    out, err = capsys.readouterr()
    seen = {"answer": response.text, "trace": trace, "stdout": out, "stderr": err,
            "log": caplog.text}
    for where, content in seen.items():
        for piece in _pieces(SENTINEL):
            assert piece not in content, where

    invoked = [r.payload for r in records if r.stage == "invoke"]
    assert invoked and set(invoked[0]) == {"risk", "text_len", "text_sha8"}
    assert invoked[0]["text_len"] == len(text)
    errors = [r.payload for r in records if r.stage == "error"]
    assert errors and errors[0]["error_code"] == "secret_detected"


# --- the import check (crit 6) ---------------------------------------------------------


@pytest.fixture
def no_database(monkeypatch):
    import asyncpg

    def refuse(*_a, **_kw):
        raise AssertionError("connected to a database")

    monkeypatch.setattr(asyncpg, "connect", refuse)
    monkeypatch.setattr(asyncpg, "create_pool", refuse)


def test_the_import_check_prints_the_code_in_place_of_a_text_with_a_secret(
        tmp_path, no_database):
    from axon.openbot.rules import sha8
    from tests.fase4._roles import invoke

    secret = f"senha: {SENTINEL}"
    items = [{"id": "m-1", "text": secret, "created_at": None},
             {"id": "m-2", "text": "Prefere respostas curtas", "created_at": None}]
    file = Path(tmp_path / "m.jsonl")
    file.write_text("".join(json.dumps(i) + "\n" for i in items), encoding="utf-8")
    result = invoke(["import", "openbot-memories", "--agent", "nora", "--check", str(file)],
                    {"AXON_AGENT": "import-openbot"})
    assert result.exit_code == 0, result.output
    assert f"m-1 {sha8(secret)}: secret_detected" in result.stdout
    assert f"m-2 {sha8(items[1]['text'])}: Prefere respostas curtas" in result.stdout
    for piece in _pieces(SENTINEL):
        assert piece not in result.output


# --- the fakes stay fakes (crit 7) -----------------------------------------------------


def test_sanitize_is_not_the_filter():
    """AD-001: the filter is its own module; activity/sanitize.py is not touched by it."""
    import axon.activity.sanitize as sanitize

    assert "secret_filter" not in Path(sanitize.__file__).read_text(encoding="utf-8")


@pytest.mark.parametrize("label", ["senha do banco", "password for prod"])
def test_a_label_cut_from_its_value_by_words_is_a_known_gap(label):
    # review 6540693060 N2: documented in docs/storage.md as what the filter does not catch;
    # if a later pattern catches it, update the doc and this test together.
    assert not secret_filter.has_secret(f"{label}: {VALUE8}")
