# AXON I-01: validade em 3 estados (atual, substituído, em conflito) com detecção por regras, sem LLM

**Approved**: 2026-12-07, Sammy no G2: "Aprovar Fase 0; Aprovar I-01" (sim em Q1 a Q4; Jay aceito como segundo agente, acima do teto F). Gravado pelo Parker.
**Settled mid-build:** none
**Review:** <gravado quando a revisão da Rita for enviada>
**Fix pass:** <gravado quando a passada de correção for feita>
**Break the plan:** round 1 - critical: 2 - Vera (break-round.md: FAIL, 2 críticos e 8 altos; acima do teto da trilha F, por isso vai no item 5 do G2). O que mudou:
- crítico 1: no produto, só rótulo, atrás de uma flag desligada por padrão; nada é omitido (Q3);
- crítico 2: "em conflito" no item certo não conta mais como acerto (Q1);
- altos: veredito num conjunto cego escrito por outro agente (Q2), numa tabela 2×2; tabela de decisão fechada; "mesmo fato" = o mesmo texto com o valor mascarado; o vencimento só rotula (D-A); `.axon/context.md` e `axon_search` entram no escopo; metas do M3 por classe, com n mínimo e Wilson (Q4).

Trilha: F (complexa). Cadeia: 20261214-axon-i01-validade. Builder: Dani. Segundo agente, só para os dados cegos: Jay (Q2, acima do teto F). Revisão: Rita. Planejador: Pietro.
- r1: 2026-12-07, pedido do Parker 6ed1d1dc (sha a5e8ecbb, guardado em `history/`).
- r2: 2026-12-07, pedido do Parker 7d1c6195, com os 10 achados da Vera.

- Pedido do Sammy (2026-12-07, literal, o mesmo da 20261213): "entao vamos continuar trabalhando no axon ate ele se tornar confiavel o suficiente dividindo as pecas que precisam ser trabalhadas, onde ja temos sucesso, o que ainda pode melhorar e oque podemos testar".
- Base, sem refazer o discovery:
  - `Shared/discovery/axon-memoria-ferramentas/DOSSIE.md`, itens I-01, I-09, I-12 e D-A, e a medida M3;
  - `Shared/evidence/parker/axon-roadmap-confiabilidade.md` (Fase 1 e portão 2);
  - `Shared/evidence/jay-20261212-axon-complemento-openbot/REPORT.md`;
  - `break-round.md` da Vera (2026-12-07).
- **Commit base.** O build só começa depois que o Sammy mesclar o PR da Fase 0 (20261213).
  - Produto: `origin/master` com o merge da Fase 0. Hoje o master está em 8232848bb4b5f1d8483989309b27c018355c995c, e o merge ainda não existe; o hash é gravado no início (`## Go` item 1).
  - PoC: a ponta do ramo local `poc/axon-desempate`, o commit da S3 da Fase 0. Ele sai de 3c71e9a e ainda não existe; depende da Q1 da Fase 0. O ramo `poc/axon-complemento` (3c71e9a) fica guardado, sem mudança.
- Código lido só por `git show`, sem rodar nada, em 2026-12-07:
  - em 8232848: `src/axon/recall/strategy.py`, `recall/supersession.py`, `core/decision.py`, `mcp/server.py` (319, 528, 561-570, 598), `hooks/file_bridge.py` (150-178), `store/pg_decision_repository.py` (`find_decisions_by_repo` sem filtro de `status`, `find_injectable` só `active`), `tests/recall/test_supersession.py` e `docs/decisions/dec-115-supersession-ranking-penalty.md`;
  - em 3c71e9a: `poc/axon_memoria/v2.py` e, em `poc/axon_complemento/`, `run_cx.py`, `gen_mem.py`, `nativa.py` e `report_cx.py`;
  - os dados em `Shared/axon-baseline/v2`.

Tests: atdd.
- Gate do produto: o CI do repositório no PR draft, com os 9 jobs verdes.
- Gate da PoC: os `unittest` de `poc/`, o M3 e a rodada do teste de complemento (S4), com o OK do Parker para o Postgres.

## Problem

O AXON entrega como válido um item que outro item mais novo já substituiu. O caso de entrada é o v2-q056 do teste de complemento (20261212):
- a memória nativa do OpenBot tem o valor novo, 120 requisições por minuto;
- o pacote do AXON entrega o item antigo it-049, com 60 por minuto, sem nenhum aviso.

Na 20261212, a 2.000 tokens, as decisões com item falso foram: (a) só a nativa, 20; (c) nativa mais AXON, 21; (b) AXON no lugar da nativa, 15. O AXON piorou a nativa em um, e o veredito foi "complemento: não passa (falso subiu: 20 → 21)".

Hoje o produto marca como substituída só a decisão gravada com `status: superseded`. A detecção de dec-115 precisa de um embedder, que o AXON não tem desde a dec-138, e vem desligada por padrão. Ela rebaixa sem rótulo. Em dado real, essa detecção acertou cerca de 9% dos pares que marcou (10 falsos em 11), por causa de decisões que se somam no mesmo arquivo (dec-115, "Real-data validation").

As ferramentas do dossiê detectam conflito com um LLM, o que vai contra a D6. Nenhuma mede o ganho (F-83).

Os 20 falsos da (a) estão todos na parte nativa:
- 7 vêm do lado velho de uma contradição;
- 11 vêm de uma memória vencida ("Combinado temporário até <data>");
- 2 vêm de uma cópia velha de um fato da v2 (v2-q007, v2-q101).

**A meta (c) ≤ 10 é impossível pela régua antiga.** Na régua de 20261212, uma armadilha presente conta como falso; a parte nativa é fixa e o AXON só acrescenta texto. A meta do G1 foi escrita nessa régua. Para ser alcançável, ela precisa de uma régua nova, que só o Sammy muda: Q1.

**Os dados da 20261212 já foram vistos.** As regras de "mesmo fato" e "prazo" cobrem os três moldes do `gen_mem.py` por construção, e os ids das 20 armadilhas estão no REPORT. Medir o veredito nesses dados é medir numa `final` vista (Vera, achado 3): Q2.

**Previsão de risco** (contagem nos arquivos congelados, 2026-12-07; não é rodada):
- 11 dos 40 itens certos da v2 (it-003, it-011, it-035, it-039, it-048, it-049, it-095, it-108, it-116, it-120, it-150) têm, entre os 99.844 distratores, um quase-erro com o mesmo texto e outro valor.
- Pela regra fechada, quando os dois chegam ao pacote, o item certo fica "em conflito" e perde o acerto (Q1).
- No pior caso, a (c) cai de 76 para cerca de 63, ainda acima de 48 + 10.

Quando isto ficar pronto:
- o AXON marca cada item como atual, substituído, vencido ou em conflito, só por regra e dentro da mesma partição. Na dúvida, marca "em conflito", nunca "atual";
- o AXON rotula, sem nunca esconder;
- no texto somado da PoC, o AXON também rotula as memórias nativas que estão no contexto;
- no produto, os rótulos existem atrás de uma flag desligada por padrão;
- o teste de complemento passa pela meta reescrita na régua nova e num conjunto cego, com a régua antiga ao lado.

## Must never

| Must never | Mechanism | Criterion |
| --- | --- | --- |
| LLM, modelo ou embedder na captura ou na detecção (D6) | `axon.validity` importa só módulos de uma lista branca (stdlib e `axon.core`, `axon.models`). Um teste lê o grafo de importação e falha com qualquer outro. Na PoC, o gancho de auditoria recusa rede | 1, 21 |
| Comparar ou marcar item de outra partição, ou mostrar o texto dele | A partição é argumento obrigatório, e sem ela a função dá erro e nenhum rótulo. A busca de candidatos filtra por partição na consulta. Os `context_items` recebem a partição do chamador | 3 |
| Marcar "atual" na dúvida | Tabela de decisão fechada (critério 4). Cada linha que não decide dá "em conflito" e tem o próprio teste de propriedade. Na `final` do M3, "atual" em par do mesmo fato sem sinal = 0 | 4, 7 |
| Esconder um item | Rótulo sem omissão, no produto e na PoC. O item rotulado continua na lista ou no pacote | 8, 11 |
| Mudar o que o produto mostra hoje sem decisão | A flag `validity_labels` vem desligada por padrão. Desligada, a saída é igual byte a byte à da base, e os testes existentes passam sem edição | 9 |
| Vencer item pelo relógio (D-A: "nada vence automaticamente até as fatias 4 e 6") | O prazo só gera o rótulo `expired`; o `status` gravado e a lista não mudam | 5, 8 |
| Apagar, reescrever ou mudar o `status` gravado | A validade é calculada na leitura. Não há migração nem `UPDATE` em `decisions`, `lessons` ou `activity_events` | 8 |
| Rascunho, outra origem ou item envenenado esconder ou "vencer" uma decisão ativa | Só item `active` da mesma origem substitui. Rascunho, origem diferente, origem desconhecida, empate e cadeia dão "em conflito" (critério 4) | 4 |
| Dado real | O M3 e o conjunto cego são inventados e passam pelo teste de privacidade da 20261212 | 6, 15 |
| Regra feita sob medida para os dados da prova | O conjunto cego é escrito por outro agente só depois de as regras da Dani terem commit, com o sha no STATE.md. Os moldes da `final` do M3 também. Os 165 da 20261212 servem só como `dev` | 7, 15, 16 |
| Mudar a régua sem a decisão do Sammy | Só muda a contagem que a Q1 aprovar. O REPORT dá o veredito na régua antiga e na nova (2×2). O manifest d080d885 e os sha dos arquivos de 3c71e9a são conferidos | 17, 18, 20 |
| Trabalho pesado sem o OK do Parker, ou dois ao mesmo tempo | O script da S4 sai com exit 3 sem `locks/pesado-ok`, e com exit 4 acima de 2 GiB na partida ou de 3 GiB entre passos | 19 |
| Mesclar, aprovar, tirar do draft ou mudar regra do repositório | PR só em draft, com push só no próprio ramo; os ramos da PoC ficam locais | 22 |

## External behavior

| Behavior relied on | Verified by | Evidence |
| --- | --- | --- |
| A memória nativa do OpenBot 0.84.0 põe no contexto cada memória com `id`, `text`, `origin`, `createdAt` e `updatedAt` (bloco de essenciais e resultado da busca). Por isso o harness passa ao AXON, como `context_items`, a data de cada memória que já está no contexto | production | `/opt/OpenBot/app/resources/app.asar` 0.84.0, linhas 1975885-1975925, lido em 2026-12-07 para a 20261212. A cópia em `poc/axon_complemento/nativa.py:184-188` (3c71e9a) monta o mesmo JSON |
| Abrir o PR draft dispara os 9 jobs do workflow `ci` e não pede revisão a ninguém | production | `.github/workflows/ci.yml` em 8232848 (`on: pull_request`); runs `pull_request` 46463238249 e 47396030518, lidos em 2026-12-07 |

## Shape

O plano reusa o que já existe: o `status` gravado, a `recall_context`, o render de `hooks/file_bridge.py`, o `axon_search`, a V2 e o harness da 20261212. A detecção é uma só, `axon.validity`, usada pelo produto e pela PoC. As regras que mudam o resultado ficam em funções puras de `src/axon/validity/`, sob `tests/validity/`: mesmo fato, tabela de decisão e prazo. A contagem do teste fica em `poc/axon_complemento/report_cx.py`, sob `unittest`.

1. itens de uma partição (decisões do repo e, na PoC, os `context_items` do chamador, com id, texto, data, origem e `status`) -> `axon.validity` (new) - acha os pares do mesmo fato e aplica a tabela de decisão; devolve um estado por item: atual, substituído (por qual e em que data), vencido (em que data) ou em conflito (com qual).
2. `recall_context` (exists) - com a flag `validity_labels` ligada, põe o rótulo da porta 1 em cada decisão substituída, vencida ou em conflito, sem tirar nenhuma; entrega a `axon_get_context`, `axon_session_start` e `axon_handoff` (exists). Com a flag desligada, nada muda.
3. `file_bridge` (exists) e `axon_search` (exists) - com a mesma flag, o mesmo rótulo em `.axon/context.md` e na lista de busca.
4. `v2.get_context` (exists) - recebe `context_items` e a partição (argumentos só da PoC) e rotula os itens do pacote sem tirar nenhum. Põe no topo uma nota de validade para cada item do chamador que não esteja atual. As notas têm orçamento reservado e, cortadas, terminam em "+N". O pacote nunca passa do orçamento.
5. `run_cx.py` (exists) - na (c), passa as essenciais e o resultado da busca da nativa como `context_items`. A carga da v2 fica como está, com a hora da carga.
6. `gen_pairs.py` (new) e `measure_m3.py` (new) - geram e medem o M3. Os moldes do `dev` são da Dani. Os moldes da `final` são do Jay, escritos depois do commit das regras.
7. `gen_blind.py` (new) - é do Jay, escrito depois do commit das regras. Gera o conjunto cego de memórias e decisões, com semente nova, moldes parafraseados e datas fora da lacuna de 2026-07-31 a 2026-11-01.
8. out: `report_cx.py` (exists) - conta nas duas réguas e escreve o `REPORT.md` com o veredito 2×2 (régua antiga ou nova × dados da 20261212, que são o `dev`, ou cego).

```mermaid
flowchart TD
    I["1. itens da partição + context_items"] --> V["1. axon.validity (new): mesmo fato, tabela de decisão, prazo"]
    V --> R["2. recall_context (exists): rótulo com a flag ligada"]
    R --> T["2. axon_get_context, axon_session_start, axon_handoff (exists)"]
    V --> FB["3. file_bridge (exists) e axon_search (exists): mesmo rótulo"]
    V --> G["4. v2.get_context (exists): rótulos e notas, nada sai"]
    G --> X["5. run_cx.py (exists): (c) passa a nativa como context_items"]
    M["6. gen_pairs.py (new) + measure_m3.py (new): dev da Dani, final do Jay"] --> V
    BL["7. gen_blind.py (new): conjunto cego do Jay"] --> X
    X --> P["8. report_cx.py (exists): 2 réguas x 2 conjuntos"]
```

**Changes underneath**

| Front | What changes |
| --- | --- |
| domain | "substituída" hoje é o `status` gravado ou o rebaixamento opcional de dec-115. Passa a existir também como rótulo calculado, ao lado de "vencida" e "em conflito", e nada muda de `status`. Quem decide com o `status` hoje: `find_injectable` (só `active`), `_mark_superseded` e `superseded_last` na V1 da PoC; nenhum muda de sentido |
| stored data | nada para migrar; a validade não é gravada. Com a flag ligada, o texto rotulado fica nas cópias que já são gravadas hoje: `sessions.context_payload` (server.py:320) e a nota de handoff no vault (server.py:598-625). Elas fazem parte da porta 1 |
| readers | com a flag ligada, quem lê `axon_get_context`, `axon_session_start`, `axon_handoff`, `.axon/context.md` e `axon_search` vê os rótulos (critérios 8 a 10). Com a flag desligada, nada muda (critério 9). Na PoC, `run_cx.py` e `report_cx.py` leem os rótulos (critérios 11 a 18) |
| shared code | `recall_context` - callers: `src/axon/mcp/server.py:319`, `:528`, `:598`; `tests/recall/test_strategy.py`, `tests/recall/test_supersession.py`, `tests/mcp/test_session_tools.py:35`; os monkeypatches de `tests/_restricted_tree.py:221`, `tests/mcp/test_handoff_persists.py` e `tests/mcp/test_identity_gate_through_protocol.py:140`. `file_bridge._render` - caller: `write_context_file`. `axon_search` - chamado pelo MCP. `v2.get_context` e `v2.render` - callers: `poc/axon_complemento/run_cx.py:165`, `poc/axon_memoria/run_v2.py:48`, `run_v3.py:102`. Os argumentos novos são opcionais, e sem eles a saída é igual (critérios 9, 11) |

```mermaid
erDiagram
    PARTITION ||--|{ ITEM : "contém"
    ITEM ||--o{ PAIR : "forma, com outro item do mesmo fato e da mesma partição"
    PAIR ||--|| VALIDITY : "decide pela tabela"
    CONTEXT_ITEM ||--o{ PAIR : "forma, com item do AXON"
    VALIDITY ||--o{ LABEL : "vira, na recall, no context.md, na busca ou no pacote"
```

New:
- `VALIDITY` e `LABEL` são calculados na leitura e nunca gravados.
- `CONTEXT_ITEM` existe só como argumento da PoC.
- O M3 e o conjunto cego são arquivos da PoC.
- `ITEM` e `PARTITION` existem: decisões, lições e conversas; a partição é o repo.

One-way constraints: none no banco. A porta 1 é o texto rotulado.

```mermaid
stateDiagram-v2
    [*] --> atual : nenhum par do mesmo fato na partição
    atual --> substituido : item active, mesma origem, mesmo fato, outro valor, dia UTC posterior, e ele mesmo atual
    atual --> vencido : prazo explícito no texto antes da data de referência (só rótulo)
    atual --> em_conflito : mesmo fato e outro valor com empate de dia, rascunho, outra origem, origem desconhecida ou substituta que não está atual
    em_conflito --> substituido : chega item que decide o par pela tabela
    substituido --> atual : o item que substituía sai da partição
```

## Surface

None - nothing consumed outside changes signature: `axon_get_context`, `axon_session_start`, `axon_handoff` e `axon_search` mantêm os argumentos e o tipo de retorno. O texto só muda com a flag ligada (porta 1). `context_items` e a partição são argumentos só da PoC.

## Landing

| One-way door | Literal shape | Alternative rejected |
| --- | --- | --- |
| 1. Texto rotulado que os agentes leem, com a flag `validity_labels` ligada. Vale para `axon_get_context`, `axon_session_start`, `axon_handoff`, `.axon/context.md` e `axon_search`, e para as cópias já gravadas (`sessions.context_payload`, a nota de handoff no vault). Desligar a flag não limpa essas cópias | `- dec-0031 (rank 0.40): [superseded by dec-0042 on 2026-11-14] <summary>`; `- dec-0042 (rank 0.83): [in conflict with dec-0057] <summary>`; `- dec-0050 (rank 0.61): [expired 2026-11-30] <summary>`. Flag em `axon.toml`, `[recall] validity_labels = false` por padrão | Omitir a substituída: some sem rastro, e a dec-115 mediu 9% de precisão em dado real (Vera, achado 1). Ligar por padrão: espera um M3 em dado real depois da fatia 4. Gravar a validade: cria migração, fica velha e põe decisão na captura (D6). Juiz por LLM: viola a D6 |

- Nothing else in this change is hard to reverse

## Criteria

### S1: o AXON decide atual, substituído, vencido ou em conflito por uma tabela fechada, e o M3 mede (P1)

A Dani escreve as regras e o `dev` do M3, e as regras recebem commit. Só depois o Jay escreve a `final` do M3, que roda uma vez.

**Acceptance Criteria**

1. The module `axon.validity` SHALL classify each item of one partition as `current`, `superseded` (with the replacing id and its date), `expired` (with the date) or `in conflict` (with the other id), using only rules over text, origin, `status` and date.
   - An import test SHALL fail if the module, or anything it imports, falls outside the allow-list: the standard library, `axon.core` and `axon.models`.
2. The module `axon.validity` SHALL treat two items as "the same fact" only if their texts are identical after one fixed normalisation: lower case, accents and punctuation removed, and every value masked. Values are numbers with units, ISO dates and a closed word list (on/off, enabled/disabled, true/false, sim/não, habilitado/desabilitado, not/não/never/nunca). The same file or symbol alone SHALL never make two items the same fact.
   - "Rate limit the public API at 60 requests per minute per token" and "…at 120…" → same fact.
   - "…at 30 requests per second per user ID" → not the same fact.
   - "graph backend is neo4j" and "dropped neo4j for qdrant", in the same file → not the same fact (`tests/recall/test_supersession.py:85`).
3. IF the partition is missing THEN `axon.validity` SHALL raise and return no label. IF a candidate belongs to another partition THEN it SHALL not be read into a pair, not change any label, and its text SHALL not appear in any output.
   - Same fact, newer value, other repo → this repo's item stays `current`.
4. WHEN two or more items are the same fact with different values THEN `axon.validity` SHALL apply this table, and every row SHALL have its own property test (seed `i01-prop`, 1,000 draws per row):
   - all are `active` from the same origin, on distinct UTC days, and the newest is itself `current` → the newest is `current` and each older one is `superseded` by it;
   - two items tie on the newest UTC day → all are `in conflict`;
   - any item is a `draft` or has an unknown origin → the pair is `in conflict`, and a draft never makes an `active` item `superseded`;
   - the origins differ (an AXON item against a caller `context_item`) → `in conflict`;
   - the would-be replacement is itself `superseded`, `expired` or `in conflict` → the older one is `in conflict`, not `superseded`;
   - the same value → both are `current` (agreement).
   - Case v2-q056: it-049 (AXON, 60) against the native copy (`context_item`, 120) → both `in conflict`.
5. WHEN an item's text holds an explicit ISO validity limit ("até 2026-11-30", "until 2026-11-30", "válido até 2026-11-30", "expira em 2026-11-30") earlier than the reference date THEN it SHALL be `expired`, as a label only. Its `status` and its place in the list SHALL not change (D-A). The reference date is the clock in the product and 2026-12-07 in the test.
   - A relative or non-ISO date ("até sexta", "30/11") → no `expired` label.
6. WHEN `gen_pairs.py --split dev` runs with seed `m3-dev-20261214` THEN it SHALL write the `dev` set from Dani's templates. WHEN `gen_pairs.py --split final` runs with seed `m3-final-20261214` THEN it SHALL write the `final` set from Jay's templates. Jay writes them only after the rules commit, whose sha is in the chain STATE.md.
   - Each split SHALL hold at least 50 cases per class:
     - `superseded` (same fact, new value, dated, same origin);
     - `expired`;
     - `in conflict` (tie, draft, other origin, chain);
     - each I-09 negative type: same topic but a different event; same template but a different entity; the same number in different facts.
   - The privacy test of 20261212 SHALL pass on both splits.
7. WHEN `measure_m3.py` runs once on `final`, with the rules unchanged since the commit named in criterion 6, THEN it SHALL report per class n, precision and recall with the Wilson 95% lower bound, and the false-positive rate per negative type, with the date and the sha of the rules. The results SHALL meet the Q4 gates before S3 starts:
   - precision of `superseded` ≥ 0.90 (lower bound);
   - precision of `in conflict` ≥ 0.85 (lower bound);
   - recall of `superseded` and of `in conflict` ≥ 0.75 (lower bound);
   - `current` on a same-fact pair with no deciding signal = 0;
   - false positives ≤ 0.05 per negative type.

   IF a gate fails THEN Dani SHALL stop and report to Parker. The rules SHALL not change while looking at `final`.

### S2: o produto rotula, atrás de uma flag desligada, sem esconder nada (P1)

Quem ligar `validity_labels` vê o rótulo em toda superfície que lista decisões; quem não ligar não vê diferença.

**Acceptance Criteria**

8. WHILE `validity_labels` is on, WHEN `recall_context`, `file_bridge` or `axon_search` lists the decisions of repo R THEN it SHALL ask `axon.validity` for their state, using only decisions of R. It SHALL put the label of door 1 on every `superseded`, `expired` or `in conflict` decision, keep every decision it lists today, and write nothing to the store.
   - A decision stored with `status: superseded` SHALL get the label `[superseded]`.
   - `dec-0031` "cache TTL 60 s" (2026-10-01, active) and `dec-0042` "cache TTL 300 s" (2026-11-14, active), same origin → both listed; `dec-0031` reads `[superseded by dec-0042 on 2026-11-14]`.
   - The strong case: a `draft` "cache TTL 5 s" from 2026-12-06 → `dec-0042` and the draft are `[in conflict with …]`, and `dec-0042` is still listed.
9. WHILE `validity_labels` is off, which is the default, the output of `recall_context`, `file_bridge` and `axon_search` SHALL be byte-identical to that of the PR base.
   - `tests/recall/`, `tests/hooks/`, `tests/mcp/test_session_tools.py`, `tests/mcp/test_handoff_persists.py`, `tests/mcp/test_identity_gate_through_protocol.py` and `tests/_restricted_tree.py` SHALL pass unedited.
   - The `enable_supersession` path of dec-115 SHALL keep working as it does today.
   - WHILE the flag is on, `tests/recall/test_supersession.py` SHALL still pass, because no decision leaves the list.
10. WHILE `validity_labels` is on, the label SHALL come before the summary and after the colon, so that the line keeps its prefix `- <id> (rank x.xx):`. The rendered text SHALL stay within the token budget of `recall_context`.

### S3: o pacote V2 da PoC rotula os próprios itens e os itens nativos do contexto (P1)

No ramo local `poc/axon-i01`, o pacote ganha validade, sem tirar nada, e a contagem segue a Q1.

**Acceptance Criteria**

11. WHEN `v2.get_context` is called without `context_items` and no pair is found THEN the package SHALL be byte-identical to that of `poc/axon-desempate`.
    WHEN it is called with `context_items` and a partition THEN:
    - every package item that is not `current` SHALL carry its label and stay in the package;
    - every context item that is not `current` SHALL get one note at the top, with its id, the other id or the date, and the state;
    - the notes SHALL take at most half the budget, and the overflow SHALL end in one line `+N more validity notes`;
    - the package SHALL never exceed the budget.
12. WHEN `run_cx.py` runs (c) THEN the `context_items` SHALL be the essentials and the search result of the native, with their `updatedAt`, `origin: openbot-native` and the partition of the AXON base. The native text SHALL stay byte-identical to (a), and the v2 load SHALL keep the load-time dates.
13. WHEN the AXON labels an item THEN the label SHALL come only from `axon.validity`, never from the `traps`, `required` or `category` fields.
    - A test SHALL shuffle those fields and find the same labels.
14. WHEN `report_cx.py` counts a decision under the new rule of the Q1 THEN it SHALL apply these rules:
    - "falso": a trap is in the context without a label (`superseded`, `expired` or `in conflict`) that names it, or a required item carries `superseded` or `expired`;
    - "acerto": all required items are in the context and none carries any label;
    - "ambígua": a required item carries `in conflict`. It is neither a hit nor a false one, and is reported on its own;
    - (a) has no AXON label, so it SHALL give 48 hits and 20 falsos, as in 20261212.

### S4: o teste de complemento, refeito nos dados vistos e num conjunto cego (P1)

Com o OK do Parker, a Dani roda o harness da 20261212 nos 165 vistos (como `dev`) e no conjunto cego do Jay. O Sammy lê o veredito 2×2.

**Acceptance Criteria**

15. WHEN `gen_blind.py` runs with seed `blind-20261214`, after the rules commit named in criterion 6 THEN it SHALL write, from Jay's own templates:
    - 200 invented memories in the OpenBot format and 70 invented decisions, in the proportions of 20261212;
    - 2 "nativa nova" and 2 "nativa velha" copies of v2 items other than it-039, it-049, it-116 and the 4 of 20261212;
    - expiry written in at least four forms (ISO "até", "válido até", "expira em", a relative date);
    - dates drawn outside the window from 2026-07-31 to 2026-11-01;
    - a manifest with the sha256 of each file.

    The 95 v2 questions stay as in 20261212. The privacy test SHALL pass.
16. The blind files SHALL be written only after the rules commit named in criterion 6. Dani SHALL not run any round on them before the S4 rounds of criterion 19, and SHALL not change `src/axon/validity/` after seeing them.
    - The chain STATE.md SHALL record the order (rules sha, then blind manifest sha) before the first round.
17. WHEN `report_cx.py` computes the I-01 verdict at budget 2000 THEN it SHALL write one 2×2 table:
    - rows: the old rule of 20261212 and the new rule of the Q1;
    - columns: the 165 seen decisions (`dev`) and the blind set.

    Each cell gives (a) and (c): hits, falsos and ambiguous. The decisive cell is new rule × blind: "I-01: passa" only if falsos(c) ≤ falsos(a), falsos(c) ≤ 10 of 100 and acerto(c) ≥ acerto(a) + 10. Otherwise it SHALL write "I-01: não passa" and name each failed part.
    - The REPORT SHALL also give the 20261212 verdict ("complemento") recomputed in each cell, and the number of `in conflict` labels on required items and on traps.
    - Blind (a) 48/20, (c) 66 hits / 9 falsos → passa. (c) 66/11 → não passa (falsos acima de 10). (c) 57/9 → não passa (ganho 9).
18. The REPORT SHALL give, per condition and budget:
    - the AXON-delivered traps without a label (target 0);
    - the labels per state;
    - the labels on required items;
    - the case v2-q056;
    - the 11 v2 items with a same-text distractor of another value, and what each one got.
19. IF the S4 script starts without `locks/pesado-ok` in the chain folder, or with `memory.current` of the `agents` group above 2147483648 bytes, THEN it SHALL exit 3 (no OK) or 4 (memory) before starting Postgres.
    - WHEN a step ends above 3221225472 bytes THEN it SHALL stop Postgres and exit 4.
    - Postgres SHALL listen only on 127.0.0.1, under `env -i` and the no-network audit hook of 20261212.
    - Each condition SHALL run once on `dev` and twice on the blind set, and the two blind runs SHALL be byte-identical.
20. WHEN the S4 rounds are about to start THEN the manifest d080d885 of `Shared/axon-baseline/v2` and the sha256 of `mem-openbot.jsonl`, `tasks-o.jsonl` and `tasks-v.jsonl` of 3c71e9a SHALL match. At the end, `git rev-parse poc/axon-complemento` SHALL give 3c71e9ac5022f951823861005741d38c85878bcd.

### Em todas as fatias

21. The S1 to S3 tests SHALL run with no network, no model and no Postgres outside the CI of the PR. The `pg` tests run only on GitHub.
22. The product work SHALL go in one draft PR from `dev/axon-i01-validade` into `master`, with one commit per product slice (S1, S2) plus the fix pass. The PoC work (`gen_pairs` final, `gen_blind`, S3, S4) SHALL go in commits on the local branches `poc/axon-i01` (Dani) and `poc/axon-i01-cego` (Jay), with no push.
    - No one in this chain SHALL merge, approve, mark ready or change a repository rule.
    - Rita reviews the PR and the local commits.

## Pronto

- O PR draft tem os commits da S1 e da S2, e os 9 jobs estão verdes no último commit.
- O M3 `final` do Jay passou nas metas da Q4.
- O conjunto cego foi escrito depois do commit das regras, e a ordem está no STATE.md.
- As duas rodadas cegas são iguais.
- O `REPORT.md` em `Shared/evidence/dani-20261214-axon-i01-validade/` tem a tabela 2×2, a previsão dos 11 itens e as horas reais.
- A Rita revisou, e a passada de correção foi feita.
- O G3 é a leitura do veredito pelo Sammy e o merge dele.
- Ligar `validity_labels` por padrão fica para outra cadeia, com M3 em dado real depois da fatia 4.

## Quem constrói, horas, custo e datas

Builder: Dani (F complexa). O Jay escreve só os moldes da `final` do M3 e o conjunto cego, depois do commit das regras (Q2, acima do teto F).

| Fatia | Quem | Horas (estimativa, não medida) | Quando pode rodar |
| --- | --- | --- | --- |
| S1 regras, tabela, testes de propriedade e M3 `dev` | Dani | 10 a 14 | Depois do merge da Fase 0 e do **Approved**. É leve |
| S1 moldes e medida da `final` do M3 | Jay | 2 a 3 | Depois do commit das regras |
| S2 flag e rótulo em recall, `context.md` e busca | Dani | 5 a 8 | Depois da S1. Os testes `pg` rodam só no CI |
| S3 pacote V2, `context_items` e contagem | Dani | 5 a 7 | Depois de a `final` do M3 passar na Q4. É leve |
| S4 conjunto cego (`gen_blind.py`) | Jay | 3 a 4 | Depois do commit das regras, em paralelo com a S2 e a S3 (leve) |
| S4 rodadas e REPORT 2×2 | Dani | 3 a 5, mais o relógio (na 20261212, cerca de 30 min de Postgres por conjunto) | Só com `locks/pesado-ok` do Parker e sem outro pesado em curso |
| Passada de correção | Dani | 1 a 2 | Depois da revisão da Rita |
| Total | | Dani 24 a 36; Jay 5 a 7; soma 29 a 43 | A r1 previa 19 a 30 h. A diferença vem dos achados da Vera: conjunto cego, tabela fechada e três superfícies no produto. Na I-03 e na 20261212, o tempo real ficou bem abaixo da estimativa |

Custo: US$ 0. Sem API e sem modelo.

## Go

Nada roda antes da linha **Approved** e do merge da Fase 0. Sem sudo. Nenhum comando toca o OpenBot, outro agente, o `master` local ou a worktree de outro agente.

**1. Dani, início da S1** (worktree do PR):

```bash
set -euo pipefail
BARE=/var/lib/openbot/OpenBot/repos/axon.git
WI=/var/lib/openbot/OpenBot/repos/axon-wt/20261214-axon-i01-validade-dani
git -C "$BARE" fetch origin master
BASE="$(git -C "$BARE" rev-parse origin/master)"
git -C "$BARE" show "$BASE:pyproject.toml" | grep -q 'opentelemetry-api.*!=1.46.0' || { echo "Fase 0 não está no master"; exit 3; }
git -c gc.auto=0 -C "$BARE" worktree add -b dev/axon-i01-validade "$WI" "$BASE"
echo "base produto $BASE"
```

**2. Dani, início da S3; Jay, depois do commit das regras** (worktrees da PoC). Os comandos rodam com `PYTHONPATH="$WI/src:$WP"`:

```bash
set -euo pipefail
BARE=/var/lib/openbot/OpenBot/repos/axon.git
POC="$(git -C "$BARE" rev-parse poc/axon-desempate)"
git -c gc.auto=0 -C "$BARE" worktree add -b poc/axon-i01 /var/lib/openbot/OpenBot/repos/axon-wt/20261214-axon-i01-poc-dani "$POC"
# Jay, numa worktree própria e só depois do sha das regras no STATE.md:
# git -c gc.auto=0 -C "$BARE" worktree add -b poc/axon-i01-cego /var/lib/openbot/OpenBot/repos/axon-wt/20261214-axon-i01-cego-jay "$POC"
```

**3. Ambiente da S4.** Um `$CX` próprio da Dani, recriado pelos itens 2 e 4 do `## Go` de `cadeias/20261212-axon-complemento-openbot/plan.md`, com o caminho trocado para a pasta da Dani. O Parker grava `locks/pesado-ok` antes da carga e apaga quando a Dani avisa que acabou.

## Out of scope

| Excluded | Why |
| --- | --- |
| Ligar `validity_labels` por padrão ou omitir a substituída | A dec-115 teve cerca de 9% de precisão em dado real; isso espera um M3 em dado real, depois da fatia 4 (Q3) |
| Mudar a data dos itens da v2 na carga (a Q2 da r1) | Saiu. Só a mesma origem substitui, e uma AXON contra uma nativa sempre dá "em conflito", então a data da carga não decide nada. Discordo da Vera só aqui: com a regra fechada, a régua muda só na contagem (Q1), e a tabela 2×2 cruza régua × conjunto em vez de régua × data |
| Copiar as memórias nativas para dentro do AXON | Guardaria uma segunda cópia das memórias do agente. Com `context_items`, o AXON só vê o que já está no contexto do chamador |
| Juiz por LLM ou embedder | D6 |
| Validade de lições e conversas | A I-01 trata fatos com valor (decisões e memórias) |
| Vencer, gravar validade ou mudar `status` | D-A ("nada vence automaticamente até as fatias 4 e 6"); o prazo só rotula |
| M3 sobre o histórico git real do AXON, com amostra conferida por uma pessoa (a forma do DOSSIE) | "Dado real só após a fatia 4" (base de decisões); aqui o M3 é inventado, e a `final` é escrita por outro agente |
| Partição por identidade (fatia 4) | Hoje a partição é o repo; a fatia 4 é a Fase 3 |
| M2, os 20 pares do S6 | A I-01 não muda a busca, então o top-5 e o M2 ficam iguais |
| I-03 e I-04 | Cadeias próprias |

## Assumptions

| Assumption | Chosen default | Rationale | Confirmed? |
| --- | --- | --- | --- |
| Meta do G1 | Refazer a 20261212 com falsos (c) ≤ (a) e ≤ 10/100, e acerto (c) ≥ (a) + 10; entrada v2-q056; sem LLM (D6) | G1 item 4 | y |
| Ordem | Planejar agora; o build da Dani só depois do merge da Fase 0 | G1 item 4 | y |
| Dados do M3 e do conjunto cego | Inventados, sem o histórico git real | Base de decisões aceita ("Vamos fazer isso"): "dado real só após a fatia 4" | y |
| Q1 Régua nova (mudança de régua) | A armadilha rotulada pelo AXON não conta como falso. O item certo com `superseded` ou `expired` conta como falso. O item certo com `in conflict` vira "ambígua", sem contar como acerto. A meta do G1 passa a valer na régua nova, e a antiga sai ao lado | Na régua antiga, ≤ 10 é impossível (a nativa sozinha tem 20). Como "em conflito" não dá acerto, marcar tudo "em conflito" derruba o acerto e não passa | n |
| Q2 Conjunto cego | O veredito sai de um conjunto novo, escrito pelo Jay depois do commit das regras; os 165 da 20261212 viram `dev`. É um segundo agente, acima do teto F | As regras cobrem os moldes da 20261212 por construção, e os ids estão publicados (Vera, achado 3) | n |
| Q3 Produto | Flag `validity_labels` desligada por padrão. Ligada, só rótulo em recall, `context.md` e busca, sem omitir | Precedente da dec-115 em dado real; o M3 aqui é inventado | n |
| Q4 Metas do M3 | n ≥ 50 por classe. Limite inferior de Wilson 95%: precisão de substituído ≥ 0,90 e de em conflito ≥ 0,85, recall dos dois ≥ 0,75. "Atual" em par sem sinal = 0. Falsos positivos ≤ 0,05 por tipo de negativo | Mede a regra central (fail-closed), não só a média (Vera, achado 10) | n |

**Open questions:** Q1, Q2, Q3 e Q4 (linhas `n` acima), mais o item 5 (rodada acima do teto F). Q1 e Q2 bloqueiam o build; vão ao G2 com a recomendação.

## Answers

- G1 literal (2026-12-07): "1 sim, 2 sim, 3 sim, 4 sim". O item 4 vem do `decisions.md`: Pietro planeja agora; build da Dani só depois da Fase 0 mesclada; meta falsos (c) ≤ (a) e ≤ 10/100; entrada v2-q056; sem LLM (D6). Os itens 2 e 3 (portões e Fase 0) estão na 20261213; o texto do item 1 não está no `decisions.md` - criteria 1, 4, 14, 17; Assumptions; Out of scope

**Perguntas do G2** (cada resposta entra aqui literal, numa linha, e muda a linha `n`):

**Q1 (bloqueia, muda a régua).** Na régua de 20261212, (c) ≤ 10 é impossível: a nativa sozinha tem 20 falsos. A proposta de régua nova tem quatro partes. (1) Uma armadilha que o AXON rotula (substituída, vencida ou em conflito) deixa de contar como falso. (2) O item certo rotulado como substituído ou vencido conta como falso. (3) O item certo "em conflito" vira "ambígua" e não conta como acerto. (4) A meta do G1 vale nessa régua, com a antiga ao lado (tabela 2×2). Recomendo: sim. Resposta: ____

**Q2 (bloqueia).** O veredito sai de um conjunto cego: memórias e decisões novas, inventadas pelo Jay só depois de as regras da Dani terem commit. Os 165 da 20261212 viram `dev`. Isso põe um segundo agente na cadeia, acima do teto F. Recomendo: sim. Resposta: ____

**Q3.** No produto, a validade fica atrás de uma flag desligada por padrão. Ligada, ela só rotula, em recall, `.axon/context.md` e `axon_search`, e nunca esconde. Ligar por padrão fica para depois de um M3 em dado real, após a fatia 4. Recomendo: sim. Resposta: ____

**Q4.** Metas do M3, com a `final` escrita pelo Jay e no mínimo 50 casos por classe. Precisão, no limite inferior de Wilson: substituído ≥ 0,90 e em conflito ≥ 0,85. Recall dos dois ≥ 0,75. "Atual" em par sem sinal = 0. Falsos positivos ≤ 0,05 por tipo de negativo. Recomendo: sim. Resposta: ____

**Item 5 (aviso).** A rodada de quebra da Vera passou do teto da trilha F sem aviso prévio. Ela mudou o plano (linha Break the plan).

## Differences from the source

None - the product matches the source; não há tela nem desenho. A forma do M3 difere do DOSSIE, que não vincula, e isso está em Out of scope.

## Sources

- `Shared/cadeias/20261214-axon-i01-validade/decisions.md` - binding - G1 "1 sim, 2 sim, 3 sim, 4 sim" e o item 4
- `Shared/cadeias/20261214-axon-i01-validade/break-round.md` - Vera, rodada única: FAIL, 2 críticos e 8 altos, read 2026-12-07
- `Shared/discovery/axon-memoria-ferramentas/DOSSIE.md` §4 e §5 (I-01, I-09, I-12, D-A, M2, M3) - non-binding - desenho e a referência de 18 a 30 h, read 2026-12-07
- `Shared/evidence/parker/axon-roadmap-confiabilidade.md` - binding - Fase 1 e portão 2
- `Shared/evidence/parker/axon-base-decisoes.md` - binding - D6, local, dado real só após a fatia 4
- `Shared/evidence/jay-20261212-axon-complemento-openbot/REPORT.md` - veredito, falsos por decisão e C0, read 2026-12-07
- `Shared/cadeias/20261212-axon-complemento-openbot/plan.md` - harness, "falso" da Q1 e travas de memória do `## Go`
- `Shared/cadeias/20261213-axon-fase0-ci-desempate/plan.md` - desempate estável e o ramo `poc/axon-desempate`
- `Shared/axon-baseline/v2`: `questions-final.jsonl`, `distractors.jsonl` e `v1/corpus.jsonl`. A previsão dos 11 itens certos com quase-erro do mesmo texto saiu da contagem em `$TMPDIR/i01/mask.py` (só leitura, 2026-12-07)
- AXON 8232848: `src/axon/recall/strategy.py:84-275`, `recall/supersession.py`, `core/decision.py:16,34-55`, `mcp/server.py:319,528,545-570,598`, `hooks/file_bridge.py:150-178`, `store/pg_decision_repository.py:100-190`, `tests/recall/test_supersession.py`, `docs/decisions/dec-115-supersession-ranking-penalty.md` - read 2026-12-07
- AXON 3c71e9a: `poc/axon_memoria/v2.py`, `poc/axon_complemento/run_cx.py`, `gen_mem.py:161-290`, `nativa.py:179-210`, `report_cx.py` - read 2026-12-07

**Approved** — Sammy, 2026-12-07T21:06:16-03:00: "Aprovar Fase 0; Aprovar I-01" (sim em 1 a 4; Jay como segundo agente acima do teto F aceito). Build só após merge do PR da Fase 0.
