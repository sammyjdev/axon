# Recall ruler

A fixed ruler for the order of `axon_recall`: the same command gives the same numbers,
with no database, no network and no model. Chain `20261224-axon-recall-melhoria`.

## Inputs (outside this repo)

`manifest.json` names the 7 files with size, sha256, origin, revision and license. None of
them is in the repo: the synthetic set is invented data kept outside it, and the public
set is downloaded once.

- `--data`: folder with `v1/corpus.jsonl`, `v1/dev.jsonl`, `v1/final.jsonl`,
  `v2/distractors.jsonl`, `v2/questions-dev.jsonl`, `v2/questions-final.jsonl`.
- `--lme`: LongMemEval-S (cleaned), MIT, revision `98d7416c24c778c2fee6e6f3006e7a073259d48f`,
  downloaded with one `curl` (the only step with network; nothing is measured with it):

```sh
curl -fL -o longmemeval_s_cleaned.json \
  https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned/resolve/98d7416c24c778c2fee6e6f3006e7a073259d48f/longmemeval_s_cleaned.json
sha256sum longmemeval_s_cleaned.json  # d6f21ea9d60a0d56f34a05b609c79c88a451d2ae03597821ea3d5a9678c3a442
```

A missing file or another sha256 stops the command with exit 2, naming the file.

## Run

Without network and with an empty environment:

```sh
unshare -rn env -i PATH=/usr/bin:/bin PYTHONHASHSEED=0 PYTHONPATH=src:. python \
  -m benchmarks.recall --data <data> --lme <file> --out out.json [--set sintetico|lme|todos]
```

The JSON holds the commit, whether the tree is clean, the sha256 of `memory.py` and of the
data, the parameters, counts with Wilson 95% and, per question, only ids and positions.
`results_sha256` covers everything but date, machine and times: two runs on one commit,
with `PYTHONHASHSEED` 0 and 1, give the same value.

## Candidates

- `base`: the order of master 718d087 (more shared words, then newer, then id), frozen.
- `produto`: `rank` of the tree being measured.

## Ladder (S2)

- `--tune` chooses `b`, the band and `t` on the development questions only (10k) and writes
  `regras.json`; its sha256 went to the chain state before any ladder run.
- `--ladder` climbs base -> A1 (rare words weigh more) -> A2 (A1 with the BM25 length
  discount) -> A3 (near scores tie, newer first) -> A4 (silence when no memory covers
  enough of the question), each step once against the last step that entered.
- Result on 2026-12-24: no step entered (A1 and A2 lose the newer-above-older floor in 10k,
  4 of 12 against 5; band 0 won, so A3 stayed out; A4 loses hits). `rank` is unchanged.
