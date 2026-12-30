"""Linguagem pura do Rei 2: números por extenso, respostas curtas, voltar, mesmo lugar e erros de digitação de verbos
(Rei 2, 3.15.0). Contrato em ``docs/rei2/contratos.md``.

Funções puras: sem estado, sem relógio, sem banco e sem importar ``chat_rules`` (quem importa este módulo é o
``chat_rules``; o contrário criaria import circular). Nada aqui grava ou decide um lançamento: só reconhece palavras.

Todas recebem ``norm``: o texto já normalizado por ``chat_rules._norm`` (minúsculas, sem acento, mesmo comprimento do texto
original, para os índices continuarem valendo).

Além das funções do contrato, ``find_extenso(norm)`` devolve os valores por extenso de uma frase com as posições, no mesmo
formato de ``chat_rules._amounts`` (``[(centavos, início, fim, marcado)]``), para a S1b mascarar o trecho e saber se havia
palavra de dinheiro colada ao número. É só acréscimo; o contrato não muda.
"""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

SHORT_KINDS = ("yes", "no", "option", "date", "amount", "none")

MAX_REAIS = 999999  # "de zero a novecentos e noventa e nove mil" (plano, S1a)
MAX_DIGIT_REAIS = 10000000  # mesmo teto de chat_rules._parse_number para valores escritos com algarismos
MAX_ORDINAL = 8  # chat_rules.MAX_OPTIONS
SHORT_MAX = 80  # resposta curta: o maior valor por extenso cabe; frase longa segue o caminho normal do chat

UNITS = {"um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4, "cinco": 5, "seis": 6, "sete": 7, "oito": 8,
         "nove": 9}
TEENS = {"dez": 10, "onze": 11, "doze": 12, "treze": 13, "quatorze": 14, "catorze": 14, "quinze": 15, "dezesseis": 16,
         "dezasseis": 16, "dezessete": 17, "dezassete": 17, "dezoito": 18, "dezenove": 19, "dezanove": 19}
TENS = {"vinte": 20, "trinta": 30, "quarenta": 40, "cinquenta": 50, "cincoenta": 50, "cinqüenta": 50, "sessenta": 60,
        "setenta": 70, "oitenta": 80, "noventa": 90}
HUNDREDS = {"duzentos": 200, "duzentas": 200, "trezentos": 300, "trezentas": 300, "quatrocentos": 400,
            "quatrocentas": 400, "quinhentos": 500, "quinhentas": 500, "seiscentos": 600, "seiscentas": 600,
            "setecentos": 700, "setecentas": 700, "oitocentos": 800, "oitocentas": 800, "novecentos": 900,
            "novecentas": 900}
NUMBER_WORDS = frozenset(UNITS) | frozenset(TEENS) | frozenset(TENS) | frozenset(HUNDREDS) | {"cem", "cento", "mil", "zero"}
MONEY_WORDS = frozenset(("reais", "real", "conto", "contos", "pila", "pilas"))
CENT_WORDS = frozenset(("centavo", "centavos"))
# Depois do número, estas palavras fazem dele quantidade, data ou hora, nunca dinheiro ("dois turnos", "mil vezes",
# "cinco de janeiro"). Mesma lista de chat_rules._mask_non_money e das exceções de chat_rules._MIL_RE.
QUANTITY_WORDS = frozenset("""x vez vezes freela freelas freelance freelances trabalho trabalhos turno turnos diaria diarias extra
extras parcela parcelas dia dias semana semanas mes meses hora horas minuto minutos lancamento lancamentos comanda comandas mesa
mesas pessoa pessoas cliente clientes convidado convidados mensagem mensagens ano anos desculpas coisa coisas motivo motivos beijo
beijos plantao plantoes noite noites evento eventos pix ultimos ultimas opcao opcoes""".split())
MONTH_WORDS = frozenset(("janeiro", "fevereiro", "marco", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
                         "novembro", "dezembro", "jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov",
                         "dez"))
# Antes do número: "dia cinco" é data; "às duas" é hora.
DATE_BEFORE = frozenset(("dia", "as"))

_TOKEN = re.compile(r"r\$|[a-zü]+|\d+(?:[.,]\d+)*")
_MONEY_CONTEXT = re.compile(r"r\$|\b(?:reais|real|contos?|pilas?)\b")


def _tokens(norm):
    return [(m.group(), m.start(), m.end()) for m in _TOKEN.finditer(norm or "")]


# ---------------------------------------------------------------- números por extenso

def _tens(words, i):
    """0 a 99 a partir de ``words[i]``: (valor, próximo índice) ou None."""
    if i >= len(words):
        return None
    w = words[i]
    if w in TEENS:
        return TEENS[w], i + 1
    if w in TENS:
        value, j = TENS[w], i + 1
        if j + 1 < len(words) and words[j] == "e" and words[j + 1] in UNITS:
            return value + UNITS[words[j + 1]], j + 2
        return value, j
    if w in UNITS:
        return UNITS[w], i + 1
    if w == "zero":
        return 0, i + 1
    return None


def _group(words, i):
    """0 a 999: "cem", "cento e X", "duzentos [e X]" ou 0 a 99. "cento" sozinho e "cem e X" não valem."""
    if i >= len(words):
        return None
    w = words[i]
    if w == "cem":
        return 100, i + 1
    if w == "cento" or w in HUNDREDS:
        base = 100 if w == "cento" else HUNDREDS[w]
        if i + 1 < len(words) and words[i + 1] == "e":
            rest = _tens(words, i + 2)
            if rest and rest[0] > 0:
                return base + rest[0], rest[1]
        return (base, i + 1) if w != "cento" else None
    return _tens(words, i)


def _integer(words, i):
    """Parte inteira em reais, de 0 a 999.999: ([X] mil [[e] Y]) ou Y. Devolve (valor, próximo índice) ou None."""
    first = _group(words, i)
    j = first[1] if first else i
    if j < len(words) and words[j] == "mil":
        if first and first[0] == 0:
            return None  # "zero mil"
        thousands = first[0] if first else 1
        value, j = thousands * 1000, j + 1
        rest = None
        if j + 1 < len(words) and words[j] == "e":
            rest = _group(words, j + 1)
        if rest is None and j < len(words):
            rest = _group(words, j)
            # Sem o "e", só vale centena ("mil duzentos e cinquenta"); "mil cinquenta" fica de fora.
            if rest and words[j] not in HUNDREDS and words[j] not in ("cem", "cento"):
                rest = None
        if rest and rest[0] > 0:
            value, j = value + rest[0], rest[1]
        return value, j
    return first


def _one_needs_money(words, i, j):
    """"um/uma" sozinhos só contam seguidos de palavra de dinheiro ("um pix" nunca vira R$ 1,00)."""
    return j == i + 1 and words[i] in ("um", "uma")


def _cents_tail(words, j):
    """Depois da palavra de dinheiro: "e cinquenta centavos", "cinquenta centavos" ou "e 30 centavos". (centavos, próximo índice)
    ou None."""
    k = j + 1 if j < len(words) and words[j] == "e" else j
    if k + 1 < len(words) and re.fullmatch(r"\d{1,2}", words[k]) and words[k + 1] in CENT_WORDS and 0 < int(words[k]) <= 99:
        return int(words[k]), k + 2  # "duzentos reais e 30 centavos"
    part = _tens(words, k)
    if part and 0 < part[0] <= 99 and part[1] < len(words) and words[part[1]] in CENT_WORDS:
        return part[0], part[1] + 1
    return None


def _parse_at(words, i):
    """Valor por extenso que começa em ``words[i]``.

    Devolve ``(centavos, próximo índice, marcado)`` ou None. ``marcado`` = havia palavra de dinheiro logo depois da parte
    inteira. "dez reais e cinquenta" (sem "centavos") devolve só os dez reais, sem marca: o "e cinquenta" pode ser outro valor
    ou centavos, e quem decide é a pergunta do chat, nunca este módulo.
    """
    if i >= len(words) or words[i] not in NUMBER_WORDS:
        return None
    whole = _integer(words, i)
    if whole is None:
        return None
    reais, j = whole
    if j < len(words) and words[j] in CENT_WORDS:
        # "cinquenta centavos": a parte inteira era, na verdade, os centavos.
        only_tens = _tens(words, i)
        if only_tens and only_tens[1] == j and 0 < reais <= 99:
            return reais, j + 1, False
        # "dois mil e trinta centavos": com o milhar, o "e <dezena> centavos" final são os centavos e o que vem antes é a parte em
        # reais (R$ 2.000,30, nunca R$ 20,30). Sem palavra de dinheiro, fica sem marca e o chat pergunta o valor. Sem o milhar
        # ("duzentos e cinquenta centavos": R$ 2,50 ou R$ 200,50?), continua sem leitura.
        for k in range(i + 1, j):
            if words[k] != "e" or "mil" not in words[i:k]:
                continue
            head, tail = _integer(words[:k], i), _cents_tail(words, k)
            if head and head[1] == k and head[0] > 0 and tail and tail[1] == j + 1:
                return head[0] * 100 + tail[0], j + 1, False
        return None
    marked = j < len(words) and words[j] in MONEY_WORDS
    if _one_needs_money(words, i, j) and not marked:
        return None
    if not marked:
        # "duzentos e 30 centavos", "cem e cinco centavos": os centavos vão junto, sem marca (o chat pergunta o valor com a soma
        # no botão). Antes, o extenso virava só dica e o "30 centavos" sozinho marcava R$ 0,30.
        tail = _cents_tail(words, j) if j < len(words) and words[j] == "e" else None
        if tail:
            return reais * 100 + tail[0], tail[1], False
        return reais * 100, j, False
    j += 1
    tail = _cents_tail(words, j)
    if tail:
        return reais * 100 + tail[0], tail[1], True
    if j + 1 < len(words) and words[j] == "e" and _group(words, j + 1):
        return reais * 100, j, False  # "dez reais e cinquenta", "mil reais e duzentos": ambíguo, sem marca
    return reais * 100, j, True


def parse_extenso(norm):
    """Valor por extenso em centavos ("mil e duzentos" -> 120000, "cinquenta reais e cinquenta centavos" -> 5050), ou None.

    O texto inteiro precisa ser o valor (com "r$" antes e palavra de dinheiro depois, opcionais): é a leitura de uma resposta
    curta ou de um trecho já recortado. Para achar valores no meio de uma frase, use ``find_extenso``.
    De zero a 999.999 reais, com "mil", "cem/cento", o conector "e" e centavos. "meia" nunca conta; "um/uma" só conta
    seguido de palavra de dinheiro ou de "mil". Valor zero devolve None (não é valor de lançamento)."""
    tokens = _tokens(_strip(norm))
    words = [t[0] for t in tokens]
    if words[:1] == ["r$"]:
        words = words[1:]
    if not words:
        return None
    parsed = _parse_at(words, 0)
    if not parsed:
        return None
    cents, j, _ = parsed
    if j != len(words) or cents <= 0:
        return None
    return cents


def find_extenso(norm):
    """Valores por extenso dentro de uma frase: ``[(centavos, início, fim, marcado)]``, como ``chat_rules._amounts``.

    ``marcado`` é True quando há "r$" logo antes ou palavra de dinheiro logo depois (o trecho inclui essa palavra e os
    centavos). Ficam de fora: número seguido de quantidade, data ou hora ("dois turnos", "cinco de janeiro", "mil vezes",
    "duas e meia"), número depois de "dia" ou "às", "mil" colado a algarismo ("2 mil", que é de ``chat_rules._MIL_RE``) e
    valor zero. Sem busca aproximada: só as palavras da tabela."""
    tokens = _tokens(norm)
    words = [t[0] for t in tokens]
    found = []
    i = 0
    while i < len(words):
        parsed = _parse_at(words, i)
        if not parsed:
            i += 1
            continue
        cents, j, marked = parsed
        before = words[i - 1] if i else ""
        after = words[j] if j < len(words) else ""
        after2 = words[j + 1] if j + 1 < len(words) else ""
        skip = (cents <= 0 or before in DATE_BEFORE or after in QUANTITY_WORDS
                or (after == "de" and after2 in MONTH_WORDS) or (after == "e" and after2 == "meia")
                or (words[i] == "mil" and re.fullmatch(r"\d+(?:[.,]\d+)*", before or "x")))
        if not skip:
            start, end = tokens[i][1], tokens[j - 1][2]
            if before == "r$":
                start, marked = tokens[i - 1][1], True
            found.append((cents, start, end, bool(marked)))
        i = j
    # "duzentos cinquenta reais", "cem e cinquenta reais": um número sem marca colado (só espaço ou "e") a um marcado. A palavra
    # de dinheiro pode ser da soma ou só da parte final; como em "dez reais e cinquenta", nenhum dos dois fica marcado e o chat
    # pergunta o valor, em vez de lançar só a parte final.
    for k in range(len(found) - 1):
        first, second = found[k], found[k + 1]
        if not first[3] and second[3] and norm[first[2]:second[1]].strip() in ("", "e"):
            found[k + 1] = (*second[:3], False)
    return found


def is_money_context(blank, amount_slot_open=False):
    """O trecho fala de dinheiro: reais, real, conto(s), pila(s), r$, ou ``amount_slot_open`` (o Rei perguntou o valor).

    ``blank`` é o texto normalizado com o número já retirado. É a regra do esboço, sem ampliar: "centavos", "pix", "valor" e
    "paguei" não contam. Quem chama passa o trecho perto do número (o ``marcado`` de ``find_extenso`` já faz isso), porque
    uma palavra de dinheiro de outro valor da mesma frase não pode marcar este."""
    return bool(amount_slot_open) or bool(_MONEY_CONTEXT.search(blank or ""))


# ---------------------------------------------------------------- respostas curtas

def _strip(norm):
    """Sem pontuação nas pontas e com espaços simples."""
    text = re.sub(r"\s+", " ", str(norm or "")).strip()
    return re.sub(r"^[\s.,;:!?…\"'()-]+|[\s.,;:!?…\"'()-]+$", "", text)


def _squeeze(word):
    """Letras repetidas viram uma ("simmm" -> "sim", "naooo" -> "nao")."""
    return re.sub(r"([a-z])\1+", r"\1", word)


_YES = frozenset(_squeeze(w) for w in ("sim", "s", "isso", "claro", "pode", "aham", "uhum"))
_NO = frozenset(("nao", "n"))
_ORDINALS = {"primeir": 1, "segund": 2, "terceir": 3, "quart": 4, "quint": 5, "sext": 6, "setim": 7, "oitav": 8}
_WEEKDAY_ORDINALS = frozenset(("segunda", "terca", "quarta", "quinta", "sexta"))
_ORDINAL_RE = re.compile(r"(?:(?:o|a)\s+)?(?:(" + "|".join(_ORDINALS) + r")[oa]|(ultim)[oa]|([1-8])\s*[oa]?)(?:\s+opcao)?")
_DATE_WORDS = re.compile(r"(?:(?:para|pra|pro)\s+)?(?:hoje|amanha|ontem|anteontem|depois de amanha|"
                         r"(?:na\s+|no\s+)?(?:segunda|terca|quarta|quinta|sexta)(?:\s*-?\s*feira)?|(?:no\s+)?(?:sabado|domingo)|"
                         r"(?:dia\s+)?\d{1,2}(?:/\d{1,2}(?:/\d{2,4})?)?|dia\s+\d{1,2})")
_DIGIT_AMOUNT = re.compile(r"(r\$\s*)?(\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d+,\d{1,2}|\d+\.\d{1,2}|\d+)(?:\s*(mil|k))?"
                           r"(?:\s*(?:reais|real|contos?|pilas?))?")


def _options(asked_options):
    """``[{"label", "value"}]``; aceita também texto simples (o corpus guarda só os rótulos)."""
    out = []
    for option in asked_options or []:
        if isinstance(option, dict) and option.get("label"):
            out.append({"label": str(option["label"]), "value": str(option.get("value") or option["label"])})
        elif isinstance(option, str) and option:
            out.append({"label": option, "value": option})
    return out[:MAX_ORDINAL]


def _digit_amount(text):
    m = _DIGIT_AMOUNT.fullmatch(text)
    if not m:
        return None
    raw = m.group(2)
    if "," in raw:
        raw = raw.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(?:\.\d{3})+", raw):
        raw = raw.replace(".", "")
    try:
        value = Decimal(raw) * (1000 if m.group(3) else 1)
    except InvalidOperation:
        return None
    cents = value * 100
    if value <= 0 or value > MAX_DIGIT_REAIS or cents != cents.to_integral_value():
        return None
    return int(cents)


def short_answer(norm, asked, asked_options):
    """Resposta curta à última pergunta do Rei: ``{"kind": "yes"|"no"|"option"|"date"|"amount"|"none", "value": ...}``.

    ``asked`` é o campo perguntado (``draft["asked"]``); ``asked_options`` é a lista ``[{"label", "value"}]`` gravada no
    rascunho (até 8). Ordinais (primeiro a oitavo, "último", dígitos 1 a 8) só valem com ``asked != "amount"`` e com
    ``asked_options``; ``value`` é então o ``value`` da opção escolhida.

    Formato de cada tipo:
    - yes/no: ``value`` True/False. Reconhecidos com qualquer ``asked``; quem chama decide o que significam.
    - option: também ``index`` (1 a 8). Numa pergunta de data, "segunda", "quarta", "quinta" e "sexta" são dias da semana
      (vão para ``date``), nunca ordinal. Ordinal além do número de opções ("o quinto" com 3) vem com ``value`` None e
      ``count`` (quantas opções havia), para o chat dizer quantas são.
    - date: só com ``asked == "date"``; ``value`` é o trecho de data normalizado ("amanha", "30/12", "dia 5", "sexta"), sem
      resolver: a data absoluta sai de ``chat_rules`` com a data do estado (esta função não tem relógio).
    - amount: só com ``asked == "amount"``; ``value`` em centavos (algarismos ou extenso).
    """
    text = _strip(norm)
    nothing = {"kind": "none", "value": None}
    if not text or len(text) > SHORT_MAX:
        return nothing
    words = text.replace(",", " ").split()
    squeezed = [_squeeze(w) for w in words]
    if squeezed and all(w in _YES for w in squeezed):
        return {"kind": "yes", "value": True}
    if text == "ainda nao" or (squeezed and all(w in _NO for w in squeezed)):
        return {"kind": "no", "value": False}
    options = _options(asked_options)
    if asked != "amount" and options:
        m = _ORDINAL_RE.fullmatch(text)
        if m and asked == "date" and m.group(1) and text.split()[-1] in _WEEKDAY_ORDINALS:
            m = None  # "segunda", "quinta", "sexta" numa pergunta de data são dias da semana, não a 2ª, 5ª ou 6ª opção
        if m:
            index = _ORDINALS[m.group(1)] if m.group(1) else len(options) if m.group(2) else int(m.group(3))
            if 1 <= index <= len(options):
                return {"kind": "option", "value": options[index - 1]["value"], "index": index}
            return {"kind": "option", "value": None, "index": index, "count": len(options)}
    if asked == "date" and _DATE_WORDS.fullmatch(text):
        return {"kind": "date", "value": text}
    if asked == "amount":
        cents = _digit_amount(text)
        if cents is None:
            cents = parse_extenso(text)
        if cents:
            return {"kind": "amount", "value": cents}
    return nothing


# ---------------------------------------------------------------- voltar, mesmo lugar e verbos

_STEP_BACK = frozenset(("voltar", "volta", "voltar um passo", "anterior", "pergunta anterior"))


def step_back(norm):
    """Pedido de voltar um passo: só "voltar", "volta", "voltar um passo", "anterior" e "pergunta anterior" (a mensagem
    inteira, sem contar pontuação). Nunca "desfaz", que é verbo de cancelamento, nem "volta" no meio de uma frase
    ("ele volta amanhã")."""
    return _strip(norm) in _STEP_BACK


_SAME_PLACE = re.compile(r"\bmesmo (?:lugar|local)\b|\bno mesmo\s*(?:$|[.,;!?])|\bla de novo\b")
_NEGATION = re.compile(r"\b(?:nao|nem|nunca)\b(?:\s+\S+){0,3}\s*$")


def same_place(norm):
    """"mesmo lugar", "mesmo local", "no mesmo" (no fim da frase), "lá de novo". "no mesmo dia" não é lugar, e a frase
    negada ("não foi no mesmo lugar") também não conta."""
    text = re.sub(r"\s+", " ", str(norm or ""))
    m = _SAME_PLACE.search(text)
    return bool(m) and not _NEGATION.search(text[:m.start()])


VERB_TYPOS = {"recbi": "recebi", "recebei": "recebi", "receby": "recebi", "agnda": "agenda", "fata": "falta"}
_VERB_TYPO_RE = re.compile(r"\b(" + "|".join(VERB_TYPOS) + r")\b")


def verb_typo(norm):
    """Corrige a tabela fechada de erros de verbo (recbi, recebei, receby -> recebi; agnda -> agenda; fata -> falta) e devolve
    o texto. Só a palavra inteira; sem busca aproximada (nem de números). A troca pode mudar o comprimento: quem usa
    índices aplica antes de medir."""
    return _VERB_TYPO_RE.sub(lambda m: VERB_TYPOS[m.group(1)], str(norm or ""))


def fix_verb_typos(text, norm):
    """``verb_typo`` aplicado ao mesmo tempo no texto original e no normalizado (acréscimo ao contrato, para a S1b).

    ``chat_rules`` usa os índices de ``norm`` para recortar nomes do texto original (``_display``); como a troca muda o
    comprimento, os dois precisam mudar juntos. ``norm`` precisa ser ``chat_rules._norm(text)`` (mesmo comprimento).
    Devolve ``(texto, norm)`` corrigidos; sem erro da tabela, devolve os dois sem mudança."""
    text, norm = str(text or ""), str(norm or "")
    if len(text) != len(norm):
        return text, norm
    out_text, out_norm, last = [], [], 0
    for m in _VERB_TYPO_RE.finditer(norm):
        fixed = VERB_TYPOS[m.group(1)]
        out_text += [text[last:m.start()], fixed]
        out_norm += [norm[last:m.start()], fixed]
        last = m.end()
    return "".join(out_text) + text[last:], "".join(out_norm) + norm[last:]
