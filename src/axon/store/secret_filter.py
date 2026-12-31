"""The secret filter of a memory write (chain 20261228-axon-analise, S1, crit 2-4, AD-001).

A memory whose whole text holds a secret of a known shape is refused whole, with the code
`secret_detected`: nothing is stored and no piece of the value goes back. It is checked on
the text as received, before the size limit, before the same-text lookup and before any
connection.

This is not `axon.activity.sanitize`: that one masks an activity record and may overreach;
this one refuses a memory, so it must rarely refuse plain text. It reduces the risk, it
does not remove it. It does not catch a password with no label and no known shape, one
shorter than 8 characters, one of letters only, or one whose label is cut from the `:` or
`=` by other words, such as `senha do banco: <value>` (review 6540693060 N2; docs/storage.md).

Shapes (gitleaks v8.30.0 rules as a starting point, F-06):
- a label (`senha`, `password`, `passwd`, `pwd`, `passphrase`, `segredo`, `secret`,
  `token`, `api key`, `chave de api`, or a name ending in `_key`, `_token`, `_secret`,
  `_password`, `_senha`), any case, then `:`, `=`, `é` or `is`, then a value of 8+
  characters with a letter and a digit; a value that starts with `$`, `<`, `{`, `[` or `*`
  is a reference, not a value;
- user and password before the `@` of an address; `Bearer` and 16+ characters with a
  digit; a JWT; the start of a private key;
- the prefixes of known keys: `sk-` (20+ with a digit), `sk_`/`rk_` + `live_`/`test_`/
  `prod_`, GitHub, GitLab, npm, Hugging Face, Groq, Slack, AWS, Google, SendGrid, Linear,
  Notion.

Every repetition is bounded (review 6540693060 F1): a search needs only the shortest match,
and an open `+` or `*` let a crafted run be walked again from each start (quadratic). A
token is looked at for a digit or a letter in its first 256 characters. The caller also
refuses a text above `memory.SCAN_MAX_CHARS` before the filter runs.
"""

from __future__ import annotations

import re

_NOT_AFTER = r"(?<![A-Za-z0-9])"

PATTERNS: dict[str, re.Pattern[str]] = {
    "label": re.compile(
        r"(?i)(?<![a-z0-9])"
        r"(?:senha|password|passwd|pwd|passphrase|segredo|secret|token|api[ _-]?key"
        r"|chave (?:de|da) api|(?:[a-z0-9]{1,64}_){1,8}(?:key|token|secret|password|senha))"
        r"[\"'`*]{0,4}\s{0,8}(?::|=|\bé\b|\bis\b)\s{0,8}[\"'`*]{0,4}"
        r"(?![$<{\[*])(?=[^\s\"'`]{0,255}\d)(?=[^\s\"'`]{0,255}[A-Za-z])[^\s\"'`]{8}"),
    "url": re.compile(r"(?i)\b[a-z][a-z0-9+.-]{0,31}://[^\s/:@]{1,256}:(?![$<{*])[^\s/@]{3,256}@"),
    "bearer": re.compile(
        r"(?i:\bbearer)\s{1,8}(?=[A-Za-z0-9._~+/=-]{0,255}\d)[A-Za-z0-9._~+/=-]{16}"),
    "jwt": re.compile(
        _NOT_AFTER + r"ey[A-Za-z0-9_-]{15,}\.ey[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{10,}"),
    "private_key": re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY"),
    "openai": re.compile(_NOT_AFTER + r"sk-(?=[A-Za-z0-9_-]{0,255}\d)[A-Za-z0-9_-]{20}"),
    "stripe": re.compile(_NOT_AFTER + r"(?:sk|rk)_(?:live|test|prod)_[A-Za-z0-9]{10,}"),
    "github": re.compile(
        _NOT_AFTER + r"(?:gh[posur]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})"),
    "gitlab": re.compile(_NOT_AFTER + r"glpat-[\w-]{20,}"),
    "npm": re.compile(_NOT_AFTER + r"npm_[A-Za-z0-9]{36}"),
    "huggingface": re.compile(_NOT_AFTER + r"hf_[A-Za-z0-9]{34}"),
    "groq": re.compile(_NOT_AFTER + r"gsk_[A-Za-z0-9]{20,}"),
    "slack": re.compile(_NOT_AFTER + r"(?:xox[a-z](?:\.[a-z]+)?-|xapp-)[A-Za-z0-9-]{10,}"),
    "aws": re.compile(_NOT_AFTER + r"(?:AKIA|ASIA)[0-9A-Z]{16}"),
    "google": re.compile(_NOT_AFTER + r"AIza[0-9A-Za-z_-]{35}"),
    "sendgrid": re.compile(_NOT_AFTER + r"SG\.[\w-]{16,}\.[\w-]{16,}"),
    "linear": re.compile(_NOT_AFTER + r"lin_api_[A-Za-z0-9]{40}"),
    "notion": re.compile(_NOT_AFTER + r"ntn_[A-Za-z0-9]{40,}"),
}


def found(text: str) -> list[str]:
    """The names of the shapes `text` holds, sorted. Names only, never the match: a count
    per shape is all a report may keep (crit 8)."""
    return sorted(name for name, pattern in PATTERNS.items() if pattern.search(text))


def has_secret(text: str) -> bool:
    """Whether the whole of `text` holds a secret of a known shape."""
    return any(pattern.search(text) for pattern in PATTERNS.values())
