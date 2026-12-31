"""Conferências puras do cadastro pelo Rei 3 (3.16.0, pedido 5): nome, forma e valor, prazo, salário e o resumo do cartão
kind 'workplace'. Contrato em ``docs/rei3/contratos.md``, seção 6.3. Dona: S2.

Sem máquina de perguntas (as perguntas são do ``chat_rules``), sem relógio, sem banco e sem gravar nada. Não importa ``domain``
nem ``chat_rules`` (o ``domain`` importa o ``chat_rules``, que importa este módulo): ``money``, ``brl``, ``pay_label`` e o prazo
são cópias fiéis de ``domain.money``, ``domain.brl``, ``clients.pay_label`` e ``earnings._payment_days``, com paridade testada.

Motivos de ``check_name`` (``reason``):
- recusas firmes (o Rei pede outro nome): ``empty``, ``reserved``, ``too_long``, ``same_type`` e ``other_type``;
- perguntas (o Rei pergunta e a pessoa decide): ``history_other_type`` ("“X” aparece como salário. É a mesma?", C6) e
  ``similar`` ("Você quis dizer “X”?", com [Empresa nova] para seguir com o nome digitado).
"""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

import rei_names

NAME_LIMIT = 100
TERM_MAX_DAYS = 365

CATEGORY_LABELS = {"freelance": "Freelance", "project": "Projeto", "salary": "Salário"}
# Como a pergunta chama o cadastro de cada tipo (os textos do passo a passo dizem "local", "cliente" e "empresa").
_NOUN = {"freelance": "local", "project": "cliente", "salary": "empresa"}
_TYPE_TEXT = {"freelance": "freelance", "project": "projeto", "salary": "salário"}

TERM_MESSAGE = "Informe o prazo em dias, de 0 a 365."
DAY_MESSAGE = "Informe o dia do mês em que costuma cair, de 1 a 31."
MODE_MESSAGE = "Escolha como esse cliente paga: por hora ou valor fixo."
_VARIES = re.compile(r"^(?:varia|vari[aá]vel|varia a cada (?:trabalho|entrega|m[eê]s)|n[aã]o tem valor fixo|depende)$")
_SAME_DAY = re.compile(r"^(?:no )?(?:mesmo dia|dia do trabalho|na hora|no dia)$")


def brl(cents):
    """``domain.brl``."""
    return "R$ " + f"{cents / 100:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


def money(value):
    """``domain.money``: reais com ponto ou vírgula decimal; positivo, até R$ 10.000.000,00 e com 2 casas."""
    value = str(value).strip().replace("R$", "").replace(" ", "")
    if "," in value:
        value = value.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(?:\.\d{3})+", value):
        value = value.replace(".", "")
    try:
        n = Decimal(value)
        if not n.is_finite() or n <= 0 or n > 10000000:
            raise ValueError("Informe um valor positivo válido.")
        if n != n.quantize(Decimal("0.01")):
            raise ValueError("Use no máximo duas casas decimais.")
        return int(n * 100)
    except (InvalidOperation, TypeError):
        raise ValueError("Não consegui identificar esse valor.") from None


def pay_label(mode, cents, category):
    """``clients.pay_label``: "Por hora: R$ 80,00/h", "Valor fixo por entrega: R$ 500,00", "... varia a cada trabalho"."""
    if mode == "hourly":
        return f"Por hora: {brl(cents)}/h"
    unit = "entrega" if category == "project" else "trabalho"
    return f"Valor fixo por {unit}: " + (brl(cents) if cents > 0 else "varia a cada trabalho")


def term_label(days):
    """``MetaPresentation.agreementLabel`` (tela de Acordos)."""
    if not isinstance(days, int) or isinstance(days, bool):
        return "Prazo habitual não informado"
    if days == 0:
        return "Paga no dia do trabalho"
    return f"Paga {days} {'dia' if days == 1 else 'dias'} depois do trabalho"


def _plain(text):
    return " ".join(rei_names.place_key(text).split())


def _money_text(text):
    """Tira o que a pessoa costuma dizer em volta do número ("R$ 80 por hora", "80 reais", "80/h")."""
    text = _plain(text).replace("r$", " ")
    text = re.sub(r"\b(?:reais|real|conto|contos|pila|pilas)\b", " ", text)
    text = re.sub(r"(?:/\s*h\b|\bpor hora\b|\ba hora\b|\bpor trabalho\b|\bpor entrega\b|\bpor mes\b|\bpor turno\b|\bno mes\b)", " ", text)
    return " ".join(text.split())


def _place_of(state, key):
    return next((p for p in (state.get("workplaces") or []) if rei_names.place_key(p.get("name")) == key), None)


def _salary_of(state, key):
    return next((s for s in (state.get("salary_sources") or []) if rei_names.place_key(s.get("name")) == key), None)


def _registered_text(match, state):
    """“Bar Exemplo” já está cadastrado (Por hora: R$ 80,00/h)."""
    name = match["name"]
    if match["category"] == "salary":
        salary = _salary_of(state, match["key"]) or {}
        return f"“{name}” já está cadastrada como salário ({salary_label(salary.get('amount_cents'), salary.get('pay_day'))})."
    place = _place_of(state, match["key"]) or {}
    if place.get("mode") in ("hourly", "fixed") and isinstance(place.get("amount_cents"), int):
        return f"“{name}” já está cadastrado ({pay_label(place['mode'], place['amount_cents'], match['category'])})."
    return f"“{name}” já está cadastrado."


def check_name(name, category, state):
    """Confere o nome de um cadastro novo como o formulário (``domain.add_workplace``) e o C6.

    Devolve ``{"ok", "reason", "message", "match"}``. ``ok`` verdadeiro: o nome serve (``match`` é a origem do histórico do
    mesmo tipo, quando o nome já aparece nos lançamentos, senão None).
    """
    if category not in CATEGORY_LABELS:
        raise ValueError("Tipo de cadastro desconhecido.")
    state = state or {}
    noun = _NOUN[category]
    clean = " ".join(str(name or "").split()).strip(" .,;:!?\"'“”")
    key = rei_names.place_key(clean)
    words = rei_names._words(key)
    if not words:
        return {"ok": False, "reason": "empty", "message": f"Qual o nome do {noun}?" if noun != "empresa" else "Qual o nome da empresa?",
                "match": None}
    if len(clean) > NAME_LIMIT:
        return {"ok": False, "reason": "too_long", "match": None,
                "message": f"O nome pode ter até {NAME_LIMIT} caracteres. Pode escrever um nome mais curto?"}
    sources = rei_names.sources_from_state(state)
    exact = next((s for s in sources if s["key"] == key), None)
    if exact:
        match = dict(exact)
        if exact["origin"] == "cadastro":
            if exact["category"] == category:
                return {"ok": False, "reason": "same_type", "message": _registered_text(exact, state), "match": match}
            return {"ok": False, "reason": "other_type", "match": match,
                    "message": f"Já existe um cadastro chamado “{exact['name']}”. Cada nome tem um tipo só; use outro nome."}
        if exact["category"] != category:
            return {"ok": False, "reason": "history_other_type", "match": match,
                    "message": f"“{exact['name']}” aparece como {_TYPE_TEXT[exact['category']]}. É a mesma?"}
        return {"ok": True, "reason": None, "message": "", "match": match}
    if rei_names.reserved_name(clean):
        return {"ok": False, "reason": "reserved", "match": None,
                "message": f"“{clean}” não serve como nome. Qual o nome {'da empresa' if noun == 'empresa' else 'do ' + noun}?"}
    found = rei_names.resolve(clean, sources, state.get("aliases") or [])
    if found["kind"] in ("alias", "prefix", "approx", "ambiguous") and found["candidates"]:
        names = [c["name"] for c in found["candidates"][:3]]
        listed = " ou ".join(f"“{n}”" for n in names) if len(names) <= 2 else ", ".join(f"“{n}”" for n in names[:-1]) + f" ou “{names[-1]}”"
        return {"ok": False, "reason": "similar", "message": f"Você quis dizer {listed}?", "match": dict(found["candidates"][0])}
    return {"ok": True, "reason": None, "message": "", "match": None}


# "1,200" e "1,250": ``money`` leria R$ 1,20 e R$ 1,25 (a terceira casa é zero). Com outra terceira casa ("80,555"), vale a
# mensagem de ``money`` ("Use no máximo duas casas decimais.").
THOUSAND_COMMA = re.compile(r"(?<![\d.,])\d{1,3},\d\d0(?![\d,])")
THOUSAND_COMMA_MESSAGE = "Não entendi o valor. Escreva como 1.200 ou 1,20."


def check_rate(mode, text):
    """Valor do cadastro de freela ou projeto, como ``domain._client_amount``: por hora é obrigatório e maior que 0; valor fixo
    aceita "varia" e "0" (gravado 0, "varia a cada trabalho"). Texto vazio pede o valor de novo."""
    if mode not in ("hourly", "fixed"):
        return {"ok": False, "cents": None, "message": MODE_MESSAGE}
    raw = _money_text(text if text is not None else "")
    if mode == "fixed" and (_VARIES.match(raw) or raw in ("0", "0,00", "0.00")):
        return {"ok": True, "cents": 0, "message": ""}
    if not raw:
        return {"ok": False, "cents": None,
                "message": "Informe o valor da hora." if mode == "hourly" else "Informe o valor combinado ou marque que varia a cada trabalho."}
    if mode == "hourly" and (_VARIES.match(raw) or raw in ("0", "0,00", "0.00")):
        return {"ok": False, "cents": None, "message": "O valor da hora precisa ser maior que zero."}
    if THOUSAND_COMMA.search(raw):
        # "1,200": R$ 1,20 ou R$ 1.200,00? Como no lançamento (linguagem-6), o Rei não adivinha e pede o valor de novo.
        return {"ok": False, "cents": None, "message": THOUSAND_COMMA_MESSAGE}
    try:
        return {"ok": True, "cents": money(raw), "message": ""}
    except ValueError as error:
        return {"ok": False, "cents": None, "message": str(error)}


def check_term(days):
    """Prazo habitual, como ``earnings._payment_days``: de 0 a 365 dias; None (ou vazio) = [Pular]. Aceita "15", "15 dias" e
    "no mesmo dia" (0)."""
    if days is None or (isinstance(days, str) and not days.strip()):
        return {"ok": True, "days": None, "message": ""}
    if isinstance(days, bool) or not isinstance(days, (int, str)):
        return {"ok": False, "days": None, "message": TERM_MESSAGE}
    text = _plain(days) if isinstance(days, str) else str(days)
    if _SAME_DAY.match(text):
        return {"ok": True, "days": 0, "message": ""}
    text = re.sub(r"^(\d+)\s*(?:dias?|d)(?:\s+depois(?:\s+do\s+trabalho)?)?$", r"\1", text)
    if not text.isdigit() or not 0 <= int(text) <= TERM_MAX_DAYS:
        return {"ok": False, "days": None, "message": TERM_MESSAGE}
    return {"ok": True, "days": int(text), "message": ""}


def check_salary(amount_text, pay_day):
    """Salário guardado pelo Rei (D3): valor do mês ("varia" ou "0" = None) e dia do mês de 1 a 31 ("varia" ou None = None).

    O valor é conferido antes do dia: com valor inválido, a mensagem é a do valor."""
    raw = _money_text(amount_text if amount_text is not None else "")
    if not raw:
        return {"ok": False, "cents": None, "pay_day": None, "message": "Informe o valor do salário ou diga que varia."}
    cents = None
    if THOUSAND_COMMA.search(raw):
        return {"ok": False, "cents": None, "pay_day": None, "message": THOUSAND_COMMA_MESSAGE}
    if not (_VARIES.match(raw) or raw in ("0", "0,00", "0.00")):
        try:
            cents = money(raw)
        except ValueError as error:
            return {"ok": False, "cents": None, "pay_day": None, "message": str(error)}
    day = None
    if pay_day is not None and not (isinstance(pay_day, str) and (not pay_day.strip() or _VARIES.match(_plain(pay_day)))):
        if isinstance(pay_day, bool) or not isinstance(pay_day, (int, str)):
            return {"ok": False, "cents": cents, "pay_day": None, "message": DAY_MESSAGE}
        text = re.sub(r"^(?:todo\s+)?(?:dia\s+)?(\d+)$", r"\1", _plain(pay_day)) if isinstance(pay_day, str) else str(pay_day)
        if not text.isdigit() or not 1 <= int(text) <= 31:
            return {"ok": False, "cents": cents, "pay_day": None, "message": DAY_MESSAGE}
        day = int(text)
    return {"ok": True, "cents": cents, "pay_day": day, "message": ""}


def salary_label(cents, pay_day):
    """"R$ 3.000,00 por mês · costuma cair no dia 5"; sem valor, "valor varia"; sem dia, "dia varia"."""
    amount = f"{brl(cents)} por mês" if isinstance(cents, int) and not isinstance(cents, bool) and cents > 0 else "valor varia"
    day = f"costuma cair no dia {pay_day}" if isinstance(pay_day, int) and not isinstance(pay_day, bool) and 1 <= pay_day <= 31 else "dia varia"
    return f"{amount} · {day}"


def _cents(amount):
    if amount in (None, ""):
        return 0
    try:
        value = Decimal(str(amount))
    except InvalidOperation:
        return 0
    return int(value * 100) if value.is_finite() and value > 0 else 0


def summary(payload):
    """Texto do cartão kind 'workplace' (seção 7.4). Espelhado em ``MetaPresentation.workplaceCardSummary`` pela S6.

    Freela ou projeto: "Freelance · Bar Exemplo Centro · Por hora: R$ 80,00/h · Paga 15 dias depois do trabalho. Nenhum valor é
    lançado."
    Salário: "Salário · Empresa Exemplo · R$ 3.000,00 por mês · costuma cair no dia 5. Nenhum valor é lançado."
    O título "Cadastro novo" é do cartão (``static/assistant.js``); o resumo não o repete (revisão 3).
    """
    payload = payload or {}
    category = payload.get("category") if payload.get("category") in CATEGORY_LABELS else "freelance"
    name = " ".join(str(payload.get("name") or "").split())
    cents = _cents(payload.get("amount"))
    if category == "salary":
        detail = salary_label(cents, payload.get("pay_day"))
    else:
        mode = payload.get("mode") if payload.get("mode") in ("hourly", "fixed") else "fixed"
        detail = pay_label(mode, cents, category) + " · " + term_label(payload.get("payment_days"))
    return f"{CATEGORY_LABELS[category]} · {name} · {detail}. Nenhum valor é lançado."
