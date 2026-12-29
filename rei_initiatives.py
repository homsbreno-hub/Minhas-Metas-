"""Iniciativas do Rei: lembrete do bom dia e elegibilidade do mês não batido (Rei 2, 3.15.0). Contrato em
``docs/rei2/contratos.md``.

STUB DA S0: nada é elegível. Quem implementa é a S3. Funções puras: recebem o retrato e o que foi lido do banco; sem relógio.

Regras: previsto nunca entra no recebido; números só do cálculo oficial (``monthly_cycles`` do retrato ou o retrato
``monthly_closed:`` do mês encerrado, D7); escopo mensal datado (#91, ``calculations.counts_in_monthly``); nada de regra nova.
"""
from __future__ import annotations

# Mês em que a Rei 2 é publicada. A primeira tela de mês não batido possível é a do mês seguinte (fevereiro de 2027).
REI2_DEPLOY_MONTH = "2027-01"
MISSED_MONTH_LAST_DAY = 7  # a tela só aparece do dia 1 ao dia 7


def agenda_needs_action(job, ledger, workplaces):
    """Porte exato de ``MetaPresentation.agendaNeedsAction`` (static/presentation.js), com teste de paridade. STUB: False."""
    return False


def opening_reminder(state, reminders="all"):
    """O lembrete do bom dia (D4), ou None. Prioridade: o recebimento previsto vencido mais antigo de ``state["due"]``
    (``{"kind": "receivable", "entry_id", "source", "amount_cents", "due_on"}``); sem ele, o turno que faltou lançar
    (``{"kind": "missing_shift", "agenda_id", "date", "place"}``). Com ``reminders`` diferente de 'all': None. STUB: None."""
    return None


def missed_month(state, shown_months, deploy_month=REI2_DEPLOY_MONTH):
    """Mês anterior não batido, ou None. ``shown_months``: os meses com a marca ``rei_missed_shown:AAAA-MM``.

    Elegível quando: dia de hoje (``state["date"]``) entre 1 e 7; mês anterior >= ``deploy_month``; meta do mês anterior
    maior que 0; recebido menor que a meta; o mês não está em ``shown_months``. Devolve
    ``{"month", "target_cents", "received_cents", "source": "retrato" | "ciclo"}``. STUB: None."""
    return None
