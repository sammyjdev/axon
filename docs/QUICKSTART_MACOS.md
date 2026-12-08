# Quickstart for macOS

Recommended mode: `hybrid-local`

This is the fastest product-facing macOS path to a working AXON: run the
engine on your Mac and let AXON provision its local stack.

## Before you start

Install these first:

- Git
- Python 3.11+
- `pipx`
- Docker Desktop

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

AXON keeps its vault outside the engine repository.
EOF
```

## 5. Initialize a repo and check

```bash
axon init /path/to/your-repo
axon health
```

`axon health` should report `postgres: ok`. A commit whose subject starts with
`decision:` now shows up in `axon status`.

Every AXON process needs `AXON_PARTITION` and, to write, `AXON_AGENT`, each from one place
per kind of process, never from a shell profile. Until the git hooks get one with
`axon hooks install --apply --partition <client|employer|personal>`, they refuse every
capture. See [Partition and origin, per process](QUICKSTART_LINUX.md#6-partition-and-origin-per-process).

## Next

- Add more notes under `~/vault/knowledge`
- See [Vault setup](VAULT_SETUP.md) for the fuller vault layout
