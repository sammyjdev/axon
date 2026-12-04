"""Door 17's guard as the pytest process uses it (F1.1a).

Loaded by path from tests/conftest.py, because a nested pytest session has no `tests`
package. Every copy of this module shares the one guard installed in the process.
"""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path
from typing import Any

GUARD_DIR = Path(__file__).resolve().parent
_FORWARDED = (
    "AXON_TEST_NETGUARD",
    "AXON_NETGUARD_COUNT_FILE",
    "AXON_NETGUARD_TEST_PORT",
    "AXON_NETGUARD_PARENT_SESSION",
)


def install() -> Any:
    """The process's guard, installed on the first call."""
    state = getattr(sys, "_axon_netguard", None)
    if state is not None:
        return state
    spec = importlib.util.spec_from_file_location(
        "_axon_netguard_guard", GUARD_DIR / "sitecustomize.py"
    )
    if spec is None or spec.loader is None:
        raise RuntimeError(f"no guard in {GUARD_DIR}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.install()


def guarded_ports() -> set[int]:
    return install().guarded_ports()


def is_guarded(host: str, port: int) -> bool:
    state = install()
    return port in state.guarded_ports() and state.reaches_loopback(host)


def libpq_target_is_guarded(args: tuple, kwargs: dict) -> bool:
    return install().guarded_libpq_target(args, kwargs) is not None


def check_container_port(container: Any) -> None:
    """Refuse a container Docker mapped to a guarded host port, before anything connects."""
    state = install()
    port = int(container.get_exposed_port(5432))
    if port in state.guarded_ports():
        state.refuse("test container", "localhost", port)


def guard_path(inherited: str | None) -> str:
    """PYTHONPATH with the guard's folder first."""
    others = [p for p in (inherited or "").split(os.pathsep) if p and p != str(GUARD_DIR)]
    return os.pathsep.join([str(GUARD_DIR), *others])


def child_env(env: dict[str, str]) -> dict[str, str]:
    """A child environment built from scratch, with the guard added to it."""
    guard = {name: os.environ[name] for name in _FORWARDED if name in os.environ}
    return {**env, **guard, "PYTHONPATH": guard_path(env.get("PYTHONPATH"))}
