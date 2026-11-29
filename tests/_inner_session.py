"""Inner pytest sessions that load the real tests/conftest.py by path.

Only the conftest's hooks are re-exported: its container-backed autouse fixtures
must not run in an inner session.
"""

from __future__ import annotations

from pathlib import Path

REAL_CONFTEST = Path(__file__).resolve().parent / "conftest.py"

HOOKS = (
    "pytest_sessionstart",
    "pytest_make_collect_report",
    "pytest_runtest_makereport",
    "pytest_sessionfinish",
    "pytest_terminal_summary",
)

_CONFTEST = """\
import importlib.util
import sys

_SPEC = importlib.util.spec_from_file_location("axon_repo_conftest", {conftest!r})
_repo = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = _repo
_SPEC.loader.exec_module(_repo)
for _name in {hooks!r}:
    if hasattr(_repo, _name):
        globals()[_name] = getattr(_repo, _name)
"""

INI = """\
[pytest]
addopts = --strict-markers
markers =
    pg: needs Postgres
    http: needs the http extra
"""


def conftest_source(extra: str = "") -> str:
    return _CONFTEST.format(conftest=str(REAL_CONFTEST), hooks=HOOKS) + extra
