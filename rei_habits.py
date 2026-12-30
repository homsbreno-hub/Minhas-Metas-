"""Hábitos do Rei 3 (3.16.0): valor e prazo de costume, ticket médio e "igual ao de sexta passada", calculados na hora a
partir do retrato, sem gravar nada. Contrato em ``docs/rei3/contratos.md``, seção 6.4. Dona: S3.

Funções puras: sem relógio (o dia vem do retrato, ``state["date"]``), sem banco e sem gravar nada. Não importa
``chat_rules`` (que importa este módulo) nem ``operations`` (pesado); a chave de local é a mesma de ``operations.place_key``,
com teste de paridade.

Base de cálculo (paridade com ``static/insights.js``, conferida em ``tests/test_rei3_paridade_prazo.cjs``):
- trabalhos (``worked``, insights.js:11): linhas não canceladas, de freelance (``calculations.income_category``), recebidas ou
  a receber, com data de trabalho até hoje, tirando os lotes ("primeiro lote", "pagamento conjunto", "sábado +") que não
  vieram de turno;
- ticket (``average_cents``, insights.js:20): média dos trabalhos, arredondada como ``Math.round``;
- turnos que faltam (``turns_remaining``, insights.js:36): ``ceil(gap_cents / ticket)``, a meta geral;
- prazo pelo histórico (``payment_days``, insights.js:17-18): média, arredondada para cima, dos dias entre o trabalho e o
  recebimento, só com data de recebimento exata e recebimento no dia do trabalho ou depois.
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter
from datetime import date, timedelta

from calculations import income_category

MIN_AMOUNT_SAMPLES = 2
LABEL_LIMIT = 40  # rótulo de botão (domain._clean_options)
NAME_LIMIT = 48   # nome dentro de frase (rei_messages.NAME_LIMIT)
# Mesma expressão de insights.js:11. Linha de lote não é um trabalho: entra só quando veio de um turno.
_BATCH = re.compile(r"(primeiro lote|pagamento conjunto|sábado \+|sabado \+)", re.I)
# Dias da semana sem acento, para a S1 ler "sexta passada" (0 = segunda, como date.weekday()).
WEEKDAYS = {"segunda": 0, "terca": 1, "quarta": 2, "quinta": 3, "sexta": 4, "sabado": 5, "domingo": 6}


def place_key(name):
    """Igual a ``operations.place_key``: minúsculas, sem acento e com espaços simples (paridade testada)."""
    text = unicodedata.normalize("NFKD", str(name or "").casefold())
    return " ".join("".join(ch for ch in text if not unicodedata.combining(ch)).split())


def _rows(state):
    return [r for r in (state.get("ledger") or []) if isinstance(r, dict)]


def _cents(row):
    value = row.get("amount_cents")
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _is_batch(row):
    return not row.get("shift_id") and bool(_BATCH.search(str(row.get("label") if row.get("label") is not None else "")))


def worked(state):
    """Trabalhos do retrato com a mesma seleção de ``worked`` em ``insights.js:11``."""
    today = str(state.get("date") or "")
    out = []
    for r in _rows(state):
        if r.get("status") == "cancelled" or r.get("status") not in ("received", "pending"):
            continue
        if income_category(r) != "freelance" or _cents(r) is None:
            continue
        work_on = r.get("work_on")
        if not work_on or not today or str(work_on) > today or _is_batch(r):
            continue
        out.append(r)
    return out


def _round(total, count):
    """``Math.round(total / count)`` (meio para cima, também com negativo), só com inteiros."""
    return (2 * total + count) // (2 * count)


def _ceil(total, count):
    return -(-total // count)


def ticket(state):
    """Média por trabalho, igual a ``average_cents`` de ``static/insights.js``. None sem trabalho."""
    jobs = worked(state)
    if not jobs:
        return None
    return _round(sum(_cents(r) for r in jobs), len(jobs))


def turns_remaining(state, gap_cents=None):
    """Turnos que faltam pelo ticket: ``ceil(gap / ticket)`` (insights.js:36). Sem ``gap_cents``, a meta geral
    (``state["gap_cents"]``, como o painel). None sem ticket."""
    average = ticket(state)
    if not average:
        return None
    gap = state.get("gap_cents") if gap_cents is None else gap_cents
    if not isinstance(gap, int) or isinstance(gap, bool):
        return None
    return _ceil(gap, average)


def _workplace(state, key):
    for place in state.get("workplaces") or []:
        if isinstance(place, dict) and place_key(place.get("name")) == key:
            return place
    return None


def _days(a, b):
    return (date.fromisoformat(str(b)[:10]) - date.fromisoformat(str(a)[:10])).days


def _agreement_days(place):
    days = (place or {}).get("payment_days")
    if isinstance(days, int) and not isinstance(days, bool) and 0 <= days <= 365:
        return days
    return None


def history_term(jobs):
    """Prazo pelo histórico (``payment_days`` de insights.js:17-18) e o número de amostras."""
    credits = [r for r in jobs if r.get("status") == "received" and r.get("received_date_exact") and r.get("received_on")
               and str(r["received_on"]) >= str(r["work_on"])]
    if not credits:
        return None, 0
    return _ceil(sum(_days(r["work_on"], r["received_on"]) for r in credits), len(credits)), len(credits)


def compute(state, source):
    """Valor de costume (com pelo menos 2 ocorrências) e prazo de costume (acordo vence o histórico).

    ``source`` é o nome da origem; a comparação é pela chave de local (``place_key``). Valor: o mais frequente entre os
    trabalhos da origem (seleção de ``worked``); empate, o do trabalho mais recente. Local por hora ou com comissão por
    comanda não tem valor de costume (o valor depende das horas e das comandas). Prazo: ``payment_days`` do acordo do
    cliente; sem acordo, a média do histórico (insights.js). Nada é gravado."""
    out = {"amount_cents": None, "amount_samples": 0, "term_days": None, "term_from": None}
    try:
        key = place_key(source)
        if not key:
            return out
        place = _workplace(state, key)
        jobs = [r for r in worked(state) if place_key(r.get("source")) == key]
        counts = Counter(_cents(r) for r in jobs)
        if counts:
            latest = {}
            for index, r in enumerate(jobs):
                mark = (str(r.get("work_on") or ""), str(r.get("created_at") or ""), index)
                latest[_cents(r)] = max(latest.get(_cents(r), mark), mark)
            amount = max(counts, key=lambda cents: (counts[cents], latest[cents]))
            out["amount_samples"] = counts[amount]
            variable = bool(place and (place.get("mode") == "hourly" or place.get("commission_divisor")))
            if counts[amount] >= MIN_AMOUNT_SAMPLES and amount > 0 and not variable:
                out["amount_cents"] = amount
        agreed = _agreement_days(place)
        if agreed is not None:
            out.update(term_days=agreed, term_from="acordo")
        else:
            days, _ = history_term(jobs)
            if days is not None:
                out.update(term_days=days, term_from="historico")
    except (TypeError, ValueError):  # retrato estranho: sem hábito, a conversa segue como antes
        return {"amount_cents": None, "amount_samples": 0, "term_days": None, "term_from": None}
    return out


def like_entries(state, day, source_key=None):
    """Trabalhos de freela ou projeto, não cancelados, com data de trabalho igual a ``day`` (para "igual ao de sexta
    passada"). Sem lotes (um lote não é um trabalho só) e sem valor zerado. ``source_key`` (chave de ``place_key``) filtra a
    origem. Ordem: a do retrato."""
    out = []
    for r in _rows(state):
        if r.get("status") == "cancelled" or str(r.get("work_on") or "") != str(day):
            continue
        if income_category(r) not in ("freelance", "project") or _is_batch(r):
            continue
        cents = _cents(r)
        if cents is None or cents <= 0:
            continue
        if source_key is not None and place_key(r.get("source")) != place_key(source_key):
            continue
        out.append(r)
    return out


def last_weekday(today, weekday):
    """O último ``weekday`` (0 = segunda) estritamente antes de ``today`` ("AAAA-MM-DD")."""
    ref = date.fromisoformat(str(today))
    back = (ref.weekday() - int(weekday)) % 7 or 7
    return (ref - timedelta(days=back)).isoformat()


def _name(text):
    text = " ".join(str(text or "").split())
    return text if len(text) <= NAME_LIMIT else text[:NAME_LIMIT - 1].rstrip() + "…"


def day_label(day, today):
    """DD/MM, com o ano quando é de outro ano que ``today`` (como ``chat_rules._day``)."""
    d = date.fromisoformat(str(day)[:10])
    text = f"{d.day:02d}/{d.month:02d}"
    return text if str(today)[:4] == str(day)[:4] else f"{text}/{d.year}"


def brl(cents):
    """Igual a ``chat_rules._brl`` (paridade testada)."""
    return "R$ " + f"{cents / 100:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


def like_copy(row, state):
    """O que "igual ao de <dia>" copia de UM trabalho (regra da S0, conservadora): só origem e valor. Situação (recebido, a
    receber, agendado) e data são sempre perguntadas. Trabalho por hora (local por hora ou vindo de turno) não copia o valor:
    ``ask`` = "hours"; local com comissão por comanda (RT166) também não: ``ask`` = "counter" (contador ou comandas).
    ``note`` vai no cartão."""
    place = _workplace(state, place_key(row.get("source")))
    ask = None
    if place and place.get("commission_divisor"):
        ask = "counter"
    elif row.get("shift_id") or (place and place.get("mode") == "hourly"):
        ask = "hours"
    source = " ".join(str(row.get("source") or "").split())
    return {"source": source, "category": income_category(row), "amount_cents": None if ask else _cents(row), "ask": ask,
            "work_on": row.get("work_on"),
            "note": f"Copiei de {_name(source)} · {day_label(row['work_on'], state.get('date') or row['work_on'])}."}


def not_found_text(day, today):
    return f"Não achei trabalho em {day_label(day, today)}."


def amount_option(cents):
    """Botão do valor de costume, para ser o primeiro da pergunta do valor (D10)."""
    money = brl(cents)
    return {"label": f"{money} (de costume)", "value": money}


def term_option(work_on, days, today, term_from="historico"):
    """Botão do prazo de costume na pergunta "Quando você vai receber?": data do trabalho + prazo. None quando a data já
    passou (não serve para um "a receber") ou falta dado. Só botão: os padrões silenciosos de data não mudam."""
    try:
        due = date.fromisoformat(str(work_on)[:10]) + timedelta(days=int(days))
        if due.isoformat() < str(today)[:10]:
            return None
    except (TypeError, ValueError):
        return None
    text = day_label(due.isoformat(), today)
    suffix = "prazo do acordo" if term_from == "acordo" else "prazo de costume"
    return {"label": f"{text} ({suffix})", "value": text}


def term_note(source, days, term_from):
    """Nota do cartão quando o prazo de costume foi usado."""
    name = _name(source)
    when = "no mesmo dia do trabalho" if days == 0 else ("1 dia depois do trabalho" if days == 1 else f"{days} dias depois do trabalho")
    if term_from == "acordo":
        return f"Usei o prazo do acordo com {name}: {when}."
    return f"Usei o prazo de costume de {name}: em média {when}."


def habit_first(options, habit, limit=8):
    """Põe o botão do hábito em primeiro e mantém os outros na ordem em que vieram (nunca reordena [Já recebi] nem os
    demais), sem repetir valor. Passando de ``limit``, sai o penúltimo em diante, para o último ("Outro valor", "Outra
    data") continuar."""
    options = [o for o in options or [] if isinstance(o, dict)]
    if not habit:
        return options[:limit]
    seen = {str(habit.get("value", "")).casefold()}
    rest = []
    for option in options:
        value = str(option.get("value", "")).casefold()
        if value in seen:
            continue
        seen.add(value)
        rest.append(option)
    out = [habit] + rest
    if len(out) > limit:
        out = out[:limit - 1] + [out[-1]]
    return out
