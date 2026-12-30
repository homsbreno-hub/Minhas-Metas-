"""Voz do Rei 3 (3.16.0): catálogo de frases com sorteio estável por dia e situação, emoji com moderação e "quase lá".
Contrato em ``docs/rei3/contratos.md``, seção 6.5. Dona: S3.

Funções puras: sem relógio (o dia vem do retrato), sem banco e sem gravar nada. Textos neutros de gênero, sem os sinais de
"aproximadamente", no máximo 1 emoji por mensagem e nunca em cartão. Stub da S0: valores neutros, ninguém chama ainda.
"""
from __future__ import annotations

KINDS = ("greeting", "progress", "near", "done", "nudge", "record", "first_place", "comeback", "who")
EMOJI = {}  # por kind; a S3 preenche (só progress, near, done, record e comeback podem ter emoji)


def pick(kind, day, ctx=None, salt=""):
    """Frase do catálogo para ``kind`` no dia ``day``, estável e sem repetir em 7 dias. Stub: vazio."""
    return ""


def near_goal(state):
    """"Quase lá": 90% da meta do mês recebidos ou falta 1 turno pelo ticket médio. Stub: False."""
    return False
