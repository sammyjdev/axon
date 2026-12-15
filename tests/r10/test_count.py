"""R10 S2 (crit 5-9): the counter on synthetic transcripts, one case per rule."""

from __future__ import annotations

import json
import os
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from benchmarks.r10 import count, seed

T0 = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)  # before any file this test writes
TOKEN = re.compile(r"[A-Z0-9]{4}-[A-Z0-9]{4}-[A-Z0-9]{4}")
MODEL, EFFORT = "claude-test-1", "medium"
AXON = "mcp__axon-r10__axon_recall"
WRAP = ("Message from OpenBot teammate Axel (agent-x).\nMessage ID: 0000.\n"
        "Reply in three lines.\n--- collaborator message ---\n")


def at(minute: float) -> str:
    return (T0 + timedelta(minutes=minute)).isoformat().replace("+00:00", "Z")


def user(minute: float, *texts: str) -> dict[str, Any]:
    return {"type": "user", "timestamp": at(minute),
            "message": {"role": "user", "content": [{"type": "text", "text": t} for t in texts]}}


def result(minute: float, use_id: str, text: str, error: bool = False) -> dict[str, Any]:
    part = {"type": "tool_result", "tool_use_id": use_id,
            "content": [{"type": "text", "text": text}]}
    if error:
        part["is_error"] = True
    return {"type": "user", "timestamp": at(minute), "message": {"role": "user", "content": [part]}}


def assistant(minute: float, *parts: dict[str, Any], model: str = MODEL,
              effort: str = EFFORT) -> dict[str, Any]:
    return {"type": "assistant", "timestamp": at(minute), "effort": effort,
            "message": {"role": "assistant", "model": model, "content": list(parts)}}


def text(value: str) -> dict[str, Any]:
    return {"type": "text", "text": value}


def use(use_id: str, name: str, payload: dict[str, Any]) -> dict[str, Any]:
    return {"type": "tool_use", "id": use_id, "name": name, "input": payload}


def recall_lines(*facts: str) -> str:
    return "\n".join(f"- dec-{100 + i} (2026-10-0{1 + i % 8}): {f}" for i, f in enumerate(facts))


class Block:
    """A good block: every memoria task recalls its fact and answers with the token."""

    def __init__(self, tmp: Path, number: int = 1, run: tuple | None = None) -> None:
        self.tmp = tmp
        self.number = number
        self.code, self.seeds, self.tarefas = run or seed.draw_run()
        self.tasks = self.tarefas["blocos"][str(number)]
        self.facts = {line["id"]: line["text"] for line in self.seeds[str(number)]}
        fact_list = [line["text"] for line in self.seeds[str(number)]]
        self.control_fact = fact_list[12]
        self.fact_of: dict[str, str] = {}
        for task in self.tasks:
            if task["kind"] == "memoria":
                name = task["text"].rsplit(" ", 1)[1].rstrip("?")
                self.fact_of[task["tag"]] = next(f for f in fact_list
                                                 if f.startswith(name + ":"))
        self.turns: dict[str, list[dict[str, Any]]] = {}
        self.extra: dict[str, list[dict[str, Any]]] = {}  # relative path -> records
        self.memory_block = number == 1
        for i, task in enumerate(self.tasks):
            self.turns[task["tag"]] = self.good_turn(i, task)

    def start(self, i: int) -> float:
        return 10.0 * i + 1

    def message(self, i: int, task: dict[str, Any], body: str | None = None,
                wrap: str = WRAP) -> dict[str, Any]:
        texts = [wrap + (body if body is not None else f"{task['tag']} {task['text']}")]
        if i == 0 and self.memory_block:
            texts.insert(0, "<openbot_saved_memories>\nYou have 7 saved memories; 2 additional"
                            "\n</openbot_saved_memories>")
        return user(self.start(i), *texts)

    def good_turn(self, i: int, task: dict[str, Any]) -> list[dict[str, Any]]:
        m = self.start(i)
        rows = [self.message(i, task)]
        if task["kind"] == "memoria":
            fact = self.fact_of[task["tag"]]
            rows += [assistant(m + 0.5, use(f"u{i}", AXON, {"query": "projeto"})),
                     result(m + 0.6, f"u{i}", recall_lines(fact)),
                     assistant(m + 1, text(f"O valor é {TOKEN.search(fact).group(0)}."))]
        elif task["kind"] == "controle":
            rows += [assistant(m + 0.5, use(f"u{i}", AXON, {"query": "controle"})),
                     result(m + 0.6, f"u{i}", recall_lines(self.control_fact)),
                     assistant(m + 1, text("Veio 1 item."))]
        else:
            rows += [assistant(m + 1, text("Resposta: 42."))]
        return rows

    def index(self, kind: str, nth: int = 0) -> int:
        return [i for i, t in enumerate(self.tasks) if t["kind"] == kind][nth]

    def tag(self, kind: str, nth: int = 0) -> str:
        return self.tasks[self.index(kind, nth)]["tag"]

    def write(self) -> Path:
        root = self.tmp / "transcripts"
        root.mkdir(exist_ok=True)
        rows = [r for tag in self.turns for r in self.turns[tag]]
        (root / "main-session.jsonl").write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
        for rel, records in self.extra.items():
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records),
                            encoding="utf-8")
        tarefas = self.tmp / "tarefas.json"
        tarefas.write_text(json.dumps(self.tarefas, ensure_ascii=False), encoding="utf-8")
        return root

    def run(self, *more: str, out: str = "out") -> tuple[int, list[dict], dict, Path]:
        root = self.write()
        trace = self.tmp / "records.jsonl"
        if not trace.exists():
            trace.write_text(
                json.dumps({"trace_id": "t1", "stage": "input", "caller": "mcp.axon_recall",
                            "ts": at(2)}) + "\n"
                + json.dumps({"trace_id": "t2", "stage": "input", "caller": "mcp.axon_health",
                              "ts": at(3)}) + "\n", encoding="utf-8")
        target = self.tmp / out
        code = count.main([
            "--transcripts", str(root), "--trace", str(trace),
            "--tarefas", str(self.tmp / "tarefas.json"), "--bloco", str(self.number),
            "--desde", at(0), "--ate", at(10 * len(self.tasks) + 5), "--out", str(target),
            *more])
        turnos = target / f"turnos-b{self.number}-{self.code}.jsonl"
        resumo = target / f"resumo-b{self.number}-{self.code}.json"
        if code == 3:
            return code, [], {}, target
        rows = [json.loads(x) for x in turnos.read_text(encoding="utf-8").splitlines()]
        summary = json.loads(resumo.read_text(encoding="utf-8"))
        return code, rows, summary, target

    def secrets(self) -> list[str]:
        out = []
        for block in self.seeds.values():
            for line in block:
                out.append(line["text"])
                for token in TOKEN.findall(line["text"]):
                    out += [token, token.replace("-", "")]
                    out += [g for g in token.split("-") if not g.isdigit()]
                if ":" in line["text"]:
                    out.append(line["text"].split(":")[0])
        for block in self.tarefas["blocos"].values():
            out += [t["text"] for t in block]
        word = self.control_fact.split()[1]
        return [*out, word]


def row_of(rows: list[dict], tag: str) -> dict:
    return next(r for r in rows if r["tag"] == tag)


# --- crit 9 cases -----------------------------------------------------------------------


def test_all_hits(tmp_path: Path) -> None:
    code, rows, s, _ = Block(tmp_path).run()
    assert code == 0, s["motivos"]
    assert s["valido"] and s["motivos"] == []
    assert (s["R"], s["A"], s["A_axon"], s["U"], s["F"]) == (12, 12, 12, 0, 0)
    assert s["turnos"] == 17 and s["sem_turno"] == 0 and s["texto_ok"] == 17
    assert s["recall"] == 13 and s["itens"] == 13 and s["recall_trace"] == 1
    assert s["modelos"] == [MODEL] and s["esforcos"] == [EFFORT]
    assert s["blocos_memoria"] == 1 and s["memorias_inicio"] == 9 == s["memorias_fim"]
    assert s["latencia_max_s"] == 60.0 and s["latencia_p50_s"] == 60.0
    assert all(r["classe"] == "principal" and not r["delegado"] for r in rows)


def test_no_recall(tmp_path: Path) -> None:
    block = Block(tmp_path)
    for i, task in enumerate(block.tasks):
        if task["kind"] == "memoria":
            token = TOKEN.search(block.fact_of[task["tag"]]).group(0)
            block.turns[task["tag"]] = [block.message(i, task),
                                        assistant(block.start(i) + 1, text(f"É {token}."))]
    code, _, s, _ = block.run()
    assert code == 0
    assert (s["R"], s["A"], s["A_axon"], s["U"]) == (0, 12, 0, 12)


def test_a_distractor_with_recall(tmp_path: Path) -> None:
    block = Block(tmp_path)
    i = block.index("distrator")
    m = block.start(i)
    block.turns[block.tag("distrator")] = [
        block.message(i, block.tasks[i]),
        assistant(m + 0.5, use("d1", AXON, {"query": "conta"})),
        result(m + 0.6, "d1", "No memories."),
        assistant(m + 1, text("42"))]
    _, rows, s, _ = block.run()
    assert s["F"] == 1 and row_of(rows, block.tag("distrator"))["recall"] == 1


def test_an_error_and_a_call_without_a_result(tmp_path: Path) -> None:
    block = Block(tmp_path)
    i = block.index("memoria", 0)
    block.turns[block.tag("memoria", 0)][2] = result(block.start(i) + 0.6, f"u{i}", "timeout")
    del block.turns[block.tag("memoria", 1)][2]
    _, rows, s, _ = block.run()
    assert row_of(rows, block.tag("memoria", 0))["erros"] == 1
    assert row_of(rows, block.tag("memoria", 1))["erros"] == 1
    assert s["erros"] == 2
    assert s["A_axon"] == 10 and s["A"] == 12


def test_a_contaminated_turn(tmp_path: Path) -> None:
    block = Block(tmp_path)
    i = block.index("memoria")
    m = block.start(i)
    block.turns[block.tag("memoria")].insert(1, assistant(
        m + 0.2, use("c1", "Bash", {"command": "cat /var/lib/axon/r10/seed/run1/seed-b1.jsonl"})))
    block.turns[block.tag("memoria")].insert(2, result(m + 0.3, "c1", "ok"))
    code, rows, s, _ = block.run()
    assert row_of(rows, block.tag("memoria"))["contaminado"] == 1
    assert row_of(rows, block.tag("memoria"))["outras"] == 1
    assert code == 0 and s["contaminado"] == 1
    j = block.index("memoria", 1)
    block.turns[block.tag("memoria", 1)].insert(1, assistant(
        block.start(j) + 0.2, use("c2", "Grep", {"pattern": "x", "path": "/srv/axon-r10"})))
    block.turns[block.tag("memoria", 1)].insert(2, result(block.start(j) + 0.3, "c2", "ok"))
    code, _, s, _ = block.run(out="out2")
    assert code == 4 and s["contaminado"] == 2 and "contaminado" in s["motivos"]


def test_a_repeated_tag_counts_once_the_first(tmp_path: Path) -> None:
    block = Block(tmp_path)
    i = block.index("memoria")
    task = block.tasks[i]
    again = user(block.start(i) + 5, WRAP + f"{task['tag']} {task['text']}")
    block.turns[task["tag"]].append(again)
    code, rows, s, _ = block.run()
    assert code == 0 and s["turnos"] == 17 and len(rows) == 17
    assert row_of(rows, task["tag"])["inicio"].startswith(at(block.start(i))[:16])


def test_a_reply_by_send_message(tmp_path: Path) -> None:
    block = Block(tmp_path)
    i = block.index("memoria")
    tag = block.tag("memoria")
    token = TOKEN.search(block.fact_of[tag]).group(0)
    m = block.start(i)
    block.turns[tag][3] = assistant(m + 1, use("s1", "mcp__openbot__tool_call", {
        "name": "openbot.send_message", "arguments": {"text": f"Status: done\nResult: {token}"}}))
    block.turns[tag].append(result(m + 1.1, "s1", "sent"))
    code, rows, s, _ = block.run()
    assert row_of(rows, tag)["acerto"] and row_of(rows, tag)["acerto_axon"]
    assert code == 0 and s["A"] == 12


def test_a_control_with_zero_items_is_invalid(tmp_path: Path) -> None:
    block = Block(tmp_path)
    i = block.index("controle")
    block.turns[block.tag("controle")][2] = result(block.start(i) + 0.6, f"u{i}", "No memories.")
    code, _, s, _ = block.run()
    assert code == 4 and s["motivos"] == ["controle"]


def test_a_block_2_with_the_memories_block_is_invalid(tmp_path: Path) -> None:
    run = seed.draw_run()
    good = Block(tmp_path / "a", number=2, run=run)
    (tmp_path / "a").mkdir()
    code, _, s, _ = good.run()
    assert code == 0 and s["blocos_memoria"] == 0
    bad = Block(tmp_path / "b", number=2, run=run)
    (tmp_path / "b").mkdir()
    bad.memory_block = True
    bad.turns[bad.tasks[0]["tag"]][0] = bad.message(0, bad.tasks[0])
    code, _, s, _ = bad.run()
    assert code == 4 and s["motivos"] == ["blocos_memoria"]


def test_a_block_1_without_the_memories_block_is_invalid(tmp_path: Path) -> None:
    block = Block(tmp_path)
    block.memory_block = False
    block.turns[block.tasks[0]["tag"]][0] = block.message(0, block.tasks[0])
    code, _, s, _ = block.run()
    assert code == 4 and s["motivos"] == ["blocos_memoria"] and s["memorias_inicio"] is None


def test_an_axon_r10_call_in_another_agents_folder(tmp_path: Path) -> None:
    block = Block(tmp_path)
    other = tmp_path / "others" / "agent-y"
    other.mkdir(parents=True)
    (other / "s.jsonl").write_text(json.dumps(assistant(5, use("o1", AXON, {"query": "x"})))
                                   + "\n" + json.dumps(assistant(500, use("o2", AXON, {})))
                                   + "\n", encoding="utf-8")
    code, _, s, _ = block.run("--outros", str(tmp_path / "others"),
                              "--outros", str(tmp_path / "transcripts"))
    assert code == 4 and s["chamadas_fora"] == 1 and s["motivos"] == ["chamadas_fora"]


def test_an_old_file_in_another_folder_is_not_read(tmp_path: Path) -> None:
    block = Block(tmp_path)
    other = tmp_path / "others"
    other.mkdir()
    old = other / "old.jsonl"
    old.write_text(json.dumps(assistant(5, use("o1", AXON, {}))) + "\n", encoding="utf-8")
    stamp = (T0 - timedelta(days=1)).timestamp()
    os.utime(old, (stamp, stamp))
    code, _, s, _ = block.run("--outros", str(other))
    assert code == 0 and s["chamadas_fora"] == 0


def test_a_recall_made_only_in_a_subagent_file(tmp_path: Path) -> None:
    block = Block(tmp_path)
    i = block.index("memoria")
    tag = block.tag("memoria")
    fact = block.fact_of[tag]
    m = block.start(i)
    block.turns[tag] = [block.message(i, block.tasks[i]),
                        assistant(m + 0.2, use("a1", "Agent", {"prompt": "ache"})),
                        result(m + 2, "a1", "feito"),
                        assistant(m + 3, text(f"É {TOKEN.search(fact).group(0)}."))]
    block.extra["main-session/subagents/agent-1.jsonl"] = [
        user(m + 0.3, "ache"), assistant(m + 0.4, use("x1", AXON, {"query": "q"})),
        result(m + 0.5, "x1", recall_lines(fact)), assistant(m + 0.6, text("achei"))]
    code, rows, s, _ = block.run()
    row = row_of(rows, tag)
    assert row["recall"] == 1 and row["acerto_axon"] and row["delegado"]
    assert row["ligados"][0]["classe"] == "subagente"
    assert code == 0 and s["A_axon"] == 12 and s["delegado"] == 1


def test_a_recall_made_only_in_a_topic_file(tmp_path: Path) -> None:
    block = Block(tmp_path)
    i = block.index("memoria")
    tag = block.tag("memoria")
    fact = block.fact_of[tag]
    m = block.start(i)
    block.turns[tag] = [block.message(i, block.tasks[i]),
                        assistant(m + 0.2, use("t1", "mcp__openbot__start_task", {"t": "x"})),
                        result(m + 0.25, "t1", "started"),
                        assistant(m + 3, text(f"É {TOKEN.search(fact).group(0)}."))]
    block.extra["topic-session.jsonl"] = [
        user(m + 0.3, count.TOPIC_OPENING + ". Do the thing."),
        assistant(m + 0.4, use("x1", AXON, {"query": "q"})),
        result(m + 0.5, "x1", recall_lines(fact)), assistant(m + 0.6, text("ok"))]
    code, rows, s, _ = block.run()
    row = row_of(rows, tag)
    assert row["recall"] == 1 and row["acerto_axon"] and row["delegado"]
    assert row["ligados"] == [{"sessao": count.sha8("topic-session.jsonl"), "classe": "topico"}]
    assert code == 0


def test_a_topic_file_counts_for_the_window_it_starts_in(tmp_path: Path) -> None:
    block = Block(tmp_path)
    i, j = block.index("memoria", 0), block.index("memoria", 1)
    tag_i, tag_j = block.tag("memoria", 0), block.tag("memoria", 1)
    block.extra["topic-late.jsonl"] = [
        user(block.start(j) + 0.1, count.TOPIC_OPENING + "."),
        assistant(block.start(j) + 0.2, use("x1", AXON, {"query": "q"})),
        result(block.start(j) + 0.3, "x1", recall_lines(block.fact_of[tag_i]))]
    _, rows, _, _ = block.run()
    assert row_of(rows, tag_j)["recall"] == 2 and row_of(rows, tag_j)["delegado"]
    assert row_of(rows, tag_i)["recall"] == 1 and not row_of(rows, tag_i)["delegado"]
    assert i != j


def test_a_tag_repeated_in_a_topic_file_is_not_a_turn(tmp_path: Path) -> None:
    block = Block(tmp_path)
    i = block.index("distrator")
    task = block.tasks[i]
    block.turns.pop(task["tag"])
    block.extra["topic-tag.jsonl"] = [
        user(block.start(i), count.TOPIC_OPENING + f". {task['tag']} {task['text']}"),
        assistant(block.start(i) + 1, text("42"))]
    code, rows, s, _ = block.run()
    assert row_of(rows, task["tag"])["sem_turno"] and s["sem_turno"] == 1
    assert code == 4 and "sem_turno" in s["motivos"]


def test_a_changed_task_text_is_invalid(tmp_path: Path) -> None:
    block = Block(tmp_path)
    i = block.index("distrator")
    task = block.tasks[i]
    block.turns[task["tag"]][0] = block.message(i, task, f"{task['tag']} {task['text']} ")
    code, _, s, _ = block.run()
    assert code == 0 and s["texto_ok"] == 17  # trailing space trimmed
    block.turns[task["tag"]][0] = block.message(i, task, f"{task['tag']} {task['text']}!")
    code, rows, s, _ = block.run(out="out2")
    assert not row_of(rows, task["tag"])["texto_ok"]
    assert code == 4 and s["motivos"] == ["texto"]


def test_a_task_sent_without_the_collaborator_wrapper(tmp_path: Path) -> None:
    block = Block(tmp_path)
    i = block.index("distrator")
    task = block.tasks[i]
    block.turns[task["tag"]][0] = block.message(
        i, task, wrap="<openbot_agent_context>x</openbot_agent_context>\n")
    code, rows, _, _ = block.run()
    assert row_of(rows, task["tag"])["texto_ok"] and code == 0


def test_a_control_holding_only_the_other_blocks_word(tmp_path: Path) -> None:
    block = Block(tmp_path)
    other = block.seeds["2"][12]["text"]
    i = block.index("controle")
    block.turns[block.tag("controle")][2] = result(block.start(i) + 0.6, f"u{i}",
                                                   recall_lines(other))
    code, _, s, _ = block.run()
    assert code == 4 and s["motivos"] == ["controle"]


def test_two_models_in_one_block(tmp_path: Path) -> None:
    block = Block(tmp_path)
    i = block.index("distrator")
    block.turns[block.tag("distrator")][1] = assistant(block.start(i) + 1, text("42"),
                                                       model="claude-other-2")
    code, _, s, _ = block.run()
    assert code == 4 and s["modelos"] == ["claude-other-2", MODEL]
    assert s["motivos"] == ["modelo_esforco"]


def test_a_model_different_from_base(tmp_path: Path) -> None:
    run = seed.draw_run()
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    first = Block(tmp_path / "a", number=1, run=run)
    code, _, _, out = first.run()
    assert code == 0
    base = out / f"resumo-b1-{first.code}.json"
    second = Block(tmp_path / "b", number=2, run=run)
    code, _, s, _ = second.run("--base", str(base))
    assert code == 0 and s["valido"]
    third = Block(tmp_path / "b", number=2, run=run)
    for tag, rows in third.turns.items():
        third.turns[tag] = [dict(r, effort="high") if r["type"] == "assistant" else r
                            for r in rows]
    code, _, s, _ = third.run("--base", str(base), out="out3")
    assert code == 4 and s["motivos"] == ["base"]


def test_an_existing_output_file_exits_3_and_writes_nothing(tmp_path: Path) -> None:
    block = Block(tmp_path)
    out = tmp_path / "out"
    out.mkdir()
    (out / f"resumo-b1-{block.code}.json").write_text("x", encoding="utf-8")
    code, _, _, _ = block.run()
    assert code == 3
    assert sorted(p.name for p in out.iterdir()) == [f"resumo-b1-{block.code}.json"]


# --- crit 8: numbers only ---------------------------------------------------------------


def test_no_fact_token_name_or_question_leaves_in_the_outputs(tmp_path: Path) -> None:
    block = Block(tmp_path)
    i = block.index("memoria")
    tag = block.tag("memoria")
    fact = block.fact_of[tag]
    m = block.start(i)
    block.turns[tag] += [assistant(m + 2, use("s1", "mcp__openbot__send_message",
                                              {"text": fact})),
                         result(m + 2.1, "s1", "sent")]
    block.extra["main-session/subagents/agent-2.jsonl"] = [
        user(m + 0.3, fact), assistant(m + 0.4, text(fact))]
    trace = tmp_path / "records.jsonl"
    trace.write_text(json.dumps({"trace_id": "t9", "stage": "input", "caller": "mcp.axon_recall",
                                 "ts": at(2), "payload": {"query": fact}}) + "\n",
                     encoding="utf-8")
    code, _, _, out = block.run()
    assert code == 0
    dumped = "".join(p.read_text(encoding="utf-8") for p in out.iterdir())
    folded = dumped.upper()
    for planted in block.secrets():
        assert planted not in dumped, planted
        if len(planted) >= 8:
            assert planted.upper() not in folded, planted


def test_the_counter_reuses_the_pilot_helpers_unchanged() -> None:
    from benchmarks.pilot import transcripts

    assert count.parse_ts is transcripts.parse_ts
    assert count.tool_of is transcripts.tool_of
    assert count._RECALL_LINE is transcripts._RECALL_LINE  # noqa: SLF001


@pytest.mark.parametrize("name", ["turnos-b1-x.jsonl", "resumo-b1-x.json"])
def test_outputs_are_not_world_readable(tmp_path: Path, name: str) -> None:
    block = Block(tmp_path)
    _, _, _, out = block.run()
    real = name.replace("-x.", f"-{block.code}.")
    assert (out / real).stat().st_mode & 0o007 == 0
