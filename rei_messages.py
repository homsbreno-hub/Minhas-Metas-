"""Textos do Rei 2: bom dia com lembrete, bom dia ao vivo e mês não batido (Rei 2, 3.15.0). Contrato em
``docs/rei2/contratos.md``.

STUB DA S0: ``compose_day`` repete hoje o bom dia atual (``chat_rules.day_opening``), sem lembrete; os outros devolvem vazio.
Quem implementa é a S3 (dona deste arquivo e de ``rei_initiatives.py``). Funções puras: sem relógio e sem banco.

Regras: valores sempre pelo formatador oficial; só o recebido conta no progresso (previsto à parte); até 400 caracteres
(``chat_rules.REPLY_LIMIT``) sem depender do corte de ``open_day``; textos neutros de gênero, sem os sinais de "aproximadamente".
"""
from __future__ import annotations

import chat_rules

REMINDER_KINDS = ("receivable", "missing_shift")


def compose_day(state, hour, reminders="all"):
    """Primeira conversa do dia (D4): bom dia com a meta e, no mesmo texto, no máximo um lembrete.

    Devolve ``{"greeting": str, "reply": str, "options": [{"label", "value"}], "initiative": {"kind": "opening",
    "reminder_kind": "receivable" | "missing_shift" | None}}``. ``reminders`` é 'all', 'opening_only' ou 'off'
    (com os dois últimos, nunca há lembrete). ``open_day`` grava ``initiative`` na marca ``rei_initiative:AAAA-MM-DD``.

    STUB: o bom dia de hoje, sem lembrete."""
    opening = chat_rules.day_opening(state, hour)
    return {**opening, "initiative": {"kind": "opening", "reminder_kind": None}}


def compose_opening_live(state):
    """Bom dia recomposto com os números atuais (P2, D6), só para exibição em ``state.rei.live_message``. Nunca é gravado em
    ``messages.text``. Devolve o texto ou None. STUB: None."""
    return None


def missed_month_text(missed, owner=None):
    """Frase da tela de mês não batido. ``missed`` é ``state.rei.due.missed_month``
    (``{"month", "target_cents", "received_cents", "source"}``). Usa "até agora", sem vermelho, sem gíria. STUB: ''."""
    return ""
