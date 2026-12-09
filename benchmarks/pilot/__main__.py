"""`python -m benchmarks.pilot watch|daily|verdict` (Fase 4, crit 32-35).

- `daily --day <n>`: `dia-<n>.json` and `dia-<n>.md` (12 lines at most) in `--out`.
- `watch`: the stop, alert and reset rules on the day so far; `watch.json` in `--out`.
- `verdict`: the mode rule and gate 5 on the day files; `veredito.json` and `veredito.md`.

Exit codes: 0 nothing to report; 10 stop; 11 reset (the OpenBot app changed); 12 day 0
misses a scheduled delivery (`missing_routine_turns`); 13 alert (memory, RAM, or the daily
report missing or stale). Outputs hold numbers,
codes and times only: no text of a transcript, a memory or an item (crit 33).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from benchmarks.pilot import measures, verdict
from benchmarks.pilot.transcripts import parse_ts, read_turns

STOP, RESET, MISSING, ALERT = 10, 11, 12, 13


def _sha256(path: str | None) -> str | None:
    if not path or not Path(path).is_file():
        return None
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--transcripts", required=True, type=Path)
    parser.add_argument("--reports", type=Path, default=Path("/var/lib/axon/reports"))
    parser.add_argument("--trace", type=Path,
                        default=Path("/var/lib/axon/data/trace/records.jsonl"))
    parser.add_argument("--g9", required=True, help="the time of G-9 (ISO)")
    parser.add_argument("--switch", help="the time of the mode switch, G-10 (ISO)")
    parser.add_argument("--app-asar", help="OpenBot's app.asar, whose sha256 is recorded")
    parser.add_argument("--out", required=True, type=Path, help="the folder piloto/")


def _day0_sha(out: Path) -> str | None:
    path = out / "dia-00.json"
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))["version"]["app_asar_sha256"]


def _measure(args: argparse.Namespace, day: int, now: datetime | None = None
             ) -> dict[str, Any]:
    turns = read_turns(args.transcripts.glob("*.jsonl"))
    return measures.measure_day(
        day, turns, g9=parse_ts(args.g9),
        switch=parse_ts(args.switch) if args.switch else None,
        reports=args.reports, trace_file=args.trace, app_asar_sha=_sha256(args.app_asar),
        confirmed_miss={date.fromisoformat(d) for d in getattr(args, "confirmed_miss", [])},
        day0_sha=_day0_sha(args.out), now=now)


def _flags(args: argparse.Namespace, today: dict[str, Any]) -> None:
    """`switch` and `fim` of the calendar, over the day files so far."""
    days = [*_load_days(args.out, below=today["day"]), today]
    pilot = [d for d in days if d["day"] >= 1]
    n = today["day"]
    if not args.switch:
        s = sum(d["phases"].get("completar", {}).get("S", 0) for d in pilot)
        today["switch"] = n >= 1 and ((n >= 3 and s >= verdict.MIN_S) or n >= 7)
        today["fim"] = False
    else:
        sub = [d for d in pilot if "substituir" in d["phases"]]
        s = sum(d["phases"]["substituir"].get("S", 0) for d in sub)
        today["switch"] = False
        today["fim"] = (len(sub) >= 4 and s >= verdict.MIN_S) or n >= 14


def _load_days(out: Path, below: int | None = None) -> list[dict[str, Any]]:
    days = []
    for path in sorted(out.glob("dia-*.json")):
        day = json.loads(path.read_text(encoding="utf-8"))
        if below is None or day["day"] < below:
            days.append(day)
    return sorted(days, key=lambda d: d["day"])


def _md(day: dict[str, Any]) -> str:
    lines = [f"# dia {day['day']:02d}"]
    for phase, p in day["phases"].items():
        lines.append(f"- {phase}: T {p['T']}, S {p['S']}, U {p['U']}, U_axon {p['U_axon']},"
                     f" AXON {p['axon_calls']} chamadas, {p['axon_errors']} erros"
                     f" ({p['axon_errors_infra']} infra), p95 {p['axon_p95_ms']} ms")
    d = day["deliveries"]
    lines.append(f"- entregas: {d['scheduled']} agendadas, {d['on_time']} no horário,"
                 f" {d['late']} atrasadas, {d['missing']} perdidas")
    if "control" in day:
        lines.append(f"- controle positivo: uso {day['control']['uso']}")
    lines.append(f"- parada: {'sim' if day['stop'] else 'não'} {' '.join(day['reasons'])}")
    lines.append(f"- alerta: {'sim' if day['alert'] else 'não'} {' '.join(day['alerts'])}")
    lines.append(f"- reset: {day['reset']}; switch: {day.get('switch')}; fim: {day.get('fim')}")
    return "\n".join(lines[:12]) + "\n"


def _exit(day: dict[str, Any]) -> int:
    if day.get("missing_routine_turns"):
        return MISSING
    if day["stop"]:
        return STOP
    if day["reset"]:
        return RESET
    if day["alert"]:
        return ALERT
    return 0


def daily(args: argparse.Namespace) -> int:
    args.out.mkdir(parents=True, exist_ok=True)
    day = _measure(args, args.day)
    _flags(args, day)
    stem = args.out / f"dia-{args.day:02d}"
    stem.with_suffix(".json").write_text(json.dumps(day, indent=2, sort_keys=True) + "\n",
                                         encoding="utf-8")
    stem.with_suffix(".md").write_text(_md(day), encoding="utf-8")
    code = _exit(day)
    if code == MISSING:
        print("missing_routine_turns", file=sys.stderr)
    return code


def watch(args: argparse.Namespace) -> int:
    args.out.mkdir(parents=True, exist_ok=True)
    now = parse_ts(args.now) if args.now else measures.now_utc()
    first = measures.day_one(parse_ts(args.g9))
    day = max(1, (now - first) // timedelta(days=1) + 1)
    result = _measure(args, day, now)
    state = {"ts": now.isoformat(), "day": day, "stop": result["stop"],
             "reasons": result["reasons"], "alert": result["alert"],
             "alerts": result["alerts"], "reset": result["reset"]}
    (args.out / "watch.json").write_text(json.dumps(state, sort_keys=True) + "\n",
                                         encoding="utf-8")
    result.pop("missing_routine_turns", None)
    return _exit(result)


def run_verdict(args: argparse.Namespace) -> int:
    days = _load_days(args.out)
    if any(d.get("reset") for d in days):
        print("reset: true (app.asar mudou; o piloto recomeça)")
        return RESET
    answers = {"completar": args.answer_completar, "substituir": args.answer_substituir}
    chosen, detail = verdict.mode(days, answers)
    gate, why = verdict.gate5(days, answers)
    out = {"modo": chosen, "portao_5": gate, "portao_5_motivos": why, **detail}
    (args.out / "veredito.json").write_text(json.dumps(out, indent=2, sort_keys=True) + "\n",
                                            encoding="utf-8")
    lines = [f"modo: {chosen}", f"portão 5: {gate}"]
    for phase in verdict.PHASES:
        p = detail[phase]
        lines.append(f"{phase}: n {p['days']} dias, T {p['T']}, S {p['S']}, U {p['U']},"
                     f" U_axon {p['U_axon']}, taxa_busca {p['taxa_busca']},"
                     f" taxa_uso {p['taxa_uso']}, parada {p['stop']}")
    lines.append(f"uso: {detail['uso']}; R11 decide: {detail['r11']['decides']}")
    (args.out / "veredito.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m benchmarks.pilot")
    sub = parser.add_subparsers(dest="command", required=True)
    p_daily = sub.add_parser("daily")
    _common(p_daily)
    p_daily.add_argument("--day", type=int, required=True)
    p_daily.add_argument("--confirmed-miss", action="append", default=[],
                         help="a BRT date (YYYY-MM-DD) whose missing delivery is known")
    p_watch = sub.add_parser("watch")
    _common(p_watch)
    p_watch.add_argument("--now", help="for tests: the time of this run (ISO)")
    p_verdict = sub.add_parser("verdict")
    p_verdict.add_argument("--out", required=True, type=Path)
    p_verdict.add_argument("--answer-completar", choices=("sim", "nao"))
    p_verdict.add_argument("--answer-substituir", choices=("sim", "nao"))
    args = parser.parse_args(argv)
    if args.command == "daily":
        return daily(args)
    if args.command == "watch":
        return watch(args)
    return run_verdict(args)


if __name__ == "__main__":
    sys.exit(main())
