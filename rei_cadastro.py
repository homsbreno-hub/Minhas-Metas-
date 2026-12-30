"""Conferências puras do cadastro pelo Rei 3 (3.16.0, pedido 5): nome, forma e valor, prazo, salário e o resumo do cartão
kind 'workplace'. Contrato em ``docs/rei3/contratos.md``, seção 6.3. Dona: S2.

Sem máquina de perguntas (as perguntas são do ``chat_rules``), sem relógio, sem banco e sem gravar nada. Stub da S0: valores
neutros, ninguém chama ainda.
"""
from __future__ import annotations

NAME_LIMIT = 100
TERM_MAX_DAYS = 365


def check_name(name, category, state):
    """Confere o nome como o formulário. Stub: recusa neutra, sem mensagem."""
    return {"ok": False, "reason": None, "message": "", "match": None}


def check_rate(mode, text):
    """Valor por hora (obrigatório e maior que 0) ou fixo ("varia" = 0). Stub: recusa neutra."""
    return {"ok": False, "cents": None, "message": ""}


def check_term(days):
    """Prazo de 0 a 365 dias; None = [Pular]. Stub: recusa neutra."""
    return {"ok": False, "days": None, "message": ""}


def check_salary(amount_text, pay_day):
    """Valor do mês ("varia" = None) e dia de 1 a 31. Stub: recusa neutra."""
    return {"ok": False, "cents": None, "pay_day": None, "message": ""}


def summary(payload):
    """Texto do cartão kind 'workplace'. Stub: vazio."""
    return ""
