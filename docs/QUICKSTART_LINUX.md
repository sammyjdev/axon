# Quickstart for Linux

Recommended mode: `full-local`

Linux is the strongest path for a full local AXON install: engine and
stores on the same machine.

## Before you start

Install these first:

- Git
- Python 3.11+
- `pipx`
- Docker Engine with Compose

No provider key is needed: AXON calls no LLM and no embedding provider
(dec-138).

## 1. Clone the engine

```bash
git clone <your-repo-url> ~/dev/axon
cd ~/dev/axon
```

## 2. Run setup

```bash
./setup.sh
pipx install --editable .
```

`setup.sh` writes `.env.local` and starts the local Postgres container (`docker compose up -d axon-postgres`). It pulls no model. The optional vault TIL hook needs Ollama on the host: install it from https://ollama.com and run `ollama pull gemma4:e4b`. If an older setup started the Ollama containers, they keep host port 11434 busy until you run `docker compose up -d --remove-orphans`; that removes them, while the downloaded models stay in `./data/ollama` until you delete that folder. Older `.env.local` files may still hold `OLLAMA_*`, `AXON_OLLAMA_*` and `LANGFUSE_HOST` lines that AXON no longer needs; you can delete them. If a local `docker-compose.override.yml` still names `ollama` or `ollama-cpu`, delete those entries before you run `setup.sh`; otherwise Compose rejects the project.

## 3. Load the environment

```bash
set -a
source .env.local
set +a

export AXON_ENGINE="$PWD"
export AXON_VAULT="$HOME/vault"
```

## 4. Create a small vault

```bash
mkdir -p \
  "$AXON_VAULT/knowledge" \
  "$AXON_VAULT/personal" \
  "$AXON_VAULT/career"

cat > "$AXON_VAULT/knowledge/first-note.md" <<'EOF'
# AXON

AXON indexes Markdown notes from an external vault.
EOF
```

## 5. Initialize a repo and check

```bash
axon init /path/to/your-repo
axon health
```

`axon health` should report `postgres: ok`. The hooks that `axon init` installs carry no
partition and refuse every capture until you give them one (next step).

## 6. Partition and origin, per process

Every AXON process reads three variables once, from its own environment. No tool
argument, CLI option or HTTP parameter sets or changes them.

- `AXON_PARTITION`: `client`, `employer` or `personal`. Required: without it every write
  refuses (`partition_missing`) and every read refuses too. Any other value refuses
  (`partition_unknown`). A project listed in `work_projects` is written only from
  `employer` (`partition_mismatch`).
- `AXON_AGENT`: the agent that declares itself the author, matching
  `^[a-z0-9][a-z0-9._-]{0,63}$`, not `unknown`. Required for a write (`origin_missing`).
  It is declared, not authenticated: it says who wrote an item, never makes it more
  trusted, and anyone with the same OS user can set any value.
- `AXON_SESSION_ID`: optional, 1 to 200 characters, kept as `source_session`.

Each kind of process gets `AXON_PARTITION` from one place only:

| Process | Where `AXON_PARTITION` comes from |
| --- | --- |
| `axon serve` (MCP) | the `env` of its MCP registration in the agent host |
| git hook | the block `axon hooks install --apply --partition <p>` writes in the hook; it applies to that hook's process only |
| session hook (`axon session-hook`, `axon compact-hook`) | the `env` of the hook command in the agent host's configuration |
| importer and CLI | the invocation, for example `AXON_PARTITION=personal AXON_AGENT=me axon status` |

```bash
axon hooks install --apply --partition personal --path /path/to/your-repo
```

Do not export `AXON_PARTITION` in a shell profile (`~/.bashrc`, `~/.profile`, `.env.local`).
That is a machine default: every process would write in that partition without saying so,
which is what this rule exists to prevent. Every hook definition AXON writes or prints (the
git block, the pre-commit entry, the husky or custom snippet) sets the variable, empty
when no partition was given, so a value the shell exported never reaches the hook. With
pre-commit, `--apply` needs `--partition`; entries from before the partitions, or for
another one, make it refuse until you remove them. A partition keeps reads apart
between processes of the same user; it is no boundary against that user, who can read the
database directly ([storage](storage.md#migration-0013-partition-and-provenance)).

A commit whose subject starts with `decision:` now shows up in
`AXON_PARTITION=personal axon status`.

## Next

- Run `docker compose ps` when you want to confirm the local stack
- See [Vault setup](VAULT_SETUP.md) for the fuller vault layout
