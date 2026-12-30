"""Voz do Rei 3 (3.16.0): catálogo de frases com sorteio estável por dia e situação, emoji com moderação e "quase lá".
Contrato em ``docs/rei3/contratos.md``, seção 6.5. Dona: S3.

Funções puras: sem relógio (o dia vem do retrato), sem banco e sem gravar nada. Textos neutros de gênero (o Rei pode falar
de si no masculino), sem os sinais de "aproximadamente", no máximo 1 emoji por mensagem e nunca em cartão.

Como usar ``pick(kind, day, ctx, salt)``:
- ``day`` é ``state["date"]`` ("AAAA-MM-DD"); o mesmo (day, kind, salt) dá sempre o mesmo texto, e dias seguidos giram pelo
  catálogo, sem repetir o mesmo texto em 7 dias seguidos (cada tipo tem pelo menos 7 frases);
- ``ctx`` traz os valores já formatados pelo chamador (dinheiro pelo formatador oficial, ``chat_rules._brl``):
  ``nome`` (opcional em todos os tipos), ``mes`` (nome do mês em minúsculas), ``percent`` ("78%"), ``falta`` ("R$ 660,00"),
  ``valor`` ("R$ 4.200,00") e ``local``; faltando um valor que o tipo exige (``REQUIRED``), a resposta é "" e o chamador
  segue com o texto de sempre;
- emoji só com ``ctx["emoji"] = True`` e só nos tipos de ``EMOJI``; quem junta frases usa ``cap_emoji`` para ficar com 1.
"""
from __future__ import annotations

import hashlib
import re
from datetime import date

import rei_habits

KINDS = ("greeting", "progress", "near", "done", "nudge", "record", "first_place", "comeback", "who")
EMOJI = {"progress": "📈", "near": "🎯", "done": "🎉", "record": "🏆", "comeback": "🙌"}
LIMIT = 400        # chat_rules.REPLY_LIMIT
NAME_LIMIT = 48    # nome ou local dentro da frase (rei_messages.NAME_LIMIT)
NO_REPEAT_DAYS = 7
NEAR_SHARE = 90    # "quase lá": 90% da meta do mês recebidos

REQUIRED = {
    "greeting": (), "progress": ("mes", "percent", "falta"), "near": ("mes", "falta"), "done": ("mes",), "nudge": (),
    "record": ("valor",), "first_place": ("local",), "comeback": (), "who": (),
}

# {,nome} vira ", Ana" (ou nada, sem nome); {Mes} é o mês com inicial maiúscula.
CATALOG = {
    "greeting": (
        "Oi{,nome}!",
        "Olá{,nome}!",
        "Oi{,nome}! Bom ver você por aqui.",
        "Olá{,nome}! Vamos juntos nessa meta.",
        "Oi{,nome}! Estou por aqui para ajudar.",
        "Olá{,nome}! Aqui estão seus números.",
        "Oi{,nome}! Pode contar comigo.",
        "Olá{,nome}! Que bom ter você aqui.",
    ),
    "progress": (
        "{Mes} está em {percent}: faltam {falta}. Bora fechar?",
        "{Mes} chegou a {percent} da meta. Faltam {falta}.",
        "Você já tem {percent} da meta de {mes}. Faltam {falta}.",
        "Meta de {mes}: {percent} recebidos, faltam {falta}.",
        "{percent} da meta de {mes} já está no bolso. Faltam {falta}.",
        "Faltam {falta} para a meta de {mes}, que já está em {percent}.",
        "{Mes} segue em {percent}. Mais {falta} e a meta fecha.",
        "Em {mes}, {percent} da meta já entrou. Faltam {falta}.",
    ),
    "near": (
        "Quase lá: faltam só {falta} para a meta de {mes}.",
        "Está perto! Só {falta} para fechar {mes}.",
        "A meta de {mes} está a {falta} de distância. Quase lá!",
        "Reta final de {mes}: faltam {falta}.",
        "Mais {falta} e a meta de {mes} está batida.",
        "Quase lá! {Mes} pede só mais {falta}.",
        "Falta pouco: {falta} para a meta de {mes}.",
    ),
    "done": (
        "Meta de {mes} batida! Cada novo recebimento é avanço.",
        "{Mes} com a meta batida!",
        "Meta de {mes} alcançada. O que entrar agora é avanço extra.",
        "Bateu a meta de {mes}! Siga no ritmo.",
        "A meta de {mes} está batida. Belo trabalho!",
        "Meta de {mes} no bolso!",
        "Meta de {mes} cumprida. Cada recebimento a mais conta.",
    ),
    "nudge": (
        "Bora registrar o próximo trabalho?",
        "Quando tiver um trabalho novo, é só me contar.",
        "Me conte o próximo recebimento que eu monto o cartão.",
        "Um registro por vez deixa a meta em dia.",
        "Tem trabalho novo? Escreva do seu jeito que eu monto o cartão.",
        "Registrar na hora evita esquecer depois.",
        "Se algo caiu hoje, me conte e eu monto o cartão.",
    ),
    "record": (
        "Recorde: {valor} recebidos em freela este mês, o maior até hoje.",
        "Novo recorde! {valor} em freela este mês, mais do que em qualquer mês anterior.",
        "Este é seu melhor mês em freela: {valor} recebidos.",
        "Recorde do mês: {valor} em freela, o maior até aqui.",
        "{valor} em freela este mês: recorde!",
        "Marca nova: {valor} recebidos em freela, o maior mês até agora.",
        "Recorde batido: {valor} em freela este mês.",
    ),
    "first_place": (
        "Primeiro trabalho em {local} registrado.",
        "Primeiro registro em {local}. Boa estreia!",
        "{local} entrou para a sua lista de trabalhos.",
        "Estreia em {local} registrada.",
        "Primeiro trabalho em {local}: anotado.",
        "Local novo na sua história: {local}.",
        "Primeira vez em {local}. Registro feito.",
    ),
    "comeback": (
        "Trabalho registrado. Bom ver a meta andando.",
        "Mais um trabalho no caminho da meta.",
        "Registro feito. Cada trabalho conta.",
        "Boa! Esse registro faz diferença na meta.",
        "Trabalho anotado. Vamos em frente.",
        "Esse registro faz a meta andar.",
        "Bom ter esse trabalho na conta.",
    ),
    "who": (
        "Sou o Rei, parceiro das suas metas. Funciono por regras, sem IA: lanço trabalhos, digo quanto falta e lembro dos "
        "pagamentos do dia. Nada é gravado sem você confirmar.",
        "Eu sou o Rei. Monto os cartões dos seus lançamentos, mostro quanto falta para a meta e lembro dos pagamentos de hoje. "
        "Funciono por regras, sem IA, e nada é gravado sem você confirmar.",
        "Sou o Rei, o assistente das suas metas. Sigo regras, sem IA: anoto trabalhos, respondo quanto falta e aviso dos "
        "pagamentos do dia. Só gravo depois do seu Confirmar.",
        "Aqui é o Rei. Ajudo a lançar trabalhos e recebimentos, a ver quanto falta e a lembrar dos pagamentos do dia. Funciono "
        "por regras, sem IA. Nada entra sem você confirmar.",
        "Sou o Rei, parceiro da sua meta. Trabalho por regras, sem IA: preparo os cartões, conto quanto falta e lembro do que "
        "cai hoje. Nada é gravado sem o seu Confirmar.",
        "Eu sou o Rei. Cuido dos registros com você: lançamentos, quanto falta e pagamentos do dia. Funciono por regras, sem "
        "IA, e só gravo o que você confirmar.",
        "Sou o Rei, que acompanha suas metas. Uso regras, sem IA, para montar cartões, mostrar quanto falta e lembrar dos "
        "pagamentos de hoje. Nada é gravado sem você confirmar.",
    ),
}

_FIELD = re.compile(r"\{(,?)(\w+)\}")
# Faixas de emoji usadas pelo catálogo e as comuns (símbolos e pictogramas).
_EMOJI_RE = re.compile("[\U0001F300-\U0001FAFF☀-➿]️?")


def _clean(value):
    text = " ".join(str(value or "").split())
    return text if len(text) <= NAME_LIMIT else text[:NAME_LIMIT - 1].rstrip() + "…"


def _render(template, ctx):
    missing = []

    def field(match):
        optional, key = match.group(1), match.group(2)
        if key == "Mes":
            value = _clean(ctx.get("mes"))
            value = value[:1].upper() + value[1:]
        else:
            value = _clean(ctx.get(key))
        if optional:
            return f", {value}" if value else ""
        if not value:
            missing.append(key)
        return value

    text = _FIELD.sub(field, template)
    return None if missing else text


def _offset(kind, salt):
    return int(hashlib.sha256(f"{kind}|{salt}".encode("utf-8")).hexdigest(), 16)


def index_for(kind, day, salt=""):
    """Posição da frase no catálogo: gira um por dia a partir de um deslocamento fixo por (kind, salt). Com 7 frases ou
    mais, 7 dias seguidos têm 7 frases diferentes. Sem relógio: só ``day``."""
    size = len(CATALOG[kind])
    return (date.fromisoformat(str(day)[:10]).toordinal() + _offset(kind, salt)) % size


def pick(kind, day, ctx=None, salt=""):
    """Frase do catálogo para ``kind`` no dia ``day``, estável e sem repetir em 7 dias. "" quando o tipo não existe, o dia
    é inválido ou falta um valor de ``REQUIRED[kind]``."""
    if kind not in CATALOG:
        return ""
    ctx = ctx if isinstance(ctx, dict) else {}
    try:
        index = index_for(kind, day, salt)
    except (TypeError, ValueError):
        return ""
    if any(not _clean(ctx.get(key)) for key in REQUIRED[kind]):
        return ""
    text = _render(CATALOG[kind][index], ctx)
    if not text:
        return ""
    if ctx.get("emoji") and kind in EMOJI and not _EMOJI_RE.search(text):
        text = f"{text} {EMOJI[kind]}"
    return text[:LIMIT]


def emoji_count(text):
    return len(_EMOJI_RE.findall(str(text or "")))


def cap_emoji(text, keep=1):
    """Deixa no máximo ``keep`` emoji (os primeiros) e tira os outros, com o espaço antes deles."""
    seen = 0

    def drop(match):
        nonlocal seen
        seen += 1
        return match.group(0) if seen <= keep else ""

    out = re.sub(r" ?(?:" + _EMOJI_RE.pattern + ")", drop, str(text or ""))
    return out


def strip_emoji(text):
    """Texto de cartão: nunca leva emoji."""
    return cap_emoji(text, 0)


def near_goal(state):
    """"Quase lá" (sem marca): na meta do mês, recebido em 90% ou mais, ou falta 1 turno pelo ticket médio
    (``rei_habits.ticket``: o que falta receber no mês cabe em um trabalho). Meta batida não é "quase lá" (é "done"). Sem
    meta do mês, False. Só o recebido conta; o previsto nunca entra."""
    try:
        target = state.get("monthly_target_cents")
        received = state.get("monthly_received_cents") or 0
        if not isinstance(target, int) or isinstance(target, bool) or target <= 0:
            return False
        if received >= target:
            return False
        if received * 100 >= target * NEAR_SHARE:
            return True
        average = rei_habits.ticket(state)
        return bool(average and average > 0 and target - received <= average)
    except (AttributeError, TypeError, ValueError):
        return False
