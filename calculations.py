"""Cálculos puros. Valores em centavos; nenhuma leitura, escrita ou previsão implícita."""
import calendar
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


# Decisão do dono (#91): a partir deste mês avaliado, projetos também contam na meta do mês. Antes dele, só freelance, como
# sempre foi; salário nunca conta na mensal. O corte é pelo MÊS AVALIADO (o da meta), nunca pela data de hoje: dez/2026 fica
# só com freelance para sempre, também quando é aberto ou encerrado em janeiro. Mesma constante em static/presentation.js
# (PROJETOS_NA_META_DO_MES_DESDE), com teste de paridade.
PROJETOS_NA_META_DO_MES_DESDE = '2027-01'


def projects_in_monthly(month):
    """O mês avaliado (AAAA-MM, ou uma data AAAA-MM-DD dele) já conta projetos na meta do mês."""
    return str(month or '')[:7] >= PROJETOS_NA_META_DO_MES_DESDE


def counts_in_monthly(category, month):
    """O tipo de renda conta na meta do mês avaliado: freelance sempre; projeto a partir do corte; salário nunca."""
    return category == 'freelance' or (category == 'project' and projects_in_monthly(month))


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
    # Mês avaliado: o do dia pedido (no Início, o dia do painel; num ciclo ou no encerramento, o último dia do mês da meta).
    month = day[:7]
    received = sum(r["amount_cents"] for r in ledger if r["status"] == "received" and start <= r["received_on"] <= min(day, deadline))
    pending = sum(r["amount_cents"] for r in ledger if r["status"] in ("pending", "scheduled") and r["due_on"] and start <= r["due_on"] <= deadline)
    monthly_received = sum(r["amount_cents"] for r in ledger if r["status"] == "received" and r["received_on"][:7] == month and r["received_on"] <= day and counts_in_monthly(income_category(r), month))
    monthly_pending = sum(r["amount_cents"] for r in ledger if r["status"] in ("pending", "scheduled") and r["due_on"] and r["due_on"][:7] == month and counts_in_monthly(income_category(r), month))
    return {"received_cents": received, "pending_cents": pending, "mapped_cents": received + pending,
            "gap_cents": max(0, goal_cents - received - pending), "cash_gap_cents": max(0, goal_cents - received),
            "monthly_received_cents": monthly_received, "monthly_pending_cents": monthly_pending,
            "monthly_gap_cents": max(0, monthly_target_cents - monthly_received - monthly_pending) if monthly_target_cents else None}


def undated_month(row, basis, was_received):
    """Mês conhecido de um lançamento sem a data do critério (AAAA-MM), ou None.

    Regra do dono: um valor sem dia exato entra no período pelo mês dele. Pela data de recebimento, só o recebido importado
    tem mês (o do recebimento). Pela data do trabalho, sem o dia trabalhado, vale o mês do recebimento ou, se ainda não
    entrou, o da previsão. Sem nenhum mês, o lançamento não entra em período nenhum: Registros o avisa à parte
    (``no_month``), e só a visão de todo o histórico (a de "Meus trabalhos e ganhos", PR #53) o inclui.
    Mesma regra de ``undatedMonth`` em static/presentation.js e da ``earnings.undated_month`` do PR #53.
    """
    if basis == 'work':
        known = row.get('received_on') if was_received else row.get('due_on')
    else:
        known = row.get('received_on') if was_received else None
    known = str(known or '')
    return known[:7] if re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])', known[:7]) else None


def month_overlaps(month, start, end):
    first, last = month_bounds(int(month[:4]), int(month[5:7]))
    return not (end < first or start > last)


def month_bounds(year, month):
    return f'{year:04}-{month:02}-01', f'{year:04}-{month:02}-{calendar.monthrange(year, month)[1]:02}'
