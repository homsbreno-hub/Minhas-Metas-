"""Estado do Rei no servidor (Rei 2, 3.15.0). Contrato em ``docs/rei2/contratos.md``, seções 1.1 a 1.3.

STUB DA S0: só a forma. Os valores são neutros (nada esperando, sem iniciativa, sem mês não batido) e nada aqui é chamado
pelo servidor ainda. Quem implementa é a S2 (dona deste arquivo, de ``domain.py`` e de ``server.py``).

Regras que a implementação precisa manter:
- ``enrich`` só ACRESCENTA ``version``, ``generated_at``, ``rei`` e ``chat_memory`` ao retrato; os campos existentes continuam
  iguais (o único ajuste permitido é o filtro de ``chat_options`` da seção 1.1, P5);
- nenhum número novo: valores vêm do cálculo oficial que já está no retrato (``calculations.goal_totals``,
  ``monthly_goals.monthly_state``); previsto nunca vira recebido;
- só lê o banco. As marcas ``rei_initiative:*`` e ``rei_missed_shown:*`` são gravadas por ``domain.py`` (S2), nunca aqui.
"""
from __future__ import annotations

VERSION_PREFIX = "v1:"
# Chave nova autorizada (D3): 'all' (padrão, sem a chave), 'opening_only' ou 'off'. Só acréscimo.
REMINDERS_KEY = "rei_reminders"
REMINDERS = ("all", "opening_only", "off")
DEFAULT_REMINDERS = "all"
# Marcas autorizadas (seção 2 do contrato). rei_celebrated:* já existe (rei_events.py, 3.14.0).
INITIATIVE_PREFIX = "rei_initiative:"      # rei_initiative:AAAA-MM-DD
MISSED_SHOWN_PREFIX = "rei_missed_shown:"  # rei_missed_shown:AAAA-MM
WAITING_KINDS = ("question", "card", "initiative")


def neutral_rei(reminders=DEFAULT_REMINDERS):
    """``state.rei`` sem nada esperando: o formato da seção 1.1 com valores neutros."""
    return {
        "waiting": {"count": 0, "items": []},
        "draft": {"active": False, "asked_message_id": None, "field": None},
        "initiative": None,
        "due": {"missed_month": None},
        "live_message": None,
        "as_of": {},
        "cards": {},
        "reminders": reminders if reminders in REMINDERS else DEFAULT_REMINDERS,
        "next_expiry_at": None,
    }


def compute_version(db, day):
    """``"v1:<16 hex>"`` a partir de agregados baratos (seção 1.2). A mesma função serve ``/api/version`` e ``/api/state``.

    STUB: devolve uma versão fixa. A S2 calcula com MAX(messages.id), MAX(ledger.changed_at), MAX(action_events.id),
    contagem e maior id de proposals pending, hash das linhas de meta e a data de hoje."""
    return VERSION_PREFIX + "0" * 16


def read_reminders(db):
    """Valor de ``rei_reminders`` (ou 'all' sem a chave ou com valor desconhecido). STUB: 'all'."""
    return DEFAULT_REMINDERS


def enrich(state, db, now):
    """Acrescenta ao retrato de ``Store.snapshot`` os campos da Rei 2 e devolve o mesmo dicionário.

    ``state``: o retrato já montado; ``db``: a conexão da MESMA transação de leitura do retrato; ``now``: datetime com fuso
    (``domain.now()``), para os campos que dependem do relógio. STUB: só acrescenta os campos ausentes, com valores neutros;
    nenhum campo existente muda.
    """
    state.setdefault("version", compute_version(db, state.get("date")))
    state.setdefault("generated_at", now.isoformat() if now is not None else None)
    state.setdefault("rei", neutral_rei())
    state.setdefault("chat_memory", None)
    return state
