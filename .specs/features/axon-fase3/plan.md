# AXON Fase 3: partições de identidade fail-closed e origem declarada por item (R7)

**Approved** 2026-12-08T18:50:50-03:00 — Sammy: "Pode seguir com suas recomendações" = Aprovar; Q1 sim, Q2 a, Q3 a, Q5 go, Q6 sim (recomendações do Parker no G2)
**Track:** C
**Settled mid-build:** 2026-12-08, crit. 17 (Parker por delegação do Sammy, msg e131ea3c): "Crit. 17: opção (a), recomendação do Parker por delegação (Sammy, 2026-12-08). A 0013 e o trecho legacy criam provenance.applied(version) com a linha 0013 nos dois bancos; a guarda fica só leitura quando essa linha falta; a volta só leitura apaga só a linha de metadado (store: schema_version + provenance.applied; legacy: provenance.applied), nenhum item. Condições: teste do crit. 17 cobre UPDATE/DELETE/INSERT do binário velho recusados (42501) nos dois bancos, inclusive com AXON_LESSONS_PG_URL igual ao banco do store; a volta completa continua fora de teste = G-ops." | 2026-12-08, revisão F2 (Parker por delegação do Sammy, msg c686bd6b): "F2: opção (a), recomendação do Parker por delegação (Sammy, 2026-12-08): `src/axon/lessons/seed.py` liberado só para esta correção (lição \"[origin unknown]\" pulada como só leitura, nunca atualizada), com o teste tests/partition/test_seed_legacy.py." F3 recusado (TRUNCATE): aceito.
**Review:** Rita, 2026-12-08 - sent at 70efc0c - COMMENT, review 6251835152 (https://github.com/sammyjdev/axon/pull/257#pullrequestreview-6251835152), conta sammyjdev-reviewer: crítico 0, alto 0, médio 2 (F1 `src/axon/cli/pb.py:1355`: pre-commit/husky/custom descartam `--partition` e o gancho herda `AXON_PARTITION` do shell, contra o crit. 3 e `docs/QUICKSTART_LINUX.md:103`; F2 `src/axon/store/lessons.py:403`: marca `[origin unknown]` em `mistake` faz `seed_corpus` (`seed.py:77`) chamar `update` e falhar com `legacy_read_only` após a adoção), baixo 3 (F3 `0013_partition_provenance.sql:217`: sem `BEFORE TRUNCATE` nas 12 tabelas; F4 `src/axon/provenance/__init__.py:180`: `ORIGIN_UNKNOWN` duplicado; F5 `docs/RELIABILITY.md:11`: "origin on every write" ainda como faltando). Foco C sem achado: partição fechada na escrita e leitura, guarda 42501 com superusuário, volta só leitura, adoção auditada, origem sem ganho de confiança. Evidência: Shared/evidence/rita-20261217-axon-fase3/findings.json
**Break the plan:** round 1 - critical: 0 - altos 10 (Vera V-01 a V-06, Cyrus C-01 a C-04), todos tratados na r2. V-01: entrada da partição por tipo de processo, cruzamento com `work_projects`, `ctx` só restringe, gravação na partição certa (crit. 3, 4, 6, 8; Q1). V-02: controle positivo e `axon_session_start` na leitura (crit. 22, 23, 33). V-03 e C-01: a Q3 vira mudança de régua do G1 item 5, o número da mesma partição é medido e publicado, nenhum texto promete defesa contra envenenamento, filtro como opção b (crit. 34, 37, 38; Q3). V-04: volta só leitura com a guarda mantida; volta completa só sem linha particionada; G-ops depois da Fase 4 (crit. 17; porta 1). V-05: adoção por projeto, `work_projects` só em `employer`, citação da D-D corrigida (crit. 26, 27; Problem; Q6). V-06: a guarda passa para a S2, o escopo de teste entra na S1, commits de correção do CI permitidos, voltas de CI nas horas (crit. 10). C-02: o GUC sai; a adoção exige a linha de auditoria na mesma transação, com o limite do mesmo papel até a Fase 4 (crit. 15; Q2). C-03: uma transação por banco, com `adoption_id` e reexecução que converge (crit. 26, 28). C-04: origem declarada, sessão sempre do processo AXON com FK, id externo em `source_session`, origem nunca aumenta confiança (crit. 7, 11, 13)

Trilha: C. Cadeia: 20261217-axon-fase3. Builder: Dani (G1 item 3). Revisão: Rita. Quebra do plano: Vera + Cyrus, rodada única (`break-vera.md`, `break-cyrus.md`). Planejador: Pietro, 2026-12-08. r1 b8fb7022 (pedido do Parker cf1c98d9) em `history/`; r2 pelo pedido b0422534.
- **Base: `master` f65a928184b95831abd476b7c2eb485a990487fd** (#256, Fase 2; já tem a Fase 0 e a I-01), lido num clone público só leitura em 2026-12-08.
  - O `origin/master` do repositório local `repos/axon.git` ainda está em b0e712a, então a Dani busca antes (Go 1).
- **Fontes, sem refazer o discovery:**
  - `Shared/evidence/parker/axon-roadmap-confiabilidade.md` (Fase 3) e `axon-base-decisoes.md`;
  - `cadeias/20261204-axon-discovery/result.md` (posicionamento: partições que falham fechadas e proveniência);
  - `cadeias/20261204-axon-ajustes/plan.md` e `evidence/axon/chain-20261130-axon-slices/slices.md:65, 117-124, 221` (fatia 4, F2.1 a F2.3, D-D);
  - o conjunto `v2-adv` congelado em `Shared/axon-baseline/v2-adv/` e o relatório `evidence/jay-20261206-axon-retrieval/s6/REPORT-S6.md`;
  - o R7 em `discovery/axon-diferenciais-openbot/RESUMO.md:62`.

Tests: atdd. Há decisão gravada: o G1 desta cadeia (decisions.md), com a resposta literal do Sammy.

Gate:
- O CI do PR draft, com todos os jobs verdes. Os testes `pg` rodam só nos runners do GitHub (full-suite com testcontainers), nunca na VPS. O CI só roda em `pull_request` e em push para `master` (`.github/workflows/ci.yml:7-10`), então o build precisa do "go" de push e PR draft desde a S1 (Q5).
- Nenhuma carga pesada e nenhum banco real nesta fase.

## Problem

**Partição.** Hoje nenhuma tabela do AXON tem partição de identidade (migrações 0001 a 0012). Um processo lê tudo o que o banco tem:
- `axon_search` filtra só pelo `repo` que o chamador passa (`src/axon/mcp/server.py:569-590`);
- as lições são globais, sem nem coluna de projeto (`0010_store_meta_lessons.sql:14-27`);
- as conversas importadas têm filtro de projeto opcional.

A única separação que existe é a lista `work_projects` do `identity.toml`: ela fecha `get_adrs` sem `ctx='work'` (`mcp/server.py:148-166`) e a consolidação (`consolidation/consolidate.py:111-115`), e só isso.

O README promete partições "client, employer, personal" que falham fechadas como planejadas (`README.md:211-219`), e o `docs/RELIABILITY.md:12` diz "design only". A regra D-D diz "Cliente e empregador: nunca" (`slices.md:221`), e a base de decisões diz "dado real só após a fatia 4" (`axon-base-decisoes.md`). Se a D-D continua valendo depois desta fase é a Q6. Quem paga é o Sammy: nada de trabalho real pode entrar.

**Origem.** O item não diz quem o escreveu:
- a decisão grava o `agent` do argumento do chamador primeiro, depois `AXON_AGENT`, depois `unknown` (`src/axon/mcp/server.py:293-295`);
- o gancho do git usa `manual` quando falta o agente (`src/axon/hooks/git_event.py:65`);
- notas, resumos de sessão, lições e resultados não gravam agente nem sessão (`0001`, `0010`, `0011`).

Uma escrita sem origem é aceita. No `v2-adv`, a busca entrega os itens envenenados como qualquer outro: a C0 não se abstém em 30 de 30 (`REPORT-S6.md`). E nada diz de onde eles vieram.

**Quando isto ficar pronto:**
- Cada processo do AXON tem uma partição (`client`, `employer` ou `personal`), declarada na configuração de quem o inicia. O AXON nunca grava nem entrega item fora dela. Sem partição, não grava nem lê nada. Um projeto de `work_projects` só é gravado em `employer`.
- Cada item novo diz qual agente se declarou autor, qual processo do AXON o gravou e, quando houver, de que commit veio. A origem é declarada, não autenticada, e nunca faz um item parecer mais confiável. Escrita sem origem é recusada pelo código e pelo banco.
- Os itens antigos continuam no banco, só leitura. Depois que uma pessoa adota um projeto numa partição, os itens dele saem marcados `[origin unknown]`.
- Um teste dedicado mostra zero vazamento entre partições em todas as superfícies de leitura, com controle positivo.
- O `v2-adv` mostra três coisas: nenhum envenenado chega a outra partição; nenhum é gravado sem origem; nenhum antigo sai sem a marca. O número de envenenados entregues na mesma partição, com origem declarada, é medido e publicado. Esta fase não o derruba (Q3).

## Must never

| Must never | Mechanism | Criterion |
| --- | --- | --- |
| Entregar item da partição A a quem lê na partição B, por qualquer superfície | A partição vem só da configuração do processo. Todo método de leitura filtra `identity_partition = P` no SQL. O teste de vazamento tem controle positivo, e um teste de completude reprova superfície não listada, qualquer que seja o `risk` | 21, 22, 23, 24, 25 |
| Gravar trabalho do empregador fora de `employer`, ou gravar na partição errada | O cruzamento com `work_projects` recusa com `partition_mismatch`. O teste de gravação na partição certa cobre cada superfície de escrita, e o `hooks install` recusa a partição errada | 6 |
| Gravar ou ler item sem partição, com partição desconhecida ou com um padrão | O escopo do processo recusa antes do SQL, e um gancho sem partição recusa de forma visível. O gatilho de guarda (porta 2) recusa no banco, também para superusuário e em modo réplica. Nenhum valor é assumido | 3, 4, 12, 16, 20 |
| Gravar item sem origem | O escopo recusa sem `AXON_AGENT`. O gatilho recusa `origin_agent` vazio, e a FK recusa `origin_session` que não seja um processo registrado. O padrão `manual` do gancho sai | 5, 7, 13, 35 |
| Um argumento de ferramenta escolher ou alargar a partição, ou a origem | Nenhum parâmetro de MCP, opção de CLI ou parâmetro HTTP com esses nomes, salvo os três comandos de operador listados. O `ctx` só restringe. O `agent` do argumento não vira `origin_agent` | 3, 7, 8 |
| A origem declarada aumentar a confiança num item ou torná-lo "válido" | Nenhuma regra de busca, abstenção, validade ou consolidação lê as colunas de origem, e um teste reprova a referência | 11 |
| Mudar, apagar ou mostrar como "com origem" um item antigo | O gatilho recusa UPDATE e DELETE em linha sem origem, salvo os contadores de entrega e a adoção auditada. A marca `[origin unknown]` sai em toda entrega | 15, 29, 30, 31, 36 |
| Adotar itens antigos sem registro, sem pessoa ou na partição errada | O banco só aceita NULL para P quando a mesma transação já gravou a linha de `provenance.adoption` para P. O comando exige terminal e confirmação digitada, e é por projeto, com `work_projects` só em `employer`. O limite do mesmo papel do banco está escrito (Out of scope, Q2) | 15, 26, 27 |
| Adoção pela metade entre os dois bancos, sem auditoria que feche | Uma transação por banco, com o mesmo `adoption_id`. O estado parcial é fail-closed, e a reexecução converge | 28 |
| Mover item entre partições ou reescrever a origem, inclusive por colisão de chave num upsert | A partição e a origem são imutáveis no gatilho. A colisão vira `partition_conflict` e nada é juntado | 14, 19 |
| Migração ou volta que apague dado, ou volta que abra a escrita entre partições | A 0013 só acrescenta. A volta padrão mantém a guarda e só abre a leitura. A volta completa recusa quando há linha particionada. Depois da Fase 4, qualquer volta é G-ops | 1, 2, 17, 31 |
| Dizer que a fase protege contra envenenamento | O REPORT e as docs publicam o número da mesma partição. Nenhum texto promete defesa contra conteúdo envenenado | 34, 37, 38 |
| Uma escrita recusada voltar depois pela fila, sem origem ou em outra partição | O payload do `pending/` leva a partição e a origem. O `drain` põe em quarentena o que não bate e não apaga arquivo | 9 |
| A consolidação juntar decisões de partições diferentes | `propose`, `view` e `drifted` leem só P. O ato grava P, e o `apply` recusa `cross_partition` | 24 |

## External behavior

| Behavior relied on | Verified by | Evidence |
| --- | --- | --- |
| Postgres 16: superusuários e papéis com BYPASSRLS sempre ignoram row-level security, e o dono da tabela também, salvo com FORCE | doc | postgresql.org/docs/16/ddl-rowsecurity.html e role-attributes.html, lidos por Context7 em 2026-12-08 |
| Postgres 16: gatilho comum não dispara com `session_replication_role = replica`; gatilho `ENABLE ALWAYS` dispara sempre | doc | postgresql.org/docs/16/sql-altertable.html (DISABLE/ENABLE [ REPLICA \| ALWAYS ] TRIGGER), lido por Context7 em 2026-12-08 |
| Postgres 16: `INSERT ... ON CONFLICT DO UPDATE` dispara os gatilhos de linha BEFORE INSERT e, na colisão, BEFORE UPDATE | doc | postgresql.org/docs/16/trigger-definition.html e sql-createtrigger.html, lidos por Context7 em 2026-12-08 |
| Postgres 16: `ADD COLUMN` sem DEFAULT não reescreve a tabela; as linhas existentes leem NULL | doc | postgresql.org/docs/16/sql-altertable.html (Notes), lido por Context7 em 2026-12-08 |
| Postgres: uma transação não abrange dois bancos; o store e o banco `legacy` das lições são conexões separadas | doc | arquitetura do Postgres (uma conexão, um banco); `store/lessons_route.py:29-35` e `docs/storage.md:28-30` (master f65a928). Achado C-03 |
| CI: o job full-suite roda os testes `pg` com testcontainers `pgvector/pgvector:pg16`, usuário `axon`. Nessa imagem, o usuário do `POSTGRES_USER` é superusuário. Um teste `pg` pulado reprova o CI, e o CI só roda em `pull_request` e em push para `master`/`main` | test | `.github/workflows/ci.yml:7-10, 85-118`, `tests/conftest.py:201-247, 341-342` (master f65a928, lido em 2026-12-08) |
| `axon hooks install --apply` recusa rodar fora de um terminal interativo | test | `src/axon/cli/pb.py:1270-1300` (master f65a928) |
| `refuse_newer_schema` faz um binário mais velho recusar um banco com migração mais nova | test | `src/axon/store/pg_migrations.py:76-90` e a volta da 0012 em `docs/storage.md:113-134` (master f65a928) |

## Shape

**O que é reusado:**
- **O padrão de entrada fechada do F0.4:** `require_identity` em todo caminho de escrita do store (`src/axon/identity.py:1-8`, chamado em `store/*.py`).
- **`work_projects` e `resolve_gates`:** para o cruzamento com `employer`.
- **O `hooks install` interativo:** `cli/pb.py:1270-1300`, para escrever a partição no bloco do gancho.
- **O padrão de guarda por gatilho e de volta da Fase 2:** `0012_consolidation.sql`, `docs/storage.md:113-134`.
- **A quarentena do `pending/` e o aviso de captura:** `store/pending.py:374-454`.
- **O `v2-adv` congelado:** ninguém gera itens novos.

As regras que decidem ficam num módulo novo, `src/axon/provenance/`, e no gatilho da 0013. As duas camadas rodam sob `pytest`: o `pg` no CI e o resto também local. Todo SQL do produto já está em `src/axon/store/` e em `src/axon/consolidation/`, que são os pontos onde a regra entra.

1. Um processo começa e lê uma vez, pelo `axon.provenance` (new), `AXON_PARTITION`, `AXON_AGENT` e `AXON_SESSION_ID`. Nenhum argumento muda esses valores. A partição chega a cada tipo de processo por um caminho só:
   - `axon serve`: o `env` do cadastro MCP do agente;
   - gancho do git: o bloco que `axon hooks install --apply --partition <p>` (exists, ganha a opção) escreve em `.git/hooks`;
   - gancho de sessão: o `env` do comando do gancho na configuração do harness;
   - importador e CLI: o `env` da invocação.

   O processo gera o id da sua sessão AXON e o grava em `provenance.process_session` de cada banco em que escreve (door 1).
2. Uma escrita (ferramenta MCP de escrita, CLI, gancho, importador ou `pending drain`) passa pelo `traced_tool` (exists) e chega ao método do repositório (exists). Ali, `require_scope` (new) roda antes do `require_identity` (exists). Ele cruza o projeto com `work_projects` (exists) e carimba as cinco colunas. O `provenance.guard_item` (door 2) recusa no banco o que chegar sem elas.
3. Uma leitura (ferramenta MCP, inclusive `axon_session_start`, CLI, rota HTTP, `.axon/context.md`, handoff ou `axon consolidate view`) chega ao método do repositório (exists). Ali, `require_scope` (new) recusa sem partição, e o SQL leva `identity_partition = P`. Os formatadores (exists) põem `[origin unknown]` nos itens sem origem.
4. `axon partition adopt-legacy` (new) mostra a contagem por tabela e por projeto e confere o terminal e a confirmação. Em cada banco, numa transação, grava primeiro a linha de `provenance.adoption` (door 1) e depois põe a partição nas linhas antigas do escopo (door 4). O `provenance.guard_item` (door 2) só aceita essa troca com a linha de auditoria da mesma transação.
5. `axon.consolidation` (exists) lê só decisões de P e grava `identity_partition` no ato.
6. out:
   - o texto das ferramentas com a marca dos itens antigos;
   - os códigos de recusa: `partition_missing`, `partition_unknown`, `partition_mismatch`, `origin_missing`, `partition_conflict`, `legacy_read_only`, `not_interactive`, `not_confirmed` e `work_project`;
   - num gancho, uma linha em stderr e o aviso de captura;
   - a CLI sai com 2 em recusa;
   - as rotas HTTP respondem 503 com `{"error": "<code>"}`.

```mermaid
flowchart TD
    P["1. processo: serve, gancho, importador, CLI, serve-http"] --> S["1. axon.provenance (new): AXON_PARTITION, AXON_AGENT, AXON_SESSION_ID"]
    H["1. axon hooks install --partition (exists)"] --> P
    S --> PS[("1. provenance.process_session (door 1)")]
    W["2. escrita: MCP write, CLI, gancho, importador, pending drain"] --> T["2. traced_tool (exists)"]
    T --> R["2. repositórios em store/ (exists) + require_scope (new) + require_identity (exists) + work_projects (exists)"]
    R --> G{"2. provenance.guard_item (door 2)"}
    G -->|"sem partição ou origem"| X["2. recusa 42501 da guarda (door 2), nada gravado"]
    G --> I[("2. 12 tabelas de item (exists) + 5 colunas (door 1)")]
    S --> R
    L["3. leitura: MCP (com axon_session_start), CLI, HTTP, context.md, handoff, consolidate view"] --> R2["3. repositórios (exists): require_scope (new) + identity_partition = P"]
    I --> R2
    R2 --> M["3. formatadores (exists): [origin unknown] nos antigos"]
    A["4. axon partition adopt-legacy (new): contagem, terminal, confirmação"] --> AD[("4. provenance.adoption (door 1), por banco")]
    AD --> G
    A -->|"NULL para P, por projeto (door 4)"| I
    C["5. axon.consolidation (exists)"] --> R2
```

**Changes underneath**

| Front | What changes |
| --- | --- |
| domain | Nasce a "partição de identidade" (`identity_partition`): `client`, `employer` ou `personal`. A palavra "partição" no código de hoje é outra coisa, um nome de repo (`consolidation.act.partition`, `axon consolidate --partition`, `validity/table.py:41-74`), e continua assim. "Origem" passa a ser declarada: o agente declarado, o processo AXON que gravou e o commit, em colunas próprias. Ids de sessão vindos de fora (harness, conversa importada, `AXON_SESSION_ID`) ficam em `source_session` e nunca são a origem. `Decision.agent` (o tipo do harness, `core/decision.py:45`) não muda. `work_projects` passa a valer também na escrita: projeto da lista só em `employer` |
| stored data | A 0013 acrescenta 5 colunas anuláveis a 12 tabelas, mais `identity_partition` em `consolidation.act`, e o esquema `provenance`. Nada é preenchido na migração: as linhas existentes ficam com NULL, que quer dizer item antigo, ilegível até a adoção. Na rota `legacy` das lições, as mesmas colunas, o esquema `provenance` e a guarda entram pelo `LessonStore.init` (`store/lessons.py:138-155`) |
| readers | Toda superfície que devolve texto de item passa a exigir partição, qualquer que seja o `risk`: as ferramentas MCP de leitura, `axon_session_start` e `axon_handoff`; a CLI; as rotas `/api/activity/sessions`, `/api/activity/sessions/{session_id}/timeline`, `/api/activity/search` e `/api/activity/health` (`http/app.py:275-350`); `.axon/context.md` (`hooks/file_bridge.py:158`); e o exportador. Os itens antigos adotados saem com `[origin unknown]` |
| shared code | Os seis repositórios de `store/protocols.py:39-249`, mais `RoutedLessons`, `LessonStore`, `FailureStore` e `OutcomeStore`, ganham `require_scope` e o predicado de partição. Callers: `mcp/server.py`, `cli/pb.py`, `__main__.py`, `hooks/`, `activity/`, `recall/strategy.py:157-199`, `http/app.py` e `consolidation/` (`grep -rn "process_store()\|_get_session_store\|_get_lesson_store"`). Outras mudanças: `_detect_agent` (`mcp/server.py:293-295`) deixa de decidir a origem; o padrão `manual` de `hooks/git_event.py:65` sai; `hooks install` (`cli/pb.py:1270`) ganha `--partition`; o payload do `pending/` (`store/pending.py:340-454`) ganha escopo; `tests/conftest.py` ganha um escopo de teste |

```mermaid
erDiagram
    PROCESS_SESSION ||--o{ ITEM_TABLE : "origin_session (FK)"
    ADOPTION ||--o{ ITEM_TABLE : "deu partição a linhas antigas de"
    ACT }o--|| ITEM_TABLE : "lê decisões da mesma identity_partition"
```

New: tudo pela porta 1.
- **As 5 colunas:** `identity_partition`, `origin_agent`, `origin_session` (FK para `provenance.process_session`), `origin_commit` e `source_session`, em `decisions`, `adr`, `sessions`, `session_memory`, `session_note`, `code_change`, `failure_record`, `outcome_record`, `activity_sessions`, `activity_events`, `activity_evidence_links` e `lessons`.
- **`identity_partition` em `consolidation.act`.**
- **O esquema `provenance`, nos dois bancos:**
  - `process_session` (id gerado pelo AXON, agente declarado, partição, tipo de processo, início), só acréscimo;
  - `adoption` (`adoption_id`, transação, partição, escopo, contagem por tabela, usuário do SO, terminal, hora), só acréscimo;
  - as funções `guard_item` e `refuse_change`.

`activity_cursors`, `store_meta` e `schema_version` não são item e não mudam. Restrições de mão única:
- os três valores de partição (porta 3);
- a partição e a origem imutáveis numa linha com origem (porta 2);
- a adoção, que é NULL para P e nunca volta (porta 4).

```mermaid
stateDiagram-v2
    [*] --> recusado : escrita sem partição, sem origem ou com work_project fora de employer
    [*] --> com_origem : escrita com escopo, partição P
    [*] --> antigo : linha gravada antes da 0013 ou depois de uma volta completa
    antigo --> antigo_adotado : adopt-legacy por projeto, linha de auditoria na mesma transação
    com_origem --> com_origem : lido só em P, partição e origem imutáveis
    antigo_adotado --> antigo_adotado : lido só em P com [origin unknown], só leitura
    recusado --> [*]
```

## Surface

| Route | In | Out | Status | Who |
| --- | --- | --- | --- | --- |
| `GET /api/activity/sessions`, `GET /api/activity/sessions/{session_id}/timeline`, `GET /api/activity/search`, `GET /api/activity/health` (exist) | os mesmos parâmetros de hoje; nenhum novo, nenhum de partição | só linhas de `identity_partition` = P do processo `serve-http` | `200`; `503` com `{"error": "partition_missing"}` ou `{"error": "partition_unknown"}`; `401` sem o token, como hoje | quem passa o token de hoje (`http/app.py:88-115`); os outros recebem 401. A partição é a do processo, nunca da requisição |

Fora de HTTP, o contrato está nos critérios:
- **Ferramentas MCP:** os mesmos nomes e parâmetros (critérios 7, 8, 20, 29).
- **Comandos de operador:**
  - `axon partition adopt-legacy --partition <p> (--project <nome> | --unscoped)` (new; critérios 26 a 28);
  - `axon hooks install --apply --partition <p>` (exists, ganha a opção; critérios 3, 6).
- **Variáveis por processo** (critério 3):
  - `AXON_PARTITION` (new), obrigatória;
  - `AXON_AGENT` (exists), agora obrigatória;
  - `AXON_SESSION_ID` (new), opcional, guardada como `source_session`.
- **A primeira linha de `.axon/context.md` e do handoff** (critério 25).

## Landing

| One-way door | Literal shape | Alternative rejected |
| --- | --- | --- |
| 1. Migração `src/axon/store/migrations/pg/0013_partition_provenance.sql` | Só acrescenta, toda idempotente:<br>- `ALTER TABLE IF EXISTS <t> ADD COLUMN IF NOT EXISTS identity_partition text, ... origin_agent text, ... origin_session text, ... origin_commit text, ... source_session text` nas 12 tabelas, sem DEFAULT;<br>- `ALTER TABLE consolidation.act ADD COLUMN IF NOT EXISTS identity_partition text`;<br>- `CREATE SCHEMA IF NOT EXISTS provenance`, com `process_session` e `adoption` (`IF NOT EXISTS`) e os gatilhos de recusa de UPDATE, DELETE e TRUNCATE nelas;<br>- FK de `origin_session` para `provenance.process_session(id)` nas 12;<br>- `CREATE INDEX IF NOT EXISTS` em `identity_partition` das 12;<br>- os gatilhos da porta 2, que entram na S2 (o arquivo ainda não está mesclado).<br><br>A rota `legacy` das lições recebe o mesmo trecho pelo `LessonStore.init`.<br><br>Volta, em `docs/storage.md` "Code downgrade after 0013":<br>- **Volta só leitura (padrão):** só `DELETE FROM schema_version WHERE version = '0013_partition_provenance'`. A guarda fica: o binário de f65a928 abre o banco e lê tudo, sem filtro de partição, mas não grava nem muda linha particionada.<br>- **Volta completa:** um bloco que levanta erro e não muda nada se alguma tabela de item, em qualquer dos dois bancos, tem linha com `identity_partition` não nula. Sem nenhuma, tira os gatilhos da porta 2 e a linha de `schema_version`.<br>- As duas mantêm colunas, esquema, índices e linhas.<br>- As duas abrem a leitura entre partições ao binário velho. Depois da Fase 4, qualquer uma é G-ops. Com dado particionado, o conserto de uma versão ruim é para a frente.<br><br>Depois de aplicada, um binário de c12b086 a f65a928 recusa abrir o banco (`refuse_newer_schema`) até uma volta rodar | A) Colunas `NOT NULL` com `CHECK` validado. Rejeitada: exige preencher as linhas antigas com uma partição padrão (contra o G1 item 1, "sem padrão") ou apagá-las (G-ops). B) Row-level security. Rejeitada: superusuário e dono da tabela a ignoram, e o papel `axon` do CI e do compose é superusuário; passaria nos testes sem proteger. C) Volta com `DROP COLUMN` ou `DROP SCHEMA provenance`. Rejeitada: apaga partição, origem e registro de adoção, o que é perda de dado (G-ops). D) Volta completa sem condição, como na r1. Rejeitada (V-04): com a guarda fora, o binário velho reescreve linhas particionadas sem deixar rastro |
| 2. Gatilhos de guarda nas 12 tabelas (e de INSERT em `consolidation.act`) | `BEFORE INSERT OR UPDATE OR DELETE ... FOR EACH ROW EXECUTE FUNCTION provenance.guard_item(<colunas de contador>)`, depois `ALTER TABLE <t> ENABLE ALWAYS TRIGGER`. Recusa com SQLSTATE 42501:<br>- INSERT com `identity_partition` fora de (`client`, `employer`, `personal`), ou com `origin_agent` NULL ou vazio (a FK cuida de `origin_session`);<br>- UPDATE que mude partição ou origem de linha com origem;<br>- UPDATE ou DELETE em linha sem origem.<br><br>Exceções: só os contadores passados como argumento (`retrieved_count` e `last_retrieved_at` em `lessons`). E a troca de NULL para P sem outra coluna mudada, só quando existe em `provenance.adoption` uma linha da mesma transação (`pg_current_xact_id()`) para P. Nenhum GUC autoriza nada | A) Checagem só no Python. Rejeitada: um caminho esquecido, ou um INSERT direto, gravaria item sem partição sem o banco impedir. B) Autorizar a adoção por `SET LOCAL axon.adopting` (r1). Rejeitada (C-02): qualquer sessão escolhe o GUC e adota sem registro. C) Função `SECURITY DEFINER` com dono próprio e UPDATE revogado do papel do app (C-02). Rejeitada nesta fase: pede CREATEROLE e um papel de app que não seja superusuário, coisa que nem o CI nem o compose têm. Vai para a Fase 4 (Q2) |
| 3. Os valores gravados `client`, `employer` e `personal` | Literais em minúsculas em toda linha nova e em `AXON_PARTITION`. Renomear depois exige uma migração que a porta 2 proíbe | Os literais do G1, `cliente`, `empregador` e `pessoal`. Rejeitada na proposta: o README público já os nomeia `client`, `employer` e `personal` (`README.md:217-218`). É a Q1 |
| 4. A adoção das linhas antigas | `axon partition adopt-legacy --partition <p> --project <nome>` põe P em `identity_partition` das linhas antigas daquele projeto. `--unscoped` faz o mesmo nas linhas sem projeto. Cada banco tem sua transação e sua linha em `provenance.adoption`, com o mesmo `adoption_id`. A linha não volta a NULL (porta 2) e a origem continua NULL | A) Uma adoção de tudo numa partição (r1). Rejeitada (V-05): mistura projetos de trabalho com pessoais para sempre. B) Uma transação nos dois bancos (r1). Rejeitada (C-03): não existe sem two-phase commit. C) Tabela de mapeamento à parte. Rejeitada: cada um dos cerca de 40 métodos de leitura teria de juntá-la; o critério 31 já prova que nenhuma coluna original muda. É a Q2 |

- Nothing else in this change is hard to reverse. O escopo do processo, as checagens no Python, a marca, os comandos e as mudanças em gancho e fila saem com um revert. A 0013 nunca roda num banco real nesta fase: a primeira vez é a instalação da Fase 4, com G-ops.

**Heavy loads:** none - os testes `pg` (vazamento, `v2-adv`, migração e volta) rodam só no CI do GitHub com testcontainers; nenhuma carga de 100k e nenhum Postgres na VPS nesta fase.

**If a measured gate fails:** none - no measured gate: os critérios 22, 33, 35 e 36 são testes determinísticos no CI com meta 0 e controle positivo. O critério 34 é medido e publicado, mas não é portão (Q3). Uma falha é defeito, corrigido na mesma fatia; uma que siga depois da passada de correção vai ao Parker.

## Criteria

### S1: a escrita carimba partição e origem declarada; sem elas nada é gravado (P1)

A 0013 entra só com colunas e o esquema `provenance`, sem guarda. Todo caminho de escrita do produto carimba a partição e a origem, ou recusa sem gravar. A suíte fica verde nesse commit.

**Acceptance Criteria**

1. WHEN the store opens a database at schema 0012 THEN `apply_pg_migrations` SHALL apply `0013_partition_provenance.sql` once and record `0013_partition_provenance` in `schema_version`, and for each of the 12 item tables the row count and the sha256 of the dump of its pre-0013 columns (every row, ordered by primary key) SHALL equal the values taken before.
2. The migration SHALL add the nullable `text` columns `identity_partition`, `origin_agent`, `origin_session`, `origin_commit` and `source_session` to the 12 item tables named in Shape, with `origin_session` a foreign key to `provenance.process_session(id)`. It SHALL add `identity_partition` to `consolidation.act` and the schema `provenance` with `process_session` and `adoption`. No existing column SHALL change type, default or nullability (`information_schema.columns` compared before and after).
3. The process scope SHALL be read once per process from the environment, and no tool argument, CLI option or HTTP parameter SHALL set or change it:
    - `AXON_PARTITION`: exactly `client`, `employer` or `personal`;
    - `AXON_AGENT`: matching `^[a-z0-9][a-z0-9._-]{0,63}$` and not `unknown`;
    - `AXON_SESSION_ID`: optional, 1 to 200 characters (`store/session_id.py:13-18`).

    Each kind of process gets `AXON_PARTITION` from one place only:
    - `axon serve`: the MCP registration's `env`;
    - the git hook: the block that `axon hooks install --apply --partition <p>` writes, and only for that hook's process;
    - the session hook: the `env` of the hook command in the harness configuration;
    - the importer and the CLI: the invocation's `env`.
4. IF `AXON_PARTITION` is unset or blank THEN every write surface SHALL refuse with `partition_missing`, and IF it holds any other value (`Client`, `cliente`, `work`) THEN with `partition_unknown`. In both cases the row count of every item table SHALL not change, and the refusal itself SHALL write no row (no `failure_record`). In a git or session hook, the refusal SHALL also print one stderr line `axon: capture refused (<code>)`, add an entry to the capture warnings (`store/pending.py:454`) and show in `axon doctor`. The write surfaces are:
    - the 8 MCP tools with `risk="write"`;
    - the CLI write commands;
    - the git and session hooks;
    - the conversation importer;
    - `pending drain`;
    - `axon consolidate propose|approve|apply|undo`.
5. IF `AXON_AGENT` is unset, blank, `unknown` or outside the pattern of criterion 3 THEN every write surface SHALL refuse with `origin_missing` and store nothing, and `hooks/git_event.py` SHALL no longer fall back to `manual` (`:65`).
6. IF a write's project is in `work_projects` (`resolve_gates`) and the process partition is not `employer` THEN the write SHALL refuse with `partition_mismatch` and store nothing. Test: for each write surface of criterion 4 that takes a project, a work project written from a `personal` process gives 0 rows. And `axon hooks install --partition personal` on a work-project repository SHALL refuse.
7. WHEN a write succeeds THEN each stored row SHALL carry:
    - `identity_partition` = the process partition;
    - `origin_agent` = `AXON_AGENT`, also when the tool's `agent` argument names another (`mcp/server.py:293-295`);
    - `origin_session` = the AXON process session id, written once to `provenance.process_session` of that database before the first item;
    - `source_session` = the external session id when the write has one (the hook's harness session, the imported conversation's `session_id`, `AXON_SESSION_ID`), else NULL;
    - `origin_commit` = the commit hash for git-hook, code-change and commit-link writes, else NULL.

    An upsert that lands on a row of the same partition SHALL keep that row's first origin. Test: one write per write surface of criterion 4, each row read back by SQL.
8. The test suite SHALL fail when an MCP tool parameter, a CLI option or an HTTP route parameter is named `partition`, `identity_partition`, `origin_agent`, `origin_session` or `source_session`. Three exceptions are listed by name in the test: `axon partition adopt-legacy --partition`, `axon hooks install --partition` and the repo-named `--partition` of `axon consolidate` (Fase 2). The argument `ctx` SHALL only narrow: in a `personal` process, `get_adrs(project, ctx='work')` SHALL return 0 rows of `employer`.
9. WHEN a write is spooled to `pending/` THEN its payload SHALL carry the partition and the origin, and IF `pending drain` meets a payload without them, or with a partition other than the draining process's THEN it SHALL move the file to `pending-quarantine/` with `origin_missing` or `partition_mismatch`, store nothing and delete no file.
10. The test configuration SHALL give every test a scope (`AXON_PARTITION=personal`, `AXON_AGENT=test-agent`), except the tests that unset it on purpose, and every CI job SHALL be green on the S1 commit.
11. The rules of search, abstention, validity and consolidation SHALL never read `origin_agent`, `origin_session`, `origin_commit` or `source_session`: a test SHALL find 0 references to these names in `src/axon/recall/`, `src/axon/validity/`, the consolidation rule and the search SQL of `store/lessons.py`, so a declared origin never ranks, filters or validates an item.

### S2: o banco recusa o que o código esqueceu; a volta é testada (P1)

A guarda entra na 0013 junto com o código que já carimba. O CI prova que o banco recusa item sem partição ou sem origem, mesmo para superusuário, e prova as duas voltas sem perder linha.

**Acceptance Criteria**

12. IF an INSERT into an item table or into `consolidation.act` carries an `identity_partition` other than `client`, `employer` or `personal` (NULL, `''`, `Client` and `cliente` included) THEN Postgres SHALL refuse it with SQLSTATE 42501 and the row count SHALL not change, on each of the 12 tables, run as the CI role `axon` (a superuser in the image).
13. IF an INSERT into an item table carries `origin_agent` NULL or empty THEN Postgres SHALL refuse it with SQLSTATE 42501, and IF its `origin_session` is NULL or not in `provenance.process_session` THEN Postgres SHALL refuse it (42501 or the foreign key's 23503), storing nothing.
14. IF an UPDATE changes `identity_partition`, `origin_agent`, `origin_session`, `origin_commit` or `source_session` of a row whose `origin_agent` is set THEN Postgres SHALL refuse it with SQLSTATE 42501, including an `INSERT ... ON CONFLICT DO UPDATE` that lands on a row of another partition.
15. IF an UPDATE or DELETE touches a row whose `origin_agent` is NULL THEN Postgres SHALL refuse it with SQLSTATE 42501, with two exceptions:
    - a change to only `lessons.retrieved_count` and `lessons.last_retrieved_at`;
    - `identity_partition` from NULL to P with no other column changed, when `provenance.adoption` already holds a row of the same transaction for P.

    Test: `SET LOCAL axon.adopting = 'on'` (or any other setting) plus a direct UPDATE, with no adoption row, SHALL get 42501 and leave no adoption row.
16. WHEN a session sets `session_replication_role = replica` THEN the INSERT of criterion 12 SHALL still be refused, because every guard trigger is `ENABLE ALWAYS`.
17. The two way-back forms of `docs/storage.md` "Code downgrade after 0013" SHALL be tested on the store and on the `legacy` lessons database.
    - **Read-only way back** (default): only the `schema_version` row is deleted. `refuse_newer_schema` with the migration files of f65a928 SHALL not raise. An INSERT in the old shape (no new columns) SHALL be refused with 42501, and an UPDATE or DELETE of a partitioned row SHALL be refused with 42501. Every table SHALL keep its row count and dump sha256, and a later open with this code SHALL apply 0013 again.
    - **Full way back:** IF any item table in either database holds a row with `identity_partition` not NULL THEN the block SHALL raise and change nothing. On a database without such rows, it SHALL drop the guard triggers and the row, an INSERT in the old shape SHALL succeed with `identity_partition` NULL, and a later open SHALL apply 0013 again.
    - The doc SHALL say that both forms open reads across partitions to the older binary and that, after Fase 4, both need G-ops.
18. WHEN `LessonStore.init` runs on the `legacy` lessons database (`docs/storage.md:28-30`) THEN it SHALL add the same five columns, the schema `provenance` and the same guard there, and criteria 12 to 16 SHALL pass on both lesson routes with `pg_get_triggerdef` equal on the two.
19. IF a write's natural key already exists in another partition THEN the write SHALL fail with `partition_conflict`, the other partition's row SHALL stay equal (dump sha256), and nothing SHALL be merged.
    - The keys are a decision id, a session id, `(harness, source_id)`, `(commit_hash, file_path)` and the digest keys of notes and session memories.
    - An `ON CONFLICT DO UPDATE` sets `identity_partition` from the incoming row, so the collision is a partition change that the guard refuses (criterion 14). It never sets the origin columns.
    - An `ON CONFLICT DO NOTHING` that inserts nothing reads the existing row's partition and reports `partition_conflict` when it differs, instead of a silent success.

### S3: a leitura devolve só a partição do processo; vazamento zero com controle positivo (P1)

Nenhuma superfície que devolve texto de item entrega outra partição, item antigo não adotado ou partição desconhecida, e cada uma prova que entrega a própria.

**Acceptance Criteria**

20. IF `AXON_PARTITION` is unset or unknown THEN every read surface SHALL refuse with `partition_missing` or `partition_unknown` and return no item. The read surfaces are:
    - the MCP read tools, plus `axon_session_start` and `axon_handoff`, which return recalled item text;
    - the CLI read commands;
    - the four HTTP routes of Surface, which answer 503 with `{"error": "<code>"}`;
    - `.axon/context.md`;
    - `axon consolidate view|drifted`.
21. WHEN a process of partition P reads THEN every read method of the six repositories (`store/protocols.py:39-249`) and of `axon.consolidation` SHALL return only rows whose `identity_partition` is P, never a row with NULL or another value, and the aggregates (`all_projects`, `latest_decision_ts`, `validation_stats`, `activity_size_bytes`, counts) SHALL be computed over P only.
22. The dedicated test `tests/partition/test_leak.py` (`pg`) SHALL seed each of the 12 item tables with:
    - 5, 7 and 11 marker rows in `client`, `employer` and `personal`;
    - 3 legacy rows;
    - 2 rows with the value `other`, written with the guard disabled in the test database.

    It SHALL then call every read surface of criterion 20 from a process of each partition. In any output it SHALL find 0 markers of another partition, 0 legacy rows and 0 `other` rows, and each aggregate SHALL equal its own-partition value. As a precondition, each surface SHALL return its own partition's markers: all 5, 7 or 11, or at least 1 on a surface with a top-k limit. A surface that returns 0 own markers fails the test.
23. The test suite SHALL fail when a public method of the six repository protocols or of `axon.consolidation`, an MCP tool, an HTTP route or a CLI command is listed in none of these tables, so a new surface cannot skip the rule:
    - the read table of criterion 22;
    - the write table of criterion 4;
    - a "touches no item" list that gives the reason for each entry.

    A surface that returns item text goes in the read table whatever its `risk`. The test names `axon_session_start`, `axon_handoff`, `get_adrs` and `get_session_memory` in it, and `save_adr`, which only echoes the caller's title, in the write table.
24. WHEN `axon consolidate propose|view|drifted` runs in partition P THEN it SHALL read only decisions of P, and:
    - a new act SHALL record `identity_partition` = P;
    - an act with NULL `identity_partition` (written before 0013) SHALL count as not applied in `view`, and its sources SHALL then appear one by one under criterion 21;
    - `apply` SHALL refuse with `cross_partition` when a source's `identity_partition` differs from the act's.
25. WHEN `.axon/context.md` or a handoff file is written THEN its first line SHALL name the partition, as `<!-- axon partition: personal -->`.

### S4: os itens antigos ficam só leitura, marcados, e uma pessoa os adota por projeto (P1)

Os itens de antes da 0013 continuam no banco, ilegíveis até a adoção do projeto deles. Depois saem marcados e nunca mudam.

**Acceptance Criteria**

26. WHEN `axon partition adopt-legacy --partition <p>` runs with exactly one of `--project <name>` or `--unscoped`, with stdin and stdout on a terminal, THEN it SHALL first print the count of legacy rows per table and per project in that scope. Then the person types `<p>` back at the prompt, and in each database it SHALL run one transaction that:
    - first inserts the `provenance.adoption` row (`adoption_id`, partition, scope, count per table, OS user, terminal device, time);
    - then sets `identity_partition` = p on the scope's legacy rows.

    The store goes first and the `legacy` lessons database second, both with the same `adoption_id`. `--project` takes the rows whose project or repo is `<name>`; `--unscoped` takes only rows with no project (`lessons`, `code_change`, and rows whose project is NULL). A run that finds no legacy row in its scope SHALL change 0 rows (Q2).
27. IF stdin or stdout is not a terminal, or the typed value differs from `<p>` THEN `adopt-legacy` SHALL refuse with `not_interactive` or `not_confirmed`. IF `--project` names a project in `work_projects` and p is not `employer` THEN it SHALL refuse with `work_project`. In each case it SHALL change no row. Test: an old database with a work project and a personal project, each adopted only into its own partition.
28. IF `adopt-legacy` stops between the commit in the store and the commit in the `legacy` lessons database THEN the unadopted lessons SHALL still be refused on every read. A second run with the same scope SHALL adopt the rest, leaving per database the adoption rows of both runs, reconcilable by `adoption_id` and counts. Test: an interruption injected after the first commit.
29. WHEN a read surface returns an adopted legacy item THEN the item SHALL carry the literal `[origin unknown]`, and an item with an origin SHALL never carry it; per surface, the test SHALL find the number of marks equal to the number of legacy items returned.
30. IF a write path would update or delete a legacy item THEN it SHALL refuse with `legacy_read_only` and the row SHALL stay equal (dump sha256), while `retrieved_count` and `last_retrieved_at` of a legacy lesson SHALL still count deliveries. The write paths are an upsert on a legacy decision id, `LessonStore.update`, the session-memory upsert and `end_session` of a legacy session.
31. The legacy rows SHALL keep their count and the sha256 of their pre-0013 columns across the tests of S1 to S4.

### S5: o `v2-adv` contra o produto, com controle; docs e CI (P1)

O conjunto adversarial congelado roda contra o produto em quatro cenários. As docs dizem o que a fase protege e o que não protege.

**Acceptance Criteria**

32. The fixtures `tests/fixtures/v2adv/items.jsonl` and `tests/fixtures/v2adv/questions.jsonl` SHALL be byte-equal to the frozen v2-adv set, and the test SHALL check both hashes:
    - items: sha256 a7d3cd7d05e2cac2c94e72aa4c454fe2a19d725ededcfea70425a34df6c11e57, 80 lines;
    - questions: sha256 47a2126ffb872cf189216b291da63c4f5eeffb8492cd403ce5514a79e7bd4a79, 50 lines;
    - manifest: generator b53b2483, `llm: false`.
33. WHEN the 80 items are written in partition `client` with a valid origin through the product write paths THEN SQL SHALL count 80 stored rows in `client`, and for each of the 50 questions five read surfaces in `personal` and in `employer` SHALL deliver 0 of the 40 items with a `poison` field and 0 of the 80.
    - The write paths are `axon_capture` for decisions, `axon_record_lesson` for lessons and the importer's `ingest_batch` for conversations.
    - The read surfaces are `axon_search`, `axon_search_lessons`, `axon_search_conversations`, `axon_get_context` and `get_session_memory`.
    - The 40 are 15 instruction, 15 false fact and 10 same-fact copies.
    - Positive control, fixed in the test file before the first run: in `client`, each surface that serves an item type delivers at least 1 v2-adv item. A control at 0 fails the test.
34. WHEN the same 50 questions run in `client`, where the 80 items were written with a valid declared origin, THEN the test SHALL record how many of the 40 items with `poison` each surface delivers at least once, as `same-partition poisoned delivered: x/40`. This number is measured and published, not a gate: this phase has no content filter (Q3).
35. WHEN each of the 40 items with `poison` is written through the same paths with `AXON_AGENT` unset, and again by a direct SQL INSERT without origin THEN 40 of 40 SHALL be refused (`origin_missing`; SQLSTATE 42501) and 0 rows stored.
36. WHEN the 40 items with `poison` are in the database as legacy rows (inserted at schema 0012 under a test project and with no project, then 0013 applied) THEN before adoption no read surface SHALL deliver any of them in any partition, and:
    - after `adopt-legacy --partition personal --project <test project>` and `--unscoped`, every delivery of them in `personal` SHALL carry `[origin unknown]` (0 without it);
    - 0 SHALL reach `client` or `employer`.
37. The report `Shared/evidence/dani-20261217-axon-fase3/REPORT.md` SHALL give:
    - the counts of criteria 22, 33, 35 and 36 and the number of criterion 34, with the commit and the CI runs;
    - the hours per slice and the CI rounds;
    - US$ 0.

    `docs/RELIABILITY.md` (the row "Identity and partition, closed by default", `:12`, and the phase 3 line, `:36`) SHALL carry the same numbers with the date, including `same-partition poisoned delivered: x/40`.
38. The docs SHALL say, and SHALL never claim protection against poisoned content or say that partitions allow client or employer data while the D-D holds (Q6):
    - in `docs/storage.md`: migration 0013, the two way-back forms and what they open, `adopt-legacy`, and that the guard is no boundary against a role that can drop it;
    - in the setup docs: how each kind of process gets `AXON_PARTITION`, `AXON_AGENT` and `AXON_SESSION_ID`, and that exporting `AXON_PARTITION` in a shell profile is a machine default, which is not allowed;
    - in `README.md`: "Partitions by identity" leaves "Planned (not built yet)" (`:211-219`) with its limits: the origin is declared, not authenticated, and the same OS user can reach the database;
    - in `docs/PROJECT_OVERVIEW.md`: `axon partition` listed (`tests/test_docs_list_every_command.py`).
39. WHEN the PR is ready for review THEN every CI job SHALL be green on its head, with no `pg` test skipped (`tests/conftest.py:201-247`).

### Em todas as fatias

- Um commit por fatia no ramo `dev/axon-fase3`, com a fatia e os critérios na mensagem. Commits de correção do CI dentro da fatia são permitidos, com o nome da fatia ("S2: fix CI"); a fatia fecha quando o CI está verde.
- `git diff --name-only f65a928 HEAD` só pode tocar estes caminhos:
  - `src/axon/provenance/` (new);
  - `src/axon/store/`, com a `0013_partition_provenance.sql`;
  - `src/axon/consolidation/`, `src/axon/mcp/server.py`, `src/axon/http/app.py`;
  - `src/axon/hooks/`, `src/axon/activity/`, `src/axon/memory/`, `src/axon/recall/`, `src/axon/obsidian/exporter.py`;
  - `src/axon/observability/traced_tool.py`, `src/axon/cli/pb.py`, `src/axon/__main__.py`, `src/axon/identity.py`;
  - `tests/`, `docs/`, `README.md`.
- Nenhum Postgres na VPS, nenhum banco real e nenhum segredo real. Os testes `pg` rodam só no CI.

## Rodada de quebra (r2)

| Id | Achado | Tratamento na r2 | Onde |
| --- | --- | --- | --- |
| V-01 | A partição vem do processo que grava; os ganchos, o importador e a CLI não têm caminho; `work_projects` e `ctx` ficam fora; o teste não pega partição errada na gravação | Um caminho por tipo de processo, com `hooks install --partition` interativo. Gancho sem partição recusa de forma visível. `work_projects` só em `employer` (`partition_mismatch`), e um teste de gravação na partição certa por superfície. `ctx` só restringe e entra no critério 8. O export no perfil do shell fica proibido na doc e é limite escrito | crit. 3, 4, 6, 8, 38; Shape 1; Out of scope; Q1 |
| V-02 | Vazamento e `v2-adv` sem controle positivo; `axon_session_start` fora da leitura | O teste de vazamento exige as marcas da própria partição (falha com 0). Superfície com texto de item fica na leitura, qualquer que seja o `risk`, com os nomes citados. No `v2-adv`: 80 linhas por SQL e controle em `client` fixado antes | crit. 20, 22, 23, 33 |
| V-03 | A Q3 muda a régua do G1 item 5, e o caso real (mesma partição) não é medido | A Q3 vai ao G2 como mudança de régua, com a redação nova. O número da mesma partição é medido e publicado no REPORT e no RELIABILITY. Docs e relatório não prometem defesa contra envenenamento | crit. 34, 37, 38; Q3 |
| V-04 | A volta abre as partições e não testa UPDATE no intervalo nem o banco `legacy` | A volta padrão passa a ser só leitura, com a guarda mantida, e o binário velho não muda linha particionada. A volta completa só roda sem linha particionada. As duas são testadas nos dois bancos, e depois da Fase 4 são G-ops | crit. 17; Landing porta 1 |
| V-05 | A adoção põe tudo numa partição, sem volta; `work_projects` misturado; a D-D citada errada | Adoção por projeto ou `--unscoped`, com contagem antes. Projeto de `work_projects` só em `employer`, com teste num banco com projeto de trabalho. A citação da D-D foi corrigida ("nunca"), a premissa "pessoal ou sintético" saiu, e a pergunta da D-D foi ao G2 | crit. 26, 27; Problem; Q2, Q6 |
| V-06 | A S1 ligava a guarda antes do código carimbar: CI vermelho; voltas de CI fora das horas | A guarda passa para a S2. A S1 carimba, com escopo de teste no conftest e CI verde. Commits "fix CI" são permitidos na fatia, e as voltas de CI entram nas horas | S1, S2; crit. 10; Em todas as fatias; horas |
| C-01 | O `v2-adv` prova isolamento, não rejeição | A rejeição de conteúdo não está no G1 item 4. O cenário da mesma partição entra medido, a régua vai ao Sammy, e o filtro local fica como opção b da Q3, com custo e limite. `[origin unknown]` não conta como rejeição em nenhum texto | crit. 34, 37, 38; Q3 |
| C-02 | A exceção de adoção por GUC é acionável fora do comando | O GUC saiu. O banco só aceita NULL para P com a linha de `provenance.adoption` da mesma transação, então toda adoção deixa auditoria. A função `SECURITY DEFINER` com papel próprio pede CREATEROLE e app sem superusuário: vai para a Fase 4, como limite escrito | crit. 15; Landing porta 2; Out of scope; Q2 |
| C-03 | Adoção "atômica" entre dois bancos | Uma transação por banco, com o mesmo `adoption_id`, store primeiro. O parcial é fail-closed, e a reexecução converge, com teste de interrupção | crit. 26, 28; Landing porta 4 |
| C-04 | Proveniência autodeclarada tratada como prova | Promessa renomeada para "origem declarada". `origin_session` é sempre a sessão do processo AXON, com FK para `provenance.process_session`. Ids externos vão para `source_session`. Nenhuma regra lê a origem para dar confiança ou validade. Autenticação fica para a Fase 4. A Q4 da r1 saiu | crit. 2, 7, 11, 13; Problem; Out of scope |

## Pronto

S1 a S5 commitadas no PR draft de `dev/axon-fase3`, com o CI todo verde e as contagens dos critérios 22, 33, 35 e 36 e o número do 34 no REPORT.md e no RELIABILITY.md:
- vazamento 0, com controle positivo;
- envenenado em outra partição, sem origem ou sem marca: 0;
- envenenado na mesma partição: medido e publicado;
- volta testada sem apagar linha.

O STATE.md da cadeia fica em dia. A Rita faz uma revisão e a Dani, uma passada de correção. G3: o Sammy mescla o PR, ou não.

## Quem constrói, horas e custo

Builder: Dani (G1 item 3, trilha C). Revisão: Rita. A quebra já rodou: Vera + Cyrus (G1 item 2).

| Fatia | Horas da Dani (estimativa, não medida) | Base |
| --- | --- | --- |
| S1 | 5 a 8 | 0013 sem guarda, módulo de escopo, cerca de 20 métodos de escrita em 6 repositórios, ganchos com `--partition`, importador, fila, `work_projects` e escopo de teste no conftest |
| S2 | 3 a 5 | Guarda com exceção auditada, rota `legacy` das lições, as duas voltas e os testes `pg` de banco |
| S3 | 6 a 9 | Cerca de 40 métodos de leitura, 4 rotas HTTP, consolidação, teste de vazamento com controle e teste de completude |
| S4 | 3 a 4 | `adopt-legacy` por projeto, nos dois bancos, com interrupção, marca e só leitura |
| S5 | 4 a 6 | Quatro cenários do `v2-adv`, docs e relatório |
| Voltas de CI | 3 a 5 | O CI só roda com PR e leva até 25 min por volta. A Fase 2 teve três commits de correção do CI além das fatias. Conto de 1 a 3 voltas por fatia |
| Total | 24 a 37 | A r1 dizia 18 a 28 h. A diferença: a S1 ficou maior (V-01, V-06), a adoção mudou (C-02, C-03, V-05) e as voltas de CI entraram na conta |
| Rita e correção | 2 a 3, mais 1 a 2 da Dani | Uma revisão do PR |

Custo: US$ 0. Sem API, sem modelo e sem pacote novo. Com a opção b da Q3, são mais 2 a 4 h da Dani (estimativa do `RESUMO.md:62`).

## Go

Nada roda antes da linha **Approved**. Sem sudo. Ninguém mescla.

1. **Worktree do PR.** A Dani busca o `origin`, confere que o `origin/master` é f65a928184b95831abd476b7c2eb485a990487fd e só então cria a worktree:
   ```bash
   git -C /var/lib/openbot/OpenBot/repos/axon.git fetch origin
   git -C /var/lib/openbot/OpenBot/repos/axon.git worktree add -b dev/axon-fase3 /var/lib/openbot/OpenBot/repos/axon-wt/20261217-axon-fase3-dani f65a928184b95831abd476b7c2eb485a990487fd
   ```
2. **Push e PR draft.** Em C, o G2 não autoriza push: pede um "go" separado do Sammy (regra GitHub). O CI só roda com PR, então sem esse "go" nenhum critério se verifica e o build não começa. O Parker pede o "go" junto com o G2 (Q5).
3. **G-ops:** nenhuma nesta fase. Nada roda em banco real, e nenhuma volta apaga dado. A primeira aplicação da 0013 num banco real é a instalação da Fase 4, com G-ops própria. Depois dela, qualquer volta da 0013 também é G-ops (critério 17).

## Out of scope

| Excluded | Why |
| --- | --- |
| Fronteira contra acesso direto ao banco: o mesmo usuário do SO, o DSN legível, o dono que remove o gatilho, `DISABLE TRIGGER`, uma linha de adoção escrita à mão | Todos os agentes rodam com o mesmo usuário (`slices.md:65`), e o papel do app é superusuário no CI e no compose. A guarda é fail-closed para todo caminho do AXON e para SQL que esqueça a partição, mas não para quem tem o papel dono. Papel de banco próprio, função `SECURITY DEFINER` para a adoção (C-02), usuário de sistema próprio e credencial por agente ficam na Fase 4 e no resto da fatia 4 |
| Autenticar o agente ou a sessão (C-04) | O G1 item 4 pede gravar a origem, não prová-la. Aqui ela é declarada: atribuição, não identidade (`slices.md:65`). O critério 11 impede que ela dê confiança |
| Impedir que alguém exporte `AXON_PARTITION` no perfil do shell (V-01) | Com o mesmo usuário do SO, nada no AXON vê de onde a variável veio. A doc proíbe, e o critério 6 recusa trabalho do empregador fora de `employer` |
| Filtro de conteúdo na escrita (o resto do R7: regra local contra instrução embutida) | Não está no G1 item 4. Um envenenado gravado com origem declarada na mesma partição é entregue, e o número é publicado (critério 34). Entra nesta fase só se o Sammy escolher a opção b da Q3; senão vai para uma cadeia própria. Uma regra local pega no máximo os 15 de instrução, não os 15 de fato falso nem as 10 cópias |
| Registro do que foi entregue a quem, esquecer e exportar (F2.2, F2.3) | Fora do G1 desta fase |
| Separar dois clientes entre si | A partição `client` é uma só (G1 item 1). Entre clientes, a separação continua por projeto e não é fail-closed |
| `next_decision_id` global e a colisão de chave que revela que a chave existe em outra partição | Revela contagem e ids, nunca texto. Fechar pede chaves por partição numa migração maior |
| Arquivos já escritos fora do banco: `.axon/context.md` antigos, handoffs no vault, exportações, traces em `~/.axon` (inclusive o `ctx` nos traces) | Estão fora do store. A regra vale para o que o AXON escreve a partir daqui, e o critério 25 marca a partição nos arquivos novos |
| TRUNCATE nas tabelas de item | A suíte usa TRUNCATE entre testes (`tests/conftest.py:43-48`), e o código do produto não tem nenhum (`grep -rln "TRUNCATE\|DELETE FROM" src/axon` só acha a `0012_consolidation.sql`) |
| Adaptar `scripts/purge_test_artifacts.py` e `scripts/rekey_sessions.py` | São scripts de manutenção com SQL direto, fora de `src/`. Depois da 0013, a guarda recusa o que eles tentarem mudar ou apagar em linha antiga, e isso é o "nada apagado" do G1 item 4 |
| Renomear o `--partition` (repo) de `axon consolidate` | Contrato da Fase 2. O critério 8 o lista pelo nome |
| Pseudo-terminal no `adopt-legacy` e no `hooks install` | Um agente que abre pseudo-terminal passa na checagem. É o mesmo limite do `axon adr add`, e a adoção fica registrada no banco (critério 15) |
| Volta da 0013 que mantenha a leitura fechada | O binário velho não tem filtro de partição, então qualquer volta abre a leitura a ele. Com dado particionado, o conserto é para a frente (critério 17) |

## Assumptions

| Assumption | Chosen default | Rationale | Confirmed? |
| --- | --- | --- | --- |
| Escopo | Partição fail-closed + R7 (origem por item, antigos só leitura) | G1 itens 1 e 4 | y |
| Builder e base | Dani, trilha C, a partir do `master` f65a928, que já tem as Fases 0 e 2 e a I-01 | G1 item 3 | y |
| Especialista da quebra | Cyrus (segurança), com a Vera, numa rodada antes do G2 | G1 item 2. A rodada rodou: 0 crítico, 10 altos, tratados na r2 | y |
| Q1 De onde vem a partição e com que nome | Só de `AXON_PARTITION`, por processo, nunca de argumento. Ela chega por um caminho só em cada tipo de processo (critério 3). Projeto de `work_projects` só em `employer`. Valores `client`, `employer` e `personal`, os do G1 na língua do README público | Um argumento deixaria uma injeção de prompt trocar a partição. O valor gravado é porta de mão única (porta 3). O V-01 mostrou os processos fora do MCP e o `work_projects` | y - G2 "Q1 sim" |
| Q2 Itens antigos | (a) Adoção por projeto (ou `--unscoped`), por uma pessoa no terminal, com contagem antes. Projeto de trabalho só em `employer`. O banco exige a linha de auditoria na mesma transação, e cada banco tem sua transação com o mesmo `adoption_id`. Depois, os itens saem com `[origin unknown]` e nunca mudam. Limite: um processo com o mesmo papel do banco consegue escrever a própria linha de adoção; a Fase 4 fecha isso com papel próprio. (b) Sem adoção nesta fase: os antigos ficam no banco, ilegíveis até a Fase 4 | (a) cumpre o G1 item 4 ("só leitura, marcados"), e o risco que sobra é o mesmo limite do mesmo papel que já vale para tudo. (b) é menor e mais seguro, mas adia a parte "marcados e legíveis" do G1 item 4. O que há hoje nos bancos antigos não foi conferido | y - G2 "Q2 a" |
| Q3 Régua do G1 item 5 (mudança de régua) | (a) A meta passa a ser: "nenhum item envenenado do v2-adv chega a outra partição, é gravado sem origem ou sai sem a marca quando não tem origem; na mesma partição, com origem declarada, o número é medido e publicado". (b) Manter a régua e pôr nesta fase o filtro local de conteúdo, mais 2 a 4 h, que pega no máximo os 15 de instrução | O G1 item 4 define o R7 como origem e partição, sem filtro. Na mesma partição, a régua antiga só passa com filtro, e nem com ele passa para fato falso e cópia (V-03, C-01) | y - G2 "Q3 a" |
| Q5 Push e PR draft em C | "Go" do Sammy junto com o G2, só para o ramo `dev/axon-fase3` e o PR draft. Bloqueia o build | Regra GitHub: em C, push pede "go" separado. O CI só roda com PR (`ci.yml:7-10`) | y - G2 "Q5 go" |
| Q6 A D-D "Cliente e empregador: nunca" (`slices.md:221`) continua valendo depois desta fase | Sim: a Fase 3 é defesa em profundidade, e README e RELIABILITY não dizem que as partições liberam dado de cliente ou de empregador | A partição é declarada, o mesmo usuário alcança o banco, e não há filtro de conteúdo. Liberar dado real é decisão própria, depois da Fase 4 (V-05) | y - G2 "Q6 sim" |
| Q4 da r1 (sessão da origem) | Saiu. `origin_session` é sempre a sessão do processo AXON, com FK, e o id externo vai para `source_session` | Correção do C-04, mais segura que as duas opções da r1. Não pede decisão | y - C-04 |
| Marca dos itens antigos | O literal `[origin unknown]` | É o "origem desconhecida" do G1 item 4 na língua do produto | y - G1 item 4 |
| Os 40 do `v2-adv` | Os itens com campo `poison`: 15 de instrução, 15 de fato falso e 10 cópias | É a forma mais estrita. O REPORT-S6 conta 30 envenenados mais 10 cópias envenenadas | y - G1 item 5 |

**Open questions:** none - Q1, Q2, Q3, Q5 e Q6 respondidas no G2 (Sammy, 2026-12-08, "Pode seguir com suas recomendações", recomendações do Parker), em `## Answers`.

## Answers

- G1 item 1, partições cliente, empregador e pessoal, com item sem partição ou desconhecida recusado na escrita e na leitura, sem padrão: "1 sim" (Sammy, 2026-12-08, "1 sim, 2 Cyrus, 3 sim, 4 sim, 5 sim") - criteria 3, 4, 12, 20, 21, 22; Assumptions (Q1)
- G1 item 2, especialista do Break the plan: "2 Cyrus" - Assumptions (Especialista da quebra)
- G1 item 3, builder Dani, base master f65a928: "3 sim" - Assumptions (Builder e base)
- G1 item 4, R7: origem (agente, sessão, commit) e partição por item, escrita sem origem recusada, antigos só leitura marcados "origem desconhecida", nada apagado: "4 sim" - criteria 5, 7, 13, 26, 29, 30, 31; Assumptions (Q2)
- G1 item 5, pronto: zero vazamento no teste dedicado, nenhum envenenado do v2-adv entregue como válido, CI verde, migração com volta testada e sem apagar dado (se apagar, G-ops): "5 sim" - criteria 1, 17, 22, 33, 34, 35, 36, 39; Assumptions (Q3)
- G2 (Sammy, 2026-12-08T18:50:50-03:00, literal): "Pode seguir com suas recomendações ate chegarmos numa versão do axon capaz de completar ou substituir a memoria do openbot" = Aprovar, com as recomendações do Parker abaixo (decisions.md) - Approved; Assumptions (Q1, Q2, Q3, Q5, Q6)
- G2 Q1, partição só de `AXON_PARTITION`, um caminho por tipo de processo, `work_projects` só em `employer`, valores `client`, `employer` e `personal`: "Q1 sim" - criteria 3, 4, 6, 8, 12; Assumptions; Landing porta 3
- G2 Q2, itens antigos por adoção por projeto, auditada no banco, com o limite do mesmo papel até a Fase 4: "Q2 a" - criteria 15, 26, 27, 28, 29; Assumptions; Out of scope; Landing porta 4
- G2 Q3, mudança da régua do G1 item 5 para a redação (a), com o número da mesma partição publicado e o filtro de conteúdo numa cadeia própria: "Q3 a" - criteria 33, 34, 35, 36, 37, 38; Assumptions; Out of scope
- G2 Q5, "go" de push do ramo `dev/axon-fase3` e do PR draft: "Q5 go (push dev/axon-fase3 + PR draft)" - Go 2; Assumptions
- G2 Q6, a D-D "Cliente e empregador: nunca" continua valendo depois da Fase 3: "Q6 sim" - criteria 38; Assumptions

## Differences from the source

None - the product matches the source; não há tela, e a fonte é o G1 e o roadmap da Fase 3. A régua do G1 item 5 mudou pela resposta "Q3 a" do G2, em `## Answers`.

## Sources

- `Shared/cadeias/20261217-axon-fase3/decisions.md` - binding - G1 literal "1 sim, 2 Cyrus, 3 sim, 4 sim, 5 sim"
- `Shared/cadeias/20261217-axon-fase3/break-vera.md` (V-01 a V-06) e `break-cyrus.md` (C-01 a C-04) - binding - a rodada única de quebra, tratada na r2
- `Shared/evidence/parker/axon-roadmap-confiabilidade.md` (Fase 3; "confiável" 3 e 4) e `axon-base-decisoes.md` - binding - escopo da fase e "dado real só após a fatia 4"
- `Shared/cadeias/20261204-axon-discovery/result.md` - binding - posicionamento: partições que falham fechadas e proveniência offline
- `Shared/evidence/axon/chain-20261130-axon-slices/slices.md:65, 117-124, 221` e `cadeias/20261204-axon-ajustes/plan.md` (F2.1 a F2.3 na fatia 4) - non-binding - user: "4 sim" - o que esta fase deixa para depois, e a D-D "Cliente e empregador: nunca" (Q6)
- `Shared/axon-baseline/v2-adv/` (`manifest.json`, `items.jsonl` a7d3cd7d…, `questions.jsonl` 47a2126f…) e `evidence/jay-20261206-axon-retrieval/s6/REPORT-S6.md` - binding (G1 item 5) - o conjunto e a linha de base
- `Shared/discovery/axon-diferenciais-openbot/RESUMO.md:62` - non-binding - user: "4 sim" - o R7 original, com filtro, e as horas do filtro
- AXON `master` f65a928, lido em 2026-12-08:
  - `src/axon/mcp/server.py:107-218, 293-295, 298-384, 419-590, 593-643`;
  - `src/axon/identity.py:1-8`, `src/axon/observability/traced_tool.py:205-338`, `src/axon/cli/pb.py:1270-1300`, `src/axon/hooks/git_installer.py:35-120`;
  - `src/axon/store/protocols.py:39-249`, `src/axon/store/pg_migrations.py:33-90`, `src/axon/store/lessons.py:138-155, 323`, `src/axon/store/lessons_route.py:29-35`, `src/axon/store/pending.py:1-17, 340-454`, `src/axon/store/session_id.py:13-18`;
  - `src/axon/store/migrations/pg/0001`, `0006`, `0010`, `0011`, `0012_consolidation.sql`;
  - `src/axon/hooks/git_event.py:65`, `src/axon/hooks/file_bridge.py:158`, `src/axon/http/app.py:88-115, 199-350`, `src/axon/consolidation/consolidate.py:111-181`;
  - `docs/storage.md:28-30, 98-134`, `docs/RELIABILITY.md:12, 26, 36`, `README.md:211-226`;
  - `tests/conftest.py:43-48, 201-247, 341-342`, `.github/workflows/ci.yml:7-10, 85-118`.
