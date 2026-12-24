# axon recall melhoria: o `axon_recall` acha mais memórias certas entre as 5 primeiras, medido por uma régua fixa, a US$ 0?

**Track:** F
**Settled mid-build:** none
**Break the plan:** not owed - trilha F (a rodada Vera + especialista é só da trilha C)

Cadeia 20261224-axon-recall-melhoria (dono Axel). Planejador: Pietro. **Builder: Dani.** Revisão: Rita, uma vez + uma correção. O G2 é do Sammy, com a palavra literal dele, e o merge também. Repo `sammyjdev/axon` (público), base master 718d087, ramo `dev/axon-recall-melhoria`.
`Tests: atdd` (o contrato atual do recall está escrito: critério 16 do plano `axon-fase4`).
`$E` = `Shared/evidence/axon/recall-melhoria/` (nova). `$B` = `Shared/axon-baseline/`. Parada: gasto, dado real, produção ou dúvida de escopo = parar e perguntar ao Axel.

## Problem

O `axon_recall` ordena as memórias só pela quantidade de palavras em comum com a pergunta. Palavra comum vale o mesmo que palavra rara, e empate vai para a mais nova. Medido em 24/12/2026 com dados inventados: a memória certa fica entre as 5 primeiras em 24 de 40 perguntas com 1.000 memórias e em 21 de 40 com 10.000; é a primeira em 10 e em 6. Nas 55 perguntas sem resposta ele nunca se cala (0 de 55). Dos 19 erros em 10.000, 8 são empate decidido pela data, 6 são um distrator com mais palavras e 5 não têm palavra em comum: o teto deste método é 35 de 40. Quem paga é o agente que recebe memória errada; a fonte não dá esse custo.

Quando isto sair: existe um comando que dá o mesmo número toda vez, e o `axon_recall` do ramo ordena melhor com prova de antes e depois. Se nada melhorar, sai a régua e o relatório dizendo isso.

## Must never

| Must never | Mechanism | Criterion |
| --- | --- | --- |
| Tocar produção (`axon-mcp*`, banco em uso) ou mandar memória real a algum lugar | a régua não abre banco nem rede e só lê arquivos com sha conhecido | 2, 8 |
| Mudar o que o `axon_remember` grava | o diff de produto fica em `rank` e no que ele usa; conferência no diff | 25 |
| Gastar, usar LLM, modelo, vetor local ou Hindsight | nenhuma dependência nova; teste de imports; `env -i` | 8 |
| Pôr <conjunto CC BY-NC>, dataset baixado ou o gabarito do sintético no repo público, no PR ou em site | conferência do diff e do texto do PR | 9, 27 |
| Ajustar regra depois de ver o resultado final, ou forçar a meta | `regras.json` com sha antes da régua; cada degrau roda uma vez | 13, 22 |
| Agente mesclar, aprovar ou fazer deploy | PR draft; merge só do Sammy; deploy é outro go (G-ops) | 27 |

## External behavior

| Behavior relied on | Verified by | Evidence |
| --- | --- | --- |
| F-01 master = 718d087 (17/12/2026, #261); único PR aberto é o #259 (draft), que na lista de arquivos lida não toca `store/memory.py` | production | leitura no GitHub em 24/12/2026; do #259 li só a 1.ª página de arquivos |
| F-02 LongMemEval-S limpo: MIT, 277.383.467 bytes, sha256 `d6f21ea9d60a0d56f34a05b609c79c88a451d2ae03597821ea3d5a9678c3a442`. **Não está mais no disco** (apagado na limpeza da cadeia anterior) | doc | API do Hugging Face, `xiaowu0162/longmemeval-cleaned`, revisão `98d7416c24c778c2fee6e6f3006e7a073259d48f`, 24/12/2026 |
| F-03 `rank` chamado sem banco dá o mesmo top 5 da ferramenta real em 107 de 107 perguntas | test | `comparativo-testes-harness/selftest.py`, 24/12/2026 |
| F-04 LongMemEval-S inteiro (500 perguntas) no `rank`: 10 s e pico de 76,6 MB, VPS 2 vCPU | test | `comparativo-testes-harness/raw-pub/axon-lme/vigia.json`, 24/12/2026 |
| F-05 A ordem nova mantém 7 casos dos testes atuais; o limiar sozinho quebra 1 (`tests/uso/test_s1_owner_and_scope.py:378`, base de 1 memória) já em t = 0,2, e deixa de quebrar com mínimo de 100 memórias | sandbox | reimplementação minha, sem rodar código do repo, 24/12/2026 |

## Shape

Reusa o `rank` real, a ordem de gravação, o Wilson e os leitores do harness de 24/12, em vez de criar outra métrica. As regras que mudam resultado ficam em `rank`, função pura que os testes de `tests/fase4` e `tests/uso` já alcançam.

1. `$B` e o arquivo do LongMemEval-S -> `benchmarks/recall` (new) confere os shas do manifesto e monta memórias e perguntas (critérios 2 a 4)
2. `rank` em `store/memory.py` (exists) ordena como hoje: é a base (critério 6)
3. `candidates.py` (new) ordena com texto inteiro (S1) e com os ajustes A1 a A4 (S2) (critérios 10, 14 a 17)
4. `benchmarks/recall` compara tudo e grava o JSON (critérios 4, 5, 18 a 20)
5. só o que entrou passa para `rank` (exists), que o `axon_recall` (exists) já chama (critérios 21, 23)
6. out: JSONs, achado da gravação lenta e relatório em `$E` (new); PR draft (critérios 24 a 27)

```mermaid
flowchart LR
    D["1. $B + LongMemEval-S (sha conferido)"] --> H["1 e 4. benchmarks/recall (new)"]
    H --> R["2. rank, store/memory.py (exists)"]
    H --> C["3. candidates.py (new)"]
    R --> H
    C --> H
    C -->|"5. só o que entrou"| R
    R --> T["5. axon_recall (exists)"]
    H --> E["6. out: $E (new) e PR draft"]
```

**Changes underneath**

| Front | What changes |
| --- | --- |
| domain | "melhor memória" era mais palavras em comum; passa a ser mais peso de palavras raras em comum. Quem decide por isso hoje: só `rank` |
| stored data | nada: nenhuma linha gravada muda, nenhuma migração |
| readers | `axon_recall` (`mcp/memory_tools.py:138`) recebe a nova ordem; com A4, também a lista vazia, que já responde `no memories matching` |
| shared code | `rank` - callers (`grep -rn "rank("`): `mcp/memory_tools.py:138`, `tests/fase4/test_s4_http_memory.py`, `tests/fase4/test_s4_memory_pg.py`. `words` não muda (também usado em `tests/r10/test_seed.py`) |

Data: none - nenhum dado guardado é escrito.
States: none - nada muda de estado.

## Surface

None - nothing consumed outside (nome, argumentos e formato da linha do `axon_recall` ficam iguais)

## Landing

None - nada é de mão única: reverter o commit volta à ordem antiga, sem dado a desfazer. Decisões registradas:
- AD-001 a ordem do critério 16 do plano `axon-fase4` ("more distinct query words first, then newer, then id") é substituída pela que vencer no S2. Se algo entrar, a Dani escreve o ADR no próximo número livre (`dec-140` em 24/12) e o lista em `docs/ADR.md`. Continua léxico e sem vetor, como o `dec-139` manda.
- AD-002 a régua mora em `benchmarks/recall/`: código, manifesto de shas, README e uma amostra inventada pequena. Dado grande fica fora do repo. Recusado: régua só em `Shared`, porque o próximo PR não teria como repetir o número.
- AD-003 a data continua desempatando. A raridade gera menos empates exatos, então A3 mede uma faixa de quase empate em vez de supor que o ponto forte se mantém.
- AD-004 raridade (IDF) calculada na hora, sobre as memórias que o recall já leu; nada é gravado. Recusado: guardar índice, porque muda o que se grava.

**Heavy loads:** none - a carga maior é o LongMemEval-S (10 s, 76,6 MB, F-04); sem Postgres e sem modelo. A suíte inteira com banco roda no CI do PR draft
**If a measured gate fails:** régua que não repete 24/12 (critério 6) = parar e avisar o Axel. Ajuste reprovado (critérios 18 e 19) = fica fora, sem segunda tentativa nem número novo de `b`, faixa ou `t`. Meta não atingida (critério 22) = reportar o número ruim; não bloqueia o PR

## Gate

Command: `python -m benchmarks.recall --data <$B> --lme <arquivo> --out <json>` duas vezes, com o mesmo `results_sha256`; e `pytest tests/benchmarks tests/fase4 tests/uso tests/r10 -q -rs` verde. No G3 o Sammy lê o relatório e decide o merge.

## Criteria

### S0: a régua fixa repete os números de 24/12 (P1)

Um comando, mesmo resultado, sem banco e sem rede.

**Acceptance Criteria**

1. WHEN a Dani começa THEN SHALL criar worktree própria a partir da master e conferir que `src/axon/store/memory.py` tem sha256 `cefda43dd1b9405da876ad7d8df211342013a2e435300c2ff8f81064c0ad96d4`; IF diferir THEN SHALL parar e avisar o Axel
2. The `manifest.json` da régua SHALL ter nome, bytes, sha256, origem, revisão e licença dos 7 arquivos: `v1/corpus`, `v1/dev`, `v1/final`, `v2/distractors`, `v2/questions-dev`, `v2/questions-final` e LongMemEval-S; IF um faltar ou o sha diferir THEN o comando SHALL sair com código 2, dizer qual, e não medir nada
3. WHEN o LongMemEval-S é baixado THEN SHALL ser por um único `curl`, escrito no README da régua com a revisão de F-02, para `Shared/evidence/axon/dados-lme-s/`; é a única fase com rede, sem nenhuma medição junto; IF o sha não for o de F-02 THEN SHALL apagar o arquivo e parar
4. WHEN o comando do Gate roda THEN SHALL gravar um JSON com commit, se a árvore está limpa, sha de `memory.py`, shas dos dados, data, Python, máquina, parâmetros, contagens com Wilson 95% e, por pergunta, só ids e posições; `--set sintetico|lme|todos` (padrão `todos`) escolhe a parte; código 0 se terminou
   - parado no meio → nenhum JSON no destino (grava em temporário e renomeia); duas cópias ao mesmo tempo → cada uma no seu `--out`
5. WHEN o comando roda duas vezes no mesmo commit, com `PYTHONHASHSEED` 0 e 1, THEN o `results_sha256` (tudo menos data, máquina e tempos) SHALL ser igual
6. WHEN roda no commit do S0 THEN a base SHALL dar exatamente:
   - sintético 1k: hit@5 24/40, hit@1 10/40, silêncio 0/55, novo acima do velho 6/12, velho no top 5 1/12
   - sintético 10k: hit@5 21/40, hit@1 6/40, silêncio 0/55, novo acima do velho 5/12, velho no top 5 1/12
   - LongMemEval-S, texto cortado em 250, k = 5: algum turno 304/470, todos os turnos 176/470, alguma sessão 397/470, silêncio nas `_abs` 0/30
   - o mesmo top 5 dos brutos de 24/12 em 107 de 107 perguntas em cada escala e em 470 de 470 no LongMemEval-S; IF um diferir THEN SHALL parar antes do S1
   - a ordem antiga fica copiada em `candidates.py`, com teste de que é igual ao `rank` do S0, para servir de base depois que o produto mudar
7. The Wilson 95% SHALL ter teste com valores conferidos à mão: 24/40 → 45% a 74%; 21/40 → 37% a 67%
8. WHILE mede, a régua SHALL rodar sob `unshare -rn` e `env -i`; um teste SHALL falhar se um arquivo de `benchmarks/recall/` importar `socket`, `http`, `urllib`, `requests`, `httpx`, `asyncpg`, `psycopg` ou SDK de modelo; `pyproject.toml` SHALL ficar sem dependência nova
9. The diff do repo SHALL ter da régua só código, manifesto, README, testes e uma amostra inventada de até 20 memórias; SHALL ter 0 textos ou perguntas do sintético e do LongMemEval-S (comparação automática com os arquivos) e 0 ocorrências de "<conjunto CC BY-NC>"

### S1: quanto se ganha pontuando com o texto inteiro (P1)

Só medida. O produto não muda.

**Acceptance Criteria**

10. WHEN o candidato `texto-inteiro` roda THEN SHALL pontuar com o texto completo e devolver o texto cortado em 250, como hoje; o JSON SHALL dar algum turno, todos os turnos e alguma sessão em 470, com Wilson, ao lado de 304, 176 e 397, e quantas perguntas ganhou e perdeu
11. The sintético SHALL dar resultado idêntico ao da base com `texto-inteiro` (nenhuma das 10.000 memórias passa de 250 caracteres; a maior tem 228): é o controle; IF diferir THEN o S1 tem defeito e SHALL ser corrigido antes de seguir
12. WHEN o S1 termina THEN `git diff master -- src` SHALL estar vazio, e o relatório SHALL dizer que esse ganho não chega ao usuário hoje: o `axon_remember` só guarda 250 caracteres, e mudar isso é outro plano com go

### S2: ordem dos resultados, um ajuste por vez (P1)

Escada: base → A1 → A2 → A3 → A4. Cada degrau é comparado com o último que entrou.

**Acceptance Criteria**

13. WHEN `b`, a faixa e `t` são escolhidos THEN SHALL ser só com as perguntas de desenvolvimento (`v1/dev` 24 + `v2/questions-dev` 20 = 20 com resposta e 24 sem), em 10k; `regras.json` com as escolhas e o sha SHALL ir para o STATE.md antes de a régua rodar com qualquer ajuste; IF mudar depois THEN os números já medidos SHALL virar NÃO VALE
    - a faixa do A3 e o `t` do A4 são escolhidos para cada degrau anterior possível (base, A1, A2, A3), porque só a régua diz qual entrou
    - empate na escolha → o menor valor; as perguntas `v1/final` e `v2/questions-final` nunca entram na escolha
14. The A1 SHALL pontuar pela soma, nas palavras distintas em comum, de `ln(1 + (N - n + 0,5) / (n + 0,5))` (N = memórias lidas; n = memórias com a palavra), somada com `math.fsum`; empate → mais nova, depois id
    - "deploy sexta noite": a memória com `noite`, a palavra rara, vem antes da que só tem `deploy`
15. The A2 SHALL ser o A1 com o desconto por tamanho do BM25 (presença da palavra, k1 = 1,2), `b` escolhido entre 0,25, 0,5 e 0,75 pelo maior hit@5, depois hit@1
16. The A3 SHALL tratar como empate notas na mesma faixa (`piso(nota / (faixa x maior nota))`), com a mais nova primeiro; faixa entre 0, 5% e 10%, escolhida pelo maior "novo acima do velho" nos 6 pares de desenvolvimento, sem baixar hit@5 nem hit@1 de desenvolvimento; IF 0 vencer THEN o A3 SHALL ficar fora
17. The A4 SHALL devolver lista vazia quando a memória que mais cobre a pergunta tem menos que `t` do peso (o do A1) de todas as palavras dela, só com 100 memórias ou mais; `t` entre 0,2, 0,3, 0,4 e 0,5, o que mais se cala sem perder mais de 1 das 20 com resposta; IF nenhum calar pelo menos 6 das 24 sem resposta THEN o A4 SHALL ficar fora sem ir à régua
    - 99 memórias → nunca se cala por limiar; nenhuma palavra em comum → `no memories matching`, como hoje
18. WHEN A1, A2 ou A3 roda na régua (uma vez cada) THEN SHALL entrar só se tudo valer:
    - hit@5 e hit@1 em 10k não menores que no degrau anterior, e hit@5 em 1k >= 24/40
    - novo acima do velho >= 5/12 em 10k e >= 6/12 em 1k; algum turno do LongMemEval-S (texto em 250) >= 304/470
    - pelo menos um sobe sobre o degrau anterior: hit@5 10k, hit@1 10k, pares 10k ou algum turno do LongMemEval-S
    - tempo dentro do critério 20
19. WHEN o A4 roda na régua (uma vez) THEN SHALL entrar só se calar >= 14 das 55 sem resposta em 10k, perder no máximo 1 acerto em hit@5 de 40 e 5 de 470 no LongMemEval-S contra o degrau anterior, não levar hit@5 10k de 28 ou mais para menos de 28, e cumprir os pisos de pares, de LongMemEval-S e de tempo do critério 18
20. WHEN o tempo é medido THEN SHALL alternar a ordem antiga e a nova no mesmo processo, 107 perguntas x 5 voltas em 10k, sem banco; o p50 novo SHALL ser <= 2,0 x o antigo; o p95 é reportado. A parte do banco é o mesmo código, então o tempo total não passa de 2x
21. WHEN um ajuste entra THEN `rank(memories, query, limit)` e `words(text)` SHALL manter a assinatura, e o `rank` do produto SHALL dar a mesma lista do candidato vencedor em todas as perguntas da régua e de desenvolvimento; todos os testes atuais SHALL passar sem editar nenhum; testes novos SHALL cobrir cada regra que entrou, a data no empate e a mesma saída com as memórias em outra ordem
22. The relatório SHALL comparar o resultado com a meta proposta (não promessa): hit@5 10k >= 28/40, hit@1 10k >= 12/40, pares >= 5/12, tempo <= 2x; IF faltar THEN SHALL escrever "meta não atingida" com o número na primeira linha, sem rodada nova
23. WHEN um ajuste entra THEN o mesmo commit SHALL atualizar a ordem em `docs/USAGE_GUIDE.md:181`, nos textos de `store/memory.py:6` e `:297`, em `mcp/memory_tools.py:3` e `:124`, e incluir o ADR de AD-001; IF nenhum entrar THEN `src/` SHALL ficar igual à master e o PR leva só a régua

### S3: por que a gravação fica lenta, só leitura, e entrega (P2)

Um achado escrito, um relatório e um PR draft. Nada consertado.

**Acceptance Criteria**

24. The `$E/achado-gravacao-lenta.md` SHALL trazer a curva de 24/12 (média das últimas 100 gravações: 71,5 ms com 2.000 memórias, 147,7 com 5.000, 305,5 com 10.000), as causas com linha de código e o tempo medido em memória, sem banco, de ler JSON e normalizar 1.000, 5.000 e 10.000 textos; SHALL dizer que parte dos 305,5 ms fica sem explicação sem Postgres
    - causas a conferir: `_remember_on` lê e normaliza todas as memórias do projeto a cada gravação (`store/memory.py:147-148`); `_next_id` procura o maior id em `decisions` (`store/pg_decision_repository.py:63`)
25. The diff SHALL não tocar `remember`, `_remember_on`, `_import_on`, `_next_id` nem `SUMMARY_MAX_LEN`; ideia de conserto fica só no achado, para outro plano
26. The `$E/relatorio.md` SHALL ter uma tabela antes e depois por degrau (1k, 10k e LongMemEval-S, com Wilson), as perguntas ganhas e perdidas, S1 + S2 juntos como informação, e "o que prova e o que não prova" com pelo menos: 40 perguntas dão intervalos que se cruzam; 5 memórias do `v1/dev` são alvo também na régua e 6 dos 12 pares usam perguntas de desenvolvimento; a régua escolheu os degraus, então o número final é um pouco otimista; dado inventado não é uso real; não é a nota oficial do LongMemEval
27. WHEN S0 a S3 fecham THEN a Dani SHALL ter um commit por slice e abrir um PR draft pelo App do OpenBot, com CI verde, relatório resumido no corpo, 0 ocorrências de "<conjunto CC BY-NC>" e nenhum texto dos datasets; o PR SHALL ficar aberto para o Sammy ("Squash and merge")

## Done (G3)

- Régua repetida (5, 6), relatório com antes e depois (22, 26), achado da gravação (24), PR draft com CI verde (27), revisão da Rita fechada com uma correção.

## Out of scope

| Excluded | Why |
| --- | --- |
| Ligar em produção, reiniciar `axon-mcp*` | outro go (G-ops), G1 item 8 |
| Guardar mais de 250 caracteres no `axon_remember` | muda o que se grava; G1 itens 3 e 6 |
| Consertar a gravação lenta | G1 item 6: só registrar |
| Vetor local, Hindsight, modelo, sinônimos | G1 item 5; os 5 erros sem palavra em comum continuam |
| <conjunto CC BY-NC> | licença CC BY-NC 4.0; o que existe fica em `Shared/evidence/axon/` e não é rodado de novo |
| Busca de lições (`store/lessons.py`) e `recall_context` | usam outra ordem; nada aqui os chama |

## Assumptions

| Assumption | Chosen default | Rationale | Confirmed? |
| --- | --- | --- | --- |
| Onde fica o dado sintético | fora do repo, lido de `$B`; no repo só código, shas e amostra inventada | o repo é público: publicar as 40 perguntas com gabarito queima a régua; o arquivo de 10k tem 4,6 MB | sim (Axel, por delegação) |
| Quanto acerto se aceita perder para o recall poder se calar | até 1 de 40 e 5 de 470; nunca se cala com menos de 100 memórias | mesma barra da Fase 2 (6 de 24, perdendo até 1 de 20); o mínimo de 100 vem de F-05 | n |

**Open questions:**
- Q1 (`answered`, Axel por delegação: SIM, fora do repo): o dado sintético fica fora do repo público? Recomendo sim. Se não, o S0 inclui os arquivos no PR e o critério 9 muda.
- Q2 (`answered`, Axel por delegação: SIM): o recall pode se calar perdendo até 1 acerto em 40, e só com 100 memórias ou mais? Recomendo sim. Se não, o A4 sai do plano e os critérios 17 e 19 caem.

## Answers

- Sammy, literal, decisions.md linha 2: "Sim" (24/12/2026, via Parker), a "Melhorar o AXON com base nisso? Adotar LongMemEval-S (recall de evidência, k=5) + o sintético de 24/12 como régua fixa, medir o rank sem o corte de 250 e depois melhorar a ordem dos resultados, tudo a US$ 0." - criteria 4, 6, 8, 10, 14 a 19
- Axel por delegação, não é fala do Sammy, G1 item 1: "Pietro planeja, Dani constrói (código do AXON), Rita revisa uma vez." - criterion 27
- Axel, idem, item 2: "Baseline = master 718d087. Um comando, mesmo resultado, grava JSON com versão do código, dados, data." e "<conjunto CC BY-NC> só interno e fora de qualquer PR/site (CC BY-NC)." - criteria 1, 4, 5, 6, 9, 27
- Axel, idem, item 3: "texto inteiro só na pontuação, sem mudar o que a produção guarda; saída continua do jeito atual" - criteria 10, 11, 12
- Axel, idem, item 4: "Cada ajuste medido sozinho; só entra o que melhora sem piorar pares velho/novo nem o tempo." e "bônus de empate por data mantido" - criteria 14 a 20
- Axel, idem, item 5: "Fora deste passo: vetor local, Hindsight, qualquer modelo, qualquer serviço externo. US$ 0, sem rede externa nas medições." - criterion 8 / Out of scope
- Axel, idem, item 6: "Gravação lenta no 10k: investigar só leitura e registrar como achado (não consertar neste passo)." - criteria 24, 25
- Axel, idem, item 7: "Meta de aceite proposta (não promessa): hit@5 sintético em 10k >= 28/40 e hit@1 >= 12/40 sem perder pares velho/novo (>= 5/12) e sem piorar o tempo de busca em mais de 2x." - criteria 20, 21, 22, 26
- Axel, idem, item 8: "Sem deploy: ligar em produção é outro go (G-ops)." - criterion 27 / Out of scope

## Sources

- `Shared/evidence/axon/benchmark-recall-harness/` (brutos de 24/12/2026: `results-1k.json` b3d9d7c4...5da9, `results-10k.json` b6d6f055...d0b3, `run.log` com a curva de gravação) e `comparativo-testes-harness/` (`evid-axon-lme-full.json` 481c8069...168d). Dados inventados e dataset público, VPS de 2 vCPU.
- `Shared/evidence/axon/comparativo-testes-20261224.md`: das 166 falhas no LongMemEval-S, 72 vêm do corte de 250, 44 de empate por data, 42 de distrator e 7 de nenhuma palavra em comum. Rodar o `rank` com o turno inteiro ficou como lacuna lá; o S1 a fecha.
- AXON 718d087: `store/memory.py:48` (`words`), `:118` (`all_of`), `:128-165` (gravação), `:296` (`rank`); `core/decision.py:27` (250); `recall/abstention.py` e `docs/RELIABILITY.md:17` (limiar da Fase 2: calou 3 de 24 e não passou).

## G2

**Approved** por delegação (recomendação do Axel), 24/12/2026. Revisado contra o G1 (itens 1 a 8): escopo, limites US$ 0 e sem produção, meta como proposta e não promessa, PR draft sem merge. Q1 = sim (dado sintético e gabarito fora do repo público). Q2 = sim (até 1 de 40 e 5 de 470; só com 100 memórias ou mais). Merge e deploy continuam do Sammy.
