"""`python -m benchmarks.remember --dsn <admin DSN> --out <json> [--before <tree>]`.

Measures `axon_remember` with 1,000 and 10,000 stored memories on a disposable Postgres
(axon-gravacao-lenta, crit 2-6, 20, 21). For each tree (this one, and `--before` when
given) and each size: a database of its own, made by that tree's `axon db migrate` with an
owner, a migrate and an app role; N rows loaded by SQL; then `--rounds` rounds of
`--writes` writes as the app role, each round from exactly N rows, the trees alternating.

The DSN must be `127.0.0.1` with a port of 55500-55599 (exit 2 before any connection): a
superuser of a cluster made for this, never one in use. Exit 0 when the run finished and,
with `--before`, the gate holds (median at 10,000 <= 2.0 x median at 1,000 for this tree,
and its median at 1,000 <= the before tree's); 1 when the gate fails.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import platform
import statistics
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit, urlunsplit

HERE = Path(__file__).resolve().parent
TREE = HERE.parent.parent
WORKER = HERE / "worker.py"
PORTS = range(55500, 55600)
ROLES = ("rb_owner", "rb_migrate", "rb_app")
AGENT = "bench"


class Refused(SystemExit):
    def __init__(self, why: str) -> None:
        print(f"benchmarks.remember: refused ({why})", file=sys.stderr)
        super().__init__(2)


def check_dsn(dsn: str) -> None:
    """Exit 2 unless `dsn` is `postgresql://...@127.0.0.1:<55500-55599>/...` with no
    query that could send libpq elsewhere."""
    try:
        parts = urlsplit(dsn)
        port = parts.port
    except ValueError:
        raise Refused("dsn_unreadable") from None
    if parts.scheme not in ("postgresql", "postgres"):
        raise Refused("dsn_scheme")
    if parts.hostname != "127.0.0.1" or "," in parts.netloc:
        raise Refused("dsn_host")
    if port is None or port not in PORTS:
        raise Refused("dsn_port")
    if set(parse_qs(parts.query)) & {"host", "hostaddr", "port", "service"}:
        raise Refused("dsn_query")


def _with(dsn: str, *, user: str, database: str) -> str:
    parts = urlsplit(dsn)
    return urlunsplit((parts.scheme, f"{user}@127.0.0.1:{parts.port}", f"/{database}", "", ""))


async def _admin(dsn: str, *statements: str) -> None:
    import asyncpg

    con = await asyncpg.connect(dsn)
    try:
        for sql in statements:
            await con.execute(sql)
    finally:
        await con.close()


def _env(home: Path, dsn: str, **extra: str) -> dict[str, str]:
    """A worker's environment from scratch: its own config, identity and store paths."""
    for sub in ("home", "cfg", "engine", "vault"):
        (home / sub).mkdir(parents=True, exist_ok=True)
    (home / "cfg" / "axon.toml").write_text("# benchmarks.remember\n", encoding="utf-8")
    (home / "cfg" / "identity.toml").write_text(
        'version = 1\nstore = "default"\n\n[gates]\nrestricted_root = "none"\n'
        "work_projects = []\n", encoding="utf-8")
    return {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(home / "home"),
        "AXON_CONFIG": str(home / "cfg" / "axon.toml"), "AXON_ENGINE": str(home / "engine"),
        "AXON_VAULT": str(home / "vault"), "AXON_PG_URL": dsn, "AXON_AGENT": AGENT,
        "AXON_PARTITION": "personal", "AXON_MIGRATE_ON_OPEN": "0", "PYTHONHASHSEED": "0",
        **extra,
    }


def _run(tree: Path, step: str, env: dict[str, str], **args: Any) -> dict[str, Any]:
    done = subprocess.run(  # noqa: S603 (our own worker, fixed argv)
        [sys.executable, "-B", str(WORKER), str(tree), step, json.dumps(args)],
        env=env, capture_output=True, text=True, check=False)
    if done.returncode != 0:
        sys.stderr.write(done.stderr[-4000:])
        raise SystemExit(f"worker {step} failed ({done.returncode})")
    return json.loads(done.stdout.strip().splitlines()[-1])


def migrate(tree: Path, home: Path, migrate_dsn: str) -> str:
    """The tree's own `axon db migrate` as the migrate role (owner and app roles set)."""
    code = f"import sys; sys.path.insert(0, {str(tree / 'src')!r}); " \
           "from axon.__main__ import app; app()"
    env = _env(home, migrate_dsn, AXON_OWNER_ROLE=ROLES[0], AXON_APP_ROLE=ROLES[2])
    done = subprocess.run([sys.executable, "-B", "-c", code, "db", "migrate"], env=env,  # noqa: S603
                          capture_output=True, text=True, check=False)
    if done.returncode != 0:
        sys.stderr.write(done.stderr[-4000:])
        raise SystemExit("axon db migrate failed")
    return done.stdout.strip().splitlines()[0]


def _git(tree: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(tree), *args], capture_output=True, text=True,  # noqa: S603, S607
                          check=False)
    return done.stdout.strip() if done.returncode == 0 else ""


def describe(tree: Path) -> dict[str, Any]:
    return {"path": str(tree), "commit": _git(tree, "rev-parse", "HEAD") or None,
            "clean": _git(tree, "status", "--porcelain") == ""}


def stats(values: list[float]) -> dict[str, float]:
    ordered = sorted(values)
    p95 = ordered[max(0, round(0.95 * len(ordered)) - 1)]
    return {"n": len(values), "median": round(statistics.median(values), 3),
            "mean": round(statistics.fmean(values), 3), "p95": round(p95, 3),
            "max": round(ordered[-1], 3)}


def summarize(writes: list[dict[str, float]]) -> dict[str, Any]:
    out = {"total": stats([w["total"] for w in writes])}
    for part in ("L", "M", "R", "outros"):
        values = [w[part] for w in writes]
        out[part] = {"median": round(statistics.median(values), 3),
                     "mean": round(statistics.fmean(values), 3)}
    return out


def growth(small: dict[str, Any], large: dict[str, Any]) -> dict[str, Any]:
    """The growth of the median (and mean) from the small size to the large, per part,
    and each part's share of the total's growth."""
    out: dict[str, Any] = {}
    for measure in ("median", "mean"):
        total = large["total"][measure] - small["total"][measure]
        parts = {p: large[p][measure] - small[p][measure] for p in ("L", "M", "R", "outros")}
        out[measure] = {"total_ms": round(total, 3),
                        **{f"{p}_ms": round(v, 3) for p, v in parts.items()},
                        **{f"{p}_share": round(v / total, 4) if total else None
                           for p, v in parts.items()}}
    return out


def machine() -> dict[str, Any]:
    info: dict[str, Any] = {"nproc": os.cpu_count(), "system": platform.system(),
                            "kernel": platform.release(), "python": platform.python_version()}
    try:
        cpu = [line.split(":", 1)[1].strip() for line in
               Path("/proc/cpuinfo").read_text().splitlines() if line.startswith("model name")]
        info["cpu"] = cpu[0] if cpu else None
        mem = [line for line in Path("/proc/meminfo").read_text().splitlines()
               if line.startswith("MemTotal")]
        info["mem_total"] = mem[0].split(":", 1)[1].strip() if mem else None
        info["loadavg"] = Path("/proc/loadavg").read_text().strip()
    except OSError:
        pass
    try:
        import asyncpg

        info["asyncpg"] = asyncpg.__version__
    except ImportError:
        pass
    return info


async def _server_version(dsn: str) -> str:
    import asyncpg

    con = await asyncpg.connect(dsn)
    try:
        return await con.fetchval("SHOW server_version")
    finally:
        await con.close()


def prepare(admin: str, label: str, tree: Path, n: int, seed: str, work: Path, *,
            digest: bool = True, analyze: bool = True) -> dict[str, Any]:
    """A database `rb_<label>_<n>` migrated by `tree` and loaded with N rows."""
    db = f"rb_{label}_{n}"
    asyncio.run(_admin(admin, f"DROP DATABASE IF EXISTS {db} WITH (FORCE)",
                       f"CREATE DATABASE {db} OWNER {ROLES[0]}"))
    home = work / db
    line = migrate(tree, home, _with(admin, user=ROLES[1], database=db))
    app = _with(admin, user=ROLES[2], database=db)
    loaded = _run(tree, "load", _env(home, app), dsn=app, n=n, seed=seed, digest=digest)
    if loaded["rows"] != n:
        raise SystemExit(f"{db}: {loaded['rows']} rows loaded, not {n}")
    if analyze:
        asyncio.run(_admin(_with(admin, user=urlsplit(admin).username or "", database=db),
                           "ANALYZE decisions"))
    return {"db": db, "home": home, "app": app, "migrate": line, **loaded}


def roles(admin: str) -> None:
    owner, mig, app = ROLES
    asyncio.run(_admin(admin, f"""DO $r$ BEGIN  -- fixed role names
      IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{owner}') THEN
        CREATE ROLE {owner} NOLOGIN; END IF;
      IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{mig}') THEN
        CREATE ROLE {mig} LOGIN; END IF;
      IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{app}') THEN
        CREATE ROLE {app} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS; END IF;
    END $r$""", f"GRANT {owner} TO {mig} WITH INHERIT FALSE, SET TRUE"))  # noqa: S608


def run(args: argparse.Namespace) -> dict[str, Any]:
    admin = args.dsn
    trees = {"head": TREE}
    if args.before:
        trees = {"before": Path(args.before).resolve(), "head": TREE}
    sizes = [int(s) for s in args.sizes.split(",")]
    work = Path(tempfile.mkdtemp(prefix="remember-bench-"))
    roles(admin)
    started = datetime.now(UTC).isoformat()
    dbs = {(label, n): prepare(admin, label, tree, n, args.seed, work)
           for label, tree in trees.items() for n in sizes}
    writes: dict[tuple[str, int], list[dict[str, float]]] = {key: [] for key in dbs}
    labels = list(trees)
    for r in range(args.rounds):
        for n in sizes:
            order = labels if r % 2 == 0 else labels[::-1]
            for label in order:
                db = dbs[(label, n)]
                done = _run(trees[label], "round", _env(db["home"], db["app"]), dsn=db["app"],
                            n=n, seed=args.seed, tag=f"r{r}", writes=args.writes)
                writes[(label, n)].extend(done["writes"])
                print(f"round {r} {label} {n}: median "
                      f"{statistics.median(w['total'] for w in done['writes']):.2f} ms",
                      file=sys.stderr)
    result: dict[str, Any] = {
        "started_utc": started, "finished_utc": datetime.now(UTC).isoformat(),
        "seed": args.seed, "rounds": args.rounds, "writes_per_round": args.writes,
        "sizes": sizes, "machine": {**machine(), "postgres": asyncio.run(
            _server_version(admin))},
        "trees": {label: describe(tree) for label, tree in trees.items()},
        "migrate": {f"{k[0]}_{k[1]}": v["migrate"] for k, v in dbs.items()},
        "results": {}, "writes": {},
    }
    for label in labels:
        per = {n: summarize(writes[(label, n)]) for n in sizes}
        entry: dict[str, Any] = {str(n): s for n, s in per.items()}
        if len(sizes) == 2:
            small, large = sizes
            entry["growth"] = growth(per[small], per[large])
            entry["ratio_median"] = round(per[large]["total"]["median"]
                                          / per[small]["total"]["median"], 3)
            entry["ratio_mean"] = round(per[large]["total"]["mean"]
                                        / per[small]["total"]["mean"], 3)
        result["results"][label] = entry
        result["writes"][label] = {str(n): writes[(label, n)] for n in sizes}
    if args.explain:
        lines = []
        for (label, n), db in dbs.items():
            done = _run(trees[label], "explain", _env(db["home"], db["app"]), dsn=db["app"],
                        n=n, seed=args.seed)
            for part, plan in done["plans"].items():
                lines += [f"== {label} ({describe(trees[label])['commit']}) N={n} part={part}",
                          f"-- {plan['sql']}", *plan["plan"], ""]
        Path(args.explain).write_text("\n".join(lines), encoding="utf-8")
        result["explain"] = str(args.explain)
    if args.fill:
        db = prepare(admin, "fill", TREE, max(sizes), args.seed, work, digest=False,
                     analyze=False)
        done = _run(TREE, "fill", _env(db["home"], db["app"]), dsn=db["app"], n=max(sizes),
                    seed=args.seed, writes=args.writes)
        result["fill"] = done
    if "before" in trees and len(sizes) == 2:
        small, large = sizes
        head, before = result["results"]["head"], result["results"]["before"]
        result["gate"] = {
            "ratio_median": head["ratio_median"], "ratio_mean": head["ratio_mean"],
            "head_small_median": head[str(small)]["total"]["median"],
            "before_small_median": before[str(small)]["total"]["median"],
        }
        result["gate"]["pass"] = (
            head["ratio_median"] <= 2.0
            and result["gate"]["head_small_median"] <= result["gate"]["before_small_median"])
    for (label, n) in dbs:
        asyncio.run(_admin(admin, f"DROP DATABASE IF EXISTS rb_{label}_{n} WITH (FORCE)"))
    if args.fill:
        asyncio.run(_admin(admin, f"DROP DATABASE IF EXISTS rb_fill_{max(sizes)} WITH (FORCE)"))
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m benchmarks.remember")
    parser.add_argument("--dsn", required=True, help="superuser of a disposable cluster")
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--before", help="a tree to compare with (its src/ is imported)")
    parser.add_argument("--sizes", default="1000,10000")
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--writes", type=int, default=100)
    parser.add_argument("--seed", default="20261224")
    parser.add_argument("--explain", type=Path, help="write EXPLAIN (ANALYZE, BUFFERS) here")
    parser.add_argument("--fill", action="store_true",
                        help="also time the writes that fill rows without fold_digest")
    args = parser.parse_args(argv)
    check_dsn(args.dsn)
    result = run(args)
    args.out.write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")
    gate = result.get("gate")
    if gate is not None:
        print(f"ratio_median {gate['ratio_median']} ratio_mean {gate['ratio_mean']}"
              f" pass {gate['pass']}")
        return 0 if gate["pass"] else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
