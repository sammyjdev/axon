"""Numbers of one pilot day, and the stop, alert and reset rules (Fase 4, crit 32 and 34).
Only numbers, ids of no item, and times leave here: never a text (crit 33)."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any

from axon.openbot.rules import is_dated_status
from benchmarks.pilot.transcripts import NATIVE_SEARCH, Call, Turn, is_used, parse_ts

BRT = timezone(timedelta(hours=-3))
PHASES = ("completar", "substituir")
SERVICES = ("openbot.service", "axon-mcp.service", "postgresql@16-main.service")
ERROR_RATE = 0.05
SLOW_CALL_S = 30
LATE = timedelta(hours=1)
INFRA = timedelta(hours=1)


# --- calendar ---------------------------------------------------------------------------


def day_one(g9: datetime) -> datetime:
    """Day 1 starts the Monday after G-9 (a Sunday), 00:00 BRT."""
    local = g9.astimezone(BRT).date() + timedelta(days=1)
    return datetime.combine(local, time(0), BRT)


def window(day: int, g9: datetime) -> tuple[datetime, datetime]:
    """[start, end) of day `day`; day 0 is the 7 days before G-9's day."""
    first = day_one(g9)
    if day == 0:
        end = first - timedelta(days=1)
        return end - timedelta(days=7), end
    start = first + timedelta(days=day - 1)
    return start, start + timedelta(days=1)


def scheduled(start: datetime, end: datetime) -> list[datetime]:
    """The scheduled deliveries in [start, end): weekdays 09:00, Friday 14:00, Saturday
    10:00 BRT."""
    slots = []
    day = start.astimezone(BRT).date()
    while datetime.combine(day, time(0), BRT) < end:
        weekday = day.weekday()
        hours = []
        if weekday < 5:
            hours.append(9)
        if weekday == 4:
            hours.append(14)
        if weekday == 5:
            hours.append(10)
        for hour in hours:
            at = datetime.combine(day, time(hour), BRT)
            if start <= at < end:
                slots.append(at)
        day += timedelta(days=1)
    return slots


def phase_of(at: datetime, switch: datetime | None) -> str:
    return "substituir" if switch is not None and at >= switch else "completar"


# --- deliveries -------------------------------------------------------------------------


@dataclass
class Delivery:
    at: datetime
    status: str  # on_time | late | missing
    turn: Turn | None


def deliveries(turns: list[Turn], slots: list[datetime]) -> list[Delivery]:
    out = []
    for slot in slots:
        found = next((t for t in turns if slot - timedelta(minutes=10) <= t.start
                      <= slot + timedelta(hours=12) and t.reply_at is not None), None)
        if found is None:
            out.append(Delivery(slot, "missing", None))
        elif found.reply_at <= slot + LATE:
            out.append(Delivery(slot, "on_time", found))
        else:
            out.append(Delivery(slot, "late", found))
    return out


# --- the trace --------------------------------------------------------------------------


@dataclass
class TraceCall:
    tool: str
    at: datetime
    ok: bool | None


def read_trace(path: Path | None, start: datetime, end: datetime) -> list[TraceCall]:
    """The AXON tool calls of the trace in [start, end): one per trace id."""
    if path is None or not path.is_file():
        return []
    calls: dict[str, TraceCall] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        caller = str(row.get("caller", ""))
        if not caller.startswith("mcp.axon_"):
            continue
        at = parse_ts(row["ts"])
        if not start <= at < end:
            continue
        call = calls.setdefault(row["trace_id"], TraceCall(caller[4:], at, None))
        if row.get("stage") == "output":
            call.ok = True
        elif row.get("stage") == "error":
            call.ok = False
    return list(calls.values())


def match_trace(calls: list[Call], trace: list[TraceCall]) -> tuple[list[bool], int]:
    """(per transcript call: a trace line was found, trace errors with no transcript call)."""
    free = sorted(trace, key=lambda c: c.at)
    seen = []
    for call in calls:
        best = None
        for t in free:
            if t.tool == call.tool and abs((t.at - call.at).total_seconds()) <= 60:
                best = t
                break
        if best is not None:
            free.remove(best)
        seen.append(best is not None)
    orphan_errors = sum(1 for t in free if t.ok is False)
    return seen, orphan_errors


# --- the watch lines --------------------------------------------------------------------


def read_watch(reports: Path, start: datetime, end: datetime) -> list[dict[str, Any]]:
    lines = []
    for path in sorted(reports.glob("watch-*.jsonl")):
        for raw in path.read_text(encoding="utf-8").splitlines():
            try:
                row = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if start <= parse_ts(row["ts"]) < end:
                lines.append(row)
    return sorted(lines, key=lambda r: r["ts"])


def _svc(line: dict[str, Any], unit: str) -> dict[str, Any]:
    return line.get("services", {}).get(unit) or {}


def _event(line: dict[str, Any], unit: str, name: str) -> int:
    return (_svc(line, unit).get("memory_events") or {}).get(name) or 0


def restarts(watch: list[dict[str, Any]], unit: str) -> list[datetime]:
    """When `unit` restarted, seen as a new InvocationID or a higher NRestarts."""
    times = []
    for before, after in zip(watch, watch[1:], strict=False):
        b, a = _svc(before, unit), _svc(after, unit)
        if (a.get("invocation_id") != b.get("invocation_id")
                or (a.get("n_restarts") or 0) > (b.get("n_restarts") or 0)):
            times.append(parse_ts(after["ts"]))
    return times


def machine(watch: list[dict[str, Any]], report: dict[str, Any] | None) -> dict[str, Any]:
    out: dict[str, Any] = {"watch_lines": len(watch), "services": {}}
    for unit in SERVICES:
        samples = [_svc(w, unit).get("memory_current") for w in watch]
        samples = [s for s in samples if isinstance(s, int)]
        first, last = (watch[0], watch[-1]) if watch else ({}, {})
        out["services"][unit] = {
            "restarts": len(restarts(watch, unit)),
            "oom_kill_delta": _event(last, unit, "oom_kill") - _event(first, unit, "oom_kill"),
            "high_delta": _event(last, unit, "high") - _event(first, unit, "high"),
            "memory_current": {"n": len(samples), "min": min(samples, default=None),
                               "max": max(samples, default=None)},
        }
    out["partitions"] = (report or {}).get("partitions")
    return out


DUMP_AT = time(23, 30)  # axon-dump.timer, UTC
DUMP_GRACE = timedelta(hours=1)


def report_due(now: datetime) -> date:
    """The UTC date of the newest daily report that must exist at `now`: the dump runs at
    23:30 UTC and has one hour to write it."""
    t = (now - DUMP_GRACE).astimezone(UTC)
    return t.date() if t.time() >= DUMP_AT else t.date() - timedelta(days=1)


def read_report(reports: Path, due: date) -> tuple[dict[str, Any] | None, str | None]:
    """(the report of `due`, else the newest one; an alert or None). A missing or older
    report is an alert: without it the partition rule sees nothing (Rita F1)."""
    path = reports / f"daily-{due.isoformat()}.json"
    if not path.is_file():
        candidates = sorted(reports.glob("daily-*.json"))
        if not candidates:
            return None, "partition_report_missing"
        path = candidates[-1]
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, "partition_report_missing"
    stamp = path.stem.removeprefix("daily-")
    try:
        stale = date.fromisoformat(stamp) < due
    except ValueError:
        stale = True
    return report, (f"partition_report_stale {stamp}" if stale else None)


# --- one day ----------------------------------------------------------------------------


def _p95(values: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return round(ordered[max(0, math.ceil(0.95 * len(ordered)) - 1)], 1)


def _phase_counts(turns: list[Turn], trace: list[TraceCall], infra: list[datetime]
                  ) -> dict[str, Any]:
    axon = [c for t in turns for c in t.calls if c.kind == "axon"]
    seen, orphan = match_trace(axon, trace)
    errors = []
    for call, traced in zip(axon, seen, strict=True):
        if call.error or call.result_at is None or not traced:
            errors.append(call.at)
    errors += [t.at for t in trace if t.ok is False][:orphan]
    infra_errors = sum(1 for at in errors if any(r <= at < r + INFRA for r in infra))
    searched = [t for t in turns if any(c.tool in ("axon_recall", NATIVE_SEARCH)
                                        for c in t.calls)]

    def used(turn: Turn, kind: str | None) -> bool:
        return any(is_used(i, text, turn.reply) for c in turn.calls
                   if kind is None or c.kind == kind for i, text in c.items)

    native = [c for t in turns for c in t.calls if c.kind == "native"]
    return {
        "T": len(turns), "S": len(searched),
        "U": sum(1 for t in searched if used(t, None)),
        "U_axon": sum(1 for t in searched if used(t, "axon")),
        "U_native_search": sum(1 for t in searched
                               if any(c.tool == NATIVE_SEARCH for c in t.calls)
                               and used(t, "native")),
        "axon_calls": len(axon) + max(0, len(trace) - sum(seen)),
        "axon_errors": len(errors), "axon_errors_infra": infra_errors,
        "axon_p95_ms": _p95([c.latency_ms for c in axon if c.latency_ms is not None]),
        "axon_slow": sum(1 for c in axon if (c.latency_ms or 0) > SLOW_CALL_S * 1000),
        "native_calls": len(native),
        "writes": {"axon": sum(1 for c in axon if c.tool == "axon_remember"),
                   "native": sum(1 for c in native if c.tool == "remember")},
    }


def _native_r11(turns: list[Turn]) -> dict[str, Any] | None:
    """R11 of the native memories read literally: the last block of the day and the
    searches after it, `parcial` when fewer than N."""
    last = None
    for index, turn in enumerate(turns):
        if turn.memory_block is not None:
            last = index
    if last is None:
        return None
    listed, total = turns[last].memory_block
    merged = {m.id: m.text for m in listed}
    for turn in turns[last:]:
        for call in turn.calls:
            if call.tool == NATIVE_SEARCH:
                merged.update(dict(call.items))
    dated = sum(1 for text in merged.values() if is_dated_status(text))
    return {"n": len(merged), "N": total, "dated_status": dated,
            "parcial": len(merged) < total}


def measure_day(day: int, turns: list[Turn], *, g9: datetime, switch: datetime | None,
                reports: Path, trace_file: Path | None, app_asar_sha: str | None,
                confirmed_miss: set[date], day0_sha: str | None,
                now: datetime | None = None) -> dict[str, Any]:
    """`now`: the time of a `watch` run; a `daily` run measures up to the end of the day."""
    start, end = window(day, g9)
    mine = [t for t in turns if start <= t.start < end]
    trace = read_trace(trace_file, start, end)
    watch = read_watch(reports, start - timedelta(minutes=20), end)
    infra = [*restarts(watch, "axon-mcp.service"),
             *restarts(watch, "postgresql@16-main.service")]
    phases = {}
    for phase in PHASES:
        turns_in = [t for t in mine if phase_of(t.start, switch) == phase]
        trace_in = [c for c in trace if phase_of(c.at, switch) == phase]
        if turns_in or trace_in:
            phases[phase] = _phase_counts(turns_in, trace_in, infra)
    slots = deliveries(mine, scheduled(start, end))
    report, report_alert = read_report(reports, report_due(min(now or end, end)))
    out: dict[str, Any] = {
        "day": day, "window": [start.isoformat(), end.isoformat()],
        "phases": phases,
        "deliveries": {
            "scheduled": len(slots),
            "on_time": sum(d.status == "on_time" for d in slots),
            "late": sum(d.status == "late" for d in slots),
            "missing": sum(d.status == "missing" for d in slots),
            "slots": [[d.at.isoformat(), d.status] for d in slots],
        },
        "machine": machine(watch, report),
        "r11": {"axon": ((report or {}).get("r11") or {}).get("openbot-nora"),
                "native": _native_r11(mine)},
        "version": {"app_asar_sha256": app_asar_sha},
    }
    if day == 0:
        u_native = sum(p["U_native_search"] for p in phases.values())
        out["control"] = {"U_native_search": u_native, "uso": "visto" if u_native else "cego"}
        missed = [d.at for d in slots if d.status == "missing"
                  and d.at.astimezone(BRT).date() not in confirmed_miss]
        out["missing_routine_turns"] = len(missed)
    stop, reasons, alerts = rules(out, mine, watch, slots)
    if report_alert:
        alerts.append(report_alert)
    out["stop"], out["reasons"] = stop, reasons
    out["alert"], out["alerts"] = bool(alerts), alerts
    out["reset"] = bool(day >= 1 and day0_sha and app_asar_sha and app_asar_sha != day0_sha)
    return out


# --- stop, alert (crit 34) --------------------------------------------------------------


def rules(day: dict[str, Any], turns: list[Turn], watch: list[dict[str, Any]],
          slots: list[Delivery]) -> tuple[bool, list[str], list[str]]:
    reasons: list[str] = []
    alerts: list[str] = []
    partitions = (day["machine"].get("partitions") or {})
    outside = sum(n for table in partitions.values() for p, n in table.items()
                  if p != "personal")
    if outside:
        reasons.append(f"rows_outside_personal {outside}")
    openbot = "openbot.service"
    if restarts(watch, openbot):
        reasons.append("openbot_restart (to confirm)")
    first, last = (watch[0], watch[-1]) if watch else ({}, {})
    if _event(last, openbot, "oom_kill") > _event(first, openbot, "oom_kill"):
        reasons.append("openbot_oom_kill (to confirm)")
    states = [_svc(w, "axon-mcp.service").get("active_state") for w in watch]
    if any(a != "active" and b != "active"
           for a, b in zip(states, states[1:], strict=False)):
        reasons.append("axon_mcp_down_two_watch_lines")
    for slot in slots:
        if slot.status == "on_time":
            continue
        until = slot.at + timedelta(hours=12) if slot.turn is None else slot.turn.reply_at
        axon_failed = any(
            c.kind == "axon" and (c.result_at is None or c.error
                                  or (c.latency_ms or 0) > SLOW_CALL_S * 1000)
            for t in turns if slot.at - timedelta(minutes=10) <= t.start <= until
            for c in t.calls)
        down = any(_svc(w, "axon-mcp.service").get("active_state") != "active"
                   for w in watch if slot.at <= parse_ts(w["ts"]) <= until)
        if axon_failed or down:
            reasons.append(f"delivery_{slot.status}_with_axon_failure {slot.at.isoformat()}")
    for phase, counts in day["phases"].items():
        calls = counts["axon_calls"]
        counted = counts["axon_errors"] - counts["axon_errors_infra"]
        if calls and counted / calls > ERROR_RATE:
            reasons.append(f"axon_errors {counted}/{calls} {phase}")
    for unit in SERVICES:
        if _event(last, unit, "high") > _event(first, unit, "high"):
            alerts.append(f"memory_high {unit}")
    available, total = last.get("mem_available_kb"), last.get("mem_total_kb")
    if available and total and available < 0.25 * total:
        alerts.append("mem_available_below_25pct")
    return bool(reasons), reasons, alerts


def now_utc() -> datetime:
    return datetime.now(UTC)
