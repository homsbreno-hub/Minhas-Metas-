# Rei 3 (3.16.0): contratos entre fatias

Única fonte de verdade das fatias da Rei 3. Escrito pela S0 (coordenação) em 30/12/2026, sobre a main **3.15.0** publicada (`dd89b60`, Rei 2), a partir das seções 1 a 4 do plano v2 da Rei 3 e das decisões do dono D1 a D12 de 30/12/2026. Ordem de precedência: decisões do dono > este arquivo > plano. Quando este arquivo e o código divergirem, pare e avise a coordenação.

Regras que valem para todas as fatias:
- nada é gravado sem o Confirmar de um cartão (as exceções são as que já existem: marcas de controle do Rei e Ajustes com botão próprio, como "Lembretes do Rei");
- previsto nunca vira recebido; recebido e programado continuam distintos;
- números só do cálculo oficial (`calculations.goal_totals`, `monthly_goals.monthly_state`, o retrato de `Store.snapshot`; no cliente, `MetaPresentation`/`MetaInsights`);
- nenhuma regra de negócio inventada: dúvida que mude valor ou gravação segue o caminho mais conservador e vai no relatório da fatia;
- nenhum dado existente alterado ou apagado. Exceção única (D1): o Desfazer de 10 s do cadastro feito pelo Rei apaga a linha de `workplaces` e de `client_agreements` que aquele cartão acabou de criar, se nada a usa;
- gravações novas só nas chaves da D1 e da D13 (seção 5), na tabela `meta`, por acréscimo; nenhuma tabela, coluna ou migração nova;
- textos em português do Brasil, neutros de gênero (o Rei pode falar de si no masculino), sem os sinais de "aproximadamente" (til e duplo til); emoji só onde a seção 6.3 permite;
- repositório público: só dados fictícios nos testes, nunca segredo, e-mail ou valor real do dono;
- o código roda em Python 3.9 (local) e 3.13 (CI e hospedagem); o JS é testado também com Node 22 (`npx -y node@22 --test tests/<arquivo>.cjs`).

## 0. Versão, base e calendário

- Versão: **3.16.0**. Base: `BASE_315 = dd89b60031b37312405fed8b734e2bec5037a281` (merge do PR #101, 3.15.0 publicada em 30/12/2026, registro `deploy/versao-3.15.0/publicacao.json`).
- Branch de integração `feat/rei3`; cada fatia em `feat/rei3-sN`, num worktree próprio, criado a partir de `feat/rei3` depois do commit da S0. Ninguém faz push, abre PR ou publica.
- Antes de começar e antes de cada rebase: `git diff dd89b60..feat/rei3 --stat` e confira se algum arquivo da sua fatia mudou.
- Calendário (D11): implementação de 31/12 a 03/01; revisões 03 e 04/01; deploy em **05/01/2027**, com aprovação do dono. Não há corte por escopo: se algo não ficar de pé com qualidade, a coordenação avisa o dono antes de tirar. Atualização de 31/12/2026 (dono): o deploy foi antecipado para a noite de 31/12/2026, e a D15 e a D16 ficam para a 3.16.1.
- `CHANGELOG.md` e `docs/registro-de-erros.md`: só a integração edita. Cada fatia entrega no relatório os textos dela.
- Comandos: `python3 -m unittest discover -s tests -p 'test_*.py'`; `node --test tests/*.cjs`; navegador `NODE_PATH=$HOME/Library/Caches/metas-browser/node_modules node tests/browser/<x>.cjs` (o `desktop-identical.cjs` com `MOBILE_BASE_REF=dd89b60` e `MOBILE_QA_EXPECTED` declarando as capturas que mudam). `config.json`: copie de `config.example.json` se faltar.

## 1. Decisões do dono (30/12/2026; não perguntar de novo)

- **D1** Chaves novas em `meta`: `rei_alias`, `salary_source`, `rei_payday`, `rei_record`, `created_workplace_card`, só por acréscimo, com o segmento `base` e `"user": null`; remover = `removed_at`, nunca DELETE. Exceção: o Desfazer de 10 s do cadastro (acima).
- **D2** Cadastro de freelance/projeto completo: tipo, nome, forma (por hora ou fixo), valor e prazo com [Pular]; vale também para o nome novo dito direto na frase; Desfazer de 10 s. Comissão não é perguntada (hoje só a RT166 tem, `server.py:44`, `domain.py:916`; o formulário diz "Novos clientes começam sem comissão por comanda").
- **D3** Salário: o Rei guarda valor e dia (sem migração); viram botões ao lançar salário dessa empresa (sem previsão automática nem lembrete); aparece em Empresas e ajustes com [Editar] e [Remover]; recadastrar reativa.
- **D4** Visão atual: depois de um lançamento confirmado que mexeu em valores e nas perguntas de meta ("quanto falta?", "como estou na meta?", "meta batida?"); nunca durante as perguntas do lançamento.
- **D5** Pagamentos do dia: só "a receber" (`pending`) com data de hoje; agendados ficam fora.
- **D6** [Ainda não] no lembrete do dia: nada é gravado; o item volta no próximo horário (13h ou 19h) se continuar pendente. Uma mensagem por horário.
- **D7** Primeiro acesso do dia: só o bom dia; os pagamentos de hoje vêm no próximo horário. Antes das 9h, às 9h; entre 9h e 13h, às 13h; entre 13h e 19h, às 19h; a partir das 19h, a mensagem dos pagamentos vem logo depois do bom dia, em mensagem separada, sem perder os botões do bom dia (regra exata na seção 4).
- **D8** Enter envia em todo aparelho (`enterKeyHint="send"`); quebra de linha só com Shift+Enter no computador.
- **D9** Nomes: aproximado sempre pergunta; [Sim, sempre] grava o apelido só no Confirmar; [Só dessa vez]; lista "Nomes que o Rei conhece" com [Remover] nos Ajustes. Os dois entram juntos.
- **D10** Valor e prazo de costume como primeiro botão; recorde do mês e primeiro trabalho num local, só frase.
- **D11** Tudo entra na 3.16.0, inclusive o que o plano cortava (seção 3).
- **D12** "Quanto falta?": primeiro meta menos recebido, depois contando o que está a receber (igual ao bom dia e ao painel).
- **D13** (30/12/2026, 19h40) [Não sugerir mais esse local] no lembrete do local sem trabalho recente: marca `rei_place_off:base:<chave do local>` em `meta`, só por acréscimo; o toque no botão é a confirmação (sem cartão); [Voltar a sugerir] nos Ajustes grava `removed_at`, nunca DELETE; marcar de novo reativa (seção 5.1).
- **D14** (31/12/2026, achado tempo-payday-fora-do-horario, "No próximo horário") Cada horário (9h, 13h, 19h) só conta o que já era "a receber" de hoje naquele horário; o que é lançado depois espera o próximo horário; lançado depois das 19h não gera mensagem hoje e aparece como vencido no bom dia seguinte. Nada de mensagem fora de 9h, 13h e 19h, exceto a D7 (primeiro acesso a partir das 19h), que também só leva o que já era a receber às 19:00. Regra na seção 4.2.
- Pedidos do dono 1 a 6 (`rei3-pedidos-dono.md`), obrigatórios. O pedido 6 é exceção à D4 da Rei 2: os lembretes de 9h, 13h e 19h valem só para pagamentos de hoje; o bom dia continua com no máximo um lembrete.

## 2. Arquivos por fatia (dono exclusivo)

Quem não é dono de um arquivo entrega o trecho ao dono, no relatório ou por mensagem à coordenação. Os stubs da S0 (seção 6) passam a ser da fatia dona assim que ela começa.

| Fatia | Arquivos | Testes novos |
| --- | --- | --- |
| S0 coordenação | `docs/rei3/contratos.md`, §6 de `docs/rei2/contratos.md`, stubs, `tests/test_rei3_contratos.py` | `tests/test_rei3_contratos.py` |
| S1 conversa | `chat_rules.py` (único dono), `rei_language.py`, `tests/fixtures/rei2_corpus.json`, `tests/fixtures/rei3_corpus.json` (novo), `tests/test_rei2_corpus.py` | `tests/test_rei3_conversa.py`, `tests/test_rei3_corpus.py` |
| S2 nomes e conferências | `rei_names.py`, `rei_cadastro.py` (novos, puros) | `tests/test_rei3_nomes.py`, `tests/test_rei3_cadastro.py` |
| S3 hábitos e voz | `rei_habits.py`, `rei_voice.py` (novos, puros) | `tests/test_rei3_habitos.py`, `tests/test_rei3_paridade_prazo.cjs`, `tests/test_rei3_voz.py` |
| S4 servidor e dados | `domain.py`, `server.py`, `rei_state.py`, `operations.py`, `cloud_app.py` (só se precisar liberar rota), `tests/test_rei2_estado.py` (lista de chaves permitidas) | `tests/test_rei3_dados.py`, `tests/test_rei3_rotas_meta.py`, `tests/test_rei3_payday_rota.py` |
| S5 iniciativas e comemorações | `rei_initiatives.py`, `rei_messages.py`, `rei_events.py`, `tests/test_rei2_iniciativas.py` (se mudar) | `tests/test_rei3_pagamentos_dia.py`, `tests/test_rei3_comemoracao.py`, `tests/test_rei3_local_parado.py` |
| S6 chat na tela | `static/assistant.js`, `static/app.js`, `static/rei-sync.js`, `static/index.html`, `static/style.css`, `static/presentation.js`, `static/emotion.js`, `static/landing.html` (só os chips do cartão), `tests/browser/fixture.cjs`, as capturas de `tests/browser/desktop-identical.cjs` | `tests/browser/rei3-chat-*.cjs`, `tests/test_rei3_resumo.cjs`, `tests/test_rei3_sync.cjs` |
| S7 Ajustes e telas | `static/rei-screens.js`, `static/rei-screens.css`, `static/experience.js`, `static/celebration.js` (só os botões do fim, C9) | `tests/browser/rei3-ajustes.cjs`, `tests/browser/rei3-meta-batida.cjs` |
| S8 qualidade e publicação | `tests/test_linguagem_neutra.py`, `tests/test_rei3_textos.py`, `docs/rei3/mutacoes.md`, `deploy/versao-3.16.0/*`, `tests/test_deploy_3160.py` | os listados |
| Integração | `CHANGELOG.md`, `docs/registro-de-erros.md`, `README.md` | |

Ordem de integração em `feat/rei3`: S4 → S2 → S3 → S1 → S5 → S6 → S7 → S8 → revisão.

## 3. Atribuição de cada item

### 3.1 Pedidos do dono

| Item | Dono | Com |
| --- | --- | --- |
| P1 "Outra empresa"/"Outro local"/"Outro cliente" em toda pergunta com lista de cadastros (texto livre `_draft_options`/`_known_companies`, passo a passo, escolha de local do contador). Depois do nome, freela e projeto passam pelas etapas `mode`/`rate` de hoje; o cartão mostra "Local novo" ou "Cliente novo" | S1 | S2 (conferência do nome), S6 (cartão) |
| P2 Visão atual só depois de resultado confirmado que mexeu em valores e nas perguntas de meta (D4) | S4 (`rei.overview`) | S1 (`asks_progress`), S6 (exibição) |
| P3 Tipo citado filtra a lista (já funciona; manter o filtro, nada pré-selecionado) + "Outra empresa" + teste que trava | S1 | |
| P4 Enter envia (D8), Shift+Enter quebra, não envia em composição (`isComposing`/keyCode 229) nem vazio; com foto e texto vazio envia; `requestSubmit` com a alternativa `dispatchEvent(new Event('submit',{cancelable:true}))`; campo de 1 linha que cresce até 5 | S6 | |
| P5 Cadastrar pelo Rei (freela, projeto, salário), também sem lançar valor ("cadastrar empresa", "nova empresa", "novo cliente", "novo local", "quero cadastrar um cliente"); passo a passo no rascunho `cadastro` do chat_rules; cartão kind `workplace`; Desfazer de 10 s | S1 (perguntas), S4 (gravação e Desfazer) | S2 (conferências e resumo), S6 (cartão e salário nos Ajustes), S7 (atalho no menu) |
| P6 Pagamentos do dia às 9h, 13h e 19h (D5, D6, D7) | S5 (itens, horários, texto, botões) | S4 (rota, marca, `next_expiry_at`, selo), S6 (gatilho no cliente), S7 (texto de "Lembretes do Rei") |

### 3.2 Correções C1 a C9 da crítica do plano

| Item | O que fica valendo | Dono |
| --- | --- | --- |
| C1 Agendado por hora ou RT166 no payday | Só `pending` com `due_on` = hoje (D5). Mutação: "agendado por hora entra no payday" | S5 |
| C2 Dois pagamentos iguais (mesma empresa e valor) | Agrupados numa linha ("2 × R$ 200,00 de Clínica Sol") com o botão [Ver na lista] (link de painel, seção 9.3); nunca dois botões iguais | S5 (texto e botões), S6 (link) |
| C3 Gatilho de 1 minuto inexistente com ReiSync | O próximo horário entra em `rei.next_expiry_at`; o cliente chama `POST /api/rei-payday` quando `rei.payday.due` é verdadeiro (seção 9.1) | S4, S6 |
| C4 Mensagem nova apaga os botões da anterior | Payday não entra com rascunho vivo, cartão esperando ou mensagem da pessoa nos últimos 2 min; quando a última mensagem do Rei é o bom dia com botões válidos, os botões dele vão junto na mensagem do payday (`carry`, seção 4.4) | S4 (rota), S5 (`compose_payday`) |
| C5 Desfazer do cadastro | Entidades novas `workplace_new` e `salary_new` em `action_events` (a coluna `entity` NÃO tem CHECK: conferido em `operations.py:34`), ramo próprio no Desfazer, marca `created_workplace_card:base:<proposal_id>`; nunca a entidade `workplace` (usada por `operations.py:133` e `domain.py:1780`) | S4 |
| C6 Nome que só existe como salário vira freelance | O tipo é conferido em `workplaces` e nas origens do histórico (`rei_names.sources_from_state`); pergunta "“X” aparece como salário. É a mesma?" | S2 (fontes e tipo), S1 (pergunta) |
| C7 "✓ Lançado" depois da virada do mês | A bolha nomeia o mês da meta do lançamento (`rei.overview.month`) | S4 (mês), S6 (texto) |
| C8 Recorde com resposta perdida | A marca `rei_record` guarda o pedido e o texto; a repetição do mesmo pedido recebe a mesma frase (`rei_events.repeated`); depois de desfazer, não | S5 |
| C9 `ticket_delete` fora da lista | `VALUE_KINDS` da Visão atual inclui `ticket_delete` (seção 7.2) | S4 |

### 3.3 Itens do inventário e da D11

| Item | Dono | Com |
| --- | --- | --- |
| A1 "incluir", "inclui", "lancei", frase sem verbo ("Central 200 amanhã"; com data futura, sem [Já recebi]) | S1 | |
| A2 Nome parcial nas consultas; "não achei" em vez do total geral calado | S1 | S2 (`resolve`) |
| A3 "como estou na meta?", "como tá minha meta?", "meta batida?" | S1 | |
| A4 Erro de digitação no nome ("Você quis dizer…?") | S2 (`resolve`) | S1 (pergunta) |
| A5 Apelidos (D9): [Sim, sempre] grava no Confirmar; lista nos Ajustes | S2 (`alias_ok`), S1 (pergunta e `alias` na proposta), S4 (gravação, remoção, `state.aliases`) | S7 (lista com [Remover]) |
| A6 Valor e prazo de costume (D10) | S3 (`rei_habits.compute`) | S1 (botões) |
| A6 "lança igual ao de sexta passada" | S3 (helper puro `rei_habits.like_entries`) | S1 (frase, perguntas e cartão), regra na seção 6.2 |
| A7 Local sem trabalho recente: lembrete no bom dia a partir de 08/01/2027, dentro de "Lembretes do Rei" | S5 (`rei_initiatives.idle_place`, texto, botões) | S4 (marcas recentes, `place_key` na marca do bom dia), S1 (resposta a [Ver mensagem pronta]), S7 (texto de "Lembretes do Rei") |
| A8 Recorde do mês e primeiro trabalho num local, só frase (D10) | S5 (`rei_events.extras`) | S4 (repasse na resposta), S6 (exibição) |
| A8 "Volta depois de um tempo parado", só frase, sem marca | S5 (`rei_events.extras`) | S4 (repasse), S6 (exibição) |
| A8 "Quase lá" (90% da meta ou falta 1 turno), sem marca | S3 (catálogo) | S5 (bom dia), S1 (respostas) |
| A9/B4 Catálogo com sorteio estável, emoji com moderação, "oi rei"/"bom dia" com nome e progresso, "quem é você?", bom dia em até 3 bolhas com "digitando" | S3 (`rei_voice`) | S5 (texto do bom dia, único dono), S1 ("oi rei", "quem é você?"), S6 (bolhas) |
| A10 "Quanto falta em turnos?" pela meta geral (`ceil(gap_cents / ticket)`, paridade com `insights.js:36`) | S3 (`rei_habits.ticket`) | S1 |
| A11 parcial "recebi 200 da rt e 20 de comissão" pergunta se a comissão está dentro | S1 | |
| B1 Simulação com prazo; acaba o "faltariam R$ 0,00" | S1 | |
| B2 "qual meu ritmo?", "quanto preciso por mês?" | S1 | |
| B3 "✓ Lançado. Meta de <mês>: R$ X de R$ Y" com anel | S6 | S4 (`rei.overview`) |
| B5 Cartão "Lançamento" com [Confirmar] [Corrigir] e o link "Descartar"; "Editar" → "Corrigir" | S6 (cartão), S1, S4, S5 (textos) | seção 8 |
| B6 Som curto ao confirmar, só com Sons ligado | S6 | |
| B7/D12 Número em destaque do "quanto falta?" | S1 | |
| C1 Ajuda em 3 níveis (pergunta curta; exemplos com nomes reais; [Abrir formulário]), sem gravar | S1 | S6 (botão do formulário, link de painel) |
| C2 Abertura com 3 exemplos clicáveis | S1 (textos) | S6 |
| C3 Rascunho pela metade: [Terminar] [Descartar] | S1 (resumo e retomada), S4 (`rei.half_draft` e rota) | S6 (aviso), regra na seção 6.1 |
| C4 Consultas novas: melhor mês, onde mais trabalho, quanto por turno, quantos turnos no mês (só leitura, base do `insights.js`) | S1 | S3 (`ticket`) |
| C9 Depois da meta batida: [Manter meta] e [Subir meta] no lugar de [Continuar] (`celebration.js:54`); [Subir meta] só abre o formulário da meta do mês, nada é gravado | S7 | |
| C12 Cartões ricos: anel de progresso na Visão atual e "A receber" com [Caiu!] por linha (só `pending` do mês da Visão; cada botão abre o cartão de recebimento) | S6 (desenho) | S5 (`overview_receivables`), S4 (`rei.overview.receivables`) |
| C13 Acabamento: status "Responde na hora" (sem a bolinha), entrada suave das bolhas, divisor "Nova", campo de 1 linha que cresce, alt das fotos com data | S6 | |
| C14 Scanner de linguagem neutra | S8 | |
| Texto de Acordos ("O contador e o chat ainda não usam o prazo.") passa a dizer que o chat sugere o prazo como botão | S6 | |
| Atalho "Cadastrar pelo Rei" no menu rápido (`experience.js:36,42`) | S7 | S6 (gancho `openReiWith`) |
| Salário em Empresas e ajustes com [Editar] e [Remover] (D3) | S6 (tela) | S4 (rota `salary-source`) |
| "Nomes que o Rei conhece" com [Remover] e confirmação | S7 | S4 (rota `rei-alias`) |

Fora da 3.16.0 por regra (não é corte de escopo; dependem de decisão ou de dado novo não autorizado): meta pelo chat (C5), "hoje folga"/"me lembra" (C6), frequência adaptativa (C7), marcos de 25/50/75% com marca (C8), sazonalidade (C11), guardar frases não entendidas (C15), comissão separada (A11 completo, #91), diária por local, TI bruto e líquido, sequência e meses seguidos (sem marcas antes de 29/12), juntar ou renomear origens gravadas. O botão [Não sugerir mais esse local] do A7 entra pela D13 (seção 5.1).

## 4. Pagamentos do dia: regra exata dos horários (D5, D6, D7)

### 4.1 Itens

`rei_initiatives.payday_items(state)`: linhas de `state["ledger"]` com `status == "pending"`, `due_on == state["date"]`, `amount_cents > 0`, não canceladas, e sem `checked_today` (o cartão "não recebi" da lista "Esperando você" confirmado hoje continua tirando o item do dia, como na Rei 2). Agendados (`scheduled`) nunca entram (C1). O [Ainda não] não grava nada e por isso não tira o item (D6).

`rei_initiatives.payday_items(state, at)` (D14): só as linhas acima que já eram assim no instante `at` (um horário), isto é, com `rei_initiatives.pending_since(row) <= at`. Sem `at`, as de agora.

`rei_initiatives.pending_since(row)` (D14): desde quando a linha está como está. O lançamento não tem "atualizado em" e nada novo é gravado para isso; valem os dados que já existem: o mais novo entre o `created_at` da linha e o `changed_at` do retrato (`Store.snapshot`: o `created_at` da última ação não desfeita em `action_events` para o lançamento; toda mudança de valor, data, situação ou origem passa por `operations._ledger_change`, que registra a ação). Por isso uma linha que mudou depois do horário (data trocada para hoje, programado que virou a receber, recebido desfeito por correção) conta como nova a partir da mudança, mesmo que já fosse a receber de hoje antes: a mensagem espera o próximo horário e nunca sai antes (conservador). Horário ausente ou ilegível: `None`, e a linha não conta em horário nenhum (no dia seguinte é o vencido do bom dia). Limite conhecido: uma ação desfeita (Desfazer de 10 s) sai do `changed_at`; se a ação e o Desfazer ficarem dos dois lados de um horário, o estado nesses até 10 s não é visto.

### 4.2 Horários

- `PAYDAY_SLOTS = ("09", "13", "19")`, às 09:00, 13:00 e 19:00 de São Paulo (`domain.TZ`).
- `opening_at` = o `at` da marca `rei_initiative:<hoje>` (o bom dia de hoje). Sem bom dia hoje, não há payday: o primeiro acesso abre o dia antes.
- Um horário `S` é **elegível** quando: os Lembretes do Rei estão em `'all'`; `S` é o último horário já passado (`hora(S) <= agora`); `hora(S) > opening_at`; não existe a marca `rei_payday:base:<hoje>:<S>`; e `payday_items(state, at=hora(S))` não está vazio (D14: havia a receber de hoje já às `hora(S)`).
- D14: o a receber de hoje lançado (ou que passou a ser a receber de hoje) depois de `hora(S)` não deixa `S` elegível; ele espera o próximo horário. Lançado depois das 19:00: nenhuma mensagem hoje; no dia seguinte, ele é o vencido do bom dia (lembrete `receivable` da Rei 2). A mensagem de `S` lista só os itens de `payday_items(state, at=hora(S))` (texto, botões e `entry_ids` da marca); os que entraram depois vêm no horário seguinte.
- Horários anteriores ao último já passado nunca geram mensagem nem marca (app fechado: ao abrir, vale só o último horário, com o que já era a receber nele).
- Por isso: primeiro acesso antes das 9h → pagamentos às 9h; entre 9h e 13h → às 13h; entre 13h e 19h → às 19h (D7).
- **Primeiro acesso a partir das 19h** (`opening_at >= 19:00`, inclusive 19:00 em ponto): dentro da MESMA transação do `open_day`, logo depois da mensagem do bom dia, entra a mensagem dos pagamentos do horário `19` (se houver item que já era a receber de hoje às 19:00, D14, e os Lembretes estiverem em `'all'`; o lançado entre 19:00 e o primeiro acesso, ou depois dele, não gera mensagem hoje), com a marca `rei_payday:base:<hoje>:19`. As opções gravadas em `chat_options` são as da mensagem dos pagamentos, que já levam os botões do bom dia (`carry`, 4.4). A resposta de `/api/day-open` continua com `first`, `greeting`, `text` e `options` do bom dia e ganha `payday: {message_id, text, options}`.
- `rei.next_expiry_at` passa a incluir o próximo horário de hoje que ainda pode ficar elegível (maior que agora e que `opening_at`, com item agora e Lembretes em `'all'`; o que é a receber de hoje agora já o será no próximo horário, se não mudar).
- **Momento da marca `rei_payday`** (D14): a marca `rei_payday:base:<hoje>:<S>` e a mensagem nascem juntas, só quando `S` é elegível: na chamada de `POST /api/rei-payday` a partir de `hora(S)` (app aberto: na hora, pelo `next_expiry_at`; app fechado: ao abrir, ainda antes do próximo horário; com a conversa em andamento, até 2 min depois, seção 4.3) ou, no caso das 19h, dentro do `open_day`. Nunca antes de `hora(S)`, nunca por item lançado depois de `hora(S)` e nunca depois das 19h por item lançado depois das 19:00. `at` da marca = o instante da gravação; `entry_ids` = os itens de `payday_items(state, at=hora(S))`.

### 4.3 Quando não interrompe

`POST /api/rei-payday` não insere nada (e responde `created: false` com `retry_at` = agora + 2 min) quando: há rascunho vivo (`rei.draft.active`); a última mensagem do Rei tem cartão pendente sem resposta (um item `card` de `rei.waiting` com o id da última mensagem do Rei); ou a última mensagem da pessoa tem menos de 2 minutos. Elegibilidade e gravação acontecem sob `chat_lock` e `BEGIN IMMEDIATE` (duas chamadas ao mesmo tempo gravam uma mensagem e uma marca).

### 4.4 Mensagem e botões

- 1 item: "Hoje tem R$ 200,00 de Central Freela Exemplo para receber. Já caiu?" com [Já recebi] e [Ainda não].
- 2 ou mais: "Hoje tem 2 pagamentos para receber: R$ 200,00 de Central Freela Exemplo e R$ 150,00 de Bar Exemplo. Já caíram?" com [Recebi R$ 200,00 · Central Freela Exemplo], [Recebi R$ 150,00 · Bar Exemplo] e [Ainda não]. O nome no botão é cortado para o rótulo caber em 40 caracteres (`domain._clean_options`).
- Mesma empresa e mesmo valor: uma linha "2 × R$ 200,00 de Clínica Sol" e o botão [Ver na lista] (valor `#esperando-voce`, link de painel, 9.3), nunca dois botões iguais.
- Mais de 400 caracteres ou mais de 8 botões: "Hoje tem 5 pagamentos para receber, R$ 1.250,00 no total. Já caíram?" com os 3 primeiros botões, [Ver todos] (`#esperando-voce`) e [Ainda não].
- Valor de cada botão de recebimento: `rei_messages.received_value({"amount_cents", "source", "due_on"}, hoje)` ("recebi R$ 200,00 de Central Freela Exemplo previsto para 30/12"). Abre o cartão de recebimento com a data de hoje; nada é gravado sem Confirmar.
- [Ainda não]: valor `rei_messages.NOT_YET_VALUE` ("ainda não recebi"). Resposta do interpretador: "Certo, nada foi lançado." e, quando `rei.payday.next_slot` existe, " Pergunto de novo às 13h." ou " Pergunto de novo às 19h." (S1). Nada é gravado.
- `carry`: quando a última mensagem do Rei é o bom dia de hoje e os botões dele ainda valem (`reminder_buttons_valid`), a mensagem do payday leva primeiro os botões dela e depois os do bom dia, sem repetir valor: o [Já recebi] do vencido vira [Já recebi · <Nome> (DD/MM)] (data prevista do vencido); o [Ainda não] do bom dia e o do payday são o mesmo botão (mesmo valor, nada é gravado nos dois casos); os botões genéricos do bom dia ([Fazer um registro], [Só vim conferir], [Quanto falta?]) entram depois. Se passar de 8, a mensagem usa a forma compacta e, se ainda passar, saem os genéricos a partir do último. O mesmo vale no primeiro acesso depois das 19h.
- `rei_messages.payday_buttons_valid(state, reminders)`: os botões de uma mensagem de payday valem só enquanto o item ainda está nos `payday_items` (recebido ou removido, o botão sai; sem item, saem todos, inclusive [Ainda não]). Mesma forma de `reminder_buttons_valid`.
- Selo: item `payday` em `rei.waiting` enquanto a marca do último horário de hoje não tem `seen_at`, a mensagem está entre as visíveis e ainda há item. `POST /api/rei-seen {kind: "payday", message_id}` grava só `seen_at`, só se ainda não houver.
- "Sem lembretes" desliga tudo isso. Sem notificação no celular (#100).

## 5. Gravações (D1)

### 5.1 Chaves novas em `meta`

| Chave | Valor | Quando | Como |
| --- | --- | --- | --- |
| `rei_payday:base:<AAAA-MM-DD>:<09/13/19>` | `{"message_id", "entry_ids", "at", "seen_at": null, "user": null}` (`entry_ids`: os itens que já eram a receber de hoje no horário, D14) | POST `/api/rei-payday` a partir do horário, só com item que já era a receber nele, ou dentro do `open_day` (a partir das 19h, item a receber já às 19:00); seção 4.2 | `BEGIN IMMEDIATE` + `INSERT OR IGNORE`; a mensagem com `request_key` `payday:<dia>:<HH>`; depois só `seen_at` |
| `rei_alias:base:<place_key do termo>` | `{"alias", "target", "target_key", "workplace_id", "proposal_id", "created_at", "user": null, "removed_at": null, "history": []}` | no apply do cartão que traz `alias` | `INSERT OR IGNORE`; ativo nunca é sobrescrito; [Remover] e o Desfazer do lançamento que o ensinou gravam `removed_at`; ensinar de novo um removido reativa e guarda o anterior em `history` |
| `salary_source:base:<place_key>` | `{"name", "amount_cents", "pay_day", "proposal_id", "created_at", "user": null, "removed_at": null, "history": []}` | Confirmar do cartão de salário; [Editar] e [Remover] em Empresas e ajustes | criar: `INSERT`; editar ou reativar: guarda o anterior em `history`; Desfazer e [Remover]: `removed_at` |
| `rei_record:base:<AAAA-MM>` | `{"request_key", "text", "entry_id", "at", "user": null}` | na escrita que bate o recorde | `INSERT OR IGNORE` em `BEGIN IMMEDIATE`; a repetição do mesmo pedido devolve o mesmo `text` |
| `created_workplace_card:base:<proposal_id>` | `{"workplace_id", "category", "at", "user": null}` | Confirmar do cartão `workplace` (freela ou projeto) | `INSERT OR IGNORE` na mesma transação da linha de `workplaces`; fica depois do Desfazer (é registro) |
| `rei_place_off:base:<place_key do local>` (D13) | `{"place", "message_id", "created_at", "user": null, "removed_at": null, "history": []}` | toque em [Não sugerir mais esse local] (a mensagem "não sugerir mais <Local>" no `/api/chat`), na mesma transação da resposta; `message_id` = a mensagem da pessoa | `INSERT OR IGNORE`; marca ativa nunca é sobrescrita (o botão velho de outro aparelho não muda nada); [Voltar a sugerir] (`POST /api/rei-place-off`) grava `removed_at`; marcar de novo uma removida reativa e guarda a anterior em `history`. Local que não é de trabalho conhecido (cadastro de freela ou projeto, origem de trabalho no histórico ou já marcado): nada é gravado |

`<place_key>` é `operations.place_key` (minúsculas, sem acento, espaços simples). Nenhuma outra chave nova (a `rei_place_off` é da D13, autorizada depois da D1). As temporárias de controle que já existem (`chat_*`, `day_opening`, `opening_message:*`) continuam.

### 5.2 Outras gravações (tabelas que já existem)

- `proposals`: kind novo `workplace` (seção 7.4).
- `workplaces` e `client_agreements`: no Confirmar do cartão `workplace` (e do lançamento com `new_workplace`, como hoje), com as validações do formulário (`add_workplace` vira função compartilhada; prazo de 0 a 365, `earnings.py:546-554`).
- `action_events`: entidades novas `workplace_new` e `salary_new`, `request_key` = id da proposta (o toast do Desfazer aparece como nos lançamentos, `server.py:520`), `undo_until` de 10 s.
- `rei_initiative:<dia>` (Rei 2) ganha o campo `place_key` quando o lembrete é `idle_place`, na criação (`INSERT OR IGNORE`); nada muda em marcas já gravadas.
- Desfazer de `workplace_new`: se nada usa o cadastro (os mesmos testes de uso de `operations._remove_created_workplace`, sem chamar a função, que espera um lançamento), DELETE da linha de `workplaces` e da de `client_agreements` criadas por aquele cartão; em uso, recusa com "Esse cadastro já está em uso. Ajuste em Empresas e ajustes.".
- Desfazer de `salary_new`: `removed_at` (nunca DELETE).
- Nada é gravado em GET. `payment_checks` não ganha uso novo (D6).

### 5.3 [Não sugerir mais esse local] (D13)

- Autorizado pelo dono em 30/12/2026, 19h40 (D13). Era pendente de autorização (o nome provisório da chave era `rei_quiet_place`); a chave é `rei_place_off:base:<place_key>` (5.1).
- Botão: o terceiro do lembrete do local sem trabalho recente, depois de [Ver mensagem pronta] e [Agora não]; rótulo "Não sugerir mais esse local", valor `rei_messages.place_off_value(local)` ("não sugerir mais <Local>"). Na mensagem dos pagamentos do dia que leva os botões do bom dia (`carry`, 4.4), o rótulo ganha o nome ("Não sugerir mais · <Local>", até 40 caracteres).
- O servidor reconhece o valor (`rei_messages.place_off_request`) no `/api/chat` antes do interpretador, grava a marca na mesma transação da mensagem e responde, sem cartão e sem botões: "Certo, não vou mais sugerir <Local>. Para desfazer, vá em Empresas e ajustes, em “Locais que o Rei não sugere mais”." (já marcado: "<Local> já está fora das sugestões. Para desfazer, …"; local desconhecido: "Não achei esse local nos seus trabalhos. Nada foi gravado."). "Não sugerir mais esse local" escrito usa o local do bom dia de hoje (`place_key` da marca `rei_initiative:<hoje>`). O rascunho em andamento não muda.
- O local marcado nunca mais entra em `rei_initiatives.idle_places` (nem no lembrete, nem na validade dos botões do bom dia), por `state.places_off`.

## 6. Interfaces Python

Os stubs estão no repositório (importam e rodam, sem mudar comportamento: valores neutros, ninguém de fora chama ainda). As assinaturas são conferidas por `tests/test_rei3_contratos.py`; mudar uma assinatura exige atualizar este arquivo e o teste.

### 6.1 `chat_rules.py` (S1)

```python
interpret(text, state, draft=None)            # assinatura igual (chat_rules.py:3614)
asks_progress(text) -> bool                   # "quanto falta?", "como estou na meta?", "como tá minha meta?", "meta batida?" e parecidas; nunca "lança 200"
draft_summary(draft, state) -> str | None     # "R$ 200,00 da Central Freela Exemplo"; None sem valor e sem origem
half_draft_text(draft, state) -> str | None   # "Aquele lançamento de R$ 200,00 da Central Freela Exemplo ficou pela metade. Quer terminar?"
resume_draft(draft, state) -> dict            # o mesmo formato de interpret: refaz a pergunta em aberto do rascunho
OTHER_COMPANY = "Outra empresa"; OTHER_PLACE = "Outro local"; OTHER_CLIENT = "Outro cliente"; OTHER_VALUE = "outra"
RESUME_VALUE = "terminar o lançamento"; DROP_HALF_VALUE = "descartar o lançamento"
```
- Rascunho pela metade (C3): `rei.half_draft` aparece quando há `chat_draft` parado há mais de 30 min (DRAFT_IDLE), gravado hoje (data de São Paulo de `chat_draft_at`), com valor ou origem, sem rascunho ativo e sem cartão esperando; some à meia-noite. O cliente mostra o texto com [Terminar] (`RESUME_VALUE`) e [Descartar] (`DROP_HALF_VALUE`), sem gravar mensagem. No `/api/chat`, `RESUME_VALUE` com esse rascunho o reativa (grava `chat_draft_at` de novo) e responde `resume_draft`; `DROP_HALF_VALUE` apaga o rascunho e responde "Certo, deixei de lado. Nada foi lançado."; sem rascunho parado, os dois respondem "Não há lançamento pela metade agora." Qualquer outra mensagem segue como hoje (aviso `STALE_DRAFT_NOTE` e leitura do zero).
- "Outra empresa": sempre o último botão de toda lista de cadastros, no máximo 8 botões no total (até 7 nomes). Digitar "outra" ou "outro" resolve o botão.
- Ajuda em níveis: o nível vem de `state["messages"]` (respostas "não entendi" seguidas do Rei), sem relógio e sem gravar.
- `asks_progress` é usada pelo `rei_state` (S4) para a Visão atual; precisa ser pura e rápida.
- Textos "Editar" → "Corrigir" (seção 8).

### 6.2 `rei_names.py` (S2, novo, puro)

```python
RESERVED = frozenset({...})                    # palavras que nunca são nome nem apelido ("outra", "hoje", "recebi", ...)
sources_from_state(state) -> [{"name": str, "key": str, "category": "freelance"|"project"|"salary", "origin": "cadastro"|"historico"}]
resolve(term, sources, aliases) -> {"kind": "exact"|"alias"|"prefix"|"approx"|"ambiguous"|"none",
                                    "match": {"name", "key", "category", "origin"} | None,
                                    "candidates": [{"name", "key", "category", "origin"}]}
alias_ok(term) -> bool                         # mínimo 3 letras, sem dígito, fora de RESERVED
```
- Damerau OSA: 0 erro até 4 letras, 1 erro de 5 a 8, 2 a partir de 9 (D9). Aproximado (`approx`) nunca vai direto ao cartão. Nome exato vence apelido; apelido vence prefixo.
- `key` = `operations.place_key`; paridade com `chat_rules._key` e `rei_initiatives._place_key` testada.
- O tipo vem de `workplaces` (cadastro) e, para nomes que só existem no histórico, da maioria das linhas não canceladas daquela origem; nome só com salário tem `category: "salary"` (C6).
- `aliases` é `state["aliases"]` (seção 7.1).

### 6.3 `rei_cadastro.py` (S2, novo, puro)

```python
NAME_LIMIT = 100; TERM_MAX_DAYS = 365
check_name(name, category, state) -> {"ok": bool, "reason": None|"empty"|"reserved"|"too_long"|"same_type"|"other_type"|"history_other_type"|"similar",
                                      "message": str, "match": {"name", "key", "category", "origin"} | None}
check_rate(mode, text) -> {"ok": bool, "cents": int | None, "message": str}   # por hora: obrigatório e > 0; fixo aceita "varia" (0)
check_term(days) -> {"ok": bool, "days": int | None, "message": str}          # 0 a 365; None = [Pular]
check_salary(amount_text, pay_day) -> {"ok": bool, "cents": int | None, "pay_day": int | None, "message": str}   # dia 1 a 31; "varia" = None
summary(payload) -> str                         # texto do cartão kind 'workplace' (espelhado em presentation.js pela S6)
```
- Mensagens iguais às do formulário (`domain.add_workplace`: "Já existe um cadastro chamado “X”. Cada nome tem um tipo só; use outro nome.") e rótulos de forma iguais a `clients.pay_label`.
- Sem máquina de perguntas: as perguntas são do `chat_rules` (rascunho `cadastro`, etapas `mode` e `rate` de hoje, `chat_rules.py:2663-2681`).

### 6.4 `rei_habits.py` (S3, novo, puro)

```python
MIN_AMOUNT_SAMPLES = 2
compute(state, source) -> {"amount_cents": int | None, "amount_samples": int, "term_days": int | None, "term_from": "acordo"|"historico"|None}
ticket(state) -> int | None                     # média por trabalho de insights.js (average_cents): paridade com turns_remaining = ceil(gap_cents / ticket)
like_entries(state, day, source_key=None) -> [row]   # trabalhos não cancelados de freela ou projeto com data de trabalho = day (para "igual ao de sexta passada")
last_weekday(today, weekday) -> "AAAA-MM-DD"    # o último <dia da semana> estritamente antes de today (0 = segunda)
```
- Valor de costume: o valor mais frequente entre os trabalhos da origem (mesma seleção de `worked` em `insights.js:11`, sem os lotes), com pelo menos 2 ocorrências; empate, o mais recente. 1 amostra não gera botão.
- Prazo de costume: o acordo do cliente (`payment_days`) vence; sem acordo, a regra de `payment_days` de `insights.js:17-24` (paridade em `.cjs`).
- "Igual ao de sexta passada" (regra da S0, conservadora): copia só origem e valor de UM trabalho; a situação (recebido, a receber, agendado) e a data sempre são perguntadas; trabalho por hora ou da RT166 não copia valor (pergunta as horas ou manda para o contador/comandas); 0 trabalhos → "Não achei trabalho em DD/MM."; 2 ou mais → "Qual deles?" com botões. O cartão leva a nota "Copiei de <Origem> · DD/MM.".

### 6.5 `rei_voice.py` (S3, novo, puro)

```python
KINDS = ("greeting", "progress", "near", "done", "nudge", "record", "first_place", "comeback", "who")
EMOJI = {...}                                    # por kind; só progress, near, done, record e comeback têm emoji
pick(kind, day, ctx=None, salt="") -> str        # sorteio estável por (day, kind, salt); não repete o mesmo texto em 7 dias seguidos
near_goal(state) -> bool                         # "quase lá": recebido >= 90% da meta do mês ou falta 1 turno pelo ticket; sem marca
```
- No máximo 1 emoji por mensagem, nunca em cartão. Até 400 caracteres com nome de 48. Sem relógio: o dia vem do retrato.

### 6.6 `rei_initiatives.py` (S5)

```python
REMINDER_KINDS = ("receivable", "missing_shift", "idle_place")   # ordem = prioridade no bom dia (D4 da Rei 2)
PAYDAY_SLOTS = ("09", "13", "19")
IDLE_PLACE_FROM = "2027-01-08"
payday_items(state, at=None) -> [row]                     # D14: at = horário; só o que já era a receber nele
pending_since(row) -> datetime | None                     # D14: max(created_at, changed_at); ilegível ou ausente: None
payday_schedule(day, opening_at, now, done_slots, has_items, reminders, slot_has_items=None) -> {"slot": "09"|"13"|"19"|None, "due": bool,
                                                                          "next_slot": "13"|"19"|None, "next_at": datetime | None,
                                                                          "after_last": bool}
idle_place(state, recent_place_keys) -> {"kind": "idle_place", "place", "place_key", "last_work_on", "median_days", "idle_days"} | None
opening_reminder(state, reminders="all", recent_place_keys=()) -> dict | None   # assinatura ganha o 3º parâmetro com padrão
```
- `payday_schedule` é a seção 4.2 em função pura (relógio e marcas vêm de fora; `after_last` = primeiro acesso a partir das 19h). `has_items`: há item agora (vale para `next_slot`); `slot_has_items` (D14): havia item já no último horário passado (vale para `due`); `None` = o mesmo que `has_items`.
- `idle_place` (A7, regra da S0, conservadora; só a partir de 08/01/2027): local de freela ou projeto com pelo menos 3 datas de trabalho distintas (não canceladas, até hoje); mediana dos intervalos `m` (dias); sem trabalho há `idle >= max(2*m, 14)` dias; último trabalho há no máximo 120 dias; nenhuma agenda ou lançamento futuro desse local; fora de `recent_place_keys` (os sugeridos nos últimos 7 dias, das marcas `rei_initiative:*`). Entre vários, o de maior `idle/m`; empate, pelo nome. Prioridade depois do vencido e do turno que faltou. Com Lembretes em `'off'`, nunca.
- Texto (S5): "Faz {idle} dias sem trabalho em {Local}; você costuma ir a cada {m} dias. Quer uma mensagem pronta para mandar para lá?" com [Ver mensagem pronta] (valor "mensagem pronta para {Local}"), [Agora não] (valor "agora não", nada é gravado) e, pela D13, [Não sugerir mais esse local] (valor "não sugerir mais {Local}", seção 5.3). O app não envia nada.
- D13: `idle_places` deixa de fora os locais de `state.places_off` (marcas `rei_place_off:base:*` ativas).

### 6.7 `rei_messages.py` (S5; único dono do texto do bom dia)

```python
compose_day(state, hour, reminders="all", recent_place_keys=())   # 4º parâmetro com padrão; o retorno ganha "lines" (até 3 bolhas)
compose_payday(state, slot, carry=None) -> {"reply": str, "options": [{"label", "value"}], "entry_ids": [str]} | None   # D14: itens de payday_items(state, at=hora(slot))
payday_buttons_valid(state, reminders) -> [{"label", "value"}]
place_message(place) -> str                    # mensagem pronta do A7, neutra, sem valores
overview_receivables(state, month) -> [{"entry_id", "label", "value", "aria"}]   # C12: até 5 "a receber" do mês, botão [Caiu!]
PANEL_LINK = "#esperando-voce"
```
- Os parâmetros novos de `compose_day` e `opening_reminder` exigem atualizar as duas assinaturas conferidas em `tests/test_rei2_contratos.py` (a S5 faz, no mesmo commit).
- `compose_day` continua devolvendo `greeting`, `reply`, `options` e `initiative`; `initiative` ganha `place_key` com o `idle_place`. Os itens de hoje NÃO entram no bom dia (D7).
- "Editar" → "Corrigir" em `rei_messages.py:50` (docstring).

### 6.8 `rei_events.py` (S5)

```python
extras(store, before, state, request=None, moment=None) -> {"kind": "record"|"first_place"|"comeback", "text": str} | None
RouteWatch.extra                                # preenchido por settle(), ao lado de result
```
- No máximo 1 frase por escrita (recorde > primeiro local > volta); a tela da meta do mês (3.14.0) continua e vem primeiro.
- Recorde: recebido de freela do mês corrente (mesma base de `month_record`, `insights.js:62`) passa o maior dos meses anteriores concluídos, com pelo menos 3 meses anteriores com recebido, e antes da escrita não passava; previsto nunca conta; 1 vez por mês (`rei_record`); repetição do mesmo pedido = mesma frase.
- Primeiro trabalho num local: a escrita cria o primeiro lançamento não cancelado de freela ou projeto de uma origem. Sem marca.
- Volta depois de parado (regra da S0, conservadora): a escrita cria um trabalho de freela ou projeto e o trabalho anterior mais recente (com pelo menos 3 no histórico) era de 21 dias ou mais antes; a frase não fala do tempo parado (sem culpa). Sem marca.

### 6.9 `rei_state.py` (S4)

```python
WAITING_KINDS = ("question", "card", "initiative", "payday")
REMINDER_KINDS = ("receivable", "missing_shift", "idle_place")      # igual a rei_initiatives.REMINDER_KINDS
PAYDAY_PREFIX = "rei_payday:base:"; ALIAS_PREFIX = "rei_alias:base:"; SALARY_PREFIX = "salary_source:base:"
RECORD_PREFIX = "rei_record:base:"; CREATED_CARD_PREFIX = "created_workplace_card:base:"
PLACE_OFF_PREFIX = "rei_place_off:base:"       # D13
VALUE_KINDS = ("payment", "pending", "scheduled", "receive", "cancel_entry", "tickets", "ticket_delete", "close")
neutral_rei(reminders="all")                   # ganha payday, overview e half_draft (seção 7.2)
```

## 7. Estado que o servidor devolve (S4)

### 7.1 Raiz

```
state.aliases        = [{"key", "alias", "target", "target_key", "workplace_id", "created_at"}]   // só ativos
state.salary_sources = [{"key", "name", "amount_cents", "pay_day", "created_at"}]                // só ativos
state.places_off     = [{"key", "place", "created_at"}]                                           // D13, só ativos
```

### 7.2 `state.rei` (campos novos; os da Rei 2 continuam)

```
rei.payday = {"date": "AAAA-MM-DD", "slot": "09"|"13"|"19"|null, "due": bool, "next_slot": "13"|"19"|null,
              "next_at": ISO|null, "items": [entry_id], "message_id": int|null, "seen": bool}
rei.overview = {"message_id": int, "month": "AAAA-MM", "reason": "confirmed"|"question",
                "receivables": [{"entry_id", "label", "value", "aria"}]} | null
rei.half_draft = {"text": str, "since": ISO} | null
rei.waiting.items[].kind inclui "payday"
rei.next_expiry_at inclui o próximo horário do payday (4.2)
```
- `rei.overview` (D4): a última mensagem do Rei (sem as de sistema do painel) quando (i) é o cartão de uma proposta confirmada de `VALUE_KINDS`, com `month` = mês da meta do lançamento (data do recebimento; data prevista no a receber e no agendado; `entry_date` no cancelamento; mês de hoje em comandas e turno), ou (ii) responde a uma mensagem da pessoa com `chat_rules.asks_progress(texto)` verdadeiro, com `month` = `state.month`. Cadastro avulso (kind `workplace`) não mostra. Derivado, nada é gravado.
- `rei.overview.receivables` vem de `rei_messages.overview_receivables(state, month)`.

### 7.3 Rotas

- `POST /api/rei-payday {request_key}` → `{"created": bool, "message_id"?: int, "retry_at"?: ISO, "state"}`. Sob `chat_lock`; relógio injetável nos testes; nunca grava fora da seção 4; `request_key` obrigatória (1 a 100), não gravada.
- `POST /api/rei-seen` ganha `kind: "payday"` (`message_id` obrigatório; grava só `seen_at`).
- `POST /api/rei-alias {key, request_key}` → `{"ok": true, "state"}`: grava `removed_at` no apelido ativo; sem apelido, nada muda.
- `POST /api/rei-place-off {key, request_key}` → `{"ok": true, "state"}` (D13): grava `removed_at` na marca ativa ([Voltar a sugerir]); sem marca ativa, nada muda. A marca nasce no `/api/chat` (5.3).
- `POST /api/salary-source {action: "edit"|"remove", key, amount?, pay_day?, request_key}` → `{"ok": true, "state"}`; `edit` guarda o anterior em `history`.
- `/api/day-open` ganha `payday` na resposta só no caso da seção 4.2 (a partir das 19h).
- `/api/apply`, `/api/proposal-edit`, `/api/action` (Desfazer) e `/api/discard` aceitam o kind `workplace` e as entidades novas.
- Respostas de escrita com frase extra: `"rei_extra": {"kind", "text"}` ao lado de `"celebrate"` (que não muda de formato, por causa dos testes da 3.14.0). O plano chamava isso de `celebrate.extra`.
- `allowed_files`: sem arquivo novo em `static/` previsto; se uma fatia criar, entrega o trecho à S4.

### 7.4 Proposta kind `workplace`

```
{"kind": "workplace", "category": "freelance"|"project"|"salary", "name": str,
 "mode": "hourly"|"fixed"|null, "amount": "80.00",        // salário: mode null e amount = valor do mês ("0.00" = varia)
 "payment_days": int|null,                                   // freela/projeto; null = [Pular]
 "pay_day": int|null}                                        // só salário, 1 a 31; null = varia
```
- Kinds com lançamento (`payment`, `pending`, `scheduled`, `receive`) podem levar `alias: {"term", "target", "target_key", "workplace_id"}` (D9) e `new_workplace` ganha `payment_days` opcional (D2).
- `edit_proposal` (Corrigir) aceita nome, tipo, forma, valor, prazo e dia; mudar a origem tira o `alias`.

## 8. "Editar" → "Corrigir"

O botão do cartão do chat passa a "Corrigir" e o cartão passa a "Lançamento" com [Confirmar] [Corrigir] e o link "Descartar" (o "Cancelar" de hoje, mesma confirmação). Mudam juntos todos os textos que mandam "tocar em Editar" no cartão:

| Onde (em `dd89b60`) | Dono |
| --- | --- |
| `chat_rules.py:2068`, `:2085`, `:2211`, `:2222`, `:2224` ("toque em Editar") e `:3252` ("toque em “Editar” no cartão e depois em “Confirmar lançamento”") | S1 |
| `domain.py:1161` (mensagem de erro) e `domain.py:1585` (comentário) | S4 |
| `rei_messages.py:50` (docstring) | S5 |
| `static/assistant.js:188` e `:207` (botões do cartão) e o título "Novo recebimento" | S6 |
| `static/landing.html:99` (chips da demonstração do cartão) | S6 |

Ficam como estão: os "Editar" de listas e cadastros (`central.js`, `earnings.js` "Editar acordo") e o [Editar] do salário em Empresas e ajustes (D3), que não são o cartão do chat. `tests/test_rei3_textos.py` (S8) reprova "toque em Editar" e "“Editar”" em textos do Rei.

## 9. Cliente

### 9.1 `static/rei-sync.js` (S6)

- A cada estado aplicado: se `state.rei.payday.due` é verdadeiro, `POST /api/rei-payday` uma vez por `(date, slot)` por aba; com `retry_at`, nova tentativa nesse instante; a resposta passa por `ReiSync.apply(next, 'payday')`.
- `ReiSync.ORIGINS` ganha `'payday'` (sem frase, reação de recebimento ou confete, como `'poll'`).
- Sem ReiSync (fallback de `app.js`), o intervalo de 60 s e o `visibilitychange` fazem a mesma conferência.

### 9.2 `static/assistant.js` e `static/app.js` (S6)

```js
window.openReiWith(text, {send=true}={})   // abre o Rei e envia (ou só preenche) o texto; gancho para a S7 ("cadastrar empresa")
```
- Visão atual e "✓ Lançado. Meta de <mês>: R$ X de R$ Y" só na mensagem `rei.overview.message_id`, com o anel e as linhas [Caiu!]. Números do retrato oficial (`monthly_cycles` do mês da Visão).
- `rei_extra.text` aparece numa linha da bolha "✓ Lançado" (no chat) ou no aviso (no painel). Nunca gravado.
- `rei.half_draft`: aviso no fim da conversa com [Terminar] e [Descartar], não gravado.
- Bom dia em até 3 bolhas (`\n` separa), com "digitando" só na primeira exibição; com movimento reduzido, sem animação.
- Som curto ao Confirmar só com Sons ligado (padrão desligado).

### 9.3 Opções que são link de painel

Um botão cujo `value` começa com `#` não é enviado ao chat: o cliente navega. Único valor nesta versão: `#esperando-voce` (abre "Esperando você"). `domain._clean_options` aceita o valor (até 40 caracteres).

### 9.4 `static/presentation.js` (S6)

`MetaPresentation.workplaceCardSummary(payload)`: espelho de `rei_cadastro.summary` (paridade em `tests/test_rei3_resumo.cjs`).

### 9.5 Telas (S7)

- "Nomes que o Rei conhece" em Ajustes, de `state.aliases`, com [Remover] e confirmação (`POST /api/rei-alias`). Lista só ativos.
- "Locais que o Rei não sugere mais" (D13) logo depois, de `state.places_off`, com [Voltar a sugerir] sem confirmação (`POST /api/rei-place-off`; nenhum lançamento muda e o próprio lembrete marca de novo). A seção só aparece com algum local na lista (ou logo depois de esvaziá-la na página, com o aviso).
- "Lembretes do Rei": o texto cita o bom dia, os pagamentos do dia (9h, 13h e 19h) e o local sem trabalho recente.
- `celebration.js:54` (C9): [Manter meta] fecha; [Subir meta] fecha e chama `openMonthlyGoal(month)`. Nada é gravado.
- Menu rápido (`experience.js`): "Cadastrar pelo Rei" chama `openReiWith('cadastrar empresa')`.

## 10. Testes de contrato e de dados

- `tests/test_rei3_contratos.py` (S0): módulos e assinaturas desta seção 6, constantes, chaves da seção 5, `action_events.entity` sem CHECK e a §6 de `docs/rei2/contratos.md` com as chaves novas.
- Teste obrigatório (S4): todas as rotas sobre um banco fictício, com a tabela `meta` antes e depois; só podem aparecer as chaves da seção 5.1, as da Rei 2 e as temporárias que já existiam; `ledger`, `workplaces` e agenda iguais, exceto o confirmado. GET não muda `version`.
- Payday (S4 + S5): 08:59 não cria; 09:00 cria 1 (com bom dia antes das 9h); bom dia às 10h não cria às 10h01 e cria às 13h; bom dia às 19h30 cria logo depois do bom dia, com os botões do vencido; 2 chamadas simultâneas criam 1; às 20h só o das 19h; sem item, não cria; "Sem lembretes", não cria; rascunho vivo, não cria e devolve `retry_at`; [Ainda não] às 13h não grava nada e o item volta às 19h. D14: lançado às 10h não cria às 10h e cria às 13h; lançado às 13h30 espera as 19h; lançado às 20h não cria nada hoje e é o vencido do bom dia seguinte; primeiro acesso às 19h30 só com o que já era a receber às 19:00 (o lançado às 19h10 ou às 19h40 não cria); app fechado vale o que era a receber no último horário; outro aparelho segue o servidor; data trocada para hoje conta a partir da troca (`OnlyWhatWasPendingAtTheSlotTest`, `PendingAtTheSlotTest`).

## 11. Divergências entre o plano e o código 3.15.0 (achadas pela S0)

1. `action_events.entity` não tem CHECK (`operations.py:34`): as entidades novas cabem sem migração (o plano pedia essa conferência antes da S0).
2. O plano usava `created_workplace_card:<proposal_id>`; pela D1 (segmento `base`), a chave é `created_workplace_card:base:<proposal_id>`.
3. O plano usava `celebrate.extra`; o contrato usa a chave irmã `rei_extra`, para não mudar o formato de `celebrate` da 3.14.0.
4. D6 e D7 do dono diferem da recomendação do plano: o [Ainda não] não segura o item no dia e os itens de hoje não entram no bom dia (seção 4).
5. O plano mandava cortar A6 ("igual ao de sexta"), A7, C3, C9, C12 e "volta depois de parado"; pela D11 todos entram (seção 3.3).
6. `[Não sugerir mais esse local]` (A7) precisava de chave fora da D1; autorizado pela D13 (5.1 e 5.3).
7. O dono da `rei_events.py` passa a ser a S5 (na Rei 2 era a S4 da época).
8. O registro da 3.15.0 publicada (`deploy/versao-3.15.0/publicacao.json`, cópia exata do registro da publicação, gravado pela S0) é a base que o `tests/test_deploy_3160.py` (S8) lê para o commit publicado, como o `tests/test_deploy_3150.py` lê o da 3.14.0.

Números de linha conferidos em `dd89b60`; cada fatia confere de novo no próprio código antes de editar.
