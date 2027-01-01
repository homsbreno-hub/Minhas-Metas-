"""Estado do Rei no servidor (Rei 2, 3.15.0). Contrato em ``docs/rei2/contratos.md``, seções 2 e 2.1 a 2.5.

``enrich`` é chamada uma única vez no fim de ``Store.snapshot``, com a conexão da MESMA transação de leitura do retrato, e
acrescenta ``version``, ``generated_at``, ``rei`` e ``chat_memory``. Regras:
- só ACRESCENTA: os campos que o retrato já tinha continuam iguais (o filtro de ``chat_options`` da P5 fica em
  ``Store.snapshot``);
- nenhum número novo: o que é dinheiro vem do retrato (cálculo oficial); previsto nunca vira recebido;
- só lê o banco. As marcas ``rei_initiative:*``, ``rei_missed_shown:*`` e ``rei_reminders`` são gravadas por ``domain.py``.

Rei 3 (3.16.0, ``docs/rei3/contratos.md``, seção 7): ``state.aliases``, ``state.salary_sources`` e ``state.places_off`` (D13) na raiz e, em ``rei``,
``payday`` (pagamentos do dia, com o selo e o próximo horário em ``next_expiry_at``), ``overview`` (Visão atual, D4) e
``half_draft`` (rascunho pela metade, C3). Continua só leitura: as chaves da D1 são gravadas por ``domain.py``.
"""
from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, time, timedelta

VERSION_PREFIX = "v1:"
# Chave nova autorizada (D3): 'all' (padrão, sem a chave) ou 'off'. Só acréscimo. Decisão do dono (30/12/2026): só duas opções,
# "Todos" e "Sem lembretes"; o bom dia sempre aparece e 'off' tira só o lembrete de pendência. 'opening_only' (a terceira opção
# de antes, nunca publicada) gravado num banco de teste é lido como 'off'; a linha gravada não muda.
REMINDERS_KEY = "rei_reminders"
REMINDERS = ("all", "off")
LEGACY_REMINDERS = {"opening_only": "off"}
DEFAULT_REMINDERS = "all"
# Marcas autorizadas (seção 6 do contrato). rei_celebrated:* já existe (rei_events.py, 3.14.0).
INITIATIVE_PREFIX = "rei_initiative:"      # rei_initiative:AAAA-MM-DD
MISSED_SHOWN_PREFIX = "rei_missed_shown:"  # rei_missed_shown:AAAA-MM
WAITING_KINDS = ("question", "card", "initiative", "payday")
# A mesma lista das iniciativas (Rei 3: com 'idle_place', que a S5 acrescenta lá): uma lista só, sem cópia que possa divergir.
from rei_initiatives import REMINDER_KINDS  # noqa: E402  (rei_initiatives é puro: não importa este módulo nem o domain)
# Mensagens do assistente gravadas por ações do painel, e não pelo Rei: o cartão de /api/propose, o aviso de /api/discard e o
# resultado de /api/apply. Elas não contam como "a última pergunta do Rei" (P6) nem como "a última mensagem do Rei".
PANEL_KEYS = ("proposal:", "discard:", "apply:")
# Cartões que apontam para um lançamento: ficam velhos (P8) quando a linha muda ou deixa de estar em aberto.
ENTRY_CARDS = ("receive", "not_received", "cancel_entry")
# Rei 3 (3.16.0): chaves autorizadas pela D1 (docs/rei3/contratos.md, seção 5.1), só por acréscimo. Constantes da S0; a S4 é dona.
PAYDAY_PREFIX = "rei_payday:base:"                      # rei_payday:base:AAAA-MM-DD:09|13|19
ALIAS_PREFIX = "rei_alias:base:"                        # rei_alias:base:<place_key do termo>
SALARY_PREFIX = "salary_source:base:"                   # salary_source:base:<place_key>
RECORD_PREFIX = "rei_record:base:"                      # rei_record:base:AAAA-MM
CREATED_CARD_PREFIX = "created_workplace_card:base:"    # created_workplace_card:base:<proposal_id>
# D13 (30/12/2026, 19h40): [Não sugerir mais esse local] do lembrete do local sem trabalho recente (A7). Só acréscimo; [Voltar a
# sugerir] nos Ajustes grava removed_at (nunca DELETE); marcar de novo reativa, com o anterior em history.
PLACE_OFF_PREFIX = "rei_place_off:base:"                # rei_place_off:base:<place_key do local>
# Kinds de proposta que mexem em valores: depois de confirmados, a Visão atual aparece (D4, C9 da crítica: com ticket_delete).
VALUE_KINDS = ("payment", "pending", "scheduled", "receive", "cancel_entry", "tickets", "ticket_delete", "close")
# Pagamentos do dia (seção 4.3): a mensagem não entra se a pessoa escreveu há menos disto; a resposta pede nova tentativa depois.
PAYDAY_QUIET = timedelta(minutes=2)

# Tabelas grandes que só recebem linhas (ou mudam só uma coluna conhecida): agregados baratos em ``compute_version``.
# As demais tabelas da base entram linha a linha no hash. Uma tabela nova entra sozinha, linha a linha.
_AGGREGATES = {
    "messages": "SELECT COUNT(*), MAX(id), TOTAL(length(text)) FROM messages",
    "action_events": "SELECT COUNT(*), MAX(rowid), TOTAL(undone) FROM action_events",
    "proposals": "SELECT COUNT(*), MAX(rowid), TOTAL(status='pending'), TOTAL(status='applied'), TOTAL(length(payload)) FROM proposals",
    "photos": "SELECT COUNT(*), MAX(rowid) FROM photos",
    "tickets": "SELECT COUNT(*), MAX(rowid) FROM tickets",
    "payment_checks": "SELECT COUNT(*), MAX(rowid) FROM payment_checks",
}


# Linhas que não mudam o retrato e duram só o processamento de um pedido: a reserva da mensagem do chat (chat_request:), gravada
# antes da resposta e apagada depois dela. Sem isso, o estado devolvido pelo /api/chat já nasceria com uma version velha.
_TRANSIENT = {"meta": "substr(key,1,13)<>'chat_request:'"}


def _clock():
    from domain import DRAFT_IDLE, OPENING_VISIBLE, TZ  # import tardio: domain importa este módulo
    return DRAFT_IDLE, OPENING_VISIBLE, TZ


def neutral_rei(reminders=DEFAULT_REMINDERS):
    """``state.rei`` sem nada esperando: o formato da seção 2 com valores neutros."""
    return {
        "waiting": {"count": 0, "items": []},
        "draft": {"active": False, "asked_message_id": None, "field": None},
        "initiative": None,
        "due": {"missed_month": None},
        "live_message": None,
        "as_of": {},
        "cards": {},
        "reminders": normalize_reminders(reminders),
        "next_expiry_at": None,
        # Rei 3 (seção 7.2): pagamentos do dia, Visão atual e rascunho pela metade.
        "payday": neutral_payday(),
        "overview": None,
        "half_draft": None,
    }


def neutral_payday(day=None):
    """``rei.payday`` sem horário devido (seção 7.2)."""
    return {"date": day, "slot": None, "due": False, "next_slot": None, "next_at": None, "items": [], "message_id": None, "seen": False}


def compute_version(db, day):
    """``"v1:<16 hex>"`` a partir do conteúdo que o retrato lê (seção 2.2). A mesma função serve ``/api/version`` e
    ``/api/state``. Entram a data de hoje, agregados das tabelas grandes (``_AGGREGATES``) e, linha a linha, todas as outras
    tabelas (``meta``, ``ledger``, ``entry_versions``, ``agenda``, ``shifts``, ``workplaces``...). Nada que dependa do relógio
    entra: com turno aberto, ``version`` não muda; só muda quando alguma escrita muda a base."""
    digest = hashlib.sha256(("day=%s" % day).encode())
    tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    for table in tables:
        digest.update(("\x1e" + table + "\x1f").encode())
        sql = _AGGREGATES.get(table)
        if not sql:
            # Linha a linha, montado dentro do SQLite (uma leitura só): quote() distingue NULL, número, texto e blob.
            name = '"%s"' % table.replace('"', '""')
            columns = [r[1] for r in db.execute("PRAGMA table_info(%s)" % name)]
            row = "||char(31)||".join("quote(\"%s\")" % c.replace('"', '""') for c in columns) or "''"
            where = " WHERE " + _TRANSIENT[table] if table in _TRANSIENT else ""
            sql = "SELECT COUNT(*), group_concat(r, char(30)) FROM (SELECT %s AS r FROM %s%s ORDER BY rowid)" % (row, name, where)
        digest.update(repr(tuple(db.execute(sql).fetchone())).encode())
    return VERSION_PREFIX + digest.hexdigest()[:16]


def _meta(db, key):
    row = db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return row[0] if row else None


def _json(raw):
    try:
        return json.loads(raw) if raw is not None else None
    except (TypeError, ValueError):
        return None


def _when(value):
    try:
        moment = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    return moment if moment.tzinfo else None


def normalize_reminders(value):
    """'all' ou 'off'. 'opening_only' (valor antigo) vira 'off'; sem valor ou valor desconhecido, 'all'."""
    value = LEGACY_REMINDERS.get(value, value)
    return value if value in REMINDERS else DEFAULT_REMINDERS


def read_reminders(db):
    """Valor de ``rei_reminders`` (D3): 'all' sem a chave ou com valor desconhecido; 'opening_only' (antigo) é lido como 'off'."""
    if db is None:
        return DEFAULT_REMINDERS
    return normalize_reminders(_meta(db, REMINDERS_KEY))


def panel_message(message):
    """Mensagem do assistente gravada por uma ação do painel (não pelo Rei)."""
    return str(message.get("request_key") or "").startswith(PANEL_KEYS)


def last_question_id(db):
    """Id da última mensagem do Rei, sem contar as mensagens de sistema das ações do painel (P6). Sem nenhuma: None."""
    row = db.execute("SELECT MAX(id) FROM messages WHERE role='assistant' AND (request_key IS NULL OR (request_key NOT LIKE 'proposal:%' "
                     "AND request_key NOT LIKE 'discard:%' AND request_key NOT LIKE 'apply:%'))").fetchone()
    return row[0] if row else None


def draft_alive(db, now):
    """(rascunho guardado, horário em que ele expira) quando há rascunho ainda dentro de DRAFT_IDLE; senão (None, None).
    Mesmo critério de ``Store._draft_is_stale``: sem horário gravado, o rascunho vale e não expira por tempo."""
    idle = _clock()[0]
    draft = _json(_meta(db, "chat_draft"))
    if not isinstance(draft, dict):
        return None, None
    at = _when(_meta(db, "chat_draft_at"))
    if at is not None and now - at > idle:
        return None, None
    return draft, (at + idle if at is not None else None)


def card_stale_reason(proposal, ledger):
    """P8: o cartão aponta para um lançamento que deixou de estar em aberto ("entry_closed") ou que mudou depois da criação do
    cartão ("entry_changed", pela ``entry_revision`` gravada nele, P7). Sem lançamento ligado, nunca fica velho."""
    kind, ident = proposal.get("kind"), proposal.get("entry_id")
    if kind not in ENTRY_CARDS or not ident:
        return None
    entry = ledger.get(ident)
    if entry is None:
        return "entry_closed"
    status = entry.get("status")
    if (status == "cancelled") if kind == "cancel_entry" else (status not in ("pending", "scheduled")):
        return "entry_closed"
    revision = proposal.get("entry_revision")
    if type(revision) is int and revision != entry.get("revision"):
        return "entry_changed"
    return None


def _chat_memory(db, state, now):
    """Último lançamento confirmado a partir de um cartão que o Rei mostrou na conversa, até DRAFT_IDLE depois da confirmação.
    Desfeito, não vale. Os dados vêm do lançamento do retrato."""
    from operations import place_key
    idle = _clock()[0]
    row = db.execute("SELECT e.entity_id AS entry, e.created_at AS at FROM action_events e JOIN messages m ON m.proposal_id=e.request_key "
                     "WHERE e.entity='ledger' AND e.undone=0 AND m.role='assistant' AND (m.request_key IS NULL OR "
                     "(m.request_key NOT LIKE 'proposal:%' AND m.request_key NOT LIKE 'discard:%' AND m.request_key NOT LIKE 'apply:%')) "
                     "ORDER BY e.created_at DESC LIMIT 1").fetchone()
    at = _when(row["at"]) if row else None
    if at is None or now - at > idle or at > now + timedelta(minutes=5):
        return None, None
    entry = next((r for r in state.get("ledger") or [] if r.get("id") == row["entry"]), None)
    if not entry or entry.get("status") == "cancelled" or not entry.get("source"):
        return None, None
    memory = {"source": entry["source"], "source_key": place_key(entry["source"]),
              "date": entry.get("received_on") or entry.get("due_on"), "amount_cents": entry.get("amount_cents"), "at": at.isoformat()}
    return memory, at + idle


def _local(moment, tz):
    return moment.astimezone(tz)


# ---------------------------------------------------------------------------------------------------------------------------
# Rei 3 (3.16.0, fatia S4): leituras das chaves da D1 (seção 5.1 do contrato). Só leitura; quem grava é o domain.
def prefixed(db, prefix):
    """``[(sufixo da chave, valor lido do JSON)]`` das linhas de ``meta`` com o prefixo, na ordem da chave."""
    rows = db.execute("SELECT key,value FROM meta WHERE substr(key,1,?)=? ORDER BY key", (len(prefix), prefix))
    return [(row[0][len(prefix):], _json(row[1])) for row in rows]


def read_aliases(db):
    """``state.aliases`` (seção 7.1): só os apelidos ativos (sem ``removed_at``)."""
    found = []
    for key, value in prefixed(db, ALIAS_PREFIX):
        if isinstance(value, dict) and not value.get("removed_at") and isinstance(value.get("alias"), str) and isinstance(value.get("target"), str):
            found.append({"key": key, "alias": value["alias"], "target": value["target"], "target_key": value.get("target_key"),
                          "workplace_id": value.get("workplace_id"), "created_at": value.get("created_at")})
    return found


def read_salary_sources(db):
    """``state.salary_sources`` (seção 7.1): só os salários guardados ativos (D3)."""
    found = []
    for key, value in prefixed(db, SALARY_PREFIX):
        if isinstance(value, dict) and not value.get("removed_at") and isinstance(value.get("name"), str):
            found.append({"key": key, "name": value["name"], "amount_cents": value.get("amount_cents"), "pay_day": value.get("pay_day"),
                          "created_at": value.get("created_at")})
    return found


def read_places_off(db):
    """``state.places_off`` (D13): só as marcas ativas (sem ``removed_at``), ``[{"key", "place", "created_at"}]``."""
    found = []
    for key, value in prefixed(db, PLACE_OFF_PREFIX):
        if key and isinstance(value, dict) and not value.get("removed_at") and isinstance(value.get("place"), str):
            found.append({"key": key, "place": value["place"], "created_at": value.get("created_at")})
    return found


def payday_marks(db, day):
    """Marcas ``rei_payday:base:<dia>:<HH>`` do dia: ``{"09": marca, ...}`` (só horários válidos e marcas legíveis)."""
    import rei_initiatives
    marks = {}
    for suffix, value in prefixed(db, PAYDAY_PREFIX + day + ":"):
        if suffix in rei_initiatives.PAYDAY_SLOTS and isinstance(value, dict):
            marks[suffix] = value
    return marks


def opening_at(db, day):
    """Instante do bom dia de hoje (o ``at`` da marca ``rei_initiative:<dia>``), ou None sem bom dia hoje."""
    mark = _json(_meta(db, INITIATIVE_PREFIX + day))
    return _when(mark.get("at")) if isinstance(mark, dict) else None


def _payday(state, db, now, reminders):
    """``rei.payday`` (seção 7.2) e o próximo horário que ainda pode ficar devido (para ``next_expiry_at``). As regras dos itens e
    dos horários são da S5 (``rei_initiatives.payday_items`` e ``payday_schedule``, seção 4); aqui só entram o relógio e as marcas.
    Sem bom dia hoje, não há horário devido (o primeiro acesso abre o dia antes)."""
    import rei_initiatives
    day = state["date"]
    result = neutral_payday(day)
    marks = payday_marks(db, day)
    items = [row["id"] for row in rei_initiatives.payday_items(state) or [] if isinstance(row, dict) and row.get("id")]
    result["items"] = items
    if marks:
        latest = marks[max(marks)]
        result["message_id"] = latest.get("message_id") if type(latest.get("message_id")) is int else None
        result["seen"] = bool(latest.get("seen_at"))
    opened = opening_at(db, day)
    if opened is None:
        return result, None
    # D14: o último horário já passado só conta o que já era a receber de hoje naquele horário (o lançado depois espera o
    # próximo horário; depois das 19h, o bom dia seguinte, como vencido).
    current = rei_initiatives._moment(now)
    passed = [slot for slot in rei_initiatives.PAYDAY_SLOTS if current is not None and rei_initiatives.slot_at(day, slot) <= current]
    counted = bool(rei_initiatives.payday_items(state, at=rei_initiatives.slot_at(day, passed[-1]))) if passed else False
    schedule = rei_initiatives.payday_schedule(day, opened, now, frozenset(marks), bool(items), reminders, counted)
    if not isinstance(schedule, dict):
        return result, None
    slot = schedule.get("slot") if schedule.get("slot") in rei_initiatives.PAYDAY_SLOTS else None
    following = schedule.get("next_slot") if schedule.get("next_slot") in rei_initiatives.PAYDAY_SLOTS else None
    upcoming = schedule.get("next_at") if isinstance(schedule.get("next_at"), datetime) and schedule["next_at"].tzinfo else None
    # A trava fica também aqui (defesa): horário já marcado, sem item ou com os Lembretes desligados nunca está devido.
    due = bool(schedule.get("due")) and slot is not None and slot not in marks and counted and reminders == "all"
    result.update(slot=slot, due=due, next_slot=following, next_at=upcoming.isoformat() if upcoming else None)
    return result, (upcoming if following and reminders == "all" else None)


def _overview_month(proposal, state, messages):
    """Mês da meta do lançamento confirmado (C7): a data do recebimento, a prevista no a receber e no agendado e ``entry_date`` no
    cancelamento; comandas e turno, o mês de hoje. Sem data no cartão, o dia em que ele foi confirmado (mensagem ``apply:``)."""
    kind = proposal.get("kind")
    day = None
    if kind in ("payment", "pending", "scheduled", "receive"):
        day = proposal.get("date")
    elif kind == "cancel_entry":
        day = proposal.get("entry_date")
    else:
        return state["month"]
    if not (isinstance(day, str) and len(day) >= 10 and day[4] == "-" and day[7] == "-" and day[:4].isdigit() and day[5:7].isdigit()):
        confirmed = next((m for m in messages if m.get("request_key") == "apply:" + str(proposal.get("id"))), None)
        moment = _when(confirmed.get("created_at")) if confirmed else None
        day = _local(moment, _clock()[2]).date().isoformat() if moment else state["date"]
    return day[:7]


def _overview(state, db, rei, messages, last_rei):
    """``rei.overview`` (D4, seção 7.2): a Visão atual vai só na última mensagem do Rei quando ela é o cartão de uma proposta
    confirmada que mexeu em valores (``VALUE_KINDS``, com ``ticket_delete``) e não foi desfeita, ou quando ela responde a uma
    pergunta de meta da pessoa (``chat_rules.asks_progress``). Nunca durante as perguntas do lançamento. Derivado: nada é gravado."""
    import chat_rules
    import rei_messages
    if last_rei is None or rei["draft"]["active"]:
        return None
    proposal = last_rei.get("proposal")
    if isinstance(proposal, dict):
        if proposal.get("status") != "applied" or proposal.get("kind") not in VALUE_KINDS:
            return None
        if db.execute("SELECT 1 FROM action_events WHERE request_key=? AND undone=1 LIMIT 1", (proposal.get("id"),)).fetchone():
            return None
        month, reason = _overview_month(proposal, state, messages), "confirmed"
    else:
        index = next((i for i, m in enumerate(messages) if m.get("id") == last_rei.get("id")), 0)
        asked = messages[index - 1] if index > 0 else None
        if not asked or asked.get("role") != "user" or not chat_rules.asks_progress(str(asked.get("text") or "")):
            return None
        month, reason = state["month"], "question"
    receivables = rei_messages.overview_receivables(state, month)
    return {"message_id": last_rei["id"], "month": month, "reason": reason,
            "receivables": [r for r in receivables if isinstance(r, dict)] if isinstance(receivables, list) else []}


def _half_draft(state, db, now, rei, local_day):
    """``rei.half_draft`` (C3, seção 6.1): rascunho parado há mais de DRAFT_IDLE, gravado hoje, com valor ou origem (o texto vem de
    ``chat_rules.half_draft_text``, que devolve None sem eles), sem rascunho ativo e sem cartão esperando. Some à meia-noite."""
    import chat_rules
    idle, _, tz = _clock()
    if rei["draft"]["active"] or any(item["kind"] == "card" for item in rei["waiting"]["items"]):
        return None
    draft = _json(_meta(db, "chat_draft"))
    at = _when(_meta(db, "chat_draft_at"))
    if not isinstance(draft, dict) or at is None or now - at <= idle or _local(at, tz).date().isoformat() != local_day:
        return None
    if chat_rules._valid_draft(draft, state) is None:
        return None
    text = chat_rules.half_draft_text(draft, state)
    if not isinstance(text, str) or not text.strip():
        return None
    return {"text": text, "since": at.isoformat()}


def enrich(state, db, now):
    """Acrescenta ao retrato de ``Store.snapshot`` os campos da Rei 2 e devolve o mesmo dicionário.

    ``state``: o retrato já montado; ``db``: a conexão da MESMA transação de leitura do retrato; ``now``: o instante gravado
    ANTES do primeiro SELECT do retrato (``generated_at``). Sem conexão (só nos testes de forma), valores neutros.
    """
    reminders = read_reminders(db)
    state["version"] = compute_version(db, state.get("date")) if db is not None else VERSION_PREFIX + "0" * 16
    state["generated_at"] = now.isoformat(timespec="microseconds") if now is not None else None
    # Rei 3 (seção 7.1): apelidos e salários guardados ativos, na raiz do retrato.
    state["aliases"] = read_aliases(db) if db is not None else []
    state["salary_sources"] = read_salary_sources(db) if db is not None else []
    # D13: locais que o Rei não sugere mais (o lembrete do local sem trabalho recente os deixa de fora).
    state["places_off"] = read_places_off(db) if db is not None else []
    if db is None or now is None or not state.get("date"):
        state["rei"], state["chat_memory"] = neutral_rei(reminders), None
        return state
    rei, memory = _build(state, db, now, reminders)
    state["rei"], state["chat_memory"] = rei, memory
    return state


def _build(state, db, now, reminders):
    import chat_rules
    import rei_initiatives
    import rei_messages
    idle, visible_for, tz = _clock()
    day = state["date"]
    local_day = _local(now, tz).date().isoformat()
    messages = state.get("messages") or []
    shown_ids = {m["id"] for m in messages}
    rei_said = [m for m in messages if m.get("role") == "assistant" and not panel_message(m)]
    last_rei = rei_said[-1] if rei_said else None
    rei = neutral_rei(reminders)
    expiries = []

    # Rascunho (2.4): válido, do mesmo dia e dentro de DRAFT_IDLE. Sem o conteúdo, só a pergunta em aberto.
    draft, draft_ends = draft_alive(db, now)
    if draft is not None and chat_rules._valid_draft(draft, state) is not None:
        asked = draft.get("asked_message_id")
        field = draft.get("asked") or draft.get("step")
        rei["draft"] = {"active": True, "asked_message_id": asked if type(asked) is int else None,
                        "field": field if isinstance(field, str) else None}
        if draft_ends:
            expiries.append(draft_ends)

    # Iniciativa de hoje (bom dia): a marca rei_initiative:<hoje>; "lido" pelo seen_at (D2); visível enquanto o bom dia aparece.
    mark = _json(_meta(db, INITIATIVE_PREFIX + day))
    if isinstance(mark, dict) and type(mark.get("message_id")) is int:
        ident = mark["message_id"]
        kind = mark.get("reminder_kind")
        rei["initiative"] = {"date": day, "kind": mark.get("kind") if mark.get("kind") == "opening" else "opening", "message_id": ident,
                             "reminder_kind": kind if kind in REMINDER_KINDS else None, "seen": bool(mark.get("seen_at")),
                             "visible": ident in shown_ids}
    for message in messages:
        if message.get("opening"):
            created = _when(message.get("created_at"))
            if created is not None:
                expiries.append(created + visible_for)

    # Cartões velhos (P7/P8): nunca descartados sozinhos; o cliente mostra "Este lançamento mudou".
    ledger = {row["id"]: row for row in state.get("ledger") or []}
    pending = {p["id"]: p for p in state.get("pending_proposals") or []}
    for ident, proposal in pending.items():
        reason = card_stale_reason(proposal, ledger)
        if reason:
            rei["cards"][ident] = {"stale": True, "reason": reason}

    # Selo (2.1). Cada item conta uma vez.
    items = []
    question = last_question_id(db)
    if rei["draft"]["active"] and rei["draft"]["asked_message_id"] is not None and rei["draft"]["asked_message_id"] == question:
        items.append({"kind": "question", "message_id": question})
    cards = {}
    for message in messages:
        ident = message.get("proposal_id")
        if message.get("role") != "assistant" or not ident or ident not in pending or ident in rei["cards"] or panel_message(message):
            continue
        cards[ident] = message
    for ident, message in cards.items():
        created = _when(message.get("created_at"))
        today_card = created is not None and _local(created, tz).date().isoformat() == local_day
        if today_card or (last_rei is not None and message["id"] == last_rei["id"]):
            items.append({"kind": "card", "message_id": message["id"], "proposal_id": ident})
    initiative = rei["initiative"]
    if initiative and initiative["visible"] and not initiative["seen"]:
        items.append({"kind": "initiative", "message_id": initiative["message_id"]})
    # Rei 3 (seção 4.4): pagamentos do dia. Selo enquanto a mensagem do último horário de hoje não foi vista, aparece e ainda tem
    # algum dos itens dela em aberto.
    payday, payday_next = _payday(state, db, now, reminders)
    rei["payday"] = payday
    if payday_next is not None:
        expiries.append(payday_next)
    if payday["message_id"] is not None and not payday["seen"] and payday["message_id"] in shown_ids and payday["items"]:
        marks = payday_marks(db, day)
        listed = marks[max(marks)].get("entry_ids") if marks else None
        if not isinstance(listed, list) or set(listed) & set(payday["items"]):
            items.append({"kind": "payday", "message_id": payday["message_id"]})
    items.sort(key=lambda item: (item["message_id"], WAITING_KINDS.index(item["kind"])))
    rei["waiting"] = {"count": len(items), "items": items}

    # Bom dia ao vivo (P2/D6): só enquanto ele é a última mensagem do Rei. Nunca gravado em messages.text.
    if initiative and initiative["visible"] and last_rei is not None and last_rei["id"] == initiative["message_id"]:
        text = rei_messages.compose_opening_live({**state, "rei": rei})  # com os Lembretes e a iniciativa deste retrato
        if isinstance(text, str) and text.strip():
            rei["live_message"] = {"message_id": initiative["message_id"], "text": text}

    # Retrato (P3): mensagem do Rei com R$ escrita antes da última mudança financeira.
    changed = [_when(row.get("changed_at")) for row in ledger.values()]
    changed = max((c for c in changed if c is not None), default=None)
    live_id = rei["live_message"]["message_id"] if rei["live_message"] else None
    if changed is not None:
        for message in messages:
            if message.get("role") != "assistant" or message.get("proposal_id") or message["id"] == live_id or "R$" not in str(message.get("text") or ""):
                continue
            created = _when(message.get("created_at"))
            if created is not None and created < changed:
                rei["as_of"][str(message["id"])] = _local(created, tz).strftime("%H:%M")

    # Mês não batido (S3): elegibilidade pelo cálculo oficial; as marcas rei_missed_shown dizem o que já foi mostrado.
    shown = {r[0][len(MISSED_SHOWN_PREFIX):] for r in db.execute("SELECT key FROM meta WHERE substr(key,1,?)=?", (len(MISSED_SHOWN_PREFIX), MISSED_SHOWN_PREFIX))}
    missed = rei_initiatives.missed_month(state, shown)
    if isinstance(missed, dict):
        # A frase vem pronta do catálogo da S3 (a tela da S7 recompõe a mesma frase se ela faltar).
        missed = {**missed, "text": rei_messages.missed_month_text(missed, state.get("owner"))}
    rei["due"] = {"missed_month": missed if isinstance(missed, dict) else None}

    # Rei 3: Visão atual (D4) e rascunho pela metade (C3), derivados.
    rei["overview"] = _overview(state, db, rei, messages, last_rei)
    rei["half_draft"] = _half_draft(state, db, now, rei, local_day)

    memory, memory_ends = _chat_memory(db, state, now)
    if memory_ends:
        expiries.append(memory_ends)
    midnight = datetime.combine(date.fromisoformat(local_day) + timedelta(days=1), time(0), tzinfo=tz)
    expiries.append(midnight)
    future = [moment for moment in expiries if moment > now]
    rei["next_expiry_at"] = min(future).isoformat() if future else None
    return rei, memory
