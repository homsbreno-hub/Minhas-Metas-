"""Nomes de empresas e locais no Rei 3 (3.16.0): resolvedor único para lançamento, passo a passo, consultas e cancelamento.
Contrato em ``docs/rei3/contratos.md``, seção 6.2. Dona: S2.

Funções puras: sem relógio, sem banco e sem gravar nada. Stub da S0: valores neutros, ninguém chama ainda.
"""
from __future__ import annotations

# Palavras que nunca são nome nem apelido. A S2 completa a lista.
RESERVED = frozenset({"outra", "outro", "hoje", "ontem", "amanha", "recebi", "lanca", "lancei", "incluir", "inclui"})


def sources_from_state(state):
    """Nomes conhecidos: cadastro (``workplaces``) e origens do histórico, com o tipo. Stub: nenhum."""
    return []


def resolve(term, sources, aliases):
    """Resolve ``term`` entre ``sources`` e ``aliases`` (``state["aliases"]``). Stub: nada encontrado."""
    return {"kind": "none", "match": None, "candidates": []}


def alias_ok(term):
    """O termo pode virar apelido (3 letras ou mais, sem dígito, fora de ``RESERVED``). Stub: não."""
    return False
