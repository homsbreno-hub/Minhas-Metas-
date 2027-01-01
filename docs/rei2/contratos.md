# Rei 2 (3.15.0): contratos entre fatias

Única fonte de verdade das fatias da Rei 2. Escrito pela S0 (coordenação) em 29/12/2026, sobre o código da main **3.14.0** (`81e1277`), a partir da seção 1 do plano técnico (escrito sobre a 3.13.0). Quando o plano e este arquivo divergirem, vale este arquivo; quando este arquivo e o código divergirem, pare e avise a coordenação.

Regras que valem para todas as fatias: previsto nunca vira recebido; números só do cálculo oficial (`calculations.goal_totals`, `monthly_goals.monthly_state`); nenhuma regra de negócio inventada (dúvida que mude resultado financeiro: pare e relate); nenhuma tabela nova e nenhuma chave nova além de `rei_initiative:*`, `rei_missed_shown:*` e `rei_reminders` (mais `rei_celebrated:*`, que já existe); nunca alterar `ledger`, `proposals` ou `messages.text` existentes; textos em português do Brasil, neutros de gênero (o Rei pode falar de si no masculino), sem os sinais de "aproximadamente" (til e duplo til); repositório público, só dados fictícios nos testes; o código roda em Python 3.9 (local) e 3.13 (CI e hospedagem).

## 0. Versão, base e calendário

- Versão: **3.15.0** (o plano dizia 3.16.0). A 3.14.0 são os confetes (o plano dizia 3.15.0). O Histórico (#76) não entra.
- Plano A de base: a main já tem 3.13.0, 3.13.1 e 3.14.0. Não há tags; as bases são SHAs:

| Nome | Commit | O que é |
| --- | --- | --- |
| `BASE_313` | `ddd210e509d11a799b131b9963974624c3ed5f55` | merge do PR #97 (3.13.0) |
| `BASE_3131` | `c0d5af5edd4150c0a1f2ff07dee9f487259687f5` | merge do PR #98 (3.13.1) |
| `BASE_314` | `81e12773e936b877ac61e91879bac76433684044` | merge do PR #99 (3.14.0, confetes); `feat/rei2` parte daqui |

- `REI2_DEPLOY_MONTH = "2027-01"` (em `rei_initiatives.py`). A primeira tela de mês não batido possível é em fevereiro de 2027.
- Antes de começar e antes de cada rebase: `git diff 81e1277..feat/rei2 --stat` e confira se algum arquivo da sua fatia mudou.
- Branch de integração `feat/rei2`; cada fatia em `feat/rei2-sN`, com PR para `feat/rei2`. Ninguém publica, faz push para main ou abre PR para main: o plano de deploy vai ao dono antes (D8).
- `CHANGELOG.md` e `docs/registro-de-erros.md`: só a integração edita. Cada fatia entrega no relatório os textos dela.

## 0.1 Decisões do dono (todas aprovadas; não perguntar de novo)

- **D1** O selo conta só os cartões de Confirmar válidos de hoje e o da última mensagem do Rei.
- **D2** Sim: "lido" (`seen_at`) dentro da marca `rei_initiative:AAAA-MM-DD` (atualiza só esse campo, só se ainda não houver).
- **D3** Sim: chave nova `rei_reminders`, só acréscimo. Sem a chave, vale `'all'`. Decisão do dono de 30/12/2026: só duas opções, `'all'` ("Todos") e `'off'` ("Sem lembretes"); o bom dia sempre aparece e `'off'` tira só o lembrete de pendência. O valor antigo `'opening_only'` ("Só o bom dia", nunca publicado) gravado num banco de teste é lido como `'off'`, sem reescrever a linha; o `POST` com ele responde 400.
- **D4** O bom dia é a única iniciativa do dia, com no máximo 1 lembrete. Prioridade: o bom dia; depois o recebimento previsto vencido; depois o turno que faltou lançar.
- **D5** Sim: falta = max(0, meta − recebido), com o a receber à parte.
- **D6** Sim: o bom dia mostra os números atuais enquanto for a última mensagem do Rei; depois vira retrato com a nota "valores de HH:MM".
- **D7** Sim: mês encerrado usa os números do retrato do encerramento (`monthly_closed:AAAA-MM`).
- **D8** O plano de deploy vai ao dono antes. Nenhuma fatia publica nada.
- [Manter meta] só fecha a tela e grava só a marca `rei_missed_shown:AAAA-MM`.
- Pedido do dono: o selo mostra o número do que o Rei pergunta, e "o Rei precisa estar sempre 100% integrado com o que acontece na plataforma em tempo real".
- A 3.14.0 já troca o aviso do "Recebi" por "Meta de <mês> batida." quando o recebido alcança a meta (`static/central.js:37-41`). Esse comportamento fica.

## 1. Arquivos por fatia (dono exclusivo)

| Fatia | Arquivos |
| --- | --- |
| S0 coordenação | `docs/rei2/contratos.md`; os stubs abaixo até a fatia dona assumir; `tests/test_rei2_contratos.py`, `tests/test_rei2_contratos.cjs`; `tests/fixtures/rei2_corpus.json` (cópia do corpus rei2-corpus-2, 53 casos) |
| S1a linguagem | `rei_language.py`, `tests/test_rei2_linguagem.py` |
| S1b interpretador | `chat_rules.py` (único dono), `tests/test_rei2_corpus.py` |
| S2 estado e servidor | `rei_state.py`, `domain.py`, `server.py`, `cloud_app.py` (só se precisar liberar rota), `tests/test_rei2_estado.py`. **`server.py` e `domain.py` são só da S2**: S5, S6 e S7 entregam os trechos de `allowed_files` (e de `cloud_app.py`, se houver) até 31/12, 12h |
| S3 iniciativas | `rei_messages.py`, `rei_initiatives.py`, `tests/test_rei2_iniciativas.py`, `tests/test_rei2_paridade_agenda.cjs` |
| S4 comemoração nas rotas | `rei_events.py` (da 3.14.0, estendido; as funções existentes ficam), `tests/test_rei2_comemoracao_rotas.py` |
| S5 tempo real no cliente | `static/rei-sync.js`, `static/app.js`, `static/central.js`, `static/monthly.js`, `static/general.js`, `static/earnings.js`, `static/emotion.js` (só o repasse de origin; a 3.14.0 já está na base), `static/index.html` (só as tags `<script>`), `tests/test_rei2_sync.cjs`, `tests/browser/rei-realtime.cjs` |
| S6 conversa e selo | `static/assistant.js`, CSS do chat (`static/experience.css` ou um `static/rei.css` novo), `static/index.html` (só `aria-relevant` de `#messages`), `tests/test_rei2_conversa.cjs`, `tests/browser/rei-conversa.cjs`, `tests/browser/rei-badge.cjs` (reescrito para contar) |
| S7 mês não batido e lembretes | `static/rei-screens.js`, `static/rei-screens.css`, `tests/browser/rei-mes-nao-batido.cjs`. Não mexe em `emotion.js`: a seção "Lembretes do Rei" é montada pelo `rei-screens.js` dentro de `.experience-settings` |
| S8 varredura neutra | `tests/test_linguagem_neutra.py` e textos de `landing.html`, `index.html` (texto), `emotion.js` (texto), `insights.js`, `work.js`, `display-mode.js`, e-mails. Para `assistant.js`, `central.js`, `chat_rules.py` e `rei_messages.py`, entrega a lista ao dono do arquivo |
| S9 testes e revisão | fixture (já copiado pela S0), montagem do fixture (`contexto.ledger_extra`), `tests/browser/rei-*.cjs` junto das fatias, planilha de mutações |
| Integração | `CHANGELOG.md`, `docs/registro-de-erros.md`, `deploy/versao-3.15.0/*` (lista de arquivos com os módulos novos: `rei_state.py`, `rei_messages.py`, `rei_initiatives.py`, `rei_language.py`, `static/rei-sync.js`, `static/rei-screens.js`, `static/rei-screens.css` e, se existir, `static/rei.css`) |

Ordem de integração em `feat/rei2`: S2 → S3 → S4 → S1b → S5 → S6 → S7 → S8 → revisão.

## 2. Estado que o servidor devolve (S2)

Os campos novos ficam em `state.rei` e na raiz; os existentes continuam iguais (o único ajuste é o filtro de `chat_options`, abaixo).

```
state.version      = "v1:<16 hex>"                  // 2.2
state.generated_at = "2026-12-29T09:00:00.123456-03:00"   // ISO com microssegundos e fuso de São Paulo, gravado ANTES do primeiro SELECT
state.rei = {
  waiting:  {count: int, items: [{kind: "question"|"card"|"initiative", message_id: int, proposal_id?: str}]},
  draft:    {active: bool, asked_message_id: int|null, field: str|null},   // sem o conteúdo do rascunho
  initiative: {date: "AAAA-MM-DD", kind: "opening", message_id: int, reminder_kind: "receivable"|"missing_shift"|null,
               seen: bool, visible: bool} | null,
  due:      {missed_month: {month: "AAAA-MM", target_cents: int, received_cents: int, source: "retrato"|"ciclo"} | null},
  live_message: {message_id: int, text: str} | null,  // P2/D6: bom dia recomposto, só enquanto for a última mensagem do Rei
  as_of:    {"<message_id>": "HH:MM"},               // P3: mensagens do Rei com "R$" anteriores à última mudança financeira
  cards:    {"<proposal_id>": {stale: true, reason: "entry_changed"|"entry_closed"}},   // P7/P8
  reminders: "all"|"off",                            // D3: valor de rei_reminders; sem a chave, "all"; "opening_only" antigo vem "off"
  next_expiry_at: ISO | null                          // próximo instante em que um campo que depende do relógio muda
}
state.chat_memory = {source: str, source_key: str, date: "AAAA-MM-DD", amount_cents: int, at: ISO} | null
```

- Onde: `rei_state.enrich(state, db, now)` é chamada uma única vez no fim de `Store.snapshot` (`domain.py:216-353`), com a conexão da mesma transação de leitura. Hoje o retrato usa duas conexões: a principal (`domain.py:221-333`, já com `BEGIN`) e uma segunda só para `payment_checks` (`domain.py:337-338`). A S2 junta as duas numa transação só.
- `chat_memory` (para "mesmo lugar"): só o servidor calcula, a partir do último lançamento confirmado pelo chat, e só até `DRAFT_IDLE` (30 min, `domain.py:22`) depois dele; depois, null. `source_key` é `operations.place_key(source)`. `chat_rules.interpret` continua pura: lê `state.chat_memory`, sem relógio.
- `next_expiry_at`: o menor entre a expiração do rascunho (`chat_draft_at` + DRAFT_IDLE), a do bom dia (`created_at` + `OPENING_VISIBLE`, 10 h, `domain.py:21`), a de `chat_options`, o fim de `chat_memory` e a meia-noite de São Paulo. O cliente agenda `ReiSync.refreshNow('expiry')` para esse instante.
- `chat_options` passa a ser omitido (lista vazia, como hoje) em três casos (P5): o dia gravado junto com as opções é diferente de hoje; as opções vêm de um rascunho (`draft_bound`) que expirou ou foi descartado; a mensagem que trouxe as opções já não é a última (já acontece hoje, `domain.py:343-348`).
- `rei.initiative.seen`: verdadeiro quando a marca `rei_initiative:<hoje>` tem `seen_at` (D2). `visible`: o bom dia ainda está dentro de `OPENING_VISIBLE`.
- `rei.due.missed_month`: de `rei_initiatives.missed_month(state, shown_months)` (S3), com `shown_months` lido das marcas `rei_missed_shown:*`.
- `rei.live_message.text`: de `rei_messages.compose_opening_live(state)` (S3). Nunca gravado em `messages.text`.

### 2.1 Selo (`rei.waiting`)

Cada item conta uma vez.
- `question` = 1 quando: existe `chat_draft` válido (`chat_rules._valid_draft`, `chat_rules.py:1440`, e não `Store._draft_is_stale`, `domain.py:552`); o rascunho é do mesmo dia; `draft.asked_message_id` é o id da última pergunta do Rei (2.4, P6). `message_id` = `asked_message_id`.
- `card` = 1 por proposta pending ligada a uma mensagem do chat (`messages.proposal_id`), sem a marca stale (`rei.cards`) e entre as mensagens visíveis do retrato (as 50 últimas, sem aberturas expiradas, `domain.py:305-309`). D1: só os cartões criados hoje ou o da última mensagem do Rei.
- `initiative` = 1 quando a iniciativa de hoje existe, `seen = false` e `visible = true`.
- Não contam: vencidos e agendas de "Esperando você" que não vieram do Rei, e o mês não batido (tela cheia que abre sozinha).
- Exibição (S6): "9+" acima de 9. `aria-label` do botão: "Abrir o Rei, parceiro de metas, N perguntas do Rei esperando resposta" (singular com 1: "1 pergunta do Rei esperando resposta"). O número é `aria-hidden` e não pulsa; o pop de 240 ms roda só quando `count` sobe. O selo some quando `count` chega a 0, não quando o chat abre. Ao abrir o chat, o cliente marca a iniciativa como vista (`/api/rei-seen`); question e cards continuam contando até serem respondidos.

### 2.2 Versão e leitura atômica

- `rei_state.compute_version(db, day)` → `"v1:" + 16 hex`. A mesma função em `/api/version` e em `/api/state`. Entra: `MAX(messages.id)`, o agregado que muda a cada escrita financeira (a tabela `ledger` não tem coluna `changed_at`, `domain.py:118-123`; o `changed_at` do retrato é calculado, `domain.py:260`. Status e valores editados ficam em `entry_versions`; a S2 escolhe agregados que cubram `ledger`, `entry_versions`, `job_dates`, `agenda`, `shifts`, `tickets` e as demais tabelas que o retrato lê, e prova no teste que toda rota de escrita muda `version`), `MAX(action_events.id)`, contagem e maior id de proposals pending, hash das linhas de `meta` (chave e valor) e a data de hoje.
- Não entram: minutos de turno aberto (`shift_summary`, `domain.py:199`), `calendar_progress`, visibilidade do bom dia e expiração do rascunho. Esses o cliente acompanha por `next_expiry_at` e pelos timers que já existem.
- `version` não muda em GET nem com turno aberto (teste com relógio fixo).

### 2.3 Rotas

- `GET /api/version` → `{version, generated_at}`. Só leitura, só agregados (sem montar o retrato), cache em memória de 1 s por processo. Na nuvem passa pelo mesmo `Handler.do_GET` (`cloud_app.py:498-500`); sem sessão, 401 (`cloud_app.py:485`); banco de sessões ocupado, 503 (`cloud_app.py:474`).
- `POST /api/rei-seen {kind: "initiative"|"missed_month", message_id?: int, month?: "AAAA-MM", request_key: str}` → `{ok: true, state}`. `request_key` obrigatória (1 a 100 caracteres), não é gravada; sem ela, 400. Idempotente: `missed_month` faz `INSERT OR IGNORE` de `rei_missed_shown:<month>` com `{target_cents, received_cents, source, shown_at}`; `initiative` grava `seen_at` na marca de hoje só se ainda não houver (D2).
- `POST /api/rei-reminders {reminders: "all"|"off", request_key: str}` → `{ok: true, state}`. **Rota nova que o plano não listava** (D3 aprovada sem rota): grava `rei_reminders` (upsert só dessa chave). Valor fora da lista: 400.
- Rotas que gravam e passam a devolver `state` (as chaves de hoje continuam): `/api/chat` (hoje `{ok, mode, options?, close?}`, `server.py:380-385`), `/api/discard` (`{ok}`, `server.py:456-458`), `/api/proposal-edit` (`server.py:443-444`), `/api/goal-start` (`server.py:433-434`), `/api/workplaces` (`{id}`, `server.py:435-436`), `/api/propose` (`{ok, id}`, `server.py:439-442`), `/api/day-open` (`server.py:459-462`). `/api/workplace-edit` e `/api/client-agreement` já devolvem `state` (`server.py:431-432` e `437-438`), assim como `/api/action`, `/api/apply`, `/api/monthly-goal` e `/api/general-goal`.
- `/api/earnings` (`server.py:425-427`) fica fora: é só leitura. A 3.14.0 não criou rota de escrita de ganhos.
- `/api/day-open` passa a usar `rei_messages.compose_day(state, hour, reminders)` no lugar de `chat_rules.day_opening` (que fica para compatibilidade) e grava `rei_initiative:AAAA-MM-DD` com `INSERT OR IGNORE` na mesma transação do `open_day` (`domain.py:526-549`), com `{kind: "opening", message_id, reminder_kind, at}` (mais `seen_at` depois, D2). `open_day(compose)` chama `compose(state, hour)`: a S2 passa `lambda state, hour: rei_messages.compose_day(state, hour, reminders)`.

### 2.4 Rascunho (`chat_draft`, DRAFT_VERSION continua 1, campos opcionais)

- Campos novos: `asked_message_id` (gravado pelo servidor logo depois de salvar a resposta que fez a pergunta); `asked_options`: `[{label, value}]`, no máximo 8 (`chat_rules.MAX_OPTIONS`), label e value com até 40 caracteres; `trail`: `[{field, before}]`, no máximo 5, `before` só escalar.
- Limite de 2000 caracteres (`domain.py:589`): hoje `set_chat_draft` apaga em silêncio. Na Rei 2, o maior rascunho fica abaixo de 1800; se passar, o servidor corta `trail` primeiro e registra no log, em vez de apagar.
- P6: o rascunho só vale se `asked_message_id` for o id da última mensagem do Rei que fez pergunta, ignorando as mensagens de sistema das ações do painel (`request_key` começando por `proposal:` em `/api/propose`, `server.py:441`, e `discard:` em `/api/discard`). Descartado por P6, o aviso é novo e verdadeiro (por exemplo "Retomei do começo, porque a conversa mudou de assunto."); `STALE_DRAFT_NOTE` (`server.py:115`) fica só para expiração real. Rascunho antigo sem `asked_message_id`: descartado com `STALE_DRAFT_NOTE`.
- `chat_options` (chave existente) ganha `{day, draft_bound}` além de `{message_id, options}` (`domain.py:500-508`).

### 2.5 Cartões (P7, P8, P9)

- P7: o cartão `receive` grava `entry_revision` na criação, como o `cancel_entry` já faz (`domain.py:606-610`). O apply recusa quando a revisão mudou. Hoje o `cancel_entry` recusa com `ValueError` (`domain.py:930`), que o servidor devolve como **400** (`server.py:334-336`); o plano pede **409**: a S2 cria uma exceção própria e a mapeia para 409 em `do_POST`, com o mesmo texto ("Este registro mudou em outra ação. Atualize e confira os dados.").
- P8: `rei.cards[<id>].stale` quando a linha já não está em aberto ou a revisão mudou. O cartão nunca é descartado sozinho.
- P9: `proposal-edit` refaz o texto dos cartões não guiados ou acrescenta "(revisado: R$ X)", o que for menor. Isso é texto de exibição: `messages.text` existente não muda (regra de dados); a S2 resolve na exibição.

## 3. Gancho de escrita e comemoração (S2 chama, S4 preenche)

Interface existente de `rei_events.py` (3.14.0), que fica como está (os testes da 3.14.0 dependem dela):

```python
rei_events.watch(store, day) -> Watch            # lê o estado oficial antes da escrita
rei_events.watch_action(store, payload, day) -> Watch | None   # só ações receive, edit, create, confirm, complete
rei_events.celebrate(store, before, state, moment, request=None) -> dict | None
# celebrate -> {"kind": "month", "month", "target_cents", "received_cents", "previous_target_cents", "again"}
```

Extensão da Rei 2 (stub já em `rei_events.py`; o plano chamava de `watch(store, route)`, nome que colide com o `watch(store, day)` existente):

```python
rei_events.ROUTES = ('/api/action', '/api/apply', '/api/proposal-edit', '/api/workplace-edit', '/api/client-agreement')

with rei_events.watch_route(store, route, payload, today()) as w:   # w: RouteWatch
    result = <escrita da rota>
    state = store.snapshot()
    w.settle(store, state, request)   # request: "action:<request_key>" | "apply:<id>" | None; nunca levanta sqlite3.Error
body = {..., "state": state, **({"celebrate": w.result} if w.result else {})}
```

- `RouteWatch(route, payload, before, result)`; `settle(store, state, request=None, moment=None)` grava a marca e guarda em `result` o mesmo formato de `celebrate`.
- S4: comemora só quando, além das condições da 3.14.0, alguma linha passou a `received` ou mudou de valor com status `received` e `received_on` no mês corrente. O evento vai só na resposta da rota (as outras abas recebem só os números, sem confete).
- Até a S4 integrar, a S2 mantém as chamadas atuais de `self.celebration` em `/api/action` e `/api/apply` (`server.py:412-422` e `445-455`); na integração da S4 elas passam para `watch_route`.

## 4. Interfaces Python das fatias

Stubs já no repositório (importam e rodam, valores neutros, ninguém chama ainda). As assinaturas são conferidas por `tests/test_rei2_contratos.py`; mudar uma assinatura exige atualizar este arquivo e o teste.

`rei_state.py` (S2):
```python
REMINDERS_KEY = "rei_reminders"; REMINDERS = ("all", "off"); DEFAULT_REMINDERS = "all"; LEGACY_REMINDERS = {"opening_only": "off"}
INITIATIVE_PREFIX = "rei_initiative:"; MISSED_SHOWN_PREFIX = "rei_missed_shown:"
neutral_rei(reminders="all") -> dict              # state.rei sem nada esperando
compute_version(db, day) -> str                   # "v1:<16 hex>"
normalize_reminders(value) -> str                 # 'opening_only' -> 'off'; desconhecido ou None -> 'all'
read_reminders(db) -> str                         # 'all' sem a chave ou com valor desconhecido; 'opening_only' -> 'off'
enrich(state, db, now) -> state                   # acrescenta version, generated_at, rei, chat_memory; não muda o resto
```

`rei_messages.py` (S3; funções puras, sem relógio e sem banco):
```python
compose_day(state, hour, reminders="all") -> {"greeting": str, "reply": str, "options": [{"label", "value"}],
                                              "initiative": {"kind": "opening", "reminder_kind": "receivable"|"missing_shift"|None}}
compose_opening_live(state) -> str | None
missed_month_text(missed, owner=None) -> str      # missed = state.rei.due.missed_month
```
- `compose_day`: bom dia com a meta (a linha de `chat_rules._rei_progress_line`, `chat_rules.py:1099`, só recebido) e no máximo um lembrete (D4): 1) o recebimento vencido mais antigo de `state["due"]` ("Tem R$ 200,00 de Clínica Sol previsto para 27/12. Já caiu?", com [Já recebi] e [Ainda não]); 2) sem ele, o turno que faltou lançar. [Já recebi] envia "recebi R$ 200,00 de Clínica Sol previsto para 27/12" (formato "recebi R$ X de <empresa> previsto para DD/MM": valor, empresa e a data PREVISTA do lançamento lembrado; o "previsto para DD/MM" só escolhe, entre os lançamentos em aberto da empresa com o mesmo valor, o que foi lembrado, e o recebimento sai com a data de hoje); nunca grava direto. Com `reminders` diferente de 'all', sem lembrete. Até 400 caracteres por `chat_rules._fit` (`chat_rules.py:185`); com lembrete, sai a pergunta final. Nunca chega ao corte `[:400]` de `open_day` (`domain.py:544`).

`rei_initiatives.py` (S3; funções puras):
```python
REI2_DEPLOY_MONTH = "2027-01"; MISSED_MONTH_LAST_DAY = 7
agenda_needs_action(job, ledger, workplaces) -> bool   # porte exato de MetaPresentation.agendaNeedsAction (static/presentation.js:208-214)
opening_reminder(state, reminders="all") -> dict | None
    # {"kind": "receivable", "entry_id", "source", "amount_cents", "due_on"} | {"kind": "missing_shift", "agenda_id", "date", "place"}
missed_month(state, shown_months, deploy_month=REI2_DEPLOY_MONTH) -> dict | None
    # {"month", "target_cents", "received_cents", "source": "retrato"|"ciclo"}
```
- `missed_month`: dia de hoje entre 1 e 7; mês anterior >= `deploy_month`; meta do mês anterior > 0; recebido < meta; mês fora de `shown_months`. Recebido pelo ciclo oficial (`state["monthly_cycles"]`, de `monthly_goals.monthly_state`, `monthly_goals.py:30-48`, que já aplica o escopo mensal datado #91) ou, com o mês encerrado, pelo retrato `state["monthly_cycles"][i]["closed"]` (D7). Previsto nunca entra. Atenção: `monthly_cycles` só traz meses dentro do período da meta geral (`months_range`); mês fora dele não é elegível.

`rei_language.py` (S1a; funções puras; `norm` é o texto já passado por `chat_rules._norm`, `chat_rules.py:134`):
```python
SHORT_KINDS = ("yes", "no", "option", "date", "amount", "none")
parse_extenso(norm) -> int | None                 # centavos
is_money_context(blank, amount_slot_open=False) -> bool   # blank: texto normalizado sem o número
short_answer(norm, asked, asked_options) -> {"kind": SHORT_KINDS, "value": ...}
step_back(norm) -> bool
same_place(norm) -> bool
verb_typo(norm) -> str                            # texto com a tabela fechada de erros de verbo corrigida
```

`chat_rules.py` (S1b): novas intenções `step_back_empty` e `orphan_short_answer`; `interpret(text, state, draft=None)` continua com a mesma assinatura (`chat_rules.py:3081`). Defeito atual a corrigir: `_amounts` lê "mil e duzentos" como 100000 (`_MIL_RE`, `chat_rules.py:65`; `_amounts`, `chat_rules.py:390`).

## 5. Cliente

### 5.1 `window.ReiSync` (S5, `static/rei-sync.js`; carregado pelo `static/index.html` desde a integração da 3.15.0)

```js
ReiSync.apply(next, origin) -> 'applied' | 'queued' | 'stale' | 'ignored'
ReiSync.flush() -> 'applied' | 'idle'            // chamado quando o centralBusy termina
ReiSync.refreshNow(reason) -> Promise
ReiSync.tabId : string
ReiSync.ORIGINS = ['action','chat','poll','broadcast','day','seen','expiry']
ReiSync.configure(hooks)                          // só para testes em Node: {getState, setState, isBusy, update, refresh}
```
- `apply`: ignora `next` com `generated_at` menor ou igual ao atual (comparação de texto ISO, mesmo fuso); com `centralBusy`, guarda só o último e aplica no `flush`; aplica **mesclando** (`state = {...state, ...next}`), como os caminhos de hoje, porque o estado das rotas de escrita não traz os campos do agente (`ai_*`), que só `GET /api/state` acrescenta (`server.py:294-301`); redesenha pelo caminho de `updateEverywhere` (`static/central.js:5`: `MetaPresentation.recalculate` + `render` + `syncCompanyOptions` + relatório; o relatório não recarrega com `filterDirty`).
- Depois do redesenho (S5): `placeReiBadge(state.rei.waiting, {animate})`; `BroadcastChannel('minhas-metas').postMessage({type: 'state-changed', version, from: tabId})` só quando origin não é 'broadcast' nem 'poll' (evento `storage` como alternativa); se `state.date` ou `state.month` mudou (também no primeiro estado), `openDay()`; a cada estado aplicado, `ReiScreens.check(state, {open})`, com `open` verdadeiro só nessa virada (ver 5.3); agenda `refreshNow('expiry')` para `state.rei.next_expiry_at`; repassa origin ao `emotion.js`: com 'poll' ou 'broadcast', nenhuma frase, reação de recebimento (`justReceived`, `static/emotion.js:53`) ou confete.
- Consulta de versão: a cada 8 s com a aba visível; na hora ao ficar visível ou receber foco; para em 401 ou 503 e só volta no próximo foco.
- Pontos de hoje que passam a usar `ReiSync.apply` (não há função `setState`; são atribuições a `state`): `static/app.js:82` (refresh), `static/app.js:109` (directAction), `static/central.js:59`, `64-65`, `80-81`, `247-248`, `static/monthly.js:49`, `static/general.js:196`, `static/earnings.js:193`. P12: `/api/chat` (`static/app.js:352`) aplica `result.state` pela fila.
- A chamada `showReiBadge()` de `static/app.js:376` sai (S5); o selo passa a ser desenhado pelo apply.
- P4/D5 em `static/central.js:41`: "Faltam" passa a max(0, meta − recebido) com o a receber à parte. Hoje usa `monthly_gap_cents`, que desconta também o previsto (`calculations.py:100`). O ramo "Meta de <mês> batida." fica.

### 5.2 Selo e conversa (S6, `static/assistant.js`)

```js
placeReiBadge(waiting, {animate} = {})   // waiting = state.rei.waiting ({count, items}) ou null/undefined = sem selo
window.showReiBadge                     // alias temporário até a S5 tirar a chamada de app.js:376
```
- **Divergência:** hoje `placeReiBadge(animate)` recebe um booleano (`static/assistant.js:167`) e `reiBadgeOn`/`showReiBadge` (`static/assistant.js:158-177`) controlam o selo "1" só no cliente. A S6 troca a assinatura; nada fora do `assistant.js` chama `placeReiBadge` hoje.
- `renderStructuredMessages` (`static/assistant.js:34`) deixa de usar `replaceChildren` (`:35`): incremental, com chave por id, preservando `.proposal-editor` e campos em edição (P10). `#messages` ganha `aria-relevant="additions"`.
- Agrupamento: mesmo papel com menos de 3 min entre mensagens; avatar de 28 px e hora 1x, na última bolha do grupo.
- `live_message`: troca o texto no lugar, num span com `aria-live="off"`. `as_of`: nota "valores de HH:MM · atuais no fim da conversa". Cartão stale: "Este lançamento mudou", com Descartar.
- "Visão atual" (`static/assistant.js:40`): "Próximo passo · mês" passa a max(0, meta − recebido) (D5; hoje `monthly_gap_cents`). "A receber" mostra o a receber do mês (`state.monthly_pending_cents`, decisão do dono de 30/12/2026; antes, `state.pending_cents`, da meta geral). "No bolso" continua com `state.received_cents`. Com `state.__optimistic`, mantém o último valor oficial (P13).
- Ao abrir o chat: `POST /api/rei-seen {kind: 'initiative', message_id, request_key}` se `rei.initiative.seen === false`.

### 5.3 `window.ReiScreens` (S7, `static/rei-screens.js`; stub já no repositório)

```js
ReiScreens.check(state, {open}) -> boolean   // true quando abriu a tela; sem o segundo argumento, open é verdadeiro
```
- Quando roda: a cada estado aplicado (`ReiSync.apply`). A cada estado, só acompanha: sincroniza os Lembretes do Rei, atualiza os números da tela aberta e fecha a tela quando o estado já não traz o mês (fechada em outro aparelho ou fora do prazo), sem enviar nada.
- Quando a tela pode abrir: só com `open` verdadeiro, que o `ReiSync` passa no primeiro estado (carregamento) e na virada do dia ou do mês, e quando a tela que esperava outro diálogo é liberada (ele fechou). No meio do uso (por exemplo, outro aparelho cancelou um recebido do mês passado), a tela não abre por cima de quem está usando o painel: abre no próximo carregamento ou na virada do dia.
- Abre `<dialog id="rei-missed-dialog">` quando `state.rei.due.missed_month` existe e o mês não está suprimido no cliente: os números primeiro (recebido "até agora" e a meta), depois a frase (`missed_month_text`, vinda do servidor no estado ou recomposta; a S3 e a S7 combinam por aqui antes de 31/12), [Manter meta] (só fecha e chama `/api/rei-seen {kind: 'missed_month', month}`) e [Ajustar] (o mesmo seen e `openMonthlyGoal(state.month)`). Esc = Manter. Sem vermelho, sem mascote triste, foco preso e devolvido.
- Supressão em memória e no `localStorage` (com try/catch) até um estado confirmar a marca; falha do rei-seen (rede, 401, 503) não reabre a tela; o envio é repetido no próximo foco.
- Uma tela cheia por vez: primeiro a meta batida (`#celebration-dialog`, 3.14.0), depois o mês não batido; o bom dia fica no chat.
- "Lembretes do Rei" (Todos ou Sem lembretes, decisão do dono de 30/12/2026): montada pelo `rei-screens.js` dentro de `.experience-settings` (criada em `static/emotion.js:6`), gravando por `POST /api/rei-reminders`.

### 5.4 Arquivos servidos e ordem dos scripts

- Trechos para a S2 aplicar em `allowed_files` (`server.py:314`): `"/rei-sync.js": "rei-sync.js"`, `"/rei-screens.js": "rei-screens.js"`, `"/rei-screens.css": "rei-screens.css"` e, se a S6 criar, `"/rei.css": "rei.css"`. Nada em `PUBLIC_ASSETS` nem em `CLOUD_ASSETS` (`cloud_app.py:33-37`): o painel da nuvem usa `allowed_files` pelo `Handler.do_GET`. `tests/test_arquivos_servidos.py` exige que cada nome listado exista em `static/`.
- `index.html` (`static/index.html:3`): `rei-sync.js` e `rei-screens.js` com `defer`, antes de `app.js`; `rei-screens.css` depois de `experience.css`.

## 6. Dados

- Acréscimos autorizados na tabela `meta`: `rei_initiative:AAAA-MM-DD` (INSERT OR IGNORE no `open_day`; depois, só `seen_at`, D2), `rei_missed_shown:AAAA-MM` (INSERT OR IGNORE), `rei_reminders` (D3). `rei_celebrated:*` vem da 3.14.0, sem mudança.
- `chat_draft` e `chat_options` ganham campos (temporários, de controle, não financeiros).
- Proibido: tabela nova; qualquer outra chave nova (além das da Rei 3, no item seguinte); mudar `ledger`, `proposals` ou `messages.text`.
- **Acréscimos autorizados na Rei 3 (3.16.0, decisão D1 do dono, 30/12/2026; contrato em `docs/rei3/contratos.md`, seção 5):** `rei_payday:base:AAAA-MM-DD:<09|13|19>` (INSERT OR IGNORE; depois só `seen_at`), `rei_alias:base:<place_key>` (INSERT OR IGNORE; remoção e reativação por `removed_at` e `history`, nunca sobrescreve um ativo), `salary_source:base:<place_key>` (criação; edição e reativação guardam o anterior em `history`; remoção por `removed_at`), `rei_record:base:AAAA-MM` (INSERT OR IGNORE) e `created_workplace_card:base:<proposal_id>` (INSERT OR IGNORE); pela D13 do dono (30/12/2026, 19h40), `rei_place_off:base:<place_key do local>` ([Não sugerir mais esse local] do lembrete do local sem trabalho recente: INSERT OR IGNORE, ativa nunca sobrescrita; [Voltar a sugerir] grava `removed_at`; marcar de novo reativa com `history`). Todas com o segmento `base` e `"user": null`, só por acréscimo; remover = `removed_at`, nunca DELETE. Exceção única autorizada: o Desfazer de 10 s do cadastro feito pelo Rei apaga a linha de `workplaces` e a de `client_agreements` que aquele cartão acabou de criar, se nada as usa (como o Desfazer do lançamento já faz). A marca `rei_initiative:AAAA-MM-DD` pode nascer com o campo `place_key` (lembrete de local sem trabalho recente). As proibições abaixo continuam valendo para todo o resto.
- Teste obrigatório (S2): todas as rotas sobre um banco fictício, comparando a tabela `meta` antes e depois. Só podem aparecer as chaves novas acima, as temporárias que já existiam (`chat_*`, `day_opening`, `opening_message:*`) e as de cada operação que já existiam; mudança de valor em `rei_initiative:*` só no campo `seen_at`.

## 7. Divergências entre o plano e o código 3.14.0 (achadas pela S0)

1. `rei_events.watch` já existe com outra forma: função `watch(store, day) -> Watch` (`rei_events.py:58`), sem rota nem gerenciador de contexto, usada por `server.py:415,449` e pelos testes da 3.14.0. A extensão da S4 passa a se chamar `watch_route` (seção 3).
2. `placeReiBadge` já existe com outra assinatura: `placeReiBadge(animate)` (`static/assistant.js:167`). A S6 troca para `placeReiBadge(waiting, {animate})` (seção 5.2).
3. Não existe `setState` no cliente. Os pontos são atribuições a `state` e mudaram de linha: `app.js:82,109`, `central.js:59,64-65,80-81,247-248` (o plano citava `app.js:80,105,350` e `central.js:54,75,242`). `monthly.js:49`, `general.js:196` e `earnings.js:193` continuam iguais. O `/api/chat` do cliente está em `app.js:352`.
4. `showReiBadge()` está em `static/app.js:376` (o plano dizia 374).
5. `justReceived` está em `static/emotion.js:53` (o plano dizia 25).
6. O aviso "Faltam…" está em `static/central.js:41` (o plano dizia 37) e a 3.14.0 já acrescentou o ramo "Meta de <mês> batida."; continua usando `monthly_gap_cents`, que desconta o previsto (`calculations.py:100`). D5 muda esse número.
7. `/api/earnings` está em `server.py:425` (o plano dizia 408) e continua só leitura.
8. `/api/workplace-edit` e `/api/client-agreement` já devolvem `state` (`server.py:431-438`); não são mudança da Rei 2.
9. O estado das rotas de escrita não traz os campos `ai_*` (só `GET /api/state`, `server.py:294-301`). Por isso o `apply` mescla em vez de substituir (seção 5.1).
10. P7: o `cancel_entry` recusa revisão mudada com 400 (`domain.py:930` via `server.py:334-336`), não com 409. O 409 pedido pelo plano é novo (seção 2.5).
11. D3 foi aprovada, mas o plano não tinha rota para gravar `rei_reminders`: entra `POST /api/rei-reminders` (seção 2.3).
12. O retrato usa duas conexões, mas a primeira já é uma transação (`domain.py:221-222`, `BEGIN`); a segunda é só `payment_checks` (`domain.py:337-338`).
13. O plano usa `MAX(ledger.changed_at)` em `version`, mas a tabela `ledger` não tem essa coluna (`domain.py:118-123`); no retrato, `changed_at` é calculado (`domain.py:260`, a partir de `action_events` e `created_at`), e status e valores editados ficam em `entry_versions`. A S2 define os agregados (seção 2.2).
14. `deploy/versao-3.14.0/publicacao.json` não existe em `81e1277` (a 3.13.1 tem o dela). O pacote da 3.15.0 parte da 3.14.0 publicada e precisa desse registro, como a 3.14.0 precisou do da 3.13.1. **Efeito imediato:** sem esse registro, `tests/test_deploy_3140.py::ListTest::test_list_covers_every_module_and_file_the_app_loads` lê `static/` da árvore (`tests/test_deploy_370.py:150-163`) e falha com qualquer arquivo novo em `static/` (já com os stubs `rei-sync.js` e `rei-screens.js`). Com o registro da 3.14.0 (commit e sha256 reais da publicação, vindos do dono), o teste passa a ler o commit publicado e volta a passar. Não inventar o registro.
15. Resolvido pelo dono em 30/12/2026: na "Visão atual" do chat, "A receber" passa de `state.pending_cents` (meta geral) a `state.monthly_pending_cents` (o a receber do mês), ao lado de "Próximo passo · mês".

Números de linha conferidos em `81e1277`; cada fatia confere de novo no próprio código antes de editar.
