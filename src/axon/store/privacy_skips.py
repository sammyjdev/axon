"""The path-free count of captures skipped under the restricted tree (F0.4b door 4).

It holds no path, cwd, repo or project name, tool argument or captured text: a
counter that said where client work lives would itself be the leak.
"""

from __future__ import annotations

import contextlib
import json
import os
import uuid
from datetime import UTC, datetime
from pathlib import Path

EVENTS = frozenset(
    {"git_commit", "git_post_merge", "cli_note", "cli_session_note", "cli_adr_add", "mcp_write"}
)
OUTCOMES = frozenset({"skipped", "refused", "denied", "unclear"})


def privacy_skips_path() -> Path:
    from axon.config.runtime import load_runtime_config

    return load_runtime_config().data_root / "privacy-skips.json"


def read_privacy_skips() -> dict | None:
    """The record, None without one; OSError or ValueError if it is not one."""
    try:
        text = privacy_skips_path().read_bytes().decode("utf-8")
    except FileNotFoundError:
        return None
    data = json.loads(text)
    counts = data.get("counts") if isinstance(data, dict) else None
    if not (
        isinstance(counts, dict)
        and data.get("version") == 1
        and isinstance(data.get("last_at"), str)
        and isinstance(data.get("last_event"), str)
        and data["last_event"] in EVENTS
        and isinstance(data.get("last_outcome"), str)
        and data["last_outcome"] in OUTCOMES
        and counts.keys() <= EVENTS
        and all(
            isinstance(by_outcome, dict)
            and by_outcome.keys() <= OUTCOMES
            and all(type(count) is int for count in by_outcome.values())
            for by_outcome in counts.values()
        )
    ):
        raise ValueError("not a privacy skip record")
    return data


def record_privacy_skip(event: str, outcome: str) -> None:
    """Count one skip. Never raises and prints nothing, whatever goes wrong.

    No lock: two simultaneous skips can lose one increment.
    """
    tmp: Path | None = None
    try:
        if event not in EVENTS or outcome not in OUTCOMES:
            return
        record = privacy_skips_path()
        previous = None
        with contextlib.suppress(OSError, ValueError):  # unreadable: start over
            previous = read_privacy_skips()
        counts = previous["counts"] if previous else {}
        by_outcome = counts.setdefault(event, {})
        by_outcome[outcome] = by_outcome.get(outcome, 0) + 1
        entry = {
            "version": 1,
            "counts": counts,
            "last_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "last_event": event,
            "last_outcome": outcome,
        }
        record.parent.mkdir(parents=True, exist_ok=True)
        tmp = record.with_name(f"{record.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
        tmp.write_text(json.dumps(entry), encoding="utf-8")
        os.replace(tmp, record)
    except Exception:  # best effort: the capture stays refused either way
        if tmp is not None:
            with contextlib.suppress(OSError):
                tmp.unlink(missing_ok=True)


def status_line() -> str:
    try:
        data = read_privacy_skips()
    except (OSError, ValueError):
        return "privacy skips (info): unreadable record"
    if data is None:
        return "privacy skips (info): 0"
    pairs = sorted(
        (event, outcome, count)
        for event, by_outcome in data["counts"].items()
        for outcome, count in by_outcome.items()
    )
    listed = ", ".join(f"{event} {outcome} {count}" for event, outcome, count in pairs)
    return (
        f"privacy skips (info): {sum(count for *_, count in pairs)} ({listed}; "
        f"last {data['last_at']} {data['last_event']} {data['last_outcome']})"
    )
