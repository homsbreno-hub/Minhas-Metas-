"""Linguagem pura do Rei 2: números por extenso, respostas curtas, voltar, mesmo lugar e erros de digitação de verbos
(Rei 2, 3.15.0). Contrato em ``docs/rei2/contratos.md``.

STUB DA S0: nada é reconhecido. Quem implementa é a S1a. Funções puras: sem estado, sem relógio, sem banco.

Todas recebem ``norm``: o texto já normalizado por ``chat_rules._norm`` (minúsculas, sem acento, mesmo comprimento do texto
original, para os índices continuarem valendo).
"""
from __future__ import annotations

SHORT_KINDS = ("yes", "no", "option", "date", "amount", "none")


def parse_extenso(norm):
    """Valor por extenso em centavos ("mil e duzentos" -> 120000, "cinquenta reais e cinquenta centavos" -> 5050), ou None.
    De zero a 999.999, com "mil", "cem/cento", o conector "e" e centavos. "meia" nunca conta; "um/uma" só conta seguido de
    palavra de dinheiro ou de "mil". STUB: None."""
    return None


def is_money_context(blank, amount_slot_open=False):
    """O trecho fala de dinheiro: reais, real, conto(s), pila(s), r$, ou ``amount_slot_open`` (o Rei perguntou o valor).
    ``blank`` é o texto normalizado com o número já retirado. É a regra do esboço, sem ampliar. STUB: False."""
    return False


def short_answer(norm, asked, asked_options):
    """Resposta curta à última pergunta do Rei: ``{"kind": "yes"|"no"|"option"|"date"|"amount"|"none", "value": ...}``.

    ``asked`` é o campo perguntado (``draft["asked"]``); ``asked_options`` é a lista ``[{"label", "value"}]`` gravada no
    rascunho (até 8). Ordinais (primeiro a oitavo, "último", dígitos 1 a 8) só valem com ``asked != "amount"`` e com
    ``asked_options``; ``value`` é então o ``value`` da opção escolhida. STUB: ``{"kind": "none", "value": None}``."""
    return {"kind": "none", "value": None}


def step_back(norm):
    """Pedido de voltar um passo: só "voltar", "volta", "voltar um passo", "anterior" e "pergunta anterior". Nunca "desfaz".
    STUB: False."""
    return False


def same_place(norm):
    """"mesmo lugar", "mesmo local", "no mesmo", "lá de novo". STUB: False."""
    return False


def verb_typo(norm):
    """Corrige a tabela fechada de erros de verbo (recbi, recebei, receby -> recebi; agnda -> agenda; fata -> falta) e devolve
    o texto. Sem busca aproximada de números. A troca pode mudar o comprimento: quem usa índices aplica antes de medir.
    STUB: devolve ``norm`` sem mudança."""
    return norm
