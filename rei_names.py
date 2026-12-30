"""Nomes de empresas e locais no Rei 3 (3.16.0): resolvedor único para lançamento, passo a passo, consultas e cancelamento.
Contrato em ``docs/rei3/contratos.md``, seção 6.2. Dona: S2.

Funções puras: sem relógio, sem banco e sem gravar nada. Não importa ``chat_rules`` nem ``domain`` (o ``chat_rules`` importa este
módulo), só ``calculations``, que também é puro.

Ordem de decisão do ``resolve`` (D9 e A4):
1. ``exact``: o termo é o nome de uma origem (mesma ``place_key``), também com os espaços colados ("rt 166" para "RT166");
2. ``alias``: o termo é um apelido ativo cujo alvo ainda é uma origem conhecida (o nome exato vence o apelido);
3. ``prefix``: cada palavra do termo começa uma palavra do nome, na ordem ("rt" para "RT166", "central" para "Café Central");
   mais de uma origem assim é ``ambiguous`` ("Qual delas?"); termo de uma palavra também vale colado ("centralfreela");
   termo feito só de palavras reservadas para aqui (``none``);
4. ``approx``: erro de digitação pela distância Damerau OSA (troca de vizinhas conta 1), contra o nome inteiro ou contra um
   trecho de palavras seguidas do mesmo tamanho do termo. Limite pelo total de letras do termo: 0 erro até 4 letras, 1 de 5 a 8,
   2 a partir de 9. Números nunca são aproximados (os algarismos do termo e do nome têm de ser os mesmos). Empate na menor
   distância entre origens diferentes é ``ambiguous``. O aproximado nunca vai direto ao cartão: quem chama pergunta.
"""
from __future__ import annotations

import re
import unicodedata

from calculations import income_category

CATEGORIES = ("freelance", "project", "salary")

# Palavras que nunca são nome nem apelido: vocabulário do próprio chat (verbos de lançamento, datas, respostas e tipos).
RESERVED = frozenset("""
outra outro outras outros hoje ontem amanha anteontem agora depois antes
recebi receber recebido recebida recebimento lanca lancar lancei lancamento lancamentos lance incluir inclui incluo inclua registrar registra
anota anotar cancelar cancela cancelei desfazer agendar agenda agendado corrigir editar confirmar confirmo descartar
sim nao ok pular pula varia talvez ajuda oi ola rei obrigado obrigada valeu
quanto quanta falta faltam total valor valores reais real pix dinheiro meta metas
salario salarios freela freelance freelas freelances frela frelas frila frilas freella freellas freelancer freelancers frelance
projeto projetos empresa empresas local locais cliente clientes trabalho trabalhos turno turnos
comanda comandas pagamento pagamentos parcela adiantamento novo nova mes semana dia dias ano
janeiro fevereiro marco abril maio junho julho agosto setembro outubro novembro dezembro
segunda terca quarta quinta sexta sabado domingo
""".split())

# Palavras de tipo: dentro de um nome ("Central Freela Exemplo") não servem para aproximar, e um termo que é uma delas, ou que
# difere dela por uma letra ("frela", "frila", "projetu"), nunca vira nome parecido nem apelido (conversa-06).
TYPE_WORDS = frozenset("freela freelance salario projeto empresa local cliente".split())

# Respostas e botões do próprio chat que nunca são o nome de um cadastro novo.
RESERVED_PHRASES = frozenset(("outra empresa", "outro local", "outro cliente", "outro nome", "empresa nova", "nova empresa", "novo local",
                              "local novo", "novo cliente", "cliente novo", "so dessa vez", "sim sempre", "agora nao", "ainda nao",
                              "ja recebi", "vou receber", "nao sei", "por hora", "valor fixo", "valor fixo por trabalho"))

# Ligações que não contam como palavra do nome ("da central" = "central").
_CONNECTORS = frozenset("de do da dos das e o a os as em no na nos nas pela pelo".split())
_ALIAS_MIN_LETTERS = 3
_LEARN_MIN_WORD = 5
_ORIGIN_ORDER = {"cadastro": 0, "historico": 1}


def place_key(name):
    """``operations.place_key``: sem maiúsculas (casefold), sem acentos e com espaços simples. Igual também a
    ``chat_rules._key`` e ``rei_initiatives._place_key`` nos nomes comuns (paridade testada)."""
    text = unicodedata.normalize("NFKD", str(name or "").casefold())
    return " ".join("".join(ch for ch in text if not unicodedata.combining(ch)).split())


def _words(key):
    """Palavras de uma chave, só letras e algarismos (pontuação vira espaço)."""
    return re.findall(r"[^\W_]+", key)


def _term_words(term):
    """Palavras do termo sem as ligações do começo e do meio ("da central freela" -> ["central", "freela"])."""
    return [w for w in _words(place_key(term)) if w not in _CONNECTORS]


def _letters(text):
    return sum(ch.isalpha() for ch in text)


def _digits(text):
    return "".join(ch for ch in text if ch.isdigit())


def osa(a, b):
    """Distância Damerau-Levenshtein restrita (optimal string alignment): inserção, remoção, troca e transposição de vizinhas."""
    if a == b:
        return 0
    rows = [list(range(len(b) + 1))]
    for i in range(1, len(a) + 1):
        row = [i] + [0] * len(b)
        for j in range(1, len(b) + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            row[j] = min(rows[i - 1][j] + 1, row[j - 1] + 1, rows[i - 1][j - 1] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                row[j] = min(row[j], rows[i - 2][j - 2] + 1)
        rows.append(row)
    return rows[-1][-1]


def budget(term):
    """Erros aceitos pelo total de letras do termo (D9): 0 até 4, 1 de 5 a 8, 2 a partir de 9."""
    letters = _letters(term)
    return 0 if letters <= 4 else 1 if letters <= 8 else 2


def _row_day(row):
    return max(str(row.get(field) or "") for field in ("work_on", "received_on", "due_on", "date"))


def sources_from_state(state):
    """Nomes conhecidos, cada um uma vez (pela ``place_key``), com o tipo e de onde vem.

    - ``cadastro``: ``state["workplaces"]`` (tipo do cadastro; retrato antigo sem tipo é freelance, como
      ``clients.place_category``) e ``state["salary_sources"]`` (salários guardados pelo Rei, D3), nessa ordem;
    - ``historico``: origens que só existem nos lançamentos. O tipo é o da maioria das linhas não canceladas
      (``calculations.income_category``); empate, o da linha mais recente; empate também na data, salário antes de projeto e
      de freelance (assim o Rei pergunta em vez de tratar como freelance); só com linhas canceladas, a maioria delas.
      Nome só com salário tem ``category: "salary"`` (C6). Depois, locais da agenda sem cadastro (agenda antiga, só o nome):
      freelance, como o turno. "Local a definir" não é nome.
    """
    state = state or {}
    found, order = {}, []

    def add(name, category, origin):
        key = place_key(name)
        if not key or key in found:
            return
        found[key] = {"name": " ".join(str(name).split()), "key": key, "category": category, "origin": origin}
        order.append(key)

    for place in state.get("workplaces") or []:
        category = place.get("category")
        add(place.get("name"), category if category in ("freelance", "project") else "freelance", "cadastro")
    for salary in state.get("salary_sources") or []:
        add(salary.get("name"), "salary", "cadastro")

    history = {}
    for row in state.get("ledger") or []:
        key = place_key(row.get("source"))
        if not key or key in found:
            continue
        item = history.setdefault(key, {"name": row.get("source"), "live": {}, "cancelled": {}})
        bucket = item["cancelled"] if row.get("status") == "cancelled" else item["live"]
        category = income_category(row)
        count, last = bucket.get(category, (0, ""))
        bucket[category] = (count + 1, max(last, _row_day(row)))
    for key, item in history.items():
        votes = item["live"] or item["cancelled"]
        category = max(votes, key=lambda c: (votes[c][0], votes[c][1], CATEGORIES.index(c)))
        add(item["name"], category, "historico")
    for job in state.get("schedule") or []:
        if place_key(job.get("place")) != "local a definir":
            add(job.get("place"), "freelance", "historico")
    return [found[key] for key in order]


def _public(source):
    return {"name": source["name"], "key": source["key"], "category": source["category"], "origin": source["origin"]}


def _sorted(sources):
    return sorted((_public(s) for s in sources), key=lambda s: (_ORIGIN_ORDER.get(s["origin"], 9), s["key"]))


def _prefix_match(words, key_words):
    """Cada palavra do termo começa uma palavra do nome, na ordem, sem repetir palavra do nome."""
    at = 0
    for word in words:
        while at < len(key_words) and not key_words[at].startswith(word):
            at += 1
        if at == len(key_words):
            return False
        at += 1
    return True


def type_like(word):
    """A palavra é uma palavra de tipo, uma forma dela já reservada ("frila") ou difere dela por uma letra ("frela")."""
    word = place_key(word)
    if word in TYPE_WORDS or (word in RESERVED and word.startswith(("fr", "sal", "proj"))):
        return True
    return len(word) >= 4 and any(osa(word, kind) <= 1 for kind in TYPE_WORDS)


def _approx_distance(term_key, words, source):
    """Menor distância entre o termo e o nome inteiro ou um trecho de palavras seguidas do mesmo tamanho; None se os números
    não forem os mesmos. Os trechos não usam as palavras de tipo do nome ("freela" em "Central Freela Exemplo")."""
    key_words = [w for w in _words(source["key"]) if w not in _CONNECTORS]
    windows = [" ".join(key_words)]
    if len(words) < len(key_words):
        windows += [" ".join(part) for part in (key_words[i:i + len(words)] for i in range(len(key_words) - len(words) + 1))
                    if any(w not in TYPE_WORDS for w in part)]
    best = None
    for window in windows:
        if _digits(window) != _digits(term_key):
            continue
        dist = min(osa(" ".join(words), window), osa("".join(words), window.replace(" ", "")))
        best = dist if best is None else min(best, dist)
    return best


def resolve(term, sources, aliases):
    """Resolve ``term`` entre ``sources`` (de ``sources_from_state``) e ``aliases`` (``state["aliases"]``, só ativos).

    Devolve ``{"kind", "match", "candidates"}``: com um resultado, ``match`` é ele e ``candidates == [match]``; em
    ``ambiguous``, ``match`` é None e ``candidates`` traz as opções (cadastro primeiro, depois pelo nome); em ``none``, nada.
    """
    none = {"kind": "none", "match": None, "candidates": []}
    term_key = place_key(term)
    words = _term_words(term)
    if not words or sum(_letters(w) + len(_digits(w)) for w in words) < 2:
        return none
    sources = list(sources or [])
    by_key = {s["key"]: s for s in sources}

    def one(kind, source):
        match = _public(source)
        return {"kind": kind, "match": match, "candidates": [match]}

    def many(found):
        return {"kind": "ambiguous", "match": None, "candidates": _sorted(found)}

    # 1. exato (também com as ligações do começo tiradas e com os espaços colados)
    plain = " ".join(words)
    for candidate in (term_key, plain):
        if candidate in by_key:
            return one("exact", by_key[candidate])
    glued = [s for s in sources if "".join(_words(s["key"])) == "".join(words)]
    if len(glued) == 1:
        return one("exact", glued[0])
    # Só palavras do próprio chat ("outra", "hoje", "salário"): nunca vira apelido, prefixo nem aproximado de um nome.
    if all(w in RESERVED or type_like(w) for w in words):
        return none
    # 2. apelido ativo, com alvo conhecido
    for alias in aliases or []:
        if alias.get("removed_at"):
            continue
        alias_key = alias.get("key") or place_key(alias.get("alias"))
        if alias_key in (term_key, plain):
            target = by_key.get(alias.get("target_key") or place_key(alias.get("target")))
            if target:
                return one("alias", target)
    # 3. prefixo por palavra
    prefixed = [s for s in sources if _prefix_match(words, [w for w in _words(s["key"]) if w not in _CONNECTORS])]
    if not prefixed and len(words) == 1 and _letters(words[0]) >= 4:
        # Nome colado e cortado ("centralfreela" para "Central Freela Exemplo").
        prefixed = [s for s in sources if "".join(_words(s["key"])).startswith(words[0])]
    if len(prefixed) == 1:
        return one("prefix", prefixed[0])
    if prefixed:
        return many(prefixed)
    # 4. aproximado
    limit = budget(plain)
    if limit == 0:
        return none
    scored = [(d, s) for s in sources for d in [_approx_distance(term_key, words, s)] if d is not None and 0 < d <= limit]
    if not scored:
        return none
    best = min(d for d, _ in scored)
    nearest = [s for d, s in scored if d == best]
    return one("approx", nearest[0]) if len(nearest) == 1 else many(nearest)


def reserved_name(name):
    """O texto não serve como nome de cadastro novo: uma palavra reservada sozinha, uma resposta ou botão do chat
    (``RESERVED_PHRASES``) ou só ligações. Nomes de duas palavras comuns ("Empresa Nova Era", "Casa Nova") servem."""
    key = place_key(name)
    words = _words(key)
    if not words or " ".join(words) in RESERVED_PHRASES:
        return True
    meaningful = [w for w in words if w not in _CONNECTORS]
    return not meaningful or (len(meaningful) == 1 and meaningful[0] in RESERVED)


def alias_ok(term):
    """O termo pode virar apelido: 3 letras ou mais, sem algarismo e sem ser só palavra reservada ou ligação (D9)."""
    key = place_key(term)
    words = _words(key)
    if not words or _digits(key) or _letters(key) < _ALIAS_MIN_LETTERS:
        return False
    return not reserved_name(term) and any(w not in RESERVED and w not in _CONNECTORS and not type_like(w) for w in words)


def learnable(term, match):
    """[Sim, sempre] pode aparecer para ``term`` aproximado de ``match``: ``alias_ok`` e toda palavra que difere entre o termo e
    o nome tem 5 letras ou mais. Uma palavra curta trocada ("clinica sel" para "Clínica Sol") pode ser outro lugar de
    verdade: o Rei pergunta, mas só oferece [Só dessa vez] (regra conservadora da S2; nada é gravado a mais)."""
    if not alias_ok(term) or not match:
        return False
    words = _term_words(term)
    key_words = [w for w in _words(match["key"]) if w not in _CONNECTORS]
    if len(words) != len(key_words):
        # Termo colado, cortado ou com palavra a mais: compara a palavra mais curta envolvida.
        return min(len(w) for w in words) >= _LEARN_MIN_WORD
    return all(a == b or min(len(a), len(b)) >= _LEARN_MIN_WORD for a, b in zip(words, key_words))
