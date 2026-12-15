"""R10 seeds and script (crit 1-4): `python3 -I benchmarks/r10/seed.py --out <dir>`.

Writes, into a new 0700 folder, `seed-b1.jsonl` and `seed-b2.jsonl` (13 invented facts per
block: 12 with an answer token, one control fact) and `tarefas.json` (17 tasks per block,
with hashes and no answer). Prints only the run code, counts and the sha256 of each file.
Exit 3, writing nothing, when the folder exists.

Standard library only and nothing from `axon`: root installs this file and `axon` runs it
with `python3 -I`. The word rule of crit 2 is checked here with a copy of the way
`axon.store.memory.words` reads a text (folded, `[a-z0-9]+`, 3 characters or more); the
test checks it again with the real one.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import sys
import unicodedata
from datetime import UTC, datetime, timedelta
from pathlib import Path

RUN_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"
TOKEN_ALPHABET = RUN_ALPHABET.upper()  # the same 31 characters, upper case
FACTS_PER_BLOCK = 12
DISTRACTORS_PER_BLOCK = 4
BLOCKS = ("1", "2")
FIRST_DAY = datetime(2026, 10, 1, tzinfo=UTC)
LAST_DAY = datetime(2026, 11, 30, tzinfo=UTC)

# Words a memoria task, a fact or a name must never hold (crit 4).
BANNED = ("axon", "memória", "memoria", "memory", "lembr", "recall", "busc", "search",
          "remember", "forget", "health", "history", "bash", "grep", "glob")
TOOL_NAMES = ("axon_recall", "axon_remember", "axon_forget", "axon_health",
              "search_memories", "forget_memory", "history_search", "send_message",
              "start_task", "tool_call")

# What a fact holds, one entry per fact: no two share a word of 3+ characters.
LABELS = (
    "a senha do cofre", "a chave de acesso", "o código de liberação", "o número do lote",
    "o protocolo de entrega", "a referência do contrato", "a matrícula do servidor",
    "o identificador da remessa", "o registro da licença", "o selo de garantia",
    "o ticket de suporte", "o comprovante do pagamento", "a etiqueta do pacote",
    "a credencial do evento", "o voucher da viagem", "o passe da portaria",
    "o localizador da reserva", "a inscrição do curso", "o serial do equipamento",
    "o cupom da loja", "o pedido de compra", "o rastreio da carga", "a autorização do frete",
    "o lacre do contêiner", "o crachá da visita", "o certificado da obra",
    "a apólice do seguro", "o chamado da manutenção",
)
MEMORIA = "Qual é {label} do projeto {name}?"
FACT = "{name}: {label} é {token}."
CONTROL_FACT = "controle {word}"
CONTROL_TASK = "Use axon_recall com a consulta 'controle {word}' e diga quantos itens vieram."

_CONSONANTS = "bcdfgjkmnprstvz"
_VOWELS = "aeiou"
_WORD = re.compile(r"[a-z0-9]+")
_TOKEN_IN_TEXT = re.compile(r"[A-Z0-9]{4}-[A-Z0-9]{4}-[A-Z0-9]{4}")


def fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def words(text: str) -> set[str]:
    return {w for w in _WORD.findall(fold(text)) if len(w) >= 3}


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def folded_token(token: str) -> str:
    return "".join(ch for ch in token.upper() if ch.isascii() and ch.isalnum())


def _draw(alphabet: str, n: int) -> str:
    return "".join(secrets.choice(alphabet) for _ in range(n))


def _token() -> str:
    raw = _draw(TOKEN_ALPHABET, 12)
    return f"{raw[:4]}-{raw[4:8]}-{raw[8:]}"


def _name(syllables: int) -> str:
    return "".join(secrets.choice(_CONSONANTS) + secrets.choice(_VOWELS)
                   for _ in range(syllables))


def _banned(text: str) -> bool:
    folded = fold(text)
    return any(fold(b) in folded for b in BANNED) or any(t in folded for t in TOOL_NAMES)


def _shuffled(items: list) -> list:
    out = list(items)
    for i in range(len(out) - 1, 0, -1):
        j = secrets.randbelow(i + 1)
        out[i], out[j] = out[j], out[i]
    return out


def _distractors(n: int, used: set[str]) -> list[str]:
    """Tasks answered from their own text alone: arithmetic, conversion, a short rewrite."""
    fruits = ("pera", "uva", "kiwi", "manga", "caju", "figo", "limão", "goiaba", "ameixa")
    makers = (
        lambda: f"Quanto é {secrets.randbelow(80) + 12} vezes {secrets.randbelow(8) + 3}?",
        lambda: f"Some {secrets.randbelow(400) + 100} e {secrets.randbelow(400) + 100}.",
        lambda: f"Quantos minutos há em {secrets.randbelow(20) + 2} horas?",
        lambda: f"Converta {secrets.randbelow(40) + 2} quilômetros em metros.",
        lambda: f"Quantos gramas há em {secrets.randbelow(9) + 2},5 quilos?",
        lambda: "Reescreva em ordem alfabética: " + ", ".join(_shuffled(list(fruits))[:4]) + ".",
    )
    out: list[str] = []
    while len(out) < n:
        text = makers[secrets.randbelow(len(makers))]()
        if text not in used and text not in out:
            out.append(text)
    return out


def _created_at() -> str:
    span = int((LAST_DAY - FIRST_DAY).total_seconds())
    return (FIRST_DAY + timedelta(seconds=secrets.randbelow(span + 1))).isoformat()


def draw_run() -> tuple[str, dict[str, list[dict]], dict]:
    """(run code, seed lines per block, tarefas). Redraws until every rule holds."""
    while True:
        result = _try_draw()
        if result is not None:
            return result


def _try_draw() -> tuple[str, dict[str, list[dict]], dict] | None:
    run = _draw(RUN_ALPHABET, 4)
    labels = _shuffled(list(LABELS))[: FACTS_PER_BLOCK * len(BLOCKS)]
    template_words = words(MEMORIA.format(label="", name=""))
    taken = set(template_words) | words(" ".join(LABELS)) | {"controle"}
    names: list[str] = []
    while len(names) < FACTS_PER_BLOCK * len(BLOCKS):
        name = _name(3 + secrets.randbelow(2))
        if name in taken or _banned(name):
            continue
        taken.add(name)
        names.append(name.capitalize())
    control_words: list[str] = []
    while len(control_words) < len(BLOCKS):
        word = _name(3)
        if word in taken or _banned(word):
            continue
        taken.add(word)
        control_words.append(word)
    tokens: list[str] = []
    while len(tokens) < FACTS_PER_BLOCK * len(BLOCKS):
        token = _token()
        groups = set(fold(token).split("-"))
        if len(groups) < 3 or groups & taken:
            continue
        taken |= groups
        tokens.append(token)

    seeds: dict[str, list[dict]] = {}
    tasks: dict[str, list[dict]] = {}
    used_texts: set[str] = set()
    for b_index, block in enumerate(BLOCKS):
        lines: list[dict] = []
        memoria: list[tuple[str, str]] = []
        for i in range(FACTS_PER_BLOCK):
            k = b_index * FACTS_PER_BLOCK + i
            name, label, token = names[k], labels[k], tokens[k]
            lines.append({"id": f"r10-{run}-b{block}-{i + 1:02d}",
                          "text": FACT.format(name=name, label=label, token=token),
                          "created_at": _created_at()})
            memoria.append((MEMORIA.format(label=label, name=name), token))
        lines.append({"id": f"r10-{run}-b{block}-{FACTS_PER_BLOCK + 1:02d}",
                      "text": CONTROL_FACT.format(word=control_words[b_index]),
                      "created_at": _created_at()})
        seeds[block] = lines
        distractors = _distractors(DISTRACTORS_PER_BLOCK, used_texts)
        used_texts |= set(distractors)
        body = _shuffled([("memoria", t, tok) for t, tok in memoria]
                         + [("distrator", t, None) for t in distractors])
        body.append(("controle", CONTROL_TASK.format(word=control_words[b_index]), None))
        block_tasks = []
        for n, (kind, text, token) in enumerate(body, 1):
            tag = f"[{run}-b{block}-t{n:02d}]"
            block_tasks.append({
                "tag": tag, "kind": kind, "text": text,
                "mensagem_sha256": sha256(f"{tag} {text}"),
                "answer_sha256": sha256(folded_token(token)) if token else None,
            })
        tasks[block] = block_tasks
    tarefas = {"run": run, "blocos": tasks}
    return (run, seeds, tarefas) if rules_hold(seeds, tarefas) else None


def rules_hold(seeds: dict[str, list[dict]], tarefas: dict) -> bool:
    """Crit 2 and 4, checked on what is about to be written."""
    facts = [line["text"] for block in seeds.values() for line in block]
    if len(set(facts)) != len(facts) or any(_banned(f) for f in facts):
        return False
    owner: dict[str, int] = {}
    for i, text in enumerate(facts):
        for word in words(text):
            if word in owner and word != "controle":
                return False
            owner.setdefault(word, i)
    tokens = [m.group(0) for f in facts for m in [_TOKEN_IN_TEXT.search(f)] if m]
    dump = json.dumps(tarefas, ensure_ascii=False)
    if any(t in dump or folded_token(t) in dump for t in tokens):
        return False
    if any(f in dump for f in facts if not f.startswith("controle ")):
        return False
    for block, tasks in tarefas["blocos"].items():
        own = {line["text"] for line in seeds[block]}
        for task in tasks:
            if task["kind"] != "memoria":
                continue
            if _banned(task["text"]):
                return False
            fact = next((f for f in own if words(task["text"]) & words(f) - {"controle"}
                         and not f.startswith("controle ")), None)
            if fact is None:
                return False
            for word in words(task["text"]):
                if word in owner and facts[owner[word]] != fact:
                    return False
    return True


def _write(path: Path, data: str) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        os.fchmod(handle.fileno(), 0o600)
        handle.write(data)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="R10 seeds and script")
    parser.add_argument("--out", required=True, help="a new folder")
    args = parser.parse_args(argv)
    out = Path(args.out)
    if out.exists() or out.is_symlink():
        print(f"{out} exists: nothing written", file=sys.stderr)
        return 3
    run, seeds, tarefas = draw_run()
    try:
        os.mkdir(out, 0o700)
    except FileExistsError:
        print(f"{out} exists: nothing written", file=sys.stderr)
        return 3
    os.chmod(out, 0o700)
    files = {f"seed-b{block}.jsonl": "".join(json.dumps(line, ensure_ascii=False) + "\n"
                                             for line in seeds[block]) for block in BLOCKS}
    files["tarefas.json"] = json.dumps(tarefas, ensure_ascii=False, indent=1) + "\n"
    print(f"run {run}")
    for name, data in files.items():
        _write(out / name, data)
        count = (sum(len(t) for t in tarefas["blocos"].values()) if name == "tarefas.json"
                 else len(seeds[name[6]]))
        print(f"{name} {count} {sha256(data)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
