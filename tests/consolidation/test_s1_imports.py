"""S1 AC6, AC7: no LLM, network or cost in consolidation or abstention; pg tests never skip."""

from __future__ import annotations

import ast
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ALLOWED = {"asyncpg", "pydantic", "typer", "axon"}
FORBIDDEN_LOADED = ("httpx", "openai", "anthropic", "requests", "fastembed", "onnxruntime")


def guarded_files() -> list[Path]:
    files = sorted((ROOT / "src" / "axon" / "consolidation").rglob("*.py"))
    abstention = ROOT / "src" / "axon" / "recall" / "abstention.py"
    return files + ([abstention] if abstention.exists() else [])


def outside_imports(source: str) -> list[str]:
    """Top-level names of the imports that are not stdlib, asyncpg, pydantic, typer or axon."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names = [node.module]
        else:
            continue
        for name in names:
            top = name.split(".")[0]
            if top not in sys.stdlib_module_names and top not in ALLOWED:
                found.append(name)
    return found


def test_t06_ac6_import_rule_catches_a_planted_import() -> None:
    """T-06 AC6: `import httpx` added to a module -> failure naming the file and the module."""
    assert outside_imports("import httpx\nfrom openai import X\nimport json\nimport asyncpg") == [
        "httpx", "openai"]
    assert outside_imports("from axon.identity import resolve_gates\nfrom . import db") == []


def test_t06_ac6_consolidation_and_abstention_import_only_allowed_modules() -> None:
    """T-06 AC6: every module of src/axon/consolidation/ and recall/abstention.py imports only the allowed modules."""
    files = guarded_files()
    assert files
    bad = {str(p.relative_to(ROOT)): found for p in files
           if (found := outside_imports(p.read_text(encoding="utf-8")))}
    assert bad == {}


def test_t06_ac6_no_llm_or_network_module_is_loaded() -> None:
    """T-06 AC6: after loading the consolidation modules, sys.modules holds none of the network or model modules."""
    modules = [
        "axon.consolidation." + p.stem if p.parent.name == "consolidation" else "axon.recall.abstention"
        for p in guarded_files() if p.stem != "__init__"
    ]
    code = (
        "import sys, importlib\n"
        f"for m in {modules!r}: importlib.import_module(m)\n"
        f"print(sorted(set({list(FORBIDDEN_LOADED)!r}) & set(m.split('.')[0] for m in sys.modules)))\n"
    )
    inherited = os.environ.get("PYTHONPATH", "")  # keeps the netguard of door 17
    out = subprocess.run(  # noqa: S603
        [sys.executable, "-c", code], capture_output=True, text=True, cwd=ROOT, check=True,
        env={**os.environ, "PYTHONPATH": f"{ROOT / 'src'}{os.pathsep}{inherited}"},
    )
    assert out.stdout.strip() == "[]", out.stderr


def test_t07_ac7_every_database_test_of_consolidation_is_marked_pg() -> None:
    """T-07 AC7: every test file of tests/consolidation/ that opens a database carries the pg marker, so CI never skips it."""
    here = Path(__file__).resolve().parent
    for path in sorted(here.glob("test_*.py")):
        text = path.read_text(encoding="utf-8")
        if "fresh_database" in text or "asyncpg.connect" in text:
            assert "pytestmark = pytest.mark.pg" in text, path.name
