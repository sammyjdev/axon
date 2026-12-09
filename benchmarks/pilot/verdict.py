"""The mode rule (R10) and gate 5 of the pilot, applied to its day files (Fase 4, crit 35).
Written before the start, in the plan's Piloto section; applied here by code only."""

from __future__ import annotations

import math
from typing import Any

PHASES = ("completar", "substituir")
MIN_S = 5
MARGIN = 0.10
P95_MS = 2000
ERROR_RATE = 0.05


def _sum(days: list[dict[str, Any]], phase: str, key: str) -> int:
    return sum(d["phases"].get(phase, {}).get(key, 0) or 0 for d in days)


def phase_numbers(days: list[dict[str, Any]], phase: str) -> dict[str, Any]:
    mine = [d for d in days if phase in d["phases"]]
    numbers = {key: _sum(mine, phase, key) for key in ("T", "S", "U", "U_axon", "axon_calls",
                                                       "axon_errors")}
    numbers["days"] = len(mine)
    numbers["stop"] = any(d.get("stop") for d in mine)
    numbers["deliveries_late_or_missing"] = sum(
        d["deliveries"]["late"] + d["deliveries"]["missing"] for d in mine)
    numbers["taxa_busca"] = round(numbers["S"] / numbers["T"], 4) if numbers["T"] else None
    numbers["taxa_uso"] = round(numbers["U"] / numbers["S"], 4) if numbers["S"] else None
    return numbers


def _r11_fraction(counts: dict[str, Any] | None) -> tuple[float, int] | None:
    """The project `openbot-nora` of the daily report: imported items and Nora's own."""
    if not counts or not counts.get("decisions"):
        return None
    return counts["dated_status"] / counts["decisions"], counts["decisions"]


def r11_check(days: list[dict[str, Any]]) -> dict[str, Any]:
    """AXON (the agent's own items, end of substituir) against the native memories (end of
    completar). It decides only with 5+ items on each side and the native list complete."""
    sub = [d for d in days if "substituir" in d["phases"]]
    comp = [d for d in days if "completar" in d["phases"] and d["day"] >= 1]
    axon = _r11_fraction(sub[-1]["r11"].get("axon") if sub else None)
    native = comp[-1]["r11"].get("native") if comp else None
    decides = bool(axon and native and axon[1] >= MIN_S and native["n"] >= MIN_S
                   and not native["parcial"])
    out = {"decides": decides, "axon": round(axon[0], 4) if axon else None,
           "axon_n": axon[1] if axon else 0, "native_n": native["n"] if native else 0,
           "native": (round(native["dated_status"] / native["n"], 4)
                      if native and native["n"] else None)}
    out["ok"] = (not decides) or out["axon"] <= out["native"] + MARGIN
    return out


def mode(days: list[dict[str, Any]], answers: dict[str, str | None]) -> tuple[str, dict]:
    pilot = [d for d in days if d["day"] >= 1]
    day0 = next((d for d in days if d["day"] == 0), None)
    blind = not day0 or day0.get("control", {}).get("uso") == "cego"
    comp, sub = phase_numbers(pilot, "completar"), phase_numbers(pilot, "substituir")
    r11 = r11_check(pilot)
    sub_days = [d for d in pilot if "substituir" in d["phases"]]
    on_time = all(d["deliveries"]["late"] + d["deliveries"]["missing"] == 0 for d in sub_days)
    detail = {"completar": comp, "substituir": sub, "uso": "cego" if blind else "visto",
              "r11": r11}
    if (not blind and comp["S"] >= MIN_S and sub["S"] >= MIN_S and sub["days"]
            and not sub["stop"] and on_time and sub["U_axon"] >= 2
            and sub["taxa_busca"] is not None and comp["taxa_busca"] is not None
            and sub["taxa_busca"] >= comp["taxa_busca"] - MARGIN
            and sub["taxa_uso"] is not None and comp["taxa_uso"] is not None
            and sub["taxa_uso"] >= comp["taxa_uso"] - MARGIN
            and r11["ok"] and answers.get("substituir") == "nao"):
        return "substituir", detail
    if not comp["stop"] and not blind and comp["S"] >= MIN_S and comp["U_axon"] >= 1:
        return "completar", detail
    if not comp["stop"] and comp["axon_calls"] >= 1 and (blind or comp["S"] < MIN_S):
        return "completar provisório", detail
    return "nenhum", detail


def gate5(days: list[dict[str, Any]], answers: dict[str, str | None]) -> tuple[str, list[str]]:
    pilot = [d for d in days if d["day"] >= 1]
    day0 = next((d for d in days if d["day"] == 0), None)
    failed = []
    if any(d.get("stop") for d in pilot):
        failed.append("stop")
    baseline = (day0["deliveries"]["late"] + day0["deliveries"]["missing"]) if day0 else 0
    allowed = math.ceil(baseline * len(pilot) / 7)
    lost = sum(d["deliveries"]["late"] + d["deliveries"]["missing"] for d in pilot)
    if lost > allowed:
        failed.append(f"deliveries {lost} > {allowed}")
    for d in pilot:
        calls = sum(p.get("axon_calls", 0) for p in d["phases"].values())
        errors = sum(p.get("axon_errors", 0) for p in d["phases"].values())
        if calls and errors / calls > ERROR_RATE:
            failed.append(f"errors day {d['day']}")
        p95 = [p.get("axon_p95_ms") for p in d["phases"].values() if p.get("axon_p95_ms")]
        if p95 and max(p95) > P95_MS:
            failed.append(f"p95 day {d['day']}")
    phases = [p for p in PHASES if any(p in d["phases"] for d in pilot)]
    if any(answers.get(p) == "sim" for p in phases):
        failed.append("perceived regression")
    if failed:
        return "falhou", failed
    if any(answers.get(p) != "nao" for p in phases):
        return "pendente", ["no answer"]
    return "passou", []
