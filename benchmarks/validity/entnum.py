"""M3 class neg-entity-num (Fase 4, crit 11): pairs that differ only in the number that names
an entity. Each case: one partition, one origin, both items active, distinct UTC days; the
expected state of both items is current (two entities, two facts). The same-fact rate is the
share of cases where the rules give any label other than current to an item.

  PYTHONPATH="<worktree>/src" python entnum.py --templates T.json --seed m3-entnum-20261219 \
      --rules-repo <worktree> --out DIR

Template file (written by Vera after the rules sha is in STATE.md):
  {"author": "Vera", "class": "neg-entity-num", "templates": [
     {"text": "... {n} ...", "numbers": ["254", "255", "...at least 2"]}, ...]}
`{n}` marks the number that names the entity, exactly once per text. No real names, paths,
URLs or e-mails. At least 10 templates; the run makes max(50, 5 per template) cases.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import random
import subprocess
from pathlib import Path

from axon.validity import CURRENT, Item, classify

REF = dt.date(2026, 12, 7)
Z = 1.959963984540054
MAX_RATE = 0.05


def wilson_ub(k: int, n: int) -> float:
    p = k / n
    den = 1 + Z * Z / n
    centre = p + Z * Z / (2 * n)
    margin = Z * math.sqrt(p * (1 - p) / n + Z * Z / (4 * n * n))
    return (centre + margin) / den


def rules_sha(repo: Path) -> str:
    dirty = subprocess.run(["git", "-C", str(repo), "status", "--porcelain", "--",
                            "src/axon/validity"], capture_output=True, text=True,
                           check=True).stdout.strip()
    if dirty:
        raise SystemExit(f"src/axon/validity has uncommitted changes: {dirty}")
    return subprocess.run(["git", "-C", str(repo), "log", "-1", "--format=%H", "--",
                           "src/axon/validity"], capture_output=True, text=True,
                          check=True).stdout.strip()


def cases(templates: list[dict], seed: str) -> list[dict]:
    rng = random.Random(seed)
    n_cases = max(50, 5 * len(templates))
    out = []
    for i in range(n_cases):
        t = templates[i % len(templates)]
        assert t["text"].count("{n}") == 1, t["text"]
        a, b = rng.sample(t["numbers"], 2)
        d1 = REF - dt.timedelta(days=rng.randint(10, 40))
        d2 = d1 + dt.timedelta(days=rng.randint(1, 9))
        out.append({"case": f"entnum-{i:03d}", "partition": "personal", "items": [
            {"id": f"e{i:03d}a", "text": t["text"].replace("{n}", a), "day": d1.isoformat()},
            {"id": f"e{i:03d}b", "text": t["text"].replace("{n}", b), "day": d2.isoformat()},
        ]})
    return out


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--templates", required=True)
    p.add_argument("--seed", required=True)
    p.add_argument("--rules-repo", required=True)
    p.add_argument("--out", required=True)
    a = p.parse_args()
    tpath = Path(a.templates)
    data = json.loads(tpath.read_text(encoding="utf-8"))
    assert data.get("class") == "neg-entity-num" and len(data["templates"]) >= 10
    made = cases(data["templates"], a.seed)
    same = 0
    per_case = []
    for c in made:
        items = [Item(id=i["id"], text=i["text"], day=dt.date.fromisoformat(i["day"]),
                      origin="axon:manual", status="active", partition="personal")
                 for i in c["items"]]
        got = classify(items, partition="personal", reference=REF)
        states = [got[i.id].state if i.id in got else None for i in items]
        labels = sorted({str(s) for s in states})
        hit = any(s is not None and s != CURRENT for s in states)
        same += hit
        per_case.append({"case": c["case"], "same_fact": hit, "labels": labels})
    n = len(made)
    result = {
        "class": "neg-entity-num", "seed": a.seed, "n": n, "same_fact": same,
        "rate": round(same / n, 4), "wilson_ub95": round(wilson_ub(same, n), 4),
        "gate": f"rate <= {MAX_RATE}", "pass": same / n <= MAX_RATE,
        "templates_sha256": hashlib.sha256(tpath.read_bytes()).hexdigest(),
        "rules_sha": rules_sha(Path(a.rules_repo)),
        "run_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
    }
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "result.json").write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    (out / "cases.jsonl").write_text(
        "".join(json.dumps(c, ensure_ascii=False) + "\n" for c in made), encoding="utf-8")
    (out / "per-case.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in per_case), encoding="utf-8")
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
