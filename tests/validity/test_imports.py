"""Criterion 1 / D6: axon.validity imports only the standard library, axon.core and axon.models.

Two checks: the import statements of every file of the package (static), and the modules a fresh interpreter
loads when it imports the package (transitive).
"""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path

import axon.validity

PKG = Path(axon.validity.__file__).resolve().parent
ALLOWED_AXON = ("axon.validity", "axon.core", "axon.models")


def _allowed(name: str) -> bool:
    top = name.split(".")[0]
    if top in sys.stdlib_module_names or top == "__future__":
        return True
    return any(name == a or name.startswith(a + ".") for a in ALLOWED_AXON)


def test_static_imports_are_on_the_allow_list() -> None:
    bad = []
    for path in sorted(PKG.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                bad += [(path.name, a.name) for a in node.names if not _allowed(a.name)]
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                if node.level:  # relative import stays inside the package
                    continue
                if not _allowed(mod):
                    bad.append((path.name, mod))
    assert bad == []


def test_runtime_imports_are_on_the_allow_list() -> None:
    code = (
        "import sys, json; before = set(sys.modules); import axon.validity; "
        "print(json.dumps(sorted(set(sys.modules) - before)))"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)  # noqa: S603
    loaded = json.loads(out.stdout)
    bad = [m for m in loaded if not (_allowed(m) or m == "axon")]
    assert bad == []
