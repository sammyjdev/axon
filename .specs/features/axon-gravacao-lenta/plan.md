# axon gravação lenta: o `axon_remember` com 10.000 memórias demora no máximo 2 vezes o tempo de 1.000, com o mesmo comportamento?

**Track:** F
**Settled mid-build:** (Axel, recomendação por delegação, 25/12/2026, decisions.md "Mid-build") Q1 rec: `tests/partition/test_migration_0013.py` pode ser editado só para a 2ª aplicação parar na 0013 (critério 18 ganha esse 4º arquivo). Q2 rec: a migração 0015 usa `ADD COLUMN IF NOT EXISTS` e `CREATE INDEX IF NOT EXISTS` (estilo da 0013), sem editar `tests/store/test_session_timestamptz.py`. Correção do PR #263, F2 (Axel, por delegação, 25/12/2026, decisions.md "Mid-build/G3"): Q1 (a) rec: o custo da consulta de preenchimento e da busca com linhas legadas sem origem fica aceito neste PR como custo conhecido, com os números no dec-140 e no relatório e a contagem de produção dita como não medida; (b) índice parcial e (c) pular a consulta ficam fora deste plano.
**Approved** (Axel, por delegação, 24/12/2026): plano aprovado; Q1 = sim, vale o sha256 do bloco `results` (decisions.md, G2).
**Break the plan:** not owed - trilha F (a rodada Vera + especialista é só da trilha C)

Cadeia 20261224-axon-gravacao-lenta (dono Axel). Planejador: Pietro. **Builder: Dani.** Revisão: Rita, uma vez + uma correção. Merge só do Sammy. Repo `sammyjdev/axon` (público), base master 718d087, ramo `dev/axon-gravacao-lenta`.
`Tests: atdd` (o contrato está escrito em `.specs/features/axon-fase4/plan.md:376`: texto igual depois do `fold`, no mesmo projeto e partição, não grava e responde `already remembered <id>`).
`$E` = `Shared/evidence/axon/gravacao-lenta/`. Parada: gasto, dado real, produção, perda de dado ou dúvida de escopo = parar e perguntar ao Axel.

Por que cabe na trilha F: o build não toca produção, a migração só acrescenta uma coluna e um índice, e a coluna é calculada a partir do texto que já está gravado, então desfazer não perde nada. Se o S0 mostrar outra coisa, é parada, não troca de trilha por conta própria.

## Problem

Cada `axon_remember` lê e normaliza todas as memórias do projeto para saber se o texto já existe. O tempo cresce com o que já está guardado: média das últimas 100 gravações de 25,0 ms com 1.000 memórias e 305,5 ms com 10.000 (12,2 vezes), medida em 24/12/2026 com dados inventados, Postgres 16.16 local, VPS de 2 vCPU. A trava que protege os números `dec-N` fica presa esse tempo todo, então as outras gravações esperam. Quem paga é o agente que grava; a fonte não diz quantas memórias a produção tem hoje, e eu não li a produção.

A suspeita do G1 sobre o `MAX/SUBSTRING` não se confirmou na minha medição prévia: ele explica cerca de 2% do crescimento, e a leitura total com a normalização, cerca de 98% (F-01). O S0 confere isso no código real antes de qualquer conserto.

Quando isto sair: gravar com 10.000 memórias custa no máximo 2 vezes o que custa com 1.000, e quem usa não percebe outra diferença.

## Must never

| Must never | Mechanism | Criterion |
| --- | --- | --- |
| Perder ou alterar uma memória já gravada | a migração só acrescenta coluna e índice; o preenchimento só escreve na coluna nova | 7, 12, 15 |
| Guardar de novo o que hoje é recusado, ou recusar o que hoje é guardado | teste diferencial, código antigo contra novo | 9, 13 |
| Repetir, pular ou trocar um número `dec-N` em relação a hoje | continua maior + 1 sob a mesma trava; sem sequence | 10, 13, 14 |
| Misturar projetos ou partições na comparação | projeto e partição continuam na consulta | 9, 13 |
| Migração sem volta | `way-back 0015` testado para baixo e para cima | 15 |
| Tocar produção (`axon-mcp*`, banco em uso) ou usar memória real | a ferramenta de medir recusa outro endereço; textos inventados por semente | 2, 3, 24 |
| Atingir a meta piorando o caso pequeno | o tempo novo com 1.000 não pode passar do antigo | 20 |
| Agente mesclar, aprovar, migrar produção ou fazer deploy | PR draft; merge do Sammy; produção é G-ops, fora do build | 24 |

## External behavior

| Behavior relied on | Verified by | Evidence |
| --- | --- | --- |
| F-01 De 1.000 para 10.000 linhas a gravação foi de 20,56 para 209,68 ms (mediana de 30): leitura e normalização +185,5 ms, `MAX/SUBSTRING` +3,8 ms, resto sem crescer | sandbox | `$E/spike-pietro/saida-1.txt`, 24/12/2026 23:22, tabela simplificada, SQL meu, sem gatilhos |
| F-02 Índice com o resumo na frente e sem `ANALYZE` na migração: consulta de 0,96 ms com 10.000 linhas. Com projeto na frente, 7,46 ms; com `ANALYZE` na migração, 3,99 ms, porque o banco escolhe ler tudo | sandbox | `$E/spike-pietro/saida-2.txt`, 24/12/2026, mediana de 20 |
| F-03 Coluna nova sem valor padrão não reescreve a tabela; pede trava exclusiva curta | doc | [sql-altertable, PG 16](https://www.postgresql.org/docs/16/sql-altertable.html): "In neither case is a rewrite of the table required", 24/12/2026 |
| F-04 `CREATE INDEX` comum cabe na transação da migração e segura escritas até acabar; `CONCURRENTLY` não cabe | doc | [sql-createindex, PG 16](https://www.postgresql.org/docs/16/sql-createindex.html), 24/12/2026; no spike, coluna + índice em 10.000 linhas levaram 12 a 15 ms |
| F-05 Sequence deixa buracos: "cannot be used to obtain gapless sequences" | doc | [functions-sequence, PG 16](https://www.postgresql.org/docs/16/functions-sequence.html), 24/12/2026 |
| F-06 Um `UPDATE` que esperou outro confere o `WHERE` de novo na versão nova da linha | doc | [transaction-iso, PG 16](https://www.postgresql.org/docs/16/transaction-iso.html): "The search condition of the command (the WHERE clause) is re-evaluated", 24/12/2026 |
| F-07 Índice parcial só é usado se a condição da consulta casar com a dele | doc | [indexes-partial, PG 16](https://www.postgresql.org/docs/16/indexes-partial.html), 24/12/2026 |
| F-08 Índice de número com `LIKE 'dec-%'` faz a gravação de um id como `dec-rehearsal` falhar; com `~ '^dec-[0-9]{1,9}$'` não falha | sandbox | `$E/spike-pietro/saida-1.txt`, 24/12/2026 |
| F-09 O `results_sha256` da régua inclui o commit e o sha de `memory.py`: 775d6ff e 187de5b têm o mesmo bloco `results` e hashes diferentes | test | JSONs em `Shared/evidence/axon/recall-melhoria/`, hash refeito por mim em 24/12/2026 |
| F-10 A régua `benchmarks/recall` não abre banco nem chama `axon_remember`: ela prova a leitura, não a gravação | doc | leitura de `benchmarks/recall/measure.py` em 187de5b, 24/12/2026 |
| F-11 master = 718d087; PRs abertos: #262 e #259, os dois draft. O #262 não muda nada em `src/` | production | leitura no GitHub, só leitura, 24/12/2026 |

## Shape

Reusa a trava, o `fold`, as migrações versionadas e o `axon db way-back` que já existem. A regra que decide "já existe" fica em Python, em `store/memory.py`, onde os testes de `tests/fase4` chegam; o banco só estreita a busca.

1. texto -> `remember` em `store/memory.py` (exists) corta em 250, normaliza com `fold` e calcula o resumo (`fold_digest`, new) (critérios 8, 9)
2. `_remember_on` (exists) pega a mesma trava e busca só linhas com o mesmo resumo ou ainda sem resumo, na ordem do id (door 1); confirma a igualdade do texto em Python (critérios 8, 9)
3. linhas antigas sem resumo: compara do jeito antigo e preenche até 1.000 por gravação (critério 12)
4. `_next_id` em `store/pg_decision_repository.py` (exists) dá o maior número + 1, como hoje (critério 10)
5. grava em `decisions` com o resumo; os outros 3 pontos que gravam também o escrevem (critério 11)
6. out: `(gravou, id)`, a mesma resposta de hoje
7. `benchmarks/remember` (new) mede antes e depois num Postgres descartável (critérios 2 a 6, 20, 21)

```mermaid
sequenceDiagram
    participant A as axon_remember
    participant M as remember e _remember_on (store/memory.py)
    participant N as _next_id (store/pg_decision_repository.py)
    participant P as decisions (Postgres)
    A->>M: 1. texto
    M->>P: 2. trava e busca por resumo igual ou vazio
    P-->>M: 0 ou poucas linhas
    M->>M: 2. confirma a igualdade com fold
    M->>P: 3. preenche até 1.000 linhas antigas, se houver
    M->>N: 4. pede o próximo id
    N->>P: maior número + 1
    M->>P: 5. INSERT com o resumo
    M-->>A: 6. remembered ou already remembered
    Note over A,P: 7. benchmarks/remember mede este caminho num banco descartável
```

**Changes underneath**

| Front | What changes |
| --- | --- |
| domain | nada: "texto igual" continua sendo `fold(body).strip()` idêntico |
| stored data | coluna nova `decisions.fold_digest`, vazia nas linhas antigas; preenchida aos poucos pelas próprias gravações |
| readers | nenhum: `axon_recall`, export e painel não leem a coluna |
| shared code | `_next_id` - callers (`grep -rn "_next_id("`): `store/memory.py:154`, `:221`, `store/pg_decision_repository.py:288`, `:307`; só muda se o conserto I entrar. INSERT em `decisions`: `store/memory.py:157`, `:224`, `store/pg_decision_repository.py:118` (atualiza se o id existe), `:309` |

```mermaid
erDiagram
    PROCESS_SESSION ||--o{ DECISION : "origin_session (existe)"
    DECISION ||--o| FOLD_DIGEST : "coluna nova, vazia ou sha256"
```

New: a coluna `fold_digest` e o índice `decisions_fold_digest_idx` (door 1). Sem tabela nova. O índice **não** é único: import, `add_decision` e `save_decision` podem gravar textos iguais hoje, e isso continua. O resumo fica ao lado do próprio texto, no mesmo banco, e não vai para log nem resposta.

Estados de `fold_digest` (vazio = "não sei, conferir do jeito antigo"):

```mermaid
stateDiagram-v2
    [*] --> Preenchido : gravação nova
    [*] --> Vazio : linha anterior à 0015
    Vazio --> Preenchido : até 1.000 por gravação, só linha com origem
    Preenchido --> Preenchido : save_decision muda o texto
    Preenchido --> Vazio : conserto manual, seguro
```

## Surface

None - nothing consumed outside (nome, argumentos e respostas do `axon_remember` ficam iguais). Na linha de comando, `axon db way-back` passa a aceitar `0015`, e `0014` ou `0013` com a 0015 aplicada sai com o código 5, que já existe.

## Landing

| One-way door | Literal shape | Alternative rejected |
| --- | --- | --- |
| 1. Migração `0015_fold_digest.sql` (em `src/axon/store/migrations/pg/`), com volta em `wayback/0015.sql` | `ALTER TABLE public.decisions ADD COLUMN fold_digest text;` e `CREATE INDEX decisions_fold_digest_idx ON public.decisions (fold_digest, identity_partition, (frontmatter->>'repo'));`, sem `ANALYZE` (F-02). Valor: sha256 em hexadecimal de `fold(body or "").strip()` em UTF-8 com `surrogatepass`, calculado por uma única função Python | índice único: recusaria o que import e `save_decision` gravam hoje. `fold` em SQL: seria uma segunda versão da regra. Cache no processo: há mais de um processo. Só ler menos colunas: continua crescendo |
| 2. Só se a regra do critério 6 mandar, na mesma migração: índice do número (conserto I) | `CREATE INDEX decisions_dec_number_idx ON public.decisions ((CAST(SUBSTRING(id FROM 5) AS INTEGER))) WHERE id ~ '^dec-[0-9]{1,9}$';` e a mesma condição no `_next_id` (F-07, F-08) | sequence ou contador: deixa buraco quando a gravação falha e não reaproveita o número apagado (F-05); hoje reaproveita |

- Nothing else in this change is hard to reverse
- AD-001 o ramo sai da master 718d087 e **não depende do #262**: nenhum arquivo em comum. A régua roda no S2 a partir de uma cópia descartável de `benchmarks/recall` em 187de5b, nunca commitada. Recusado: empilhar no #262, porque prenderia este conserto a um PR que ainda espera o Sammy.
- AD-002 linhas antigas são preenchidas pelas gravações, não na migração: a migração é só SQL e o `fold` só existe em Python. Vira o ADR `dec-140` (ou o próximo livre), listado em `docs/ADR.md`.
- AD-003 linha antiga sem origem (`origin_agent` vazio) nunca é preenchida, porque o gatilho da 0013 recusa qualquer mudança nela. Ela segue conferida do jeito antigo: correta, só não acelera.
- AD-004 **aviso ao dono:** fora da VPS, o padrão de `AXON_MIGRATE_ON_OPEN` aplica migração ao abrir. Uma instalação local atualizada depois do merge aplica a 0015 sozinha. Na VPS o valor é `0`: nada migra sem comando.

**G-ops, fora do build, só o Sammy executa, cada linha com o "go" dele.** `<M>` = commit do merge; `<trava>` = caminho do `pesado-ok` da janela. Conferido nos scripts e documentos do repo em 718d087; os serviços ligados hoje na VPS não foram lidos.

```bash
U=$(systemctl list-units --type=service --state=active --plain --no-legend 'axon-mcp*' | awk '{print $1}'); echo "$U"
OLD=$(sudo git -C /opt/axon/src rev-parse HEAD); echo "$OLD"
sudo systemctl stop $U
sudo systemctl start axon-dump.service                                   # cópia antes, já sem gravações
sudo git -C /opt/axon/src fetch origin && sudo git -C /opt/axon/src checkout --detach <M>
sudo /opt/axon/src/deploy/vps/install-axon.sh --stage prepare --validity-labels off
sudo /opt/axon/src/deploy/vps/rehearse-migration.sh --lock <trava>       # REHEARSAL PASS 10/10
sudo -u axon-migrate /opt/axon/bin/axonctl db migrate                    # aplica a 0015
sudo -u axon-migrate /opt/axon/bin/axonctl db status                     # applied 15, pending 0
sudo systemctl start $U
```

Desfazer (a volta roda com o código novo, antes de trocar o código, porque o antigo não conhece a 0015):

```bash
sudo systemctl stop $U
sudo -u axon-migrate /opt/axon/bin/axonctl db way-back 0015 --database axon
sudo git -C /opt/axon/src checkout --detach "$OLD"
sudo /opt/axon/src/deploy/vps/install-axon.sh --stage prepare --validity-labels off
sudo -u axon-migrate /opt/axon/bin/axonctl db status                     # applied 14, pending 0
sudo systemctl start $U
```

**Heavy loads:** 1 load, rodada 3 vezes (S0, fim do S1 e S2) - Postgres 16 descartável + `benchmarks/remember`, RAM ceiling 1 GiB (em 24/12: Python 325 MB e Postgres cerca de 130 MB com 10.000 linhas), under `locks/pesado-ok`, one at a time, outside janelas-excluir.md; the builder runs them with no OK per load. As gravações antigas de uma rodada completa somam perto de 100 s (300 x 25 ms + 300 x 305 ms, calculado da curva de 24/12)
**If a measured gate fails:** a medição do fim do S1 acima de 2,0 só com o conserto D = entra o conserto I (critério 6), a única correção prevista. A medição final do critério 20 usa semente nova e roda uma vez; reprovou = parar e levar o número ao Axel, sem outro ajuste

## Gate

Command: `python -m benchmarks.remember --before <árvore em 718d087> --dsn postgresql://bench@127.0.0.1:55500/axonbench --out <json>` termina com código 0 e razão <= 2,0; e `pytest tests/benchmarks tests/fase4 tests/store tests/storage tests/partition tests/hooks -q -rs` verde no CI do PR draft (na VPS os testes de banco são pulados por falta de Docker). No G3 o Sammy lê o relatório e decide o merge.

## Criteria

### S0: medir a causa no código real, antes de consertar (P1)

Sai um número por parte da gravação e a escolha do conserto por uma regra escrita antes. `src/` não muda.

**Acceptance Criteria**

1. WHEN a Dani começa THEN SHALL criar worktree própria da master 718d087 e conferir `src/axon/store/memory.py` com sha256 `cefda43dd1b9405da876ad7d8df211342013a2e435300c2ff8f81064c0ad96d4` e `src/axon/store/pg_decision_repository.py` com `df5e6b025600aef8bb6b603896928413269be5029655f961414e0812db9fb664`; IF um diferir THEN SHALL parar e avisar o Axel
2. IF o endereço do banco não for `127.0.0.1` com porta de 55500 a 55599 THEN `benchmarks/remember` SHALL sair com código 2 antes de conectar; `pyproject.toml` SHALL ficar sem dependência nova
   - `127.0.0.1:5432` → código 2; `localhost:55500` → código 2; `127.0.0.1:55500` → roda
3. WHEN o banco é preparado THEN SHALL usar as migrações, os gatilhos e o papel de aplicação reais, com exatamente 1.000 ou 10.000 linhas de um só projeto e partição, textos de pseudo-palavras geradas por semente fixa, carregados por SQL; um teste SHALL provar que uma linha carregada e uma gravada pela ferramenta têm as mesmas colunas preenchidas e as mesmas chaves de `frontmatter`
4. WHEN o "antes" é medido THEN SHALL fazer 3 rodadas de 100 gravações pelo `axon_remember` real em cada tamanho, cada rodada partindo de exatamente N linhas, e gravar um JSON com commit, árvore limpa ou não, versões, máquina, data, semente, mediana, média, p95 e máximo
5. The `$E/explain-antes.txt` SHALL ter `EXPLAIN (ANALYZE, BUFFERS)` das duas consultas (a leitura total de `memory.py:147` e o `_next_id`) em 1.000 e 10.000 linhas, e o JSON SHALL separar cada gravação em L (ler e normalizar), M (maior número), R (trava, INSERT e commit) e `outros` (o que sobra do total)
6. WHEN o S0 fecha THEN `$E/escolha.md` SHALL aplicar esta regra sobre o crescimento (mediana em 10.000 menos mediana em 1.000), e o sha dele SHALL ir ao STATE.md antes do primeiro commit do S1:
   - L >= 80% do crescimento → entra o conserto D (door 1)
   - o conserto I (door 2) se decide no fim do S1, com uma medição pelo método do critério 20: razão acima de 2,0 só com o D → entra na mesma 0015, antes do commit do S1; até 2,0 → fica fora
   - L < 80%, ou R + `outros` > 20% do crescimento → SHALL parar e perguntar ao Axel, sem conserto
   - S0 fecha com `git diff master -- src` vazio

### S1: gravar sem reler tudo, com o mesmo comportamento (P1)

Escrito para o conserto D. O critério 17 só vale se o I entrar.

**Acceptance Criteria**

7. WHEN a 0015 é aplicada num banco com 10.000 linhas THEN SHALL acrescentar a coluna e o índice da door 1 em até 5 s, sem mudar quantidade de linhas, `id`, `body`, `frontmatter` ou origem de nenhuma (hash antes e depois igual) e deixando `fold_digest` vazio em todas
8. WHILE não há linha sem resumo no projeto e partição, WHEN `axon_remember` recebe um texto THEN a busca SHALL devolver do banco só linhas com o mesmo resumo: 0 para texto novo. Um teste no CI, sem relógio, com 2.000 linhas e `ANALYZE` feito depois do preenchimento, SHALL falhar se o EXPLAIN não usar `decisions_fold_digest_idx` ou descartar mais de 10 linhas por filtro
9. IF o mesmo texto depois do `fold` já existe no projeto e partição THEN SHALL não gravar e responder `already remembered <id>` com o primeiro id na ordem atual (`ORDER BY id`)
   - "Café às 9" e "CAFE AS 9" → a mesma; dois textos iguais nos primeiros 250 caracteres → a mesma; dois textos só com acentos soltos → a mesma
   - outro projeto ou outra partição → grava; texto vazio → `empty_text`, como hoje
   - linha com resumo igual e texto diferente (plantada no teste) → grava, porque a igualdade é confirmada no texto
10. WHEN uma memória é gravada THEN o id SHALL ser o maior número existente + 1, no formato `dec-{n:03d}`
    - maior `dec-012` → `dec-013`; apagada a `dec-013` → a próxima volta a ser `dec-013`; gravação desfeita no meio → nenhum número gasto
11. The resumo SHALL ser escrito pelos 4 pontos que gravam em `decisions` e atualizado quando `save_decision` troca o texto; no import, SHALL ser o do `body` inteiro, não o do resumo cortado; um teste SHALL falhar se um INSERT em `decisions` ou um UPDATE de `body` em `src/` não tratar `fold_digest`
12. WHILE há linhas sem resumo no projeto e partição THEN cada gravação SHALL compará-las do jeito antigo e preencher até 1.000 das que têm origem, na mesma transação, com `fold_digest IS NULL` no `WHERE` do UPDATE (F-06)
    - 10.000 linhas antigas → 0 sem resumo depois de 10 gravações, todas com o valor certo; texto igual a uma antiga → `already remembered`, já na primeira
    - linha sem origem (`origin_agent` vazio) → continua sem resumo, a gravação não falha e a repetição dela ainda é achada
    - `save_decision` ao mesmo tempo → vale o resumo do texto novo
13. WHEN o teste diferencial roda a mesma sequência no código antigo (cópia congelada de `_remember_on` e `_next_id` nos testes) e no novo, em bancos iguais com o esquema real e o papel de aplicação, THEN resposta, id e linhas finais (menos data, sessão e `fold_digest`) SHALL ser iguais em todas as operações
    - pelo menos 500 operações por semente, 3 sementes: gravar, repetir com caixa e acento trocados, texto acima de 250, importar texto longo, `add_decision`, `save_decision`, apagar a de maior número, 2 projetos, 2 partições
    - o banco inicial inclui repetidas já gravadas, `body` nulo, linhas sem resumo e linhas antigas adotadas
14. WHEN 4 conexões gravam ao mesmo tempo THEN 20 textos diferentes SHALL dar 20 ids distintos e seguidos, e o mesmo texto enviado 4 vezes SHALL dar 1 gravação e 3 `already remembered` com o mesmo id
15. WHEN `axon db way-back 0015 --database <banco>` roda THEN SHALL remover, numa transação, o índice, a coluna e a linha `0015_fold_digest` de `schema_version`, com as demais colunas de `decisions` idênticas; aplicar de novo SHALL funcionar e voltar ao critério 12
    - rodar duas vezes → `way-back 0015: not applied, nothing to do`; `way-back 0014` ou `0013` com a 0015 aplicada → código 5, nada muda; banco diferente do DSN → código 3
16. WHEN o S1 fecha THEN o mesmo ramo SHALL ter atualizado `store/wayback.py`, `cli/db.py` (ajuda), `deploy/vps/rehearse-migration.sh` (volta da 0015 antes da 0014 nos passos 4 e 8, ainda `REHEARSAL PASS 10/10`), `deploy/vps/ci/vps-kit.sh:69` e `:94` (14 → 15), `docs/DEPLOY-VPS.md`, `docs/storage.md`, `docs/PROJECT_OVERVIEW.md:67` e o ADR de AD-002; o job `vps-kit` SHALL ficar verde
17. IF o conserto I entrou THEN o `_next_id` SHALL usar o índice da door 2 (EXPLAIN com `decisions_dec_number_idx`), e um id não numérico como `dec-rehearsal` SHALL continuar podendo ser gravado; a única diferença aceita é que esse id deixa de fazer a próxima gravação falhar. IF não entrou THEN `_next_id` SHALL ficar sem mudança
18. The testes atuais SHALL passar sem edição, menos `tests/fase4/test_s2_way_back.py`, `tests/fase4/test_s2_way_back_pg.py` e `tests/fase4/test_s6_kit.py`, só na ordem das voltas e na contagem de migrações; IF outro teste quebrar THEN SHALL parar e perguntar ao Axel

### S2: provar o ganho e que nada mais mudou (P1)

Um relatório com antes e depois e um PR draft.

**Acceptance Criteria**

19. The `git diff master -- src` SHALL não tocar `rank`, `words`, `SUMMARY_MAX_LEN` nem o texto das respostas do `axon_remember`
20. WHEN antes (718d087) e depois (cabeça do ramo) são medidos na mesma sessão, em rodadas alternadas, cada árvore no seu banco, com o método do critério 4, semente nova e todas as linhas já com resumo, THEN SHALL valer:
    - mediana nova em 10.000 <= 2,0 x mediana nova em 1.000
    - mediana nova em 1.000 <= mediana antiga em 1.000
    - a razão pela média também é relatada; IF ela passar de 2,0 THEN o relatório SHALL dizer isso na primeira linha
21. The relatório SHALL trazer também, com 10.000 linhas: o tempo de cada uma das gravações que preenchem linhas antigas, que SHALL ficar <= 2,0 x a mediana antiga em 10.000, e a mediana das 100 gravações seguintes, sem `ANALYZE` manual
22. WHEN a régua `benchmarks/recall` de 187de5b roda numa cópia descartável da cabeça do ramo, com os dados de `Shared/axon-baseline/` e `Shared/evidence/axon/dados-lme-s/`, THEN o sha256 do bloco `results` (JSON com chaves ordenadas, sem espaços, UTF-8) SHALL ser `71ed280b12f62eec17e6ec881b3fd4dc7d385268b7f277ed32bb654eba1f9e98` com `PYTHONHASHSEED` 0 e 1; IF diferir THEN SHALL parar (Q1)
23. The `$E/relatorio.md` SHALL ter a tabela antes e depois (1.000 e 10.000, com máquina, versões, data e semente), a parte de cada causa, o conserto escolhido e "o que não prova", com pelo menos: dado inventado, um projeto só no banco, máquina de 2 vCPU, produção não medida, a régua não exercita a gravação (F-10)
24. WHEN S0 a S2 fecham THEN a Dani SHALL ter um commit por slice e abrir um PR draft pelo App do OpenBot, com CI verde, a cópia deste plano em `.specs/features/axon-gravacao-lenta/plan.md`, 0 frases do sintético v1 ou v2 e 0 gabarito no diff e no texto do PR; nenhum comando do bloco G-ops SHALL ter sido executado; o PR SHALL ficar aberto para o Sammy

## Done (G3)

- Causa medida (5, 6), mesma resposta e mesmos ids (13), volta testada (15), razão <= 2,0 (20), régua igual (22), relatório (23), PR draft com CI verde (24), revisão da Rita fechada com uma correção.

## Out of scope

| Excluded | Why |
| --- | --- |
| Aplicar a 0015 em produção, reiniciar `axon-mcp*`, deploy | G-ops separado, G1 item 4 |
| Ordem do recall, corte de 250, vetor | G1 item 5 |
| Acelerar a leitura do `axon_recall`, que também lê tudo (`store/memory.py:118`) | não foi pedido; muda outra rota |
| Juntar ou apagar repetidas que já existem | mudaria dado gravado |
| Preencher linhas antigas sem origem | o gatilho da 0013 não deixa, e mexer nele é outra decisão |

## Assumptions

| Assumption | Chosen default | Rationale | Confirmed? |
| --- | --- | --- | --- |
| Que número vale para a meta de 2 vezes | mediana de 300 gravações; a média também sai no relatório | o G1 cita médias de 100 (25 e 305 ms); a mediana não muda por uma pausa isolada do banco | n |
| Linhas antigas | as primeiras gravações depois da migração ainda são lentas: até 10 com 10.000 linhas, 1 com até 1.000 | evita script à parte e parada longa; no spike, preencher 1.000 custou 31 a 79 ms | n |
| Python com outra tabela Unicode | o resumo gravado por uma versão pode diferir em caractere raro; o efeito é guardar uma repetida, nunca perder | conserto: esvaziar a coluna, que se preenche de novo | n |
| Plano ruim logo após o preenchimento, com estatística velha | aceito até o `ANALYZE` automático: até 4,6 ms por busca no spike com 10.000 linhas | medido no critério 21 | n |

**Open questions:**
- Q1 (não bloqueia o S0 nem o S1): o G1 pede `results_sha256` igual, mas esse número inclui o commit e o sha de `memory.py` (F-09), então muda em qualquer commit, mesmo com resultado idêntico. Posso comparar o sha do bloco `results`, que é o resultado em si? Recomendo sim (critério 22). Se não, o item 2 do G1 não tem como ser cumprido por nenhum conserto.

## Answers

- Sammy, literal, por voz, decisions.md (24/12/2026): "continuar a evolução do Axon" - criteria 20, 23 (origem da cadeia; os itens abaixo são recomendação do Axel por delegação, não fala do Sammy)
- Axel, G1 item 1: "Escopo: só a velocidade de `axon_remember` (store/memory.py:146-149 e `_next_id`). Mesmo comportamento: dedupe exato após `fold`, ids dec-N, corte de 250 intacto. Recomendo." - criteria 8, 9, 10, 13, 19
- Axel, G1 item 2: "Meta: gravação com 10k memórias <= 2x a de 1k (hoje 305 ms vs 25 ms) e resultados da régua (benchmarks/recall) com results_sha256 iguais. Recomendo." - criteria 20, 22 / Q1
- Axel, G1 item 3: "Medir com EXPLAIN no Postgres de teste antes de escolher o conserto (a causa do MAX/SUBSTRING não foi conferida)." - criteria 4, 5, 6
- Axel, G1 item 4: "Mudança de esquema (índice/coluna) só com migração reversível; aplicar em produção é G-ops separado, go do Sammy." - criteria 7, 15 / Landing
- Axel, G1 item 5: "Fora do escopo: ranking, corte de 250, vetor, produção. US$ 0, sem deploy, PR draft; Rita 1 revisão; merge só do Sammy." - criteria 19, 24 / Out of scope
- Axel, pedido do plano (24/12/2026): "você decide se a base do ramo depende dele" (#262) - AD-001; "Dado real nunca; só sintético." - criteria 2, 3

## Sources

- `Shared/evidence/axon/recall-melhoria/achado-gravacao-lenta.md`: curva de 24/12/2026 (17,9 ms com 500; 25,0 com 1.000; 71,5 com 2.000; 147,7 com 5.000; 305,5 com 10.000).
- `Shared/evidence/axon/benchmark-recall-harness/setup.sh` e `run.sh`: como subir o Postgres de teste local, sem sudo nem Docker. Carregar 10.000 memórias pela ferramenta levou 1.556 s; por isso o critério 3 carrega por SQL.
- `$E/spike-pietro/`: scripts e saídas da minha medição prévia. Outra janela pesada estava registrada como aberta na mesma VPS; é indício para o plano, não substitui o S0.
- AXON 718d087: `store/memory.py:129-164` (gravação), `:190-231` (import); `store/pg_decision_repository.py:63-68` (`_next_id`), `:106-129`, `:291-316`; `validity/facts.py:99-102` (`fold`); `core/decision.py:27` (250); `store/wayback.py`; `migrations/pg/0013_partition_provenance.sql` (gatilho).
