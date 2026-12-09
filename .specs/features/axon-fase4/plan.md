# AXON Fase 4: AXON + Postgres em produção na VPS e piloto de 7 a 14 dias com a Nora (portão 5)

**Approved** 2026-12-08T23:06:32-03:00 — recomendação do Parker por delegação (Sammy, 2026-12-08: "Pode seguir com suas recomendações ate chegarmos numa versão do axon capaz de completar ou substituir a memoria do openbot"); plano r2 sha256 7aec837d…; Q7 manter a Nora (recomendação do Parker por delegação). Q4 (push + PR draft) e Q6 (G-5) seguem com o Sammy; cada G-ops com o Sammy.

**Track:** C
**Settled mid-build:** Q-M1 (Parker, por delegação, 2026-12-09): opção (a), test_way_back.py::_setup migra só até 0013; asserções da Fase 3 inalteradas; novas entradas nas tabelas de dados de teste permitidas. Q-M2 (Parker, por delegação, 2026-12-09T10:41:05-03:00): crit 11 falhou 1x; opção (a), lista geral de substantivos de entidade no crit 9; rerodar crit 10 e novo crit 11 (moldes novos, seed -b) uma vez; segunda falha para. Q-M3 (Parker, por delegação, 2026-12-09T10:52:34-03:00): crit 11 falhou 2x; limite medido aceito; flag validity_labels desligada em produção; regra estrutural em cadeia própria.
**Break the plan:** round 1 - critical: 0 - 10 altos (Ines I-01 a I-04, Vera V-01 a V-06), todos tratados nesta r2 (tabela "Rodada de quebra"): preparo antes do ensaio e token sem regerar; job `vps-kit` no runner Ubuntu; reinícios, retentativa e `apt-mark hold`; volta das memórias para a nativa; regra do modo com prova de uso e extensão até 14 dias; portão 5 sem passar por omissão; vigia a cada 10 min com parada de hora em hora; timeout e teste do AXON fora do ar; export por regra, triagem do Sammy e esquecer por id

Trilha: C (produção, servidor, dado real pessoal). Cadeia: 20261219-axon-fase4. Builder: Dani (G1 item 15). Revisão: Rita. Quebra do plano: Vera + Ines, uma rodada. Planejador: Pietro.
- r1 em 2026-12-08, pelo pedido do Parker e90c4b91; está em `history/plan.r1-48ddc93a.md`.
- r2 em 2026-12-08, pelo pedido do Parker 7d675d2b: correção única depois da quebra.

**Base: `master` 8c88baa63bb8598fd76a80f68979db1b6d7830d3** (#257, Fase 3, squash de 2026-12-09T01:11:49Z).
- Confirmada na r2, em 2026-12-08, com `git ls-remote https://github.com/sammyjdev/axon refs/heads/master`, que dá 8c88baa.
- A árvore de 8c88baa é idêntica à de 7d50701, o head do PR #257 que a Vera leu (tree `ca4845e7`): o código é o mesmo.
- O clone local `repos/axon.git` ainda não tem 8c88baa; o passo 1 do Go faz `fetch` antes.
- Leitura num clone público só leitura do próprio Pietro.

Fontes, sem refazer o discovery:
- `decisions.md` desta pasta: o G1 de 15 itens e as decisões V1 a V4 sobre a quebra;
- `break-ines.md` e `break-vera.md`;
- `Shared/evidence/parker/axon-roadmap-confiabilidade.md`, com a Fase 4 e o "D5 trocar";
- `Shared/discovery/openbot-issues-r2/RESUMO.md` r2: R9 a R11, F-58 a F-79;
- a Fase 3 (`cadeias/20261217-axon-fase3/`);
- a I-01 (`cadeias/20261214-axon-i01-validade/` e o F1 da Rita);
- `Shared/evidence/axon/chain-20261130-axon-slices/slices.md` (fatia 4, D-D) e `Shared/discovery/axon-design/DEFINICAO.md` (D6, 25% livre);
- o backup (`cadeias/20261205-backup-borgbase/`) e a RAM (`cadeias/20261211-openbot-memoria/`).

Tests: atdd. Há decisão gravada: o G1 desta cadeia (decisions.md), resposta literal "recomendação do Parker por delegação".

Gate:
- O CI do PR draft, com todos os jobs verdes. Entram dois jobs novos:
  - `shellcheck`;
  - `vps-kit`: o kit real numa VM Ubuntu 24.04 do GitHub, com systemd, `peer`, borg local e `systemd-analyze verify`.
- Os testes `pg` e o `vps-kit` rodam só no GitHub, nunca na VPS.
- O M3 da S3 (critérios 10 e 11), uma rodada.
- Depois do merge, as etapas G-ops, cada uma com o "go" do Sammy.
- O portão 5, medido no piloto.

## Problem

**O AXON não roda em lugar nenhum de verdade.**
- A VPS não tem Postgres nem Docker (condição do G1, lida em 2026-12-08).
- Nenhum agente usa o AXON.
- O servidor MCP só fala stdio (`src/axon/__main__.py:173-177`, `src/axon/mcp/server.py:750-755`). Então ele rodaria como o usuário do SO de quem o inicia, e aqui todos os agentes são o mesmo usuário, `openbot`.

**O papel do app pode tudo no banco.**
- O CI e o compose usam um superusuário, `axon` (`docker-compose.yml:7`).
- Quem é dono da tabela tira o gatilho, faz `TRUNCATE` e escreve a própria linha de adoção. É o limite que a Fase 3 deixou para a Fase 4 (`cadeias/20261217-axon-fase3/plan.md:423`; F3 da Rita).
- O store aplica migrações sempre que abre (`src/axon/store/opening.py:81-127`).

**A volta completa da 0013 nunca rodou fora do CI, e o kit de servidor nunca rodou em lugar nenhum.**
- A volta é SQL em `docs/storage.md:200-260`. Depois desta fase, qualquer volta é G-ops.
- O caminho real da VPS só seria testado pela primeira vez em produção: `peer`, troca de usuário, credencial do systemd e `ProtectSystem` (I-02 da Ines).

**O backup não cobre o AXON e o restore nunca foi provado.**
- O borg faz cópia da VPS todo dia, mas não há dump do AXON.
- O "D5 trocar" do Sammy pede, antes do piloto, uma prova de restore do backup do próprio AXON, na VPS.

**A I-01 confunde entidade com valor.**
- O número que identifica uma entidade é mascarado como valor (`src/axon/validity/facts.py:59-66`; F1 da Rita).
- `PR #254 waits for Sammy's merge` e `PR #255 waits for Sammy's merge` viram o mesmo fato.

**O AXON não tem forma de memória de agente.**
- As ferramentas de hoje são de código: `axon_search` é substring de resumo de decisão (`server.py:573-592`), e as lições pedem `mistake`/`tell`/`fix` (`server.py:423-505`).
- Não há "guarde", "busque" nem "esqueça", que é o que a instrução do modo "Off" do OpenBot pede a um app de memória (F-74).
- Também não há como esquecer nem exportar, que a fatia 4 pede antes de dado real (D-D; V-06 da Vera).

**Ninguém mediu o AXON no caminho por ferramenta.**
- O 45/20 → 67/7 é offline (F-76).
- O OpenBot não tem gancho antes do turno (F-62), então a busca só acontece se o agente chamar a ferramenta.

**O uso atual de memória da Nora é quase nulo.** Lido em 2026-12-08, só contagens, sem ler texto:
- ela tem 1 memória salva ("You have 1 saved memories; 1 additional"), e nenhuma é essencial;
- nos 2 transcripts dela (até 2026-12-07 e até 2026-12-08) não há chamada a `openbot.search_memories`.

Então a medida de "busca e uso" do R10 tende a sair cega ou com poucos casos. A regra do modo nunca escolhe "substituir" sem prova (V-01, V3). O piloto mede sobretudo três coisas:
- se a Nora usa o AXON quando instruída;
- se há regressão (portão 5);
- se a operação aguenta: restore, parada, rollback e volta.

**Quando isto ficar pronto:**
- A VPS roda Postgres 16 nativo, só por socket e com teto de RAM. O serviço `axon-mcp` roda como o usuário `axon`, com MCP HTTP só em `127.0.0.1:8766`, token e 4 ferramentas de memória.
- O papel do serviço não é dono de nada e não muda partição, origem nem gatilho.
- Há dump diário com manifesto dentro do borg, e uma prova de restore do último arquivo do borg passou antes do piloto.
- A memória importada passou pela triagem do Sammy.
- A Nora usa o AXON por 7 a 14 dias: primeiro completar, depois substituir. Um vigia a cada 10 minutos e um relatório diário, só com números, medem R10, R11 e regressão.
- A parada é checada de hora em hora. No fim, ou numa parada, a volta devolve à memória nativa o que a Nora gravou só no AXON.
- A regra escrita antes do início escolhe o modo; o portão 5 diz se houve regressão. O Sammy aceita o resultado no G3.

## Must never

| Must never | Mechanism | Criterion |
| --- | --- | --- |
| Item fora da partição `personal`, ou dado de cliente ou de empregador, no AXON da VPS | `AXON_PARTITION=personal` fixo na unidade (Fase 3). A guarda da 0013. A triagem do import (G-6): o Sammy lê cada item no terminal, com varredura por termos, e dá o "go" com a frase literal gravada no STATE.md; sem esse "go", nada real entra. O `axon_forget` tira um item. A contagem por partição no relatório diário. Só a Nora tem acesso | 17, 23, 27, 34 |
| Valor de segredo em arquivo, argumento, log, PR ou chat | Postgres só por `peer`, sem senha. O token fica só na credencial cifrada do systemd e no cabeçalho do app, que o Sammy digita. A G-4 nunca gera token se a credencial já existe. O servidor e os scripts nunca imprimem o token. O `vps-kit` gera o próprio token e nunca o imprime | 13, 26, 27, 28 |
| O papel do app mudar partição ou origem, desligar a guarda, apagar em massa ou adotar itens | `axon_app` sem dono, sem `TRUNCATE`, `TRIGGER` nem `INSERT` em `provenance.adoption`. Adoção só pela função `SECURITY DEFINER`, executável só pelo papel de migração. O `axon_forget` apaga uma decisão por vez, só do projeto e da partição do processo | 4, 5, 17 |
| O papel do app rodar DDL, ou migração aplicada pelo serviço | `AXON_MIGRATE_ON_OPEN=0` no serviço (`schema_behind`). Só o `axon db migrate` aplica, como `axon_migrate` com `SET ROLE axon_owner` | 1, 2 |
| Banco real migrado ou serviço no ar antes do ensaio | O `install-axon.sh --stage activate` recusa com exit 3 sem o marcador do ensaio com o mesmo sha de código. O `--stage prepare` não migra nem inicia nada | 8, 26 |
| AXON ou Postgres alcançáveis de fora, ou chamada sem token atendida | Bind só em loopback e token obrigatório (401). `listen_addresses = ''`. O firewall não muda | 12, 13, 27 |
| Apagar dado real fora do pedido: o banco `axon`, os dumps ou a memória nativa da Nora | A volta completa recusa com linha particionada. O ensaio e a prova de restore só aceitam os próprios nomes descartáveis. O rollback não apaga banco, dump, usuário, papel nem pacote. O import e o export nunca tocam a memória do OpenBot. A rotação de dumps apaga o par velho só depois do novo. O `axon_forget` apaga só o id pedido | 7, 8, 17, 20, 23, 29, 30 |
| Texto de memória, de item ou de conversa em trace, relatório, Shared ou chat | O trace guarda hash, tamanho, id e código. O medidor e o vigia gravam só números. O `export-native` escreve texto só num pipe para um arquivo 0600 de `axon`. O `export` da volta escreve texto só num arquivo 0600. Testes com frase-canário | 18, 22, 24, 25, 32, 33 |
| A Nora perder o que gravou só no AXON (fim, parada ou rollback) | A etapa G-13 exporta os itens com origem `nora` desde a G-9 e a Nora os regrava na nativa, antes ou junto da religação da memória nativa. Isso vale na G-11 e na G-12, com contagem conferida | 24 |
| O piloto seguir depois de um critério de parada | O vigia grava o estado a cada 10 min. O `pilot watch` roda de hora em hora e sai com 10. O Parker tira o app da Nora na hora, já testado na G-5. O Sammy tem até 12 h para os passos dele | 34 |
| Escolher "substituir" sem prova de uso, ou o portão 5 passar por omissão | `verdict` só escolhe `substituir` com o controle positivo válido, S ≥ 5 nos dois modos e uso do AXON ≥ 2. `inconclusivo` nunca escolhe `substituir`. O portão 5 fica `pendente` sem a resposta literal do Sammy. A falha do lado do cliente conta como erro | 32, 35 |
| Contar os dias atravessando uma troca de versão do OpenBot, do Postgres ou do Python | O sha256 do `app.asar` é lido por dia (saída 11). Na G-9, `apt-mark hold` nos pacotes do Postgres e do Python; o vigia grava as versões | 27, 34 |
| OOM no `openbot.service` por causa do AXON, ou a RAM livre abaixo da regra da fatia 1 | Tetos: Postgres `MemoryMax=512M`, `axon-mcp` `MemoryMax=256M`. Com o `openbot.service` em 5120M, sobram ≥ 25% de 7,75 GiB no pior caso dos tetos. O vigia lê `memory.events` e `MemAvailable` a cada 10 min; alerta com `high` novo ou abaixo de 25% livre; para com reinício ou `oom_kill` | 27, 34 |
| Uma ferramenta do AXON prender o turno da Nora | `statement_timeout` de 10 s no papel e no pool. Teto de 20 s por chamada de ferramenta (`timeout`). Uma retentativa com conexão nova quando a conexão cai. A G-5 mede o que o OpenBot faz com o AXON parado | 19, 27 |
| Uma decisão sair `[superseded by …]` por causa de outra de entidade diferente | O número de entidade fica na chave; M3 antes de ligar a flag | 9, 10, 11 |
| Prova de restore que passa sem comparar o dado | Manifesto do mesmo snapshot (contagem e md5 das chaves), com controle negativo | 21, 29 |

## External behavior

| Behavior relied on | Verified by | Evidence |
| --- | --- | --- |
| Postgres 16 `peer` pega o usuário do SO pelo kernel, só em conexão local; `map=` com `pg_ident.conf` liga usuário do SO a papel | doc | postgresql.org/docs/16/auth-peer.html e auth-username-maps.html, por Context7 em 2026-12-08. O `vps-kit` (critério 28) roda o caminho real |
| Postgres 16: `GRANT r TO m WITH INHERIT FALSE, SET TRUE` deixa `m` sem os privilégios de `r` até `SET ROLE r` | doc | postgresql.org/docs/16/sql-set-role.html e sql-grant.html, por Context7 em 2026-12-08 |
| Postgres 16: `pg_dump --snapshot=<id>` usa o snapshot de `pg_export_snapshot()`, válido enquanto a transação que o exportou está aberta | doc | postgresql.org/docs/16/app-pgdump.html e functions-admin.html, por Context7 em 2026-12-08 |
| Postgres 16: só o dono ou um superusuário roda `ALTER TABLE ... DISABLE TRIGGER` e `DROP`; `session_replication_role` é só de superusuário | doc | postgresql.org/docs/16/sql-altertable.html, por Context7 (Fase 3). O critério 4 prova cada recusa |
| `pg_restore` de um `pg_dump -Fc` cria gatilhos e chaves depois de carregar os dados (seção post-data) | doc | postgresql.org/docs/16/app-pgdump.html e app-pgrestore.html (`--section`), por Context7 em 2026-12-08. O critério 21 prova no CI |
| systemd 255: `LoadCredentialEncrypted=<nome>` procura `/etc/credstore.encrypted/<nome>`; `%d` aponta para o diretório da credencial. Sem TPM, o `systemd-creds` usa a chave do host criada no primeiro uso | doc | systemd `docs/CREDENTIALS.md` e `man/systemd-creds.xml`, por Context7 em 2026-12-08. A VPS não tem TPM nem `credential.secret` ainda (Ines, 2026-12-08) |
| `borgmatic.timer` roda entre 00:00 e 03:00 UTC; o servidor está em UTC | production | `/lib/systemd/system/borgmatic.timer` e `/etc/timezone`, lidos em 2026-12-08 |
| borgmatic 1.8.3 tem `config validate`, `list --archive latest` e `extract --archive latest --path <sem barra> --destination <dir>` | doc | borgmatic `docs/how-to/extract-a-backup.md` por Context7 (1.8.14) em 2026-12-08, e conferido para a 1.8.3 pela Ines em 2026-12-08 |
| SDK MCP 2.x: streamable HTTP com `stateless_http=True` não guarda sessão no processo, então um reinício do servidor não deixa o cliente com `404 Session not found`. A proteção de DNS rebinding é padrão para localhost | doc | modelcontextprotocol/python-sdk v2.0.0, `docs/run/deploy.md` e `docs/migration.md` (Pietro), `troubleshooting.md` e `run/legacy-clients.md` (Ines), por Context7 em 2026-12-08 |
| OpenBot: o switch "OpenBot memory" fica nas configurações do agente > Advanced. Desligado, o agente não lê nem grava memória do OpenBot. Só o usuário muda | production | `openbot.show_setting` nesta VPS, 2026-12-08 |
| OpenBot: as memórias salvas entram no prompt num bloco `<openbot_saved_memories>` com a lista JSON (`id`, `text`, `origin`) das essenciais e a linha "You have N saved memories; M additional entries are available through search" | production | O prompt do próprio Pietro, e as contagens dos transcripts da Nora (`You have 1 saved memories; 1 additional`), lidas em 2026-12-08 sem ler texto. É formato interno, sem contrato: o `export-native` sai com 4 se a contagem não fechar |
| OpenBot 0.84.0, modo "Off": a instrução embutida manda buscar e gravar num app MCP de memória; a revisão nativa não grava | doc | F-74 e F-75 do RESUMO r2 (código do fornecedor; F-75 não testado) |
| OpenBot: servidor MCP `http` com cabeçalhos e acesso por agente em Marketplace, Apps | production | `openbot.list_mcp_servers` nesta VPS, 2026-12-08 |
| O cliente MCP do OpenBot alcança `http://127.0.0.1:8766/mcp` com o cabeçalho `Authorization`. Com o AXON parado, a chamada volta com erro em até 60 s e o turno segue. O Parker consegue desligar o app com `openbot.save_mcp_server` | assumed | Não dá para testar antes da instalação. A G-5 testa os três; se algum falhar, o piloto não começa (Q6, blocks go-live) |
| A versão do OpenBot está presa pelo drop-in `50-openbot-pin.conf` | production | `/etc/systemd/system/openbot-update.timer.d/50-openbot-pin.conf`, lido em 2026-12-08 |
| As atualizações automáticas do Ubuntu estão ligadas para `noble` e `noble-security`, sem lista de exclusão | production | `/etc/apt/apt.conf.d/20auto-upgrades`, `50unattended-upgrades` e `99openbot-p2-auto-upgrades`, lidos pela Ines em 2026-12-08 |
| Os turnos da Nora ficam em JSONL em `/var/lib/openbot/.claude/projects/-var-lib-openbot-OpenBot-Agents-agent-141beb97-a995-4c68-af69-623ab81cd7ed/`, com `tool_use` com nome (`mcp__<servidor>__<ferramenta>`) e `tool_result` | production | Listagem e contagem de nomes de ferramenta (2 sessões), 2026-12-08. O dia 0 confere em dado real (critério 32, saída 12) |
| `memory.events`, `memory.current` e `memory.peak` do cgroup de cada serviço são legíveis; o cgroup é recriado quando o serviço reinicia, e os contadores voltam a zero | production | `/sys/fs/cgroup/system.slice/openbot.service/memory.*`, lidos em 2026-12-08 (kernel 6.8). Que zera no reinício é conhecimento, não relido: por isso o vigia grava o `InvocationID` e o `NRestarts` |
| A VM `ubuntu-24.04` do GitHub Actions roda systemd e dá `sudo` sem senha, então instala pacotes e unidades | vendor support | Documentação dos runners hospedados do GitHub, citada pela Ines (break-ines.md, I-02), 2026-12-08. O primeiro push do PR prova |

## Shape

**O que é reusado:**
- o escopo e a guarda da Fase 3: `require_scope`, `provenance.process_session`, `guard_item`, a 0013 e as duas voltas;
- `apply_pg_migrations` e `refuse_newer_schema`;
- o repositório de decisões e o rótulo de validade da I-01;
- o `traced_tool` e o trace em JSONL;
- o borg e o borgmatic da VPS;
- o `measure_m3.py` de `poc/axon-i01` (3ee3511) e o `m3-final2` congelado.

**Onde ficam as regras:**
- O que decide fica onde o `pytest` alcança: SQL e testes `pg`, `axon.validity`, módulos de `src/axon/` e `benchmarks/pilot/` com transcripts sintéticos.
- O que é de servidor fica em `deploy/vps/` e roda de verdade no `vps-kit`.

**O caminho, passo a passo:**
1. Um turno da Nora, no OpenBot (exists), chama uma ferramenta do app `axon`. O cliente MCP (exists) faz `POST /mcp` em `127.0.0.1:8766` com `Authorization: Bearer`. O `axon serve --transport http` (door 4) confere o token, sem sessão guardada.
2. O perfil `--tools memory` (door 4) expõe `axon_recall`, `axon_remember`, `axon_forget` e `axon_health`, com teto de 20 s por chamada. O `traced_tool` (exists) grava só hash, id e código em `/var/lib/axon/data/trace/records.jsonl`.
3. As ferramentas (door 5) chegam ao repositório de decisões (exists) com `require_scope` (exists). Ele fala com o banco `axon` (door 1) pelo socket, como `axon_app` (door 2), com `statement_timeout` e uma retentativa. A guarda (exists) recusa o resto, e o `axon.validity` (exists) põe o rótulo quando a flag está ligada.
4. O `axon db migrate` (new) roda como `axon_migrate` com `SET ROLE axon_owner` (door 2) e aplica `pg_migrations` (exists), a `0014_adopt_definer.sql` (door 3) e o `grants.sql` (new).
5. O `axon-dump.timer` (door 6) roda o `axon db dump` (new) às 23:30 UTC, para `/var/backups/axon`. O borgmatic (exists) leva a pasta ao BorgBase (exists).
6. O `restore-proof.sh` (new) extrai do último arquivo com o borgmatic (exists), restaura em `axon_restore_test` com o `pg_restore` (exists), compara com o `axon db verify-restore` (new) e apaga o banco descartável.
7. O `axon openbot export-native` (new) lê dos transcripts da Nora (exists) a lista literal das memórias. A triagem e o `axon import openbot-memories` (new) gravam no projeto `openbot-nora` (door 5).
8. O `axon-watch.timer` (new) grava a cada 10 min o estado dos 3 serviços e a RAM em `/var/lib/axon/reports`.
9. As rotinas da Dani rodam o medidor `benchmarks.pilot` (new): `watch` de hora em hora e `daily` às 01:00 BRT. Ele lê transcripts, trace, relatórios do vigia e do dump e o sha do `app.asar`, escreve `piloto/` e avisa o Parker numa parada.
10. Na volta (G-13), o `axon export openbot-memories` (new) escreve num arquivo 0600 os itens de origem `nora`, e a Nora os regrava na nativa.

```mermaid
flowchart TD
    N["1. turno da Nora: OpenBot (exists), cliente MCP (exists)"] -->|"POST /mcp + Bearer"| S["1. axon serve --transport http (door 4): token, stateless, 127.0.0.1:8766"]
    S --> P["2. perfil --tools memory (door 4): axon_recall, axon_remember, axon_forget, axon_health; teto 20 s"]
    P --> T["2. traced_tool (exists): trace só hash"]
    T --> TR[("2. /var/lib/axon/data/trace/records.jsonl (new)")]
    T --> M["3. ferramentas de memória (door 5), projeto openbot-nora"]
    M --> R["3. repositório de decisões (exists) + require_scope (exists) + axon.validity (exists)"]
    R -->|"socket, peer, axon_app (door 2), statement_timeout, 1 retentativa"| DB[("1. banco axon, Postgres 16 (door 1) + guarda (exists)")]
    MG["4. axon db migrate (new): axon_migrate, SET ROLE axon_owner (door 2)"] --> PM["4. pg_migrations (exists) + 0014_adopt_definer (door 3) + grants.sql (new)"]
    PM --> DB
    TM["5. axon-dump.timer (door 6) 23:30 UTC"] --> DU["5. axon db dump (new): snapshot, manifesto, pg_dump -Fc"]
    DB --> DU
    DU --> BK[("5. /var/backups/axon (door 6) + /var/lib/axon/reports (new)")]
    BK --> BM["5. borgmatic (exists) 00:00-03:00 UTC -> BorgBase (exists)"]
    BM --> RP["6. restore-proof.sh (new): borgmatic extract, pg_restore (exists), axon db verify-restore (new)"]
    RP --> RT[("6. axon_restore_test (new), apagado no fim")]
    TX[("7. transcripts da Nora (exists)")] --> EN["7. axon openbot export-native (new): lista literal, contagem conferida"]
    EN --> IM["7. triagem do Sammy + axon import openbot-memories (new) -> projeto openbot-nora (door 5)"]
    IM --> R
    WT["8. axon-watch.timer (new) a cada 10 min: serviços, cgroups, RAM, versões"] --> BK
    RO["9. rotinas da Dani: benchmarks.pilot watch (1 h) e daily (01:00 BRT) (new)"] --> RD["9. lê transcripts (exists), trace, relatórios, app.asar"]
    TX --> RD
    TR --> RD
    BK --> RD
    RD --> OUT[("9. piloto/dia-NN.json e .md (new); parada -> Parker")]
    DB --> EX["10. axon export openbot-memories (new): arquivo 0600"]
    EX --> NV["10. a Nora regrava na memória nativa (OpenBot, exists)"]
```

**Changes underneath**

| Front | What changes |
| --- | --- |
| domain | "Memória de agente" passa a ser uma decisão `active` do projeto `openbot-<agente>`, na partição do processo. "Esquecer" passa a ser apagar essa decisão. "Mesmo fato" (I-01) muda: o número de entidade fica na chave. Hoje decidem por isso `validity/table.py:90-96`, `recall/validity_labels.py` e o `measure_m3.py` da PoC. "Partição" e "origem" não mudam |
| stored data | A 0014 só cria a função `provenance.adopt_legacy`, sem tocar em linha. As permissões entram só onde `AXON_APP_ROLE` existe, isto é, na VPS e no `vps-kit`. Na VPS, o banco `axon` nasce vazio e recebe as memórias triadas da Nora e o que ela gravar. O `axon_forget` apaga uma linha de `decisions`; nenhuma chave estrangeira aponta para `decisions` em 8c88baa (as FKs são de `consolidation.act` e `provenance.process_session`). O trace novo não guarda `error_msg` |
| readers | O texto rotulado de `recall_context`, `axon_search` e `.axon/context.md` com a flag ligada. As 4 ferramentas novas da Nora. O medidor do piloto. `observability/gain.py` e `compression_telemetry.py` não leem `error_msg`; só `traced_tool.py` o usa |
| shared code | `traced_tool` (`observability/traced_tool.py:335, 355, 375`: sai o `error_msg`), usado por todas as ferramentas de `mcp/server.py`. `Store(migrate=...)` e `open_process_store` (`store/opening.py:81-127, 247-262`), usados em `mcp/server.py:51` e `__main__.py:376, 416, 494`. Os pools do asyncpg (`pg_decision_repository.py:94`, `pg_session_repository.py:145`, `pg_activity_repository.py:109`) ganham `statement_timeout` quando a variável existe e uma retentativa com conexão nova; sem a variável, ficam como hoje. `fact_of` (`validity/facts.py:86`), usado em `validity/table.py:29, 90, 96`, `validity/__init__.py:8` e na PoC. `axon serve` sem opção continua stdio. `adopt` (`store/adoption.py:118-170`) chama a função `SECURITY DEFINER` quando `AXON_OWNER_ROLE` existe |

```mermaid
erDiagram
    PROCESS_SESSION ||--o{ DECISION : "origin_session (FK)"
    ADOPTION ||--o{ DECISION : "adopt_legacy (0014), só pelo papel de migração"
    MANIFEST ||--|| DUMP : "mesmo snapshot"
    DUMP }o--|| DECISION : "copia todas as tabelas"
    WATCH_SAMPLE }o--|| SERVICE : "a cada 10 min, só números"
```

New:
- a função `provenance.adopt_legacy` (door 3), os papéis e os usuários do SO (door 2) e o banco `axon` na VPS (door 1);
- o par dump + manifesto (door 6);
- as decisões do projeto `openbot-nora` (door 5);
- as linhas do vigia em `reports/watch-<data>.jsonl`, que são arquivo e não tabela.

Nenhuma tabela ou coluna nova.

```mermaid
stateDiagram-v2
    [*] --> preparado : G-1, G-2, G-2b (prepare, sem migrar)
    preparado --> ensaiado : G-3 REHEARSAL PASS 10/10 (marcador)
    ensaiado --> instalado : G-4 activate, G-5 app + teste de falha
    instalado --> com_dados : G-6 export literal, triagem do Sammy, import
    com_dados --> restore_ok : G-7 dump + borg, G-8 RESTORE PROOF PASS
    restore_ok --> completar : G-9 (domingo), dia 1 segunda 00:00 BRT
    completar --> substituir : G-10, switch quando S >= 5 (mín. 3 dias, máx. dia 7)
    substituir --> fim : S >= 5 (mín. 4 dias) ou teto do dia 14
    fim --> volta : G-11 + G-13, memória nativa religada
    volta --> [*] : G3 em até 3 dias
    completar --> parado : critério de parada
    substituir --> parado : critério de parada
    parado --> rollback : G-12 + G-13
    rollback --> [*]
    completar --> completar : troca do app.asar, volta ao dia 1
    substituir --> completar : troca do app.asar, volta ao dia 1
```

## Surface

| Route | In | Out | Status | Who |
| --- | --- | --- | --- | --- |
| `POST /mcp` e `GET /mcp` em `http://127.0.0.1:8766` (new, MCP streamable HTTP, stateless) | `Authorization: Bearer` com o token; JSON-RPC do MCP; só `axon_recall(query, limit)`, `axon_remember(text)`, `axon_forget(id)` e `axon_health()` | o texto da ferramenta; erro em texto com o código (`schema_behind`, `partition_missing`, `empty_text`, `not_found`, `timeout`, `unknown_tool`) | `200`; `401` `{"error": "unauthorized"}` sem token ou com token errado; `421` com `Host` fora de `127.0.0.1:8766` e `localhost:8766`; `403` com `Origin` de fora | o cliente MCP do OpenBot com o token, com acesso só da Nora (e do Parker só no teste da G-5, só `axon_health`); os outros recebem 401 |

**Fora de HTTP, o contrato é:**
- **CLI `axon serve`:** `axon serve --transport http --host --port --tools memory`.
- **CLI `axon db`:**
  - `migrate` e `status`;
  - `way-back 0014|0013 [--read-only|--full] --database`;
  - `dump --out`;
  - `verify-restore --manifest --database`.
- **CLI de memória e piloto:**
  - `axon forget --project --id`;
  - `axon openbot export-native --transcripts`;
  - `axon import openbot-memories --agent [--check --terms] [--exclude-id]`;
  - `axon export openbot-memories --agent --origin --since --out`;
  - `axon pilot r11 --project`;
  - `python -m benchmarks.pilot watch|daily|verdict`.
- **Kit de servidor:** os scripts de `deploy/vps/`, com `install-axon.sh --stage prepare|activate`.
- **Variáveis:** `AXON_MIGRATE_ON_OPEN`, `AXON_OWNER_ROLE`, `AXON_APP_ROLE`, `AXON_MCP_TOKEN_FILE`, `AXON_STATEMENT_TIMEOUT_MS` e `AXON_TOOL_TIMEOUT_S`.
- **A linha do AGENTS.md da Nora**, descrita na seção Piloto.

## Landing

| One-way door | Literal shape | Alternative rejected |
| --- | --- | --- |
| 1. Postgres 16 na VPS e o banco real `axon` (0001 a 0014) | `apt-get install -y postgresql-16 postgresql-16-pgvector`: 16.16 e 0.6.0, as versões lidas no G1. A extensão `vector` nunca é criada. O cluster `16/main` tem `listen_addresses = ''`, `shared_buffers = 128MB`, `max_connections = 20` e `work_mem = 4MB` em `conf.d`. O drop-in tem `MemoryHigh=384M` e `MemoryMax=512M`; é o valor final do "~768 MB" do G1, baixado para fechar os 25% livres da fatia 1 (V-03). `CREATE DATABASE axon OWNER axon_owner` | A) Docker, rejeitado pelo G1 item 3. B) Embutido ou SQLite, rejeitado: o backend único é o Postgres (dec-121). C) TCP com senha, rejeitado: seria um segredo em arquivo |
| 2. Usuários do SO e papéis do banco | Usuários de sistema `axon` e `axon-migrate`, sem shell. `axon_owner NOLOGIN`, dono de tudo. `axon_migrate LOGIN`, com `GRANT axon_owner TO axon_migrate WITH INHERIT FALSE, SET TRUE`. `axon_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS`, com `ALTER ROLE axon_app SET statement_timeout = '10s'`. Nenhum tem senha. `pg_ident.conf`: `axon axon axon_app` e `axon axon-migrate axon_migrate`. `pg_hba.conf`: `local axon,axon_rehearsal,axon_restore_test axon_app,axon_migrate peer map=axon` antes das linhas padrão. Os bancos descartáveis são criados e apagados pelo usuário do SO `postgres` | A) Um superusuário, rejeitado: o limite da Fase 3. B) RLS, rejeitada: o dono a ignora. C) O usuário `axon` com os dois papéis, rejeitado: o serviço ganharia poder de dono |
| 3. Migração `0014_adopt_definer.sql` | `provenance.adopt_legacy(p_partition text, p_project text, p_unscoped boolean, p_adoption_id uuid, p_os_user text, p_tty text) RETURNS jsonb`, `SECURITY DEFINER`, `SET search_path = pg_catalog, provenance, public`, com `REVOKE ALL ... FROM PUBLIC`. O `EXECUTE` vai só ao papel de migração. Volta: `axon db way-back 0014` | A) GUC de adoção, rejeitado na Fase 3 (C-02). B) `INSERT` em `adoption` para o app, rejeitado: mantém o limite |
| 4. Contrato do MCP HTTP | `http://127.0.0.1:8766/mcp`, `Authorization: Bearer <token>`, stateless, com o perfil `memory` de 4 ferramentas e as linhas dos critérios 15 a 17. O token fica em `/etc/credstore.encrypted/axon-mcp-token` (`LoadCredentialEncrypted`), gerado uma vez só, e no cabeçalho do app `axon`. A rotação é uma G-ops própria em `docs/DEPLOY-VPS.md`. A decisão da Ines: fica como está (break-ines.md) | A) stdio, rejeitado: rodaria como `openbot`, o usuário de todos os agentes. B) Bind fora do loopback, rejeitado. C) Sem token, rejeitado. D) Token em `/etc/axon/axon.env`, rejeitado: segredo em claro. E) Sessão guardada no processo, rejeitado: um reinício dá 404 ao cliente (I-03) |
| 5. Memória de agente como decisão do projeto `openbot-<agente>` | `axon_remember` grava uma decisão `active`, `repo='openbot-nora'`, `personal`, `origin_agent='nora'`. O import grava com `origin_agent='import-openbot'` e `source_session='openbot-memory:<id>'`. `axon_forget` e `axon forget` apagam a linha; dos dumps ela some em 7 dias, e do borg ao fim da retenção 7/4/6 (até cerca de 6 meses), o que fica escrito em `docs/RELIABILITY.md` | A) Lições, rejeitadas: forma e radical de código em inglês. B) Tabela `memory` nova, rejeitada: migração a mais, e o rótulo da I-01 só vale para decisões. C) Esquecer marcando status, rejeitado: o item continuaria no banco, e a fatia 4 pede que "não volta por nenhuma ferramenta" |
| 6. Backup do AXON | `axon-dump.timer`: `OnCalendar=*-*-* 23:30:00 UTC`, `Persistent=true`, `User=axon`. Pares `/var/backups/axon/axon-<UTC>.dump` e `.manifest.json`, guardando os 7 mais novos. `/var/backups/axon` entra em `source_directories` do borgmatic (G-7) | A) Gancho `postgresql_databases` do borgmatic, rejeitado: dump como superusuário, sem manifesto. B) Dump na hora do borg, rejeitado: corrida com o atraso aleatório |

- O resto é reversível:
  - a chave da I-01, que é calculada;
  - o perfil de ferramentas, as variáveis, o vigia, o medidor e o trace sem `error_msg`, que saem com um revert;
  - o `apt-mark hold`, desfeito com `unhold`;
  - a configuração da Nora, desfeita pela G-12 e pela G-13.

**Heavy loads:** 2 cargas na VPS, uma por vez, sob `locks/pesado-ok` nesta pasta, fora das janelas de `Shared/evidence/openbot-memoria/janelas-excluir.md` e depois do fim da medição de 48 h da 20261211:
- (1) o ensaio da migração em `axon_rehearsal` (G-3);
- (2) a prova de restore em `axon_restore_test` (G-8).

Ambas rodam no Postgres da VPS, com teto de 512 MiB e banco de no máximo algumas centenas de linhas. O Sammy as roda como G-ops. O Parker cria e apaga o lock e a linha da janela. A Dani não roda carga na VPS:
- o M3 da S3 é Python leve;
- os testes `pg` e o `vps-kit` rodam no GitHub;
- o vigia e o medidor são leituras de arquivo de poucos KB.

**If a measured gate fails:** são três portões medidos, e cada um tem uma correção na regra que o critério nomeia, uma final nova uma vez, e a segunda falha vai ao Parker.
- **M3 da S3 (critérios 10 e 11):** uma correção na regra do critério 9 e uma final nova, com moldes novos da Vera e a semente `m3-entnum-20261219-b`, rodada uma vez. Uma segunda falha para o build e vai ao Parker.
- **Prova de restore (G-8, critérios 20, 21 e 29):** uma correção no código do critério que falhou, revisada pela Rita. Depois do merge do Sammy, G-7 e G-8 rodam uma vez. Uma segunda falha vai ao Parker, e o piloto não começa.
- **Portão 5:** uma correção na regra do critério que falhou e um piloto novo (7 a 14 dias), rodado uma vez. Uma segunda falha vai ao Parker, e o Sammy decide.

## Criteria

### S1: o serviço não tem poder de dono; a migração roda só pelo papel de migração (P1)

O app perde o DDL e os atalhos de dono. A migração e a adoção passam pelo papel de migração.

**Acceptance Criteria**

1. WHEN `axon db migrate` runs with `AXON_OWNER_ROLE` set THEN it SHALL `SET ROLE` to that role before the first file and apply the pending files of `migrations/pg/` in order (0014 included) with `apply_pg_migrations`. Every table, function, trigger and schema created SHALL be owned by that role. WHERE `AXON_OWNER_ROLE` is unset it SHALL run as the login role, as today.
2. WHERE `AXON_MIGRATE_ON_OPEN=0` the store SHALL open without DDL, and IF a migration is pending THEN it SHALL refuse with `schema_behind` (CLI exit 2; MCP error text) and write nothing. With the variable unset it SHALL migrate as today, and no existing test SHALL change.
3. WHEN `axon db migrate` finishes with `AXON_APP_ROLE` set THEN it SHALL apply `src/axon/store/migrations/grants.sql` idempotently, granting to that role:
   - `SELECT, INSERT, UPDATE, DELETE` on the tables of `public` and `consolidation` except `schema_version`;
   - `SELECT` on `schema_version`, `provenance.adoption` and `provenance.applied`;
   - `INSERT, SELECT` on `provenance.process_session`;
   - `USAGE` on the three schemas, and `USAGE, SELECT` on their sequences, since the dump runs as this role;
   - `EXECUTE` on `provenance.adopt_legacy` only to the login role that ran the migration.

   It SHALL grant no `TRUNCATE`, `REFERENCES`, `TRIGGER`, `CREATE` or membership. `axon db status` SHALL print the applied and pending versions and each missing grant, and exit 0 with none missing, 3 otherwise.
4. IF a session logged in as the app role tries any of these THEN Postgres SHALL refuse with 42501 and change nothing, each in its own test:
   - an UPDATE of `identity_partition` or an `origin_*` column;
   - `ALTER TABLE decisions DISABLE TRIGGER ALL`;
   - `SET session_replication_role = replica`;
   - `TRUNCATE decisions`;
   - `INSERT INTO provenance.adoption`;
   - `DROP FUNCTION provenance.guard_item`;
   - `CREATE TABLE public.x (i int)`;
   - `SET ROLE axon_owner`.

   A positive control in the same session SHALL INSERT and SELECT one item of its partition. The test password SHALL exist only inside the test container.
5. The adoption of legacy rows SHALL go through `provenance.adopt_legacy` only (door 3). WHERE `AXON_OWNER_ROLE` is set `axon partition adopt-legacy` SHALL call it, and the app role calling it SHALL get 42501. The Fase 3 adoption rules and tests SHALL hold unchanged.

### S2: a volta completa vira comando; o ensaio roda pelo caminho real (P1)

**Acceptance Criteria**

6. WHEN `axon db way-back 0014 --database <d>` runs as the migrate role THEN it SHALL drop `provenance.adopt_legacy` and delete its `schema_version` row in one transaction. The count and sha256 of each item table SHALL be equal before and after.
7. WHEN `axon db way-back 0013 --read-only` or `--full` runs THEN it SHALL run that block of `docs/storage.md` in one transaction. IF `--full` finds a row with `identity_partition` not NULL THEN it SHALL exit 4 with `full_way_back_refused <table> <n>` and change nothing.
   - Both SHALL exit 3 before connecting when `--database` differs from the DSN's database.
   - With 0014 applied, `0013` SHALL exit 5 with `way_back_order`.
8. WHEN `deploy/vps/rehearse-migration.sh --lock <path>` runs as root THEN it SHALL create `axon_rehearsal` owned by `axon_owner` as the OS user `postgres`. It SHALL run these 10 steps through `peer` (`axon-migrate` → `axon_migrate`, `axon` → `axon_app`), printing `PASS <step>` or `FAIL <step> <code>` for each:
   - step 1: migrate;
   - step 2: the 8 refusals of criterion 4, with the control;
   - step 3: `db status` with no missing grant;
   - step 4: `way-back 0014`;
   - step 5: `way-back 0013 --full`;
   - step 6: migrate again;
   - step 7: one INSERT as the app role in `personal`;
   - step 8: `--full` refused with exit 4;
   - step 9: `--read-only`;
   - step 10: an app INSERT refused with 42501.

   Only with `REHEARSAL PASS 10/10` SHALL it drop `axon_rehearsal` as `postgres` and write `/var/lib/axon/.rehearsal-pass` with the `git rev-parse HEAD` of `/opt/axon/src`. On a FAIL it SHALL keep the database and print the `dropdb` command.
   - IF `<path>` does not exist, or the database name is not `axon_rehearsal`, THEN it SHALL exit 3 before any connection.
   - The `vps-kit` job (criterion 28) SHALL run this same script, with no other runner.

### S3: I-01: número que identifica entidade deixa de ser valor (P1)

**Acceptance Criteria**

9. The fact key of `validity/facts.py` SHALL keep a number as a word when it comes right after `#`, or after one of these words, after `fold` and with one space at most: `pr`, `issue`, `fase`, `phase`, `porta`, `port`, `slice`, `fatia`, `item`, `passo`, `step`, `rodada`, `round`, `versao`, `version`, `dec`, `adr`. Every other number SHALL stay a value.
   - `PR #254 waits for Sammy's merge` × `PR #255 waits for Sammy's merge` → different keys.
   - `Fase 0 done` × `Fase 1 done` → different keys.
   - `port 5432` × `port 55432` → different keys.
   - `timeout 30 s` × `timeout 60 s` → same key, different values.
   - `5 replicas` × `7 replicas` → same key.
   - `#254` at the start of the text → a word.
10. WHEN `measure_m3.py` (`poc/axon-i01`, 3ee3511) runs once on the frozen `m3-final2` (360 cases; sha in `m3-final.manifest.json`) against the new rules commit THEN every Q4 gate of the I-01 plan SHALL hold, with Wilson 95% lower bounds:
    - precision of superseded ≥ 0.90 and of in-conflict ≥ 0.85;
    - recall of both ≥ 0.75;
    - "current" in an unsignalled pair = 0;
    - false positives ≤ 0.05 per negative type.
11. WHEN the class `neg-entity-num` (≥ 50 cases, templates by Vera written after the rules commit, seed `m3-entnum-20261219`) is measured once THEN the same-fact rate SHALL be ≤ 0.05. The rules sha, the templates sha256 and the date SHALL be in STATE.md before the run.

### S4: MCP por HTTP local, com token e sem sessão; 4 ferramentas de memória; timeouts; trace só hash (P1)

**Acceptance Criteria**

12. WHEN `axon serve --transport http --host <h> --port <p>` starts THEN it SHALL serve MCP streamable HTTP in stateless mode on `<h>:<p>`, path `/mcp`, keeping no session between requests. With no `--transport` it SHALL stay stdio.
    - IF `<h>` is not loopback THEN exit 1 before binding (`refusing non-loopback host`).
    - The token SHALL be the content of `AXON_MCP_TOKEN_FILE` with surrounding whitespace removed. IF the file is unset or unreadable, or the token is shorter than 32 characters, THEN exit 1 before binding (`mcp_token_missing`).
13. IF a request to `/mcp` has no `Authorization: Bearer` header, or a token that differs from the file's (constant-time compare), THEN the server SHALL answer `401` `{"error": "unauthorized"}` and run no tool. The token SHALL never appear in stdout, stderr, the trace or an error text (canary test).
14. WHERE `--tools memory` is given the server SHALL list exactly `axon_recall`, `axon_remember`, `axon_forget` and `axon_health`. A call to another tool name SHALL fail with `unknown_tool`.
15. WHEN `axon_remember(text)` is called THEN it SHALL store one decision in the project `openbot-<AXON_AGENT>`, status `active`, with the process partition and origin, and the text as received, up to `SUMMARY_MAX_LEN`, with no model in the path (D6). It SHALL return `remembered <id>`.
    - IF the same text after `fold` already exists in that project and partition THEN it SHALL store nothing and return `already remembered <id>`.
    - IF the text is empty after `strip` THEN it SHALL return `empty_text`.
16. WHEN `axon_recall(query, limit=5)` is called THEN it SHALL return at most `limit` (1 to 20) decisions of the project `openbot-<AXON_AGENT>` in the process partition that share at least one word of 3+ characters with the query after `fold`. The order SHALL be: more distinct query words first, then newer, then id. Each line SHALL be `- <id> (<YYYY-MM-DD>): <text>`, with the I-01 label before the text when the flag is on. With no match it SHALL return `no memories matching`.
    - `horario digest` → finds `Digest diário às 09:00 (horário de Brasília)`.
    - The same query twice → the same lines in the same order.
17. WHEN `axon_forget(id)` or `axon forget --project <p> --id <id>` runs THEN it SHALL delete that one decision only if it is in the project `openbot-<AXON_AGENT>` (or `<p>`) and the process partition, and return `forgotten <id>`. Otherwise it SHALL return `not_found`, change nothing and not say whether the id exists elsewhere.
    - After a forget, `axon_recall`, `axon export openbot-memories` and the next `axon db dump` manifest SHALL not hold that id.
18. WHEN an MCP tool call ends THEN its trace line SHALL hold only:
    - time, tool, `ok` and latency in ms;
    - the sha8 and length of each text argument;
    - the ids and count returned;
    - on failure, the exception type and a closed error code.

    There SHALL be no `error_msg`. A canary string in a query, an item and an exception SHALL appear in no trace line.
19. WHERE `AXON_STATEMENT_TIMEOUT_MS` is set every pool connection SHALL `SET statement_timeout` to it, and WHERE `AXON_TOOL_TIMEOUT_S` is set every tool call SHALL be bounded by it. Either limit SHALL end the call with the code `timeout`.
    - IF a pooled connection is dead (`ConnectionDoesNotExistError`, `InterfaceError`) THEN the store SHALL retry that call once on a new connection.
    - CI: `pg_sleep(2)` with a 500 ms limit → `timeout`. `pg_terminate_backend` of every pool connection, then a call → succeeds. Variables unset → behavior as today.

### S5: dump, restore, export literal, triagem, import, volta e R11 (P1)

**Acceptance Criteria**

20. WHEN `axon db dump --out <dir>` runs THEN it SHALL, in one REPEATABLE READ transaction kept open until `pg_dump` ends:
    - export the snapshot;
    - write `<dir>/axon-<UTC>.manifest.json` with, per table of `public`, `consolidation` and `provenance`, the row count and the md5 of the primary keys in order, plus per item table the count per `identity_partition`;
    - run `pg_dump -Fc --snapshot=<id>` to `<dir>/axon-<UTC>.dump` and record its sha256;
    - write the per-partition counts and the R11 counts of criterion 25 to `/var/lib/axon/reports/daily-<UTC date>.json`.

    It SHALL keep the 7 newest pairs and delete an older pair only after the new one is complete. IF `pg_dump` fails THEN it SHALL delete the partial file, keep the old pairs and exit 1.
21. WHEN `axon db verify-restore --manifest <m> --database axon_restore_test` runs THEN it SHALL recompute the manifest, exit 0 with `RESTORE MATCH <n> tables` only when every count and md5 is equal, and otherwise exit 1 naming each table that differs. IF the name is not `axon_restore_test` THEN it SHALL exit 3 before connecting.
    - CI: a seeded database (three partitions, legacy rows, one adoption row) is dumped as the app role and restored as the migrate role with `pg_restore --exit-on-error --role=<owner role>` → `RESTORE MATCH`, with every object owned by the owner role. One row deleted after the restore → exit 1 naming that table.
22. WHEN `axon openbot export-native --transcripts <dir>` runs THEN it SHALL read, from the newest transcript file:
    - the literal JSON of the last `<openbot_saved_memories>` block;
    - the literal results of `openbot.search_memories` tool calls after it.

    It SHALL merge them by id and write JSONL `{"id", "text", "created_at"}` (`created_at` may be null) to stdout. To stderr it SHALL print only `exported <n> of <N>`, where N is the total in "You have N saved memories".
    - IF n ≠ N, or the block is missing, THEN it SHALL exit 4 with `partial_export` and write nothing to stdout.
    - It SHALL never write text to stderr, and it SHALL not connect to the database.
    - Tests use synthetic transcripts in the format of the External behavior row.
23. WHEN `axon import openbot-memories --agent <a> <file.jsonl>` runs with `AXON_AGENT=import-openbot` THEN, per line, it SHALL store one decision in `openbot-<a>`: status `active`, origin `import-openbot`, `source_session` `openbot-memory:<id>`, and `created_at` (null → now). It SHALL print only `imported <n>, skipped <m>, refused <k>` and the id and sha8 per item.
    - A second run SHALL import 0.
    - `--exclude-id <id>` (repeatable) SHALL leave that item out.
    - WHEN `--check --terms <file>...` is given THEN it SHALL write nothing to the database. It SHALL print each item's id, sha8 and text to the terminal, and `MATCH <id> <term>` for each item that holds a term of the files as a whole word after `fold`.
    - The repo SHALL ship only `deploy/vps/triagem-termos.txt` with generic words (`cliente`, `client`, `empregador`, `employer`, `contrato`, `contract`, `salario`, `salary`, `cnpj`, `nda`, `confidencial`, `confidential`, `fatura`, `invoice`). Names stay in `/etc/axon/triagem-termos.local`, written by the Sammy.
    - IF `AXON_AGENT` is not `import-openbot` THEN it SHALL refuse with `wrong_origin`. It SHALL never touch the OpenBot memory.
24. WHEN `axon export openbot-memories --agent <a> --origin <o> --since <ts> --out <file>` runs THEN it SHALL write to `<file>`, created with mode 0600, JSONL `{"id", "text", "created_at"}` of the decisions of `openbot-<a>` with `origin_agent = <o>` created at or after `<ts>`, oldest first. It SHALL print only `exported <n>` and the id and sha8 per item.
    - IF `<file>` exists THEN it SHALL exit 3 and write nothing.
    - A canary text SHALL appear in the file and in no stdout or stderr line.
25. WHEN `axon pilot r11 --project <p>` runs THEN it SHALL print JSON with the number of decisions of the project in the process partition and how many are dated status, in total and per `origin_agent` and UTC creation date, with no text.
    - Dated status means the folded text holds an ISO date, a `dd/mm` or `dd/mm/aaaa` date, or one of `hoje`, `ontem`, `amanha`, `agora`, `atualmente`, `em andamento`, `pendente`, `aguardando`, `concluido`, `status`, `today`, `yesterday`, `tomorrow`, `currently`, `in progress`, `pending`, `waiting`, `done`.
    - The rule SHALL be one pure function, also used by the meter on the native memories (criterion 32).
    - `Status 2026-12-08: digest atrasado` → dated. `Sammy prefere o digest em pt-BR` → not dated. `Digest às 09:00` → not dated.

### S6: kit de servidor em duas etapas, vigia, rollback, e o job `vps-kit` que roda tudo de verdade (P1)

**Acceptance Criteria**

26. The repo SHALL ship `deploy/vps/` with these files:
    - **scripts:** `postgres-config.sh`, `users-roles.sh` + `sql/roles.sql`, `install-axon.sh`, `rehearse-migration.sh`, `restore-proof.sh`, `axon-watch.sh`, `rollback.sh`;
    - **wrapper `axonctl`:** loads `/etc/axon/axon.env` and picks the DSN by OS user (`axon` → `axon_app`, `axon-migrate` → `axon_migrate`), keeping an `AXON_AGENT` set by the caller;
    - **units:** `axon-mcp.service`, `axon-dump.service` + `.timer`, `axon-watch.service` + `.timer`, and the Postgres drop-in;
    - **`requirements.lock`:** with hashes;
    - **`triagem-termos.txt`**.

    Rules for the scripts and the install:
    - Every script SHALL exit 2 when not root. With `--check` it SHALL change nothing and exit 0. A second run SHALL print `unchanged`. No script SHALL print or write a token or password.
    - `install-axon.sh --stage prepare` SHALL create the venv (`--require-hashes`), `axonctl`, `/etc/axon/*`, the folders and the units. It SHALL not enable or start a unit, and SHALL not migrate.
    - `--stage activate` SHALL exit 3 unless `/var/lib/axon/.rehearsal-pass` holds the `git rev-parse HEAD` of `/opt/axon/src`. It SHALL then migrate `axon` as `axon-migrate` and enable and start `axon-mcp`, `axon-dump.timer` and `axon-watch.timer`. It SHALL never create or change the credential.

    CI SHALL run `shellcheck` on the scripts. A test SHALL find no `password=`, `PGPASSWORD` or `Bearer ` followed by a value in `deploy/` or `docs/`.
27. The files of criterion 26 SHALL hold these values, checked by a test that parses them:
    - **`axon-mcp.service`, [Unit]:** `Wants=` and `After=postgresql@16-main.service`, `StartLimitIntervalSec=0`.
    - **`axon-mcp.service`, [Service]:**
      - `User=axon`, `UMask=0027`;
      - `ExecStart=/opt/axon/venv/bin/axon serve --transport http --host 127.0.0.1 --port 8766 --tools memory`;
      - `Restart=always`, `RestartSec=5s`;
      - `MemoryHigh=192M`, `MemoryMax=256M`;
      - `NoNewPrivileges=yes`, `ProtectSystem=strict`, `ProtectHome=yes`, `PrivateTmp=yes`, `ReadWritePaths=/var/lib/axon`, `IPAddressDeny=any`, `IPAddressAllow=localhost`;
      - `Environment=AXON_MCP_TOKEN_FILE=%d/axon-mcp-token`, `LoadCredentialEncrypted=axon-mcp-token`.
    - **`/etc/axon/axon.env`:** `AXON_PARTITION=personal`, `AXON_AGENT=nora`, `AXON_MIGRATE_ON_OPEN=0`, `AXON_STATEMENT_TIMEOUT_MS=10000`, `AXON_TOOL_TIMEOUT_S=20`, `AXON_CONFIG=/etc/axon/axon.toml`, `AXON_ENGINE=/var/lib/axon`, and the socket DSN with `user=axon_app` and no password.
    - **Postgres drop-in:** `MemoryHigh=384M`, `MemoryMax=512M`.
    - **`postgres-config.sh` and `roles.sql`:** the `conf.d`, `pg_hba.conf` and `pg_ident.conf` values and `statement_timeout` of Landing doors 1 and 2.
    - **`axon-dump.timer`:** `OnCalendar=*-*-* 23:30:00 UTC`, `Persistent=true`, running `axon db dump --out /var/backups/axon` as `User=axon`.
    - **`axon-watch.timer`:** `OnCalendar=*:0/10`, `Persistent=true`. `axon-watch.sh` runs as `User=axon`. It appends one line per run to `/var/lib/axon/reports/watch-<UTC date>.jsonl` with:
      - for `openbot.service`, `axon-mcp.service` and `postgresql@16-main.service`: `ActiveState`, `NRestarts`, `InvocationID`, `memory.current` and the `memory.events` counters;
      - `MemAvailable` and `MemTotal`;
      - the `dpkg-query -W` versions of the held packages.
    - **`install-axon.sh`:**
      - `/etc/axon/identity.toml` with `restricted_root = "none"` and `work_projects = []`;
      - `/etc/axon/axon.toml` with `[recall] abstention = false` and `validity_labels = true` only with `--validity-labels on`;
      - `axonctl` at `/opt/axon/bin/axonctl`;
      - `/var/lib/axon` and `/var/lib/axon/data` at 0751;
      - `data/trace/` and `reports/` as `axon:openbot` at 2750;
      - `import/` at 0700;
      - `/var/backups/axon` as `axon:axon` at 0750.
28. The CI job `vps-kit`, on the GitHub `ubuntu-24.04` VM, SHALL run the kit as root in the G-ops order and fail on the first step that does not hold:
    - install the packages, then `postgres-config.sh`, `users-roles.sh` and `install-axon.sh --stage prepare`;
    - `systemd-analyze verify` on every unit;
    - `rehearse-migration.sh` → `REHEARSAL PASS 10/10`;
    - a credential made in the job, never printed, then `--stage activate`;
    - `curl` without the token → 401, and with it an MCP `initialize` → 200;
    - restart Postgres and then `axon-mcp`; the next `axon_health` call → ok;
    - one `axon_remember` and one `axon_forget`;
    - `systemctl start axon-dump.service`, then `borgmatic create` against a local borg repo and a job config;
    - `restore-proof.sh` → `RESTORE PROOF PASS`;
    - one `axon-watch.service` run → one line with the 3 services;
    - `axon export openbot-memories` → a 0600 file;
    - `rollback.sh`, then a second run of each script → `unchanged`.
29. WHEN `restore-proof.sh --lock <path>` runs as root THEN it SHALL, in order:
    - step 1: run `borgmatic extract --archive latest --path var/backups/axon` into a new `mktemp -d /var/tmp/axon-restore-XXXX`, then give that folder to `axon-migrate` (owner, mode 0700);
    - step 2: check the newest dump's sha256 against its manifest;
    - step 3: create `axon_restore_test` owned by `axon_owner` as the OS user `postgres`, then run `pg_restore --exit-on-error --role=axon_owner` as `axon-migrate`;
    - step 4: run `axon db verify-restore`;
    - step 5: as `axon`, run `axon pilot r11 --project openbot-nora` on that database, with a count > 0;
    - step 6: drop `axon_restore_test` as `postgres` and remove the folder;
    - step 7: print `RESTORE PROOF PASS <manifest sha8>` and exit 0 only when every step passed.

    IF `<path>` does not exist THEN it SHALL exit 3. It SHALL never open `axon` and SHALL refuse any other database name. On a FAIL it SHALL keep both and print the two removal commands.
30. WHEN `rollback.sh` runs THEN it SHALL stop and disable `axon-mcp.service`, `axon-dump.timer` and `axon-watch.timer`. It SHALL NOT drop a database, delete a dump, remove a user, role, credential or package, change a hold, or touch Postgres. `--check` SHALL print the three units.
31. The file `docs/DEPLOY-VPS.md` SHALL list each G-ops step of this plan with its exact command, who runs it and its check, plus the rollback, the G-13 return, both way-backs and the token rotation as its own G-ops:
    - remove the credential;
    - create it again;
    - `systemctl restart axon-mcp`;
    - update the OpenBot header.

    `docs/RELIABILITY.md` SHALL state:
    - one agent and partition `personal`, with a declared origin;
    - the agents share one OS user, which the token does not stop, and the per-agent credential of slice 4 is a written exception for this one-agent pilot;
    - the D6 reading: no model inside AXON on the capture path;
    - when a forgotten item leaves the dumps (7 days) and the borg (end of the 7/4/6 retention).

    No document SHALL say that AXON may hold client or employer data.

### S7: o medidor do piloto: vigia de hora em hora, números por dia, regras de parada e do modo (P1)

**Acceptance Criteria**

32. WHEN `python -m benchmarks.pilot daily --day <n>` runs THEN it SHALL read Nora's transcripts, the AXON trace, `/var/lib/axon/reports/` (daily and watch files), the switch time and G-9 time from its arguments, and the sha256 of `app.asar`. It SHALL write `dia-<n>.json` and `dia-<n>.md` (at most 12 lines) with, per phase and per day:
    - **turns:** T, S, U and U_axon of the Piloto section;
    - **AXON calls:** counted from both the trace and the transcript's `tool_use`/`tool_result` pairs of the AXON tools, with errors and p95 latency from the transcript times. A `tool_use` with no `tool_result`, or with no trace line, counts as an error;
    - **native memory:** calls to native memory and writes to each memory;
    - **deliveries:** scheduled deliveries on time;
    - **machine:** per-partition counts, restarts, `oom_kill` and `memory.events` `high` deltas from the watch lines, and the `memory.current` samples;
    - **R11:** for the AXON items, and for the native memories read literally from the transcripts' `<openbot_saved_memories>` blocks and search results, marked `parcial` when fewer than N;
    - **version:** the `app.asar` sha256;
    - **switch flag:** `switch: true` when the completar phase may end.

    A returned item is used when the turn's final reply names its id, or holds a run of min(5, its word count) consecutive folded words of it, or holds ≥ 60% of its distinct folded words of 4+ letters (at least 3 such words).
    - Day 0 covers the 7 days before G-9. IF it misses a scheduled delivery of the schedule (weekdays 09:00, Friday 14:00, Saturday 10:00 BRT), unless `--confirmed-miss <date>` names it, THEN it SHALL exit 12 with `missing_routine_turns`.
    - Day 0 SHALL also record the positive control: U ≥ 1 among native memory search turns, or `uso: cego`.
33. The outputs of criteria 32, 34 and 35 SHALL hold no text from transcripts, memories or items. A test with a canary sentence in a transcript, a tool result and a memory block SHALL find no 5-word run of it in any output.
34. WHEN `python -m benchmarks.pilot watch` runs, hourly, or `daily` runs, THEN it SHALL set `stop: true` with the reasons and exit 10 when any of these holds:
    - a row outside `personal` in the latest daily report;
    - a change of `InvocationID`, a rise of `NRestarts`, or a rise of `oom_kill` for `openbot.service` (a stop for the Parker to confirm);
    - `axon-mcp.service` not `active` in two watch lines in a row;
    - a scheduled delivery missing or more than 1 h late, while in that run an AXON `tool_use` had no result, an error, or more than 30 s, or the watch lines show `axon-mcp` not `active`;
    - AXON errors (trace + transcript) above 5% of the day's AXON calls with at least one call, not counting errors within 1 h after a restart of `axon-mcp` or Postgres seen in the watch lines (marked `infra` and reported).

    It SHALL exit 13 with `alert` (not a stop) on a rise of `memory.events` `high` in any of the 3 services, or `MemAvailable` below 25% of `MemTotal`. An `app.asar` change from day 1 SHALL set `reset: true` and exit 11.
    - Examples: one `client` row → 10; 2 errors in 40 calls → no stop; 3 in 40 → 10; 3 in 40 of which 2 are `infra` → no stop; a late digest with no AXON call → recorded, no stop.
35. WHEN `python -m benchmarks.pilot verdict` runs after the last phase THEN it SHALL apply the mode rule and the gate 5 rule of the Piloto section. It SHALL print `modo: substituir | completar | completar provisório | nenhum` and `portão 5: passou | falhou | pendente`, with every number and n per phase. A test SHALL feed 9 fixed synthetic pilots and get:
    - (a) `substituir`;
    - (b) `completar`, because the substituir phase had a stop;
    - (c) `nenhum`, with no AXON use;
    - (d) not `substituir` with S > 0 and U = 0 in both phases;
    - (e) `completar provisório` with S < 5 at the 14-day cap;
    - (f) never `substituir` with the control `cego`;
    - (g) gate 5 failed by a late digest with an AXON error;
    - (h) `reset` by an `app.asar` change;
    - (i) gate 5 `pendente` with no answer from the Sammy.

### Em todas as fatias

36. The CI SHALL be green on every slice commit with no `pg` test skipped, and the Fase 3 tests (partition, leak, `v2-adv`, adoption, way-back) SHALL pass unchanged except where criterion 5 routes the adoption through the function.

## Etapas G-ops (depois do merge; fora das fatias)

Regras:
- Nenhuma etapa roda antes do merge (G-0) e do "go" do Sammy para aquela etapa, com o comando abaixo. Só o Sammy usa `sudo`.
- `$M` é o sha do merge, gravado pelo Parker. Cada script aceita `--check` antes.
- O Parker grava cada etapa no STATE.md, com hora e resultado. A G-1 começa depois do fim da medição de 48 h da 20261211, e cada etapa abre e fecha uma linha em `janelas-excluir.md`.
- Prazos (V4):
  - numa parada, o app sai da Nora na hora;
  - os passos do Sammy na G-12 em até 12 h;
  - o G3 em até 3 dias depois do fim do piloto.

| Etapa | Comando exato | Quem | Verificação |
| --- | --- | --- | --- |
| G-0 Merge | Merge do PR no GitHub | Sammy | O Parker grava `$M` e confere `git ls-remote https://github.com/sammyjdev/axon refs/heads/master` = `$M` |
| G-1 Código e Postgres | `sudo git clone https://github.com/sammyjdev/axon /opt/axon/src && sudo git -C /opt/axon/src checkout --detach "$M"`<br>`sudo apt-get install -y postgresql-16 postgresql-16-pgvector`<br>`sudo /opt/axon/src/deploy/vps/postgres-config.sh` | Sammy (sudo) | `sudo git -C /opt/axon/src rev-parse HEAD` = `$M`; `sudo -u postgres psql -Atc "SHOW listen_addresses"` → vazio; `ss -ltn \| grep -c ':5432'` → 0; `systemctl show postgresql@16-main -p MemoryMax` → `MemoryMax=536870912` |
| G-2 Usuários e papéis | `sudo /opt/axon/src/deploy/vps/users-roles.sh` | Sammy (sudo) | `getent passwd axon axon-migrate` → 2 linhas com `nologin`; `sudo -u postgres psql -Atc "SELECT rolname, rolsuper, rolcanlogin, rolbypassrls, rolcreaterole, rolcreatedb FROM pg_roles WHERE rolname LIKE 'axon%' ORDER BY 1"` → `axon_app\|f\|t\|f\|f\|f`, `axon_migrate\|f\|t\|f\|f\|f`, `axon_owner\|f\|f\|f\|f\|f`; dono do banco `axon` = `axon_owner` |
| G-2b Preparo, sem migrar nem iniciar | `sudo /opt/axon/src/deploy/vps/install-axon.sh --stage prepare --validity-labels on` (ou `off`, pelos critérios 10 e 11 no STATE.md) | Sammy (sudo) | `sudo -u axon /opt/axon/venv/bin/axon --help` → exit 0; `systemctl is-enabled axon-mcp` → `disabled`; `sudo -u axon-migrate /opt/axon/bin/axonctl db status` → `applied 0, pending 14` |
| G-3 Ensaio da migração (carga 1) | O Parker cria `locks/pesado-ok` e a janela. O Sammy roda:<br>`sudo /opt/axon/src/deploy/vps/rehearse-migration.sh --lock /var/lib/openbot/OpenBot/Shared/cadeias/20261219-axon-fase4/locks/pesado-ok`<br>O script apaga `axon_rehearsal` no fim, e isso faz parte deste "go" | Sammy (sudo); Parker (lock) | `REHEARSAL PASS 10/10`; `sudo cat /var/lib/axon/.rehearsal-pass` = `$M`; `axon_rehearsal` ausente de `pg_database`. O Parker apaga o lock e fecha a janela |
| G-4 Token (uma vez) e ativação | `sudo sh -c 'umask 077; mkdir -p /etc/credstore.encrypted; test -e /etc/credstore.encrypted/axon-mcp-token \|\| openssl rand -hex 32 \| systemd-creds encrypt --name=axon-mcp-token - /etc/credstore.encrypted/axon-mcp-token'`<br>`sudo /opt/axon/src/deploy/vps/install-axon.sh --stage activate` | Sammy (sudo) | `sudo -u axon-migrate /opt/axon/bin/axonctl db status` → `applied 14, pending 0`, sem permissão faltando; `systemctl is-active axon-mcp` → `active`; `ss -ltn \| grep 8766` → só `127.0.0.1:8766`; `curl -s -o /dev/null -w '%{http_code}\n' -X POST http://127.0.0.1:8766/mcp` → `401`; `memory.current` do `axon-mcp` < 201326592; `systemctl list-timers axon-watch.timer` → ativo |
| G-5 App no OpenBot e teste de falha (V-04) | 1. O Sammy mostra o token só no próprio terminal, com `sudo systemd-creds decrypt /etc/credstore.encrypted/axon-mcp-token -`, e depois roda `clear`. Em Marketplace, Apps, cadastra o app `axon`: HTTP, `http://127.0.0.1:8766/mcp`, cabeçalho `Authorization` = `Bearer ` + o token.<br>2. O Sammy dá acesso temporário só ao Parker. O Parker chama `axon_health` e grava o tempo.<br>3. O Sammy roda `sudo systemctl stop axon-mcp`, e o Parker chama `axon_health` de novo, gravando o erro e o tempo.<br>4. O Sammy roda `sudo systemctl start axon-mcp`, e o Parker chama de novo.<br>5. O Parker desliga o app com `openbot.save_mcp_server` (esquema conferido antes com `openbot.tool_describe`), confere com `openbot.list_mcp_servers` e religa.<br>6. O Sammy tira o acesso do Parker.<br>As chamadas do Parker valem como `nora` (`AXON_AGENT` fixo), mas `axon_health` não lê nem grava item | Sammy (sudo); Parker | `openbot.test_mcp_server` com `axon` → 4 ferramentas. Passo 2: ok. Passo 3: erro em ≤ 60 s, e o turno do Parker segue. Passo 4: ok, sem reconectar à mão. Passo 5: `axon` aparece desligado e depois ligado. Se algum falhar: Q6, a G-9 não começa |
| G-6 Export literal, triagem e import | 1. O Parker pede à Nora que chame `openbot.search_memories` para listar as próprias memórias e responda só a contagem. Assim a lista literal fica no transcript dela.<br>2. O Sammy roda:<br>`sudo -u openbot /opt/axon/venv/bin/axon openbot export-native --transcripts /var/lib/openbot/.claude/projects/-var-lib-openbot-OpenBot-Agents-agent-141beb97-a995-4c68-af69-623ab81cd7ed \| sudo -u axon sh -c 'umask 077; cat > /var/lib/axon/import/memorias-dia0.jsonl'`<br>3. Triagem, no terminal do Sammy:<br>`sudo -u axon env AXON_AGENT=import-openbot /opt/axon/bin/axonctl import openbot-memories --agent nora --check --terms /opt/axon/src/deploy/vps/triagem-termos.txt /var/lib/axon/import/memorias-dia0.jsonl` (mais `--terms /etc/axon/triagem-termos.local`, se o Sammy o criou).<br>O Sammy lê cada item e diz ao Parker, literal, "nenhum dado de cliente/empregador", ou a lista de ids a excluir.<br>4. Import:<br>`sudo -u axon env AXON_AGENT=import-openbot /opt/axon/bin/axonctl import openbot-memories --agent nora [--exclude-id <id>]... /var/lib/axon/import/memorias-dia0.jsonl` | Nora; Sammy (sudo); Parker | Passo 2: `exported n of N`, com N = o total do OpenBot. Uma saída 4 para a G-6, e o Parker leva ao Sammy: começar com o AXON vazio ou repetir. Passo 3: a frase do Sammy está literal no STATE.md; sem ela, nada é importado. Passo 4: `imported` = n − excluídos; uma segunda rodada → `imported 0`. A Nora confirma que a contagem nativa não mudou |
| G-7 Backup | O Sammy acrescenta `- /var/backups/axon` em `source_directories:` da configuração do borgmatic. O padrão é `/etc/borgmatic/config.yaml`; `sudo ls /etc/borgmatic /etc/borgmatic.d` mostra o nome certo. Depois roda:<br>`sudo borgmatic config validate`<br>`sudo systemctl start axon-dump.service`<br>`sudo borgmatic create --verbosity 1 --stats` | Sammy (sudo) | `sudo ls /var/backups/axon` → 1 `.dump` + 1 `.manifest.json`; `sudo borgmatic list --archive latest \| grep -c 'var/backups/axon/axon-'` → 2. Se der 0, `exclude_patterns` ou `one_file_system` cortam a pasta, e o Sammy corrige antes da G-8 |
| G-8 Prova de restore (carga 2) | O Parker cria o lock e a janela. O Sammy roda:<br>`sudo /opt/axon/src/deploy/vps/restore-proof.sh --lock /var/lib/openbot/OpenBot/Shared/cadeias/20261219-axon-fase4/locks/pesado-ok`<br>O script apaga `axon_restore_test` e a pasta extraída no fim, e isso faz parte deste "go" | Sammy (sudo); Parker (lock) | `RESTORE PROOF PASS <sha8>`; `axon_restore_test` ausente; nenhum `/var/tmp/axon-restore-*`. Passou → o piloto está liberado |
| G-9 Início (num domingo; o dia 1 é a segunda seguinte, 00:00 BRT) | 1. `sudo apt-mark hold postgresql-16 postgresql-16-pgvector postgresql-common libpq5 python3.12 python3.12-minimal libpython3.12-stdlib`<br>2. O Sammy dá à Nora, só a ela, acesso ao app `axon`.<br>3. A Nora acrescenta a linha da seção Piloto ao AGENTS.md dela. A memória nativa continua ligada.<br>4. A Dani cria duas rotinas: `pilot watch`, de hora em hora, e `pilot daily`, às 01:00 BRT. As duas rodam do clone dela em `$M`, e a `watch` sem novidade não manda mensagem.<br>5. A Dani roda o dia 0. O Parker grava a hora da G-9 | Sammy (sudo); Nora; Dani; Parker | `apt-mark showhold` → os 7 pacotes. A Nora chama `axon_health` → ok, e `axon_recall` com uma palavra de um item importado → ≥ 1 linha (responde só a contagem). `grep -c axon_recall` no AGENTS.md dela → 1. `dia-00.json` com saída 0, e o controle positivo gravado. O drop-in do pin existe. Uma saída 12 faz a G-9 não começar |
| G-10 Troca de modo (quando o `daily` disser `switch: true`, antes das 09:00 BRT daquele dia) | O Sammy abre as configurações do agente Nora > Advanced > "OpenBot memory" e desliga | Sammy; Parker | O Parker grava a hora da troca, que o medidor usa como limite entre as fases. O `dia-NN.json` seguinte mostra 0 chamada à memória nativa |
| G-11 Fim do piloto (quando o `daily` disser `fim: true`, no máximo no dia 15 às 01:00 BRT) | 1. O Sammy religa "OpenBot memory" da Nora.<br>2. G-13.<br>3. A Dani roda `verdict`.<br>4. O Parker pergunta ao Sammy: "Notou piora na Nora desde <início da fase substituir>? sim/não", e grava a resposta literal.<br>5. O Parker leva o modo, o portão 5 e os números ao G3, em até 3 dias. Até o G3, a Nora fica em completar (nativa + AXON).<br>Depois do G3: `substituir` aceito → o Sammy desliga a memória nativa de novo; `completar` → nada muda; `nenhum` → G-12 | Sammy; Nora; Dani; Parker | `piloto/veredito.json` e `veredito.md` existem. A G-13 confere a contagem. A resposta do Sammy está no STATE.md; sem ela, o portão 5 fica `pendente` |
| G-12 Rollback (parada, ou `nenhum` aceito) | 1. O Parker, na hora: desliga o app `axon` com `openbot.save_mcp_server`, como testado na G-5.<br>2. A Nora, na hora: tira a linha do AXON do AGENTS.md. Até o passo 3, no modo substituir, ela fica sem memória.<br>3. O Sammy, em até 12 h: religa "OpenBot memory" da Nora.<br>4. G-13.<br>5. O Sammy roda `sudo /opt/axon/src/deploy/vps/rollback.sh` e `sudo apt-mark unhold postgresql-16 postgresql-16-pgvector postgresql-common libpq5 python3.12 python3.12-minimal libpython3.12-stdlib`.<br>6. A Dani pausa as duas rotinas depois de um último relatório.<br>7. O Parker relata ao Sammy.<br>Se o Sammy não agir em 12 h, o Parker grava o atraso no STATE.md e repete o pedido; o `axon-mcp` fica no ar sem nenhum agente com acesso | Parker; Nora; Sammy (sudo); Dani | `openbot.list_mcp_servers` → `axon` desligado. `systemctl is-active axon-mcp` → `inactive`. `systemctl is-enabled axon-dump.timer axon-watch.timer` → `disabled`. `apt-mark showhold` → vazio para os 7. O banco `axon` existe |
| G-13 Volta para a nativa (dentro da G-11 e da G-12, depois de a memória nativa estar ligada) | 1. `sudo -u axon /opt/axon/bin/axonctl export openbot-memories --agent nora --origin nora --since "<hora da G-9>" --out /var/lib/axon/import/volta.jsonl`<br>2. `sudo install -D -o openbot -g openbot -m 0600 /var/lib/axon/import/volta.jsonl /var/lib/openbot/OpenBot/Agents/agent-141beb97-a995-4c68-af69-623ab81cd7ed/export/volta.jsonl`<br>3. A Nora grava cada item com `openbot.remember`, pulando os que já existem na nativa, e responde só "regravados X, já existiam Y".<br>4. O Sammy apaga as duas cópias com `sudo rm`, nos dois caminhos | Sammy (sudo); Nora; Parker | `exported n` (passo 1). X + Y = n (passo 3). Nenhum `volta.jsonl` sobra. Os itens continuam no AXON |

## Piloto: regra do modo, portão 5, parada e rollback (G1 itens 2 e 11 a 13; V3 e V4)

Escrito antes do início. O `verdict` (critério 35) aplica isto por código. Os dias contam em BRT; o servidor está em UTC.

**Calendário (V-01, V3):**
- G-9 num domingo; o dia 1 é a segunda-feira seguinte, 00:00 BRT.
- O dia 0 é a linha de base: os 7 dias antes da G-9, só com a memória nativa.
- **Fase completar:** do dia 1 até a troca (G-10). A troca vem depois de no mínimo 3 dias, no primeiro dia em que S ≥ 5 nesta fase, e no máximo no início do dia 8.
- **Fase substituir:** da troca até o fim. O fim vem depois de no mínimo 4 dias, no primeiro dia em que S ≥ 5 nesta fase, e no máximo às 00:00 BRT do dia 15. O teto do piloto é de 14 dias.
- A linha do AGENTS.md fica nas duas fases (Q3):
  `- Antes de responder sobre uma preferência, decisão ou fato passado, busque também no AXON com axon_recall; grave fatos duráveis também com axon_remember.`

**Medidas por fase** (critério 32, só números):
- T = turnos;
- S = turnos com ao menos uma busca de memória (AXON ou nativa);
- U = turnos em que um item devolvido é usado;
- U_axon = turnos com um item do AXON usado;
- `taxa_busca = S/T`;
- `taxa_uso = U/S`. Com S = 0, `taxa_uso` não existe, e a fase fica "sem evidência".

**Controle positivo (dia 0):**
- Se a regra de "usado" não acha U ≥ 1 nos turnos de busca da memória nativa do dia 0, o uso é declarado `cego` no piloto inteiro.
- Com o uso `cego`, `taxa_uso` e U_axon são relatados, mas não decidem.
- Pela leitura de 2026-12-08 (nenhuma busca nativa em 2 transcripts), `cego` é o mais provável (Q7).

**R11:** a fração de status datado, pela regra do critério 25.
- Nativa: nas memórias lidas literalmente dos transcripts, no dia 0 e no fim da fase completar.
- AXON: nos itens importados, nos que a Nora gravou na fase completar e nos que gravou na fase substituir.
- Com menos de 5 itens num lado, ou com a nativa `parcial`, o R11 é relatado e não decide.

**Regra do modo (R10), nesta ordem:**
1. Uma fase em que valeu uma parada está fora.
2. **substituir** só quando todos valem:
   - o uso não é `cego`;
   - S ≥ 5 nas duas fases;
   - nenhuma parada e todas as entregas no horário na fase substituir;
   - U_axon(substituir) ≥ 2;
   - `taxa_busca(substituir) ≥ taxa_busca(completar) − 0,10`;
   - `taxa_uso(substituir) ≥ taxa_uso(completar) − 0,10`;
   - R11, quando decide: AXON da Nora na fase substituir ≤ nativa nova da fase completar + 0,10;
   - a resposta do Sammy à pergunta fechada é "não".
3. Senão, **completar** quando valem: nenhuma parada na fase completar, uso não `cego`, S(completar) ≥ 5 e U_axon(completar) ≥ 1.
4. Senão, **completar provisório** quando valem: nenhuma parada na fase completar, ao menos uma chamada ao AXON nela, e o uso `cego` ou S(completar) < 5 no teto.
5. Senão, **nenhum**: G-12 e G-13.

`inconclusivo` nunca escolhe `substituir`; isso é a regra 2 (V3).

**Portão 5, "sem regressão percebida" (V-02).** Passa quando, no piloto todo:
- nenhuma parada valeu;
- as entregas perdidas ou atrasadas mais de 1 h ≤ as da linha de base × (dias do piloto / 7), arredondado para cima;
- os erros do AXON, do trace e do transcript, contando os `infra`, ficaram ≤ 5% em cada dia;
- o p95 do AXON, medido no transcript, ficou ≤ 2 000 ms em cada dia;
- o Sammy respondeu "não" à pergunta fechada do Parker no fim de cada fase: "Notou piora na Nora desde <início da fase>? sim/não", gravada literal no STATE.md.

Sem a resposta, o portão fica `pendente`, nunca `passou`.

**Parada (G1 item 12), com os mecanismos do critério 34:**
- linha fora de `personal`;
- reinício ou `oom_kill` do `openbot.service`, que o Parker confirma;
- `axon-mcp` fora do ar por 2 leituras do vigia seguidas;
- digest perdido ou atrasado mais de 1 h com falha do AXON naquela execução;
- erro do AXON acima de 5% num dia, fora a hora `infra`;
- o Sammy diz "parar".

O `watch` roda de hora em hora, e o Parker trata a parada na hora. Um alerta (saída 13: `high` novo ou RAM livre abaixo de 25%) vai ao Parker no mesmo dia, sem parar.

**Rollback (G1 item 13):** G-12 + G-13. O banco, os dumps, os usuários, os papéis e os pacotes ficam; apagar qualquer um pede G-ops própria.

## Pronto

- S1 a S7 commitadas no PR draft de `dev/axon-fase4`.
  - O CI está todo verde, com o `vps-kit`.
  - O M3 da S3 está no STATE.md.
  - A Rita revisa uma vez e a Dani faz uma passada de correção.
  - O Sammy mescla (G-0).
- G-1 a G-9 feitas, com a verificação de cada uma no STATE.md:
  - `REHEARSAL PASS 10/10`;
  - o teste de falha da G-5;
  - a frase literal da triagem;
  - `RESTORE PROOF PASS` antes do dia 1;
  - nenhum valor de segredo fora da credencial e do cabeçalho.
- O piloto, de 7 a 14 dias, tem `dia-00` até o último dia e `veredito` em `piloto/`, com a G-13 conferida.
- G3, em até 3 dias: o Sammy aceita o modo e o portão 5, ou pede a G-12.

## Quem constrói, horas e custo

Builder: Dani. Revisão: Rita. A Vera escreve os moldes do M3 (Q2). G-ops: Sammy. Coordenação, lock, teste da G-5 e STATE: Parker. Piloto: Nora.

| Parte | Horas (estimativa pelo método das fases anteriores, não medida) | Base |
| --- | --- | --- |
| S1 papéis | 5 a 7 | `SET ROLE`, flag de abertura, `grants.sql`, 0014 e 8 recusas |
| S2 voltas e ensaio | 3 a 4 | Dois comandos de volta, roteiro de 10 passos e marcador |
| S3 I-01 | 3 a 5 (+ Vera 0,5 a 1) | Regra, testes e duas medidas do M3 |
| S4 HTTP, memória, timeouts | 7 a 10 | Transporte stateless, token, 4 ferramentas, `statement_timeout`, teto por chamada, retentativa e trace |
| S5 dump, restore, export, import, volta, R11 | 6 a 9 | Snapshot + manifesto, `pg_restore` no CI, `export-native`, triagem, import, export da volta |
| S6 kit e `vps-kit` | 8 a 12 | 7 scripts, 5 unidades, duas etapas, vigia, lock, job de VM com borg local, docs |
| S7 medidor | 5 a 8 | Transcript + trace, `watch` e `daily`, controle positivo, 9 pilotos sintéticos e canário |
| Voltas de CI | 5 a 8 | O `vps-kit` deve pedir mais voltas |
| Total da Dani | 42 a 63 | Pelo método antigo. A Fase 1 levou 1,8 h contra 29 a 43 h estimadas, e a Fase 3, 2,2 h contra 24 a 37 h (F-73). Pelo histórico, espero 4 a 8 h de parede |
| Rita e correção | 1,5 a 2,5, mais 0,5 a 1 da Dani | Uma revisão do PR |
| Sammy nas G-ops | 3 a 4 de mão, espalhadas por 2 a 3 semanas | G-1 a G-9, G-10 em 5 min, G-11 e G-13 em 20 min, G-12 em 20 min se precisar |
| Parker | 1 a 2 | Locks, teste da G-5, STATE e pergunta fechada |
| Piloto | 7 a 14 dias de calendário, mais o dia 0 | Rotinas da Dani: `watch` (silenciosa sem novidade) e `daily` |

Custo: US$ 0. Pacotes do Ubuntu e minutos de CI do GitHub; nada pago novo. O dump tem KB a poucos MB.

## Go

Nada roda antes da linha **Approved**. Sem sudo para agentes. Ninguém mescla, a não ser o Sammy.

1. **Worktree do PR.** A Dani busca o `origin`, confere `origin/master` = 8c88baa63bb8598fd76a80f68979db1b6d7830d3 (o clone local ainda não o tem) e só então cria a worktree:
   ```bash
   git -C /var/lib/openbot/OpenBot/repos/axon.git fetch origin
   git -C /var/lib/openbot/OpenBot/repos/axon.git worktree add -b dev/axon-fase4 /var/lib/openbot/OpenBot/repos/axon-wt/20261219-axon-fase4-dani 8c88baa63bb8598fd76a80f68979db1b6d7830d3
   ```
2. **Push e PR draft.** Em C, o G2 não autoriza push: pede um "go" separado do Sammy (Q4). No ramo de trabalho, o CI só roda com PR; o push direto só dispara o CI em `master`/`main` (`.github/workflows/ci.yml:7-10`). Sem esse "go", o build não começa.
3. **Ordem:** S1 → S7, uma fatia por commit. Commits "S<n>: fix CI" são permitidos. O M3 usa uma cópia só leitura de `poc/axon-i01` fora da worktree. A Vera escreve os moldes depois de o sha da regra estar no STATE.md.
4. **VPS:** nenhum agente instala, configura ou inicia nada na VPS. Isso é tudo G-ops do Sammy, depois do merge.

## Rodada de quebra (round 1, Vera + Ines, 2026-12-08)

| Achado | Correção na r2 | Seção |
| --- | --- | --- |
| I-01 Alto: o ensaio não roda sem a instalação; o `git` sem sudo falha; a G-4 regera o token | `install-axon.sh` em duas etapas, `prepare` (G-2b) e `activate` (G-4), com o marcador do ensaio. `sudo git -C ... rev-parse`. Token gerado só se não existe; rotação como G-ops nos docs | Criteria 8, 26, 31; G-1, G-2b, G-3, G-4; Must never |
| I-02 Alto: o caminho real só roda em produção; `axon_migrate` não cria banco; a pasta extraída fica ilegível; o `systemd-analyze` falha sem o venv | Job `vps-kit` numa VM Ubuntu 24.04: o kit real, `peer`, credencial, restart, borg local e rollback. O `postgres` cria e apaga os bancos descartáveis. A pasta extraída vai para `axon-migrate`. O `verify` roda depois do `prepare` | Criteria 8, 28, 29; Gate; Landing door 2 |
| I-03 Alto: reinícios viram "erro do AXON" e param o piloto | `Wants`/`After` do Postgres, `Restart=always`, `RestartSec=5s`, `StartLimitIntervalSec=0`. Servidor stateless. Uma retentativa com conexão nova. `apt-mark hold` na G-9 e `unhold` na G-12. O vigia grava versões e reinícios, e o erro da primeira hora depois de um reinício é `infra` e não para | Criteria 12, 19, 27, 34; G-9, G-12; External behavior |
| I-04 Alto: o rollback esconde da Nora o que ela gravou só no AXON | `axon export openbot-memories` (arquivo 0600) e a G-13: a Nora regrava na nativa, com contagem conferida | Criterion 24; G-12, G-13; Must never |
| V-01 Alto: "substituir" sem prova de uso | `substituir` exige o uso não `cego`, S ≥ 5 nas duas fases e U_axon ≥ 2. `taxa_uso` não existe com S = 0. Controle positivo no dia 0. Dia 1 numa segunda. Fases estendidas até S ≥ 5, com teto de 14 dias (V3). `completar provisório`. Pilotos sintéticos (d), (e) e (f). A regra de "usado" também conta 60% das palavras | Piloto; criteria 32, 35 |
| V-02 Alto: o portão 5 passa por omissão | Pergunta fechada ao Sammy no fim de cada fase; sem resposta, `pendente`. Erro, chamada e p95 também pelo transcript; `tool_use` sem resultado conta como erro. O dia 0 tem de achar todas as entregas da agenda (saída 12) | Piloto; criteria 32, 35; G-11 |
| V-03 Alto: a parada por OOM fica cega depois de um reinício | Vigia a cada 10 min (`InvocationID`, `NRestarts`, `memory.events`, `memory.current`, `MemAvailable`). `watch` de hora em hora. Alerta com `high` ou abaixo de 25% livre. Tetos baixados para 512M e 256M, o que fecha os 25% livres da fatia 1 no pior caso | Criteria 27, 34; Landing door 1; Must never |
| V-04 Alto: AXON fora ou travado, sem teste e sem prazo | `statement_timeout` de 10 s, teto de 20 s por chamada e `timeout`. A G-5 testa o AXON parado e o desligamento do app pelo Parker; se falhar, a G-9 não começa. Parada com `axon-mcp` fora 2 leituras seguidas ou `tool_use` sem resultado. Prazos: o app sai na hora, os passos do Sammy em até 12 h (V4) | Criteria 19, 34; G-5, G-12; External behavior |
| V-05 Alto: a saída do piloto perde as memórias e deixa a Nora sem nativa sem prazo | G-13 na G-11 e na G-12. Na G-11, a memória nativa é religada já no fim, e a Nora fica em completar até o G3, que tem até 3 dias (V4) | G-11, G-12, G-13; criterion 24 |
| V-06 Alto: dado real antes do resto da fatia 4, sem triagem, por export de LLM | Export literal por regra (`export-native`), com a contagem conferida contra o total do OpenBot. Triagem do Sammy no terminal, com varredura por termos, e a frase literal no STATE.md (V1). Esquecer por id (`axon_forget`, `axon forget`), com o prazo de sumiço nos backups escrito. A leitura da D6 escrita. A credencial por agente fica como exceção escrita só para este piloto de uma agente | Criteria 15, 17, 22, 23, 31; G-6; Out of scope |

## Out of scope

| Excluded | Why |
| --- | --- |
| Atualizar o OpenBot de 0.84 para 0.87 | É da cadeia 20261211 (G1 item 9). Uma troca reinicia a contagem |
| Outro agente no AXON, ou dado de cliente ou de empregador | G1 item 1 e D-D. Cada agente a mais pede instância, token e `AXON_AGENT` próprios, numa cadeia nova |
| Credencial por agente e fronteira entre agentes do mesmo usuário do SO (resto da fatia 4) | É uma exceção escrita só para este piloto de uma agente (V1; opção (a) da Vera). Todos os agentes rodam como `openbot`. O token pode ser legível no disco do OpenBot (não verificado; tratado como legível). O dado é pessoal e triado pelo Sammy |
| Apagar um item esquecido dos dumps antigos e do borg antes do prazo | O prazo fica escrito (7 dias nos dumps; fim da retenção 7/4/6 no borg). Apagar antes pede G-ops própria |
| Origem autenticada por agente | Continua declarada (Fase 3), fixa por instância |
| Filtro de conteúdo e defesa contra envenenamento | Fase 3, "Q3 a" |
| Painel HTTP (`axon serve-http`) na VPS | Sem uso no piloto |
| I-04 (abstenção) ligada, Hindsight, Mem0, compactação | G1 item 8 |
| Apagar o banco real, os dumps, usuários, papéis ou pacotes | Só com G-ops própria |
| Restore por cima do banco real | Fica em `docs/DEPLOY-VPS.md` como procedimento, com G-ops própria se um dia for preciso |
| Contar as memórias essenciais injetadas no prompt | Não há chamada para contar (F-62). A pergunta fechada ao Sammy cobre a perda percebida no modo Off |
| Mudar o firewall | Nada escuta fora do loopback |
| R12 a R14 do RESUMO r2 | Fora do G1 desta fase |

## Assumptions

| Assumption | Chosen default | Rationale | Confirmed? |
| --- | --- | --- | --- |
| Agente piloto e partição | Nora, só `personal` | G1 item 1 | y - G1 item 1 |
| Modos | As duas fases, com a regra escrita antes | G1 item 2 | y - G1 item 2 |
| Onde roda o Postgres | Nativo, só socket. `MemoryMax=512M` é o valor final do "~768 MB", para fechar os 25% livres da fatia 1 | G1 item 3, que deixa o valor final ao plano; V-03 | y - G1 item 3 |
| Como roda o AXON | Usuário `axon`, systemd, MCP só em `127.0.0.1:8766`, `peer`. O token fica na credencial cifrada e no cabeçalho, como a Ines decidiu | G1 item 4; break-ines.md | y - G1 item 4 |
| Papéis do banco | `axon_owner`, `axon_migrate`, `axon_app`, com `SECURITY DEFINER` só na função do dono | G1 item 5 | y - G1 item 5 |
| Volta completa | Comando, CI, `vps-kit` e ensaio em `axon_rehearsal` | G1 item 6 | y - G1 item 6 |
| Backup e restore | Dump às 23:30 UTC e prova no `axon_restore_test` antes do piloto | G1 item 7 | y - G1 item 7 |
| I-01, I-04, Hindsight, Mem0 | I-01 corrigida antes da flag; o resto desligado | G1 item 8 | y - G1 item 8 |
| Versão do OpenBot | 0.84.0 presa | G1 item 9 | y - G1 item 9 |
| Import | Sim, por export literal, triagem do Sammy e import (G-6) | G1 item 10; V1 | y - G1 item 10, V1 |
| Métricas | Seção Piloto, só números | G1 item 11 | y - G1 item 11 |
| Parada e rollback | Os do G1, com o vigia de hora em hora e a G-13 | G1 itens 12 e 13; I-04, V-03, V-05 | y - G1 itens 12 e 13 |
| Carga pesada e portão que falha | 2 cargas sob lock; uma correção e uma final nova | G1 item 14 | y - G1 item 14 |
| Equipe e base | Pietro, Vera + Ines, Dani, Rita; `master` 8c88baa, confirmada na r2 | G1 item 15 | y - G1 item 15 |
| G2 desta cadeia | Por delegação; cada G-ops segue com o Sammy, com comando exato | V2 | y - V2 |
| Inconclusivo e extensão | Nunca `substituir`; fases estendidas até S ≥ 5, com teto de 14 dias | V3 | y - V3 |
| Prazos | O app sai na hora; os passos do Sammy em até 12 h; o G3 em até 3 dias | V4 | y - V4 |
| Q1 Superfície de memória | `axon_recall`, `axon_remember` e, pelo V1, `axon_forget`, sobre decisões de `openbot-<agente>` | Aceita por delegação | y - Q1 |
| Q2 Quem escreve a classe nova do M3 | A Vera, ≥ 50 casos, depois do commit da regra | Aceita por delegação | y - Q2 (a) |
| Q3 Regras de medida | Folga de 0,10; S < 5 é sem evidência; a linha do AGENTS.md fica; md5 das chaves no lugar da "soma de ids" | Aceita por delegação | y - Q3 |
| Q4 Push e PR draft em C | "Go" do Sammy só para `dev/axon-fase4` e o PR draft. Bloqueia o build | Regra GitHub em C; fica com o Sammy | n |
| Q5 Flag `validity_labels` | Ligada desde o dia 1, só se os critérios 10 e 11 passarem | Aceita por delegação | y - Q5 |
| Q6 OpenBot e o MCP local | A G-5 prova a conexão, o comportamento com o AXON parado e o desligamento do app pelo Parker. Se falhar, o piloto não começa e o plano volta ao Sammy com a alternativa stdio, uma fronteira mais fraca | Não testável antes da instalação; fica com o Sammy | n |
| Q7 Piloto com uso de memória quase nulo | Manter a Nora (G1 item 1) e aceitar que o veredito mais provável é `completar provisório`. O piloto prova a operação (restore, parada, rollback, volta) e a ausência de regressão; a prova de "substituir" pede outra agente, numa cadeia nova | Leitura de 2026-12-08: 1 memória salva e nenhuma busca nativa em 2 transcripts | n |

**Open questions:**
- Q4 blocks: sem ela o build não começa.
- Q6 blocks go-live: o piloto não começa se a G-5 falhar.
- Q7 está aberta, com recomendação, e não bloqueia.

As três ficam com o Sammy, ou com o Parker por delegação no caso da Q7.

## Answers

- G1 itens 1 a 15 (Parker, 2026-12-08, por delegação do Sammy de 2026-12-08: "Pode seguir com suas recomendações ate chegarmos numa versão do axon capaz de completar ou substituir a memoria do openbot"): "recomendação do Parker por delegação" - Assumptions (G1 itens 1 a 15)
- G1 item 1: "recomendação do Parker por delegação" - criteria 27, 34; Assumptions
- G1 item 2: "recomendação do Parker por delegação" - criteria 32, 35; Assumptions
- G1 item 3: "recomendação do Parker por delegação" - criteria 26, 27; Assumptions
- G1 item 4: "recomendação do Parker por delegação" - criteria 12, 13, 27; Assumptions
- G1 item 5: "recomendação do Parker por delegação" - criteria 1, 2, 3, 4, 5; Assumptions
- G1 item 6: "recomendação do Parker por delegação" - criteria 6, 7, 8, 28; Assumptions
- G1 item 7: "recomendação do Parker por delegação" - criteria 20, 21, 29; Assumptions
- G1 item 8: "recomendação do Parker por delegação" - criteria 9, 10, 11; Assumptions; Out of scope
- G1 item 9: "recomendação do Parker por delegação" - criteria 34; Assumptions; Out of scope
- G1 item 10: "recomendação do Parker por delegação" - criteria 22, 23; Assumptions
- G1 item 11: "recomendação do Parker por delegação" - criteria 18, 25, 32, 33; Assumptions
- G1 item 12: "recomendação do Parker por delegação" - criteria 34; Assumptions
- G1 item 13: "recomendação do Parker por delegação" - criteria 24, 30; Assumptions
- G1 item 14: "recomendação do Parker por delegação" - criteria 8, 29; Assumptions
- G1 item 15: "recomendação do Parker por delegação" - criteria 36; Assumptions
- V1 (decisions.md, "recomendação do Parker por delegação", 2026-12-08): "Esquecer por id + export sem LLM (por regra) + triagem: sim. A triagem do Sammy é feita dentro da G-ops do import (G-6/G-9): ele vê a lista exportada (contagem e varredura por regra de termos de cliente/empregador) e dá o \"go\" do import; sem esse go, nada real entra." - criteria 17, 22, 23, 31; Assumptions; Out of scope
- V2: "G2 em texto do próprio Sammy: não. A delegação literal do Sammy (2026-12-08) cobre o G2 do AXON; o que é produção/servidor continua com ele em cada G-ops, com comando exato." - Assumptions
- V3: "\"inconclusivo\" nunca escolhe \"substituir\"; piloto estende até mínimo de casos por modo, teto 14 dias: sim." - criteria 32, 35; Assumptions
- V4: "Prazos: na parada, o app AXON sai da Nora na hora; Sammy tem até 12 h para os passos de rollback dele; G3 até 3 dias depois do fim do piloto: sim." - criteria 34; Assumptions
- Ines I-01 a I-04 (decisions.md): "aceitas como propostas em break-ines.md" - criteria 8, 12, 19, 24, 26, 27, 28, 29, 31; Assumptions
- Q1, Q2, Q3 e Q5 (Parker, mensagem 7d675d2b, 2026-12-08): "Suas Q1, Q2 (a), Q3 e Q5: aceitas como recomendou (por delegação)." - criteria 10, 11, 14, 15, 16, 32; Assumptions
- Q7 (Parker, 2026-12-08T23:06:32-03:00, "recomendação do Parker por delegação"): "Manter a Nora; veredito esperado completar provisório; prova de substituir em cadeia nova." - Assumptions
- G2 (Parker, 2026-12-08T23:06:32-03:00, por delegação do Sammy de 2026-12-08): "recomendação do Parker por delegação" = Aprovar - Approved; Assumptions

## Differences from the source

None - the product matches the source; não há tela, e a fonte é o G1 e as decisões V1 a V4 desta cadeia. Duas mudanças de valor ficam escritas: a "soma de ids" vira o md5 das chaves em ordem (Q3, aceita); o teto do Postgres vira 512M (Assumptions, G1 item 3).

## Sources

- `Shared/cadeias/20261219-axon-fase4/decisions.md` - binding - G1 de 15 itens, V1 a V4 e o aceite das correções da Ines
- `Shared/cadeias/20261219-axon-fase4/break-ines.md` e `break-vera.md` - non-binding - user: "recomendação do Parker por delegação" - os 10 altos e as correções propostas
- `Shared/evidence/parker/axon-roadmap-confiabilidade.md` - binding - a Fase 4, o portão 5 e o "D5 trocar"
- `Shared/discovery/openbot-issues-r2/RESUMO.md` r2 - non-binding - user: "recomendação do Parker por delegação" - R9 a R11, F-58 a F-79
- `Shared/evidence/axon/chain-20261130-axon-slices/slices.md` (fatia 4, D-D) e `Shared/discovery/axon-design/DEFINICAO.md:9-11` (D6, 25% livre) - binding - o que precisa vir antes de dado real, e a folga de RAM
- `Shared/cadeias/20261217-axon-fase3/plan.md` (l. 194-197, 417, 423) e `result.md` - binding - as pendências da Fase 4
- `Shared/cadeias/20261214-axon-i01-validade/plan.md` (Q4) e `Shared/evidence/rita-20261214-axon-i01-validade/findings.json` (F1) - binding - as metas do M3 e o achado
- `Shared/evidence/jay-20261214-axon-i01-validade/m3-final2/` - binding - o conjunto congelado
- `Shared/cadeias/20261205-backup-borgbase/` e `Shared/cadeias/20261211-openbot-memoria/` - non-binding - user: "recomendação do Parker por delegação" - borgmatic e RAM
- AXON `master` 8c88baa, lido em 2026-12-08:
  - `src/axon/__main__.py:27-31, 173-246`;
  - `src/axon/mcp/server.py:47-58, 423-505, 545-592, 750-755`;
  - `src/axon/store/opening.py:33-127, 207-262`, `pg_migrations.py`, `adoption.py:118-170`;
  - `pg_decision_repository.py:70-95`, `pg_session_repository.py:145`, `pg_activity_repository.py:38, 109`;
  - `migrations/pg/0012_consolidation.sql:49-73`, `0013_partition_provenance.sql:93`;
  - `src/axon/observability/traced_tool.py:92-131, 335, 355, 375`, `trace_store.py:104`;
  - `src/axon/validity/facts.py:59-118`, `src/axon/config/runtime.py:553-614`, `src/axon/identity.py:28-92`;
  - `docs/storage.md:136-260`, `docker-compose.yml`, `pyproject.toml:40-57`, `.github/workflows/ci.yml:7-10`
- VPS, lido em 2026-12-08:
  - `/lib/systemd/system/borgmatic.timer`, `/etc/timezone`, `50-openbot-pin.conf`, `/sys/fs/cgroup/system.slice/openbot.service/memory.*`;
  - as contagens de nomes de ferramenta e a linha "You have N saved memories" nos transcripts da Nora, sem ler texto;
  - `openbot.show_setting` e `openbot.list_mcp_servers`
