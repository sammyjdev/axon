"""`python -m benchmarks.recall --data <dir> --lme <file> --out <json> [--set ...]`.

Exit 2, naming the file, when an input of the chosen set is missing or has another sha256;
then nothing is measured and nothing is written.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import candidates, data, ladder, measure


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m benchmarks.recall")
    p.add_argument("--data", required=True, type=Path, help="folder with v1/ and v2/")
    p.add_argument("--lme", required=True, type=Path, help="longmemeval_s_cleaned.json")
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--set", default="todos", choices=data.SETS, dest="which")
    p.add_argument("--candidates", default="base,produto")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--tune", action="store_true",
                      help="choose b, band and t on the development questions only; --out is "
                           "the rules file (criterion 13)")
    mode.add_argument("--ladder", action="store_true",
                      help="climb base -> A1 -> A2 -> A3 -> A4 with regras.json (criteria 18-20)")
    a = p.parse_args(argv)
    names = [n for n in a.candidates.split(",") if n]
    unknown = [n for n in names if n not in candidates.CANDIDATES]
    if unknown:
        print("unknown candidate: " + ", ".join(unknown), file=sys.stderr)
        return 2
    which = "sintetico" if a.tune else ("todos" if a.ladder else a.which)
    problems = data.verify(a.data, a.lme, "sintetico" if which == data.V3 else which)
    if which == data.V3:
        problems += data.verify_v3(a.data)
    if problems:
        for line in problems:
            print(line, file=sys.stderr)
        return 2
    if a.tune:
        rules = ladder.tune(data.synthetic(a.data))
        measure.write_atomic(rules, a.out)
        print(f"{a.out} sha256={data.sha256_file(a.out)}")
        return 0
    if a.ladder:
        doc = ladder.run(a.data, a.lme)
    else:
        doc = measure.run(a.data, a.lme, a.which, names)
    measure.write_atomic(doc, a.out)
    print(f"{a.out} results_sha256={doc['results_sha256']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
