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

from calculations import counts_in_monthly

import chat_rules
import rei_initiatives
import rei_voice

REMINDER_KINDS = rei_initiatives.REMINDER_KINDS
LIMIT = chat_rules.REPLY_LIMIT
# Pergunta final do bom dia sem lembrete (a mesma de chat_rules.day_opening). Com lembrete, ela sai (D4).
DAY_QUESTION = "Vamos fazer algum registro hoje ou veio só conferir?"
# Nome de empresa ou local dentro do lembrete: cortado aqui, com reticências, para a frase continuar inteira.
NAME_LIMIT = 48
NOT_YET_VALUE = "ainda não recebi"  # o interpretador responde "Certo, nada foi lançado." e nada é gravado

_RECEIVABLE_LINE = re.compile(r"^Tem R\$ [0-9.]+,[0-9]{2} de .+ previsto para [0-9]{2}/[0-9]{2}(?:/[0-9]{4})?\. Já caiu\?$")
_SHIFT_LINE = re.compile(r"^O trabalho de [0-9]{2}/[0-9]{2}(?:/[0-9]{4})? em .+ ainda está sem registro\. Ele aparece em “Esperando você”\.$")
# Rei 3 (A7): o lembrete do local sem trabalho recente.
_IDLE_LINE = re.compile(r"^Faz [0-9]+ dias sem trabalho em .+; você costuma ir (?:todo dia|a cada [0-9]+ dias)\. Quer uma mensagem pronta para mandar para lá\?$")
IDLE_LATER_VALUE = "agora não"  # [Agora não] do local sem trabalho recente: nada é gravado
# D13: [Não sugerir mais esse local]. O valor leva o nome do local; o servidor grava a marca rei_place_off:base:<chave> ao receber
# a mensagem (o toque no botão é a confirmação, sem cartão). Desfazer: "Locais que o Rei não sugere mais", em Empresas e ajustes.
PLACE_OFF_LABEL = "Não sugerir mais esse local"
PLACE_OFF_LEAD = "não sugerir mais "
PLACE_OFF_WHERE = "Para desfazer, vá em Empresas e ajustes, em “Locais que o Rei não sugere mais”."
PLACE_OFF_UNKNOWN = "Não achei esse local nos seus trabalhos. Nada foi gravado."
_PLACE_OFF = re.compile(r"^n[aã]o sugerir mais (?P<place>\S.*)$", re.I)
_THIS_PLACE = ("esse local", "este local")


def _name(text):
    text = " ".join(str(text or "").split())
    return text if len(text) <= NAME_LIMIT else text[:NAME_LIMIT - 1].rstrip() + "…"


def reminder_line(reminder, today):
    """Frase do lembrete. ``today`` é a data do retrato: a data leva o ano quando é de outro ano."""
    if reminder["kind"] == "receivable":
        return (f"Tem {chat_rules._brl(reminder['amount_cents'])} de {_name(reminder['source'])} previsto para "
                f"{chat_rules._day(reminder['due_on'], today)}. Já caiu?")
    if reminder["kind"] == "idle_place":
        median = int(reminder["median_days"])
        habit = "todo dia" if median == 1 else f"a cada {median} dias"
        return (f"Faz {int(reminder['idle_days'])} dias sem trabalho em {_name(reminder['place']) or 'local sem nome'}; você "
                f"costuma ir {habit}. Quer uma mensagem pronta para mandar para lá?")
    return (f"O trabalho de {chat_rules._day(reminder['date'], today)} em {_name(reminder['place']) or 'local sem nome'} "
            f"ainda está sem registro. Ele aparece em “Esperando você”.")


def received_value(reminder, today):
    """Texto do botão [Já recebi]: valor, empresa e a data prevista do lançamento lembrado (J01, C12).

    "previsto para 27/12" no fim é o marcador da linha, não a data do recebimento: o interpretador tira o marcador antes de
    ler a mensagem (``chat_rules.DUE_HINT``) e o usa só para escolher entre lançamentos em aberto da mesma empresa com o mesmo
    valor (cliente de valor fixo). O cartão sai com a data de hoje e avisa ("Usei a data de hoje... toque em Corrigir"), como o
    botão "Recebi" da lista "Esperando você". Nada é gravado sem o Confirmar do cartão.

    Rei 3: o mesmo texto é o valor dos botões dos pagamentos do dia (``compose_payday``) e das linhas [Caiu!] da Visão atual
    (``overview_receivables``); o cartão de recebimento continua com [Confirmar] e [Corrigir]."""
    return (f"recebi {chat_rules._brl(reminder['amount_cents'])} de {' '.join(str(reminder['source']).split())} "
            f"previsto para {chat_rules._day(reminder['due_on'], today)}")


def place_value(place):
    """Valor do botão [Ver mensagem pronta] do local sem trabalho recente (A7). O interpretador (S1) responde com
    ``place_message``; o app não envia nada a ninguém."""
    return f"mensagem pronta para {' '.join(str(place or '').split())}"


def place_off_value(place):
    """Valor do botão [Não sugerir mais esse local] (D13): "não sugerir mais <Local>"."""
    return PLACE_OFF_LEAD + " ".join(str(place or "").split())


def place_off_request(text):
    """O nome pedido numa mensagem "não sugerir mais <Local>" (o valor do botão da D13), ou None. "esse local" e "este local"
    devolvem "" (quem chama usa o local sugerido no bom dia de hoje)."""
    found = _PLACE_OFF.match(" ".join(str(text or "").split()))
    if not found:
        return None
    place = found.group("place").strip(" .!?")
    return "" if place.lower() in _THIS_PLACE else place


def place_off_reply(place, already=False):
    """Resposta do Rei ao [Não sugerir mais esse local] (D13): curta, com o lugar de desfazer."""
    name = _name(place) or "esse local"
    head = f"{name} já está fora das sugestões." if already else f"Certo, não vou mais sugerir {name}."
    return f"{head} {PLACE_OFF_WHERE}"


def _reminder_options(reminder, today):
    if reminder["kind"] == "receivable":
        return [chat_rules._option("Já recebi", received_value(reminder, today)), chat_rules._option("Ainda não", NOT_YET_VALUE)]
    if reminder["kind"] == "idle_place":
        return [chat_rules._option("Ver mensagem pronta", place_value(reminder["place"])), chat_rules._option("Agora não", IDLE_LATER_VALUE),
                chat_rules._option(PLACE_OFF_LABEL, place_off_value(reminder["place"]))]
    return None  # turno que faltou: os botões de sempre


def tone_line(state):
    """Frase de "quase lá" do catálogo da S3 (``rei_voice``), ou "": só com a meta ainda não batida e ``rei_voice.near_goal``
    verdadeiro. Sorteio estável pelo dia do retrato; sem marca. É acrescentada à linha de progresso, nunca no lugar dela: os
    números continuam os do cálculo oficial (``chat_rules._rei_progress_line``)."""
    try:
        progress = chat_rules._received_progress(state)
        if not progress["target"] or progress["have"] >= progress["target"] or not rei_voice.near_goal(state):
            return ""
        text = rei_voice.pick("near", str(state.get("date") or ""), {"name": chat_rules._owner(state)})
    except Exception:  # catálogo ou retrato estranho: o bom dia continua sem a frase
        return ""
    return " ".join(str(text or "").split())


def _progress(state):
    """Linha de progresso do bom dia: a oficial e, se houver, a frase de "quase lá" na mesma bolha."""
    line = chat_rules._rei_progress_line(state)
    tone = tone_line(state)
    return f"{line} {tone}" if tone else line


def _with_tone(opening, state):
    """O bom dia de ``chat_rules.day_opening`` com a frase de "quase lá" na linha de progresso, se couber em 400 caracteres."""
    tone = tone_line(state)
    lines = opening["reply"].split("\n")
    if not tone or len(lines) != 3 or lines[1] != chat_rules._rei_progress_line(state):
        return opening["reply"]
    reply = _join([lines[0], f"{lines[1]} {tone}", lines[2]])
    return reply if len(reply) <= LIMIT else opening["reply"]


def _join(lines):
    return "\n".join(line for line in lines if line)


def _lines(reply):
    """Bolhas do bom dia (Rei 3, B4): uma por linha, no máximo 3. A mensagem continua gravada como uma só."""
    return [line for line in str(reply).split("\n") if line][:3]


def compose_day(state, hour, reminders="all", recent_place_keys=()):
    """Primeira conversa do dia (D4): bom dia com a meta e, no mesmo texto, no máximo um lembrete.

    Devolve ``{"greeting": str, "reply": str, "lines": [str], "options": [{"label", "value"}], "initiative": {"kind":
    "opening", "reminder_kind": "receivable" | "missing_shift" | "idle_place" | None}}`` (com ``"place_key"`` no
    ``initiative`` quando o lembrete é ``idle_place``). ``reminders`` é 'all' ou 'off' (com 'off', nunca há lembrete; o bom dia
    continua). ``recent_place_keys``: os locais já sugeridos nos últimos 7 dias (A7). ``open_day`` grava ``initiative`` na marca
    ``rei_initiative:AAAA-MM-DD``. ``lines`` são as bolhas (até 3; Rei 3, B4), na ordem do texto.

    Sem lembrete, é o bom dia de ``chat_rules.day_opening`` (com a frase de "quase lá" do catálogo na linha de progresso, quando
    couber). Com lembrete, a pergunta final sai e entra a frase do lembrete; se o texto passasse de 400 caracteres, o lembrete
    sai (nunca há corte no meio de uma frase). Os pagamentos com data de hoje nunca entram no bom dia (Rei 3, D7)."""
    opening = chat_rules.day_opening(state, hour)
    try:
        reply = _with_tone(opening, state)
    except Exception:  # retrato estranho não impede o bom dia
        reply = opening["reply"]
    plain = {**opening, "reply": reply, "lines": _lines(reply), "initiative": {"kind": "opening", "reminder_kind": None}}
    try:
        reminder = rei_initiatives.opening_reminder(state, reminders, recent_place_keys)
        if not reminder:
            return plain
        reply = _join([opening["greeting"], _progress(state), reminder_line(reminder, state["date"])])
        if len(reply) > LIMIT:  # sem a frase de "quase lá", o lembrete ainda pode caber
            reply = _join([opening["greeting"], chat_rules._rei_progress_line(state), reminder_line(reminder, state["date"])])
    except Exception:  # retrato estranho não impede o bom dia
        return plain
    if len(reply) > LIMIT:
        return plain
    options = _reminder_options(reminder, state["date"]) or opening["options"]
    initiative = {"kind": "opening", "reminder_kind": reminder["kind"]}
    if reminder["kind"] == "idle_place":
        initiative["place_key"] = reminder["place_key"]
    return {"greeting": opening["greeting"], "reply": reply, "lines": _lines(reply), "options": options, "initiative": initiative}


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
        plain_progress = chat_rules._rei_progress_line(state)
        progress = _progress(state)
        valid = _valid_reminder_lines(state) if rei.get("reminders", "all") == "all" else set()
    except Exception:  # retrato estranho: o texto gravado continua
        return message["text"]
    out, reminder, question = [lines[0]], None, None
    for line in lines[1:]:
        if line == DAY_QUESTION:
            question = line
        elif _RECEIVABLE_LINE.match(line) or _SHIFT_LINE.match(line) or _IDLE_LINE.match(line):
            reminder = line if line in valid else None
        elif line:
            out.append(progress)
    out = list(dict.fromkeys(out))  # uma linha de progresso só
    plain_out = [plain_progress if line == progress else line for line in out]
    for attempt in (_join(out + [reminder, question]), _join(out + [question]), _join(plain_out + [reminder, question]),
                    _join(plain_out + [question]), _join(plain_out)):
        if len(attempt) <= LIMIT:
            return attempt
    return chat_rules._clip(_join(plain_out), LIMIT)


def _valid_reminder_lines(state):
    """Frases de lembrete que ainda valem agora: vencido em aberto, turno ainda sem registro e (A7) local ainda parado. O local
    vale enquanto continua entre os parados do dia (``idle_places``, sem olhar as sugestões recentes, que já incluem a de hoje)."""
    today = state["date"]
    lines = {reminder_line(r, today) for r in rei_initiatives.reminder_candidates(state)}
    return lines | {reminder_line(r, today) for r in rei_initiatives.idle_places(state)}


def reminder_buttons_valid(state, reminders):
    """[Já recebi] e [Ainda não] valem só enquanto o lembrete que os trouxe ainda aparece no bom dia ao vivo (revisão da
    integração, dados-02): mesma regra de ``compose_opening_live``. ``state["chat_options"]`` já é o da última mensagem; se ela
    traz um lembrete de recebimento que saiu (recebido pela lista, ou Lembretes diferentes de 'all'), os botões saem com ele,
    em vez de responder a uma pergunta que não está mais na tela (o [Já recebi] geraria um recebimento novo)."""
    messages = state.get("messages") or []
    last = messages[-1] if messages and isinstance(messages[-1], dict) else None
    lines = [line for line in str((last or {}).get("text") or "").split("\n") if _RECEIVABLE_LINE.match(line) or _IDLE_LINE.match(line)]
    if not lines:
        return True
    if reminders != "all":
        return False
    try:
        valid = _valid_reminder_lines(state)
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
# Rei 3 (3.16.0), fatia S5: pagamentos do dia (pedido 6, seção 4.4 do contrato), mensagem pronta do local sem trabalho recente
# (A7) e linhas "A receber" da Visão atual (C12). Puro: a S4 grava a mensagem, a marca e os botões.

PANEL_LINK = "#esperando-voce"  # botão que é link de painel (seção 9.3): abre "Esperando você", nada vai ao chat
BUTTON_LIMIT = 40
MAX_BUTTONS = chat_rules.MAX_OPTIONS  # 8
COMPACT_BUTTONS = 3
PAYDAY_KEY_PREFIX = "payday:"  # request_key da mensagem dos pagamentos do dia: payday:<AAAA-MM-DD>:<HH> (seção 5.1)

_RECEIPT_VALUE = re.compile(r"^recebi (R\$ [0-9.]+,[0-9]{2}) de (.+) previsto para ([0-9]{2}/[0-9]{2})(?:/[0-9]{4})?$")


def _button(prefix, name, suffix=""):
    """Rótulo de até 40 caracteres: o nome é cortado (com reticências) para o prefixo e o sufixo caberem inteiros."""
    name = " ".join(str(name or "").split())
    room = BUTTON_LIMIT - len(prefix) - len(suffix)
    if room < 4:
        return None
    if len(name) > room:
        name = name[:room - 1].rstrip() + "…"
    return f"{prefix}{name}{suffix}"


def _groups(items):
    """Itens agrupados por empresa (``place_key``) e valor, na ordem do primeiro de cada grupo (C2)."""
    groups = {}
    for row in items:
        groups.setdefault((rei_initiatives.place_key(row.get("source")), row["amount_cents"]), []).append(row)
    return list(groups.values())


def _part(group):
    head = f"{chat_rules._brl(group[0]['amount_cents'])} de {_name(group[0].get('source'))}"
    return head if len(group) == 1 else f"{len(group)} × {head}"


def _and(parts):
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " e " + parts[-1]


def _add(out, option):
    """Acrescenta sem repetir valor nem rótulo (nunca dois botões iguais)."""
    if option and all(o["value"] != option["value"] and o["label"] != option["label"] for o in out):
        out.append(option)
        return True
    return False


def _payday_own(items, today, compact):
    """Os botões da própria mensagem: recebimentos (ou [Já recebi] com 1 item), [Ver na lista]/[Ver todos] e [Ainda não] por
    último. Grupo repetido (mesma empresa e valor) não ganha botão de recebimento: ganha [Ver na lista] (C2)."""
    if len(items) == 1:
        return [chat_rules._option("Já recebi", received_value(items[0], today))], []
    receipts, link = [], None
    for group in _groups(items):
        option = None
        if len(group) == 1:
            label = _button(f"Recebi {chat_rules._brl(group[0]['amount_cents'])} · ", group[0].get("source"))
            option = chat_rules._option(label, received_value(group[0], today)) if label else None
        if option is None or (compact and len(receipts) >= COMPACT_BUTTONS) or not _add(receipts, option):
            link = link or ("Ver todos" if compact else "Ver na lista")
    if compact:
        link = "Ver todos" if len(receipts) < len(items) else link
    return receipts, [chat_rules._option(link, PANEL_LINK)] if link else []


def _carried(carry):
    """Botões do bom dia que vão junto (``carry``, seção 4.4): o [Já recebi] do vencido ganha nome e data; o [Ainda não] é o mesmo
    da mensagem dos pagamentos; os demais (genéricos) vêm depois, na ordem em que estavam."""
    receipts, generic = [], []
    for option in carry or []:
        if not isinstance(option, dict) or not option.get("label") or not option.get("value"):
            continue
        value = str(option["value"])
        if value == NOT_YET_VALUE:
            continue
        found = _RECEIPT_VALUE.match(value)
        off = place_off_request(value)
        if found:
            label = _button("Já recebi · ", found[2], f" ({found[3]})") or "Já recebi"
            receipts.append({"label": label, "value": value})
        elif off:
            # D13: longe da frase do lembrete, "esse local" não diria qual; o botão ganha o nome.
            generic.append({"label": _button("Não sugerir mais · ", off) or PLACE_OFF_LABEL, "value": value})
        else:
            generic.append({"label": str(option["label"]), "value": value})
    return receipts, generic


def _payday_text(items, compact):
    if len(items) == 1:
        return f"Hoje tem {_part(items)} para receber. Já caiu?"
    if compact:
        total = sum(row["amount_cents"] for row in items)
        return f"Hoje tem {len(items)} pagamentos para receber, {chat_rules._brl(total)} no total. Já caíram?"
    return f"Hoje tem {len(items)} pagamentos para receber: {_and([_part(g) for g in _groups(items)])}. Já caíram?"


def compose_payday(state, slot, carry=None):
    """Mensagem dos pagamentos do dia (pedido 6, seção 4.4), ou None sem item. ``slot`` é o horário ("09", "13" ou "19"; o
    texto é o mesmo nos três). ``carry``: os botões do bom dia de hoje, quando ele é a última mensagem do Rei e os botões dele
    ainda valem (a S4 decide com ``reminder_buttons_valid``); eles vão junto, sem repetir.

    Devolve ``{"reply", "options", "entry_ids"}``. ``entry_ids``: os itens do horário (para a marca ``rei_payday``). D14: só
    entram os que já eram a receber de hoje às 09:00, 13:00 ou 19:00 de ``slot`` (``payday_items(state, at=...)``); o lançado
    depois do horário fica para o próximo.
    - 1 item: "Hoje tem R$ 200,00 de X para receber. Já caiu?" [Já recebi] [Ainda não];
    - 2 ou mais: a lista ("2 × R$ 200,00 de X" para a mesma empresa com o mesmo valor) e um [Recebi R$ … · Nome] por item
      (o repetido ganha [Ver na lista], link de painel), depois [Ainda não];
    - mais de 400 caracteres ou de 8 botões: forma curta (quantidade e total) com os 3 primeiros botões, [Ver todos] e
      [Ainda não]; se ainda passar de 8, saem os botões genéricos do bom dia a partir do último.
    Ordem: os recebimentos desta mensagem, o [Já recebi] do vencido do bom dia, [Ver na lista]/[Ver todos], [Ainda não] e os
    genéricos do bom dia. Cada botão de recebimento abre o cartão com a data de hoje; nada é gravado sem Confirmar."""
    today = str(state["date"])
    if slot not in rei_initiatives.PAYDAY_SLOTS:
        return None
    items = rei_initiatives.payday_items(state, at=rei_initiatives.slot_at(today, slot))
    if not items:
        return None
    carried, generic = _carried(carry)
    not_yet = chat_rules._option("Ainda não", NOT_YET_VALUE)
    for compact in (False, True):
        if compact and len(items) == 1:
            break
        reply = _payday_text(items, compact)
        own, link = _payday_own(items, today, compact)
        options = []
        for option in own + carried + link + [not_yet]:
            _add(options, option)
        for option in generic:
            _add(options, option)
        if len(reply) <= LIMIT and len(options) <= MAX_BUTTONS:
            break
    if len(options) > MAX_BUTTONS:  # saem os genéricos a partir do último; o [Ainda não] fica sempre
        options = options[:MAX_BUTTONS]
        if not_yet not in options:
            options = options[:MAX_BUTTONS - 1] + [not_yet]
    return {"reply": chat_rules._clip(reply, LIMIT), "options": options, "entry_ids": [row["id"] for row in items]}


def is_payday_message(message):
    """A mensagem dos pagamentos do dia, pelo ``request_key`` gravado pela S4 (``payday:<dia>:<HH>``)."""
    return isinstance(message, dict) and message.get("role", "assistant") == "assistant" and \
        str(message.get("request_key") or "").startswith(PAYDAY_KEY_PREFIX)


def payday_buttons_valid(state, reminders):
    """Os botões (``state["chat_options"]``) que ainda valem, quando a última mensagem é a dos pagamentos do dia; senão, os
    mesmos botões. Mesma ideia de ``reminder_buttons_valid``: o botão de recebimento vale só enquanto o item dele ainda está
    nos ``payday_items`` (ou, o [Já recebi] do vencido que veio do bom dia, enquanto ele ainda é lembrado); sem item nenhum, ou
    com Lembretes diferentes de 'all', saem todos, inclusive [Ainda não]. Os genéricos do bom dia ficam."""
    options = [o for o in state.get("chat_options") or [] if isinstance(o, dict)]
    messages = state.get("messages") or []
    if not options or not messages or not is_payday_message(messages[-1]):
        return options
    if reminders != "all":
        return []
    try:
        items = rei_initiatives.payday_items(state)
        if not items:
            return []
        today = str(state["date"])
        valid = {received_value(row, today) for row in items}
        valid |= {received_value(r, today) for r in rei_initiatives.reminder_candidates(state) if r["kind"] == "receivable"}
    except Exception:  # retrato estranho: os botões continuam como estavam
        return options
    return [o for o in options if not _RECEIPT_VALUE.match(str(o.get("value") or "")) or o.get("value") in valid]


def place_message(place):
    """Mensagem pronta do A7 para a pessoa copiar e mandar ao local, se quiser: neutra, sem valores e sem datas. O app não
    envia nada."""
    name = _name(place)
    where = f" em {name}" if name else ""
    return (f"Oi! Tudo bem? Estou com horários livres nos próximos dias. Se precisarem de alguém{where}, é só me chamar.")


def overview_receivables(state, month):
    """Linhas "A receber" da Visão atual (C12): até 5 lançamentos "a receber" (``pending``) com data prevista no ``month``, que
    contam na meta desse mês (``calculations.counts_in_monthly``: salário nunca; projeto a partir de 2027), da data prevista
    mais antiga para a mais nova. Agendados não entram (o valor ainda se confirma no trabalho).

    Cada linha: ``{"entry_id", "label", "value", "aria"}``. ``label`` é o texto da linha ("R$ 200,00 de X · 05/01"); o botão é
    sempre [Caiu!] (desenho da S6); ``value`` é o de ``received_value`` (abre o cartão de recebimento com a data de hoje, nada é
    gravado sem Confirmar); ``aria`` é o nome acessível do botão."""
    month, today = str(month or ""), str(state.get("date") or "")
    rows = [row for row in state.get("ledger") or []
            if isinstance(row, dict) and row.get("status") == "pending" and str(row.get("due_on") or "")[:7] == month and month
            and isinstance(row.get("amount_cents"), int) and row["amount_cents"] > 0
            and counts_in_monthly(row.get("income_category"), month)]
    rows.sort(key=lambda row: (str(row["due_on"]), str(row.get("id") or "")))
    out = []
    for row in rows[:5]:
        amount, name, day = chat_rules._brl(row["amount_cents"]), _name(row.get("source")), chat_rules._day(row["due_on"], today)
        out.append({"entry_id": row.get("id"), "label": f"{amount} de {name} · {day}", "value": received_value(row, today)[:200],
                    "aria": f"Abrir o recebimento de {amount} de {name}, previsto para {day}"})
    return out
