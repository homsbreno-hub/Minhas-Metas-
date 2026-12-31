"""Iniciativas do Rei: lembrete do bom dia e elegibilidade do mês não batido (Rei 2, 3.15.0). Contrato em
``docs/rei2/contratos.md``.

Funções puras: recebem o retrato (``Store.snapshot``) e o que foi lido do banco; sem relógio e sem banco.

Regras: previsto nunca entra no recebido; números só do cálculo oficial (``monthly_cycles`` do retrato ou o retrato
``monthly_closed:`` do mês encerrado, D7); escopo mensal datado (#91) já aplicado por ``monthly_goals.monthly_state``;
nada de regra nova: o turno que faltou lançar é o porte exato de ``MetaPresentation.agendaNeedsAction`` com data anterior a
hoje (o mesmo filtro da lista "Esperando você", ``static/central.js``), com teste de paridade em
``tests/test_rei2_paridade_agenda.cjs``.
"""
from __future__ import annotations

import unicodedata
from datetime import date, datetime, time
from fractions import Fraction
from zoneinfo import ZoneInfo


# Mês em que a Rei 2 é publicada. A primeira tela de mês não batido possível é a do mês seguinte (fevereiro de 2027).
REI2_DEPLOY_MONTH = "2027-01"
MISSED_MONTH_LAST_DAY = 7  # a tela só aparece do dia 1 ao dia 7

# Ordem = prioridade no bom dia (D4 da Rei 2; Rei 3, A7: o local sem trabalho recente vem por último).
REMINDER_KINDS = ("receivable", "missing_shift", "idle_place")


def place_key(name):
    """``operations.place_key`` (seção 5.1), importado na hora: ``operations`` importa ``rei_state``, que importa
    ``REMINDER_KINDS`` deste módulo; o import no topo fechava um ciclo quando este módulo era o primeiro a ser carregado."""
    from operations import place_key as key
    return key(name)


# ---------------------------------------------------------------- porte de static/presentation.js (paridade)

_ACCENTS = (chr(0x0300), chr(0x036F))  # a faixa /[\u0300-\u036f]/ de placeKey

def _place_key(name):
    """``placeKey`` de presentation.js: NFKD, sem os acentos U+0300 a U+036F, minúsculas e espaços simples."""
    text = unicodedata.normalize("NFKD", str(name or ""))
    text = "".join(ch for ch in text if not _ACCENTS[0] <= ch <= _ACCENTS[1]).lower()
    return " ".join(text.split())


def _agenda_place(job, workplaces):
    """``agendaPlace``: o cliente do trabalho pelo id; agenda antiga sem id, pelo nome do local."""
    for place in workplaces or []:
        if job.get("workplace_id"):
            if place.get("id") == job.get("workplace_id"):
                return place
        elif _place_key(place.get("name")) == _place_key(job.get("place")):
            return place
    return None


def _client_category(place):
    return "project" if place and place.get("category") == "project" else "freelance"


def _job_pay_mode(job, workplaces):
    """``jobPayMode(job, {workplaces})``."""
    place = _agenda_place(job, workplaces)
    return job.get("pay_mode") or (place.get("mode") if place else None) or None


def _find_entry(ledger, ident):
    return next((row for row in ledger or [] if row.get("id") == ident), None)


def _agenda_awaits_payment(job, ledger, workplaces):
    """``agendaAwaitsPayment``: valor fixo de freelance confirmado e com lançamento ligado (agendado ou a receber)."""
    if not job or job.get("state") != "confirmed" or not job.get("entry_id"):
        return None
    place = _agenda_place(job, workplaces)
    if _job_pay_mode(job, workplaces) != "fixed" or (place and _client_category(place) != "freelance"):
        return None
    entry = _find_entry(ledger, job.get("entry_id"))
    return entry if entry and entry.get("status") in ("scheduled", "pending") else None


def agenda_needs_action(job, ledger, workplaces):
    """Porte exato de ``MetaPresentation.agendaNeedsAction`` (static/presentation.js), com teste de paridade."""
    if job.get("state") in ("cancelled", "worked"):
        return False
    if _agenda_awaits_payment(job, ledger, workplaces):
        return False
    entry = _find_entry(ledger, job.get("entry_id")) if job.get("entry_id") else None
    return not entry or entry.get("status") not in ("received", "pending", "cancelled")


# ---------------------------------------------------------------- lembrete do bom dia (D4)

def overdue_receivables(state):
    """Recebimentos previstos já vencidos (data prevista anterior a hoje), do mais antigo ao mais novo.

    Lidos de ``state["due"]`` (a mesma lista "Esperando você": a receber e agendados com data até hoje). Vencido é a data
    prevista antes de hoje, como o "Pagamento atrasado" de ``MetaPresentation.status``; o que vence hoje ainda não é lembrado.
    Fica de fora o que a pessoa já marcou hoje como "ainda não recebido" (``checked_today``)."""
    today = str(state.get("date") or "")
    rows = [row for row in state.get("due") or []
            if row.get("status") in ("pending", "scheduled") and row.get("due_on") and str(row["due_on"]) < today
            and isinstance(row.get("amount_cents"), int) and row["amount_cents"] > 0 and not row.get("checked_today")]
    return sorted(rows, key=lambda row: (str(row["due_on"]), str(row.get("id") or "")))


def missing_shifts(state):
    """Trabalhos da agenda de dias anteriores a hoje que ainda esperam registro (mesmo filtro de "Esperando você")."""
    today = str(state.get("date") or "")
    ledger, workplaces = state.get("ledger") or [], state.get("workplaces") or []
    jobs = [job for job in state.get("schedule") or []
            if job.get("date") and str(job["date"]) < today and agenda_needs_action(job, ledger, workplaces)]
    return sorted(jobs, key=lambda job: (str(job["date"]), str(job.get("id") or "")))


def _receivable(row):
    return {"kind": "receivable", "entry_id": row.get("id"), "source": str(row.get("source") or ""),
            "amount_cents": row["amount_cents"], "due_on": row["due_on"]}


def _missing_shift(job, state):
    place = _agenda_place(job, state.get("workplaces"))
    name = (place.get("name") if place else None) or job.get("place") or ""
    return {"kind": "missing_shift", "agenda_id": job.get("id"), "date": job["date"], "place": str(name)}


def reminder_candidates(state):
    """Todos os lembretes possíveis agora, na ordem de prioridade (D4): recebimentos vencidos, depois turnos que faltaram."""
    return [_receivable(row) for row in overdue_receivables(state)] + [_missing_shift(job, state) for job in missing_shifts(state)]


def opening_reminder(state, reminders="all", recent_place_keys=()):
    """O lembrete do bom dia (D4), ou None. Prioridade: o recebimento previsto vencido mais antigo de ``state["due"]``
    (``{"kind": "receivable", "entry_id", "source", "amount_cents", "due_on"}``); sem ele, o turno que faltou lançar
    (``{"kind": "missing_shift", "agenda_id", "date", "place"}``); sem os dois, a partir de 08/01/2027 (Rei 3, A7), o local
    sem trabalho recente (``idle_place``), fora dos ``recent_place_keys``. Com ``reminders`` diferente de 'all': None.

    Os pagamentos com data de hoje nunca entram aqui (D7 da Rei 3): eles vêm nos horários de ``payday_schedule``."""
    if reminders != "all":
        return None
    candidates = reminder_candidates(state)
    if candidates:
        return candidates[0]
    try:
        return idle_place(state, recent_place_keys)
    except (TypeError, ValueError, KeyError):  # retrato estranho: sem lembrete de local, o bom dia continua
        return None


# ---------------------------------------------------------------- mês não batido

def previous_month(month):
    year, number = int(month[:4]), int(month[5:7])
    return f"{year - (number == 1):04}-{(number - 2) % 12 + 1:02}"


def missed_month(state, shown_months, deploy_month=REI2_DEPLOY_MONTH):
    """Mês anterior não batido, ou None. ``shown_months``: os meses com a marca ``rei_missed_shown:AAAA-MM``.

    Elegível quando: dia de hoje (``state["date"]``) entre 1 e 7; mês anterior >= ``deploy_month``; meta do mês anterior
    maior que 0; recebido menor que a meta; o mês não está em ``shown_months``. Devolve
    ``{"month", "target_cents", "received_cents", "source": "retrato" | "ciclo"}``.

    O recebido é o do ciclo oficial (``monthly_cycles``, que já aplica o escopo mensal datado, #91: salário nunca; antes de
    2027-01 só freelance) ou, com o mês encerrado, o do retrato do encerramento (D7). Previsto nunca entra: o recebido mais o
    a receber pode passar da meta e a tela aparece do mesmo jeito. Mês fora do período da meta geral não tem ciclo e não é
    elegível."""
    try:
        today = str(state.get("date") or "")
        if len(today) != 10 or not 1 <= int(today[8:10]) <= MISSED_MONTH_LAST_DAY:
            return None
        month = previous_month(today[:7])
    except (TypeError, ValueError):
        return None
    if month < str(deploy_month) or month in set(shown_months or ()):
        return None
    cycle = next((c for c in state.get("monthly_cycles") or [] if isinstance(c, dict) and c.get("month") == month), None)
    if not cycle:
        return None
    closed = cycle.get("closed")
    numbers, source = (closed, "retrato") if isinstance(closed, dict) else (cycle, "ciclo")
    target, received = numbers.get("target_cents"), numbers.get("received_cents")
    if not isinstance(target, int) or isinstance(target, bool) or target <= 0:
        return None
    if not isinstance(received, int) or isinstance(received, bool) or received >= target:
        return None
    return {"month": month, "target_cents": target, "received_cents": received, "source": source}


# ---------------------------------------------------------------------------------------------------------------------------
# Rei 3 (3.16.0), fatia S5: pagamentos do dia (pedido 6, D5, D6, D7) e local sem trabalho recente (A7). Contrato em
# docs/rei3/contratos.md, seções 4 e 6.6. Puro: relógio, marcas e Lembretes vêm de fora (a S4 lê o banco e grava as marcas).

PAYDAY_SLOTS = ("09", "13", "19")
IDLE_PLACE_FROM = "2027-01-08"
# O mesmo fuso de domain.TZ (conferido em tests/test_rei3_pagamentos_dia.py). Não importa domain: domain importa este módulo.
TZ = ZoneInfo("America/Sao_Paulo")
# A7 (regra da S0, conservadora): pelo menos 3 datas de trabalho; parado há max(2 × mediana, 14) dias ou mais; último trabalho
# há no máximo 120 dias.
IDLE_MIN_DATES = 3
IDLE_MIN_DAYS = 14
IDLE_MAX_DAYS = 120
_WORK_CATEGORIES = ("freelance", "project")


def payday_items(state, at=None):
    """Pagamentos do dia (D5): linhas de ``state["ledger"]`` "a receber" (``pending``) com ``due_on`` igual a hoje, valor maior
    que 0 e sem ``checked_today`` (o "não recebi" confirmado hoje pela lista "Esperando você" tira o item do dia, como na Rei 2).

    Agendados (``scheduled``) nunca entram (C1: valor ainda estimado, turno por hora, RT166 sem comissão), nem cancelados. O
    [Ainda não] não grava nada e por isso não tira o item (D6). Ordem: do lançamento mais antigo para o mais novo.

    ``at`` (D14): só os que já eram assim naquele instante (o horário 09:00, 13:00 ou 19:00), pela ``pending_since`` de cada
    linha. Sem ``at``, todos os de agora."""
    today = str(state.get("date") or "")
    rows = [row for row in state.get("ledger") or []
            if isinstance(row, dict) and row.get("status") == "pending" and today and str(row.get("due_on") or "") == today
            and isinstance(row.get("amount_cents"), int) and not isinstance(row.get("amount_cents"), bool)
            and row["amount_cents"] > 0 and not row.get("checked_today")]
    if at is not None:
        limit = _moment(at)
        rows = [row for row in rows if (since := pending_since(row)) is not None and since <= limit]
    return sorted(rows, key=lambda row: (str(row.get("created_at") or ""), str(row.get("id") or "")))


def pending_since(row):
    """Desde quando a linha está como está agora (D14), ou None quando não dá para saber.

    O lançamento não tem "atualizado em"; o que existe é o ``created_at`` da linha e o ``changed_at`` do retrato (o
    ``created_at`` da última ação registrada em ``action_events`` para ela, sem as desfeitas: toda mudança de valor, data,
    situação ou origem passa por ``operations._ledger_change``, que registra a ação). Vale o mais novo dos dois: uma linha
    que mudou depois de um horário (data trocada para hoje, programado que virou a receber, recebido desfeito) conta como
    nova a partir da mudança, mesmo que já fosse "a receber" de hoje antes (conservador: a mensagem espera o próximo
    horário, nunca sai antes). Horário ilegível ou ausente: None (a linha não conta em horário nenhum; aparece como vencida
    no bom dia seguinte, como qualquer a receber)."""
    found = []
    for field in ("created_at", "changed_at"):
        value = row.get(field)
        if value in (None, ""):
            continue
        try:
            found.append(_moment(value))
        except (TypeError, ValueError):
            return None
    return max(found) if found else None


def _moment(value):
    """Datetime no fuso de São Paulo. Aceita o ISO gravado nas marcas; sem fuso, é horário de São Paulo."""
    if value is None:
        return None
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    # ``date`` com hora, e não ``isinstance(value, datetime)``: com o relógio fixado dos testes de navegador
    # (tests/browser/fixed_clock.py), ``datetime`` é uma subclasse e o ``now()`` do domínio devolve o datetime de base.
    if not (isinstance(value, date) and hasattr(value, "hour")):
        raise TypeError("horário inválido")
    return value.replace(tzinfo=TZ) if value.tzinfo is None else value.astimezone(TZ)


def slot_at(day, slot):
    """09:00, 13:00 ou 19:00 de ``day`` em São Paulo."""
    return datetime.combine(date.fromisoformat(str(day)), time(int(slot)), tzinfo=TZ)


def payday_schedule(day, opening_at, now, done_slots, has_items, reminders, slot_has_items=None):
    """Seção 4.2 do contrato em função pura. ``opening_at``: o ``at`` da marca ``rei_initiative:<day>`` (o bom dia de hoje), ou
    None; ``now``: o relógio; ``done_slots``: os horários de ``day`` que já têm a marca ``rei_payday:base:<day>:<HH>``;
    ``has_items``: ``payday_items`` (os de agora) não está vazio; ``reminders``: 'all' ou 'off'; ``slot_has_items`` (D14):
    ``payday_items(state, at=<o último horário já passado>)`` não está vazio, ou seja, havia a receber de hoje já naquele
    horário (None: o mesmo que ``has_items``).

    - ``slot``: o último horário já passado (``hora <= now``), ou None;
    - ``due``: ``slot`` é elegível agora: Lembretes em 'all', bom dia hoje, horário depois do bom dia (``hora > opening_at``),
      sem marca e com item que já era a receber de hoje NAQUELE horário (``slot_has_items``, D14: o lançado depois espera o
      próximo horário; depois das 19h, o dia seguinte). Horários anteriores ao último já passado nunca valem (app fechado: só
      o último);
    - ``after_last``: o bom dia foi a partir das 19:00 (inclusive 19:00 em ponto; D7). Nesse caso o horário 19 vale mesmo sem
      ser depois do bom dia: a mensagem dos pagamentos vem logo depois do bom dia (a S4 a grava dentro do ``open_day``);
    - ``next_slot``/``next_at``: o próximo horário de hoje que ainda pode ficar elegível (depois de agora e do bom dia), só
      com item agora (``has_items``: o que é a receber de hoje agora já o será no próximo horário) e Lembretes em 'all'.
    """
    out = {"slot": None, "due": False, "next_slot": None, "next_at": None, "after_last": False}
    now, opening = _moment(now), _moment(opening_at)
    if now is None:
        return out
    times = [(slot, slot_at(day, slot)) for slot in PAYDAY_SLOTS]
    passed = [slot for slot, at in times if at <= now]
    out["slot"] = passed[-1] if passed else None
    if opening is None:
        return out
    out["after_last"] = opening >= times[-1][1]
    active = reminders == "all" and bool(has_items)
    counted = bool(has_items) if slot_has_items is None else bool(slot_has_items)
    if out["slot"] is not None and active and counted and out["slot"] not in set(done_slots or ()):
        at = dict(times)[out["slot"]]
        out["due"] = at > opening or (out["after_last"] and out["slot"] == PAYDAY_SLOTS[-1])
    if active:
        upcoming = [(slot, at) for slot, at in times if at > now and at > opening]
        if upcoming:
            out["next_slot"], out["next_at"] = upcoming[0]
    return out


def _work_days(state):
    """Datas de trabalho por local (chave de ``operations.place_key``): lançamentos não cancelados de freela ou projeto com data de
    trabalho (``work_on``, a mesma exigência do ``worked`` de ``static/insights.js``) até hoje. Também o nome mais recente."""
    today = str(state.get("date") or "")
    days, names = {}, {}
    for row in state.get("ledger") or []:
        if not isinstance(row, dict) or row.get("status") == "cancelled" or row.get("income_category") not in _WORK_CATEGORIES:
            continue
        work = str(row.get("work_on") or "")
        key = place_key(row.get("source"))
        if not key or len(work) != 10 or work > today:
            continue
        days.setdefault(key, set()).add(work)
        if work >= names.get(key, ("", ""))[0]:
            names[key] = (work, " ".join(str(row.get("source")).split()))
    return days, {key: name for key, (_, name) in names.items()}


def _future_keys(state):
    """Locais com algo marcado para hoje ou depois: agenda não cancelada com data a partir de hoje, ou lançamento não cancelado
    agendado, com data de trabalho futura ou com previsão futura (conservador: qualquer sinal de trabalho marcado tira o local)."""
    today = str(state.get("date") or "")
    keys = set()
    for job in state.get("schedule") or []:
        if isinstance(job, dict) and job.get("state") != "cancelled" and str(job.get("date") or "") >= today:
            place = _agenda_place(job, state.get("workplaces"))
            keys.add(place_key((place.get("name") if place else None) or job.get("place")))
    for row in state.get("ledger") or []:
        if not isinstance(row, dict) or row.get("status") == "cancelled":
            continue
        if row.get("status") == "scheduled" or str(row.get("work_on") or "") > today or str(row.get("due_on") or "") > today:
            keys.add(place_key(row.get("source")))
    keys.discard("")
    return keys


def _median(values):
    values = sorted(values)
    middle = len(values) // 2
    return values[middle] if len(values) % 2 else (values[middle - 1] + values[middle]) // 2


def places_off(state):
    """Chaves dos locais que o Rei não sugere mais (D13, ``state.places_off``: as marcas ``rei_place_off:base:<chave>`` ativas)."""
    return {place_key(item.get("key")) for item in state.get("places_off") or [] if isinstance(item, dict) and item.get("key")} - {""}


def idle_places(state):
    """Todos os locais sem trabalho recente (A7), do mais parado para o menos (``idle/m``; empate, pelo nome), sem olhar os
    sugeridos nos últimos dias. Antes de 08/01/2027, nenhum. Os locais de ``state.places_off`` (D13, [Não sugerir mais esse
    local]) nunca entram."""
    today = str(state.get("date") or "")
    if len(today) != 10 or today < IDLE_PLACE_FROM:
        return []
    off = places_off(state)
    ref = date.fromisoformat(today)
    registered = {place_key(p.get("name")): " ".join(str(p.get("name")).split())
                  for p in state.get("workplaces") or [] if isinstance(p, dict) and p.get("name")}
    days, names = _work_days(state)
    future = _future_keys(state)
    found = []
    for key, worked in days.items():
        if len(worked) < IDLE_MIN_DATES or key in future or key in off:
            continue
        ordered = [date.fromisoformat(day) for day in sorted(worked)]
        median = _median([(b - a).days for a, b in zip(ordered, ordered[1:])])
        idle = (ref - ordered[-1]).days
        if median < 1 or idle > IDLE_MAX_DAYS or idle < max(2 * median, IDLE_MIN_DAYS):
            continue
        found.append({"kind": "idle_place", "place": registered.get(key) or names[key], "place_key": key,
                      "last_work_on": ordered[-1].isoformat(), "median_days": median, "idle_days": idle})
    return sorted(found, key=lambda item: (-Fraction(item["idle_days"], item["median_days"]), item["place_key"]))


def idle_place(state, recent_place_keys):
    """Local sem trabalho recente (A7, regra da S0), a partir de 08/01/2027, ou None. ``recent_place_keys``: os locais sugeridos
    nos últimos 7 dias (campo ``place_key`` das marcas ``rei_initiative:*``, lidas pela S4). Devolve ``{"kind": "idle_place",
    "place", "place_key", "last_work_on", "median_days", "idle_days"}``.

    Local de freela ou projeto com pelo menos 3 datas de trabalho distintas (não canceladas, até hoje); ``m`` = mediana dos
    intervalos em dias; parado há ``max(2*m, 14)`` dias ou mais; último trabalho há no máximo 120 dias; nada marcado para hoje ou
    depois (agenda ou lançamento); fora de ``recent_place_keys``. Entre vários, o de maior ``idle/m``; empate, pelo nome."""
    recent = {place_key(key) for key in recent_place_keys or ()}
    return next((item for item in idle_places(state) if item["place_key"] not in recent), None)
