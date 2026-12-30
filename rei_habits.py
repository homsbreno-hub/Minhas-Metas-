"""Hábitos do Rei 3 (3.16.0): valor e prazo de costume, ticket médio e "igual ao de sexta passada", calculados na hora a
partir do retrato, sem gravar nada. Contrato em ``docs/rei3/contratos.md``, seção 6.4. Dona: S3.

Funções puras: sem relógio e sem banco. Stub da S0: valores neutros, ninguém chama ainda.
"""
from __future__ import annotations

from datetime import date, timedelta

MIN_AMOUNT_SAMPLES = 2


def compute(state, source):
    """Valor de costume (com pelo menos 2 ocorrências) e prazo de costume (acordo vence o histórico). Stub: nada."""
    return {"amount_cents": None, "amount_samples": 0, "term_days": None, "term_from": None}


def ticket(state):
    """Média por trabalho, igual a ``average_cents`` de ``static/insights.js``. Stub: None."""
    return None


def like_entries(state, day, source_key=None):
    """Trabalhos de freela ou projeto, não cancelados, com data de trabalho igual a ``day``. Stub: nenhum."""
    return []


def last_weekday(today, weekday):
    """O último ``weekday`` (0 = segunda) estritamente antes de ``today`` ("AAAA-MM-DD")."""
    ref = date.fromisoformat(str(today))
    back = (ref.weekday() - int(weekday)) % 7 or 7
    return (ref - timedelta(days=back)).isoformat()
