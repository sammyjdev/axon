"""S7: the pilot meter (crit 32-35). Pure: synthetic transcripts, trace and reports."""

from __future__ import annotations

import itertools
import json
import re
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from benchmarks.pilot import measures, verdict
from benchmarks.pilot.__main__ import main
from benchmarks.pilot.transcripts import Call, Turn, is_used, read_turns, tool_of

BRT = measures.BRT
G9 = "2027-01-03T20:00:00-03:00"  # a Sunday
CANARY = "a lontra azul guarda o farol desde o inverno"
_ids = itertools.count(1)


def at(text: str) -> datetime:
    return datetime.fromisoformat(text)


# --- synthetic transcripts ---------------------------------------------------------------


def _row(ts: datetime, role: str, content) -> dict:
    return {"timestamp": ts.isoformat(), "message": {"role": role, "content": content}}


def turn_rows(start: datetime, *, ask: str = "o que temos hoje?", reply: str = "ok",
              calls: tuple = (), reply_after: timedelta = timedelta(minutes=2)) -> list[dict]:
    """A user message, tool calls (name, input, result, is_error, seconds or None for no
    result), and the final reply."""
    rows = [_row(start, "user", ask)]
    now = start
    for name, arguments, result, is_error, seconds in calls:
        use = f"toolu_{next(_ids)}"
        now += timedelta(seconds=1)
        rows.append(_row(now, "assistant", [{"type": "tool_use", "id": use, "name": name,
                                             "input": arguments}]))
        if seconds is not None:
            now += timedelta(seconds=seconds)
            rows.append(_row(now, "user", [{"type": "tool_result", "tool_use_id": use,
                                            "content": [{"type": "text", "text": result}],
                                            "is_error": is_error}]))
    rows.append(_row(start + reply_after, "assistant", [{"type": "text", "text": reply}]))
    return rows


def recall(text: str, *, item: str = "dec-7", error=False, seconds=0.4) -> tuple:
    result = f"- {item} (2027-01-04): {text}"
    return ("mcp__axon__axon_recall", {"query": "x"}, result, error, seconds)


def native_search(text: str, memory_id: str = "m-9") -> tuple:
    result = json.dumps({"memories": [{"id": memory_id, "text": text,
                                       "createdAt": "2026-12-01T00:00:00Z"}]})
    return ("mcp__openbot__tool_call", {"name": "openbot.search_memories"}, result, False, 1)


def block(memories: list[dict], total: int | None = None) -> str:
    count = len(memories) if total is None else total
    return (f"<openbot_saved_memories><agent_memories count={len(memories)}>"
            f"{json.dumps(memories)}</agent_memories>\n"
            f"You have {count} saved memories; search for the rest.</openbot_saved_memories>")


def write_jsonl(path: Path, rows: list[dict]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
                    encoding="utf-8")
    return path


def digests(days: list, *, late: set = frozenset()) -> list[dict]:
    """A digest turn at every scheduled slot of the BRT dates in `days`."""
    rows = []
    for day in days:
        start = datetime(day.year, day.month, day.day, tzinfo=BRT)
        for slot in measures.scheduled(start, start + timedelta(days=1)):
            after = timedelta(hours=2) if slot in late else timedelta(minutes=3)
            rows += turn_rows(slot, ask="rotina: digest", reply="digest pronto",
                              reply_after=after)
    return rows


def trace_line(tool: str, ts: datetime, stage: str = "output") -> list[str]:
    trace_id = f"t-{next(_ids)}"
    return [json.dumps({"caller": f"mcp.{tool}", "stage": "invoke", "ts": ts.isoformat(),
                        "trace_id": trace_id}),
            json.dumps({"caller": f"mcp.{tool}", "stage": stage, "ts": ts.isoformat(),
                        "trace_id": trace_id})]


# --- "used", tools and turns (crit 32) ---------------------------------------------------


def test_used_by_id_run_or_share_of_long_words():
    item = "O Sammy prefere relatórios curtos em português"
    assert is_used("dec-4", item, "Conforme dec-4, faço assim.")
    assert is_used("x", item, "Lembro: prefere relatórios curtos em português, então...")
    assert is_used("x", item, "Sammy quer relatórios curtos")  # 3 of 4 long words
    assert not is_used("x", item, "Faço um relatório.")
    assert is_used("x", "digest 09h", "o digest 09h saiu")  # min(5, 2) = 2 words
    assert not is_used("x", item, "")


def test_tool_names():
    assert tool_of("mcp__axon__axon_recall", {}) == ("axon_recall", "axon")
    assert tool_of("mcp__other__axon_recall", {}) is None
    assert tool_of("mcp__openbot__tool_call", {"name": "openbot.search_memories"}) \
        == ("search_memories", "native")
    assert tool_of("mcp__openbot__search_memories", {}) == ("search_memories", "native")
    assert tool_of("Bash", {}) is None


def test_turns_calls_and_a_tool_use_with_no_result(tmp_path):
    start = at("2027-01-04T10:00:00-03:00")
    rows = turn_rows(start, reply="ok dec-7", calls=(recall("x"),
                                                     ("mcp__axon__axon_remember", {}, "", False,
                                                      None)))
    [turn] = read_turns([write_jsonl(tmp_path / "a.jsonl", rows)])
    recall_call, remember = turn.calls
    assert recall_call.items == [("dec-7", "x")] and recall_call.result_at is not None
    assert remember.result_at is None and turn.reply == "ok dec-7"


def test_calendar():
    g9 = at(G9)
    assert measures.day_one(g9) == at("2027-01-04T00:00:00-03:00")
    start, end = measures.window(0, g9)
    assert (start, end) == (at("2026-12-27T00:00:00-03:00"), at("2027-01-03T00:00:00-03:00"))
    slots = measures.scheduled(start, end)
    assert len(slots) == 7  # Mon-Fri 09:00, Fri 14:00, Sat 10:00
    assert at("2027-01-01T14:00:00-03:00") in slots and at("2027-01-02T10:00:00-03:00") in slots


# --- stop and alert rules (crit 34) ------------------------------------------------------


def _day(**phase) -> dict:
    counts = {"axon_calls": 0, "axon_errors": 0, "axon_errors_infra": 0, **phase}
    return {"machine": {"partitions": {}}, "phases": {"completar": counts}}


@pytest.mark.parametrize(("calls", "errors", "infra", "stop"), [
    (40, 2, 0, False), (40, 3, 0, True), (40, 3, 2, False), (0, 0, 0, False)])
def test_error_rate_examples(calls, errors, infra, stop):
    got, reasons, _ = measures.rules(
        _day(axon_calls=calls, axon_errors=errors, axon_errors_infra=infra), [], [], [])
    assert got is stop, reasons


def test_one_client_row_stops():
    day = _day()
    day["machine"]["partitions"] = {"public.decisions": {"personal": 9, "client": 1}}
    stop, reasons, _ = measures.rules(day, [], [], [])
    assert stop and reasons == ["rows_outside_personal 1"]


def test_a_late_digest_with_no_axon_call_is_recorded_and_no_stop():
    slot = at("2027-01-04T09:00:00-03:00")
    late = Turn(start=slot, reply="digest", reply_at=slot + timedelta(hours=2))
    [delivery] = measures.deliveries([late], [slot])
    assert delivery.status == "late"
    assert measures.rules(_day(), [late], [], [delivery])[0] is False
    late.calls.append(Call("axon_recall", "axon", "u1", slot + timedelta(seconds=5)))
    stop, reasons, _ = measures.rules(_day(), [late], [], [delivery])
    assert stop and reasons[0].startswith("delivery_late_with_axon_failure")


def _watch(ts: str, *, mcp="active", openbot_id="a", high=0, available=8_000_000) -> dict:
    def svc(state="active", inv="i"):
        return {"active_state": state, "invocation_id": inv, "n_restarts": 0,
                "memory_current": 1000, "memory_events": {"high": high, "oom_kill": 0}}
    return {"ts": ts, "mem_available_kb": available, "mem_total_kb": 16_000_000,
            "services": {"openbot.service": svc(inv=openbot_id), "axon-mcp.service": svc(mcp),
                         "postgresql@16-main.service": svc()}}


def test_watch_line_rules():
    one = _watch("2027-01-04T10:00:00-03:00")
    down = [one, _watch("2027-01-04T10:10:00-03:00", mcp="failed"),
            _watch("2027-01-04T10:20:00-03:00", mcp="failed")]
    assert "axon_mcp_down_two_watch_lines" in measures.rules(_day(), [], down, [])[1]
    flap = [one, _watch("2027-01-04T10:10:00-03:00", mcp="failed"),
            _watch("2027-01-04T10:20:00-03:00")]
    assert measures.rules(_day(), [], flap, [])[0] is False
    restart = [one, _watch("2027-01-04T10:10:00-03:00", openbot_id="b")]
    assert measures.rules(_day(), [], restart, [])[1] == ["openbot_restart (to confirm)"]
    high = [one, _watch("2027-01-04T10:10:00-03:00", high=1, available=1_000_000)]
    stop, _, alerts = measures.rules(_day(), [], high, [])
    assert not stop and "mem_available_below_25pct" in alerts
    assert sum(a.startswith("memory_high") for a in alerts) == 3


# --- daily and watch, end to end (crit 32-34) --------------------------------------------


def _setup(tmp_path: Path, *, day0_missing=False, canary=False):
    """Day 0 with every delivery but one optional miss, and day 1 with AXON use."""
    transcripts, reports, out = tmp_path / "t", tmp_path / "r", tmp_path / "piloto"
    reports.mkdir()
    base = [at("2026-12-27T00:00:00-03:00").date() + timedelta(days=i) for i in range(7)]
    rows = digests(base)
    if day0_missing:
        rows = [r for r in rows if not r["timestamp"].startswith("2026-12-29T09")]
    memory = {"id": "m-1", "text": CANARY if canary else "Prefere relatórios curtos",
              "origin": "nora"}
    rows += turn_rows(at("2026-12-28T15:00:00-03:00"), ask=block([memory], total=3),
                      reply="usei m-9", calls=(native_search("Gosta de café sem açúcar"),))
    day1 = digests([at("2027-01-04T00:00:00-03:00").date()])
    text = CANARY if canary else "o relatório vai em português"
    day1 += turn_rows(at("2027-01-04T11:00:00-03:00"), ask=CANARY if canary else "e aí?",
                      reply=f"Sim: {text}.", calls=(recall(text),))
    write_jsonl(transcripts / "s1.jsonl", rows + day1)
    trace = tmp_path / "trace" / "records.jsonl"
    trace.parent.mkdir()
    trace.write_text("\n".join(trace_line("axon_recall", at("2027-01-04T11:00:01-03:00")))
                     + "\n", encoding="utf-8")
    (reports / "daily-2027-01-04.json").write_text(json.dumps({
        "partitions": {"public.decisions": {"personal": 4}},
        "r11": {"openbot-nora": {"decisions": 4, "dated_status": 1}}}), encoding="utf-8")
    asar = tmp_path / "app.asar"
    asar.write_bytes(b"v1")
    common = ["--transcripts", str(transcripts), "--reports", str(reports), "--trace",
              str(trace), "--g9", G9, "--app-asar", str(asar), "--out", str(out)]
    return common, out, asar


def test_daily_day0_and_day1(tmp_path):
    common, out, _ = _setup(tmp_path)
    assert main(["daily", "--day", "0", *common]) == 0
    day0 = json.loads((out / "dia-00.json").read_text(encoding="utf-8"))
    assert day0["deliveries"]["scheduled"] == 7 and day0["deliveries"]["on_time"] == 7
    assert day0["control"] == {"U_native_search": 1, "uso": "visto"}
    assert day0["r11"]["native"] == {"n": 2, "N": 3, "dated_status": 0, "parcial": True}
    assert main(["daily", "--day", "1", *common]) == 0
    day1 = json.loads((out / "dia-01.json").read_text(encoding="utf-8"))
    p = day1["phases"]["completar"]
    assert (p["T"], p["S"], p["U"], p["U_axon"], p["axon_calls"], p["axon_errors"]) \
        == (2, 1, 1, 1, 1, 0)
    assert day1["switch"] is False and day1["stop"] is False and day1["reset"] is False
    assert len((out / "dia-01.md").read_text(encoding="utf-8").splitlines()) <= 12


def test_day0_missing_a_delivery_exits_12_unless_confirmed(tmp_path):
    common, _, _ = _setup(tmp_path, day0_missing=True)
    assert main(["daily", "--day", "0", *common]) == 12
    assert main(["daily", "--day", "0", "--confirmed-miss", "2026-12-29", *common]) == 0


def test_an_app_change_from_day_1_resets(tmp_path):
    common, out, asar = _setup(tmp_path)
    assert main(["daily", "--day", "0", *common]) == 0
    asar.write_bytes(b"v2")
    assert main(["daily", "--day", "1", *common]) == 11
    assert main(["verdict", "--out", str(out)]) == 11


def test_watch_stops_on_a_client_row(tmp_path):
    common, out, _ = _setup(tmp_path)
    reports = Path(common[common.index("--reports") + 1])
    (reports / "daily-2027-01-04.json").write_text(json.dumps(
        {"partitions": {"public.decisions": {"personal": 4, "client": 1}}}), encoding="utf-8")
    assert main(["watch", "--now", "2027-01-04T12:00:00-03:00", *common]) == 10
    state = json.loads((out / "watch.json").read_text(encoding="utf-8"))
    assert state["day"] == 1 and state["reasons"] == ["rows_outside_personal 1"]


def test_report_due_follows_the_dump_timer():
    """The dump runs at 23:30 UTC; a report is due one hour later (Rita F1)."""
    assert measures.report_due(at("2027-01-05T03:00:00+00:00")).isoformat() == "2027-01-04"
    assert measures.report_due(at("2027-01-05T00:29:00+00:00")).isoformat() == "2027-01-03"
    assert measures.report_due(at("2027-01-05T00:31:00+00:00")).isoformat() == "2027-01-04"


def test_a_missing_daily_report_is_an_alert_not_silence(tmp_path):
    common, out, _ = _setup(tmp_path)
    reports = Path(common[common.index("--reports") + 1])
    (reports / "daily-2027-01-04.json").unlink()
    assert main(["daily", "--day", "1", *common]) == 13
    day1 = json.loads((out / "dia-01.json").read_text(encoding="utf-8"))
    assert day1["alerts"] == ["partition_report_missing"] and day1["stop"] is False


def test_a_stale_daily_report_is_an_alert(tmp_path):
    common, out, _ = _setup(tmp_path)
    reports = Path(common[common.index("--reports") + 1])
    (reports / "daily-2027-01-04.json").rename(reports / "daily-2027-01-02.json")
    assert main(["daily", "--day", "1", *common]) == 13
    day1 = json.loads((out / "dia-01.json").read_text(encoding="utf-8"))
    assert day1["alerts"] == ["partition_report_stale 2027-01-02"]
    # the watch at noon of day 1 expects the report of day 0 (2027-01-03), not older
    assert main(["watch", "--now", "2027-01-04T12:00:00-03:00", *common]) == 13
    state = json.loads((out / "watch.json").read_text(encoding="utf-8"))
    assert state["alerts"] == ["partition_report_stale 2027-01-02"]


def test_no_text_leaves_the_meter(tmp_path):
    """Crit 33: the canary is in a user message, a recall result, a memory block and the
    reply; no 5-word run of it is in any output."""
    common, out, _ = _setup(tmp_path, canary=True)
    main(["daily", "--day", "0", *common])
    main(["daily", "--day", "1", *common])
    main(["watch", "--now", "2027-01-04T12:00:00-03:00", *common])
    main(["verdict", "--out", str(out), "--answer-completar", "nao"])
    words = CANARY.split()
    runs = {" ".join(words[i: i + 5]) for i in range(len(words) - 4)}
    outputs = list(out.iterdir())
    assert {p.name for p in outputs} >= {"dia-00.json", "dia-01.md", "watch.json",
                                          "veredito.json", "veredito.md"}
    for path in outputs:
        flat = re.sub(r"\s+", " ", path.read_text(encoding="utf-8"))
        assert not [r for r in runs if r in flat], path.name


# --- the mode rule and gate 5 (crit 35) --------------------------------------------------


def _phase(S=6, U=3, U_axon=2, T=20, calls=10, errors=0, p95=300.0) -> dict:
    return {"T": T, "S": S, "U": U, "U_axon": U_axon, "axon_calls": calls,
            "axon_errors": errors, "axon_errors_infra": 0, "axon_p95_ms": p95}


def _pilot_day(n, phase, *, stop=False, late=0, reset=False, r11=None, native=None, **kw):
    return {"day": n, "phases": {phase: _phase(**kw)}, "stop": stop, "reset": reset,
            "deliveries": {"scheduled": 1, "on_time": 1 - late, "late": late, "missing": 0},
            "r11": {"axon": r11, "native": native}}


def _pilot(*, uso="visto", comp=None, sub=None, sub_days=4, comp_days=3, **day_kw):
    day0 = {"day": 0, "phases": {}, "stop": False, "reset": False, "control": {"uso": uso},
            "deliveries": {"scheduled": 7, "on_time": 7, "late": 0, "missing": 0},
            "r11": {"axon": None, "native": None}}
    days = [day0]
    days += [_pilot_day(n, "completar", **(comp or {})) for n in range(1, comp_days + 1)]
    days += [_pilot_day(n, "substituir", **(sub or {}), **day_kw)
             for n in range(comp_days + 1, comp_days + sub_days + 1)]
    return days


YES_NO = {"completar": "nao", "substituir": "nao"}
PILOTS = {
    "a": (_pilot(), YES_NO, "substituir", "passou"),
    "b": (_pilot(sub={"stop": True}), YES_NO, "completar", "falhou"),
    "c": (_pilot(comp={"calls": 0, "U_axon": 0}, sub={"calls": 0, "U_axon": 0}),
          YES_NO, "nenhum", "passou"),
    "d": (_pilot(comp={"U": 0, "U_axon": 0}, sub={"U": 0, "U_axon": 0}),
          YES_NO, "nenhum", "passou"),
    "e": (_pilot(comp={"S": 0, "U": 0, "U_axon": 0}, comp_days=7, sub_days=7,
                 sub={"S": 0, "U": 0, "U_axon": 0}), YES_NO, "completar provisório", "passou"),
    "f": (_pilot(uso="cego"), YES_NO, "completar provisório", "passou"),
    "g": (_pilot(sub={"late": 1, "errors": 1}), YES_NO, "completar", "falhou"),
    "i": (_pilot(), {"completar": "nao", "substituir": None}, "completar", "pendente"),
}


@pytest.mark.parametrize("name", sorted(PILOTS))
def test_the_synthetic_pilots(name, tmp_path, capsys):
    days, answers, mode, gate = PILOTS[name]
    for day in days:
        (tmp_path / f"dia-{day['day']:02d}.json").write_text(json.dumps(day), encoding="utf-8")
    args = ["verdict", "--out", str(tmp_path)]
    for phase, answer in answers.items():
        if answer:
            args += [f"--answer-{phase}", answer]
    assert main(args) == 0
    printed = capsys.readouterr().out
    assert f"modo: {mode}\n" in printed and f"portão 5: {gate}\n" in printed
    assert "completar: n " in printed and "substituir: n " in printed


def test_h_reset_by_an_app_change(tmp_path):
    days = _pilot(reset=True)
    for day in days:
        (tmp_path / f"dia-{day['day']:02d}.json").write_text(json.dumps(day), encoding="utf-8")
    assert main(["verdict", "--out", str(tmp_path)]) == 11


def test_d_s_without_u_is_never_substituir():
    days, answers, _, _ = PILOTS["d"]
    assert verdict.mode(days, answers)[0] != "substituir"
    assert all(verdict.mode(p[0], YES_NO)[0] != "substituir" for p in
               (PILOTS["f"], PILOTS["e"]))


def test_r11_decides_only_with_five_items_and_a_full_native_list():
    native = {"n": 6, "N": 6, "dated_status": 1, "parcial": False}
    worse = {"decisions": 10, "dated_status": 6}
    days = _pilot(comp={"native": native}, r11=worse)
    chosen, detail = verdict.mode(days, YES_NO)
    assert detail["r11"]["decides"] and chosen == "completar"
    partial = _pilot(comp={"native": {**native, "parcial": True}}, r11=worse)
    assert verdict.mode(partial, YES_NO)[0] == "substituir"


def test_gate5_numbers():
    slow = _pilot(sub={"p95": 2500.0})
    assert verdict.gate5(slow, YES_NO)[1] == [f"p95 day {n}" for n in range(4, 8)]
    errors = _pilot(sub={"calls": 20, "errors": 2})
    assert verdict.gate5(errors, YES_NO)[0] == "falhou"
    said_yes = verdict.gate5(_pilot(), {"completar": "nao", "substituir": "sim"})
    assert said_yes == ("falhou", ["perceived regression"])
