"""No SQL write runs without a declared identity (F0.4 criterion 12)."""

from __future__ import annotations

import ast
import inspect
import re
from pathlib import Path

import asyncpg
import pytest

import axon
from axon.store.pg_activity_repository import PostgresActivityRepository
from axon.identity import IdentityMissingError
from axon.observability.traced_tool import _summarize_args
from axon.store.failure_store import FailureStore
from axon.store.lessons import LessonStore
from axon.store.outcome_store import OutcomeStore
from axon.store.pg_decision_repository import PostgresDecisionRepository
from axon.store.pg_session_repository import PostgresSessionRepository

from ._helpers import record

_WRITES = {
    PostgresSessionRepository: (
        "save_session_memory", "save_note", "save_code_change_inner", "save_session",
        "end_session",
    ),
    PostgresDecisionRepository: ("save_decision", "add_decision", "save_adr_inner"),
    PostgresActivityRepository: (
        "upsert_session", "upsert_event", "replay_spooled_event", "record_evidence_link",
        "ingest_batch", "add_commit_link",
    ),
    LessonStore: ("insert", "update"),
    FailureStore: ("save_failure",),
    OutcomeStore: ("save_outcome",),
}
_METHODS = [(cls, name) for cls, names in _WRITES.items() for name in names]


@pytest.mark.parametrize("cls,name", _METHODS, ids=[f"{c.__name__}.{n}" for c, n in _METHODS])
async def test_store_writes_refuse(no_identity, monkeypatch, cls, name):
    def database(*_a, **_kw):
        raise AssertionError("touched the database")

    monkeypatch.setattr(asyncpg, "connect", database)
    monkeypatch.setattr(asyncpg, "create_pool", database)
    method = getattr(cls("postgresql://unused"), name)
    required = [
        p for p in inspect.signature(method).parameters.values()
        if p.default is inspect.Parameter.empty
    ]
    args = [None for p in required if p.kind is not inspect.Parameter.KEYWORD_ONLY]
    kwargs = {p.name: None for p in required if p.kind is inspect.Parameter.KEYWORD_ONLY}

    with pytest.raises(IdentityMissingError):
        await method(*args, **kwargs)
    assert len(_METHODS) == 18
    assert record() is None


# ---------------------------------------------------------------------------
# The whole-tree guard
# ---------------------------------------------------------------------------

_SQL_WRITE = re.compile(
    r"\bINSERT\s+(OR\s+\w+\s+)?INTO\b|\bREPLACE\s+INTO\b|\bUPSERT\b"
    r"|\bUPDATE\s+(OR\s+\w+\s+)?\S+\s+SET\b|\bDELETE\s+FROM\b|\bTRUNCATE\b",
    re.IGNORECASE,
)
_BULK_CALLS = {"copy_records_to_table", "copy_to_table", "executemany"}
#: `register_session` writes the process's own row of `provenance.process_session`; every
#: caller has passed `require_scope` and `require_identity` first (Fase 3).
_ALLOWLIST = {"LessonStore._record_retrieval", "apply_pg_migrations", "register_session"}
_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)


def _literal(node: ast.AST) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(
            part.value if isinstance(part, ast.Constant) else "X" for part in node.values
        )
    return None


def _module_constants(module: ast.Module) -> dict[str, str]:
    constants = {}
    for node in module.body:
        if isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets, value = [node.target], node.value
        else:
            continue
        text = _literal(value)
        if text is not None:
            constants.update({t.id: text for t in targets if isinstance(t, ast.Name)})
    return constants


def _body(function) -> list[ast.stmt]:
    body = function.body
    first = body[0]
    if isinstance(first, ast.Expr) and _literal(first.value) is not None:
        return body[1:]
    return body


def _writes_sql(function, constants: dict[str, str]) -> bool:
    pieces: list[str] = []
    bulk = False
    stack: list[ast.AST] = list(reversed(_body(function)))
    while stack:
        node = stack.pop()
        if isinstance(node, (*_FUNCTIONS, ast.ClassDef)):
            continue  # judged on its own
        text = _literal(node)
        if text is not None:
            pieces.append(text)
            continue
        if isinstance(node, ast.Name) and node.id in constants:
            pieces.append(constants[node.id])
        if isinstance(node, ast.Call):
            func = node.func
            name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
            bulk = bulk or name in _BULK_CALLS
        stack.extend(reversed(list(ast.iter_child_nodes(node))))
    return bulk or bool(_SQL_WRITE.search(" ".join(pieces)))


def _call_name(statement: ast.stmt) -> str:
    value = statement.value if isinstance(statement, (ast.Expr, ast.Assign)) else None
    if not isinstance(value, ast.Call):
        return ""
    func = value.func
    return func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")


def _guarded(function) -> bool:
    """`require_identity` first, or (Fase 3) `require_scope` and then `require_identity`."""
    body = _body(function)
    names = [_call_name(statement) for statement in body[:2]]
    return bool(names) and (
        names[0] == "require_identity"
        or (names[0] == "require_scope" and names[1:] == ["require_identity"])
    )


def _scan(source: str) -> list[tuple[str, bool]]:
    """(qualified name, guarded) for every function in `source` that writes."""
    module = ast.parse(source)
    constants = _module_constants(module)
    found: list[tuple[str, bool]] = []

    def visit(node: ast.AST, prefix: str) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.ClassDef):
                visit(child, f"{prefix}{child.name}.")
            elif isinstance(child, _FUNCTIONS):
                if _writes_sql(child, constants):
                    found.append((f"{prefix}{child.name}", _guarded(child)))
                visit(child, f"{prefix}{child.name}.")
            else:
                visit(child, prefix)

    visit(module, "")
    return found


def _flagged(body: str) -> bool:
    return bool(_scan(f"def f():\n    x = {body}\n"))


@pytest.mark.parametrize(
    "literal",
    [
        'f"UPDATE {T} SET a = 1"',
        '"INSERT OR IGNORE INTO t VALUES (1)"',
        '"INSERT OR REPLACE INTO t VALUES (1)"',
        '"REPLACE INTO t VALUES (1)"',
        '"UPDATE OR IGNORE t SET a = 1"',
        '"insert into t values (1)"',
        '"DELETE FROM t"',
        '"TRUNCATE t"',
        'con.executemany(q, rows)',
    ],
)
def test_the_scanner_flags_writes(literal):
    assert _flagged(literal)


@pytest.mark.parametrize(
    "literal", ['"_truncated"', '"updated_at"', '"inserted"', '"deleted_rows"']
)
def test_the_scanner_leaves_look_alikes(literal):
    assert not _flagged(literal)


def test_every_sql_write_is_guarded():
    assert _scan(inspect.getsource(_summarize_args)) == []
    root = Path(axon.__file__).parent
    found: dict[str, bool] = {}
    for path in sorted(root.rglob("*.py")):
        for name, guarded in _scan(path.read_text(encoding="utf-8")):
            found[name] = guarded

    unguarded = {name for name, guarded in found.items() if not guarded}
    assert unguarded - _ALLOWLIST == set()
    assert _ALLOWLIST <= set(found)
    expected = {f"{cls.__name__}.{name}" for cls, name in _METHODS}
    # #187 moved the keyed upsert into a helper that holds SQL of its own
    expected |= {"PostgresSessionRepository._upsert_session_memory"}
    # I-03 (chain 20261216-axon-fase2): consolidation writes only its own schema, guarded too
    expected |= {"_event", "_propose", "_apply"}
    # Fase 3 S4: adopt-legacy sets the partition of legacy rows (audited by the 0013 guard)
    expected |= {"adopt"}
    # Fase 4 S4: agent memories are decisions of `openbot-<agent>` (door 5)
    expected |= {"MemoryRepository._remember_on", "MemoryRepository._forget_on",
                 "MemoryRepository._import_on"}
    assert set(found) - _ALLOWLIST == expected
