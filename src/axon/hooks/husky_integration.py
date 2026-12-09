"""Husky integration helpers (dec-113).

We refuse to mutate ``.husky/`` files automatically — husky's contract
with package.json + lifecycle scripts makes silent edits risky. Instead
we emit a wrapper text the user pastes manually into their husky hook.
"""

from __future__ import annotations

import shlex
import sys

from axon.hooks.git_installer import HOOKS


def wrapper_text(event: str, partition: str | None = None) -> str:
    """The shell snippet to paste into ``.husky/{hook}``.

    ``event`` is a hook name from ``HOOKS``. Failure is swallowed so husky
    chains continue. The ``AXON_PARTITION=<p>`` prefix is where the hook's process
    gets its partition (Fase 3); an empty one hides a value the shell exported.
    """
    py = sys.executable
    logical = HOOKS.get(event, event)
    value = shlex.quote(partition or "")
    return (
        "# >>> AXON >>>\n"
        f"AXON_PARTITION={value} {py} -m axon.hooks.git_event {logical} || true\n"
        "# <<< AXON <<<\n"
    )


def dry_run_message(partition: str | None = None) -> str:
    """Multi-hook preview message shown when ``--apply`` is not passed."""
    hooks = list(HOOKS)
    lines = [
        "husky detected. AXON will NOT modify your .husky/ files.",
        "Paste the following lines into each husky hook:",
        "",
    ]
    for h in hooks:
        lines.append(f"# In .husky/{h}:")
        lines.append(wrapper_text(h, partition).rstrip())
        lines.append("")
    return "\n".join(lines)
