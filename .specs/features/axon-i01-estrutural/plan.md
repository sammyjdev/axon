# AXON I-01 estrutural: número-identificador decidido pela posição, sem lista de nomes, e o cwd ilegível

**Track:** F
**Break the plan:** not owed - trilha F (G1 item 5), sem escrita em terceiro e sem porta de mão única; a chave é calculada na leitura
**Heavy loads:** nenhuma - as medidas são Python puro sobre arquivos de poucos KB (360 casos do m3-final2 e menos de 200 casos cegos); na VPS só os arquivos de teste nomeados no Go, com `timeout 600`; a suíte completa roda só no CI (G1 item 4)
**If a measured gate fails:** crit 11 (cego): uma correção na regra do critério 6, depois um conjunto cego novo da Vera (conjunto d, escrito só depois do sha novo no STATE), semente `m3-entnum-20261215-d`, rodado uma vez; uma segunda falha para o build e vai ao Axel, com o PR em draft e `validity_labels` desligada. Crit 10 (m3-final2, já usado na Fase 4) é regressão: uma falha volta à S2 como teste vermelho. Crit 12 não é portão do merge (Q3)

Trilha: F (G1 item 5). Cadeia: 20261215-axon-i01-estrutural. Builder: Dani. Revisão: Rita, uma vez. Moldes cegos: Vera. Planejador: Pietro. G2: Axel, por delegação do Sammy. Merge: só o Sammy.

**Base: `master` 6f7a43738aba0c6fb0005bda0ad0030b892074d2** ("Fase 4 ... (#258)"), conferida com `git ls-remote` em 2026-12-15. Leitura num clone só leitura do próprio Pietro.

Fontes, sem refazer o discovery:
- `decisions.md` desta pasta (G1 de 5 itens, do Axel por delegação);
- o plano e o STATE da Fase 4 (`cadeias/20261219-axon-fase4/`): critérios 9 a 11, STATE l.16-27 (as duas falhas do crit 11) e l.37 (o `axon --help` com PermissionError);
- o código em 6f7a437: `src/axon/validity/facts.py`, `tests/validity/test_facts.py`, `tests/fase4/test_s3_entity_numbers.py`, `src/axon/config/runtime.py:117-172`, `tests/characterization/test_config_path_characterization.py`, `.github/workflows/ci.yml`;
- `Shared/evidence/dani-20261219-axon-fase4/m3-c11/` (o runner `entnum.py` e os conjuntos a e b) e `Shared/evidence/jay-20261214-axon-i01-validade/m3-final2/`.

## Problem

**O que falha.** O crit 11 da Fase 4 falhou duas vezes: 20/60 e 50/80 pares de entidades diferentes ("Ticket 1203" e "Ticket 1207") lidos como o mesmo fato, com teto de 0,05. A regra de hoje só guarda o número na chave quando a palavra antes dele está numa lista (`ENTITY_WORDS`). Cada conjunto cego novo traz nomes fora da lista. Aumentar a lista não fecha o problema. Por isso `validity_labels` segue desligada em produção, e o item velho ainda é entregue.

**A correção estrutural.** Decidir pela posição do número na frase, com listas fechadas de palavras de função (artigo, preposição, conjunção, pronome, cópula e auxiliar), e não por uma lista de nomes. As 360 frases do m3-final2 mostram que todo número que muda de valor fica em três posições:
- depois de palavra de função: "blocos de 125 linhas", "o peso é 0.35";
- com unidade depois: "caps uploads at 64 mb";
- entre um verbo e o que ele conta: "keeps 24 warm connections", "sobe 18 instâncias".

Os nomes que os dois conjuntos cegos usaram ficam em outras posições: no começo da oração ("Ticket {n} closed"), depois de artigo ou preposição ("listens on port {n}"), e com o número no fim da oração ou antes de palavra de função.

**O preço, declarado (Q2).** Sem lista, "dia 10" em "entrega no dia 10" fica igual a "port 5432" em "listens on port 5432", que tem de ser entidade (teste de `tests/validity`, que não muda). Então "entrega no dia 10" e "entrega no dia 12" viram dois fatos, e o mesmo vale para "retries 3", "node 20" ou "timeout 30" sem unidade no começo da oração. O erro vai para o lado seguro: os dois itens ficam vigentes e nada é escondido. Perde-se o sinal de "substituído" nesses casos.

**O cwd ilegível (S1).** Sem `AXON_CONFIG`, `get_axon_config_path` olha `axon.toml` na pasta atual. Se a pasta não deixa atravessar, `Path.exists()` levanta `PermissionError`; se a pasta foi apagada, `Path.cwd()` levanta `FileNotFoundError`. Hoje qualquer comando cai, inclusive `axon --help` (Fase 4, STATE l.37).

**O filtro de conteúdo fica de fora.** Ele é outra regra, em outro módulo (`recall`), e pede outra medida cega (os 30/40 da Fase 3). Junto, dobraria a S3 e a revisão. G1 item 3: "filtro só se couber, senão cadeia própria". Vai para cadeia própria (Q1).

## Must never

| Must never | Mechanism | Criterion |
| --- | --- | --- |
| Ligar `validity_labels`, mudar `deploy/`, `/etc/axon`, o servidor ou o piloto | O diff fica em `src/axon/validity/`, `src/axon/config/runtime.py`, `tests/` e `benchmarks/validity/`. A Rita confere o `git diff --stat`. Na VPS só rodam os testes nomeados no Go | 13 |
| A Dani ver os moldes cegos antes de a regra estar congelada | A Vera só escreve depois de o `rules_sha` final estar no STATE. O STATE guarda a hora do sha e o sha256 de cada conjunto antes de cada execução | 11, 13 |
| Ajustar a regra olhando o conjunto cego | O `rules_sha` de cada `result.json` é o da cabeça do PR. Uma segunda tentativa só com um conjunto novo (linha "If a measured gate fails") | 11, 13 |
| Uma lista de nomes de entidade voltar, com outro nome | `ENTITY_WORDS` deixa de existir; um teste de propriedade com 200 nomes inventados; a Rita lê cada lista de `facts.py` | 5, 7 |
| Um número que muda de valor no m3-final2 virar entidade, e o "substituído" sumir sem ninguém ver | O crit 10 roda o m3-final2 inteiro com todos os portões da Q4 | 10 |
| Mudar `fold`, datas, unidades, `VALUE_WORDS` ou a chave de texto sem número | Teste com pelo menos 20 textos sem número e a chave de 6f7a437 escrita nele. `tests/validity` passa sem mudar | 8, 9 |
| Suíte completa na VPS (causa do `memory_high` de 11/12) | Go, passo 3: na VPS só os arquivos nomeados, com `timeout 600` | 13 |
| Um leitor da configuração mudar com a pasta legível | Os 3 testes de caracterização passam sem mudar | 3 |
| Um escritor da configuração gravar onde não grava hoje | Critério 4 | 4 |

## External behavior

| Behavior relied on | Verified by | Evidence |
| --- | --- | --- |
| Python 3.12.3: `Path.exists()` num caminho dentro de uma pasta que não deixa atravessar levanta `PermissionError` e não devolve False | sandbox | Nesta VPS, euid 999, pasta em modo 000 em `$TMPDIR`, 2026-12-15. Produção: Fase 4, STATE l.37 (`axon --help` saiu 1 com PermissionError em `/home/sj_vps/axon.toml`). A correção vale com ou sem esse erro: o leitor trata o erro como "sem arquivo" |
| Python 3.12.3: `Path.cwd()` com a pasta atual apagada levanta `FileNotFoundError` | sandbox | Nesta VPS, 2026-12-15 |
| `python -m <módulo>` inicia com a pasta atual apagada ou em modo 000 (`sys.path[0]` vira `''`) | sandbox | Nesta VPS, 2026-12-15: `python3 -m json.tool --help` saiu 0 nos dois casos |
| Root atravessa pasta em modo 000 (CAP_DAC_READ_SEARCH), então o teste do modo 000 só prova algo sem root | doc | `man 7 capabilities` nesta VPS, 2026-12-15 |
| As máquinas Linux do GitHub Actions rodam com um usuário comum que tem sudo sem senha, não como root | doc | docs.github.com, "GitHub-hosted runners reference", seção "Administrative privileges", lida em 2026-12-15 |

## Shape

**O que é reusado:**
- `fact_of`, `fold`, `VALUE_WORDS`, `UNITS`, `MASK`, `validity_limit` e o tipo `Fact`, com os mesmos nomes;
- a tabela de validade (`validity/table.py`) e `recall/validity_labels.py`, sem mudar;
- o runner `entnum.py` da Fase 4, byte a byte;
- o `measure_m3.py` de `poc/axon-i01` (3ee3511), numa cópia só leitura fora da worktree, e o `m3-final2` congelado.

**O caminho, passo a passo:**

```mermaid
flowchart TD
    A["1. classify (exists): itens da mesma partição"] --> B["2. fact_of (exists): chave e valores do texto"]
    B --> C{"3. número solto (exists)"}
    C -->|"unidade depois, nada antes, ou palavra de função antes"| V["4. valor mascarado (exists)"]
    C -->|"# antes, ou nome em posição de entidade"| E["5. fica na chave (new: por posição, sem lista)"]
    C -->|"zona ambígua"| X["6. escolha do builder, presa ao m3-final2 (new)"]
    V --> T["7. tabela de validade (exists): vigente, substituído, em conflito"]
    E --> T
    X --> T
    H["8. qualquer comando axon (exists)"] --> G["9. get_axon_config_path e os dois leitores (exists)"]
    G -->|"pasta atual sem permissão ou apagada"| N["10. como se não houvesse arquivo: env e padrões (new)"]
```

**Changes underneath**

| Front | What changes |
| --- | --- |
| domain | "Mesmo fato" muda só para números: a posição decide se o número é nome (fica na chave) ou valor (vira `<v>`). Quatro casos de teste da Fase 4 invertem (critério 8). Datas, unidades e palavras de valor não mudam |
| stored data | Nada. A chave é calculada na leitura; nenhuma linha do banco muda |
| readers | `validity/table.py` e `recall/validity_labels.py` leem a chave nova sem mudar. Com `validity_labels` desligada em produção, nada muda para o usuário até a G-ops do Sammy |
| shared code | `src/axon/validity/facts.py` (`fact_of`), usado por `validity/table.py:29`, `validity/__init__.py:8` e `recall/validity_labels.py:13`. `fold`, usado por `openbot/rules.py:16` e `store/memory.py:43`, não muda. `src/axon/config/runtime.py` (`get_axon_config_path`, `_load_toml_payload`, `_load_toml_runtime_overrides`), usado por todo comando e por `store/opening.py:49` |

Data: none - a chave é calculada na leitura; nenhuma tabela, coluna ou linha nova.

States: none - funções puras; o caminho da configuração é lido de novo a cada chamada.

## Surface

None - nenhuma rota HTTP, ferramenta MCP ou opção de comando muda.

**Fora de HTTP, o contrato é:**
- `fact_of(text) -> Fact`: mesmo tipo e mesmos nomes; muda só a decisão de número na chave ou no valor (critério 6).
- Qualquer comando `axon`, sem `AXON_CONFIG`, numa pasta atual ilegível ou apagada: segue como se não houvesse `axon.toml`. `axon --help` sai 0.
- `python benchmarks/validity/entnum.py --templates <T.json> --seed <S> --rules-repo <wt> --out <DIR>`: a mesma interface e as mesmas saídas do runner da Fase 4 (`result.json`, `cases.jsonl`, `per-case.jsonl`).
- `python benchmarks/validity/valnum.py`, com as mesmas opções: `result.json` com n, acertos, proporção, limite inferior de Wilson 95%, `rules_sha` e `templates_sha256`.

**As zonas do número (o contrato do critério 6).** Um número é uma sequência de dígitos, com ponto ou vírgula decimal entre dígitos, que não é data ISO e não vem logo depois de letra, dígito, `_` ou `-`. Assim colado, já é palavra hoje: "fase1", "v2", "dec-0042", "ADR-12". Uma unidade colada depois ("60s", "512MB") segue como hoje: número com unidade. Uma oração começa no início do texto ou logo depois de `.`, `;`, `:`, `!`, `?`, `,`, `(`, `)` ou travessão; esses sinais são a pontuação.
- **Zona de valor** (vira `<v>`): uma unidade de `UNITS` logo depois; ou nenhuma palavra antes na oração; ou a palavra logo antes é palavra de função.
- **Zona de entidade** (fica na chave): `#` logo antes (como hoje); ou, fora da zona de valor, uma palavra de conteúdo W logo antes, e vale uma de duas: W abre a oração ou vem logo depois de palavra de função ou pontuação; ou o número vem antes do fim da oração, de pontuação ou de palavra de função.
- **Zona ambígua:** o resto, isto é, conteúdo, W, número, conteúdo ("keeps 24 warm connections", "sobe 18 instâncias"). Escolha do builder, a mesma para todo W, presa ao crit 10. No m3-final2 esses números são valor.

## Landing

None - a chave é calculada na leitura e nada é gravado; tudo sai com um revert.

## Criteria

### S1: cwd ilegível (P1)

Os leitores da configuração tratam a pasta atual ilegível ou apagada como "sem arquivo".

**Acceptance Criteria**

1. WHERE `AXON_CONFIG` is unset, IF the current folder cannot be searched (`PermissionError`) or no longer exists (`FileNotFoundError`) THEN `get_axon_config_path`, `_load_toml_payload` and `_load_toml_runtime_overrides` SHALL NOT raise, and each reader SHALL return what it returns today when no `axon.toml` and no `prometheus.toml` exist (environment and defaults).
2. WHEN `axon --help` runs as a subprocess (`sys.executable -m axon --help`) with `AXON_CONFIG` unset, from a folder of mode 000 and from a deleted folder, THEN it SHALL exit 0 in both cases. The CI test SHALL NOT skip: IF it runs as root THEN it SHALL fail with a message that names root, since root crosses a folder of mode 000.
3. WHILE the current folder is readable, or WHERE `AXON_CONFIG` is set, the path and the content each reader returns SHALL be what they are on 6f7a437: `AXON_CONFIG` wins; then `axon.toml` in the folder; `prometheus.toml` only when `axon.toml` does not exist. The 3 tests in `tests/characterization/test_config_path_characterization.py` SHALL pass unchanged. A deterministic test in `tests/config/` SHALL make `Path.cwd` and `Path.exists` raise each error and check criterion 1.
4. The writers (`use_profile`, `create_profile` and `axon setup` in `cli/pb.py`) SHALL write only where they write today. With an unreadable or deleted current folder they MAY fail with an error, and SHALL NOT write anywhere else.

### S2: regra por posição, sem lista de nomes (P1)

O número fica na chave pela posição na frase, com listas fechadas de palavras de função.

**Acceptance Criteria**

5. The file `src/axon/validity/facts.py` SHALL hold no list of content nouns. `ENTITY_WORDS` and `_ENTITY_BEFORE` SHALL be gone, and a test SHALL check that `ENTITY_WORDS` cannot be imported. The only word lists SHALL be `VALUE_WORDS`, `UNITS` and closed, folded lists of pt-BR and English function words: articles, prepositions and their contractions, conjunctions, pronouns, copulas and auxiliaries.
6. WHEN `fact_of` meets a number THEN it SHALL place it by the zones of the Surface section:
   - in the value zone, the number SHALL be masked as a value;
   - in the entity zone, the number SHALL stay in the key;
   - the value zone SHALL win over the entity zone, except for `#`;
   - in the ambiguous zone, the builder's choice SHALL be the same for every content word and SHALL keep criterion 10.
7. The outcome of criterion 6 SHALL NOT depend on which content word stands before the number. A CI test SHALL draw at least 200 invented content words (fixed seed, letters only, none in any list of `facts.py`) and put each in at least 6 frames, in pt-BR and English, covering the entity, value and ambiguous zones. For every frame, it SHALL assert one outcome for all the words.
8. The 12 entity pairs, the 3 value pairs, `#254 merged` and `fase1 done` of `tests/fase4/test_s3_entity_numbers.py` SHALL keep their outcome. Four cases SHALL invert by design, and the rewritten file SHALL assert the new outcome, two facts each:
   - "report 5 pages" and "report 6 pages";
   - "transport 5" and "transport 6";
   - "entrega no dia 10" and "entrega no dia 12";
   - "fase  1 done" and "fase  2 done" (two spaces).

   The tests on `ENTITY_WORDS` SHALL be replaced by the tests of criteria 5 and 7. Every test in `tests/validity/` SHALL pass unchanged. IF one of them conflicts with criterion 6 THEN the builder SHALL record the conflict in STATE and ask Axel before changing it.
9. WHEN a text has no number as defined in the Surface section THEN `fact_of` SHALL return the same key and values as on 6f7a437. A test SHALL hold at least 20 such texts, in pt-BR and English, with dates, units and value words, and the 6f7a437 key and values written in it. `fold`, `VALUE_WORDS`, `UNITS`, `MASK`, `validity_limit`, the `Fact` type and the names in `axon.validity.__all__` SHALL NOT change.

### S3: medidas cegas (P1)

O m3-final2 de novo, o complemento de entidades com moldes novos e uma medida nova do lado do valor.

**Acceptance Criteria**

10. WHEN `measure_m3.py` (`poc/axon-i01`, 3ee3511, the command of `m3-c10-r2`) runs once on the frozen `m3-final2` (360 cases, sha256 238eac11d84811f94637ebfcba56bdf3746baeac887f4c869b155e0b5438251c) against the final rules commit THEN every Q4 gate SHALL hold, with Wilson 95% lower bounds:
    - precision of superseded ≥ 0.90 and of in-conflict ≥ 0.85;
    - recall of both ≥ 0.75;
    - "current" in an unsignalled pair = 0;
    - false positives ≤ 0.05 per negative type, with n ≥ 50 per class.
11. WHEN the class `neg-entity-num` is measured once with `benchmarks/validity/entnum.py`, byte-identical to the Fase 4 runner (sha256 17c2633f179b96cec1ca6499158a22f98bdd2805be3ac4b9b16e4df0cba901f1), with seed `m3-entnum-20261215-c` and a new set c of at least 16 templates by Vera, THEN the same-fact rate SHALL be ≤ 0.05. Set c SHALL be written after the final rules sha is in STATE, in the format of the Fase 4 sets (`author`, `class`, `templates` with `text` and `numbers`), and SHALL hold:
    - only numbers in the entity zone, with no `#` and no number glued to a word;
    - at least 4 templates for each form: W opening a clause; W after an article or a preposition inside a clause; W after a content word, with the number at the end of its clause or before punctuation; W after a content word, with the number before a function word;
    - at least 6 templates in pt-BR and 6 in English, at most half with `{n}` as the second token, and no noun used in sets a and b.
12. WHEN `benchmarks/validity/valnum.py` runs once with seed `m3-valnum-20261215-c` on a set of at least 12 templates by Vera of the class `pos-value-num`, written after the final rules sha is in STATE, THEN it SHALL write `result.json` with n, right, share, the Wilson 95% lower bound, `rules_sha` and `templates_sha256`. The runner:
    - SHALL take the flags of `entnum.py` and refuse the same way (another class, fewer templates than the minimum, `{n}` not exactly once, a dirty tree);
    - SHALL build max(60, 5 per template) cases, each with one template, two different numbers from its list, origin `axon:manual`, status active, partition `personal` and two distinct days;
    - SHALL count a case right when the older item is superseded and the newer is current.

    The set SHALL hold only numbers in the value zone, with at least 3 templates for each form: a function word before the number; punctuation before the number; the number opening its clause before the counted noun; a unit after the number. The share is reported and is not a merge gate (Q3). A CI test SHALL pin the sha256 of `entnum.py` and run `valnum.py` on synthetic templates written in the test, checking the shape of `result.json` and each refusal.
13. The diff SHALL touch only `src/axon/validity/`, `src/axon/config/runtime.py`, `tests/` and `benchmarks/validity/`. The final `rules_sha` (the git log of `src/axon/validity`, as the runner computes it) SHALL be written in STATE before Vera writes any set, and the sha256 and date of each set SHALL be in STATE before its run. Each set SHALL be run once. The results SHALL go to `Shared/evidence/dani-20261215-axon-i01-estrutural/` (`m3-c10/`, `m3-c11-c/`, `valnum-c/`), and the `rules_sha` of each result SHALL be the one at the head of the PR.

## Pronto

- S1 a S3 commitadas no PR draft, com o CI verde. A Rita revisa uma vez e a Dani faz uma passada de correção.
- Depois da correção: o `rules_sha` final no STATE, os conjuntos c da Vera com sha256 no STATE, e os critérios 10, 11 e 12 rodados uma vez cada, com a evidência na pasta do critério 13.
- Critérios 10 e 11 passando; o número do critério 12 no STATE.
- Uma linha do Axel no STATE. O Sammy mescla. `validity_labels` segue desligada: religar é G-ops do Sammy, fora desta cadeia.

## Quem constrói, horas e custo

| Parte | Horas (estimativa, não medida) | Base |
| --- | --- | --- |
| S1 cwd | 1 a 2 | Dois leitores e um caminho; teste por monkeypatch e por subprocesso |
| S2 regra | 3 a 5 | Listas fechadas de palavras de função, zonas, teste de propriedade, reescrita de um arquivo de teste |
| S3 runners | 1 a 2 | Cópia do `entnum.py`, `valnum.py` no mesmo molde, teste de forma |
| Total da Dani | 5 a 9 | Pelo histórico (F-73), deve sair em menos |
| Vera (conjuntos c) | 1 a 2 | 16 moldes de entidade e 12 de valor, pelas cotas |
| Rita e correção | 1 a 2 | Uma revisão |

Custo: US$ 0. Nenhuma API paga; o CI é o que já existe.

## Go

Nada roda antes da linha **Approved**. Sem sudo para agentes. Ninguém mescla, a não ser o Sammy.

**Approved** (2026-12-15, Axel, por delegação do Sammy de 2026-12-08, recomendação do Axel): plano r1 sha256 65c5682d88305bf883a6d8d61526f48055765a33e66b9541e345c8a87c9b29e9. Q2 aceita (preço: "entrega no dia 10" e "retries 3" no começo da oração viram dois fatos, erro para o lado seguro). Q1 filtro de conteúdo: cadeia própria. Q3 crit 12 informa e não trava o merge. Q4 Vera escreve os conjuntos c só depois do rules_sha final.

1. **Worktree.** A Dani busca o `origin`, confere `origin/master` = 6f7a43738aba0c6fb0005bda0ad0030b892074d2 e só então cria a worktree:

   ```bash
   git -C /var/lib/openbot/OpenBot/repos/axon.git worktree add -b dev/axon-i01-estrutural /var/lib/openbot/OpenBot/repos/axon-wt/20261215-axon-i01-estrutural-dani 6f7a43738aba0c6fb0005bda0ad0030b892074d2
   ```

2. **Push e PR draft:** autorizados pelo G2 (G1 item 5). Merge só do Sammy.
3. **Testes na VPS:** só `timeout 600 python -m pytest tests/validity tests/fase4/test_s3_entity_numbers.py tests/characterization/test_config_path_characterization.py tests/config/<arquivo novo da S1> -q`. A suíte completa roda só no CI.
4. **Ordem:** S1 → S3, uma fatia por commit. Commits "S<n>: fix CI" são permitidos. O M3 usa uma cópia só leitura de `poc/axon-i01` fora da worktree; a Dani pode rodar o crit 10 durante a S2 como regressão, e a execução que conta é a da regra final.
5. **Medidas:** depois da revisão e da correção, a Dani grava o `rules_sha` final no STATE e avisa o Axel, que pede os conjuntos c à Vera. A Dani grava o sha256 de cada conjunto e roda os critérios 10, 11 e 12 uma vez cada.
6. **VPS:** nada é instalado, reiniciado ou ligado. O servidor e o piloto não mudam (G1 item 4).

## Out of scope

| Excluded | Why |
| --- | --- |
| Ligar `validity_labels` em produção | G1 item 2: G-ops do Sammy, só depois de passar |
| Filtro de conteúdo para itens envenenados da mesma partição (30/40) | G1 item 3 ("filtro só se couber, senão cadeia própria"): outro módulo e outra medida cega; cadeia própria (Q1) |
| Medir a zona ambígua com moldes cegos | Nenhum dos dois conjuntos cegos a usa. É limite documentado: a escolha do builder fica presa ao m3-final2, onde esses números são valor |
| Recuperar o "substituído" de "entrega no dia 10" e "retries 3" no começo da oração | Preço declarado da regra sem lista (Q2); erra para o lado seguro |
| Fazer os escritores da configuração funcionarem com a pasta ilegível | O bug é de leitura; os escritores só não podem gravar em lugar novo (critério 4) |
| Servidor, piloto, `deploy/`, `/etc/axon` | G1 item 4 |
| Suíte completa na VPS | G1 item 4 |

## Assumptions

| Assumption | Chosen default | Rationale | Confirmed? |
| --- | --- | --- | --- |
| Objetivo | Regra estrutural do número-identificador; crit 11 ≤ 0,05 no complemento | G1 item 1 | y - G1 item 1 |
| Flag | Segue desligada; religar é G-ops do Sammy | G1 item 2 | y - G1 item 2 |
| Bug do cwd | S1 pequena, só leitura | G1 item 3 | y - G1 item 3 |
| Testes | Suíte só no CI; na VPS só os arquivos nomeados, com `timeout` | G1 item 4 | y - G1 item 4 |
| Trilha e revisão | F; Rita 1x; push e PR draft pelo G2; merge do Sammy | G1 item 5 | y - G1 item 5 |
| Q1 Filtro de conteúdo | Cadeia própria | Não cabe: outro módulo, outra medida cega e outra revisão | n |
| Q2 Semântica por posição | As zonas da Surface e as quatro inversões do critério 8 | Única forma sem lista que separa "Chamado 88 encerrado" de "keeps 24 warm connections" e mantém o m3-final2; erra para dois fatos vigentes, sem esconder nada | n |
| Q3 Medida do lado do valor (crit 12) | Rodada e informada, sem travar o merge; limite inferior ≥ 0,75 exigido antes de pedir ao Sammy para ligar a flag. O Axel pode cortá-la | O lado do valor já tem o crit 10; o crit 12 cobre frases novas | n |
| Q4 Moldes cegos | A Vera escreve os conjuntos c depois do sha final, e o conjunto d só se o crit 11 falhar | Mesma autora dos conjuntos a e b, que não constrói nem vê a regra antes | n |

**Open questions:**
- Q2 blocks G2: aprovar o plano é aceitar as zonas e as quatro inversões; recusar volta ao Pietro.
- Q4 blocks crit 11: a Vera precisa estar livre depois do sha final; o Axel combina com ela.
- Q1 e Q3 estão abertas com recomendação e não bloqueiam (Assumptions).

## Answers

- G1 item 1 (Axel, por delegação do Sammy, decisions.md): "Objetivo: correção estrutural da regra número-identificador e passar o crit 11 (falsos <= 0,05) no teste complemento. Rec: sim." - criteria 5, 6, 7, 11; Assumptions
- G1 item 2: "Fora do escopo: ligar validity_labels em produção (G-ops do Sammy, só depois de passar). Rec: sim." - criterion 13; Out of scope; Pronto
- G1 item 3: "Junto, no mesmo plano em fatias pequenas: bug do cwd ilegível (src/axon/config/runtime.py get_axon_config_path) e filtro de conteúdo para itens envenenados da mesma partição (30/40). Rec: bug do cwd na S1 (pequeno); filtro só se couber, senão cadeia própria." - criteria 1 to 4; Out of scope; Assumptions (Q1)
- G1 item 4: "Sem mexer no servidor nem no piloto; testes na pasta da Dani sem suíte completa na VPS (causa de memory_high em 11/12): usar CI ou limitar. Rec: sim." - criterion 13; Go (passos 3 e 6); Out of scope
- G1 item 5: "Trilha F; Rita revisa 1x. Push/PR draft autorizados pelo G2; merge só do Sammy. Rec: sim." - Go (passos 2 e 4); Pronto; Assumptions
- Pedido do Axel (mensagem d49dc605, 2026-12-15): "correção estrutural da regra número-identificador (I-01) para passar o crit 11 (falsos <= 0,05); S1 pequena para o bug do cwd ilegível (get_axon_config_path); filtro de conteúdo só se couber. Religar validity_labels em produção é fora de escopo (G-ops do Sammy)." - criteria 1 to 13; Out of scope

## Sources

- `decisions.md` desta pasta, lido em 2026-12-15.
- `cadeias/20261219-axon-fase4/plan.md` (sha256 7aec837d…), critérios 9 a 11, e `STATE.md` l.16-27 e l.37.
- `axon` em 6f7a437: `src/axon/validity/facts.py`, `src/axon/validity/__init__.py`, `tests/validity/test_facts.py`, `tests/fase4/test_s3_entity_numbers.py`, `src/axon/config/runtime.py:117-172`, `src/axon/store/opening.py:45-56`, `tests/characterization/test_config_path_characterization.py`, `.github/workflows/ci.yml` (matriz 3.11 e 3.12), `tests/identity/test_containment.py` (o mesmo cuidado com root).
- `Shared/evidence/dani-20261219-axon-fase4/m3-c11/`: `entnum.py` (sha256 17c2633f…), `templates-entnum.json` (a, Vera, 12 moldes, sha256 550df09b…) e `templates-entnum-b.json` (b, Vera, 16 moldes, sha256 1e5d6415…), `run/` e `run-b/`.
- `Shared/evidence/jay-20261214-axon-i01-validade/m3-final2/m3-final.jsonl` (sha256 238eac11…): posição de cada número das classes positivas e negativas, contada em 2026-12-15 (só contagem).
- `Shared/evidence/dani-20261219-axon-fase4/m3-c10-r2/m3-result-final.json`: portões da Q4 contra 7593d369.
- Python 3.12.3 nesta VPS, em `$TMPDIR`, 2026-12-15; `man 7 capabilities`; docs.github.com, "GitHub-hosted runners reference", lida em 2026-12-15.
