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

# Mês em que a Rei 2 é publicada. A primeira tela de mês não batido possível é a do mês seguinte (fevereiro de 2027).
REI2_DEPLOY_MONTH = "2027-01"
MISSED_MONTH_LAST_DAY = 7  # a tela só aparece do dia 1 ao dia 7

REMINDER_KINDS = ("receivable", "missing_shift")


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


def opening_reminder(state, reminders="all"):
    """O lembrete do bom dia (D4), ou None. Prioridade: o recebimento previsto vencido mais antigo de ``state["due"]``
    (``{"kind": "receivable", "entry_id", "source", "amount_cents", "due_on"}``); sem ele, o turno que faltou lançar
    (``{"kind": "missing_shift", "agenda_id", "date", "place"}``). Com ``reminders`` diferente de 'all': None."""
    if reminders != "all":
        return None
    candidates = reminder_candidates(state)
    return candidates[0] if candidates else None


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
# Rei 3 (3.16.0): stubs da S0 (docs/rei3/contratos.md, seções 4 e 6.6). A S5 é dona e substitui; nada aqui é chamado ainda.
PAYDAY_SLOTS = ("09", "13", "19")
IDLE_PLACE_FROM = "2027-01-08"


def payday_items(state):
    """Pagamentos do dia (D5): só "a receber" com data de hoje, sem ``checked_today``. Stub: nenhum."""
    return []


def payday_schedule(day, opening_at, now, done_slots, has_items, reminders):
    """Horário elegível do payday (seção 4.2), em função pura. Stub: nenhum horário."""
    return {"slot": None, "due": False, "next_slot": None, "next_at": None, "after_last": False}


def idle_place(state, recent_place_keys):
    """Local sem trabalho recente (A7), a partir de 08/01/2027. Stub: nenhum."""
    return None
