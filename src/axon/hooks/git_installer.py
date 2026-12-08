"""Install and remove AXON git hooks.

Each hook is a tiny shell snippet that calls ``python -m axon.hooks.git_event``.
Hook failures are swallowed so they never block a git operation. A push is
not an AXON event: no ``pre-push`` is installed.
"""

from __future__ import annotations

import json
import shlex
import stat
import sys
from pathlib import Path

from axon.exceptions import GitAnchorError

# git hook filename -> logical event passed to `axon.hooks.git_event`.
# post-merge / post-checkout were added by dec-111 to trigger L1-full
# revalidation of pending ADR drafts; post-checkout went with them (dec-138).
HOOKS: dict[str, str] = {
    "post-commit": "commit",
    "post-merge": "post-merge",
}

# Hooks older versions installed and this one does not. Installing or
# uninstalling strips AXON's block from them, so a push or a checkout stops
# paying for a Python start that does nothing.
RETIRED_HOOKS: tuple[str, ...] = ("pre-push", "post-checkout")

_BEGIN = "# >>> AXON git hook >>>"
_END = "# <<< AXON git hook <<<"


def _block(event: str, partition: str | None = None) -> str:
    # Bake in the interpreter that has `axon` installed (typically the pipx
    # venv). `command -v python` is unreliable on machines where the system
    # `python`/`python3` is a different env without the axon package.
    py = shlex.quote(sys.executable)
    # The hook's partition comes from this block only, for the hook's own process: the
    # assignment prefixes the command, and an empty one hides a value the shell
    # exported, so a block without a partition refuses visibly (Fase 3). Its own line,
    # so the line with `-m axon.hooks.git_event` still starts with the interpreter.
    value = shlex.quote(partition) if partition else ""
    return (
        f"{_BEGIN}\n"
        "# managed by `axon install-hooks` — failure never blocks git\n"
        f"AXON_PARTITION={value} \\\n"
        f"{py} -m axon.hooks.git_event {event} || true\n"
        f"{_END}\n"
    )


def _hooks_dir(repo_path: Path | str) -> Path:
    repo = Path(repo_path)
    if not (repo / ".git").exists():
        raise GitAnchorError("not a git repository", repo=str(repo))
    hooks_dir = repo / ".git" / "hooks"
    hooks_dir.mkdir(parents=True, exist_ok=True)
    return hooks_dir


def _replace_block(text: str, new_block: str) -> str:
    """Replace the AXON-managed block in `text` with `new_block` in place."""
    out: list[str] = []
    skipping = False
    replaced = False
    for line in text.splitlines():
        if line.strip() == _BEGIN:
            skipping = True
            if not replaced:
                out.append(new_block.rstrip("\n"))
                replaced = True
            continue
        if line.strip() == _END:
            skipping = False
            continue
        if not skipping:
            out.append(line)
    return "\n".join(out) + "\n"


def _strip_block(text: str) -> str:
    """Remove the AXON-managed block from a hook file's text."""
    out: list[str] = []
    skipping = False
    for line in text.splitlines():
        if line.strip() == _BEGIN:
            skipping = True
            continue
        if line.strip() == _END:
            skipping = False
            continue
        if not skipping:
            out.append(line)
    body = "\n".join(out).rstrip()
    return body + "\n" if body else ""


def install_hooks(repo_path: Path | str = ".", *, partition: str | None = None) -> list[str]:
    """Install AXON git hooks. Idempotent — already-installed hooks are skipped.

    `partition` is written into the block: the hook's process gets it from there alone.
    Without one the hooks refuse every capture (`partition_missing`).

    Returns the hook names that were newly installed.
    """
    hooks_dir = _hooks_dir(repo_path)
    installed: list[str] = []
    for hook_name, event in HOOKS.items():
        target = hooks_dir / hook_name
        desired_block = _block(event, partition)
        if target.exists():
            existing = target.read_text(encoding="utf-8")
            if _BEGIN in existing:
                new_text = _replace_block(existing, desired_block)
                if new_text == existing:
                    continue  # already up to date
            else:
                new_text = existing.rstrip() + "\n\n" + desired_block
        else:
            new_text = "#!/usr/bin/env bash\n" + desired_block
        target.write_text(new_text, encoding="utf-8")
        target.chmod(target.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
        installed.append(hook_name)
    _strip_hooks(hooks_dir, RETIRED_HOOKS)
    try:
        register_repo(repo_path)
    except (OSError, ValueError):
        pass  # best effort: a failing registry write never breaks the install

    return installed


def registry_path() -> Path:
    """The list of onboarded repos that doctor reads."""
    from axon.config.runtime import load_runtime_config

    return load_runtime_config().data_root / "onboarded_repos.json"


def registered_repos() -> list[str]:
    """Raises ``ValueError``/``OSError`` on a registry that cannot be read as a list."""
    registry_file = registry_path()
    if not registry_file.is_file():
        return []
    entries = json.loads(registry_file.read_text(encoding="utf-8"))
    if not isinstance(entries, list):
        raise ValueError(f"{registry_file} is not a JSON list")
    return entries


def register_repo(repo_path: Path | str) -> None:
    """Record the repo root in the registry. An invalid registry is never rewritten."""
    registry_file = registry_path()
    registry_file.parent.mkdir(parents=True, exist_ok=True)
    entries = registered_repos()
    resolved = str(Path(repo_path).resolve())
    if resolved not in entries:
        registry_file.write_text(json.dumps([*entries, resolved]), encoding="utf-8")


def uninstall_hooks(repo_path: Path | str = ".") -> list[str]:
    """Remove AXON-managed hook blocks. Returns the hook names touched."""
    return _strip_hooks(_hooks_dir(repo_path), (*HOOKS, *RETIRED_HOOKS))


def _strip_hooks(hooks_dir: Path, names: tuple[str, ...]) -> list[str]:
    """Strip AXON's block from each named hook, deleting a hook left empty."""
    removed: list[str] = []
    for hook_name in names:
        target = hooks_dir / hook_name
        if not target.exists():
            continue
        existing = target.read_text(encoding="utf-8")
        if _BEGIN not in existing:
            continue
        stripped = _strip_block(existing)
        if stripped.strip() in ("", "#!/usr/bin/env bash"):
            target.unlink()
        else:
            target.write_text(stripped, encoding="utf-8")
        removed.append(hook_name)
    return removed


def hooks_installed(repo_path: Path | str = ".") -> bool:
    """True if every AXON hook is installed in the repo."""
    hooks_dir = Path(repo_path) / ".git" / "hooks"
    if not hooks_dir.exists():
        return False
    return all(
        (hooks_dir / name).exists() and _BEGIN in (hooks_dir / name).read_text("utf-8")
        for name in HOOKS
    )
