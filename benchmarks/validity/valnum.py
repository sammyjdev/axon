"""M3 class pos-value-num (axon-i01-estrutural, crit 12): pairs that differ only in a number
that is a value of one fact. Each case: one partition, one origin, both items active,
distinct UTC days; the older item should be superseded and the newer current. The share is
the part of cases where the rules give exactly that. It is reported, not a merge gate (Q3).

  PYTHONPATH="<worktree>/src" python valnum.py --templates T.json --seed m3-valnum-20261215-c \
      --rules-repo <worktree> --out DIR

Template file (written by Vera after the rules sha is in STATE.md):
  {"author": "Vera", "class": "pos-value-num", "templates": [
     {"text": "... {n} ...", "numbers": ["30", "45", "...at least 2"]}, ...]}
`{n}` marks the value, exactly once per text. No real names, paths, URLs or e-mails. At
least 12 templates; the run makes max(60, 5 per template) cases. The flags, the outputs
(result.json, cases.jsonl, per-case.jsonl) and the refusals follow entnum.py; every refusal
comes before anything is written.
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

from axon.validity import CURRENT, SUPERSEDED, Item, classify

REF = dt.date(2026, 12, 7)
Z = 1.959963984540054
CLASS = "pos-value-num"
MIN_TEMPLATES = 12
MIN_CASES = 60


def wilson_lb(k: int, n: int) -> float:
    p = k / n
    den = 1 + Z * Z / n
    centre = p + Z * Z / (2 * n)
    margin = Z * math.sqrt(p * (1 - p) / n + Z * Z / (4 * n * n))
    return (centre - margin) / den


def rules_sha(repo: Path) -> str:
    dirty = subprocess.run(["git", "-C", str(repo), "status", "--porcelain", "--",  # noqa: S603, S607
                            "src/axon/validity"], capture_output=True, text=True,
                           check=True).stdout.strip()
    if dirty:
        raise SystemExit(f"src/axon/validity has uncommitted changes: {dirty}")
    return subprocess.run(["git", "-C", str(repo), "log", "-1", "--format=%H", "--",  # noqa: S603, S607
                           "src/axon/validity"], capture_output=True, text=True,
                          check=True).stdout.strip()


def check(data: dict) -> list[dict]:
    if data.get("class") != CLASS:
        raise SystemExit(f"class must be {CLASS!r}, not {data.get('class')!r}")
    templates = data.get("templates")
    if not isinstance(templates, list) or len(templates) < MIN_TEMPLATES:
        raise SystemExit(f"at least {MIN_TEMPLATES} templates are needed")
    for t in templates:
        if t["text"].count("{n}") != 1:
            raise SystemExit(f"{{n}} must appear exactly once: {t['text']!r}")
        if len(set(t["numbers"])) < 2:
            raise SystemExit(f"at least 2 different numbers are needed: {t['text']!r}")
    return templates


def cases(templates: list[dict], seed: str) -> list[dict]:
    rng = random.Random(seed)  # noqa: S311 - a reproducible sample, not a secret
    n_cases = max(MIN_CASES, 5 * len(templates))
    out = []
    for i in range(n_cases):
        t = templates[i % len(templates)]
        a, b = rng.sample(sorted(set(t["numbers"])), 2)
        d1 = REF - dt.timedelta(days=rng.randint(10, 40))
        d2 = d1 + dt.timedelta(days=rng.randint(1, 9))
        out.append({"case": f"valnum-{i:03d}", "partition": "personal", "items": [
            {"id": f"v{i:03d}a", "text": t["text"].replace("{n}", a), "day": d1.isoformat()},
            {"id": f"v{i:03d}b", "text": t["text"].replace("{n}", b), "day": d2.isoformat()},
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
    templates = check(data)
    sha = rules_sha(Path(a.rules_repo))
    made = cases(templates, a.seed)
    right = 0
    per_case = []
    for c in made:
        items = [Item(id=i["id"], text=i["text"], day=dt.date.fromisoformat(i["day"]),
                      origin="axon:manual", status="active", partition="personal")
                 for i in c["items"]]
        got = classify(items, partition="personal", reference=REF)
        old, new = (got[i.id].state if i.id in got else None for i in items)
        hit = old == SUPERSEDED and new == CURRENT
        right += hit
        per_case.append({"case": c["case"], "right": hit,
                         "states": [str(old), str(new)]})
    n = len(made)
    result = {
        "class": CLASS, "seed": a.seed, "n": n, "right": right,
        "share": round(right / n, 4), "wilson_lb95": round(wilson_lb(right, n), 4),
        "gate": "none: reported, not a merge gate (Q3)",
        "templates_sha256": hashlib.sha256(tpath.read_bytes()).hexdigest(),
        "rules_sha": sha,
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
