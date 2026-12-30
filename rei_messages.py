"""Textos do Rei 2: bom dia com lembrete, bom dia ao vivo e mês não batido (Rei 2, 3.15.0). Contrato em
``docs/rei2/contratos.md``.

Funções puras: sem relógio e sem banco. A S2 chama ``compose_day`` no ``open_day``, ``compose_opening_live`` no retrato
(``state.rei.live_message``, só para exibição) e ``missed_month_text`` para a tela do mês não batido.

Regras: valores sempre pelo formatador oficial (``chat_rules._brl``); só o recebido conta no progresso (a linha de progresso
é a de ``chat_rules._rei_progress_line``, com o previsto numa frase à parte); até 400 caracteres (``chat_rules.REPLY_LIMIT``)
sem depender do corte ``[:400]`` de ``open_day`` e sempre terminando em frase completa; textos neutros de gênero, sem gíria
no lembrete e no mês difícil, sem os sinais de "aproximadamente".
"""
from __future__ import annotations

import re

import chat_rules
import rei_initiatives

REMINDER_KINDS = rei_initiatives.REMINDER_KINDS
LIMIT = chat_rules.REPLY_LIMIT
# Pergunta final do bom dia sem lembrete (a mesma de chat_rules.day_opening). Com lembrete, ela sai (D4).
DAY_QUESTION = "Vamos fazer algum registro hoje ou veio só conferir?"
# Nome de empresa ou local dentro do lembrete: cortado aqui, com reticências, para a frase continuar inteira.
NAME_LIMIT = 48
NOT_YET_VALUE = "ainda não recebi"  # o interpretador responde "Certo, nada foi lançado." e nada é gravado

_RECEIVABLE_LINE = re.compile(r"^Tem R\$ [0-9.]+,[0-9]{2} de .+ previsto para [0-9]{2}/[0-9]{2}(?:/[0-9]{4})?\. Já caiu\?$")
_SHIFT_LINE = re.compile(r"^O trabalho de [0-9]{2}/[0-9]{2}(?:/[0-9]{4})? em .+ ainda está sem registro\. Ele aparece em “Esperando você”\.$")


def _name(text):
    text = " ".join(str(text or "").split())
    return text if len(text) <= NAME_LIMIT else text[:NAME_LIMIT - 1].rstrip() + "…"


def reminder_line(reminder, today):
    """Frase do lembrete. ``today`` é a data do retrato: a data leva o ano quando é de outro ano."""
    if reminder["kind"] == "receivable":
        return (f"Tem {chat_rules._brl(reminder['amount_cents'])} de {_name(reminder['source'])} previsto para "
                f"{chat_rules._day(reminder['due_on'], today)}. Já caiu?")
    return (f"O trabalho de {chat_rules._day(reminder['date'], today)} em {_name(reminder['place']) or 'local sem nome'} "
            f"ainda está sem registro. Ele aparece em “Esperando você”.")


def received_value(reminder, today):
    """Texto do botão [Já recebi]: valor, empresa e a data prevista do lançamento lembrado (J01, C12).

    "previsto para 27/12" no fim é o marcador da linha, não a data do recebimento: o interpretador tira o marcador antes de
    ler a mensagem (``chat_rules.DUE_HINT``) e o usa só para escolher entre lançamentos em aberto da mesma empresa com o mesmo
    valor (cliente de valor fixo). O cartão sai com a data de hoje e avisa ("Usei a data de hoje... toque em Editar"), como o
    botão "Recebi" da lista "Esperando você". Nada é gravado sem o Confirmar do cartão."""
    return (f"recebi {chat_rules._brl(reminder['amount_cents'])} de {' '.join(str(reminder['source']).split())} "
            f"previsto para {chat_rules._day(reminder['due_on'], today)}")


def _reminder_options(reminder, today):
    if reminder["kind"] == "receivable":
        return [chat_rules._option("Já recebi", received_value(reminder, today)), chat_rules._option("Ainda não", NOT_YET_VALUE)]
    return None  # turno que faltou: os botões de sempre


def _join(lines):
    return "\n".join(line for line in lines if line)


def compose_day(state, hour, reminders="all"):
    """Primeira conversa do dia (D4): bom dia com a meta e, no mesmo texto, no máximo um lembrete.

    Devolve ``{"greeting": str, "reply": str, "options": [{"label", "value"}], "initiative": {"kind": "opening",
    "reminder_kind": "receivable" | "missing_shift" | None}}``. ``reminders`` é 'all' ou 'off'
    (com 'off', nunca há lembrete; o bom dia continua). ``open_day`` grava ``initiative`` na marca ``rei_initiative:AAAA-MM-DD``.

    Sem lembrete, é exatamente o bom dia de ``chat_rules.day_opening``. Com lembrete, a pergunta final sai e entra a frase do
    lembrete; se o texto passasse de 400 caracteres, o lembrete sai (nunca há corte no meio de uma frase)."""
    opening = chat_rules.day_opening(state, hour)
    plain = {**opening, "initiative": {"kind": "opening", "reminder_kind": None}}
    try:
        reminder = rei_initiatives.opening_reminder(state, reminders)
        if not reminder:
            return plain
        progress = chat_rules._rei_progress_line(state)
        reply = _join([opening["greeting"], progress, reminder_line(reminder, state["date"])])
    except Exception:  # retrato estranho não impede o bom dia
        return plain
    if len(reply) > LIMIT:
        return plain
    options = _reminder_options(reminder, state["date"]) or opening["options"]
    return {"greeting": opening["greeting"], "reply": reply, "options": options,
            "initiative": {"kind": "opening", "reminder_kind": reminder["kind"]}}


def _opening_message(state):
    rei = state.get("rei") if isinstance(state.get("rei"), dict) else {}
    wanted = (rei.get("initiative") or {}).get("message_id") if isinstance(rei.get("initiative"), dict) else None
    messages = [m for m in state.get("messages") or [] if isinstance(m, dict) and m.get("role") == "assistant"]
    if wanted is not None:
        found = next((m for m in messages if m.get("id") == wanted), None)
        if found:
            return found
    return next((m for m in reversed(messages) if m.get("opening")), None)


def compose_opening_live(state):
    """Bom dia recomposto com os números atuais (P2, D6), só para exibição em ``state.rei.live_message``. Nunca é gravado em
    ``messages.text``. Devolve o texto ou None (sem bom dia no retrato).

    Mantém a saudação gravada (a hora é a da abertura) e a pergunta do dia; troca a linha de progresso pela atual (só o
    recebido conta). O lembrete gravado continua só enquanto ainda vale (o mesmo recebimento ainda vencido e em aberto, ou o
    mesmo trabalho ainda sem registro) e se os lembretes continuam ligados; resolvido, ele sai do texto."""
    message = _opening_message(state)
    if not message or not isinstance(message.get("text"), str) or not message["text"].strip():
        return None
    lines = message["text"].split("\n")
    rei = state.get("rei") if isinstance(state.get("rei"), dict) else {}
    try:
        progress = chat_rules._rei_progress_line(state)
        valid = set()
        if rei.get("reminders", "all") == "all":
            valid = {reminder_line(r, state["date"]) for r in rei_initiatives.reminder_candidates(state)}
    except Exception:  # retrato estranho: o texto gravado continua
        return message["text"]
    out, reminder, question = [lines[0]], None, None
    for line in lines[1:]:
        if line == DAY_QUESTION:
            question = line
        elif _RECEIVABLE_LINE.match(line) or _SHIFT_LINE.match(line):
            reminder = line if line in valid else None
        elif line:
            out.append(progress)
    out = list(dict.fromkeys(out))  # uma linha de progresso só
    for attempt in (_join(out + [reminder, question]), _join(out + [question]), _join(out)):
        if len(attempt) <= LIMIT:
            return attempt
    return chat_rules._clip(_join(out), LIMIT)


def reminder_buttons_valid(state, reminders):
    """[Já recebi] e [Ainda não] valem só enquanto o lembrete que os trouxe ainda aparece no bom dia ao vivo (revisão da
    integração, dados-02): mesma regra de ``compose_opening_live``. ``state["chat_options"]`` já é o da última mensagem; se ela
    traz um lembrete de recebimento que saiu (recebido pela lista, ou Lembretes diferentes de 'all'), os botões saem com ele,
    em vez de responder a uma pergunta que não está mais na tela (o [Já recebi] geraria um recebimento novo)."""
    messages = state.get("messages") or []
    last = messages[-1] if messages and isinstance(messages[-1], dict) else None
    lines = [line for line in str((last or {}).get("text") or "").split("\n") if _RECEIVABLE_LINE.match(line)]
    if not lines:
        return True
    if reminders != "all":
        return False
    try:
        valid = {reminder_line(r, state["date"]) for r in rei_initiatives.reminder_candidates(state)}
    except Exception:  # retrato estranho: os botões continuam como estavam
        return True
    return all(line in valid for line in lines)


def _month_label(month):
    return chat_rules.MONTH_LABELS[int(month[5:7]) - 1]


def missed_month_text(missed, owner=None):
    """Frase da tela de mês não batido. ``missed`` é ``state.rei.due.missed_month``
    (``{"month", "target_cents", "received_cents", "source"}``). Usa "até agora", sem vermelho, sem gíria e sem o previsto.

    Catálogo do esboço aprovado ("Mês que vira sem bater"), com o nome do mês no lugar de "esse mês" (a tela aparece já no
    mês seguinte)."""
    if not isinstance(missed, dict) or not missed.get("month"):
        return ""
    try:
        label = _month_label(str(missed["month"]))
        received = chat_rules._brl(int(missed.get("received_cents") or 0))
    except (TypeError, ValueError, IndexError):
        return ""
    name = " ".join(str(owner or "").split())[:40]
    head = f"{name}, até agora você recebeu {received} em {label}." if name else f"Até agora, você recebeu {received} em {label}."
    text = " ".join((head, "Nem todo mês é igual, e tudo bem.",
                     f"{label.capitalize()} não foi tão fácil, mas o Rei acredita muito no seu potencial.",
                     "O mês novo pode ser melhor. Vamos juntos nessa."))
    return chat_rules._clip(text, LIMIT)


# ---------------------------------------------------------------------------------------------------------------------------
# Rei 3 (3.16.0): stubs da S0 (docs/rei3/contratos.md, seções 4.4 e 6.7). A S5 é dona e substitui; nada aqui é chamado ainda.
PANEL_LINK = "#esperando-voce"


def compose_payday(state, slot, carry=None):
    """Mensagem dos pagamentos do dia (pedido 6). Stub: sem mensagem."""
    return None


def payday_buttons_valid(state, reminders):
    """Botões ainda válidos da mensagem de payday. Stub: nenhum."""
    return []


def place_message(place):
    """Mensagem pronta do local sem trabalho recente (A7). Stub: vazia."""
    return ""


def overview_receivables(state, month):
    """Linhas "A receber" com [Caiu!] da Visão atual (C12). Stub: nenhuma."""
    return []
