"""Estado do Rei no servidor (Rei 2, 3.15.0). Contrato em ``docs/rei2/contratos.md``, seções 2 e 2.1 a 2.5.

``enrich`` é chamada uma única vez no fim de ``Store.snapshot``, com a conexão da MESMA transação de leitura do retrato, e
acrescenta ``version``, ``generated_at``, ``rei`` e ``chat_memory``. Regras:
- só ACRESCENTA: os campos que o retrato já tinha continuam iguais (o filtro de ``chat_options`` da P5 fica em
  ``Store.snapshot``);
- nenhum número novo: o que é dinheiro vem do retrato (cálculo oficial); previsto nunca vira recebido;
- só lê o banco. As marcas ``rei_initiative:*``, ``rei_missed_shown:*`` e ``rei_reminders`` são gravadas por ``domain.py``.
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
WAITING_KINDS = ("question", "card", "initiative")
REMINDER_KINDS = ("receivable", "missing_shift")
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
# Kinds de proposta que mexem em valores: depois de confirmados, a Visão atual aparece (D4, C9 da crítica: com ticket_delete).
VALUE_KINDS = ("payment", "pending", "scheduled", "receive", "cancel_entry", "tickets", "ticket_delete", "close")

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
    }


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


def enrich(state, db, now):
    """Acrescenta ao retrato de ``Store.snapshot`` os campos da Rei 2 e devolve o mesmo dicionário.

    ``state``: o retrato já montado; ``db``: a conexão da MESMA transação de leitura do retrato; ``now``: o instante gravado
    ANTES do primeiro SELECT do retrato (``generated_at``). Sem conexão (só nos testes de forma), valores neutros.
    """
    reminders = read_reminders(db)
    state["version"] = compute_version(db, state.get("date")) if db is not None else VERSION_PREFIX + "0" * 16
    state["generated_at"] = now.isoformat(timespec="microseconds") if now is not None else None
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

    memory, memory_ends = _chat_memory(db, state, now)
    if memory_ends:
        expiries.append(memory_ends)
    midnight = datetime.combine(date.fromisoformat(local_day) + timedelta(days=1), time(0), tzinfo=tz)
    expiries.append(midnight)
    future = [moment for moment in expiries if moment > now]
    rei["next_expiry_at"] = min(future).isoformat() if future else None
    return rei, memory
