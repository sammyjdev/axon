# AXON on the VPS: the G-ops (Fase 4)

Status: written with the build of Fase 4 (chain 20261219-axon-fase4). Every step below runs
**after** the merge (G-0) and only with the operator's "go" for that step. Only the operator
uses `sudo`. `$M` is the merge commit. Each script accepts `--check` first: it changes
nothing and exits 0. A second run of a script prints `unchanged`.

What lands on the server (Landing doors 1 to 6 of the plan):

- Postgres 16 with the socket only (`listen_addresses = ''`), `shared_buffers = 128MB`,
  `max_connections = 20`, `work_mem = 4MB`, and a systemd drop-in `MemoryHigh=384M`,
  `MemoryMax=512M`. The extension `vector` is never created.
- The OS users `axon` and `axon-migrate` (no shell) and the roles `axon_owner` (NOLOGIN,
  owns everything), `axon_migrate` (acts as the owner only after `SET ROLE`) and `axon_app`
  (DML only, `statement_timeout = '10s'`). No role has a password: peer authentication
  through `pg_ident.conf` (`axon` -> `axon_app`, `axon-migrate` -> `axon_migrate`).
- `axon-mcp.service` on `http://127.0.0.1:8766/mcp`, the token in the encrypted credential
  `/etc/credstore.encrypted/axon-mcp-token` (never in a file of `/etc/axon`).
- `axon-dump.timer` (23:30 UTC, pairs in `/var/backups/axon`, 7 kept) and
  `axon-watch.timer` (every 10 minutes, numbers only).

## Steps

| Step | Exact command | Who | Check |
| --- | --- | --- | --- |
| G-0 Merge | Merge the pull request on GitHub | operator | `git ls-remote https://github.com/sammyjdev/axon refs/heads/master` = `$M` |
| G-1 Code and Postgres | `sudo git clone https://github.com/sammyjdev/axon /opt/axon/src && sudo git -C /opt/axon/src checkout --detach "$M"`<br>`sudo apt-get install -y postgresql-16 postgresql-16-pgvector`<br>`sudo /opt/axon/src/deploy/vps/postgres-config.sh` | operator (sudo) | `sudo git -C /opt/axon/src rev-parse HEAD` = `$M`; `sudo -u postgres psql -Atc "SHOW listen_addresses"` -> empty; `ss -ltn \| grep -c ':5432'` -> 0; `systemctl show postgresql@16-main -p MemoryMax` -> `MemoryMax=536870912` |
| G-2 Users and roles | `sudo /opt/axon/src/deploy/vps/users-roles.sh` | operator (sudo) | `getent passwd axon axon-migrate` -> 2 lines with `nologin`; `sudo -u postgres psql -Atc "SELECT rolname, rolsuper, rolcanlogin, rolbypassrls, rolcreaterole, rolcreatedb FROM pg_roles WHERE rolname LIKE 'axon%' ORDER BY 1"` -> `axon_app\|f\|t\|f\|f\|f`, `axon_migrate\|f\|t\|f\|f\|f`, `axon_owner\|f\|f\|f\|f\|f`; owner of the database `axon` = `axon_owner` |
| G-2b Prepare, no migration, nothing started | `sudo /opt/axon/src/deploy/vps/install-axon.sh --stage prepare --validity-labels off` (off: criterion 11 failed, see "Validity labels stay off") | operator (sudo) | `sudo -u axon /opt/axon/venv/bin/axon --help` -> exit 0; `systemctl is-enabled axon-mcp` -> `disabled`; `sudo -u axon-migrate /opt/axon/bin/axonctl db status` -> `applied 0, pending 14` |
| G-3 Migration rehearsal (heavy load 1) | The coordinator creates the heavy-load lock and the window. The operator runs:<br>`sudo /opt/axon/src/deploy/vps/rehearse-migration.sh --lock /var/lib/openbot/OpenBot/Shared/cadeias/20261219-axon-fase4/locks/pesado-ok`<br>The script drops `axon_rehearsal` at the end; that is part of this "go" | operator (sudo); coordinator (lock) | `REHEARSAL PASS 10/10`; `sudo cat /var/lib/axon/.rehearsal-pass` = `$M`; `axon_rehearsal` absent from `pg_database`. The coordinator removes the lock and closes the window |
| G-4 Token (once) and activation | `sudo sh -c 'umask 077; mkdir -p /etc/credstore.encrypted; test -e /etc/credstore.encrypted/axon-mcp-token \|\| openssl rand -hex 32 \| systemd-creds encrypt --name=axon-mcp-token - /etc/credstore.encrypted/axon-mcp-token'`<br>`sudo /opt/axon/src/deploy/vps/install-axon.sh --stage activate` | operator (sudo) | `sudo -u axon-migrate /opt/axon/bin/axonctl db status` -> `applied 14, pending 0`, no grant missing; `systemctl is-active axon-mcp` -> `active`; `ss -ltn \| grep 8766` -> only `127.0.0.1:8766`; `curl -s -o /dev/null -w '%{http_code}\n' -X POST http://127.0.0.1:8766/mcp` -> `401`; `memory.current` of `axon-mcp` < 201326592; `systemctl list-timers axon-watch.timer` -> active |
| G-5 App in OpenBot and failure test | 1. The operator shows the token only in their own terminal, `sudo systemd-creds decrypt /etc/credstore.encrypted/axon-mcp-token -`, then runs `clear`. In Marketplace, Apps, they add the app `axon`: HTTP, `http://127.0.0.1:8766/mcp`, header `Authorization` = `Bearer ` followed by the token.<br>2. Temporary access for the coordinator only; it calls `axon_health` and records the time.<br>3. `sudo systemctl stop axon-mcp`; the coordinator calls `axon_health` again and records the error and the time.<br>4. `sudo systemctl start axon-mcp`; the coordinator calls again.<br>5. The coordinator turns the app off with `openbot.save_mcp_server`, checks with `openbot.list_mcp_servers`, and turns it on again.<br>6. The operator removes the coordinator's access | operator (sudo); coordinator | `openbot.test_mcp_server` with `axon` -> 4 tools. Step 2 ok; step 3 an error within 60 s and the turn goes on; step 4 ok with no manual reconnect; step 5 off, then on. Any failure: the pilot (G-9) does not start |
| G-6 Literal export, triage and import | 1. The coordinator asks the pilot agent to call `openbot.search_memories` and answer only the count, so the literal list is in its transcript.<br>2. `set -o pipefail; sudo -u openbot /opt/axon/venv/bin/axon openbot export-native --transcripts <the agent's transcript folder> \| sudo -u axon sh -c 'umask 077; cat > /var/lib/axon/import/memorias-dia0.jsonl'; echo "exit $?"` (with `pipefail` the printed exit is `export-native`'s, not `cat`'s)<br>3. Triage, in the operator's terminal: `sudo -u axon env AXON_AGENT=import-openbot /opt/axon/bin/axonctl import openbot-memories --agent nora --check --terms /opt/axon/src/deploy/vps/triagem-termos.txt /var/lib/axon/import/memorias-dia0.jsonl` (plus `--terms /etc/axon/triagem-termos.local` when the operator wrote it). The operator reads each item and gives the literal sentence "nenhum dado de cliente/empregador", or the ids to exclude.<br>4. `sudo -u axon env AXON_AGENT=import-openbot /opt/axon/bin/axonctl import openbot-memories --agent nora [--exclude-id <id>]... /var/lib/axon/import/memorias-dia0.jsonl` | pilot agent; operator (sudo); coordinator | Step 2: `exported n of N`, N the OpenBot total, and `exit 0`; `exit 4` stops G-6 before step 3, even though `memorias-dia0.jsonl` exists (empty): start with an empty AXON, or repeat step 2, which overwrites it. Step 3: the sentence is recorded literally; without it nothing is imported. Step 4: `imported` = n minus the excluded; a second run -> `imported 0` |
| G-7 Backup | Add `- /var/backups/axon` to `source_directories:` of the borgmatic configuration (`sudo ls /etc/borgmatic /etc/borgmatic.d` shows its name), then:<br>`sudo borgmatic config validate`<br>`sudo systemctl start axon-dump.service`<br>`sudo borgmatic create --verbosity 1 --stats` | operator (sudo) | `sudo ls /var/backups/axon` -> 1 `.dump` + 1 `.manifest.json`; `sudo borgmatic list --archive latest \| grep -c 'var/backups/axon/axon-'` -> 2. A 0 means `exclude_patterns` or `one_file_system` cut the folder: fix it before G-8 |
| G-8 Restore proof (heavy load 2) | The coordinator creates the lock and the window. The operator runs:<br>`sudo /opt/axon/src/deploy/vps/restore-proof.sh --lock /var/lib/openbot/OpenBot/Shared/cadeias/20261219-axon-fase4/locks/pesado-ok`<br>The script drops `axon_restore_test` and the extracted folder at the end; that is part of this "go" | operator (sudo); coordinator (lock) | `RESTORE PROOF PASS <sha8>`; `axon_restore_test` absent; no `/var/tmp/axon-restore-*`. Passed: the pilot may start |
| G-9 Start (a Sunday; day 1 is the next Monday, 00:00 BRT) | 1. `sudo apt-mark hold postgresql-16 postgresql-16-pgvector postgresql-common libpq5 python3.12 python3.12-minimal libpython3.12-stdlib`<br>2. The operator gives the pilot agent, and only it, access to the app `axon`.<br>3. The agent adds the pilot line to its AGENTS.md; native memory stays on.<br>4. The builder creates two routines from its clone at `$M`: `pilot watch` hourly and `pilot daily` at 01:00 BRT.<br>5. The builder runs day 0; the coordinator records the time of G-9 | operator (sudo); pilot agent; builder; coordinator | `apt-mark showhold` -> the 7 packages. `axon_health` -> ok; `axon_recall` with a word of an imported item -> at least 1 line. `dia-00.json` with exit 0 and the positive control recorded. Exit 12 stops G-9 |
| G-10 Mode switch (when `daily` says `switch: true`, before 09:00 BRT that day) | The operator opens the agent's settings > Advanced > "OpenBot memory" and turns it off | operator; coordinator | The coordinator records the time of the switch; the next `dia-NN.json` shows 0 native memory calls |
| G-11 End of the pilot (when `daily` says `fim: true`, at the latest day 15 at 01:00 BRT) | 1. The operator turns "OpenBot memory" on again.<br>2. G-13.<br>3. The builder runs `verdict`.<br>4. The coordinator asks the operator whether they noticed a regression since the start of the replace phase, and records the literal answer.<br>5. Mode, gate 5 and numbers go to G3 within 3 days | operator; pilot agent; builder; coordinator | `piloto/veredito.json` and `veredito.md` exist; G-13 checks the count; the answer is recorded, without it gate 5 stays `pendente` |
| G-12 Rollback (a stop, or `nenhum` accepted) | 1. The coordinator, at once: turns the app `axon` off with `openbot.save_mcp_server`.<br>2. The pilot agent, at once: removes the AXON line of its AGENTS.md.<br>3. The operator, within 12 h: turns "OpenBot memory" on again.<br>4. G-13.<br>5. `sudo /opt/axon/src/deploy/vps/rollback.sh` and `sudo apt-mark unhold postgresql-16 postgresql-16-pgvector postgresql-common libpq5 python3.12 python3.12-minimal libpython3.12-stdlib`.<br>6. The builder pauses both routines after a last report.<br>7. The coordinator reports | coordinator; pilot agent; operator (sudo); builder | `openbot.list_mcp_servers` -> `axon` off; `systemctl is-active axon-mcp` -> `inactive`; `systemctl is-enabled axon-dump.timer axon-watch.timer` -> `disabled`; `apt-mark showhold` empty for the 7; the database `axon` still exists |
| G-13 Return to the native memory (inside G-11 and G-12, with native memory on) | 1. `sudo -u axon /opt/axon/bin/axonctl export openbot-memories --agent nora --origin nora --since "<time of G-9>" --out /var/lib/axon/import/volta.jsonl`<br>2. `sudo install -D -o openbot -g openbot -m 0600 /var/lib/axon/import/volta.jsonl <the agent's folder>/export/volta.jsonl`<br>3. The agent saves each item with `openbot.remember`, skipping those already in the native memory, and answers only "regravados X, já existiam Y".<br>4. The operator removes both copies with `sudo rm` | operator (sudo); pilot agent; coordinator | `exported n` (step 1); X + Y = n (step 3); no `volta.jsonl` left; the items stay in AXON |

## Rollback

`rollback.sh` stops and disables `axon-mcp.service`, `axon-dump.timer` and
`axon-watch.timer`, and nothing else: no database is dropped, no dump deleted, no user,
role, credential or package removed, no hold changed, and Postgres is not touched.
`sudo /opt/axon/src/deploy/vps/rollback.sh --check` lists the three units.

## Ways back of the migrations

Both run as `axon-migrate`, in one transaction, and refuse a database other than the DSN's
(exit 3) before connecting.

- 0015 (the `fold_digest` column of `decisions` and its index, dec-141):
  `sudo -u axon-migrate /opt/axon/bin/axonctl db way-back 0015 --database axon`.
  Every other column and row is kept; `axon_remember` then reads all memories of the
  project again, as before 0015.
- 0014 (the adoption function), after 0015's way back (otherwise exit 5 `way_back_order`):
  `sudo -u axon-migrate /opt/axon/bin/axonctl db way-back 0014 --database axon`.
  The item tables keep their counts and hashes.
- 0013 (partition and provenance), after 0015's and 0014's way back (otherwise exit 5
  `way_back_order`):
  - read-only, the default: `sudo -u axon-migrate /opt/axon/bin/axonctl db way-back 0013 --read-only --database axon`;
  - full: `sudo -u axon-migrate /opt/axon/bin/axonctl db way-back 0013 --full --database axon`,
    refused with exit 4 `full_way_back_refused <table> <n>` while any row has a partition.

## Token rotation (its own G-ops)

| Step | Exact command | Who | Check |
| --- | --- | --- | --- |
| 1. Remove the credential | `sudo rm /etc/credstore.encrypted/axon-mcp-token` | operator (sudo) | `sudo test -e /etc/credstore.encrypted/axon-mcp-token` -> exit 1 |
| 2. Create it again | `sudo sh -c 'umask 077; openssl rand -hex 32 \| systemd-creds encrypt --name=axon-mcp-token - /etc/credstore.encrypted/axon-mcp-token'` | operator (sudo) | the file exists, mode 0600 |
| 3. Restart the service | `sudo systemctl restart axon-mcp` | operator (sudo) | `curl -s -o /dev/null -w '%{http_code}\n' -X POST http://127.0.0.1:8766/mcp` -> `401` |
| 4. Update the OpenBot header | The operator shows the new token only in their terminal (`sudo systemd-creds decrypt /etc/credstore.encrypted/axon-mcp-token -`, then `clear`) and replaces the `Authorization` header of the app `axon` in Marketplace, Apps | operator | `openbot.test_mcp_server` with `axon` -> 4 tools; the old token gets 401 |

## The kit in CI

The job `vps-kit` (`deploy/vps/ci/vps-kit.sh`) runs every script above as root on a
disposable GitHub `ubuntu-24.04` VM in this order, with a credential made in the job and
never printed, a local borg repository, and a second run of each script that must print
`unchanged`. The job `shellcheck` checks the scripts.

## The pilot meter (`benchmarks.pilot`)

Run by the builder from its clone, as routines (G-9 step 4); it reads files only and writes
numbers only, never a text of a transcript, a memory or an item.

```
python -m benchmarks.pilot daily --day <n> --transcripts <agent transcripts> \
  --reports /var/lib/axon/reports --trace /var/lib/axon/data/trace/records.jsonl \
  --g9 <time of G-9> [--switch <time of G-10>] --app-asar <OpenBot app.asar> --out piloto/
python -m benchmarks.pilot watch  <the same arguments, without --day>
python -m benchmarks.pilot verdict --out piloto/ --answer-completar nao --answer-substituir nao
```

- `daily` writes `dia-NN.json` and `dia-NN.md` (12 lines at most), with `switch` and `fim`.
  Day 0 is the 7 days before G-9; `--confirmed-miss <date>` names a known missing delivery.
- `watch` writes `watch.json`, the stop and alert rules on the day so far.
- `verdict` writes `veredito.json` and `veredito.md`: the mode rule and gate 5 of the plan.
  Without an answer of the operator for a phase, gate 5 is `pendente`.
- Exit codes: 0 nothing; 10 stop; 11 reset (`app.asar` changed from day 1); 12 day 0
  misses a scheduled delivery (`missing_routine_turns`); 13 alert (memory `high`, RAM, or the
  daily report missing or older than due: `partition_report_missing`, `partition_report_stale`).

## Validity labels stay off

`[recall] validity_labels` is off by default and in this kit: `install-axon.sh` writes
`validity_labels = false` unless its `--validity-labels` option is `on`, and no G-ops step or CI job
passes `on`. The Fase 4 plan turns it on only when criteria 10 and 11 both pass (Q5).
Criterion 11 failed twice (Q-M3, recorded as failed, no third try):

| Run | Rules sha | Templates | Seed | Same-fact rate (gate <= 0.05) |
| --- | --- | --- | --- | --- |
| 1 | be0cdd15 | 12 by Vera (sha 550df09b) | m3-entnum-20261219 | 20/60 = 0.333 (Wilson UB95 0.459) |
| 2 | 7593d369 | 16 by Vera (sha 1e5d6415) | m3-entnum-20261219-b | 50/80 = 0.625 (Wilson UB95 0.723) |

The limit those runs measured: two facts that differ only in the number naming an entity
("Worker 3" and "Worker 4") were read as one fact, and the older was labelled superseded,
unless the noun was in a closed list of nouns or the number followed `#`. A closed list did
not reach blind templates. Criterion 10 passed (all Q4 gates on the frozen M3, both rules
shas).

The chain `axon-i01-estrutural` (PR #259) removed the noun list: `validity/facts.py` now
places a number by its position in the clause, with closed lists of function words only. Its
known limit: in "content, word, number, content" ("Build job 4410 failed") the number is read
as a value, so two such items are one fact; `#4410` keeps it in the key. Its blind measures
(criteria 10 to 12 of that plan) run on the final rules sha. The labels stay off until
Sammy turns them on in a G-ops step.
