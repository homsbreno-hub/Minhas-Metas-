"""Cálculos puros. Valores em centavos; nenhuma leitura, escrita ou previsão implícita."""
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
import re


RT166_SHARED_FROM = "2026-11-13"


def commission_divisor(workplace_id, work_day, configured):
    """Regra gravada apenas em novos turnos; turnos existentes mantêm seu divisor."""
    if workplace_id == "rt166":
        date.fromisoformat(work_day)
        return 33 if work_day >= RT166_SHARED_FROM else 11
    return configured


def is_fixed_income(source):
    return str(source).strip().casefold() == "felhen"


INCOME_CATEGORIES = ('salary', 'project', 'freelance')


def income_category(entry):
    """Explicit new entries; confirmed source rules for untouched legacy rows."""
    explicit = entry.get('income_category')
    if explicit in INCOME_CATEGORIES:
        return explicit
    if is_fixed_income(entry.get('source')):
        return 'salary'
    if re.sub(r'[^a-z0-9]', '', str(entry.get('source', '')).casefold()) == 'neteasy':
        return 'project'
    return 'freelance'


def is_freelance(entry):
    return income_category(entry) == 'freelance'


def hours_minutes(value):
    """Horas trabalhadas escritas como 3:30, 3h30, 3h, 3,5 ou 3.5, em minutos inteiros (1 minuto a 24 horas).

    Mesma leitura de MetaPresentation.hoursMinutes na tela. Fração de minuto arredonda meio para cima.
    """
    raw = re.sub(r"\s+", "", str(value if value is not None else "")).lower()
    clock = re.fullmatch(r"(\d{1,2})(?::|h)([0-5]\d)?(?:min)?", raw)
    decimal = re.fullmatch(r"(\d{1,2})(?:[.,](\d{1,2}))?h?", raw)
    if clock:
        minutes = int(clock[1]) * 60 + int(clock[2] or 0)
    elif decimal:
        minutes = int((Decimal(f"{decimal[1]}.{decimal[2] or 0}") * 60).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    else:
        raise ValueError("Escreva as horas como 3:30 ou 3,5.")
    if not 1 <= minutes <= 1440:
        raise ValueError("Informe entre 1 minuto e 24 horas por lançamento.")
    return minutes


def shift_amounts(minutes, rate_cents, fixed_cents, closed_total_cents, commission_divisor):
    commission = int((Decimal(closed_total_cents) / Decimal(commission_divisor)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)) if commission_divisor else 0
    hourly = int((Decimal(minutes) * rate_cents / 60).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    return {"commission_cents": commission, "hourly_cents": hourly,
            "total_cents": hourly + fixed_cents + commission}


def calendar_progress(start, deadline, day):
    return {"goal_days_remaining": max(0, (date.fromisoformat(deadline) - date.fromisoformat(day)).days),
            "goal_days_elapsed": max(0, (date.fromisoformat(day) - date.fromisoformat(start)).days)}


def goal_totals(ledger, day, start, deadline, goal_cents, monthly_target_cents):
    month = day[:7]
    received = sum(r["amount_cents"] for r in ledger if r["status"] == "received" and start <= r["received_on"] <= min(day, deadline))
    pending = sum(r["amount_cents"] for r in ledger if r["status"] in ("pending", "scheduled") and r["due_on"] and start <= r["due_on"] <= deadline)
    monthly_received = sum(r["amount_cents"] for r in ledger if r["status"] == "received" and r["received_on"][:7] == month and r["received_on"] <= day and is_freelance(r))
    monthly_pending = sum(r["amount_cents"] for r in ledger if r["status"] in ("pending", "scheduled") and r["due_on"] and r["due_on"][:7] == month and is_freelance(r))
    return {"received_cents": received, "pending_cents": pending, "mapped_cents": received + pending,
            "gap_cents": max(0, goal_cents - received - pending), "cash_gap_cents": max(0, goal_cents - received),
            "monthly_received_cents": monthly_received, "monthly_pending_cents": monthly_pending,
            "monthly_gap_cents": max(0, monthly_target_cents - monthly_received - monthly_pending) if monthly_target_cents else None}
