# axon memória longa e sem senha: uma memória de até 2.000 caracteres entra inteira, é achada pela parte do meio, e nenhuma senha conhecida é gravada?

**Track:** F
**Settled mid-build:** nada ainda
**Review:** ainda não enviada - uma da Rita, depois da S3
**Fix pass:** ainda não feita - uma, da Dani, depois da revisão
**Break the plan:** not owed - trilha F (a rodada Vera + especialista é só da trilha C)

Cadeia 20261228-axon-analise (dono Axel). Planejador: Pietro, 28/12/2026. Nada construído, enviado ou gasto. Repo `sammyjdev/axon` (público), base master 34626ea, ramo `dev/axon-memoria-2000`.
**Builder: Dani** - muda o que é gravado e a ordem da busca. Revisão: Rita, uma vez + uma correção. Merge só do Sammy.
`Tests: atdd` - o contrato da memória está em `.specs/features/axon-fase4/plan.md` e as regras novas vêm do G1; cada regra ganha o teste antes do código. Um teste por comportamento, e cada barreira nos dois lados: recusa o proibido e deixa passar o permitido.
`$E` = `Shared/evidence/axon/memoria-2000/`. Parada: gasto, dado real, produção, perda de dado ou dúvida de escopo = parar e perguntar ao Axel.

Por que cabe na trilha F: o build não toca produção, não há migração, nenhuma memória existente é lida para ser alterada e a volta é só trocar o código. Se a S1 ou a S2 mostrar outra coisa, é parada, não troca de trilha por conta própria.

## Perguntas do G2

Resposta em uma linha, por exemplo: `Aprovar, 1 sim, 2 sim`. Com um "não", reviso este mesmo plano antes do build.

**Approved** (Sammy, 2026-12-29, via Parker, literal: "Aprovar, sim e sim."): pergunta 1 = sim (recusar a memória inteira com senha); pergunta 2 = sim (recusar com erro claro acima de 2.000 caracteres). Vale só o que "Aprovar cobre" diz abaixo.

Aprovar cobre: S1 a S3 na worktree da Dani, push do ramo, PR draft e a carga única do critério 23. Não cobre merge, migração 0015, produção nem gasto.

1. **Memória com senha: recusar inteira?** (blocks S1) Recomendo **sim**: nada é gravado e o agente recebe `secret_detected`, tira o valor e grava de novo. "Não" = gravar com a senha trocada por `[REDACTED:credential]`. O risco do "não": quando o padrão pega só um pedaço da senha, o resto fica gravado.
2. **Texto acima de 2.000: recusar com erro claro?** (blocks S2) Recomendo **sim**: nada é gravado e o agente recebe `text_too_long`, encurta e grava de novo. "Não" = gravar os primeiros 2.000 e avisar do corte na resposta. O risco do "não": o final se perde, que é o problema de hoje em outro tamanho.

## Problem

Hoje o `axon_remember` guarda só os primeiros 250 caracteres e responde `remembered <id>` como se tivesse guardado tudo (`store/memory.py:135`). O agente não sabe que perdeu o resto. Também não há filtro: uma senha dentro do texto é gravada e volta em toda busca. Quem paga é o Sammy, que confia na memória dos agentes. O uso é real: 10 buscas e 58 gravações dos 4 agentes de 22 a 28/12/2026 (RETRATO.md). Quantas dessas gravações passaram de 250 eu não sei: a produção não foi lida.

Só aumentar o limite pioraria a busca. Ordenando pelo texto inteiro, o acerto no conjunto público LongMemEval-S cai de 304 para 259 em 470 perguntas (F-01). Por isso a busca entra no mesmo plano.

Quando isto sair: texto de até 2.000 caracteres volta inteiro, texto maior é recusado com aviso, senha de formato conhecido não entra, e a busca acha o que está no meio do texto sem piorar para memória curta.

## Must never

| Must never | Mechanism | Criterion |
| --- | --- | --- |
| S1: gravar uma senha de formato conhecido | filtro no store, sobre o texto inteiro, antes de abrir conexão | 2, 3 |
| S1: repetir a senha em resposta, tela, log ou trace | só o código `secret_detected` sai; teste com valor sentinela | 5, 6 |
| S1: usar senha real em teste, plano ou relatório | valor falso montado na hora do teste; contagem sem trecho | 7, 8 |
| S1: recusar texto comum que só fala de senha | lista do que tem de passar e contagem em 449.234 textos | 4, 8 |
| S2: cortar texto sem avisar | acima do limite nada é gravado e volta um código | 9, 10, 13 |
| S2: mudar, cortar ou perder memória que já existe | sem migração, sem UPDATE; hash da tabela antes e depois | 14, 15 |
| S3: piorar a busca para memória curta | mesma ordem de hoje para texto de até 250; medida na régua | 16, 21, 22 |
| S3: deixar de achar uma memória que hoje é achada | entra na lista toda memória com 1 palavra em comum no texto inteiro | 16, 19 |
| Todas: tocar partição, origem ou escopo de leitura | nenhum arquivo de `provenance`, `partition` ou migração no diff | 14, 24 |
| Todas: agente mesclar, migrar produção ou fazer deploy | PR draft; produção é G-ops, fora do build | 25 |

## External behavior

| Behavior relied on | Verified by | Evidence |
| --- | --- | --- |
| F-01 LongMemEval-S, 470 perguntas, evidência no top 5: 304 pelos primeiros 250, 259 pelo texto inteiro, 324 pela regra da S3. Nas 202 com alguma evidência curta: 128, 87 e 129. Nas 268 só com evidência longa: 176, 172 e 195 | sandbox | `$E/spike-pietro/lme-ordem.txt`, script meu, 28/12/2026; os dois primeiros números repetem a régua de 24/12 |
| F-02 Rascunho do filtro: 0 recusas em 202.496 textos inventados e 19 em 246.738 falas públicas (por padrão: 10 rótulo e valor, 8 endereço com senha, 3 chave do GitHub, 1 chave privada; uma fala pode bater em mais de um) | sandbox | `$E/spike-pietro/filtro-syn.txt` e `filtro-lme.txt`, 28/12/2026 |
| F-03 Ordenar 4.000 memórias de 2.000 caracteres: mediana 606 ms, máximo 719 ms; com 250 caracteres, 91 e 108 ms. Só CPU, sem banco | sandbox | `$E/spike-pietro/carga.txt`, 12 consultas, VPS de 2 vCPU, 28/12/2026 |
| F-04 O conjunto inventado da régua não tem texto acima de 228 caracteres: ele prova que o curto não piora, não prova o longo | sandbox | contagem minha em `Shared/axon-baseline`, 28/12/2026 |
| F-05 `decisions.body` é texto sem limite; o import já grava o texto inteiro nele e a leitura devolve o `body` inteiro | doc | `store/memory.py:190-231` e a migração que cria a tabela, em 34626ea |
| F-06 Formatos de chave (GitLab, npm, Stripe, Hugging Face, JWT, Slack, AWS) | doc | [regras do gitleaks v8.30.0](https://github.com/gitleaks/gitleaks/blob/v8.30.0/config/gitleaks.toml), lidas em 28/12/2026 |
| F-07 Produção roda o código 718d087, com `AXON_MIGRATE_ON_OPEN=0`: código com migração pendente se recusa a abrir (`schema_behind`) | production | `/opt/axon/src/.git/HEAD`, só leitura, 28/12/2026; `deploy/vps/etc/axon.env` no repo. Os serviços ligados não foram lidos |
| F-08 #263 aberto e draft (f8cadb9), migração 0015; #264 aberto (7252d38), só `benchmarks/vector` e `.gitleaksignore` | production | leitura no GitHub, 28/12/2026 |

## Shape

Reusa a trava, o `fold`, a tabela e o erro de código fechado que já existem. As três regras ficam em Python, em `src/axon/store/`, onde os testes de `tests/fase4` chegam.

1. texto -> `remember` ou `import_item` em `store/memory.py` (exists); vazio continua `empty_text`
2. filtro de segredo em `store/secret_filter.py` (new), sobre o texto inteiro (critérios 2 a 4)
3. limite em `AXON_MEMORY_MAX_CHARS` (new), sobre o texto como chegou (critérios 9 a 11)
4. `_remember_on` ou `_import_on` (exists) grava `body` inteiro e `summary` com os primeiros 250 (critérios 9, 12)
5. out da escrita: id novo ou id já existente (exists), ou um código da tabela Surface
6. pergunta -> `axon_recall` (exists) -> `rank` (exists, regra nova para texto acima de 250) (critérios 16, 19)
7. out da leitura: uma linha por memória, com o texto inteiro (critério 24)

```mermaid
sequenceDiagram
    participant A as agente
    participant T as memory_tools
    participant M as store/memory.py
    participant F as store/secret_filter.py
    participant P as decisions (Postgres)
    A->>T: 1. axon_remember(texto)
    T->>M: texto inteiro
    M->>F: 2. tem segredo?
    F-->>M: sim ou não
    M->>M: 3. passa de AXON_MEMORY_MAX_CHARS?
    alt segredo ou acima do limite
        M-->>A: 5. secret_detected ou text_too_long, sem tocar o banco
    else pode gravar
        M->>P: 4. _remember_on ou _import_on: body inteiro, summary de 250
        M-->>A: 5. remembered <id> ou already remembered <id>
    end
    A->>T: 6. axon_recall(pergunta)
    T->>M: rank
    M-->>A: 7. texto inteiro, uma linha por memória
```

States: none - a memória continua com um estado só, `active`; recusa não grava nada.

```mermaid
erDiagram
    PROJETO ||--o{ DECISIONS : "guarda memórias"
    PARTICAO ||--o{ DECISIONS : "separa"
```

New: nothing - mesma tabela, mesmas colunas; só o tamanho do `body` de memória nova muda.

**Changes underneath**

| Front | What changes |
| --- | --- |
| domain | texto igual passa a ser o texto inteiro depois do `fold`, não os primeiros 250 |
| stored data | `body` de memória nova pode ter até 2.000; `summary` continua com 250. Sem coluna, índice ou migração |
| readers | `axon_recall` devolve textos maiores: até 10.000 caracteres com `limit=5` e até 40.000 com `limit=20`, mais o cabeçalho de cada linha. Export já grava o texto inteiro |
| shared code | `rank` - callers: `mcp/memory_tools.py:138` e `benchmarks/recall/candidates.py:35`. `remember` - caller: `mcp/memory_tools.py:151`. `import_item` - caller: `cli/openbot.py:138`. `SUMMARY_MAX_LEN` não muda: também é usado por `mcp/server.py:564`, `hooks/git_event.py:198` e pelo #264 |

New: `store/secret_filter.py` e a variável `AXON_MEMORY_MAX_CHARS`. Nenhuma tabela, coluna ou dependência.

## Surface

| Entry point | Who | Input | Status and answer |
| --- | --- | --- | --- |
| `axon_remember(text)`, ferramenta MCP por HTTP | agente com o token do próprio serviço | texto de 1 a 2.000 caracteres | 200 com `remembered <id>` ou `already remembered <id>`; 200 com erro de ferramenta `secret_detected`, `text_too_long`, `invalid_memory_limit` ou `empty_text`; 401 sem token, como hoje |
| `axon_recall(query, limit=5)`, ferramenta MCP por HTTP | agente com o token do próprio serviço | igual a hoje | 200 com uma linha por memória, texto inteiro; 401 sem token, como hoje |

Na linha de comando, `axon import openbot-memories` ganha as recusas `secret_detected` e `text_too_long` no formato que já existe: `refused <id> <sha8> <código>`.

## Landing

None - sem migração, sem coluna e sem formato novo: `body` já aceita texto longo e o código de hoje já o lê inteiro (F-05). Desfazer é voltar o código; as memórias longas continuam legíveis.

- AD-001 o filtro é um módulo do store, não uma mudança em `activity/sanitize.py`. Aquele mascara registro de atividade e pode exagerar; este recusa uma memória e precisa errar pouco. Hoje ele pega "Bearer token", nomes longos com "sk-learn-" e chave pública. Recusado: trocar a lista de lá, porque mudaria outro caminho.
- AD-002 a "migração com reversão" do pedido não existe, porque não é necessária (F-05). Recusado: limite dentro do banco, que pediria migração e daria erro sem código claro.
- AD-003 `AXON_MEMORY_MAX_CHARS` aceita de 250 a 2.000. Passar de 2.000 pede decisão nova e a carga do critério 23 medida de novo.
- AD-004 a regra da S3 fica fixada aqui, antes de existir o conjunto que a julga. Vira ADR no próximo número livre de `docs/decisions` (dec-141 se o #263 entrar antes).

**Heavy loads:** 1 load, rodada 1 vez (critério 23) - Postgres 16 descartável em `127.0.0.1:55500` com 4.000 memórias inventadas de 2.000 caracteres, RAM ceiling 1 GiB, under `locks/pesado-ok`, one at a time, outside janelas-excluir.md; the builder runs it with no OK per load. As rodadas da régua são só CPU: 32 a 63 s cada, nesta VPS, em 24/12/2026.
**If a measured gate fails:** critério 21 reprovado = sai a regra da S3 e fica a ordem da S2 (critério 16), num commit só, sem outra tentativa; o PR diz isso na primeira linha. Critério 23 reprovado = uma correção no código da S3 e uma nova medição com outra semente; reprovou de novo = parar e levar o número ao Axel. Critério 8 reprovado = um ajuste nos padrões, sem tirar nenhum caso do critério 2; reprovou de novo = parar.

## Base, ordem e convivência

- **S1 a S3 num PR só.** A S2 sem a ordem do critério 16 pioraria a busca, então as duas nunca vão separadas.
- **#263:** mexe nas mesmas funções. Recomendo mesclar o #263 antes, porque sem ele cada gravação relê tudo e texto 8 vezes maior pesa mais. Não é obrigatório: este plano funciona com ou sem ele. Se entrar no meio do build, a Dani junta a master no ramo, e o `fold_digest` passa a ser calculado sobre o `body` inteiro.
- **#264:** sem arquivo de `src/` em comum. O vetor fica fora deste plano.

**G-ops, fora do build, só o Sammy executa, cada bloco com o "go" dele.** `<M>` = commit do merge. Evitar 05:45-07:45 e 20:15-20:45 (-03).

**G-ops A, migração 0015.** Só existe se o #263 for mesclado, e nesse caso vem antes do B, porque o código novo não abre com ela pendente (F-07). Comandos exatos, ensaio e volta: `cadeias/20261224-axon-gravacao-lenta/plan.md`, bloco G-ops. Este plano não muda nada neles.

**G-ops B, este código em produção.** Sem migração própria.

```bash
U=$(systemctl list-units --type=service --state=active --plain --no-legend 'axon-mcp*' | awk '{print $1}'); echo "$U"
OLD=$(sudo git -C /opt/axon/src rev-parse HEAD); echo "$OLD"
sudo systemctl stop $U
sudo systemctl start axon-dump.service                                   # cópia antes
sudo git -C /opt/axon/src fetch origin && sudo git -C /opt/axon/src checkout --detach <M>
sudo /opt/axon/src/deploy/vps/install-axon.sh --stage prepare --validity-labels off
sudo -u axon-migrate /opt/axon/bin/axonctl db status                     # pending 0; se não for 0, parar: falta o G-ops A
sudo systemctl start $U
```

Desfazer o B (não toca o banco; as memórias longas ficam, e texto novo volta a ser cortado em 250):

```bash
sudo systemctl stop $U
sudo git -C /opt/axon/src checkout --detach "$OLD"
sudo /opt/axon/src/deploy/vps/install-axon.sh --stage prepare --validity-labels off
sudo systemctl start $U
```

## Gate

Command: `pytest tests/fase4 tests/store tests/benchmarks tests/uso tests/identity tests/activity -q -rs` verde no CI do PR draft, junto com os outros jobs; e `python -m benchmarks.recall` com os critérios 21 e 22 cumpridos. No G3 o Sammy lê `$E/relatorio.md` e decide o merge.

## Criteria

### S1: senha não entra (P1)

Nunca: gravar ou repetir uma senha; recusar texto comum. Pronto: critérios 1 a 8 verdes, um commit.

**Acceptance Criteria**

1. WHEN a Dani começa THEN SHALL criar worktree própria da master do dia, anotar o commit no STATE.md e conferir que `remember` ainda corta com `text[:SUMMARY_MAX_LEN]` e que `import_item` ainda grava o texto inteiro; IF um dos dois mudou THEN SHALL parar e avisar o Axel
2. IF o texto de `axon_remember` tem um segredo da lista THEN SHALL responder o erro `secret_detected`, com 0 linhas gravadas e 0 conexões abertas (Q1)
   - rótulo e valor: `senha`, `password`, `passwd`, `pwd`, `passphrase`, `segredo`, `secret`, `token`, `api key`, `chave de api` ou nome terminado em `_key`, `_token`, `_secret`, `_password`, `_senha`, em qualquer caixa, seguido de `:`, `=`, "é" ou "is" e de um valor de 8 ou mais caracteres com letra e número
   - endereço com usuário e senha antes do `@`; `Bearer` seguido de 16 ou mais caracteres com número; JWT; início de chave privada
   - `sk-` com 20 ou mais caracteres e número; `sk_` ou `rk_` seguido de `live_`, `test_` ou `prod_`; `ghp_`, `gho_`, `ghs_`, `ghu_`, `ghr_`, `github_pat_`, `glpat-`, `npm_`, `hf_`, `gsk_`, `xox?-`, `xapp-`, `AKIA`, `ASIA`, `AIza`, `SG.`, `lin_api_` e `ntn_`, com os tamanhos de `$E/spike-pietro/spike_filtro.py` (ponto de partida, F-06)
3. The filtro SHALL olhar o texto inteiro antes do limite e antes da busca por texto igual
   - segredo no caractere 300 de um texto de 900 → `secret_detected`; no caractere 2.100 de um texto de 2.500 → `secret_detected`, não `text_too_long`
   - texto igual a uma memória antiga que tem segredo → `secret_detected`; a antiga fica como está
4. WHEN o texto só fala de segredo THEN SHALL gravar como hoje
   - "a senha do cofre mudou", "trocar a senha: amanhã", "token: 12 horas de validade", "usar Bearer token no cabeçalho", "o token expira em 24h", "api key: guardada no Vault"
   - `PASSWORD=$DB_PASSWORD`, `senha: <pedir ao dono>`, um commit de 40 caracteres, um endereço com porta e `@` no caminho, início de chave pública, "sk-learn-contrib-examples"
   - recusa aceita e documentada: um caminho com número logo depois de "token:"
5. IF um texto é recusado THEN nem o valor nem qualquer pedaço de 6 caracteres dele SHALL aparecer na resposta, em stdout, stderr, log ou trace; um teste com valor sentinela SHALL procurar em todos esses lugares. O trace SHALL continuar só com `text_len`, `text_sha8` e o código
6. WHEN `axon import openbot-memories` encontra um item com segredo THEN SHALL imprimir `refused <id> <sha8> secret_detected`, não gravar o item e seguir para o próximo; com `--check` SHALL imprimir `<id> <sha8>: secret_detected` no lugar do texto
7. The testes SHALL montar cada valor falso na hora, por repetição ou junção de pedaços; o job gitleaks SHALL ficar verde sem linha nova em `.gitleaksignore`; `src/axon/activity/sanitize.py` e `tests/activity/test_sanitize.py` SHALL ficar sem diff
8. WHEN o filtro roda sobre os textos da régua THEN SHALL recusar 0 dos 202.496 inventados e no máximo 25 das 246.738 falas do LongMemEval-S (F-02: 19 no rascunho); o relatório SHALL ter só contagens por padrão, nunca o trecho encontrado

### S2: até 2.000 caracteres, inteiro, sem corte calado (P1)

Nunca: cortar sem avisar; mudar memória que já existe. Pronto: critérios 9 a 17 verdes, um commit, `git diff master -- src/axon/store/migrations` vazio.

**Acceptance Criteria**

9. WHEN o texto tem de 1 a 2.000 caracteres (`len` do Python, sem aparar) THEN SHALL gravar `body` igual ao texto recebido, caractere por caractere, gravar em `summary` os primeiros 250 e responder `remembered <id>`
   - 250, 251 e 2.000 → `body` com o mesmo tamanho; acento e emoji nos caracteres 1.999 e 2.000 → preservados
10. IF o texto tem mais caracteres que o limite THEN SHALL responder o erro `text_too_long`, com 0 linhas gravadas e 0 conexões abertas (Q2)
    - 2.001 → `text_too_long`; 2.001 em que o último é espaço → `text_too_long`
11. The limite SHALL vir de `AXON_MEMORY_MAX_CHARS`, lido a cada gravação: ausente ou vazio = 2.000; inteiro de 250 a 2.000 = o valor; outro valor = erro `invalid_memory_limit`, sem gravar, com `axon_recall` funcionando
    - `500` → 500 grava e 501 recusa; `0`, `249`, `2001` e `abc` → `invalid_memory_limit`
12. IF o mesmo texto inteiro, depois do `fold`, já existe no projeto e na partição THEN SHALL responder `already remembered <id>` sem gravar
    - dois textos com os primeiros 250 iguais e finais diferentes → 2 memórias
    - texto de 800 cuja versão cortada em 250 já existe → memória nova; a cortada continua lá
13. WHEN o import recebe um texto THEN SHALL aplicar o mesmo limite: 2.000 → `imported`; 2.001 → `refused <id> <sha8> text_too_long`, e o próximo item segue; nenhuma linha importada antes muda, mesmo se passar de 2.000
14. WHEN o código novo abre um banco com memórias curtas, cortadas, importadas de 3.000 caracteres e sem origem THEN o hash de `id`, `body`, `frontmatter`, `identity_partition` e origem dessas linhas SHALL ser igual antes e depois de 1 recall, 1 remember, 1 import e 1 export; `db status` SHALL dar o mesmo número de migrações da master, com 0 pendentes
15. WHEN o `all_of` da master anterior (cópia congelada nos testes) lê uma memória de 2.000 caracteres gravada pelo código novo THEN SHALL devolver os 2.000 caracteres: é a prova da volta
16. WHEN `rank` compara memórias no fim da S2 THEN SHALL contar as palavras da pergunta na marca de origem mais os primeiros 250 caracteres; memória com palavra em comum só depois do caractere 250 SHALL continuar na lista, depois das outras; empate SHALL seguir hoje: mais nova, depois id
    - todos os textos com até 250 → lista idêntica à de hoje
17. The docstring de `axon_remember` SHALL dizer o limite e o que fazer em `secret_detected` e `text_too_long`; `docs/USAGE_GUIDE.md`, `docs/RELIABILITY.md`, `docs/storage.md`, `docs/ADR.md` e o ADR do AD-004 SHALL ser atualizados, incluindo o que o filtro não pega (Assumptions)

### S3: achar o que está no meio do texto longo (P1)

Nunca: piorar a busca para memória curta; deixar de achar o que hoje é achado. Pronto: critérios 18 a 25 verdes, um commit, relatório e PR draft.

**Acceptance Criteria**

18. WHEN a regra do critério 19 já está commitada THEN SHALL ser gerado, uma vez e com semente anotada, um conjunto inventado em `Shared/axon-baseline/v3-longo/`, com manifesto e sha256: 300 memórias de 300 a 2.000 caracteres somadas às do nível `1k`, e 60 perguntas, 20 com a resposta nos primeiros 250 caracteres, 20 no meio e 20 nos últimos 250; cada pergunta SHALL ter pelo menos 1 palavra que não está na resposta; 0 frases dele no repo público
19. The `rank` SHALL dar a cada memória a nota `max(C, J - 1)`: C = palavras diferentes da pergunta na marca mais os primeiros 250 caracteres; J = o maior número de palavras diferentes da pergunta dentro de um trecho de 250 caracteres do texto depois do `fold`. Texto de até 250 → J = C. Memória com pelo menos 1 palavra em comum no texto inteiro SHALL entrar na lista; empate como hoje
    - pergunta com 4 palavras, todas juntas no caractere 1.500 e nenhuma no começo → nota 3, à frente de memória curta com 2
    - as mesmas 4 palavras espalhadas, uma a cada 500 caracteres → não passa de memória curta com 2
20. The régua SHALL ganhar os candidatos `cabeca` (critério 16) e `cabeca-janela` (critério 19), medidos com textos sem corte no v3-longo e no LongMemEval-S; `base`, `produto` e `texto-inteiro` SHALL continuar como estão
21. WHEN a prova final roda, uma vez, THEN `cabeca-janela` SHALL cumprir tudo, senão vale a linha "If a measured gate fails":
    - v3-longo: mais acertos no top 5 que `cabeca` nas 40 perguntas de meio e fim, e não menos nas 20 de começo
    - LongMemEval-S sem corte: pelo menos 304 de 470, e pelo menos 128 nas 202 com alguma evidência de até 250 caracteres
22. WHEN a régua de hoje (inventado 1k e 10k e LongMemEval-S com corte) roda em 34626ea e na cabeça do ramo THEN o bloco `results` de `base` e `produto` SHALL ser idêntico, com `PYTHONHASHSEED` 0 e 1
23. WHEN 4 projetos com 1.000 memórias de 2.000 caracteres cada estão num Postgres descartável THEN 100 chamadas de `axon_recall` que leem os 4 SHALL ter p95 de até 2.000 ms e pico de memória do processo de até 192 MiB, e 100 chamadas de `axon_remember` num deles SHALL ter mediana de até 500 ms; o relatório SHALL dizer se o #263 estava na base
24. WHEN `axon_recall` devolve uma memória THEN SHALL trazer o texto inteiro numa linha só, sem corte e sem reticências, e SHALL ler só os projetos e a partição de hoje
    - memória de 2.000 caracteres com quebra de linha → 1 linha; `limit=20` com textos de 2.000 → 20 linhas inteiras
    - memória longa de outra partição ou de agente fora de `AXON_READ_ALSO` → não aparece
    - `git diff master` sem arquivo de `provenance`, `partition` ou migração
25. WHEN S1 a S3 fecham THEN a Dani SHALL ter um commit por slice, `$E/relatorio.md` com antes e depois e "o que não prova", e um PR draft pelo App do OpenBot com CI verde e a cópia deste plano em `.specs/features/axon-memoria-2000/plan.md`; 0 frases dos conjuntos no diff; nenhum comando dos blocos G-ops executado; o PR SHALL ficar aberto para o Sammy

## Done (G3)

- Senha falsa recusada sem deixar rastro (2 a 8), texto de 2.000 inteiro e 2.001 recusado (9 a 13), nada antigo mudou e a volta foi testada (14, 15), busca medida (21, 22), carga dentro da meta (23), PR draft verde (25), revisão da Rita fechada com uma correção.

## Out of scope

| Excluded | Why |
| --- | --- |
| Aplicar a 0015, deploy e reinício dos serviços | G-ops A e B, cada um com o "go" do Sammy |
| Vetor, nuvem e busca por significado | só índice auxiliar no futuro, por gatilho: cerca de 1.000 memórias num escopo ou mais de 20% das perguntas reais sem resposta. Pelo volume do G1, o primeiro gatilho chega em cerca de 3 meses. Com 10.000 memórias inventadas, vetor local 28 de 40, contra 21 de 40 da busca de hoje; a nuvem não acertou mais e levou 130 a 190 ms por consulta (28/12/2026, VPS de 2 vCPU) |
| Procurar senha em memória já gravada | pede ler a produção; o filtro vale do deploy em diante. Posso planejar uma contagem só de leitura |
| Recuperar o que já foi cortado em 250 | o resto do texto nunca foi gravado |
| `axon_capture` e os ganchos de git | outro caminho, com limite próprio de 250; os serviços da VPS só ligam as 4 ferramentas de memória |
| Partições e o rótulo `personal` | pedido do Axel; nenhuma memória muda de partição |

## Assumptions

| Assumption | Chosen default | Rationale | Confirmed? |
| --- | --- | --- | --- |
| O que o filtro não pega | senha sem rótulo e sem formato conhecido, com menos de 8 caracteres, ou só de letras | pegar tudo que parece aleatório recusaria commit, id e hash; o filtro reduz o risco, não garante | n |
| Trace de texto recusado | guarda o tamanho e um resumo de 8 caracteres, como hoje | não devolve o texto; mudar isso afeta todas as ferramentas | n |
| Memória importada que já passa de 250 | muda de lugar na busca, porque hoje é ordenada pelo texto inteiro; nunca some da lista | é a mesma regra para todas; quantas existem em produção não foi lido | n |
| Tamanho da resposta | o texto volta inteiro, mesmo ocupando mais espaço na conversa do agente | o G1 pediu texto inteiro; quem quer menos usa `limit` menor | n |
| Metas do critério 23 | p95 de 2.000 ms e mediana de 500 ms | F-03 deu máximo de 719 ms sem banco; o limite da ferramenta é 20 s | n |

**Open questions:** 1 (blocks S1) e 2 (blocks S2), em "Perguntas do G2".

## Answers

- Sammy, 28/12/2026, via Parker, decisions.md: "rode, aceito, nao mesclei ainda, go" - o "go" vale só para este plano; criteria 25 / Out of scope
- Sammy, 28/12/2026, via Parker, decisions.md: "mesclei, sim" - o "sim" responde ao lote do estudo: 1.000 memórias por agente em 3 meses (criteria 23), texto até 2.000 caracteres (criteria 9, 10, 11, 13), filtrar senhas e segredos antes de gravar (criteria 2, 3, 6)
- Axel, pedido do plano, 28/12/2026: "S1 filtro de segredo na escrita (lista de padrões, teste com valores FALSOS, nunca real)" - criteria 2, 4, 7
- Axel, pedido do plano, 28/12/2026: "S2 limite 2.000 configurável, sem corte silencioso (erro claro ou aviso), migração com reversão" - criteria 10, 11, 14, 15 / AD-002
- Axel, pedido do plano, 28/12/2026: "S3 recall com texto longo (busca/ranking não piora, medir com o benchmark existente)" - criteria 16, 21, 22
- Axel, pedido do plano, 28/12/2026: "vetor só como índice auxiliar, fora deste plano ou em slice final opcional só de medição" - Out of scope
- Axel, pedido do plano, 28/12/2026: "toda memória hoje é `personal`; não tocar partições" - criteria 14, 24

## Differences from the source

None - o pedido não trouxe tela nem captura. A única diferença do texto do pedido é a migração que não existe (AD-002).

## Sources

- Cadeia: `decisions.md`, `ESTUDO-ARMAZENAMENTO.md`, `RETRATO.md`, `TESTE-VETOR-LOCAL-NUVEM.md`; `Shared/evidence/axon/teste-vetor/{L,P,S}.md`.
- `$E/spike-pietro/`: scripts e saídas da minha medição prévia, com `LEIA-ME.md`. A regra do critério 19 foi escolhida olhando o LongMemEval-S; por isso o critério 18 pede um conjunto que ninguém viu.
- AXON 34626ea: `store/memory.py:129-164` (gravação), `:190-231` (import), `:293-306` (`rank`); `mcp/memory_tools.py`; `cli/openbot.py:78-160`; `activity/sanitize.py`; `core/decision.py:27`; `benchmarks/recall/`. Nenhum código do repo foi rodado por mim.
- Subir o Postgres de teste sem sudo nem Docker: `Shared/evidence/axon/benchmark-recall-harness/setup.sh`.
