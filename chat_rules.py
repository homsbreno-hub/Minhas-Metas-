"""Chat por regras: interpreta a mensagem sem IA, sem banco e sem relógio.

``interpret(text, state, draft)`` recebe o texto, o retrato atual das metas
(``Store.snapshot()``) e o rascunho da conversa. Devolve a resposta, uma proposta
opcional e o rascunho novo. Nada é gravado aqui: quem grava é o servidor, e só
depois que a pessoa confirma a proposta no cartão.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

import rei_cadastro  # Rei 3 (S2): conferências do cadastro pelo Rei; puro, não importa este módulo
import rei_habits  # Rei 3 (S3): valor e prazo de costume, "igual ao de sexta"; puro
import rei_language
import rei_names  # Rei 3 (S2): resolvedor de nomes e apelidos; puro
import rei_voice  # Rei 3 (S3): catálogo de frases; puro
from calculations import counts_in_monthly, hours_minutes, projects_in_monthly, shift_amounts

REPLY_LIMIT = 400
DRAFT_VERSION = 1
MAX_TURNS = 8
GUIDED_MAX_TURNS = 40  # o passo a passo tem mais etapas do que um lançamento escrito de uma vez
PICK_LIMIT = 3  # "cancelar o último": a pessoa escolhe entre os três últimos lançamentos
MAX_OPTIONS = 8
NEAR_WORK_DAYS = 3  # pagamento adiantado com o dia do trabalho: trabalho em aberto da mesma empresa até 3 dias antes ou depois gera aviso
MAX_TEXT = 600  # mensagens maiores não são um lançamento escrito à mão: ficam para a ajuda (ou para a IA, se houver)
PROPOSAL_KINDS = ("payment", "pending", "scheduled", "receive", "start", "close", "tickets", "cancel_entry", "workplace")  # Rei 3: cadastro pelo Rei
_FALLBACK = "Não entendi. Escreva empresa, valor e data, por exemplo “recebi 180 de uma empresa ontem”. Nada foi gravado."

MONTHS = ("janeiro", "fevereiro", "marco", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro")
MONTH_SHORT = ("jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez")
MONTH_LABELS = ("janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro")
WEEKDAYS = {"segunda": 0, "terca": 1, "quarta": 2, "quinta": 3, "sexta": 4, "sabado": 5, "domingo": 6}
WEEKDAY_SHORT = ("seg", "ter", "qua", "qui", "sex", "sáb", "dom")
CATEGORY_LABELS = {"salary": "salário", "project": "projeto", "freelance": "freelance"}
STATUS_LABELS = {"received": "recebido", "pending": "a receber", "scheduled": "agendado"}
FIELD_LABELS = {"source": "a empresa", "amount": "o valor", "intent": "dizer se já recebeu", "done": "dizer se o trabalho já foi feito",
                "category": "o tipo de renda", "work_date": "o dia do trabalho", "date": "a data", "mode": "dizer como a empresa paga",
                "rate": "o valor combinado", "term": "o prazo de pagamento", "type_conflict": "confirmar o tipo de renda"}
# Texto que a agenda usa quando o local ainda não foi escolhido: não é o nome de uma empresa.
_PLACEHOLDER_PLACES = frozenset(("local a definir",))

# Palavras que aparecem em nomes de empresas, mas não distinguem uma da outra.
_GENERIC = frozenset("bar bares restaurante empresa evento eventos buffet casa agencia shows show de do da dos das e o a os as em no na".split())
# Vocabulário do próprio chat: nunca serve, sozinho, para reconhecer uma empresa.
_COMMON = frozenset("""projeto salario freela freelance frela frila freella freelancer extra trabalho turno pagamento parcela adiantamento pix meta metas mes semana
 hoje ontem amanha anteontem agora dia dias valor total reais real recebi receber recebido lancamento lancamentos ultimo ultima
 cancelar cancela agendar agenda quanto falta ajuda comanda comandas novo nova para pela pelo com que nao sim""".split())
# Começos que mostram que o trecho depois da preposição não é o nome de uma empresa.
_NOT_SOURCE = frozenset("""um uma uns umas outro outra algum alguma la aqui ali gorjeta gorjetas comissao bonus troco dinheiro caixinha
 manha tarde noite madrugada novo nova receber pagar lancar cancelar fazer trabalhar bater chegar ganhar entrada sinal hoje ontem amanha
 mes semana ano meta volta vez que quem onde eles elas ele ela mim voce vc nao sim ok sei pular pula oi ola obrigado obrigada talvez depois
 conta banco pix dinheiro especie cartao maquininha mao bolso carteira total valor agora lista chat app sistema historico
 janeiro fevereiro marco abril maio junho julho agosto setembro outubro novembro dezembro segunda terca quarta quinta sexta sabado domingo
 hm hmm hum ah eh opa bom bem entao tipo acho kk kkk kkkk rs nada ninguem nenhum nenhuma qualquer""".split())
# "na data certa", "com desconto", "sem atraso": o trecho não é nome (conversa-r3-07, conversa-r3-11). Só a expressão, não a palavra:
# "Data Sul", "Data Vale" e "Atraso Zero Bar" continuam nomes, como na 3.15.0 (conferência final, dados-1 e conversa-3).
_DATA_NOT_NAME = re.compile(r"datas?\b(?:\s+(?:certa|certinha|combinada|prevista|marcada|correta|normal|de\s+sempre)\b|(?!\s+(?!d[aeo]s?\b)[a-z]))")
_WITH_NOT_NAME = re.compile(r"(?:descontos?|atrasos?)\b")


def _not_name_start(norm, start):
    """O trecho que começa em ``start`` é "data certa"/"data" sozinha, ou "desconto"/"atraso" logo depois de "com"/"sem"."""
    if _DATA_NOT_NAME.match(norm, start):
        return True
    return bool(_WITH_NOT_NAME.match(norm, start) and re.search(r"\b(?:com|sem)\s+$", norm[:start]))

# Primeira palavra de uma resposta curta que mostra que ela não é o nome de uma empresa ("pode ser", "espera", "fiz um freela").
_NOT_A_NAME = frozenset("""pode podia espera espere calma pera perai tanto errei errado certo claro deixa pois isso esse essa este esta aquele aquela
 mesmo mesma tambem ainda ja agora so apenas mais menos tudo fiz fui trabalhei recebi caiu entrou tenho quero queria vou vai acho preciso
 tava estava to tou estou sou como quanto qual quando porque pq por desculpa desculpe beleza blz valeu vlw faz esqueci lembrei""".split())
# Palavras genéricas que, sozinhas depois de uma preposição, apontam para uma empresa ("do buffet", "do evento").
_GENERIC_NOUNS = frozenset("bar bares restaurante empresa evento eventos buffet casa agencia shows show".split())
_CONNECTORS = frozenset("de do da dos das e o a os as em no na".split())

_NUM = r"(\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d+,\d{1,2}|\d+\.\d{1,2}|\d+)"
# "1,200": vírgula seguida de três algarismos não é valor (1,20 ou 1.200?); o chat pergunta em vez de ler R$ 1,00.
_AMOUNT_RE = re.compile(r"(?<![\w.,/])(r\$\s*)?" + _NUM + r"(?![\d/]|,\d)(?:\s*(mil|k)\b)?(?:\s*(reais|real|contos?|pilas?)\b)?")
# "2 mil e 500", "mil e 200", "mil": um valor só. O complemento depois do "e" tem no máximo três dígitos.
_MIL_RE = re.compile(r"(?<![\w.,/])(r\$\s*)?(?:" + _NUM + r"\s*mil|mil)\b(?!\s+(?:vezes|desculpas|coisas|motivos|pessoas|beijos|anos|dias|convidados)\b)"
                     r"(?:\s+e\s+(\d{1,3})(?![\d.,/]))?(?:\s*(reais|real|contos?|pilas?)\b)?")
# Valor por unidade ("150 cada", "30 por hora", "3 parcelas de 500"): o chat pergunta o total em vez de lançar a unidade.
_UNIT_RE = re.compile(r"\bcada(?: um| uma)?\b|\bpor (?:hora|dia|turno|diaria|noite|evento|parcela|pessoa)\b|\b(?:a|por) hora\b")
# Quantidade por extenso de dois a vinte ("dez turnos de 200"; conversa-r1-07). "um"/"uma" ficam de fora: "uma diária de 200" é o valor.
_COUNT_WORDS = {"dois": 2, "duas": 2, "tres": 3, "quatro": 4, "cinco": 5, "seis": 6, "sete": 7, "oito": 8, "nove": 9, "dez": 10, "onze": 11,
                "doze": 12, "treze": 13, "catorze": 14, "quatorze": 14, "quinze": 15, "dezesseis": 16, "dezessete": 17, "dezoito": 18,
                "dezenove": 19, "vinte": 20}
# Dezenas com a unidade ("vinte e dois", "trinta e cinco"): a quantidade inteira, nunca só a última palavra (conversa-r2-07).
_COUNT_TENS = {"vinte": 20, "trinta": 30, "quarenta": 40, "cinquenta": 50, "sessenta": 60, "setenta": 70, "oitenta": 80, "noventa": 90}
_COUNT_UNITS = {"um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4, "cinco": 5, "seis": 6, "sete": 7, "oito": 8, "nove": 9}
_COUNT_ALT = (r"(?<![\w.,/])\d{1,2}|\b(?:" + "|".join(_COUNT_TENS) + r")(?:\s+e\s+(?:" + "|".join(_COUNT_UNITS) + r"))?\b"
              r"|(?<![a-z] e )\b(?:" + "|".join(_COUNT_WORDS) + r")")
_UNIT_WORDS = r"(?:x|vezes|freelas?|freelances?|trabalhos?|turnos?|plantao|plantoes|diarias?|extras?|parcelas?|dias?|horas?|noites?|eventos?)"
_UNIT_COUNT = re.compile(r"(" + _COUNT_ALT + r")\s*" + _UNIT_WORDS + r"\b")
# Quantidade com o valor de cada um: "3 turnos de 200", "dez turnos a 200", "10x 200", "dez vezes 200" (conversa-r2-07).
_UNIT_OF = re.compile(r"(" + _COUNT_ALT + r")\s*(?:(?:x|vezes)\s*(?:de\s+)?|" + _UNIT_WORDS + r"\s+(?:de|a)\s+)(?:r\$\s*)?\d")


def _count_value(word):
    """Quantidade de "10", "dez", "duas" ou "vinte e dois"."""
    if word.isdigit():
        return int(word)
    parts = word.split()
    if parts[0] in _COUNT_TENS:
        return _COUNT_TENS[parts[0]] + (_COUNT_UNITS[parts[-1]] if len(parts) > 1 else 0)
    return _COUNT_WORDS[word]
_TIME_RE = re.compile(r"\b(\d{1,2})\s*(?:h|hs|hrs?|horas?)\s*(\d{2})?\b|\b(\d{1,2}):(\d{2})\b")
_MONTH_ALT = "|".join(MONTHS)
_MONTH_SHORT_ALT = "|".join(MONTH_SHORT)
_WEEKDAY_ALT = "|".join(WEEKDAYS)
# Data colada a uma palavra de trabalho ("freela de sábado", "que fiz dia 20"): é o dia do trabalho, não o do pagamento.
_WORK_MARK = re.compile(r"\b(?:freelas?|freelances?|trabalhos?|turnos?|extras?|eventos?|diarias?|plantao|servico)\s+(?:(?:que\s+)?(?:eu\s+)?(?:fiz|trabalhei)\s+)?(?:d[aeo]s?|n[ao]s?|em)?\s*(?:o\s+)?(?:dia\s+)?$"
                        r"|\b(?:fiz|trabalhei|trabalhar|trabalho)\s+(?:n[ao]\s+|em\s+)?(?:o\s+)?(?:dia\s+)?$")
_PAY_MARK = re.compile(r"\b(?:pag\w+|cai|caem|cair|vence\w*|previs\w+|recebo|receber|recebimento)\b")
_PAY_PREP = re.compile(r"\b(?:para|pra|ate)\s+(?:[oa]\s+)?(?:dia\s+)?$")
_PREP_RE = re.compile(r"\b(d[aeo]s?|n[ao]s?|com(?:\s+[ao]s?)?|pel[ao]s?|para(?:\s+[ao]s?)?|pr[ao]s?)\s+")
# "pela manhã", "com desconto", "sem atraso", "na data certa" depois do nome encerram o trecho (conversa-r3-11).
_CANDIDATE_STOP = re.compile(r"[,;:!?()\"]|\.(?:\s|$)|\s(?:pel[ao]\s+(?:manha|tarde|noite|madrugada)|(?:com|sem)\s+(?:descontos?|atrasos?)|dia|dias|pag\w*|vao|vai|cai|caiu|que|quando|ainda|ja|agora|total|me|eles|elas|n[ao]s?|para|pra|pro|ate|em|por|e\s+(?:pagam|vao|eles|elas))\b")
_TYPE_PREFIX = re.compile(r"(?:(?:o|a|os|as|meu|minha)\s+)?(?:projeto|salario|adiantamento|freela|freelance|frela|frila|freella|freelancer|extra|trabalho|parcela|turno|pagamento|pix)\b\s*(?:(?:d[aeo]s?|n[ao]s?|com(?:\s+[ao])?)\s+)?")
_GIVE_UP = re.compile(r"\b(?:deixa (?:pra|para) la|deixa quieto|esquece|desisto|nao precisa|cancela isso)\b")
_CANCEL_ALONE = re.compile(r"(?:(?:quero|queria|gostaria de|preciso|pode) )?cancela(?:r)?[.!]*")
_EXAMPLE = re.compile(r"\bpor exemplo\b|\bexemplo:|\b(?:um|de|como|so) exemplo\b|\bposso (?:escrever|mandar|digitar)\b|\"[^\"]*\b(?:recebi|agendar|fiz|trabalhei|caiu)\b[^\"]*\"")
_HYPOTHESIS = re.compile(r"\bsimul\w+|\bsupo(?:nha|ndo)\b|\bimagina\b|\bhipotetic\w+|\bse eu\b(?! nao me engano)(?! (?:bem )?(?:me )?lembro)|^\s*e se\b")
_PACE = re.compile(r"\b(?:quanto|qto)\b.{0,40}\b(?:preciso|tenho que|devo)\b.{0,80}\bpor dia\b")
# Ajuda é um pedido sobre o próprio chat: "ajuda", "me ajuda", "como eu lanço". "ajuda de custo" e "me ajuda a planejar" não são.
_HELP = re.compile(r"^como (?:eu )?(?:faco|lanco|registro|cancelo|agendo|uso)\b|\bo que (?:vc|voce) (?:sabe|faz|pode)\b|\bcomo (?:isso |voce |vc )?funciona\b"
                   r"|^(?:(?:me|preciso de|quero|pode me|uma) )?(?:ajuda|ajudar|help|socorro|comandos)(?: ai| aqui| por favor| pf)?[ ?!.]*$")
_QUESTION_START = re.compile(r"^(?:quanto|qto|qual|quais|quem|quando|onde|cade|o que|oq|como|sera|por que|pq)\b")
# Verbos claros abrem um lançamento sozinhos; os do dia a dia ("caiu", "fiz", "marca") só com valor, empresa ou tipo de renda.
# "trabalho no/na" só agenda quando "trabalho" é verbo (começo da frase ou depois de uma data), nunca em "pelo trabalho no".
_SCHEDULE_VERB = re.compile(r"\b(?:agendar|agende)\b|\bvou trabalhar\b|\b(?:tenho|tem|peguei|pintou|apareceu) (?:um |uma |mais um |mais uma )?(?:freela|freelance|extra|trabalho|evento|turno)\b"
                            r"|(?:^|[,;]\s*|\b(?:amanha|hoje|hj|eu|feira|segunda|terca|quarta|quinta|sexta|sabado|domingo|vem|\d)\s+)trabalho (?:n[ao]s?|em)\b")
_SCHEDULE_WEAK = re.compile(r"\b(?:agenda|marca|marcar|programa|programar)\b|\bvou fazer\b|\b(?:cai|caem)\b|\b(?:vai|vao) cair\b")
_PENDING_VERB = re.compile(r"\btrabalhei\b|\bme devem?\b|\b(?:pra|para|a) receber\b|\bvou receber\b")
_PENDING_WEAK = re.compile(r"\bfiz\b")
_PAYS_LATER = re.compile(r"\b(?:vao|vai) (?:me )?pagar\b|\bpagam\b")
_RECEIVED_VERB = re.compile(r"\b(?:recebi|recebido|acabei de receber|me pagou|me pagaram|pix de|depositaram|transferiram)\b")
_RECEIVED_WEAK = re.compile(r"\b(?:caiu|entrou|ganhei|pagaram|pagou|depositou|transferiu)\b|\bfez (?:o|um) pix\b")
# "ainda não recebi", "nem me pagaram": o verbo negado não conta como recebimento.
_NEGATED_RECEIPT = re.compile(r"\b(?:nao|nem|nunca)\s+(?:me\s+)?(?:recebi|pagaram|pagou|caiu|entrou|depositaram|transferiram)\b")
# Verbos em que a data dita é a do pagamento ("vou receber amanhã", "cai dia 05").
_PAY_DEFAULT = re.compile(r"\bvou receber\b|\b(?:cai|caem)\b|\b(?:vai|vao) cair\b")
# Fatos que não aconteceram: nunca viram lançamento.
# A negação precisa estar colada ao fato ("não foi pago", "não vou trabalhar"): "não foi fácil" e "nunca atrasam" são só comentário.
_UNREAL = re.compile(r"\bquase\b|\bsonhei\b|\b(?:deveria|devia|deveriam|deviam|queria|gostaria de|era pra|era para|podia|poderia)\s+(?:ter|terem|me)\b"
                     r"|\bnao\s+(?:foi|foram)\s+(?:pag|depositad|transferid|recebid|quitad|feit)\w*|\bnao\s+(?:veio|vieram|chegou|chegaram)\b"
                     r"|\bnao\s+(?:vou|vai|vamos|vao)\s+(?:(?:mais|me|nem)\s+)*(?:trabalhar|receber|pagar|rolar|ter|fazer|acontecer|cair|entrar|depositar|transferir)\b"
                     r"|\bnunca\s+(?:(?:mais|me)\s+)*(?:fui|fiz|trabalhei|vou|vai|vao|pagam|paga)\b|\bnem\s+(?:recebi|me|fui|fiz|trabalhei|caiu|entrou)\b")
# Pedido de confirmação no fim da frase ("..., pode lançar?"): não transforma o lançamento em pergunta.
_PLEASE_LAUNCH = re.compile(r"[,;.]?\s*(?:(?:pode|podes|consegue|da pra|da para|tem como)\s+)?(?:lancar|lanca|registrar|registra|anotar|anota|agendar|marcar)(?:\s+(?:isso|ai|pra mim|para mim|por favor))*\s*\?+\s*$")
# Rei 3 (A1): "incluir", "inclui" e "lancei" são as palavras do dono para lançar; valem como "lança".
_IMPERATIVE_LAUNCH = re.compile(r"\b(?:lanca|lancar|lance|lancei|registra|registrar|registre|anota|anotar|anote|bota|coloca|adiciona|inclui|incluir|inclua)\b")
_WORK_DONE = re.compile(r"\b(?:fiz|trabalhei|freela|freelance|extra|turno|diarias?)\b")
_CLOSED_DEAL = re.compile(r"\bfechei (?:um|uma|o|a) (?:projeto|contrato|trabalho|freela|freelance)\b")
_WANTS_TO_LAUNCH = re.compile(r"\b(?:lancar|registrar|anotar)\b.*\b(?:trabalho|lancamento|valor|recebimento|freela|freelance)\b")
_GREETING = re.compile(r"^(?:oi+|ola|opa|bom dia|boa tarde|boa noite|e ai|blz|beleza|tudo bem|tudo bom)\b")
_THANKS = re.compile(r"\b(?:obrigad\w+|valeu|vlw|brigad\w+)\b")
_CANCEL_VERB = re.compile(r"\b(?:cancel\w+|desfaz\w*|desfac\w+|apag\w+|remov\w+|exclu\w+|delet\w+|estorn\w+)\b")
_CANCEL_OBJECT = re.compile(r"\b(?:lancamentos?|lancad[ao]|lancei|lancar|acao|registro|recebimentos?|pagamento|trabalho|freela|freelance|(?:ante)?(?:pen)?ultim[oa]s?|primeir[oa]"
                            r"|agendamentos?|agendad[oa]s?|programad[oa]s?|pendentes?|a receber)\b")
_CANCEL_REPORTED = re.compile(r"\b(?:cancelou|cancelaram|cancelad[oa]s?|desmarcou|desmarcaram|desmarcad[oa]s?)\b")
_CANCEL_ASKED = re.compile(r"\b(?:seja|ser|sejam)\s+cancelad[oa]s?\b|\b(?:cancela|cancelar|cancele|cancelo|desfaz|desfazer|desfaca|apaga|apagar|apague|remove|remover|remova|exclui|excluir|exclua|deleta|deletar|delete|estorna|estornar|estorne)\b")
_INCENTIVE = re.compile(r"\bdesanimad\w*|\bmotiva\w*|\bforca\b|\banimo\b|\bcansad\w*|\bta dificil\b|\bvale a pena\b|\bcomo (?:to|tou|estou) indo\b|\b(?:sera (?:que|q)|vou) consig\w+")
_CATEGORY_WORDS = (("salary", re.compile(r"\b(?:salario|holerite|decimo terceiro)\b")), ("project", re.compile(r"\bprojetos?\b")),
                   ("freelance", re.compile(r"\b(?:freelas?|freelances?|frelas?|frilas?|freellas?|freelancers?|(?<!hora )(?<!horas )extras?|diarias?|bico)\b")))
# Pistas fracas: nunca decidem o tipo sozinhas; só entram como sugestão na pergunta.
_WEAK_CATEGORY = (("salary", re.compile(r"\badiantamento\b|\bhoras? extras?\b")), ("project", re.compile(r"\bparcelas?\b")))


# ---------------------------------------------------------------- texto e formato

def _norm(text):
    """Minúsculas e sem acento, um caractere por caractere: os índices valem para o texto original."""
    out = []
    for ch in text:
        if ch in "“”„‟«»":
            out.append('"')
        elif ch in "‘’`´":
            out.append("'")
        elif ch == "…" or ch.isspace():
            out.append(" ")
        else:
            base = next((c for c in unicodedata.normalize("NFKD", ch.lower()) if not unicodedata.combining(c)), " ")
            out.append(base if len(base) == 1 else " ")
    return "".join(out)


def _key(name):
    """Chave de comparação de uma origem: normalizada e com espaços simples."""
    return " ".join(_norm(str(name or "")).split())


def _tokens(text):
    return re.findall(r"[a-z0-9+]+", text)


def _brl(cents):
    return "R$ " + f"{cents / 100:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


def _money_str(cents):
    """Centavos no formato aceito pelo servidor: 125050 -> "1250.50"."""
    return f"{cents // 100}.{cents % 100:02d}"


def _dm(iso):
    return f"{iso[8:10]}/{iso[5:7]}" if iso else "sem data"


def _dmy(iso):
    return f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}"


def _day(iso, ref):
    """Data de um lançamento em montagem: com o ano sempre que ele não for o ano de hoje."""
    return _dmy(iso) if iso and iso[:4] != str(ref)[:4] else _dm(iso)


def _plural(count, one, many):
    return f"{count} {one if count == 1 else many}"


def _fit(lines, limit=REPLY_LIMIT):
    """Junta as linhas sem passar do limite; o que não couber vira "+N outros"."""
    lines = [line for line in lines if line]
    text = "\n".join(lines)
    dropped = 0
    while len(text) > limit and len(lines) > 1:
        lines = lines[:-1]
        dropped += 1
        text = "\n".join(lines + [f"+{dropped} outros"])
    return _clip(text, limit)


def _clip(text, limit=REPLY_LIMIT):
    text = str(text).strip()
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def _result(reply, proposal=None, draft=None, understood=True, intent="unknown", options=None, close=False, discard=None):
    """``options`` são os botões de resposta rápida ({"label", "value"}); ``close`` pede para o painel do chat fechar.

    ``discard`` é o id de um cartão do passo a passo, ainda não confirmado, que a pessoa pediu por escrito para descartar.
    """
    return {"reply": reply, "proposal": proposal, "draft": draft, "understood": understood, "intent": intent,
            "options": [dict(option) for option in options or []], "close": bool(close), "discard": discard}


def _option(label, value=None):
    """Botão de resposta rápida: o valor é enviado como se a pessoa tivesse digitado."""
    return {"label": _clip(label, 60), "value": str(label if value is None else value)[:200]}


def _options(*labels):
    return [_option(label) for label in labels]


def _blank(text, spans, fill=" "):
    """Troca os trechos por espaços (ou outro caractere), sem mudar o tamanho do texto."""
    chars = list(text)
    for start, end in spans:
        chars[start:end] = fill * (end - start)
    return "".join(chars)


# ---------------------------------------------------------------- datas

def _safe_date(year, month, day):
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _lean(candidates, ref, direction, window):
    """Escolhe entre datas possíveis sem dar saltos grandes.

    "past" prefere a mais recente até hoje e "future" a próxima a partir de hoje, mas a data do outro lado vence
    quando está mais perto de hoje e dentro da janela: em 23/12, "30/12" é daqui a uma semana, não do ano passado.
    """
    candidates = sorted(c for c in candidates if c)
    before, after = [c for c in candidates if c <= ref], [c for c in candidates if c >= ref]
    past, future = (before[-1] if before else None), (after[0] if after else None)
    if direction == "past":
        near = future and (future - ref).days <= window and (past is None or (future - ref).days < (ref - past).days)
        return future if near or past is None else past
    if direction == "future":
        near = past and (ref - past).days <= window and (future is None or (ref - past).days < (future - ref).days)
        return past if near or future is None else future
    return min(candidates, key=lambda c: (abs((c - ref).days), c > ref)) if candidates else None


def _scan_dates(norm, context=None):
    """Localiza horários e datas escritas. Devolve (datas, trechos de horário), em ordem de leitura.

    ``context`` é o mesmo texto com os nomes de empresas trocados por "#": serve para saber a que palavra a data está colada.
    """
    context = context or norm
    times = [m.span() for m in _TIME_RE.finditer(norm)]
    work = _blank(norm, times)
    found = []

    def take(pattern, build):
        nonlocal work
        for m in re.finditer(pattern, work):
            token = build(m)
            if token:
                start, end = m.span("d") if "d" in m.groupdict() else m.span()
                found.append({**token, "start": start, "end": end, "text": " ".join(norm[start:end].split())})
        work = _blank(work, [(t["start"], t["end"]) for t in found])

    def year_of(raw):
        return (int(raw) + (2000 if len(raw) == 2 else 0)) if raw else None

    def dotted(m):
        day, month = int(m["dd"]), int(m["mm"])
        return {"type": "dm", "day": day, "month": month, "year": year_of(m["yy"])} if 1 <= day <= 31 and 1 <= month <= 12 else None

    take(r"\b(?:semana que vem|proxima semana|semana seguinte|mes que vem|proximo mes|fi(?:m|nal) d[eo] mes|fim de semana)\b", lambda m: {"type": "vague"})
    take(r"\b(?:semana passada|mes passado|ano passado|(?:comeco|inicio|meio) d[eo] mes|outro dia|esses dias|dias atras)\b", lambda m: {"type": "vague"})
    take(r"\b(?:pag\w+|recebo)\s+(?:no dia|no mesmo dia|na hora|no ato)\b(?!\s*\d)", lambda m: {"type": "sameday"})
    take(r"(?<![\d/])(\d{1,2})/(\d{1,2})(?:/(\d{4}|\d{2}))?(?![\d/])",
         lambda m: {"type": "dm", "day": int(m[1]), "month": int(m[2]), "year": year_of(m[3])})
    # "20.12" e "20-12" só são data depois de "em", "dia", "até", "para"; sozinhos, "20.12" é um valor com centavos.
    take(r"\b(?:em|dia|no dia|ate|para|pra)\s+(?P<d>(?P<dd>\d{1,2})[.-](?P<mm>\d{1,2})(?:[.-](?P<yy>\d{4}|\d{2}))?)(?![\d.,/-])", dotted)
    take(r"(?<![\w.,/-])(?P<d>(?P<dd>\d{1,2})[.-](?P<mm>\d{1,2})[.-](?P<yy>\d{4}))(?![\d.,/-])", dotted)
    take(r"\b(\d{1,2})\s+de\s+(" + _MONTH_ALT + r")\b(?:\s+de\s+(\d{4}))?",
         lambda m: {"type": "dm", "day": int(m[1]), "month": MONTHS.index(m[2]) + 1, "year": int(m[3]) if m[3] else None})
    take(r"(?<![\w.,/])(\d{1,2})\s*(?:de\s+|/)?(" + _MONTH_SHORT_ALT + r")\b(?:\s+(?:de\s+)?(\d{4}))?",
         lambda m: {"type": "dm", "day": int(m[1]), "month": MONTH_SHORT.index(m[2]) + 1, "year": int(m[3]) if m[3] else None})
    take(r"\bdias?\s+(\d{1,2})(?!\d)(?:\s+e\s+(\d{1,2})(?!\d)(?!\s*(?:reais|real|mil|contos)\b)(?!,\d))?",
         lambda m: {"type": "day", "day": int(m[2] or m[1]), "multi": bool(m[2])})
    take(r"\b(?:em|no mes de)\s+(?P<d>" + _MONTH_ALT + r")\b", lambda m: {"type": "vague"})
    take(r"\bdaqui\s+(?:a\s+)?(\d{1,3})(?:\s+dias?)?\b(?!\s+(?:semanas?|mes|meses|anos?|horas?|minutos?)\b)|\bem\s+(\d{1,3})\s+dias\b", lambda m: {"type": "rel", "delta": int(m[1] or m[2])})
    take(r"\bdepois de amanha\b", lambda m: {"type": "rel", "delta": 2})
    take(r"\b(?:antes de ontem|anteontem)\b", lambda m: {"type": "rel", "delta": -2})
    take(r"\b(?:amanha|amn)\b", lambda m: {"type": "rel", "delta": 1})
    take(r"\bontem\b", lambda m: {"type": "rel", "delta": -1})
    take(r"\b(?:hoje|hj)\b", lambda m: {"type": "rel", "delta": 0})
    take(r"\b(proxim[ao]\s+)?(" + _WEEKDAY_ALT + r")(?:[- ]feira)?\b(\s+que vem|\s+passad[ao]|\s+proxim[ao])?(?!\s+(?:parcela|vez|parte|metade|via|quinzena|semana))",
         lambda m: {"type": "weekday", "weekday": WEEKDAYS[m[2]], "force": "future" if m[1] or (m[3] and "passad" not in m[3]) else "past" if m[3] else None})
    found.sort(key=lambda t: t["start"])
    _mark_dates(found, context)
    return found, times


def _mark_dates(tokens, context):
    """Diz a que cada data está colada, olhando o texto antes dela (com os nomes de empresas trocados por "#")."""
    previous = 0
    for token in tokens:
        window = context[max(previous, token["start"] - 25):token["start"]]
        # mark: "pay" (verbo de pagamento perto), "prep" ("para/até <data>"), "work" (colada a uma palavra de trabalho) ou None.
        token["mark"] = "pay" if _PAY_MARK.search(window) else "prep" if _PAY_PREP.search(window) else "work" if _WORK_MARK.search(context[:token["start"]][-45:]) else None
        token["role"] = "pay" if token["mark"] in ("pay", "prep") else "work"
        previous = token["end"]


def _resolve(token, ref, direction):
    """Transforma a data escrita em um dia do calendário, conforme a direção pedida. None = data impossível."""
    kind = token["type"]
    if kind == "rel":
        return ref + timedelta(days=token["delta"])
    if kind == "weekday":
        direction = token.get("force") or direction
        if direction == "future":
            return ref + timedelta(days=(token["weekday"] - ref.weekday() - 1) % 7 + 1)
        return ref - timedelta(days=(ref.weekday() - token["weekday"] - 1) % 7 + 1)
    if kind == "dm":
        if token["year"]:
            return _safe_date(token["year"], token["month"], token["day"]) if 1 <= token["month"] <= 12 else None
        if not 1 <= token["month"] <= 12:
            return None
        # Sem ano: nunca pula um ano inteiro quando a mesma data está a poucas semanas de hoje.
        return _lean([_safe_date(ref.year + step, token["month"], token["day"]) for step in (-1, 0, 1)], ref, direction, 60)
    if kind == "day":
        months = [(ref.year + (ref.month - 1 + step) // 12, (ref.month - 1 + step) % 12 + 1) for step in range(-12, 13)]
        candidates = [_safe_date(year, month, token["day"]) for year, month in months]
        if direction == "future":
            return _lean(candidates, ref, "future", 0)
        if direction != "past":
            return _lean(candidates, ref, "any", 0)
        # "dia 25" dito no dia 23 é o dia 25 deste mês (ainda não chegou), não o do mês passado.
        before, current = [c for c in candidates if c and c <= ref], _safe_date(ref.year, ref.month, token["day"])
        past = before[-1] if before else None
        if current and current > ref and (past is None or (current - ref).days <= (ref - past).days):
            return current
        return past
    return None


def _date_options(token, ref):
    """Todos os dias que uma data escrita pode significar (usado para filtrar, não para lançar)."""
    options = {_resolve(token, ref, direction) for direction in ("past", "future")}
    return {d.isoformat() for d in options if d}


# ---------------------------------------------------------------- valores

def _parse_number(raw, thousand=False):
    """Número brasileiro em centavos, ou None se não for um valor válido."""
    if "," in raw:
        raw = raw.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(?:\.\d{3})+", raw):
        raw = raw.replace(".", "")
    try:
        value = Decimal(raw) * (1000 if thousand else 1)
    except InvalidOperation:
        return None
    cents = value * 100
    if value <= 0 or value > 10000000 or cents != cents.to_integral_value():
        return None
    return int(cents)


def _mask_non_money(norm, date_spans):
    """Trechos com números que não são dinheiro: horários, datas, 13º, quantidades e números de comanda."""
    spans = list(date_spans)
    work = _blank(norm, spans)
    thirteenth = [m.span() for m in re.finditer(r"\b(?:o|meu|do)\s+13[ºo°]?(?!\d)(?![.,]\d)(?!\s*(?:reais|real|mil)\b)|\b13[ºo°]\s|\b13[ºo°]?\s+salario", work)]
    work = _blank(work, thirteenth)
    # A quantidade vale com algarismos e por extenso ("de dois freelas", "de tres turnos"): nunca vira valor nem nome (conversa-r2-09).
    patterns = (r"(?:" + _COUNT_ALT + r")\s*(?:x|vezes|freelas?|freelances?|trabalhos?|turnos?|plantao|plantoes|diarias?|extras?|parcelas?|dias?|semanas?|meses|horas?|lancamentos?|comandas?)\b",
                r"(?<![\w.,/])\d+\s*(?:mesas?|pessoas?|clientes?|convidados?|mensagens?)\b",
                r"\b(?:os\s+|as\s+)?\d+\s+ultim[oa]s\b|\bultim[oa]s\s+\d+\b", r"\b\d{1,2}[oa°]\b", r"\bcomandas?\s+(?:n\S*\s*)?\d+")
    quantities = [m.span() for pattern in patterns for m in re.finditer(pattern, work)]
    return spans + thirteenth + quantities, bool(thirteenth)


_MONEY_EDGES = re.compile(r"^r\$\s*|\s*\b(?:reais|real|contos?|pilas?)$")
# "250 e 50 centavos", "2 mil e 30 centavos", "2k e 30 centavos", "200,00 e 30 centavos", "200 reais 30 centavos" (sem o "e" só
# depois de "reais"): grupos 2 = número, 3 = milhar, 4 = "reais", 5 = separador, 6 = centavos.
_DIGIT_CENTS = re.compile(r"(?<![\w.,/])(r\$\s*)?(\d{1,3}(?:\.\d{3})+|\d+)(?:,00)?(?![\d.,/])(\s*(?:mil|k)\b)?(\s*(?:reais|real)\b)?"
                          r"(\s+e\s+|\s*,\s*(?:e\s+)?|\s+)(\d{1,2}|[a-z]+(?: e [a-z]+)?)\s+centavos?\b")
_REAIS_AND = re.compile(r"\b(?:reais|real|contos?|pilas?) e ")
# "2 mil e um": o "um" só é a unidade do milhar no fim, antes de pontuação, de palavra de dinheiro ou de empresa e data. "3 mil e um
# pouco", "2 mil e um vale" ficam sem marca e o Rei pergunta (antes somavam R$ 1,00 inventado).
_THOUSAND_AND_ONE = re.compile(r"(?:um|uma)(?:\s*(?:reais|real|contos?|pilas?)\b|(?=\s*(?:$|[.,;!?)]|(?:de|da|do|dos|das|hoje|ontem|dia)\b)))")
_DIGIT_THOUSAND_AND = re.compile(r"(?<![\w.,/])(r\$\s*)?" + _NUM + r"\s*mil\s+e\s+")


def _spoken(work, slot=False):
    """Valores por extenso (Rei 2, ``rei_language.find_extenso``): ([(centavos, início, fim, marcado)], trechos sem marca).

    Com palavra de dinheiro ("duzentos reais", "r$ cem") ou com a pergunta do valor aberta (``slot``), o valor entra como os
    escritos com algarismos. Sem isso, ele não vira lançamento: fica só como sugestão de botão na pergunta do valor.
    "mil" sozinho continua com ``_MIL_RE``, como antes. "2 mil e quinhentos" junta o milhar com algarismo ao complemento
    por extenso, como "2 mil e 500"; "mil e duzentos" nunca é lido como mil (defeito corrigido na Rei 2)."""
    values, hints = [], []
    for m in _DIGIT_THOUSAND_AND.finditer(work):
        tail = work[m.end():]
        rest = rei_language.find_extenso(tail)
        base = _parse_number(m[2], thousand=True)
        if base is None:
            continue
        if rest and rest[0][1] == 0 and 0 < rest[0][0] < 100000:
            # O complemento pode trazer centavos: "2 mil e duzentos reais e cinquenta centavos" = R$ 2.200,50.
            values.append((base + rest[0][0], m.start(), m.end() + rest[0][2], True))
        elif (one := _THOUSAND_AND_ONE.match(tail)):
            values.append((base + 100, m.start(), m.end() + one.end(), True))  # "2 mil e um": o "um" é a unidade do milhar
        elif tail.split()[:1] and tail.split()[0] in rei_language.NUMBER_WORDS:
            # Complemento por extenso que não deu para ler: sem marca, para o chat perguntar em vez de lançar só o milhar.
            word = re.match(r"\S+", tail)
            hints.append((base, m.start(), m.end() + word.end(), False))
    work = _blank(work, [(v[1], v[2]) for v in values + hints])
    for cents, start, end, marked in rei_language.find_extenso(work):
        if _MONEY_EDGES.sub("", work[start:end]).strip() == "mil" and (marked or not _REAIS_AND.search(work[start:end] + work[end:end + 3])):
            continue  # "mil" sozinho é do _MIL_RE; "mil reais e duzentos" é ambíguo e fica sem marca, como "cem reais e vinte"
        if marked or slot:
            values.append((cents, start, end, True))
        else:
            hints.append((cents, start, end, False))
    return values, hints


def _digit_cents(work):
    """"250 reais e cinquenta centavos", "R$ 250 e 50 centavos": os centavos entram no valor escrito com algarismos (antes o
    valor saía sem eles). [(centavos, início, fim, True)]."""
    found = []
    for m in _DIGIT_CENTS.finditer(work):
        if not m[4] and not re.fullmatch(r"\s+e\s+", m[5]):
            continue  # sem "reais", só o "e" separa: "200 30 centavos" continua com a pergunta do valor
        base = _parse_number(m[2], thousand=bool(m[3]))
        cents = int(m[6]) if m[6].isdigit() else rei_language.parse_extenso(m[6] + " centavos")
        if base is not None and cents and 0 < cents <= 99:
            found.append((base + cents, m.start(), m.end(), True))
    return found


_ONLY_CENTS = re.compile(r"(?<![\w.,/])(?:r\$\s*)?(\d+)\s*centavos?\b")


def _only_cents(work):
    """"30 centavos", "R$ 30 centavos": o número é de centavos (R$ 0,30), não de reais. Antes, "recebi 30 centavos" virava cartão
    de R$ 30,00. De 1 a 99: valor com marca. Fora disso ("150 centavos", "0 centavos"), o trecho só sai da leitura e o Rei
    pergunta o valor, em vez de adivinhar. Com outro número no texto ("200 da Clínica Lua e 30 centavos de gorjeta"), os centavos
    ficam sem marca e o Rei pergunta. ([(centavos, início, fim, marcado)], [(início, fim)] a mascarar)."""
    found, skipped = [], []
    for m in _ONLY_CENTS.finditer(work):
        cents = int(m[1])
        if 1 <= cents <= 99:
            found.append((cents, m.start(), m.end(), True))
        else:
            skipped.append(m.span())
    if found and re.search(r"\d", _blank(work, [(a[1], a[2]) for a in found] + skipped)):
        found = [(c, a, b, False) for c, a, b, _ in found]
    return found, skipped


def _amounts(norm, spans, slot=False, hints=None):
    """Valores em reais encontrados fora dos trechos mascarados: [(centavos, início, fim, marcado)].

    ``hints``, quando é uma lista, recebe os valores por extenso sem palavra de dinheiro (ver ``_spoken``)."""
    work = _blank(norm, spans)
    joined = _digit_cents(work)
    work = _blank(work, [(a[1], a[2]) for a in joined])
    found, unmarked = _spoken(work, slot)
    found = joined + found
    if isinstance(hints, list):
        hints.extend(unmarked)
    work = _blank(work, [(a[1], a[2]) for a in found + unmarked])
    # Depois do extenso, que já leva "duzentos reais e 30 centavos" inteiro; antes do _AMOUNT_RE, que leria "30" como reais.
    cents_only, skipped = _only_cents(work)
    work = _blank(work, [(a[1], a[2]) for a in cents_only] + skipped)
    if unmarked:
        # Número por extenso sem marca no texto ("duzentos da Clínica Lua e 30 centavos"): os centavos também viram só sugestão e o
        # Rei pergunta o valor, em vez de um cartão só com os centavos.
        if isinstance(hints, list):
            hints.extend((c, a, b, False) for c, a, b, _ in cents_only)
        cents_only = []
    found += cents_only
    for m in _MIL_RE.finditer(work):
        base = _parse_number(m[2], thousand=True) if m[2] else 100000
        if base is None:
            continue
        extra = int(m[3]) * 100 if m[3] else 0
        if m[3] and re.match(r"\s+de\s+[a-z]", work[m.end():]):
            # "2 mil e 500 de gorjeta": o complemento pode ser outro valor. Os dois ficam sem marca e o chat pergunta.
            found += [(base, m.start(), m.start(3), False), (extra, m.start(3), m.end(), False)]
        else:
            found.append((base + extra, m.start(), m.end(), True))
    work = _blank(work, [(a[1], a[2]) for a in found])
    for m in _AMOUNT_RE.finditer(work):
        unit = m[3] or m[4]
        if not unit and re.match(r"[a-z%]", work[m.end():m.end() + 1] or " "):
            continue
        cents = _parse_number(m[2], thousand=bool(m[3]))
        if cents is None:
            continue
        decimal = "," in m[2] or bool(re.fullmatch(r"\d+\.\d{1,2}", m[2]))
        total = bool(re.search(r"\btotal(?:\s+(?:de|deu|foi))?:?\s*$", work[:m.start()]))
        found.append((cents, m.start(), m.end(), bool(m[1] or unit or decimal or total)))
    return sorted(found, key=lambda a: a[1])


def _unit_hint(blank, amounts, dates):
    """Valor por unidade ("150 cada", "3 parcelas de 500", "30 por hora"): (centavos, quantidade ou None). None se não for o caso."""
    of, each = _UNIT_OF.search(blank), _UNIT_RE.search(blank)
    if not (of or each) or re.search(r"\btotal\b|\bao todo\b|\bno total\b|\btudo\b", blank):
        return None
    value, _ = _choose_amount(amounts) if amounts else (None, [])
    if not value:
        return None
    count = _count_value(of[1]) if of else None
    if count is None:
        counted = _UNIT_COUNT.search(blank)
        days = sum(2 if t.get("multi") else 1 for t in dates if t.get("role") == "work" and t["type"] not in ("vague", "sameday"))
        count = _count_value(counted[1]) if counted else days if days >= 2 else None
    return [value, count if count and count >= 2 else None]


def _choose_amount(amounts):
    """Um valor claro, ou None com as opções quando há dúvida."""
    if len(amounts) == 1:
        return amounts[0][0], []
    marked = [a for a in amounts if a[3]]
    if len(marked) == 1:
        return marked[0][0], []
    return None, [a[0] for a in amounts]


# ---------------------------------------------------------------- origens

def _sources(state):
    """Empresas que a pessoa já usou: cadastro de locais, lançamentos e agenda. Nenhum nome é fixo no código."""
    entries = {}

    def add(name, **extra):
        key = _key(name)
        if not key:
            return None
        entry = entries.setdefault(key, {"key": key, "name": str(name).strip(), "category": None, "has_rows": False, "workplace_id": None,
                                         "cancelled_category": None, "place_category": None, "place_mode": None, "place_amount": None, "place_commission": None,
                                         "salary_saved": False})
        for field, value in extra.items():
            if value and not entry[field]:
                entry[field] = value
        return entry

    for place in state.get("workplaces") or []:
        # Cadastro de cliente: tipo (freelance ou projeto) e forma de pagamento. Retrato antigo, sem tipo, é freelance.
        add(place.get("name"), workplace_id=place.get("id"), place_category=place.get("category") or "freelance", place_mode=place.get("mode"),
            place_amount=place.get("amount_cents"), place_commission=place.get("commission_divisor"))
    for row in state.get("ledger") or []:
        entry = add(row.get("source"))
        if entry and row.get("status") != "cancelled":
            entry["has_rows"] = True
            if not entry["category"]:
                entry["category"] = row.get("income_category")
        elif entry and not entry["cancelled_category"]:
            entry["cancelled_category"] = row.get("income_category")  # só serve de pista na pergunta do tipo de renda
    for job in state.get("schedule") or []:
        if _key(job.get("place")) not in _PLACEHOLDER_PLACES:
            add(job.get("place"))
    for salary in state.get("salary_sources") or []:
        # Rei 3 (D3): salário guardado pelo Rei é um nome conhecido, de tipo salário (um tipo por nome), mesmo sem lançamento.
        entry = add(salary.get("name"), salary_saved=True) if isinstance(salary, dict) else None
        if entry and not entry["category"]:
            entry["category"] = "salary"
    index = sorted(entries.values(), key=lambda e: (-len(e["key"]), e["key"]))
    for entry in index:
        entry["tokens"] = set(_tokens(entry["key"]))
        entry["distinct"] = {t for t in entry["tokens"] if t not in _GENERIC and t not in _COMMON and any(c.isalpha() for c in t)
                             and (len(t) >= 4 or not t.isalpha())}
        entry["pattern"] = re.compile(r"(?<![a-z0-9])" + r"\s+".join(re.escape(part) for part in entry["key"].split()) + r"(?![a-z0-9+])")
    return index


def _known_spans(norm, index):
    """Trechos do texto que são o nome completo de uma origem conhecida, do mais longo para o mais curto."""
    spans, work = [], norm
    for entry in index:
        for m in entry["pattern"].finditer(work):
            spans.append((m.start(), m.end(), entry))
        work = _blank(work, [(s, e) for s, e, _ in spans])
    return sorted(spans, key=lambda s: s[0])


def _token_matches(norm, index):
    """Origens reconhecidas por uma palavra distintiva do nome (ex.: "exemplo" para "Bar Exemplo")."""
    present = set(_tokens(norm))
    hits = [(len(entry["distinct"] & present), entry) for entry in index if entry["distinct"] & present]
    best = max((count for count, _ in hits), default=0)
    return [entry for count, entry in hits if count == best]


def _display(original, start, end):
    """Nome de uma origem nova, recortado do texto original."""
    name = " ".join(original[start:end].split()).strip(" .-")
    if name == name.lower():
        name = " ".join(w if w in ("de", "da", "do", "dos", "das", "e") else w[:1].upper() + w[1:] for w in name.split())
    return name[:100]


def _clean_candidate(norm, start, end):
    """Tira artigo e palavra de tipo ("o projeto da ...") do começo do trecho. Devolve (início, fim) ou None."""
    while start < end and norm[start] == " ":
        start += 1
    while end > start and norm[end - 1] in " .-":
        end -= 1
    for pattern in (_TYPE_PREFIX, re.compile(r"(?:o|a|os|as)\s+")):
        m = pattern.match(norm, start, end)
        if m:
            start = m.end()
    words = norm[start:end].split()
    if not words or words[0] in _NOT_SOURCE or _not_name_start(norm, start) or len(words) > 6 or end - start > 60 or not any(c.isalpha() for c in norm[start:end]):
        return None
    return start, end


def _new_source_candidates(norm, stops):
    """Trechos depois de preposição que podem ser o nome de uma empresa ainda não usada."""
    found = []
    subject = re.match(r"\s*(?:o|a)\s+(.+?)\s+(?:me\s+)?(?:pagou|pagaram|deve|devem|depositou|transferiu)\b", norm)
    if subject and _clean_candidate(norm, subject.start(1), subject.end(1)):
        found.append(("subject",) + _clean_candidate(norm, subject.start(1), subject.end(1)))
    covered = 0
    for m in _PREP_RE.finditer(norm):
        if m.start() < covered:
            continue
        end = len(norm)
        stop = _CANDIDATE_STOP.search(norm, m.end())
        if stop:
            end = stop.start()
        end = min([end] + [s for s, _ in stops if s >= m.end()])
        cleaned = _clean_candidate(norm, m.end(), end)
        if cleaned:
            found.append(("from" if m[1][0] == "d" or m[1].startswith("pel") else "place",) + cleaned)
            covered = cleaned[1]
    return found


def _name_number(norm, end, stops, amounts):
    """Número que faz parte do nome de uma empresa nova ("Studio 54"): só quando a mensagem tem outro valor e o número fecha o nome."""
    m = re.match(r"\s(\d{1,4})(?![\d.,/])", norm[end:])
    if not m:
        return None
    span = (end + m.start(1), end + m.end(1))
    bare = [a for a in amounts if (a[1], a[2]) == span and not a[3]]
    if not bare or len(amounts) < 2:
        return None
    rest = norm[span[1]:]
    after = span[1] + len(rest) - len(rest.lstrip())
    closes = not rest.strip() or bool(re.match(r"\s*[,;.!?]", rest)) or any(start == after for start, stop in stops if (start, stop) not in [(a[1], a[2]) for a in amounts])
    return span if closes else None


def _find_source(norm, original, index, stops, prefer="from", whole=False, amounts=()):
    """Origem citada no texto: {"name", "known"} ou {"ambiguous": [...]}; None se não houver."""
    full = _known_spans(norm, index)
    if full:
        return {"name": full[0][2]["name"], "known": True}
    by_token = _token_matches(norm, index)
    candidates = _new_source_candidates(norm, stops)
    chosen = next((c for c in candidates if c[0] == "subject"), None) or next((c for c in candidates if c[0] == prefer), None) or (candidates[0] if candidates else None)
    if whole and not chosen:
        # Resposta curta à pergunta "De qual empresa?": o começo do texto, até uma data ou pontuação, é o nome.
        lead = re.match(r"\s*(?:(?:acho que\s+)?(?:e|eh|foi|era)\s+)?", norm).end()
        stop = _CANDIDATE_STOP.search(norm, lead)
        cleaned = _clean_candidate(norm, lead, min([stop.start() if stop else len(norm)] + [start for start, _ in stops if start >= lead]))
        if cleaned and norm[cleaned[0]:cleaned[1]].split()[0] not in _NOT_A_NAME:
            chosen = ("whole",) + cleaned
    if chosen:
        candidate_key = " ".join(norm[chosen[1]:chosen[2]].split())
        significant = set(_tokens(candidate_key)) - _GENERIC - _COMMON
        # conversa-07: "evento beta" não é "Empresa Beta". Com uma palavra de tipo de lugar que o nome conhecido não tem, o trecho é um
        # nome novo parecido ("near"): o lançamento pergunta "Você quis dizer…?" e a consulta diz "não achei", em vez de ir direto.
        nouns = {w for w in _tokens(candidate_key) if w in _GENERIC_NOUNS}
        near = by_token[0]["name"] if len(by_token) == 1 and nouns - by_token[0]["tokens"] else None
        if len(by_token) == 1 and significant <= by_token[0]["tokens"] and not near:
            return {"name": by_token[0]["name"], "known": True}
        prefixed = [e for e in index if len(candidate_key) >= 2 and e["key"].startswith(candidate_key) and significant]
        if len(prefixed) == 1:
            return {"name": prefixed[0]["name"], "known": True}
        if not significant:
            # Nome feito só de palavras comuns ("Casa Nova", "Bar Novo"): vale com duas palavras ou mais, começando pelo tipo de lugar.
            words = [w for w in _tokens(candidate_key) if w not in _CONNECTORS]
            if by_token or len(words) < 2 or not (chosen[0] == "whole" or words[0] in _GENERIC_NOUNS):
                return None
        if len(by_token) > 1 and significant <= set().union(*(e["tokens"] for e in by_token)):
            return {"ambiguous": [e["name"] for e in by_token]}
        absorbed = _name_number(norm, chosen[2], stops, amounts)
        hint = {"near": near} if near else {}
        if absorbed:
            return {"name": _display(original, chosen[1], absorbed[1]), "known": False, "absorbed": absorbed, "span": (chosen[1], absorbed[1]), **hint}
        return {"name": _display(original, chosen[1], chosen[2]), "known": False, "span": (chosen[1], chosen[2]), **hint}
    if len(by_token) == 1:
        entry = by_token[0]
        # conversa-07: "evento beta 200": a palavra de tipo de lugar logo antes da distintiva não é a do nome conhecido.
        for m in re.finditer(r"(?<![a-z0-9])([a-z]+)\s+(" + "|".join(re.escape(t) for t in sorted(entry["distinct"])) + r")(?![a-z0-9])", norm):
            if m[1] in _GENERIC_NOUNS and m[1] not in entry["tokens"]:
                return {"name": _display(original, m.start(1), m.end(2)), "known": False, "span": (m.start(1), m.end(2)), "near": entry["name"]}
        return {"name": entry["name"], "known": True}
    if len(by_token) > 1:
        return {"ambiguous": [e["name"] for e in by_token]}
    return None


def _entry_for(name, index):
    key = _key(name)
    return next((e for e in index if e["key"] == key), None)


def _strong_category(blank):
    """Tipo de renda dito com todas as letras na mensagem (já sem os nomes das empresas)."""
    return next((category for category, pattern in _CATEGORY_WORDS if pattern.search(blank)), None)


def _weak_category(blank):
    return next((category for category, pattern in _WEAK_CATEGORY if pattern.search(blank)), None)


# ---------------------------------------------------------------- contexto de uma mensagem

class _Message:
    """Uma mensagem já normalizada, com datas, valores e origens localizados uma única vez."""

    def __init__(self, text, state, amount_slot=False):
        self.text = text
        self.state = state
        self.ref = date.fromisoformat(state["date"])
        self.norm = _norm(text)
        self.plain = " ".join(self.norm.split())
        self.index = _sources(state)
        self.known = _known_spans(self.norm, self.index)
        spans = [(s, e) for s, e, _ in self.known]
        self.blank = _blank(self.norm, spans)
        self.context = _blank(self.norm, spans, "#")
        self.dates, self.times = _scan_dates(self.blank, self.context)
        date_spans = self.times + [(t["start"], t["end"]) for t in self.dates]
        self.masked, self.thirteenth = _mask_non_money(self.blank, date_spans)
        # Rei 2: por extenso com palavra de dinheiro (ou com a pergunta do valor aberta) é valor; sem ela, só sugestão de botão.
        hints = []
        self.amounts = _amounts(self.blank, self.masked, amount_slot, hints)
        self.spoken = hints  # [(centavos, início, fim, False)]: fora dos stops, porque pode ser parte de um nome ("Bar Dois Irmãos")
        self.stops = sorted(self.masked + [(a[1], a[2]) for a in self.amounts])
        self.unit = _unit_hint(self.blank, self.amounts, self.dates)
        # "..., pode lançar?" é um pedido, não uma pergunta sobre os dados.
        core = _PLEASE_LAUNCH.sub("", self.plain).strip()
        self.asks_launch = bool(core) and core != self.plain
        core = core if self.asks_launch else self.plain
        self.is_question = core.endswith("?") or bool(_QUESTION_START.match(core))

    def source(self, prefer="from", whole=False):
        return _find_source(self.norm, self.text, self.index, self.stops, prefer, whole, self.amounts)

    def known_source(self):
        """Só origens já usadas (nome completo ou palavra distintiva), sem tentar criar uma nova."""
        if self.known:
            return self.known[0][2]
        matches = _token_matches(self.norm, self.index)
        return matches[0] if len(matches) == 1 else None


# ---------------------------------------------------------------- ajuda e conversa

def _example_source(state):
    name = next((str(p.get("name")) for p in state.get("workplaces") or [] if p.get("name")), None) \
        or next((str(r.get("source")) for r in state.get("ledger") or [] if r.get("source")), None)
    return name if name and len(name) <= 20 else "uma empresa"


def _help(state):
    """O que o chat sabe fazer, com exemplos que usam uma empresa da própria pessoa."""
    name = _example_source(state)
    return _fit(["Posso:",
                 f"lançar: “recebi 180 de {name} ontem” ou “agendar 300 de {name} para 10/01”",
                 "cancelar: “cancela o último lançamento”",
                 "consultar: “quanto falta?”, “o que tenho a receber?”, “últimos lançamentos”",
                 "Nada é gravado sem você confirmar no cartão."])


def _unknown(state):
    """Resposta para o que as regras não entendem. Rei 3 (C1): ajuda em níveis, pelo histórico da conversa (sem relógio e sem
    gravar): na 1ª vez, uma pergunta curta; na 2ª seguida, exemplos clicáveis com nomes reais; na 3ª, o formulário."""
    return _help_levels(state)


def _month_days_left(state):
    return (date.fromisoformat(state["month_end"]) - date.fromisoformat(state["date"])).days + 1


def _goal_days_left(state):
    """Dias até o prazo da meta geral contando hoje, como o painel mostra."""
    if not state.get("deadline"):
        return state.get("goal_days_remaining") or 0
    return max(0, (date.fromisoformat(state["deadline"]) - date.fromisoformat(state["date"])).days + 1)


def _per_day(gap, days):
    return -(-gap // max(1, days))


# ---------------------------------------------------------------- consultas (somente leitura)

def _rows(state, statuses):
    return [r for r in state.get("ledger") or [] if r.get("status") in statuses]


def _received(rows, start, end, source_key=None, exact_only=False):
    """Soma o que entrou entre duas datas. Cancelado nunca entra; importado sem dia exato só entra em mês inteiro."""
    chosen, skipped = [], 0
    for row in rows:
        if row.get("status") != "received" or not row.get("received_on") or not start <= row["received_on"] <= end:
            continue
        if source_key and _key(row.get("source")) != source_key:
            continue
        if exact_only and row.get("received_date_exact") is False:
            skipped += 1
            continue
        chosen.append(row)
    return chosen, skipped


def _month_bounds(year, month):
    last = (date(year + month // 12, month % 12 + 1, 1) - timedelta(days=1)).day
    return f"{year}-{month:02d}-01", f"{year}-{month:02d}-{last:02d}"


_PERIOD_WORDS = re.compile(r"\b(?:semanas?|mes|meses|anos?|dias|desde|entre|ultim[oa]s|periodo|trimestre|semestre|quinzena|bimestre)\b")
_UNKNOWN_PERIOD = "unknown"


def _month_year(month, ref, year=None):
    """Ano de um mês citado sem ano: o mais recente que já começou."""
    return int(year) if year else ref.year if month <= ref.month else ref.year - 1


def _span(start, end, ref, label=None, exact=True):
    """Intervalo de uma consulta: nunca passa de hoje, e o rótulo diz quando foi cortado."""
    cut = start <= ref < end
    end = ref if cut else end
    text = label or f"de {_day(start.isoformat(), ref)} a {_day(end.isoformat(), ref)}"
    return start.isoformat(), end.isoformat(), text + (" (até hoje)" if cut and not label else ""), exact


def _past_period(msg):
    """Período citado em uma consulta sobre o passado: (início, fim, rótulo, exige dia exato), None ou _UNKNOWN_PERIOD."""
    text, ref = msg.blank, msg.ref
    written = r"(\d{1,2}/\d{1,2}(?:/\d{2,4})?)"
    span = re.search(r"\b(?:entre|de|do dia|desde)\s+(?:o\s+)?(?:dia\s+)?" + written + r"\s+(?:a|ate|ao|e)\s+(?:o\s+)?(?:dia\s+)?" + written, text)
    if span:
        tokens, _ = _scan_dates(span[1] + " " + span[2])
        days = [_resolve(t, ref, "past") for t in tokens]
        if len(days) == 2 and all(days):
            start, end = days
            if start > end:
                start = _safe_date(start.year - 1, start.month, start.day) or start
            return _span(start, end, ref)
    numbered = re.search(r"\b(?:entre|de|do)\s+(?:o\s+)?(?:dia\s+)?(\d{1,2})\s+(?:a|ate|ao|e)\s+(?:o\s+)?(?:dia\s+)?(\d{1,2})(?![\d/.,])"
                         r"(?:\s+de\s+(" + _MONTH_ALT + r"))?(?:\s+de\s+(\d{4}))?", text)
    if numbered:
        month = MONTHS.index(numbered[3]) + 1 if numbered[3] else ref.month
        year = _month_year(month, ref, numbered[4])
        start, end = _safe_date(year, month, int(numbered[1])), _safe_date(year, month, int(numbered[2]))
        if start and end and start <= end:
            return _span(start, end, ref)
    recent = re.search(r"\bultim[oa]s\s+(\d{1,3})\s+(dias|semanas|meses)\b", text)
    if recent:
        count = max(1, int(recent[1]))
        if recent[2] == "meses":
            first = date(ref.year + (ref.month - count) // 12, (ref.month - count) % 12 + 1, 1)
            return first.isoformat(), ref.isoformat(), f"nos últimos {_plural(count, 'mês', 'meses')}, desde {_day(first.isoformat(), ref)}", False
        start = ref - timedelta(days=count * (7 if recent[2] == "semanas" else 1) - 1)
        return _span(start, ref, ref, f"nos últimos {count} {'dias' if recent[2] == 'dias' else 'semanas' if count > 1 else 'semana'}, de {_day(start.isoformat(), ref)} a {_dm(ref.isoformat())}")
    since = re.search(r"\bdesde\s+(?:o\s+|a\s+)?(?:(?:mes de\s+)?(" + _MONTH_ALT + r")\b)?", text)
    if since and since[1]:
        month = MONTHS.index(since[1]) + 1
        first = date(_month_year(month, ref), month, 1)
        return first.isoformat(), ref.isoformat(), f"desde {MONTH_LABELS[month - 1]}", False
    if since:
        token = next((t for t in msg.dates if since.end() - 1 <= t["start"] <= since.end() + 6 and t["type"] not in ("vague", "sameday")), None)
        day = _resolve(token, ref, "past") if token else None
        if day and day <= ref:
            return _span(day, ref, ref, f"desde {_day(day.isoformat(), ref)}")
    if re.search(r"\bsemana passada\b", text):
        start = ref - timedelta(days=ref.weekday() + 7)
        end = start + timedelta(days=6)
        return start.isoformat(), end.isoformat(), f"na semana passada, de {_dm(start.isoformat())} a {_dm(end.isoformat())}", True
    if re.search(r"\b(?:essa|esta|nessa|nesta|na|da) semana\b", text):
        start = ref - timedelta(days=ref.weekday())
        return start.isoformat(), ref.isoformat(), f"nesta semana, de {_dm(start.isoformat())} a {_dm(ref.isoformat())}", True
    if re.search(r"\bmes passado\b", text):
        previous = ref.replace(day=1) - timedelta(days=1)
        return (*_month_bounds(previous.year, previous.month), "em " + MONTH_LABELS[previous.month - 1], False)
    if re.search(r"\b(?:esse|este|nesse|neste|no|do) mes\b", text):
        return (*_month_bounds(ref.year, ref.month), "em " + MONTH_LABELS[ref.month - 1], False)
    pair = re.search(r"\b(" + _MONTH_ALT + r")\s+(?:e|a|ate)\s+(" + _MONTH_ALT + r")\b", text)
    if pair:
        first, last = MONTHS.index(pair[1]) + 1, MONTHS.index(pair[2]) + 1
        last_year = _month_year(last, ref)
        first_year = last_year if first <= last else last_year - 1
        return (_month_bounds(first_year, first)[0], _month_bounds(last_year, last)[1],
                f"de {MONTH_LABELS[first - 1]} a {MONTH_LABELS[last - 1]}" + (f" de {last_year}" if last_year != ref.year else ""), False)
    named = re.search(r"\b(" + _MONTH_ALT + r")\b(?:\s+de\s+(\d{4}))?", text)
    if named:
        month = MONTHS.index(named[1]) + 1
        year = _month_year(month, ref, named[2])
        return (*_month_bounds(year, month), "em " + MONTH_LABELS[month - 1] + (f" de {year}" if year != ref.year else ""), False)
    if re.search(r"\bano passado\b", text):
        return f"{ref.year - 1}-01-01", f"{ref.year - 1}-12-31", f"em {ref.year - 1}", False
    if re.search(r"\b(?:este|esse|neste|nesse|no) ano\b", text):
        return f"{ref.year}-01-01", f"{ref.year}-12-31", f"em {ref.year}", False
    year = re.search(r"\b(?:em|de|ano de|no ano de)\s+(20\d{2})\b(?!\s*(?:reais|mil)\b)", text)
    if year:
        return f"{year[1]}-01-01", f"{year[1]}-12-31", f"em {year[1]}", False
    for token in msg.dates:
        day = _resolve(token, ref, "past") if token["type"] not in ("vague", "sameday") else None
        if day:
            label = {0: "hoje", -1: "ontem"}.get((day - ref).days, "em")
            return day.isoformat(), day.isoformat(), f"{label}, {_dm(day.isoformat())}" if label != "em" else f"em {_day(day.isoformat(), ref)}", True
    return _UNKNOWN_PERIOD if _PERIOD_WORDS.search(text) else None


def _q_month_gap(state, with_goal=False):
    """Quanto falta na meta do mês, com e sem o que está programado.

    Quem conta é datado pelo mês do painel (#91): até dez/2026, só freelances; a partir de jan/2027, projetos e freelances."""
    month = MONTH_LABELS[int(state["date"][5:7]) - 1]
    projects = projects_in_monthly(state["date"])
    target, received, pending = state.get("monthly_target_cents"), state.get("monthly_received_cents") or 0, state.get("monthly_pending_cents") or 0
    # D12 (Rei 3): primeiro o que falta só com o recebido, depois contando o programado, como o bom dia e o painel.
    goal_line = f"Meta geral: faltam {_brl(state['cash_gap_cents'])} só com o recebido ({_brl(state['gap_cents'])} contando o programado), até {_dmy(state['deadline'])}." if with_goal else ""
    if not target:
        who = "Projetos e freelances" if projects else "Freelances"
        return _fit([f"{month.capitalize()} sem meta mensal. {who}: {_brl(received)} recebidos e {_brl(pending)} programados. Defina a meta do mês no painel.", goal_line])
    gap = state.get("monthly_gap_cents")
    gap = max(0, target - received - pending) if gap is None else gap
    cash_gap, days = max(0, target - received), _month_days_left(state)
    lines = [f"Meta do mês (projetos e freelances) de {month}: {_brl(target)}." if projects else f"Meta de {month} (só freelances): {_brl(target)}.", f"Recebido {_brl(received)} · programado {_brl(pending)}."]
    if gap:
        missing = f"Faltam {_brl(cash_gap)} só com o recebido, ou {_brl(gap)} contando o programado." if gap != cash_gap else f"Faltam {_brl(gap)}."
        lines += [missing, f"Restam {_plural(days, 'dia', 'dias')}: {_brl(_per_day(cash_gap, days))} por dia só com o recebido."]
    else:
        lines.append(f"Só com o recebido ainda faltam {_brl(cash_gap)}; contando o programado, a meta do mês está coberta." if cash_gap else
                     "Meta do mês coberta pelo recebido.")
    lines.append(goal_line)
    extra = _incentive_line(state)
    return _fit(lines + [extra]) if len("\n".join(l for l in lines if l)) + len(extra) + 1 <= REPLY_LIMIT else _fit(lines)


def _q_goal_gap(state):
    days = _goal_days_left(state)
    return _fit([f"Meta geral: {_brl(state['goal_cents'])} até {_dmy(state['deadline'])}. Recebido {_brl(state['received_cents'])}, programado {_brl(state['pending_cents'])}.",
                 f"Faltam {_brl(state['cash_gap_cents'])} só com o recebido, ou {_brl(state['gap_cents'])} contando o programado.",
                 f"Restam {_plural(days, 'dia', 'dias')}."])


def _q_received(msg, source=False):
    """Quanto entrou em um período, em uma empresa ou nos dois. ``source`` vem de ``_query_source`` (Rei 3, nome parcial)."""
    state = msg.state
    source = msg.known_source() if source is False else source
    period = _past_period(msg)
    if period == _UNKNOWN_PERIOD:
        return "Não entendi o período. Por exemplo: “quanto recebi de 01/12 a 15/12” ou “quanto recebi em novembro”."
    rows = state.get("ledger") or []
    if source and not period:
        everything, _ = _received(rows, "0000-00-00", "9999-99-99", source["key"])
        month_start, month_end = _month_bounds(msg.ref.year, msg.ref.month)
        this_month, _ = _received(rows, month_start, month_end, source["key"])
        open_rows = [r for r in _rows(state, ("pending", "scheduled")) if _key(r.get("source")) == source["key"]]
        return _fit([f"De {source['name']}: {_brl(sum(r['amount_cents'] for r in everything))} recebidos no total ({_plural(len(everything), 'lançamento', 'lançamentos')}), "
                     f"{_brl(sum(r['amount_cents'] for r in this_month))} em {MONTH_LABELS[msg.ref.month - 1]}.",
                     f"A receber: {_brl(sum(r['amount_cents'] for r in open_rows))}."])
    if not period:
        period = (*_month_bounds(msg.ref.year, msg.ref.month), "em " + MONTH_LABELS[msg.ref.month - 1], False)
    start, end, label, exact = period
    chosen, skipped = _received(rows, start, end, source["key"] if source else None, exact)
    total = sum(r["amount_cents"] for r in chosen)
    count = _plural(len(chosen), "lançamento", "lançamentos")
    note = f"{_plural(skipped, 'recebimento importado', 'recebimentos importados')} sem dia exato {'ficou' if skipped == 1 else 'ficaram'} de fora." if skipped else ""
    if source:
        return _fit([f"De {source['name']} você recebeu {_brl(total)} {label} ({count}).", note])
    lines = [f"Você recebeu {_brl(total)} {label} ({count})."]
    by_source = {}
    for row in chosen:
        by_source[row["source"]] = by_source.get(row["source"], 0) + row["amount_cents"]
    lines += [f"{name} {_brl(cents)}" for name, cents in sorted(by_source.items(), key=lambda item: (-item[1], item[0]))[:3]]
    if not exact and chosen and end[:7] == start[:7]:
        # Quem conta é datado pelo mês do período (#91): projetos entram a partir de jan/2027.
        counted = _brl(sum(r['amount_cents'] for r in chosen if counts_in_monthly(r.get('income_category'), start)))
        lines.append(f"Projetos e freelances (contam na meta do mês): {counted}." if projects_in_monthly(start) else f"Freelances (contam na meta do mês): {counted}.")
    return _fit(lines + [note])


def _q_receivable(msg, statement=False, source=False):
    """O que ainda está a receber, no geral, de uma empresa ou de um valor específico.

    ``statement``: a pessoa não perguntou, só contou que não recebeu; a resposta diz o que consta nos registros.
    ``source`` vem de ``_query_source`` (Rei 3, nome parcial).
    """
    state, ref = msg.state, msg.state["date"]
    source = msg.known_source() if source is False else source
    amount, _ = _choose_amount(msg.amounts) if msg.amounts else (None, [])
    owes = bool(re.search(r"\bme dev\w+|\bdevendo\b", msg.blank))
    lead = "Nada foi lançado. " if statement else ""
    rows = [r for r in _rows(state, ("pending", "scheduled")) if not source or _key(r.get("source")) == source["key"]]
    rows.sort(key=lambda r: (r.get("due_on") is None, r.get("due_on") or ""))
    if source and amount:
        match = next((r for r in rows if r["amount_cents"] == amount), None)
        if match:
            when = f"previstos para {_dm(match['due_on'])}" if match.get("due_on") else "sem data prevista"
            if statement:
                return f"{lead}{_brl(amount)} de {source['name']} continuam a receber, {when}."
            return f"{'Sim' if owes else 'Ainda não'}: {_brl(amount)} de {source['name']} estão a receber, {when}."
        paid = next((r for r in _rows(state, ("received",)) if _key(r.get("source")) == source["key"] and r["amount_cents"] == amount), None)
        if paid and (statement or owes):
            return f"{lead or 'Não: '}{_brl(amount)} de {source['name']} já constam como recebidos em {_dm(paid.get('received_on'))}."
        if paid:
            return f"Sim: {_brl(amount)} de {source['name']} recebidos em {_dm(paid.get('received_on'))}."
        return f"{lead}Não achei {_brl(amount)} de {source['name']} nos registros."
    whose = f" de {source['name']}" if source else ""
    if not rows:
        return f"{lead}Nada a receber{whose} no momento."
    lines = [f"{lead}A receber{whose}: {_brl(sum(r['amount_cents'] for r in rows))} em {_plural(len(rows), 'lançamento', 'lançamentos')}."]
    lines += [f"{_dm(r.get('due_on'))} · {r['source']} · {_brl(r['amount_cents'])}" + (" (atrasado)" if r.get("due_on") and r["due_on"] < ref else "") for r in rows[:5]]
    if len(rows) > 5:
        lines.append(f"+{len(rows) - 5} outros")
    return _fit(lines)


def _entry_line(row):
    return f"{_dm(row.get('received_on') or row.get('due_on'))} · {row['source']} · {_brl(row['amount_cents'])} · {STATUS_LABELS.get(row.get('status'), row.get('status'))}"


def _q_recent(msg):
    asked = re.search(r"\b(\d+)\s+ultim[oa]s\b|\bultim[oa]s\s+(\d+)\b", msg.blank)
    limit = min(8, max(1, int(asked[1] or asked[2]))) if asked else 5
    active = [r for r in msg.state.get("ledger") or [] if r.get("status") != "cancelled"]
    if not active:
        return "Ainda não há lançamentos."
    one = re.search(r"\bultim[oa] (lancamento|recebimento|pagamento)\b", msg.blank)
    if one and not asked:
        if one[1] == "lancamento":
            return "Último lançamento: " + _entry_line(active[0])
        received = [r for r in active if r.get("status") == "received" and r.get("received_on")]
        if not received:
            return "Ainda não há recebimentos registrados."
        return "Último recebimento: " + _entry_line(max(received, key=lambda r: r["received_on"]))
    return _fit(["Últimos lançamentos:"] + [_entry_line(r) for r in active[:limit]])


def _future_period(msg):
    """Período citado em uma consulta sobre a agenda: (início, fim, rótulo, é um dia só) ou None."""
    text, ref = msg.blank, msg.ref
    if re.search(r"\b(?:semana que vem|proxima semana)\b", text):
        start = ref + timedelta(days=7 - ref.weekday())
        return start, start + timedelta(days=6), None, False
    if re.search(r"\b(?:essa|esta|nessa|nesta) semana\b", text):
        return ref, ref + timedelta(days=6 - ref.weekday()), None, False
    if re.search(r"\b(?:mes que vem|proximo mes)\b", text):
        first = (ref.replace(day=1) + timedelta(days=32)).replace(day=1)
        bounds = _month_bounds(first.year, first.month)
        return first, date.fromisoformat(bounds[1]), None, False
    if re.search(r"\b(?:esse|este|nesse|neste) mes\b", text):
        return ref, date.fromisoformat(msg.state["month_end"]), None, False
    for token in msg.dates:
        day = _resolve(token, ref, "future") if token["type"] not in ("vague", "sameday") else None
        if day:
            label = {0: "Hoje", 1: "Amanhã"}.get((day - ref).days)
            return day, day, f"{label} ({_dm(day.isoformat())})" if label else f"Em {_dm(day.isoformat())}", True
    return None


def _q_upcoming(msg):
    """Próximos trabalhos: agenda em aberto e lançamentos com dia de trabalho ainda por vir."""
    state, ref = msg.state, msg.state["date"]
    open_jobs = [j for j in state.get("schedule") or [] if j.get("state") in ("possible", "confirmed")]
    linked = {j.get("entry_id") for j in open_jobs if j.get("entry_id")}
    items = [(j["date"], j.get("place") or "Local a definir", j.get("agreed_cents"), " (possível)" if j.get("state") == "possible" else "")
             for j in open_jobs if j.get("date") and j["date"] >= ref]
    items += [(r["work_on"], r["source"], r["amount_cents"], "") for r in _rows(state, ("pending", "scheduled"))
              if r.get("work_on") and r["work_on"] >= ref and r["id"] not in linked]
    period = _future_period(msg)
    if period:
        items = [i for i in items if period[0].isoformat() <= i[0] <= period[1].isoformat()]
    items.sort(key=lambda i: (i[0], i[1]))
    lines = [f"{WEEKDAY_SHORT[date.fromisoformat(d).weekday()]} {_dm(d)} · {place}" + (f" · {_brl(cents)}" if cents else "") + tag for d, place, cents, tag in items]
    if period and period[3]:
        return _fit([("Sim: " + lines[0])] + lines[1:]) if lines else f"{period[2]} não há trabalho na agenda."
    if period:
        span = f"{_dm(period[0].isoformat())} a {_dm(period[1].isoformat())}"
        return _fit([f"Próximos trabalhos ({span}):"] + lines) if lines else f"Nada na agenda de {span}."
    return _fit(["Próximos trabalhos:"] + lines[:6] + ([f"+{len(lines) - 6} outros"] if len(lines) > 6 else [])) if lines else "Nada na agenda a partir de hoje."


def _queries(msg):
    """Perguntas sobre os dados. Nunca propõem nem gravam nada."""
    text = msg.blank
    rei3 = _rei3_queries(msg)
    if rei3:
        return rei3
    # "quanto falta receber" e "quanto falta o bar me pagar" são sobre o que está a receber, não sobre a meta.
    owed = re.search(r"\bfalta\w*\s+(?:(?:pra|para)\s+)?(?:eu\s+)?receber\b|\bfalta\w*\b.*\b(?:me\s+)?pagar(?:em)?\b", text)
    if not owed and re.search(r"\b(?:quanto|qto)\b.*\bfalta|\bfalta\w*\s+(?:quanto|qto)\b", text):
        general, monthly = re.search(r"\bmeta geral\b|\bobjetivo\b|\bgeral\b", text), re.search(r"\bmes\b|\bmensal\b", text)
        if general and not monthly:
            return _result(_q_goal_gap(msg.state), intent="q_goal_gap")
        return _result(_q_month_gap(msg.state, with_goal=bool(general) or not monthly), intent="q_month_gap")
    if re.search(r"\b(?:quanto|qto)\b.*\b(?:recebi|recebido|ganhei|fiz|entrou|faturei)\b|\bresumo d[ao] (?:semana|mes)\b", text):
        source, asked = _query_source(msg)
        return asked or _result(_q_received(msg, source), intent="q_received")
    asks_open = owed or re.search(r"\ba receber\b|\b(?:pra|para) receber\b|\bme dev\w+|\bdevendo\b|\bja recebi\b", text) \
        or re.match(r"\s*quando\b.*\b(?:pagar|paga|pagam|recebo|receber|cai|caem)\b", text)
    if asks_open and (msg.is_question or not msg.amounts):
        source, asked = _query_source(msg, receivable=True)
        return asked or _result(_q_receivable(msg, source=source), intent="q_receivable")
    if re.search(r"\bultim[oa]s lancamentos\b|\b\d+\s+ultim[oa]s\b|\bultim[oa]s\s+\d+\b|\bo que (?:eu )?(?:ja )?lancei\b|\bmeus lancamentos\b", text) or \
            re.search(r"\b(?:qual|quais|mostra|mostre|ver|veja|me diz|me fala|me mostra)\b.*\bultim[oa] (?:lancamento|recebimento|pagamento)\b", text):
        return _result(_q_recent(msg), intent="q_recent")
    if re.search(r"\bproxim[oa]s? (?:trabalhos?|freelas?|turnos?|eventos?)\b|\b(?:na|da|minha) agenda\b|^\s*agenda\s*\??\s*$", text) or \
            (msg.is_question and re.search(r"\btenho (?:algum |um |uma )?(?:trabalho|freela|turno|evento)\b", text)):
        return _result(_q_upcoming(msg), intent="q_upcoming")
    return None


# ---------------------------------------------------------------- simulação e incentivo

def _simulate(msg):
    """Hipóteses ("e se eu receber 500?"): responde com a conta, sem proposta."""
    state = msg.state
    if not _PACE.search(msg.blank):
        target = _target_simulation(msg)  # Rei 3 (B1): "e se eu quiser 30 mil até abril?"
        if target:
            return target
    if _PACE.search(msg.blank):
        target, _ = _choose_amount(msg.amounts) if msg.amounts else (None, [])
        if not target:
            return _result(_q_month_gap(state), intent="simulate")
        gap, days = max(0, target - (state.get("monthly_received_cents") or 0)), _month_days_left(state)
        month = MONTH_LABELS[msg.ref.month - 1]
        if not gap:
            what = "projetos e freelances" if projects_in_monthly(state["date"]) else "freelances"
            return _result(f"Simulação (nada lançado): você já recebeu {_brl(target)} ou mais em {what} em {month}.", intent="simulate")
        return _result(f"Simulação (nada lançado): para {_brl(target)} em {month}, faltam {_brl(gap)} só com o recebido. "
                       f"Restam {_plural(days, 'dia', 'dias')}: {_brl(_per_day(gap, days))} por dia.", intent="simulate")
    # "em janeiro de 2027", "em 2027": o ano não é valor (tempo-r3-04).
    amounts = [a for a in msg.amounts if not (not a[3] and 190000 <= a[0] <= 210000 and a[0] % 100 == 0
                                               and re.search(r"(?:\bem|\bano de|(?:" + _MONTH_ALT + "|" + _MONTH_SHORT_ALT + r")\s+de)\s*$", msg.blank[:a[1]]))]
    value, _ = _choose_amount(amounts) if amounts else (None, [])
    times = re.search(r"(" + _COUNT_ALT + r")\s*(?:(?:x|vezes)\s*(?:de\s+)?|(?:freelas?|freelances?|trabalhos?|turnos?|plantao|plantoes|diarias?|extras?)"
                      r"\s+(?:de|a)\s+)(?:r\$\s*)?\d", msg.blank)
    if value and times:
        # "10 turnos de 200", "dez turnos de 200", "5 plantões de 200" (conversa-r1-07); "vinte e dois turnos de 100", "10x 200",
        # "dez vezes 200", "dez turnos a 200" (conversa-r2-07).
        value *= _count_value(" ".join(times[1].split()))
    if not value:
        return _result("Só simulação, nada lançado. Diga o valor, por exemplo “e se eu receber 500?”.", intent="simulate")
    # D12 (conversa-08): o que faltaria só com o recebido vem primeiro; o programado entra entre parênteses, como em "quanto falta?".
    # Nunca "faltariam R$ 0,00": coberto vira "cobre" (conversa-05).
    month_gap = state.get("monthly_gap_cents")
    target = state.get("monthly_target_cents")
    month_cash = max(0, target - (state.get("monthly_received_cents") or 0)) if target and month_gap is not None else month_gap
    general_cash = state.get("cash_gap_cents", state["gap_cents"])
    over = _goal_ended(state)
    if over:
        # dados-r4-01: o cálculo oficial conta a meta geral só até o prazo; depois dele, nada que entrar a muda.
        general = f"a meta geral terminou em {_dmy(over.isoformat())} e não muda"
    else:
        general = _sim_gap(general_cash - value, state["gap_cents"] - value, "na meta geral", "a meta geral")
    source = msg.known_source()
    category = _strong_category(msg.blank) or (source["category"] if source else None)
    in_month = month_gap is not None and not (category in ("salary", "project") and not counts_in_monthly(category, state["date"]))
    day = _sim_day(msg)
    if day and not over and state.get("deadline") and day > date.fromisoformat(state["deadline"]) and (day.year, day.month) == (msg.ref.year, msg.ref.month):
        # Dia deste mês depois do prazo da meta geral (20/12 com prazo em 25/12 e "dia 28/12"): conta no mês e fica fora da meta
        # geral, sem frase quebrada (tela-r3-01).
        general = f"o que entrar em {_dm(day.isoformat())} fica fora da meta geral, que vai até {_dmy(state['deadline'])}"
    dated = _dated_simulation(msg, value, month_cash if in_month else None, month_gap if in_month else None, general_cash, general)
    if dated:
        return dated
    if category in ("salary", "project") and month_gap is not None and not counts_in_monthly(category, state["date"]):
        # Salário nunca conta na meta do mês; projeto, só a partir de jan/2027 (#91, pelo mês do painel): mexem só na meta geral.
        rule = "não conta salário" if category == "salary" and projects_in_monthly(state["date"]) else "só conta freelance"
        still = f"{_brl(month_cash)} faltando" + (f" só com o recebido ({_brl(month_gap)} contando o programado)" if month_cash != month_gap else "")
        reply = (f"Simulação (nada lançado): com mais {_brl(value)} de {CATEGORY_LABELS[category]}, {general}. "
                 f"A meta do mês {rule} e continuaria com {still}.")
    elif month_gap is None:
        reply = f"Simulação (nada lançado): com mais {_brl(value)}, {general}."
    else:
        month = _sim_gap(month_cash - value, month_gap - value, "no mês", "a meta do mês")
        reply = f"Simulação (nada lançado): com mais {_brl(value)}, {month}; {general}."
    return _result(_clip(reply), intent="simulate")


def _goal_ended(state):
    """Prazo da meta geral já passado (anterior ao dia do painel), ou None. O cálculo oficial (``calculations.goal_totals``) conta o
    recebido só até o prazo: depois dele, uma simulação não pode abater nada da meta geral."""
    try:
        deadline = date.fromisoformat(state["deadline"]) if state.get("deadline") else None
        return deadline if deadline and deadline < date.fromisoformat(state["date"]) else None
    except (TypeError, ValueError):
        return None


def _dated_simulation(msg, value, month_cash, month_gap, general_cash, general):
    """Hipótese com prazo ("até 10/01") ou em outro mês ("em janeiro"), para "receber", "ganhar" e "fazer" (conversa-05). O recebido
    conta na meta do mês pelo mês em que entra e na meta geral até o prazo dela: prazo já passado avisa; prazo depois do fim do mês
    não diz que cobre a meta do mês; outro mês não mexe na meta deste. Sem prazo nem outro mês, None (a conta de sempre)."""
    state, ref = msg.state, msg.ref
    month_end = date.fromisoformat(_month_bounds(ref.year, ref.month)[1])
    month = MONTH_LABELS[ref.month - 1]
    deadline = date.fromisoformat(state["deadline"]) if state.get("deadline") else None
    end, start, when = _deadline_of(msg), None, None
    if end:
        when = f"até {_dm(end.isoformat()) if end.year == ref.year else _dmy(end.isoformat())}"
    else:
        period = _sim_period(msg)
        if not period:
            return _exact_day_simulation(msg, value, month_cash, month_gap, general, month_end, deadline)
        start, end, when = period
        if end < month_end.replace(day=1):
            # Mês que já passou ("e se eu tivesse recebido 500 em dezembro?" em janeiro): como o dia de um mês anterior
            # (tempo-r3-03; conferência final, tempo-3).
            return _exact_day_simulation(msg, value, month_cash, month_gap, general, month_end, deadline, period=(start, end, when))
        if start <= month_end and end > month_end:
            start = None  # período que começa neste mês e passa dele ("semana que vem" em 28/12): como um prazo depois do fim do mês
        elif month_end.replace(day=1) <= start and end <= month_end:
            return None  # tudo dentro do mês: a conta de sempre vale
    lead = "Simulação (nada lançado): "
    if end < ref:
        return _result(f"Esse prazo ({_dmy(end.isoformat())}) já passou. Só simulação, nada lançado.", intent="simulate")
    if start is None and end <= month_end:
        return None  # tudo dentro do mês: a conta de sempre vale
    goal_part = ""
    # Outro mês sem meta do mês não cita meta do mês; meta geral já encerrada "terminou" (conversa-r3-04, tempo-r3-02).
    cites_month = start is None or state.get("monthly_gap_cents") is not None
    if deadline:
        if _goal_ended(state):
            goal_part = f"A meta geral terminou em {_dmy(deadline.isoformat())} e não muda."
        elif (start or ref) > deadline:
            goal_part = (("Também ficam" if cites_month else f"{_brl(value)} {when} ficam")
                         + f" fora da meta geral, que vai até {_dmy(deadline.isoformat())}.")
        elif end > deadline:
            goal_part = f"Na meta geral, só conta o que entrar até {_dmy(deadline.isoformat())}."
        else:
            goal_part = f"Meta geral: {general}." if cites_month else f"{_brl(value)} {when}: {general}."
    if start is not None:
        month_part = (f"{_brl(value)} {when} não mexem na meta de {month}"
                      + (f", que continua com {_brl(month_cash)} faltando só com o recebido." if month_cash else ".")) if cites_month else ""
        if not (month_part or goal_part):
            return None
        return _result(_clip(lead + " ".join(part for part in (month_part, goal_part) if part)), intent="simulate")
    month_part = f"{_brl(value)} {when} podem entrar depois de {month}: na meta de {month} só conta o que entrar até {_dm(month_end.isoformat())}."
    if month_cash is not None:
        month_part += f" Se tudo entrar até {_dm(month_end.isoformat())}, " + _sim_gap(month_cash - value, month_gap - value, "no mês", "a meta do mês") + "."
    return _result(_clip(lead + " ".join(part for part in (month_part, goal_part) if part)), intent="simulate")


# Verbo no passado numa hipótese ("e se eu tivesse recebido 500 dia 20?"): o dia só do mês é o que já passou (dados-r3-05).
_PAST_SIM = re.compile(r"\b(?:tivesse|tinha|tivera|recebi|recebido|ganhei|ganhado|entrou|caiu|fiz|feito)\b")
# Verbo no passado de uma oração relativa ("do trabalho que fiz", "do trabalho feito"): fala do trabalho, não da hipótese
# (conferência final, conversa-2).
_PAST_SIM_RELATIVE = re.compile(r"\bque\s+(?:(?:eu|ja|tinha|tenho|foi)\s+)*\w+$|\b(?:trabalhos?|freelas?|freelances?|turnos?|servicos?|eventos?"
                                r"|projetos?|entregas?)\s+(?:ja\s+)?$")


def _past_hypothesis(msg):
    """A hipótese está no passado ("tivesse recebido", "recebi"), fora de oração relativa ("do trabalho que fiz")."""
    for m in _PAST_SIM.finditer(msg.blank):
        if not _PAST_SIM_RELATIVE.search(msg.blank[:m.start()] + m[0]) and not _PAST_SIM_RELATIVE.search(msg.blank[:m.start()]):
            return True
    return False


def _sim_day(msg):
    """O dia certo de uma hipótese, ou None (nenhum ou mais de um). Com o verbo no passado, o dia só do mês vai para o passado: o
    último dia com esse número que já chegou (conferência final, tempo-2: "dia 20" em 05/01 é 20/12)."""
    past = _past_hypothesis(msg)
    tokens = list(msg.dates)
    if not tokens and re.search(r"\b(?:no )?dia primeiro\b", msg.blank):
        tokens = [{"type": "day", "day": 1}]  # "dia primeiro" é o dia 1º (conversa-r3-04)
    days = set()
    for token in tokens:
        day = _resolve(token, msg.ref, "past" if past else "future")
        if past and token["type"] == "day" and day and day > msg.ref:
            months = [(msg.ref.year + (msg.ref.month - 1 - step) // 12, (msg.ref.month - 1 - step) % 12 + 1) for step in range(13)]
            day = next((c for c in (_safe_date(y, m, token["day"]) for y, m in months) if c and c <= msg.ref), None)
        days.add(day)
    days.discard(None)
    return days.pop() if len(days) == 1 else None


# Mês abreviado só fora de uma contagem ("em dez dias", "em dez vezes", "durante dez dias", "em set dias" não são meses); "dez" sozinho
# é número, e só vale como dezembro com ponto ou ano ("em dez.", "em dez de 2027") (conferência final, conversa-1 e tempo-1).
_SIM_COUNT_NOUN = r"(?:dias?|vezes|x|semanas?|meses|mes|anos?|horas?|turnos?|freelas?|trabalhos?|parcelas?|reais|real|mil)"
_SIM_NAMED_MONTH = re.compile(r"\b(?:em|no mes de|para|durante|(?:no|em|pelo) (?:comeco|inicio|meio|fim|final) de)\s+(?:(?P<m>" + _MONTH_ALT
                              + r")\b|(?P<s>" + "|".join(m for m in MONTH_SHORT if m != "dez") + r")\b(?!\s+" + _SIM_COUNT_NOUN
                              + r"\b)|(?P<d>dez)(?=\.|\s+de\s+\d{4}\b))\.?(?:\s+de\s+(?P<y>\d{4}))?")


def _sim_period(msg):
    """Período sem dia certo numa hipótese: (início, fim, "quando") ou None. "em janeiro", "em jan", "no começo de janeiro", "mês que
    vem", "próximo mês", "semana que vem", "próxima semana", "ano que vem", "em 2027" e, em dezembro, "ano novo" (tempo-r3-02,
    conversa-r3-04). Na dúvida sobre o período, ele começa depois do fim deste mês: nada sai de uma meta que termina antes dele."""
    text, ref = msg.blank, msg.ref
    if re.search(r"\b(?:mes que vem|proximo mes|mes seguinte)\b", text):
        year, month = (ref.year + 1, 1) if ref.month == 12 else (ref.year, ref.month + 1)
        start, end = (date.fromisoformat(day) for day in _month_bounds(year, month))
        return start, end, "no mês que vem"
    if re.search(r"\b(?:semana que vem|proxima semana|semana seguinte)\b", text):
        start = ref + timedelta(days=7 - ref.weekday())
        return start, start + timedelta(days=6), "na semana que vem"
    year = re.search(r"\b(?:em|no ano de)\s+(\d{4})\b", msg.norm)
    if re.search(r"\b(?:ano que vem|proximo ano|ano seguinte)\b", text) or (ref.month == 12 and re.search(r"\bano novo\b", text)):
        year = ref.year + 1
    elif year and 1900 <= int(year[1]) <= 2100 and int(year[1]) != ref.year:
        year = int(year[1])
    else:
        year = None
    named = _SIM_NAMED_MONTH.search(text)
    if named:
        name = named["m"] or named["s"] or named["d"]
        number = (MONTHS.index(name) if name in MONTHS else MONTH_SHORT.index(name)) + 1
        when_year = int(named["y"]) if named["y"] else year
        if number == ref.month and when_year in (None, ref.year):
            return None  # este mês: o dia certo ou a conta de sempre
        if when_year is None and _past_hypothesis(msg):
            # Verbo no passado: o mês que já passou ("tivesse recebido em dezembro" em janeiro; conferência final, tempo-3).
            when_year = ref.year if number < ref.month else ref.year - 1
        when_year = when_year or (ref.year if number > ref.month else ref.year + 1)
        start, end = (date.fromisoformat(day) for day in _month_bounds(when_year, number))
        return start, end, "em " + MONTH_LABELS[number - 1] + (f" de {when_year}" if when_year != ref.year else "")
    if year:
        return date(year, 1, 1), date(year, 12, 31), f"em {year}"
    return None


def _exact_day_simulation(msg, value, month_cash, month_gap, general, month_end, deadline, period=None):
    """Hipótese num dia certo fora do mês ("amanhã" em 31/12, "dia 02/01", "sexta"): o valor conta na meta do mês do dia em que
    entra e na meta geral só se o dia não passar do prazo dela (dados-r2-04). Em 31/12, "e se eu receber 500 amanhã?" não abate
    nada da meta de dezembro nem da meta geral que termina hoje. Sem meta do mês, a frase não cita meta do mês; com a meta geral
    já encerrada, ela "terminou" (conversa-r3-01, tela-r3-01). Sem um dia certo, ou com o dia dentro do mês, None: a conta de
    sempre, que já trata o salário, o projeto e o prazo da meta geral (ver ``_simulate``). ``period`` (início, fim, "quando"): um
    mês inteiro que já passou ("tivesse recebido em dezembro" em janeiro), tratado como o dia de um mês anterior (tempo-3)."""
    ref, state = msg.ref, msg.state
    month_start = month_end.replace(day=1)
    if period:
        day, last, when = period  # mês inteiro que já passou: do primeiro ao último dia dele
    else:
        day = last = _sim_day(msg)
        if day is None or month_start <= day <= month_end:
            return None
        when = f"em {_dm(day.isoformat()) if day.year == ref.year else _dmy(day.isoformat())}"
    month = MONTH_LABELS[ref.month - 1]
    month_part = ""
    if state.get("monthly_gap_cents") is not None:
        target = state.get("monthly_target_cents")
        cash = max(0, target - (state.get("monthly_received_cents") or 0)) if target else state.get("monthly_gap_cents")
        month_part = (f"{_brl(value)} {when} não mexem na meta de {month}"
                      + (f", que continua com {_brl(cash)} faltando só com o recebido." if cash else "."))
    over = _goal_ended(state)
    goal_start = _iso_date(state.get("goal_start"))
    if day < month_start:
        # Dia de um mês anterior ("ontem" ou "dia 31/12" em 01/01): não conta na meta deste mês (tempo-r3-03). Na meta geral, conta
        # só entre o início e o prazo dela, como no cálculo oficial.
        out = (goal_start and last < goal_start) or (deadline and day > deadline)
        if out:
            limit = f"que começa em {_dmy(goal_start.isoformat())}" if goal_start and last < goal_start else f"que foi até {_dmy(deadline.isoformat())}"
            goal_part = (f"Também ficam fora da meta geral, {limit}." if month_part else f"{_brl(value)} {when} ficam fora da meta geral, {limit}.")
        elif (goal_start and day < goal_start) or (deadline and last > deadline):
            # Mês que começa antes do início da meta geral ou passa do prazo dela: só uma parte dele conta.
            part = (f"o que entrou a partir de {_dmy(goal_start.isoformat())}" if goal_start and day < goal_start
                    else f"o que entrou até {_dmy(deadline.isoformat())}")
            goal_part = f"Na meta geral, só conta {part}." if month_part else f"{_brl(value)} {when}: na meta geral, só conta {part}."
        elif deadline:
            gap = _sim_gap(state.get("cash_gap_cents", state["gap_cents"]) - value, state["gap_cents"] - value, "nela", "a meta geral")
            goal_part = f"Meta geral (até {_dmy(deadline.isoformat())}): {gap}." if month_part else f"{_brl(value)} {when}: meta geral (até {_dmy(deadline.isoformat())}): {gap}."
        else:
            goal_part = ""
    elif not deadline:
        goal_part = ""
    elif over:
        goal_part = f"A meta geral terminou em {_dmy(deadline.isoformat())} e não muda."
    elif day > deadline:
        goal_part = (f"Também ficam fora da meta geral, que vai até {_dmy(deadline.isoformat())}." if month_part
                     else f"{_brl(value)} {when} ficam fora da meta geral, que vai até {_dmy(deadline.isoformat())}.")
    else:
        goal_part = f"Meta geral: {general}." if month_part else f"{_brl(value)} {when}: {general}."
    if not (month_part or goal_part):
        return None
    return _result(_clip("Simulação (nada lançado): " + " ".join(part for part in (month_part, goal_part) if part)), intent="simulate")


def _iso_date(text):
    try:
        return date.fromisoformat(text) if text else None
    except (TypeError, ValueError):
        return None


def _sim_gap(cash, planned, where, goal):
    """Parte da simulação para uma meta: "faltariam X no mês só com o recebido (Y contando o programado)", "você cobre a meta do
    mês" ou "você cobre a meta do mês contando o programado (só com o recebido, faltariam X)"."""
    cash, planned = max(0, cash), max(0, planned)
    if not cash:
        return f"você cobre {goal}"
    if not planned:
        return f"você cobre {goal} contando o programado (só com o recebido, faltariam {_brl(cash)})"
    if cash == planned:
        return f"faltariam {_brl(cash)} {where}"
    return f"faltariam {_brl(cash)} {where} só com o recebido ({_brl(planned)} contando o programado)"


def _progress(state):
    """Números do progresso: da meta do mês, se houver, ou da meta geral."""
    target = state.get("monthly_target_cents")
    if target:
        have = (state.get("monthly_received_cents") or 0) + (state.get("monthly_pending_cents") or 0)
        return {"monthly": True, "target": target, "have": have, "gap": max(0, target - have), "days": _month_days_left(state)}
    target = state.get("goal_cents") or 0
    return {"monthly": False, "target": target, "have": state.get("mapped_cents") or 0, "gap": state.get("gap_cents") or 0, "days": _goal_days_left(state)}


def _received_progress(state):
    """Números do incentivo e do bom dia só com o recebido (#88): a meta do mês, se houver, ou a meta geral. O previsto
    (a receber e programado) vem à parte e nunca conta como recebido."""
    target = state.get("monthly_target_cents")
    if target:
        received, pending = state.get("monthly_received_cents") or 0, state.get("monthly_pending_cents") or 0
        return {"monthly": True, "target": target, "have": received, "pending": pending, "gap": max(0, target - received), "days": _month_days_left(state)}
    target = state.get("goal_cents") or 0
    received, pending = state.get("received_cents") or 0, state.get("pending_cents") or 0
    gap = state.get("cash_gap_cents")
    return {"monthly": False, "target": target, "have": received, "pending": pending,
            "gap": max(0, target - received) if gap is None else gap, "days": _goal_days_left(state)}


def _pending_sentence(cents):
    return f"{_brl(cents)} a receber." if cents else ""


def _incentive_line(state):
    """Uma frase de incentivo escolhida pelos dados (faixa do progresso e contagem de lançamentos), sem sorteio. A faixa, o
    "você tem" e o "faltam" usam só o recebido; o previsto aparece numa frase à parte (#88)."""
    p = _received_progress(state)
    if not p["target"]:
        return "Defina uma meta no painel para eu acompanhar."
    pct = p["have"] * 100 // p["target"]
    band = 0 if pct < 25 else 1 if pct < 50 else 2 if pct < 75 else 3 if pct < 100 else 4
    active = sum(1 for r in state.get("ledger") or [] if r.get("status") != "cancelled")
    variant = (int(state["date"][8:10]) + active) % 2
    goal = "meta" if p["monthly"] else "meta geral"
    have, target, gap, days = _brl(p["have"]), _brl(p["target"]), _brl(p["gap"]), _plural(p["days"], "dia", "dias")
    daily = _brl(_per_day(p["gap"], p["days"]))
    start = "Todo mês começa do zero." if p["monthly"] else "Toda meta começa do zero."
    table = ((f"{start} Você tem {have} recebidos de {target}; faltam {gap} em {days} ({daily} por dia).", f"O começo pesa mais: {have} recebidos de {target}. Faltam {gap}."),
             (f"{pct}% da {goal} recebidos: {have} de {target}. Faltam {gap} em {days}.", f"Um quarto do caminho: {have} recebidos de {target}. {daily} por dia fecha a conta."),
             (f"Passou da metade: {have} recebidos de {target} ({pct}%). Faltam {gap}.", f"Mais da metade já está no bolso: {pct}%. Faltam {gap} em {days}."),
             (f"Está perto: {pct}% da {goal} recebidos. Faltam só {gap}.", f"Reta final: {have} recebidos de {target}. Com {daily} por dia você fecha."),
             (f"{goal.capitalize()} batida: {have} recebidos de {target}.", f"Você bateu a {goal}: {pct}% recebido. O que entrar agora é sobra."))
    return " ".join(part for part in (table[band][variant], _pending_sentence(p["pending"])) if part)


def _rei_progress_line(state):
    """Linha de progresso do bom dia (#88): só o recebido conta; "no bolso" e "batida" só quando o recebido alcança a meta.
    A meta do mês, se houver; senão, a geral. O previsto vem numa frase à parte."""
    p = _received_progress(state)
    if not p["target"]:
        return "Defina uma meta no painel e eu acompanho com você."
    label = f"Meta de {MONTH_LABELS[int(state['date'][5:7]) - 1]}" if p["monthly"] else "Meta geral"
    have, target = _brl(p["have"]), _brl(p["target"])
    if p["have"] >= p["target"]:
        head = f"{label} batida: {have} no bolso, de {target}. Cada novo recebimento é avanço."
    elif not p["have"]:
        head = f"{label}: {target}. Faltam {_brl(p['gap'])}, e o primeiro recebimento abre o caminho."
    else:
        pct = p["have"] * 100 // p["target"]
        lead = "Mais da metade já entrou! " if pct >= 50 else "Cada recebimento conta. "
        head = f"{label}: {have} recebidos de {target}. {lead}Faltam {_brl(p['gap'])}."
    return " ".join(part for part in (head, _pending_sentence(p["pending"])) if part)


def _incentive(state):
    """Incentivo com o progresso real e o último recebimento."""
    received = [r for r in _rows(state, ("received",)) if r.get("received_on")]
    last = max(received, key=lambda r: r["received_on"]) if received else None
    fact = f"Último recebimento: {_brl(last['amount_cents'])} de {last['source']} em {_dm(last['received_on'])}." if last else ""
    return _fit([_incentive_line(state), fact])


# ---------------------------------------------------------------- turno e comandas

def _clock(msg):
    """Horários válidos escritos na mensagem, como "HH:MM"."""
    clocks = []
    for m in _TIME_RE.finditer(msg.norm):
        hour, minute = int(m[1] or m[3]), int(m[2] or m[4] or 0)
        if hour <= 23 and minute <= 59:
            clocks.append((m.start(), f"{hour:02}:{minute:02}"))
    return clocks


def _shift(msg):
    """Chegada e saída do turno. O chat não tem relógio: sem horário escrito, ele pergunta."""
    if _launch_intent(msg)[0] and (msg.amounts or any(t["type"] != "rel" or t["delta"] or t["mark"] in ("pay", "prep") for t in msg.dates)):
        # "fiz um freela de 250..., entrei 18h e saí 23h, pagam dia 05/01" é um lançamento (valor, outro dia ou pagamento), não o turno de hoje.
        return None
    text, clocks = msg.blank, _clock(msg)
    start = re.search(r"\b(?:entrei|comecei|cheguei|iniciar|iniciei|inicio)\b", text)
    close = re.search(r"\b(?:sai|encerrar|encerrei|fechei o turno)\b", text)
    if clocks and start:
        place = next((entry for entry in ([s[2] for s in msg.known] + _token_matches(msg.norm, msg.index)) if entry["workplace_id"]), None)
        if not place:
            # Sem o trabalho dito, nenhum local é presumido: o chat pergunta e mostra os clientes que usam o contador.
            return _shift_pick(msg.state, clocks[0][1])
        return _shift_proposal(msg.state, place, clocks[0][1], close and len(clocks) > 1)
    if clocks and close:
        active = msg.state.get("active_shift") or {}
        reply = ("Vou registrar a saída (valor fixo). Confira o horário." if active.get("fixed_cents") and not active.get("rate_cents") else
                 "Encerrar o turno: o total, com as comandas, fica a receber. Confira a saída.")
        day = (active.get("started_at") or "")[:10]
        same = []
        # O dia do início e, no turno que atravessa a meia-noite, o dia da saída (hoje): os mesmos candidatos do encerramento.
        for when in dict.fromkeys(d for d in (day, msg.state.get("date")) if d):
            seen = {r["id"] for r in same}
            same += [r for r in _same_day_rows({"source": active.get("source") or "", "work_date": when}, msg.state) if r["id"] not in seen] if active.get("source") else []
        if same and active.get("rate_cents"):
            # Já existe lançamento do mesmo cliente e dia: com "Sim" na confirmação, só a diferença entra a receber (decisão 5).
            jobs = {r.get("job") or r["id"] for r in same}
            what = (f"Já existe {_brl(sum(r['amount_cents'] for r in same))} de {active['source']} ({_status_parts(same)})" if len(jobs) == 1 else
                    f"Já existem {len(jobs)} trabalhos de {active['source']} ({_status_parts(same)})")
            when = same[0].get("work_on") or day
            reply = (f"Encerrar o turno com as comandas. {what} em {_day(when, msg.state['date'])}: "
                     "na confirmação, o painel pergunta se é o mesmo trabalho; com “Sim”, só a diferença entra a receber. Confira a saída.")
        return _result(reply,
                       {"kind": "close", "date": msg.state["date"], "end_time": clocks[0][1]}, intent="shift_close")
    if clocks:
        return None
    if re.search(r"\b(?:comec\w+|inici\w+)\s+(?:o |meu |um )?turno\b", text) or re.fullmatch(r"(?:entrei|cheguei|comecei)(?: agora)?[.!]*", msg.plain):
        return _result("Que horas você entrou? Por exemplo: “entrei 18h10”.", intent="shift_start")
    if re.search(r"\b(?:encerr\w+|fech\w+|termin\w+)\s+(?:o |meu )?turno\b", text) or re.fullmatch(r"sai(?: agora)?[.!]*", msg.plain):
        return _result("Que horas você saiu? Por exemplo: “saí 02h30”.", intent="shift_close")
    return None


def _counter_places(state):
    """Clientes que usam o contador: os que cobram por hora (freelance ou projeto). Os usados por último primeiro.

    Valor fixo não tem turno (issue #45): o trabalho fica aguardando o recebimento.
    """
    recent = {}
    for index, row in enumerate(state.get("ledger") or []):
        recent.setdefault(_key(row.get("source")), index)
    places = [p for p in state.get("workplaces") or [] if p.get("name") and p.get("mode") == "hourly"]
    return sorted(places, key=lambda p: (recent.get(_key(p["name"]), len(recent)), _key(p["name"])))


def _shift_proposal(state, place, time, more=False):
    """Cartão de início do contador num cliente cadastrado que paga por hora. Valor fixo não tem turno nem contador (regra do dono,
    issue #45), nem com o nome digitado: o trabalho fica aguardando o recebimento."""
    if place.get("place_category") == "project" and place.get("place_mode") == "fixed":
        return _result(f"{place['name']} é projeto de valor fixo: sem contador, cada entrega é um lançamento. Para lançar, toque em “Fazer um registro”.",
                       intent="shift_start", options=_START_OPTIONS[:1])
    if place.get("place_mode") == "fixed":
        return _result(f"{place['name']} é de valor fixo: sem turno, o trabalho aguarda o recebimento. "
                       "Para lançar, toque em “Fazer um registro”.", intent="shift_start", options=_START_OPTIONS[:1])
    reply = "Confira o início remunerado do turno." + (" Depois de confirmar, envie a saída." if more else "")
    return _result(reply, {"kind": "start", "date": state["date"], "start_time": time, "workplace_id": place["workplace_id"]}, intent="shift_start")


# Palavras que podem acompanhar o nome do cliente na resposta a "Em qual trabalho?" ("no Bar Exemplo", "foi na Delta").
_SHIFT_PICK_FILLER = frozenset("no na nos nas num numa em o a os as e foi era la ali entrei cheguei comecei trabalho cliente local "
                               "pro pra para ao do da de isso sim agora hoje".split())


def _shift_pick_answer(msg, time):
    """Cartão de início quando a mensagem é só o nome de um cliente cadastrado (resposta a "Em qual trabalho?"); senão None."""
    if msg.times or msg.amounts or msg.dates or msg.is_question or not (isinstance(time, str) and re.fullmatch(r"\d{2}:\d{2}", time)):
        return None
    place = next((entry for entry in ([s[2] for s in msg.known] + _token_matches(msg.norm, msg.index)) if entry["workplace_id"]), None)
    # "recebi do bar exemplo" ou "cancela o bar exemplo" citam o cliente mas pedem outra coisa: sobra palavra além do nome.
    if place and set(_tokens(msg.blank)) <= (_SHIFT_PICK_FILLER | set(_tokens(_norm(place["name"])))):
        return _shift_proposal(msg.state, place, time)
    return None


def _shift_pick(state, time):
    """Pergunta "Em qual trabalho?" com um botão por cliente; o horário fica guardado para a resposta digitada."""
    places = _counter_places(state)
    if not places and any(p.get("name") for p in state.get("workplaces") or []):
        return _result("Seus clientes são de valor fixo: sem turno, o trabalho aguarda o recebimento. "
                       "Para lançar, toque em “Fazer um registro”.", intent="shift_start", options=_START_OPTIONS[:1])
    if not places:
        return _result("Para usar o contador, cadastre o cliente em Empresas e ajustes, dizendo como ele paga.", intent="shift_start")
    draft = {"v": DRAFT_VERSION, "intent": "shift_pick", "time": time, "day": state["date"], "turns": 0, "misses": 0}
    options = [_option(place["name"], f"entrei {time} em {place['name']}") for place in places[:MAX_OPTIONS - 1]] + [_option(OTHER_PLACE, "outro local")]
    return _result(f"Em qual trabalho você entrou às {time}? Toque no cliente ou escreva o nome.", draft=draft, intent="shift_start", options=options)


def _tickets(msg):
    """Totais de comandas fechadas, somente com turno em andamento que paga comissão."""
    text = msg.norm
    named = re.search(r"\bcomandas?\s+(?:n\S*\s*)?(\d+)\s*(?:de|deu|:|=)\s*(?:r\$\s*)?" + _NUM, text)
    cleaned = re.sub(r"comandas?|reais|r\$|fechadas?|[:;]", " ", text)
    cleaned = re.sub(r"\s+e\s+", " ", " " + cleaned + " ").strip()
    values, refs = [], []
    if named and _parse_number(named[2]):
        values, refs = [_parse_number(named[2])], [named[1]]
    elif cleaned and re.fullmatch(r"[\d.,\s]+", cleaned):
        parts = [p for p in re.split(r",\s+|\s+", cleaned.strip(" ,")) if p]
        values = [_parse_number(p.rstrip(",.")) if re.fullmatch(_NUM + r"[,.]?", p) else None for p in parts]
        if not values or None in values or len(values) > 100:
            return None
    else:
        return None
    shift = msg.state.get("active_shift")
    if not shift:
        # Vários totais colados em linhas são comandas mesmo sem a palavra; um número solto pode ser qualquer coisa.
        if "comanda" not in text and not (len(values) >= 2 and "\n" in msg.text.strip()):
            return None
        return _result("Comandas entram num turno em andamento. Registre a chegada antes, por exemplo “entrei 18h10”.", intent="tickets")
    if not shift.get("commission_divisor"):
        return _result("Aqui vale só o valor combinado, sem comissão por comanda.", intent="tickets")
    return _result("Separei os totais das comandas fechadas. Confira antes de somar ao turno; a comissão sai dos totais com serviço.",
                   {"kind": "tickets", "amounts": [_money_str(v) for v in values], "photo_ids": [], "ticket_refs": refs}, intent="tickets")


# ---------------------------------------------------------------- cancelamento

def _cancel_proposal(row, state):
    """Cartão de cancelamento de um lançamento. O cancelamento só acontece na confirmação."""
    shift = state.get("active_shift") or {}
    job = next((j for j in state.get("schedule") or [] if shift.get("agenda_id") and j.get("id") == shift["agenda_id"]), None)
    if job and job.get("entry_id") == row["id"]:
        # Programado da agenda com o turno dela aberto: o painel recusaria (mesma regra de "Não trabalhei"); nenhum cartão é oferecido.
        return _result("O turno deste trabalho está aberto. Encerre o turno antes; se o trabalho não aconteceu, encerre e desfaça o encerramento "
                       "ou cancele o lançamento. Nada foi alterado.", intent="cancel")
    cards = [p for p in state.get("pending_proposals") or [] if p.get("kind") == "cancel_entry" and p.get("entry_id") == row["id"]]
    if any(p.get("entry_revision") == row.get("revision", 0) for p in cards):
        return _result("Já existe um cartão de cancelamento aberto para esse lançamento. Confirme ou toque em Manter.", intent="cancel")
    when = row.get("received_on") or row.get("due_on")
    moment = f"{'recebido em' if row.get('status') == 'received' else 'previsto para'} {_dm(when)}" if when else "sem data"
    reply = f"Encontrei: {row['source']} · {_brl(row['amount_cents'])} · {moment}. Para cancelar, confirme no cartão. O registro continua no histórico."
    # Recebido de um trabalho de turno encerrado: pelas decisões 10 e 11, o valor volta a receber (o dinheiro não entrou), não sai das metas.
    shift_job = row.get("job") and any(r.get("job") == row["job"] and (r.get("shift_detail") or {}).get("ended_at") for r in state.get("ledger") or [])
    # Decisão 12 (trabalho sem turno com parcial), pelo mesmo critério de Operations._restore_partial: o trabalho tem a marca do parcial
    # ou das horas, ou outro lançamento ativo ligado (issue #63).
    partial_job = row.get("job") and (row.get("partial_job") or any(r.get("job") == row["job"] and r["id"] != row["id"] and r.get("status") != "cancelled"
                                                                    for r in state.get("ledger") or []))
    extras = (["Esse valor consta como recebido. Ao cancelar (o dinheiro não entrou), ele volta a receber deste trabalho, com a mesma previsão."] if shift_job or partial_job else
              ["Esse valor consta como recebido; ao cancelar, ele sai das metas."]) if row.get("status") == "received" else []
    if cards:
        # O cartão antigo foi feito antes de o lançamento mudar: ele só pode ser descartado, então sai um novo.
        extras.append("O cartão antigo desse lançamento ficou desatualizado: descarte-o.")
    if row.get("revision"):
        # Ex.: um a-receber antigo que acabou de ser marcado como recebido. O cancelamento não desfaz só essa última ação.
        extras.append("Ele foi alterado depois de criado: cancelar tira o lançamento inteiro, não só a última alteração.")
    for extra in extras:
        if len(reply) + len(extra) + 1 <= REPLY_LIMIT:
            reply += " " + extra
    proposal = {"kind": "cancel_entry", "entry_id": row["id"], "entry_revision": row.get("revision", 0), "source": row["source"],
                "amount_cents": row["amount_cents"], "entry_date": when}
    return _result(reply, proposal, intent="cancel")


def _generic_sources(msg):
    """Empresas apontadas por uma palavra genérica depois de preposição ("do buffet", "da agência")."""
    words = {m[1] for m in re.finditer(r"\b(?:d[aeo]s?|n[ao]s?|com\s+[ao]s?|pr[ao]s?|para\s+[ao]s?)\s+([a-z]+)\b", msg.blank) if m[1] in _GENERIC_NOUNS}
    return [entry for entry in msg.index if entry["tokens"] & words] if words else []


def _cancel_latest(state, source_key=None):
    """Lançamentos ativos em ordem de criação, do mais novo para o mais antigo: é a ordem em que o retrato já vem.

    Sem empresa citada, os importados (que a pessoa não lançou) ficam de fora.
    """
    rows = [r for r in state.get("ledger") or [] if r.get("status") != "cancelled"]
    if source_key:
        return [r for r in rows if _key(r.get("source")) == source_key]
    return [r for r in rows if not str(r.get("request_key") or "").startswith("seed:")]


def _cancel_pick(rows, state, lead, limit=5):
    """Lista numerada, com um botão por lançamento, para a pessoa escolher qual cancelar. O cartão vem depois da escolha."""
    shown = rows[:limit]
    lines = [lead] + [f"{i}) {_entry_line(r)}" for i, r in enumerate(shown, 1)] + ["Qual deles? Responda com o número."]
    draft = {"v": DRAFT_VERSION, "intent": "cancel_pick", "candidates": [r["id"] for r in shown], "day": state["date"], "turns": 0, "misses": 0}
    buttons = []
    for i, r in enumerate(shown, 1):
        # O valor é o que distingue dois lançamentos da mesma empresa: quando o rótulo não cabe, é o nome que encurta.
        head, tail = f"{i}) {_dm(r.get('received_on') or r.get('due_on'))} · ", f" · {_brl(r['amount_cents'])}"
        buttons.append(_option(head + _clip(r["source"], max(8, 60 - len(head) - len(tail))) + tail, str(i)))
    return _result(_fit(lines), draft=draft, intent="cancel_pick", options=buttons)


def _cancel_recent(rows, state, whose=""):
    """"Cancelar o último": com um só lançamento vai direto ao cartão; com mais, a pessoa escolhe entre os três últimos criados."""
    if len(rows) == 1:
        return _cancel_proposal(rows[0], state)
    return _cancel_pick(rows, state, f"Os {min(PICK_LIMIT, len(rows))} últimos lançamentos{whose}:", PICK_LIMIT)


def _cancel_last(state):
    """"Cancela o último", sem mais nada: os últimos lançamentos que a pessoa criou, para ela escolher."""
    rows = _cancel_latest(state)
    if not rows:
        return _result("Não encontrei lançamentos para cancelar.", intent="cancel")
    return _cancel_recent(rows, state)


def _cancel(msg):
    """Localiza o lançamento que a pessoa quer cancelar e devolve o cartão (ou pergunta qual é)."""
    text = msg.blank
    wrong = re.search(r"\blancei errado\b", text)
    about = _CANCEL_OBJECT.search(text) or msg.known or msg.amounts or msg.dates or re.search(r"\btod[oa]s\b|\btudo\b", text)
    if not (wrong or (_CANCEL_VERB.search(text) and about)):
        return None
    # Citar o cancelamento não é pedir: negação, dúvida sobre como fazer e relato de que a empresa cancelou.
    if re.search(r"\bnao\s+(?:(?:quero|queria|vou|precisa|preciso|pode|e pra|era pra)\s+)?(?:cancel|desfaz|desfac|apag|remov|exclu|delet|estorn)", text):
        return _result("Certo, nada foi cancelado.", intent="no_launch")
    if re.match(r"(?:posso|da pra|da para|consigo|tem como|como|sera que)\b", msg.plain) and re.search(r"\b(?:um|algum|qualquer)\s+lancamento\b", text):
        return _result("Pode. Escreva “cancela o último lançamento” ou diga empresa, valor ou data. Mostro o cartão; nada muda até você confirmar.", intent="help")
    if not wrong and not _CANCEL_ASKED.search(text) and _CANCEL_REPORTED.search(text):
        place = msg.known_source()
        name = place["name"] if place else "a empresa"
        return _result(f"Entendi que {name} desmarcou. Nada foi alterado. Se havia trabalho agendado, escreva “cancela o agendamento de {name}”.",
                       intent="no_launch")
    if re.search(r"\btod[oa]s\b|\btudo\b", text):
        return _result("Cancelo um por vez. Escreva “cancela o último lançamento” ou diga empresa, valor ou data.", intent="cancel")
    state, source = msg.state, None
    found = msg.source("place")
    several = found["ambiguous"] if found and found.get("ambiguous") else None
    if found and found.get("known"):
        source = _entry_for(found["name"], msg.index)
    elif found and found.get("name"):
        # Empresa citada que não existe nos registros: nunca cai no último lançamento de outra empresa.
        return _result(f"Não encontrei lançamentos de “{found['name']}”. Nada foi alterado.", intent="cancel")
    elif not several:
        generic = _generic_sources(msg)
        if len(generic) == 1:
            source = generic[0]
        elif generic:
            several = [entry["name"] for entry in generic]
    if several:
        return _result(_clip(f"De qual empresa: {' ou '.join(several[:4])}? Escreva de novo com o nome. Nada foi alterado."), intent="cancel")
    rows = _cancel_latest(state, source["key"] if source else None)
    if source and not rows:
        return _result(f"Não encontrei lançamentos de “{source['name']}”. Nada foi alterado.", intent="cancel")
    amount, _ = _choose_amount(msg.amounts) if msg.amounts else (None, [])
    days = set()
    for token in msg.dates:
        if token["type"] not in ("vague", "sameday"):
            days |= _date_options(token, msg.ref)
    category = _strong_category(text)
    status = ("scheduled" if re.search(r"\bagendamentos?\b|\bagendad[oa]s?\b|\bprogramad[oa]s?\b", text) else
              "pending" if re.search(r"\ba receber\b|\bpendentes?\b", text) else
              "received" if re.search(r"\brecebimentos?\b|\brecebid[oa]s?\b", text) else None)
    named_month = re.search(r"\b(?:de|em|do mes de)\s+(" + _MONTH_ALT + r")\b", text)
    month = f"-{MONTHS.index(named_month[1]) + 1:02d}-" if named_month else None
    if category:
        rows = [r for r in rows if r.get("income_category") == category]
    if amount:
        rows = [r for r in rows if r["amount_cents"] == amount]
    if days:
        rows = [r for r in rows if {r.get("received_on"), r.get("due_on"), r.get("work_on"), str(r.get("created_at") or "")[:10]} & days]
    if status:
        rows = [r for r in rows if r.get("status") == status]
    if month:
        rows = [r for r in rows if any(month in str(r.get(field) or "")[:8] for field in ("received_on", "due_on", "work_on"))]
    filtered = bool(source or amount or days or category or status or month)
    if not rows:
        return _result("Não encontrei um lançamento com esses dados. Nada foi alterado." if filtered else "Não encontrei lançamentos para cancelar.", intent="cancel")
    # "penúltimo", "primeiro" e "os 2 últimos" não são o último: o chat lista e a pessoa escolhe um.
    position = re.search(r"\b(?:ante)?penultim[oa]s?\b|\bprimeir[oa]s?\b|\b(?:\d+|dois|duas|tres)\s+ultim[oa]s\b|\bultim[oa]s\s+(?:\d+|dois|duas|tres)\b|\bultim[oa]s lancamentos\b", text)
    # "da semana passada", "do mês passado": o período não aponta um dia; o chat também lista em vez de supor o último.
    vague = not days and not month and any(token["type"] == "vague" for token in msg.dates)
    if position or vague:
        if len(rows) == 1:
            return _cancel_proposal(rows[0], state)
        return _cancel_pick(rows, state, "Cancelo um lançamento por vez. Os mais recentes:" if position else "Preciso do dia exato para achar esse lançamento. Os mais recentes:")
    if not filtered:
        return _cancel_last(state)
    if len(rows) == 1:
        return _cancel_proposal(rows[0], state)
    if amount or days or month:
        # Valor, dia ou mês ditos e ainda assim mais de um lançamento: a pessoa escolhe qual é.
        return _cancel_pick(rows, state, "Encontrei mais de um lançamento:")
    if source:
        return _cancel_recent(rows, state, f" de {source['name']}")
    return _cancel_pick(rows, state, f"Os {min(PICK_LIMIT, len(rows))} mais recentes com esses dados:", PICK_LIMIT)


# ---------------------------------------------------------------- lançamento: rascunho, perguntas e proposta

def _new_draft(intent, state):
    return {"v": DRAFT_VERSION, "intent": intent, "source": None, "source_known": False, "amount": None, "date": None, "work_date": None,
            "category": None, "missing": [], "asked": None, "day": state["date"], "turns": 0, "misses": 0, "candidates": [],
            "rejected_date": None, "skip_work_date": False, "prep_date": None}


def _copy_draft(draft):
    return {k: (list(v) if isinstance(v, list) else v) for k, v in draft.items()}


def _valid_draft(draft, state):
    """Rascunho ainda utilizável: mesma versão, mesmo dia e poucas trocas de mensagem."""
    if not isinstance(draft, dict) or draft.get("v") != DRAFT_VERSION or draft.get("day") != state["date"]:
        return None
    guided = draft.get("intent") == "guided"
    long_flow = guided or draft.get("intent") == "cadastro"  # Rei 3: o cadastro pelo Rei tem tantas etapas quanto o passo a passo
    if not isinstance(draft.get("turns"), int) or draft["turns"] > (GUIDED_MAX_TURNS if long_flow else MAX_TURNS):
        return None
    if guided:
        if draft.get("step") not in _GUIDED_STEPS or not isinstance(draft.get("misses"), int):
            return None
        return {**_guided_new(state), **_copy_draft(draft)}
    if draft.get("intent") == "cadastro":
        if draft.get("step") not in CADASTRO_STEPS or not isinstance(draft.get("misses"), int):
            return None
        return {**_cadastro_new(state), **_copy_draft(draft)}
    out = _copy_draft(draft)
    out.pop(_LINEAGE, None)
    # Campos da Rei 2 (opcionais, DRAFT_VERSION continua 1): só nos limites do contrato.
    if "trail" in out:
        out["trail"] = _clean_trail(out["trail"])
    if "asked_options" in out:
        out["asked_options"] = _clean_asked_options(out["asked_options"])
    return out


def _launch_intent(msg):
    """Situação do lançamento dita na mensagem: (intenção, pagamento só citado de passagem)."""
    text = msg.blank
    substance = bool(msg.amounts or msg.known or msg.thirteenth or _strong_category(text))
    positive = _NEGATED_RECEIPT.sub(lambda m: " " * len(m[0]), text)  # "ainda não recebi" não é um recebimento
    if _RECEIVED_VERB.search(positive):
        # "recebi ... pelo freela que fiz", "trabalhei ontem e já recebi": o recebimento vence o verbo do trabalho.
        return "received", False
    for intent, clear, everyday, where in (("scheduled", _SCHEDULE_VERB, _SCHEDULE_WEAK, text), ("pending", _PENDING_VERB, _PENDING_WEAK, text),
                                           ("received", None, _RECEIVED_WEAK, positive)):
        if (clear and clear.search(where)) or (substance and everyday.search(where)):
            return intent, False
    if substance and _PAYS_LATER.search(text):
        return "pending", True
    return None, False


def _after_work_verb(msg, token):
    """A data vem depois de "fiz"/"trabalhei", sem um verbo de recebimento no meio: é o dia do trabalho."""
    before = msg.blank[:token["start"]]
    verbs = list(re.finditer(r"\b(?:fiz|trabalhei)\b", before))
    if not verbs:
        return False
    between = before[verbs[-1].end():]
    return not (_RECEIVED_VERB.search(between) or _RECEIVED_WEAK.search(between))


def _apply_dates(d, msg, weak=False, filling=False):
    """Guarda no rascunho as datas da mensagem, conforme a situação (recebido, a receber ou agendado)."""
    intent, used, ref = d["intent"], False, msg.state["date"]
    asked = d.get("asked") if filling else None
    work_days = set()
    for token in msg.dates:
        if token["type"] == "vague":
            d["vague"], used = True, True
            continue
        if token["type"] == "sameday":
            d["pay_same_day"], used = True, True
            continue
        mark, role = token["mark"], token["role"]
        if mark is None and asked in ("date", "work_date"):
            role = "pay" if asked == "date" else "work"
        elif mark is None and d.get("pay_default"):
            role = "pay"
        if intent == "received":
            # Duas datas em um recebimento: a colada ao trabalho é o dia do trabalho; a outra é o dia em que o dinheiro entrou.
            works = mark == "work" or (mark is None and not filling and _after_work_verb(msg, token))
            field, direction = ("work_date" if works else "date"), "past"
        elif intent == "scheduled" and mark == "prep" and asked != "date":
            field, direction = "prep_date", "future"  # "para sexta": dia do trabalho (freelance) ou do pagamento; decide-se com o tipo de renda
        elif role == "pay":
            field, direction = "date", "future"
        else:
            field, direction = "work_date", "future" if intent == "scheduled" else "any" if weak or intent is None else "past"
        day = _resolve(token, msg.ref, direction)
        used = True
        if not day:
            d["bad_date"] = token["text"]
            continue
        iso = day.isoformat()
        d.pop("bad_date", None)
        if intent == "received" and field == "work_date":
            d["work_date"] = iso  # trabalho ainda por vir é pagamento antecipado: o dia acha o lançamento agendado desse trabalho
            continue
        d.pop("vague", None)
        if intent == "received" and iso > ref:
            d["date"], d["rejected_date"] = None, iso
            continue
        d[field] = iso
        if field == "date":
            d["rejected_date"] = None
            d.pop("no_forecast", None)
        if field == "work_date":
            work_days.add(iso)
        if token.get("multi") or len(work_days) > 1:
            d["multi_day"] = True
    return used


def _apply_message(d, msg, weak=False, filling=False):
    """Preenche o rascunho com tudo o que a mensagem trouxer. Devolve True se algo foi aproveitado."""
    asked, answer = (d.get("asked") if filling else None), msg.plain.strip(" .!")
    short_answer = asked == "source" and len(msg.plain) <= 60 and len(msg.plain.split()) <= 6
    whole = short_answer and not re.search(r"\d", msg.plain) and not _launch_intent(msg)[0] and not _guided_reserved(msg.plain)
    found = msg.source("place" if d["intent"] in ("pending", "scheduled") else "from", whole=whole)
    # Nome de empresa nova ("Restaurante Extra", "Bar do Freela"): as palavras do nome não dizem o tipo de renda nem a que a data se refere.
    name_span = found.get("span") if found else None
    blank = _blank(msg.blank, [name_span]) if name_span else msg.blank
    if name_span:
        _mark_dates(msg.dates, _blank(msg.context, [name_span], "#"))
    used = _apply_dates(d, msg, weak, filling)
    bare = re.fullmatch(r"(?:dia\s+)?(\d{1,2})(?:[.\-](\d{1,2}))?", answer)
    if asked in ("date", "work_date") and bare and not msg.dates and 1 <= int(bare[1]) <= 31:
        # Resposta à pergunta da data: "30", "30." e "20.12" são dias, não valores.
        fake = _Message(f"{bare[1]}/{bare[2]}" if bare[2] else "dia " + bare[1], msg.state)
        return _apply_dates(d, fake, weak, filling)
    if short_answer and d.get("amount") and not msg.dates and not msg.known and not _token_matches(msg.norm, msg.index) \
            and re.fullmatch(r"[a-z][a-z0-9+&' -]*\s\d{1,4}", answer) and answer.split()[0] not in _NOT_SOURCE | _NOT_A_NAME \
            and not _not_name_start(answer, 0):
        # "Studio 54" como resposta a "De qual empresa?": o número faz parte do nome e o valor já anotado fica como está.
        d["source"], d["source_known"], d["candidates"] = _display(msg.text, 0, len(msg.text)), False, []
        d.pop("source_guess", None)
        return True
    absorbed = found.get("absorbed") if found else None
    amounts = [a for a in msg.amounts if (a[1], a[2]) != absorbed]
    if msg.unit and not absorbed:
        d["amount"], d["amount_options"], d["unit_hint"], used = None, [], msg.unit, True
    elif amounts and not (asked in ("date", "work_date") and d.get("amount") and not any(a[3] for a in amounts)):
        # Com a data em aberto, um número solto não troca o valor já anotado: só "R$ 30", "30 reais" ou "30,00" trocam.
        amount, options = _choose_amount(amounts)
        d["amount"] = _money_str(amount) if amount else None
        d["amount_options"] = options
        d.pop("unit_hint", None)
        used = True
    if d.get("amount"):
        d.pop("spoken", None)
    else:
        # Valor por extenso sem palavra de dinheiro ("trezentos e vinte"): não vira lançamento, vira o botão "R$ 320,00" na pergunta.
        hints = [h for h in msg.spoken if not (name_span and h[1] < name_span[1] and h[2] > name_span[0])]
        spoken = [h[0] for h in hints]
        if _spoken_pair(hints, msg.blank):
            # Decisão do dono (30/12/2026): dois números por extenso lado a lado ("duzentos reais e cinquenta", "duzentos
            # cinquenta reais") ganham o botão da soma antes das partes. O botão só responde a pergunta; o cartão pede confirmação.
            spoken = [hints[0][0] + hints[1][0]] + spoken
        if spoken:
            d["spoken"], used = list(dict.fromkeys(spoken))[:3], True
    if found and found.get("name") and not found.get("known"):
        # Rei 3 (D9, A4): nome novo que é apelido conhecido vira o nome dele; parecido com um conhecido vira a pergunta
        # "Você quis dizer…?" (o aproximado nunca vai direto ao cartão).
        found, asks = _named_source(d, found, msg)
        used = used or asks
    if found and found.get("ambiguous"):
        d["candidates"], used = found["ambiguous"][:4], True
    elif found:
        d["source"], d["source_known"], d["candidates"], used = found["name"], found["known"], [], True
        d.pop("source_guess", None)
    category = "salary" if msg.thirteenth else _strong_category(blank)
    if category:
        d["category"], used = category, True
    if not (found and found.get("name")) and _unknown_name_after_type(blank, msg.text):
        d["named_unknown"] = True  # conversa-r1-02: a frase diz um nome que não é cadastro nem histórico; nada é presumido
    elif not d.get("weak_category") and _weak_category(blank):
        d["weak_category"] = _weak_category(blank)
    return used


def _category_of(d, index):
    """Tipo de renda: o que foi dito, depois o histórico ativo da empresa. Sem isso, o chat pergunta.

    Cliente cadastrado vale pelo tipo do cadastro. Empresa nova, só com lançamentos cancelados ou só da agenda não tem tipo
    presumido: uma pista ("adiantamento", o tipo do lançamento cancelado) entra apenas como sugestão na pergunta.
    """
    if d.get("category"):
        return d["category"]
    entry = _entry_for(d["source"], index) if d.get("source") else None
    if entry:
        return entry["category"] or (entry["place_category"] if entry["workplace_id"] else None)
    return None


_CATEGORY_NAMES = frozenset("""passado passada inteiro inteira todo toda certinho atrasado atrasada adiantado adiantada mensal cheio cheia
 integral liquido liquida bruto bruta completo completa base atual desse deste dessa desta normal referente hj quinto finalmente entregue
 combinado combinada certo certa""".split())
_BUSINESS_NOUNS = frozenset("loja lojas padaria pizzaria lanchonete mercado clinica studio estudio escritorio hotel cafe cafeteria academia escola".split())
_AFTER_TYPE = re.compile(r"\b(?:projetos?|salarios?|freelas?|freelances?)\s+((?:do|da|de|dos|das|no|na|pro|pra|para|pelo|pela)\s+)?(?:(?:o|a)\s+)?([a-z][a-z0-9]+)")


def _unknown_name_after_type(blank, text=None):
    """"recebi 30 mil projeto Studio Exemplo", "salário da empresa exemplo": depois da palavra de tipo vem um nome que o Rei não
    conhece. Datas, meses e palavras do próprio chat não contam ("salário de dezembro", "projeto que fiz"). O trecho precisa parecer
    nome: vem depois de uma ligação de origem ("da", "do", "de", "no"...), com maiúscula no texto ou com outra palavra de nome logo
    depois ("projeto studio exemplo"); "salário cheio", "salário integral" ou "projeto entregue" não são nome, e a única origem do
    tipo continua valendo (dados-r2-02, conversa-r2-10)."""
    def plain_word(word):
        return word not in _COMMON | _NOT_SOURCE | _NOT_COMPANY | _CATEGORY_NAMES | _CAD_LINK | _CAD_ARTICLES and len(word) > 1 \
            and word not in ("no", "na", "nos", "nas", "em", "pra", "pro", "para", "pelo", "pela", "e", "mais", "meu", "minha", "sem", "com")

    for m in _AFTER_TYPE.finditer(blank):
        if not plain_word(m[2]) or _not_name_start(blank, m.start(2)):
            continue
        following = re.match(r"\s+([a-z][a-z0-9]+)\b", blank[m.end(2):])
        if m[1] or text is None or text[m.start(2):m.start(2) + 1].isupper() or (following and plain_word(following[1])) \
                or m[2] in _GENERIC_NOUNS | _BUSINESS_NOUNS:
            return True
    return False


def _guess_source(d, index):
    """Sem empresa citada e com salário ou projeto: usa a única empresa que tem esse tipo no histórico."""
    if d.get("source") or d.get("category") not in ("salary", "project") or d.get("named_unknown"):
        return
    same = [e for e in index if e["category"] == d["category"] and e["has_rows"]]
    if len(same) == 1:
        d["source"], d["source_known"], d["source_guess"] = same[0]["name"], True, True


def _missing_fields(d, category):
    """Campos que ainda faltam, na ordem em que serão perguntados."""
    intent, missing = d["intent"], []
    if not d.get("source"):
        missing.append("source")
    if not d.get("amount"):
        missing.append("amount")
    if intent is None:
        return missing + ["done" if d.get("ask_done") else "intent"]
    if not category and d.get("source"):
        missing.append("category")  # sem empresa ainda não dá para saber: o histórico dela pode responder
    if intent == "received":
        if not d.get("date") and (d.get("rejected_date") or d.get("vague") or d.get("ask_date")):
            missing.append("date")  # "semana passada" ou "em novembro" não é hoje: o chat pergunta o dia
    elif intent == "pending":
        if category == "freelance" and not d.get("work_date") and not d.get("skip_work_date"):
            missing.append("work_date")
        if not d.get("date"):
            missing.append("date")
    elif intent == "scheduled":
        if category == "freelance" and not d.get("work_date"):
            missing.append("work_date")
        elif not d.get("date") and not d.get("work_date") and not d.get("prep_date"):
            missing.append("date")
    return missing


def _question(d, field, index=(), ref=None):
    """Pergunta de um campo que falta."""
    ref = ref or d.get("day")
    if field == "source":
        if d.get("maybe"):
            return f"Já existe “{d['maybe']['known']}”. É ela ou uma {_place_word(d)} nova, “{d['maybe']['typed']}”?"
        if d.get("typing_source"):
            avoid = f" Use um nome diferente de “{d['avoid']}”." if d.get("avoid") else ""
            return f"Qual o nome d{'o' if d.get('category') == 'project' else 'a'} {_place_word(d)}?{avoid}"
        return "Qual delas: " + " ou ".join(d["candidates"]) + "?" if d.get("candidates") else "De qual empresa?"
    if field in ("mode", "rate", "term", "type_conflict"):
        return _terms_question(d, field, ref)
    if field == "approx":
        return _approx_question(d)
    if field == "amount" and d.get("commission"):
        base, extra = d["commission"]
        return f"Os {_brl(extra)} de comissão estão dentro dos {_brl(base)}?"
    if field == "amount":
        options = d.get("amount_options") or []
        if d.get("unit_hint"):
            unit, count = d["unit_hint"]
            total = f" Se forem {count} × {_brl(unit)}, responda {_brl(unit * count)}." if count else ""
            return f"{_brl(unit)} parece ser o valor de cada um. Qual o total?{total}"
        if len(options) > 1:
            return (f"Vi mais de um valor ({' e '.join(_brl(v) for v in options[:3])}). Qual é o valor do lançamento? "
                    f"Se for a soma, responda {_brl(sum(options))}.")
        return "Qual o valor?"
    if field == "intent":
        return _intent_question(d, ref)
    if field == "done":
        return "Esse trabalho já foi feito ou ainda vai acontecer?"
    if field == "category":
        if not d.get("source"):
            return "Esse valor é Salário, Projeto ou Freelance?"
        entry = _entry_for(d["source"], index)
        if not entry:
            hint = f" Parece {CATEGORY_LABELS[d['weak_category']]}." if d.get("weak_category") else ""
            return f"Primeira vez que vejo “{d['source']}”.{hint} É Salário, Projeto ou Freelance?"
        hint = f" O último, cancelado, era {CATEGORY_LABELS[entry['cancelled_category']]}." if entry.get("cancelled_category") in CATEGORY_LABELS else ""
        return f"Sem lançamento ativo de “{d['source']}” para saber o tipo de renda.{hint} É Salário, Projeto ou Freelance?"
    exact = " Preciso do dia exato, como 28/12." if d.get("vague") else ""
    if field == "work_date":
        return ("Qual o dia do trabalho?" if d["intent"] == "scheduled" else "Em que dia foi o trabalho? (ou “pular”)") + exact
    if d["intent"] == "received":
        if not d.get("rejected_date"):
            return "Em que dia o dinheiro entrou?" + exact
        return (f"Recebimento não pode ter data futura ({_day(d['rejected_date'], ref)}). Diga o dia em que o dinheiro entrou, "
                "ou responda “agendar” para deixar programado.")
    if d["intent"] == "scheduled":
        return "Qual a data prevista do pagamento?" + exact
    return ("Preciso do dia exato do pagamento, como 28/12. Se não souber, responda “não sei”." if d.get("vague")
            else "Quando pagam? Se não souber, responda “não sei”.")


def _question_options(field):
    """Botões das perguntas que têm respostas fechadas. As demais (empresa, valor, data) a pessoa digita."""
    if field == "category":
        return _options("Salário", "Projeto", "Freelance")
    if field == "intent":
        return [_option("Já recebi", "já recebi"), _option("Vou receber depois", "vou receber depois"), _option("É um trabalho agendado", "trabalho agendado")]
    if field == "done":
        return [_option("Já foi feito", "já foi feito"), _option("Ainda vai acontecer", "ainda vai acontecer")]
    return []


ASKED_OPTION_LIMIT = 40  # rótulo e valor de cada botão gravado no rascunho (asked_options, contrato 2.4)
TRAIL_LIMIT = 5  # passos guardados para o "voltar" (contrato 2.4)
AMOUNT_BUTTONS = 3  # valores recentes da empresa na pergunta do valor
_OTHER_AMOUNT = re.compile(r"(?:(?:e |eh |foi |um |uma )?outro valor|outro|outra quantia)")
_DATE_BUTTONS = {"past": (("Hoje", 0), ("Ontem", -1), ("Anteontem", -2)), "future": (("Hoje", 0), ("Amanhã", 1), ("Depois de amanhã", 2))}


def _known_companies(d, state, index):
    """Empresas para os botões de "De qual empresa?": as candidatas da dúvida ou as já usadas (do tipo de renda, se dito)."""
    if d.get("candidates"):
        return list(d["candidates"])[:MAX_OPTIONS]
    category = d.get("category")
    if category:
        names = _guided_companies(category, state, index)
    else:
        names, seen = [], set()
        for name in [r.get("source") for r in state.get("ledger") or [] if r.get("status") != "cancelled"] + \
                    [p.get("name") for p in state.get("workplaces") or []]:
            key = _key(name)
            if key and key not in seen and key not in _PLACEHOLDER_PLACES:
                seen.add(key)
                names.append(str(name).strip())
    return names[:MAX_OPTIONS]


_SPOKEN_GAP = re.compile(r"\s+(?:e\s+)?")


def _spoken_pair(hints, text):
    """Exatamente dois valores por extenso sem marca, um logo depois do outro (só espaço ou " e " entre eles): a ambiguidade
    "dez reais e cinquenta", "mil reais e duzentos", "duzentos cinquenta reais". Números longe um do outro não contam."""
    if len(hints) != 2:
        return False
    (_, _, end), (_, start, _) = hints[0][:3], hints[1][:3]
    return start > end and bool(_SPOKEN_GAP.fullmatch(text[end:start]))


def _recent_amounts(d, state):
    """Até três valores distintos e recentes daquela empresa (lançamentos ativos, do mais recente) e o valor fixo do cadastro."""
    if not d.get("source"):
        return []
    key, values = _key(d["source"]), []
    place = next((p for p in state.get("workplaces") or [] if _key(p.get("name")) == key), None)
    if place and place.get("mode") == "fixed" and isinstance(place.get("amount_cents"), int) and place["amount_cents"] > 0:
        values.append(place["amount_cents"])
    for row in state.get("ledger") or []:
        if row.get("status") != "cancelled" and _key(row.get("source")) == key and isinstance(row.get("amount_cents"), int) and row["amount_cents"] > 0:
            values.append(row["amount_cents"])
    return list(dict.fromkeys(values))[:AMOUNT_BUTTONS]


def _date_direction(d, field):
    """Datas que fazem sentido nos botões: recebimento e trabalho já feito olham para trás; pagamento e agenda, para a frente."""
    if d.get("intent") == "received" or (field == "work_date" and d.get("intent") == "pending"):
        return "past"
    return "future"


def _date_buttons(d, field, ref):
    """"Hoje (29/12)", "Amanhã (30/12)": o valor é a data absoluta ("30/12"), para a resposta não mudar depois da meia-noite."""
    today = date.fromisoformat(ref)
    days = [(label, today + timedelta(days=shift)) for label, shift in _DATE_BUTTONS[_date_direction(d, field)]]
    return [_option(f"{label} ({day.strftime('%d/%m')})", day.strftime("%d/%m")) for label, day in days]


def _draft_options(d, field, msg):
    """Botões da pergunta em aberto (Rei 2): empresas, valores e datas, além dos de resposta fechada."""
    state = msg.state
    if field == "source":
        # Pedido 1: "Outra empresa" é sempre o último botão (até 7 nomes); depois dele, o Rei só espera o nome digitado.
        if d.get("maybe"):
            return [_option(d["maybe"]["known"]), _option("Empresa nova", "empresa nova")]
        return [] if d.get("typing_source") else _with_other(_known_companies(d, state, msg.index), d)
    if field in ("mode", "rate", "term", "type_conflict"):
        return _terms_options(d, field)
    if field == "approx":
        return _approx_options(d)
    if field == "intent":
        return _intent_options(d, state["date"])
    if field == "amount" and d.get("commission"):
        base, extra = d["commission"]
        return [_option(f"Sim, {_brl(base)} no total", _brl(base)), _option(f"Não, {_brl(base + extra)} no total", _brl(base + extra))]
    if field == "amount":
        if d.get("unit_hint"):
            return []
        values = list(d.get("amount_options") or [])[:AMOUNT_BUTTONS]
        if len(values) > 1:
            values.append(sum(d["amount_options"]))
        values += list(d.get("spoken") or []) + _recent_amounts(d, state)
        buttons = [_option(_brl(v)) for v in dict.fromkeys(v for v in values if isinstance(v, int) and v > 0)]
        buttons = _habit_first(_amount_habit(d, state), buttons)  # Rei 3 (D10, D3): valor de costume ou do cadastro primeiro
        return buttons[:MAX_OPTIONS - 1] + [_option("Outro valor", "outro valor")]
    if field in ("date", "work_date"):
        if d.get("rejected_date"):
            return _date_buttons(d, field, state["date"]) + [_option("Agendar", "agendar")]
        return _habit_first(_date_habit(d, field, state) if field == "date" else None, _date_buttons(d, field, state["date"]))
    return _question_options(field)


def _recap(d, ref=None):
    """O que o chat já guardou do lançamento, para a pessoa ver que foi lembrado."""
    parts = [d["source"]] if d.get("source") else []
    if d.get("amount"):
        parts.append(_brl(_parse_number(d["amount"]) or 0))
    if d.get("work_date"):
        parts.append(("trabalho em " if d["intent"] else "") + _day(d["work_date"], ref))
    if d.get("prep_date"):
        parts.append("para " + _day(d["prep_date"], ref))
    if d.get("date"):
        # Sem a situação ainda (Rei 3, "incluir ..., recebimento amanhã"), a data marcada como de pagamento não é "recebido".
        label = "pagamento em " if d["intent"] in (None, "pending", "scheduled") and (d["intent"] or d.get("work_date")) else \
            "recebido em " if d.get("work_date") else ""
        parts.append(label + _day(d["date"], ref))
    return "Anotei: " + " · ".join(parts) + ". " if parts else ""


def _matching_open_rows(d, state):
    """Pagamentos em aberto que esse recebimento pode estar quitando: mesma empresa e mesmo valor.

    Se a pessoa disse o dia do trabalho, um lançamento de outro dia de trabalho não é o mesmo.
    """
    key, cents, work = _key(d["source"]), _parse_number(d["amount"]), d.get("work_date")
    return [r for r in _rows(state, ("pending", "scheduled")) if _key(r.get("source")) == key and r["amount_cents"] == cents
            and not (work and r.get("work_on") and r["work_on"] != work)]


def _same_day_rows(d, state, category=None):
    """Lançamentos ativos (recebidos, a receber ou programados) do mesmo cliente, tipo e dia de trabalho: a mesma regra do servidor
    (``Operations._same_day_entries``), que pergunta na confirmação."""
    if not d.get("work_date"):
        return []
    # O turno que atravessa a meia-noite é candidato também no dia em que terminou, como no servidor.
    ended = lambda r: ((r.get("shift_detail") or {}).get("ended_at") or "")[:10]
    active = _rows(state, ("received", "pending", "scheduled"))
    found = [r for r in active if _key(r.get("source")) == _key(d["source"])
             and d["work_date"] in (r.get("work_on"), ended(r)) and (category is None or (r.get("income_category") or "freelance") == category)]
    # O trabalho inteiro: os outros lançamentos ativos do mesmo trabalho (a base de um turno que terminou no dia seguinte, o restante).
    jobs = {r.get("job") for r in found if r.get("job")}
    ids = {r["id"] for r in found}
    return found + [r for r in active if r.get("job") in jobs and r["id"] not in ids]


def _agenda_entry_elsewhere(d, state):
    """Lançamento ativo ligado ao trabalho da agenda desse cliente e dia, mas com outro dia de trabalho (editado depois) ou sem ele: o
    servidor não pergunta sobre ele, e outro lançamento contaria o trabalho duas vezes. Devolve o lançamento ou None."""
    if not d.get("work_date"):
        return None
    linked = {job.get("entry_id") for job in state.get("schedule") or [] if job.get("entry_id") and job.get("date") == d["work_date"]
              and _key(job.get("place")) == _key(d["source"]) and job.get("state") in ("confirmed", "worked")}
    return next((r for r in _rows(state, ("received", "pending", "scheduled")) if r.get("id") in linked and r.get("work_on") != d["work_date"]), None)


def _status_parts(rows):
    """"R$ 100,00 a receber e R$ 250,00 programados": o total em aberto separado por situação."""
    sums = {}
    for row in rows:
        sums[row["status"]] = sums.get(row["status"], 0) + row["amount_cents"]
    names = {"pending": "a receber", "scheduled": "programados", "received": "recebidos"}
    return " e ".join(f"{_brl(sums[k])} {names[k]}" for k in ("pending", "scheduled", "received") if k in sums)


def _same_day_note(rows, work_date, ref):
    """Aviso no cartão: o que já existe no dia e que a confirmação pergunta se é o mesmo trabalho. Conta trabalhos, não lançamentos: a base
    e a diferença de um turno são um trabalho só, com o total dele."""
    situation = {"received": "recebido", "pending": "a receber", "scheduled": "programado"}
    jobs = {}
    for row in rows:
        jobs.setdefault(row.get("job") or row["id"], []).append(row)
    if len(jobs) == 1:
        parts = next(iter(jobs.values()))
        if len(parts) == 1:
            what = f"{_brl(parts[0]['amount_cents'])} de {parts[0]['source']} ({situation.get(parts[0]['status'], parts[0]['status'])})"
        else:
            sums = {}
            for row in parts:
                sums[row["status"]] = sums.get(row["status"], 0) + row["amount_cents"]
            detail = " e ".join(f"{_brl(v)} {situation.get(k, k)}{'s' if k == 'received' else ''}" for k, v in sorted(sums.items()))
            what = f"{_brl(sum(sums.values()))} de {parts[0]['source']} ({detail})"
        return f"Já existe {what} no trabalho de {_day(work_date, ref)}. Na confirmação, o painel pergunta se é o mesmo trabalho; “Não” registra outro."
    return (f"Já existem {len(jobs)} trabalhos de {rows[0]['source']} em {_day(work_date, ref)}. Na confirmação, o painel pergunta se "
            "algum é o mesmo trabalho; “Não” registra outro.")


def _open_twin(d, state):
    """Lançamento em aberto que já registra esse trabalho: mesma empresa e mesmo dia de trabalho (ou mesmo valor e previsão)."""
    key, cents = _key(d["source"]), _parse_number(d["amount"])
    for row in _rows(state, ("pending", "scheduled")):
        if _key(row.get("source")) != key:
            continue
        if (d.get("work_date") and row.get("work_on") == d["work_date"]) or \
                (not d.get("work_date") and row["amount_cents"] == cents and row.get("due_on") == d.get("date")):
            return row
    return None


def _same_card(proposal, state):
    """Já existe um cartão aberto igual a essa proposta (mesma mensagem enviada duas vezes)."""
    for card in state.get("pending_proposals") or []:
        if card.get("kind") != proposal["kind"]:
            continue
        if proposal["kind"] == "receive":
            if card.get("entry_id") == proposal["entry_id"]:
                return True
        elif (_key(card.get("source")) == _key(proposal["source"]) and card.get("date") == proposal["date"] and card.get("work_date") == proposal.get("work_date")
              and [_parse_number(str(v)) for v in card.get("amounts") or []] == [_parse_number(v) for v in proposal["amounts"]]):
            return True
    return False


def _propose(reply, notes, proposal, d, msg, intent):
    """Fecha o lançamento com o cartão, a não ser que já exista um cartão igual esperando confirmação."""
    ref = msg.state["date"]
    if _same_card(proposal, msg.state):
        what = "esse recebimento" if proposal["kind"] in ("payment", "receive") else "esse lançamento"
        return _result(f"Já existe um cartão aberto para {what}. Confirme ou descarte o que já está na conversa; não criei outro.", intent="register_duplicate")
    dated = [(label, proposal.get(field)) for field, label in (("work_date", "trabalho"), ("date", "recebimento" if proposal["kind"] in ("payment", "receive") else "pagamento"))]
    other_year = [f"{label} em {_dmy(value)}" for label, value in dated if value and value[:4] != ref[:4]]
    if other_year:
        notes = notes + ["Confira o ano: " + ", ".join(other_year) + "."]
    return _result(_fit([reply] + notes), proposal, intent=intent)


def _job_uses_shift(job, state):
    """O trabalho da agenda usa turno: foi lançado por hora e o cliente continua por hora (issue #45).

    A forma do trabalho é a regra única do servidor (``pay_mode`` no retrato, ``_job_pay_mode``); sem ela, o cadastro atual.
    """
    place = next((p for p in state.get("workplaces") or [] if p.get("id") and p.get("id") == job.get("workplace_id")), None)
    if place is None:
        place = next((p for p in state.get("workplaces") or [] if _key(p.get("name")) == _key(job.get("place"))), None)
    mode = job.get("pay_mode") or (place or {}).get("mode")
    return mode == "hourly" and (place or {}).get("mode") == "hourly"


def _agenda_waiting(d, state, category):
    """O trabalho confirmado da agenda desse local e dia (o recebimento adiantado é ligado a ele na confirmação), ou None."""
    if category != "freelance" or not d.get("work_date"):
        return None
    return next((job for job in state.get("schedule") or [] if job.get("state") == "confirmed" and job.get("date") == d["work_date"]
                 and _key(job.get("place")) == _key(d["source"])), None)


def _evaluate_base(d, msg):
    """Decide o próximo passo do lançamento: perguntar o que falta ou montar a proposta. (Rei 3: ``_evaluate`` envolve esta
    função com o nome aproximado, o apelido, a cópia de outro dia e o prazo de costume.)"""
    state, ref = msg.state, msg.state["date"]
    _guess_source(d, msg.index)
    category = _category_of(d, msg.index)
    if d.get("prep_date") and (category or d["intent"] != "scheduled"):
        # "agendar ... para sexta": em freelance é o dia do trabalho; em salário e projeto, o dia do pagamento.
        if d["intent"] == "scheduled" and category == "freelance" and not d.get("work_date"):
            d["work_date"] = d["prep_date"]
        elif not d.get("date"):
            d["date"] = d["prep_date"]
        d["prep_date"] = None
    if d["intent"] == "scheduled" and category in ("salary", "project") and d.get("work_date") and not d.get("date"):
        d["date"], d["work_date"] = d["work_date"], None  # salário e projeto não têm dia de trabalho: a data dita é a do pagamento
    if d["intent"] == "pending" and d.get("work_date") and d["work_date"] > ref:
        d["intent"] = "scheduled"
    elif d["intent"] == "scheduled" and d.get("work_date") and d["work_date"] <= ref and not (d.get("chosen") and d["work_date"] == ref):
        d["intent"] = "pending"  # no passo a passo, "trabalho futuro" de hoje continua agendado: a pessoa escolheu a situação
    intent = d["intent"]
    if d.get("pay_same_day") and d.get("work_date") and not d.get("date"):
        d["date"] = d["work_date"]
    # Recebido antes do dia do trabalho (pagamento antecipado): o dia do trabalho continua valendo para achar o lançamento
    # agendado desse trabalho; ele só não vai para um recebimento novo, que não pode ter trabalho depois do pagamento.
    conflict = _type_conflict(d, msg.index, state)
    if conflict:
        # C6: o tipo dito na frase não é o do nome (cadastro ou histórico). Nunca vira outro tipo em silêncio: o Rei pergunta.
        where, other = conflict
        d["conflict"], d["missing"], d["asked"] = {"category": other, "where": where}, ["type_conflict"], "type_conflict"
        lead = (f"“{d['source']}” está cadastrado como {CATEGORY_LABELS[other]}. É a mesma?" if where == "cadastro" else
                _terms_question(d, "type_conflict", ref))
        return _result(_clip(lead), draft=d, intent="register_incomplete", options=_terms_options(d, "type_conflict"))
    missing = _missing_fields(d, category)
    terms = _terms_field(d, category, msg.index) if not d.get("bad_date") else None
    if terms:
        # Pedido 1 e D2: empresa nova de freelance ou projeto passa pela forma, pelo valor e pelo prazo antes do cartão.
        missing.insert(len([m for m in missing if m in ("source", "amount", "category")]), terms)
    if d.get("bad_date"):
        # Data impossível (31/02): avisa e mantém o rascunho, em vez de supor um dia.
        if not missing:
            missing = ["date"]
        d["missing"], d["asked"] = missing, missing[0]
        return _result(f"Não reconheci a data {d.pop('bad_date')}. Escreva como 20/12.", draft=d, intent="register_incomplete",
                       options=_draft_options(d, missing[0], msg))
    if missing:
        d["missing"], d["asked"] = missing, missing[0]
        recap = "" if (missing[0] == "date" and intent == "received") or missing[0] == "category" else _recap(d, ref)
        return _result(_clip(recap + _question(d, missing[0], msg.index, ref)), draft=d, intent="register_incomplete", options=_draft_options(d, missing[0], msg))
    notes = []
    if isinstance(d.get("note_known"), list) and len(d["note_known"]) == 2:
        name, registered = d["note_known"]  # fica no rascunho até o cartão (a pergunta "é do trabalho de DD/MM?" vem antes)
        notes.append(f"“{name}” já está cadastrado; usei o cadastro." if registered else f"“{name}” já está no histórico; usei esse nome.")
    if d.get("source_guess"):
        notes.append(f"Usei {d['source']}, única origem de {CATEGORY_LABELS[category]} no histórico. Se for outra, toque em Corrigir.")
    if d.get("multi_day"):
        notes.append(f"Usei o último dia citado ({_dm(d['work_date'] or d['date'])}).")
    base = {"source": d["source"], "amounts": [d["amount"]], "income_category": category}
    if d.get("commission"):
        notes.append(f"Comissão de {_brl(d['commission'][1])} incluída no total.")
    if d.get("new_mode") and category in ("freelance", "project") and _is_new_source(d, msg.index):
        # Pedido 1 e D2: o cadastro da empresa nova vai no cartão e só é gravado na confirmação, junto com o lançamento.
        place = {"mode": d["new_mode"], "amount": d.get("new_rate") or "0.00"}
        if d.get("new_term") is not None:
            place["payment_days"] = int(d["new_term"])
        base["new_workplace"] = place
        notes.append(_terms_note(d, category, _parse_number(d["amount"]) or 0))
    elsewhere = None if _same_day_rows(d, state, category) else _agenda_entry_elsewhere(d, state)
    if elsewhere:
        # O trabalho da agenda desse dia já tem lançamento, com outro dia de trabalho: o painel não teria como perguntar.
        state_label = {"received": "recebido", "pending": "a receber", "scheduled": "programado"}.get(elsewhere["status"], elsewhere["status"])
        where = f"com o trabalho em {_day(elsewhere['work_on'], ref)}" if elsewhere.get("work_on") else "sem o dia do trabalho"
        return _result(_clip(f"O trabalho de {_day(d['work_date'], ref)} da agenda de {elsewhere['source']} já tem lançamento ({_brl(elsewhere['amount_cents'])}, "
                             f"{state_label}, {where}). Com dias diferentes não dá para perguntar se é o mesmo trabalho; não criei outro. "
                             "Mesmo trabalho: corrija o dia em Registros. Outro: use “Registrar freelance”."),
                       intent="register_duplicate")
    cents = _parse_number(d["amount"])
    if intent == "received":
        day = d.get("date") or ref
        if not d.get("date"):
            notes.append(f"Usei a data de hoje ({_dm(ref)}). Se foi outro dia, toque em Corrigir.")
        # O valor igual na lista de a receber identifica o lançamento quando não há dia do trabalho para o painel perguntar: sem o dia
        # dito, ou com o dia dito e um lançamento em aberto sem dia (lançado sem data do trabalho). O cartão confirma esse recebimento.
        matches = [] if _same_day_rows(d, state, category) else [r for r in _matching_open_rows(d, state) if not d.get("work_date") or not r.get("work_on")]
        if state.get(_DUE_HINT_KEY):
            # Botão [Já recebi] do bom dia (J01): a data prevista lembrada escolhe a linha entre as de mesmo valor (valor fixo). Sem
            # linha nessa data (o lembrado já foi recebido em outro aparelho ou mudou), nada é proposto: outro lançamento de mesmo
            # valor, ou um recebimento novo, contaria o mesmo pagamento duas vezes.
            hinted = [r for r in matches if r.get("due_on") and _day(r["due_on"], ref) == state[_DUE_HINT_KEY]]
            if not hinted and len(matches) <= 1:
                return _result(f"O pagamento lembrado, previsto para {state[_DUE_HINT_KEY]}, não está mais a receber com esse valor: ele já foi "
                               "registrado ou mudou. Nada foi lançado. Confira em “Esperando você”.", intent="register_received")
            matches = hinted or matches
        if matches:
            if len(matches) == 1:
                return _propose("Achei esse valor nos pagamentos a receber. Confira para registrar a entrada sem duplicar.", notes,
                                {"kind": "receive", "entry_id": matches[0]["id"], "date": day}, d, msg, "register_received")
            return _result("Há mais de um pagamento com esse valor. Escolha o certo na lista de recebimentos.", intent="register_received")
        job = [r for r in _rows(state, ("pending", "scheduled")) if r["id"] in (d.get("job_rows") or [])]
        if job and len(job) == len(d["job_rows"]):
            # Decisão 8: "Sim, desse trabalho" é recebimento sobre o que está em aberto, igual à tela. Menor é parcial (o resto continua a
            # receber, ligado ao mesmo trabalho); maior vale o que entrou. O cartão diz o resultado antes da confirmação.
            open_cents = sum(r["amount_cents"] for r in job)
            work = _day(job[0]["work_on"], ref)
            if cents < open_cents:
                effect = f"{_brl(cents)} recebidos, {_brl(open_cents - cents)} continuam a receber, no mesmo trabalho."
            elif cents > open_cents:
                effect = f"{_brl(cents)} recebidos (eram {_brl(open_cents)} a receber); nada fica a receber."
            else:
                effect = f"{_brl(cents)} recebidos; nada fica a receber."
            if len(job) == 1:
                return _propose(f"Parcial do trabalho de {work} ({job[0]['source']}): {effect}" if cents < open_cents else
                                f"Trabalho de {work} ({job[0]['source']}): {effect}", notes,
                                {"kind": "receive", "entry_id": job[0]["id"], "date": day, "amounts": [d["amount"]]}, d, msg, "register_received")
            # Mais de um lançamento em aberto no dia (a base e a diferença do turno, ou dois trabalhos): o cartão leva o dia, e a confirmação
            # pergunta "É o mesmo trabalho?" com o resultado de cada um (o chat não sabe se são um trabalho só, então não soma por conta própria).
        if not d.get("work_date") and not d.get("other_job") and not d.get("guided_flow"):
            # "recebi 150 da A+" (sem data, "hoje", "ontem" ou "dia 11/12": a data dita é a do recebimento): com um único trabalho em aberto desse cliente, o chat pergunta se é dele. "Sim" leva o dia do
            # trabalho ao cartão, e a confirmação faz a pergunta "É o mesmo trabalho?" (parcial, maior). "Não" segue como outro recebimento.
            # O trabalho é contado pelo dia, não pelo lançamento: a base com a diferença do turno, ou com o restante de um parcial, é um só.
            open_rows = [r for r in _rows(state, ("pending", "scheduled")) if _key(r.get("source")) == _key(d["source"]) and r.get("work_on")]
            if len({r["work_on"] for r in open_rows}) == 1:
                row = open_rows[0]
                saved = {k: v for k, v in d.items() if k not in ("missing", "asked")}
                draft = {"v": DRAFT_VERSION, "intent": "receipt_job", "saved": saved, "work_on": row["work_on"], "entries": [r["id"] for r in open_rows],
                         "day": ref, "turns": 0, "misses": 0}
                # O texto separa a receber de programado e conta trabalhos (não lançamentos), como o aviso do cartão.
                parts = _status_parts(open_rows)
                jobs = {r.get("job") or r["id"] for r in open_rows}
                ask = (f"Esse recebimento de {_brl(cents)} é do trabalho de {_day(row['work_on'], ref)} ({parts} de {row['source']})?" if len(jobs) == 1 else
                       f"Esse recebimento de {_brl(cents)} é de um dos {len(jobs)} trabalhos de {_day(row['work_on'], ref)} da {row['source']} ({parts})?")
                return _result(ask,
                               draft=draft, intent="register_received", options=[_option("Sim, desse trabalho", "sim"), _option("Não, é outro", "não")])
        proposal = {"kind": "payment", **base, "date": day, "label": "Recebimento informado no chat"}
        same_day = _same_day_rows(d, state, category)
        if d.get("work_date"):
            # O dia do trabalho vai sempre no cartão, também no pagamento antecipado sem agenda: é por ele que o painel acha o mesmo
            # trabalho (turno, agenda ou outro lançamento do dia) e pergunta na confirmação, em vez de o chat decidir sozinho (issue #58).
            proposal["work_date"] = d["work_date"]
            if same_day:
                notes.append(_same_day_note(same_day, d["work_date"], ref))
            elif d["work_date"] > day and (waiting_job := _agenda_waiting(d, state, category)) is not None:
                # Pago antes de um trabalho que está na agenda: a confirmação liga a agenda ("pago antes"), e o turno desse dia
                # pergunta se é o mesmo trabalho em vez de lançar o valor de novo.
                notes.append(f"Fica ligado ao trabalho de {_day(d['work_date'], ref)} da agenda, como pago antes."
                             + (" No dia, inicie o turno pela agenda." if _job_uses_shift(waiting_job, state) else ""))
        other_job = None if same_day else next((r for r in _rows(state, ("pending", "scheduled")) if _key(r.get("source")) == _key(d["source"]) and r["amount_cents"] == cents), None)
        if same_day:
            pass
        elif other_job:
            # Mesmo valor em aberto, mas de outro dia de trabalho: pode ser outro serviço ou o dia dito errado. A pessoa decide.
            notes.append(f"Atenção: há {_brl(cents)} a receber de {other_job['source']} (trabalho em {_day(other_job.get('work_on'), ref)}). "
                         f"Se for esse, descarte este cartão e escreva “recebi {_brl(cents)} de {other_job['source']}”.")
        elif d.get("work_date"):
            # Pagamento adiantado com o dia dito errado: o dia dito, ou o de um trabalho em aberto da mesma empresa a poucos
            # dias, ainda está por vir. Pode ser o mesmo trabalho; sem aviso, o cartão somaria um segundo valor ao dele.
            # Dois dias que já passaram, com valores diferentes, são dois trabalhos: aí não há aviso.
            said = date.fromisoformat(d["work_date"])
            near = [r for r in _rows(state, ("pending", "scheduled")) if _key(r.get("source")) == _key(d["source"]) and r.get("work_on")
                    and (d["work_date"] > ref or r["work_on"] > ref) and abs((date.fromisoformat(r["work_on"]) - said).days) <= NEAR_WORK_DAYS]
            if len(near) == 1:
                row = near[0]
                where = ("agendado" if row.get("status") == "scheduled" else "a receber") + f" de {row['source']}"
                notes.append(f"Atenção: há {_brl(row['amount_cents'])} {where} com trabalho em {_day(row['work_on'], ref)}, não em {_day(d['work_date'], ref)}. "
                             f"Se for desse trabalho, descarte este cartão e escreva “recebi {_brl(cents)} de {row['source']} pelo freela do dia {_day(row['work_on'], ref)}”.")
            elif near:
                notes.append(f"Atenção: há {len(near)} lançamentos em aberto de {near[0]['source']} perto de {_day(d['work_date'], ref)}. "
                             "Se for de um deles, descarte este cartão e escreva o dia certo do trabalho.")
        elif not d.get("work_date") and not d.get("other_job"):
            # "Não, é outro" já respondeu sobre o trabalho em aberto: sem aviso de novo. Sem o dia do trabalho não dá para saber se quita um lançamento em aberto com outro valor (pagamento a mais, a menos
            # ou adiantado). Sem aviso, o cartão somaria um segundo valor ao do trabalho que já está nas metas.
            open_rows = [r for r in _rows(state, ("pending", "scheduled")) if _key(r.get("source")) == _key(d["source"])]
            if len(open_rows) == 1:
                row = open_rows[0]
                where = ("agendado" if row.get("status") == "scheduled" else "a receber") + f" de {row['source']}"
                if row.get("work_on"):
                    notes.append(f"Atenção: há {_brl(row['amount_cents'])} {where} com trabalho em {_day(row['work_on'], ref)}. Se for desse trabalho, "
                                 f"descarte este cartão e escreva “recebi {_brl(cents)} de {row['source']} pelo freela do dia {_day(row['work_on'], ref)}”.")
                else:
                    notes.append(f"Atenção: há {_brl(row['amount_cents'])} {where}. Se for esse lançamento, descarte este cartão "
                                 "e marque-o como recebido na lista, corrigindo o valor.")
            elif open_rows:
                notes.append(f"Atenção: há {len(open_rows)} lançamentos em aberto de {open_rows[0]['source']}. Se for de um deles, "
                             f"descarte este cartão e escreva o dia do trabalho, como “recebi {_brl(cents)} de {open_rows[0]['source']} pelo freela do dia 20/12”.")
        if any(_key(r.get("source")) == _key(d["source"]) and r["amount_cents"] == cents and r.get("received_on") == day for r in _rows(state, ("received",))):
            notes.append(f"Atenção: já há um recebimento igual em {_day(day, ref)}. Confirme só se for outro pagamento.")
        return _propose("Confira o recebimento; as metas só mudam ao confirmar.", notes, proposal, d, msg, "register_received")
    same_day = _same_day_rows(d, state, category) if d.get("work_date") else []
    if same_day:
        # Já há lançamento desse cliente e dia: o chat não decide sozinho. O cartão segue e a confirmação pergunta "É o mesmo trabalho?",
        # com todos os lançamentos do dia; "Não" registra um trabalho novo (issue #58).
        notes.append(_same_day_note(same_day, d["work_date"], ref))
    else:
        twin = _open_twin(d, state)
        if twin:
            # Sem o dia do trabalho (salário, ou mesmo valor e previsão), o painel não tem como perguntar na confirmação: um segundo
            # lançamento contaria o mesmo dinheiro em dobro. Com o dia do trabalho, a pergunta "É o mesmo trabalho?" decide (acima).
            where = "agendado" if twin.get("status") == "scheduled" else "lançado como a receber"
            details = [twin["source"], _brl(twin["amount_cents"])] + (["pagamento em " + _day(twin["due_on"], ref)] if twin.get("due_on") else [])
            return _result(_clip(f"Esse lançamento já está {where}: {' · '.join(details)}. Sem o dia do trabalho não dá para perguntar se é o "
                                 f"mesmo trabalho; não criei outro. Se for o mesmo, quando o dinheiro entrar escreva “recebi {_brl(twin['amount_cents'])} de "
                                 f"{twin['source']}”. "
                                 + ("Outro trabalho: diga o dia, como “… do trabalho de 20/12”." if category == "freelance" else
                                    "Outro valor: use “Incluir salário” ou “Incluir projeto” no botão ＋.")),
                           intent="register_duplicate")
    if d.get("work_date") and d.get("date") and d["date"] < d["work_date"]:
        notes.append(f"Atenção: o pagamento ({_day(d['date'], ref)}) ficou antes do trabalho ({_day(d['work_date'], ref)}). Se estiver trocado, toque em Corrigir.")
    if intent == "pending":
        if d.get("no_forecast"):
            notes.append("Sem previsão: deixei para hoje, assim aparece em Esperando você.")
        elif d["date"] < ref:
            notes.append(f"A data de pagamento ({_day(d['date'], ref)}) já passou: vai aparecer como atrasado em Esperando você.")
        proposal = {"kind": "pending", **base, "date": d["date"], "label": "Trabalho informado no chat"}
        reply = "Confira o trabalho a receber. Só entra ao confirmar."
    else:
        if not d.get("date"):
            d["date"] = d["work_date"]
            notes.append(f"Coloquei o pagamento no dia do trabalho ({_dm(d['date'])}). Se pagam em outra data, toque em Corrigir.")
        if d.get("work_from_payment"):
            notes.append(f"Usei {_dm(d['work_date'])} também como dia do trabalho. Se foi outro, toque em Corrigir.")
        proposal = {"kind": "scheduled", **base, "date": d["date"], "label": "Trabalho agendado pelo chat"}
        reply = "Confira o valor programado. Só entra ao confirmar."
    if d.get("work_date"):
        proposal["work_date"] = d["work_date"]
    return _propose(reply, notes, proposal, d, msg, "register_" + intent)


def _commission_ask(d, commission):
    """A11 (parte P): o valor fica em aberto e a pergunta é se a comissão está dentro dele."""
    if commission:
        d["amount"], d["amount_options"], d["commission"] = None, [], [commission[1], commission[2]]


def _register(msg):
    """Mensagem nova de lançamento: monta a proposta ou abre um rascunho com o que já foi dito."""
    text = msg.blank
    commission = _commission_split(msg)  # Rei 3 (A11): "recebi 200 da rt e 20 de comissão"
    if commission:
        msg = commission[0]
    if _CLOSED_DEAL.search(text):
        d = _new_draft(None, msg.state)
        d["ask_done"] = True
        _apply_message(d, msg)
        _commission_ask(d, commission)
        return _evaluate(d, msg)
    intent, weak = _launch_intent(msg)
    if not intent:
        # "quero lançar um trabalho" e "lança 180 do Bar X ontem": falta dizer se já recebeu, vai receber ou é agendado.
        if _WANTS_TO_LAUNCH.search(text) or (_IMPERATIVE_LAUNCH.search(text) and (msg.amounts or msg.known or commission)):
            d = _new_draft(None, msg.state)
            _apply_message(d, msg)
            _commission_ask(d, commission)
            _future_pay_intent(d, msg.state["date"])  # Rei 3 (A1): "incluir ..., recebimento amanhã"
            return _evaluate(d, msg)
        return None
    d = _new_draft(intent, msg.state)
    if intent != "received" and _PAY_DEFAULT.search(text):
        d["pay_default"] = True
    _apply_message(d, msg, weak)
    d.pop("pay_default", None)
    _commission_ask(d, commission)
    return _evaluate(d, msg)


# ---------------------------------------------------------------- conversa com rascunho aberto

def _direct_answer(d, msg):
    """Respostas curtas à pergunta em aberto ("agendar", "já", "pular", "não sei", tipo de renda)."""
    text, asked = msg.plain.strip(" .!"), d.get("asked")
    if asked == "approx":
        answered = _approx_answer(d, msg)
        if answered:
            return answered
    if asked in ("mode", "rate", "term", "type_conflict"):
        answered = _terms_answer(d, msg)
        if answered:
            return answered
    if asked == "source" and d.get("maybe"):
        picked = _maybe_answer(d, msg)
        if picked:
            return "consumed"
    if asked == "source" and not d.get("typing_source") and _OTHER_PICK.fullmatch(text):
        # Botão "Outra empresa" (ou "outra" digitado): o Rei pede o nome; nada é escolhido sozinho.
        d["typing_source"], d["candidates"] = True, []
        return "consumed"
    if asked == "source" and d.get("typing_source"):
        typed = _typed_source(d, msg)
        if typed:
            return "consumed" if typed is True else typed
    if asked == "amount" and d.get("commission"):
        short = rei_language.short_answer(msg.norm, None, [])["kind"]
        if short in ("yes", "no"):
            base, extra = d["commission"]
            d["amount"] = _money_str(base if short == "yes" else base + extra)
            return "consumed"
    if d.get("rejected_date") and re.fullmatch(r"(?:quero |pode |sim,? )?(?:agendar|agenda|agende|programar|programa)(?: sim)?", text):
        d["intent"], d["date"], d["rejected_date"] = "scheduled", d["rejected_date"], None
        if _category_of(d, msg.index) == "freelance" and not d.get("work_date"):
            d["work_date"], d["work_from_payment"] = d["date"], True
        return True
    if asked == "done":
        if re.search(r"\b(?:ainda nao|nao|vai|vou|vamos|futuro)\b", text):
            d["intent"] = "scheduled"
        elif re.search(r"\b(?:ja|feito|sim|foi|fiz|terminei|entreguei)\b", text):
            d["intent"] = "pending"
        else:
            return False
        d.pop("ask_done", None)
        return True
    if asked == "intent":
        if re.search(r"\bagend\w+|\bfuturo\b|\bvai acontecer\b|\bvou (?:trabalhar|fazer)\b", text):
            d["intent"] = "scheduled"
        elif re.search(r"\bdepois\b|\bvou receber\b|\ba receber\b|\bainda nao\b|\bvao pagar\b", text):
            d["intent"] = "pending"
            if d.get("work_date") and d["work_date"] > msg.state["date"] and not d.get("date"):
                # "Central 200 amanhã" + [Vou receber amanhã]: a data futura dita sem marca é a do pagamento (Rei 3, A1).
                d["date"], d["work_date"] = d["work_date"], None
        elif re.search(r"\b(?:ja|recebi|recebido|sim)\b", text):
            future, past = _intent_dates(d, msg.state["date"])
            if future and not past and not re.search(r"\b(?:recebi|recebido)\b", text):
                # "É um pagamento que cai dia 31/01 ou um trabalho agendado?" + "sim" (ou "já"): não escolhe nenhuma das duas, e
                # previsto nunca vira recebido de hoje. A pergunta se repete (dados-r3-02).
                return False
            d["intent"] = "received"
            if d.get("work_date") and not d.get("date") and d["work_date"] <= msg.state["date"]:
                d["date"], d["work_date"] = d["work_date"], None  # a data dita antes de saber a situação era a do recebimento
        else:
            return False
        return True
    if re.fullmatch(r"(?:pular|pula|nao sei|sem previsao|nao lembro)", text):
        if asked == "work_date" and d["intent"] == "pending":
            d["skip_work_date"] = True
            return True
        if asked == "date" and d["intent"] == "pending":
            d["date"], d["no_forecast"] = msg.state["date"], True
            d.pop("vague", None)
            return True
        return False
    kind = re.fullmatch(r"(?:e |eh |foi |um |uma )?(salario|projeto|freela|freelance)", text)
    if kind:
        d["category"] = {"salario": "salary", "projeto": "project"}.get(kind[1], "freelance")
        return True
    return False


def _remind(result, d):
    """Acrescenta à resposta o lembrete do lançamento que continua em aberto."""
    label = FIELD_LABELS.get(d.get("asked"), "um dado")
    result["reply"] = _fit([_clip(result["reply"], REPLY_LIMIT - 70), f"Seu lançamento em aberto continua: falta {label}."])
    return result


def _strong_intent(d, msg):
    """Com rascunho aberto, pedidos claros (consulta, ajuda, cancelamento, novo lançamento) passam na frente."""
    kept = _copy_draft(d)
    kept["turns"] += 1
    for handler in (_example_or_simulation, _help_request):
        result = handler(msg)
        if result:
            return _remind({**result, "draft": kept}, d)
    result = _shift(msg) if re.search(r"\b(?:entrei|comecei|cheguei|sai|encerrei|turno)\b", msg.blank) else None
    if not result and "comanda" in msg.norm:
        result = _tickets(msg)
    if result:
        return {**result, "draft": kept}
    result = _cancel(msg)
    if result:
        return result if result["draft"] else {**result, "draft": kept}
    result = _queries(msg) or (_result(_incentive(msg.state), intent="incentive") if _INCENTIVE.search(msg.blank) and not msg.amounts else None)
    if result:
        return _remind({**result, "draft": kept}, d)
    result = _small_talk(msg)
    if result:
        return {**result, "draft": kept}
    intent, weak = _launch_intent(msg)
    if intent and not weak and not _direct_like(msg) and not _not_a_launch(msg):
        found = msg.source()
        named = bool(found and found.get("name"))
        dated = any(t["type"] not in ("vague", "sameday") for t in msg.dates)
        pieces = bool(msg.amounts) + named + dated
        # Outro lançamento, e não uma resposta: completo (valor e empresa), de outra situação (agendar no meio de um recebimento)
        # ou de outra empresa. O rascunho antigo é deixado de lado, e o chat avisa.
        clear = {"scheduled": _SCHEDULE_VERB, "pending": _PENDING_VERB, "received": _RECEIVED_VERB}[intent].search(msg.blank)
        flips = bool(d.get("intent")) and (intent == "received") != (d["intent"] == "received")  # dinheiro que já entrou x dinheiro que ainda vem
        another = (msg.amounts and named) or (d.get("intent") and intent != d["intent"] and pieces >= 2) or (flips and clear and msg.amounts) \
            or (named and d.get("source") and d.get("asked") != "source" and _key(found["name"]) != _key(d["source"]))
        if another:
            result = _register(msg)
            if result:
                result["reply"] = _fit(["Deixei de lado o lançamento anterior, incompleto.", _clip(result["reply"], REPLY_LIMIT - 70)])
                return result
    return None


def _direct_like(msg):
    """Correções ("não, era 250") não são um lançamento novo."""
    return bool(re.match(r"(?:nao|na verdade|ops|corrigindo)\b", msg.plain))


def _fill_draft(d, msg):
    """Completa o rascunho com a resposta da pessoa; depois de duas respostas sem proveito, desiste."""
    d["turns"] += 1
    direct = _direct_answer(d, msg)
    if direct == "consumed":
        # A mensagem inteira respondeu a pergunta (forma, valor do cadastro, prazo, nome digitado): nada mais é lido dela.
        d["misses"] = 0
        return _evaluate(d, msg)
    if isinstance(direct, str):
        d["misses"] = 0
        field = d.get("asked") or "source"
        return _result(_clip(f"{direct} {_question(d, field, msg.index, msg.state['date'])}"), draft=d, intent="register_incomplete",
                       options=_draft_options(d, field, msg))
    stripped = re.sub(r"^\s*(?:nao,\s*|nao\s+(?=(?:era|foi|e|sao)\b)|(?:na verdade|ops|corrigindo)[, ]+)(?:(?:era|foi|e|sao)\s+)?", "", msg.norm)
    if not direct and stripped != msg.norm:
        msg = _Message(msg.text[len(msg.norm) - len(stripped):], msg.state)  # "não, era 250" vale como "250"
    elif not direct and (_NEGATED_RECEIPT.search(msg.blank) or _UNREAL.search(msg.blank)):
        msg = _Message("", msg.state)  # "nunca recebi 180": negação no meio do rascunho não preenche nada; a pergunta é repetida
    if not direct and d["intent"] is None and not d.get("ask_done"):
        spoken, weak = _launch_intent(msg)
        if spoken and not weak and not msg.is_question:
            d["intent"], direct = spoken, True  # "recebi 200 ontem" no meio de "quero lançar um trabalho" já diz a situação
    if _apply_message(d, msg, filling=True) or direct:
        d["misses"] = 0
        return _evaluate(d, msg)
    d["misses"] += 1
    if d["misses"] >= 2:
        return _result("Não consegui completar e descartei o rascunho. Nada foi gravado. Escreva de novo com empresa, valor e data.", intent="draft_cleared")
    return _result(_clip(f"Não entendi. {_question(d, d.get('asked') or 'source', msg.index, msg.state['date'])} Para desistir, escreva “deixa pra lá”."), draft=d,
                   intent="register_incomplete", options=_draft_options(d, d.get("asked") or "source", msg))


def _with_draft(d, msg):
    """Fluxo quando há um rascunho da conversa em aberto."""
    answer = msg.plain.strip(" .!")
    if d["intent"] == "cancel_pick":
        if re.fullmatch(r"\d{1,2}", answer) and 1 <= int(answer) <= len(d.get("candidates") or []):
            row = next((r for r in msg.state.get("ledger") or [] if r["id"] == d["candidates"][int(answer) - 1] and r.get("status") != "cancelled"), None)
            return _cancel_proposal(row, msg.state) if row else _result("Esse lançamento mudou. Peça o cancelamento de novo.", intent="cancel")
        return None
    if d["intent"] == "like_pick":
        return _like_pick_answer(d, msg)
    if d["intent"] == "q_pick":
        return _q_pick_answer(d, msg)
    if d["intent"] == "shift_pick":
        if _OTHER_PICK.fullmatch(answer):
            # Pedido 1: "Outro local". O contador só funciona num local cadastrado que paga por hora; nada é gravado aqui.
            return _result("O contador usa um local já cadastrado que paga por hora. Para um local novo, escreva “cadastrar empresa”; "
                           f"depois é só mandar “entrei {d.get('time') or '18h10'} em <local>”. Nada foi gravado.", intent="shift_start")
        # Resposta a "Em qual trabalho?": só o nome do cliente. Qualquer outra coisa segue o caminho normal, sem o rascunho.
        return _shift_pick_answer(msg, d.get("time"))
    if d["intent"] == "receipt_job":
        # Resposta a "Esse recebimento é do trabalho de DD/MM?": "Sim" leva o dia ao cartão; "Não" segue como outro recebimento.
        saved = d.get("saved") if isinstance(d.get("saved"), dict) else None
        if saved and re.fullmatch(r"(?:sim|s|ss|isso|e|eh|e sim|desse|sim,? desse trabalho|desse trabalho)", answer):
            entries = [e for e in d.get("entries") or [] if isinstance(e, str)]
            return _evaluate({**saved, "work_date": d.get("work_on"), **({"job_rows": entries} if entries else {})}, msg)
        if saved and re.fullmatch(r"(?:nao|n|nn|outro|e outro|nao,? e outro|outro trabalho)", answer):
            return _evaluate({**saved, "other_job": True}, msg)
        return None
    if d["intent"] == "cancel_confirm":
        if re.fullmatch(r"(?:sim|s|ss|isso|pode|quero|claro|confirmo|isso mesmo|pode sim)", answer):
            return _cancel_last(msg.state)
        if re.fullmatch(r"(?:nao|n|nn|nao precisa|nada)", answer):
            return _result("Tudo bem. Nada foi alterado.", intent="draft_cleared")
        return None
    if d.get("asked") in ("done", "intent") or d.get("rejected_date"):
        probe = _copy_draft(d)
        if _direct_answer(probe, msg):
            probe["turns"] += 1
            probe["misses"] = 0
            return _evaluate(probe, msg)
    if d["intent"] in ("pending", "scheduled") and not msg.is_question and not _direct_like(msg):
        # "já recebi" ou "recebi 200" no meio de um trabalho a receber: o mesmo lançamento vira recebimento; empresa e dia do trabalho ficam.
        paid = re.fullmatch(r"(?:(?:eu|eles|elas|ele|ela) )?(ja )?(?:recebi|me pagaram|pagaram|me pagou|pagou|caiu|entrou|foi pago|esta pago|ta pago)(?: ja| sim| tudo)?(?: (?:hoje|hj|ontem|anteontem))?", answer)
        short = paid and (paid[1] or " ja" in answer or d.get("asked") == "date")
        said = not short and _launch_intent(msg) == ("received", False) and _RECEIVED_VERB.search(_NEGATED_RECEIPT.sub(" ", msg.blank)) and not _not_a_launch(msg)
        named = msg.source() if said else None
        if short or (said and not (named and named.get("name") and d.get("source") and _key(named["name"]) != _key(d["source"]))):
            probe = _copy_draft(d)
            probe.update(intent="received", date=None, prep_date=None, turns=probe["turns"] + 1, misses=0, asked=None)
            for flag in ("no_forecast", "vague", "pay_same_day"):
                probe.pop(flag, None)
            _apply_message(probe, msg)
            return _evaluate(probe, msg)
    return _strong_intent(d, msg) or _fill_draft(d, msg)


# ---------------------------------------------------------------- lançamento guiado, passo a passo

_GUIDED_STEPS = ("category", "source", "mode", "rate", "situation", "amount", "work_date", "date", "label")
_START_OPTIONS = [_option("Fazer um registro", "fazer um registro"), _option("Quanto falta?", "quanto falta?")]
# "fazer um registro", "lançar", "quero lançar um trabalho": pedido para começar, sem nenhum dado do lançamento.
_GUIDED_START = re.compile(r"(?:(?:eu )?(?:quero|queria|gostaria de|preciso|vou|vamos|bora|pode|posso) )?(?:"
                           r"(?:fazer|faz|criar|cria|incluir|inclui|adicionar|adiciona)(?: (?:um|uma|o|algum|outro|outra|mais um|mais uma|novo|nova))* (?:registro|lancamento)"
                           r"|(?:lancar|lanca|registrar|registra|anotar|anota)(?: (?:um|uma|o|a|algum|outro|outra|mais um|mais uma|novo|nova|meu|minha))*"
                           r"(?: (?:registro|lancamento|trabalho|recebimento|freela|freelance|salario|projeto|valor|pagamento|ganho|extra))?"
                           r"|nov[oa] (?:registro|lancamento))(?: (?:agora|hoje|hj|ai|aqui|por favor|pf))*")
_OTHER_COMPANY = re.compile(r"(?:e |eh )?(?:uma? )?(?:outr[ao]|nov[ao])(?: (?:empresa|local|lugar|cliente|origem))?")
_OTHER_DATE = re.compile(r"(?:em |e |foi |foi em )?outr[ao](?: (?:data|dia))?")
_NO_LABEL = re.compile(r"(?:sem(?: descricao| nada)?|nao(?: precisa| quero| sei| tem)?|pular|pula|nenhuma?|nada|tanto faz|em branco)")
_NO_FORECAST = re.compile(r"(?:ainda )?(?:nao sei|sem previsao|nao lembro)")
_SAME_DAY = re.compile(r"(?:no |n[ao] )?(?:mesmo )?dia do trabalho|no dia|no mesmo dia|na hora|no ato")
# Palavras que, sozinhas ou no começo, mostram que a resposta não é o nome de uma empresa.
_NOT_COMPANY = _NOT_A_NAME | frozenset("hoje ontem amanha anteontem agora sim nao ok oi ola obrigado obrigada nada ninguem talvez depois sei hm hmm hum ah eh opa kk kkk kkkk rs".split())
# Desistência dita sozinha ("deixa pra lá", "esquece"): nas etapas de texto livre, só a mensagem inteira encerra o passo a passo.
_GIVE_UP_ONLY = re.compile(r"(?:ah |entao |ok |nao,? |melhor |quero |vou )?(?:deixa (?:pra|para) la|deixa quieto|esquece(?: isso)?|desisto|desistir|nao precisa|cancela isso)")
# Resposta à dúvida "é a empresa que já existe ou uma nova?".
_NEW_COMPANY = re.compile(r"(?:e |eh )?(?:uma? )?(?:(?:empresa|local|outra) )?nov[ao](?: empresa| local)?|(?:e |eh )?(?:uma? )?outr[ao](?: empresa| local)?|nao(?: e)?(?: ela| essa)?")
_SAME_COMPANY = re.compile(r"(?:sim,? )?(?:e |eh )?(?:ela|essa|a mesma|mesma|isso|sim|ja existe|a que ja existe)(?: mesmo| mesma)?")
# Rótulos dos botões e respostas fechadas do passo a passo: nunca viram o nome de uma empresa.
_RESERVED_ANSWERS = frozenset("""salario|projeto|freelance|freela|ja recebi|trabalho feito, vao me pagar|trabalho feito|trabalho futuro combinado|trabalho futuro|por hora
|valor fixo por trabalho|valor fixo por entrega|valor fixo|varia a cada trabalho|varia a cada entrega|hoje|ontem|amanha|sem descricao|outra data|outra empresa|empresa nova|no dia do trabalho|confirmar lancamento
|confirmar|editar|corrigir|desfazer|descartar|sim|nao|quanto falta|so vim conferir|fazer um registro|lancar|ultimos lancamentos|cancelar ultimo|a receber
|trabalho agendado|e um trabalho agendado|agendado|vou receber depois|outro cliente|outro local|pular|no mesmo dia|varia""".replace("\n", "").split("|"))
# Com o cartão do passo a passo esperando a escolha: o que a pessoa escreve em vez de tocar em um dos três botões.
_CARD_DISCARD = re.compile(r"(?:quero |queria |pode |vou |melhor )?(?:desfazer|desfaz|desfaca|descartar|descarta|descarte|apagar|apaga|apague)"
                           r"(?: (?:isso|esse|esse registro|o registro|esse lancamento|o lancamento|o cartao|esse cartao|tudo))?")
_CARD_CONFIRM = re.compile(r"(?:sim,? )?(?:(?:pode |quero |vou )?(?:confirmar|confirma|confirmo|confirmado|gravar|grava|salvar|salva)|pode (?:registrar|lancar))(?: (?:o )?(?:lancamento|registro)| isso| sim)?"
                           r"|sim|ok|isso|isso mesmo|certo|ta certo|esta certo|tudo certo|correto|confere|pode")
_CARD_EDIT = re.compile(r"(?:quero |queria |preciso |pode |vou |da pra |como (?:eu )?)?(?:editar|edita|edito|corrigir|corrige|corrijo|alterar|altera|altero|mudar|muda|mudo|trocar|troca|troco|ajustar|ajusta)\b")
CARD_LOOKBACK = 6  # quantas mensagens depois do cartão do passo a passo "cancelar", "confirmar" e "editar" ainda se referem a ele
# "só vim conferir", "só olhando": a pessoa não quer registrar nada agora.
_BROWSE = re.compile(r"(?:eu )?(?:(?:vim|quero|queria|vou|to|tou|estou) )?(?:so|apenas) (?:(?:vim|quero|queria|vou|to|tou|estou) )?"
                     r"(?:conferir|conferindo|olhar|olhando|dar uma olhada|espiar|ver|vendo)(?: (?:os numeros|as metas|a meta|tudo|mesmo))?"
                     r"|(?:eu )?(?:vim )?(?:conferir|conferindo|dar uma olhada)(?: (?:os numeros|as metas|a meta|tudo))?")


def _guided_new(state, category=None):
    """Rascunho do passo a passo: guarda só campos estruturados e a etapa em que a conversa está."""
    return {"v": DRAFT_VERSION, "intent": "guided", "step": "category", "day": state["date"], "turns": 0, "misses": 0, "category": category,
            "source": None, "known": False, "registered": False, "mode": None, "rate": None, "situation": None, "amount": None, "minutes": None,
            "work_date": None, "date": None, "typing": False}


def _situation_label(kind, category):
    if kind == "payment":
        return "recebido"
    if kind == "pending":
        return "a receber"
    return "agendado" if category == "freelance" else "programado"


def _auto_label(kind, category):
    """Descrição automática de um lançamento do passo a passo ("Freelance a receber")."""
    return f"{CATEGORY_LABELS.get(category, 'freelance').capitalize()} {_situation_label(kind, category)}"


def relabel_after_edit(before, after):
    """Descrição de um cartão do passo a passo depois de editado: a automática acompanha o novo tipo de renda; a digitada fica."""
    def category(proposal):
        return proposal.get("income_category") if proposal.get("income_category") in CATEGORY_LABELS else "freelance"
    label = " ".join(str(after.get("label") or "").split())
    automatic = {_auto_label(before.get("kind"), category(before)), _auto_label(after.get("kind"), category(before))}
    return _auto_label(after.get("kind"), category(after)) if label in automatic else after.get("label")


def _cents_of(value):
    """Valor escrito em uma proposta ("180.00", "180,50", "R$ 1.250,50") em centavos, ou None."""
    return _parse_number(re.sub(r"r\$|\s", "", str(value).lower()))


def proposal_summary(proposal, ref, row=None):
    """Resumo de uma linha de um lançamento montado no passo a passo.

    ``ref`` é a data de hoje (o ano só aparece quando é outro) e ``row`` é o lançamento em aberto que um recebimento quita.
    """
    kind, amounts, day = proposal.get("kind"), proposal.get("amounts") or [], proposal.get("date")
    cents = _cents_of(amounts[0]) if amounts else None
    if kind == "receive":
        cents = cents or (row or {}).get("amount_cents")
        value = f" de {_brl(cents)}" if cents else ""
        who = f" de {row['source']}" if row and row.get("source") else ""
        note = " ".join(str(proposal.get("notes") or "").split())
        note = f" Observação: “{_clip(note, 120)}”." if note else ""
        return _clip(f"Resumo: recebimento{value}{who} em {_day(day, ref)}, quitando o que já estava a receber.{note}")
    category = proposal.get("income_category") if proposal.get("income_category") in CATEGORY_LABELS else "freelance"
    parts = [_auto_label(kind, category), str(proposal.get("source") or "").strip() or "empresa a conferir", _brl(cents) if cents else "valor a conferir"]
    if proposal.get("hours"):
        try:
            minutes = hours_minutes(proposal["hours"])
            parts[-1] += f" ({minutes // 60}h{minutes % 60:02})"
        except ValueError:
            pass
    if kind == "payment":
        parts.append("em " + _day(day, ref))
    else:
        if proposal.get("work_date"):
            parts.append("trabalho em " + _day(proposal["work_date"], ref))
        parts.append("pagamento previsto para " + _day(day, ref))
    place = proposal.get("new_workplace")
    if isinstance(place, dict):
        # Freelance cadastra um local; projeto, um cliente (issue #34). O valor fixo de projeto é por entrega.
        rate, project = _cents_of(place.get("amount")), category == "project"
        fixed = f"valor fixo de {_brl(rate)}" + (" por entrega" if project else "") if rate else "valor a combinar"
        parts.append(("cliente novo: " if project else "local novo: ") + (f"{_brl(rate)} por hora" if place.get("mode") == "hourly" and rate else fixed))
        days = place.get("payment_days")
        if isinstance(days, int) and not isinstance(days, bool):
            # Rei 3 (D2): o prazo combinado entra no acordo do cliente novo, junto com o cadastro.
            parts.append("paga no mesmo dia" if days == 0 else f"paga {_plural(days, 'dia', 'dias')} depois d{'a entrega' if project else 'o trabalho'}")
    change = proposal.get("workplace_change")
    if isinstance(change, dict):
        rate = _cents_of(change.get("amount"))
        form = f"por hora ({_brl(rate)}/h)" if change.get("mode") == "hourly" else (f"valor fixo ({_brl(rate)})" if rate else "valor fixo (a combinar)")
        parts.append(f"muda a forma de pagamento de {str(proposal.get('source') or '').strip() or 'cliente'} para {form} daqui em diante")
    label = " ".join(str(proposal.get("label") or "").split())
    if label and label != _auto_label(kind, category):
        parts.append(f"“{label}”")
    return _clip("Resumo: " + " · ".join(parts) + ".")


def _guided_companies(category, state, index):
    """Empresas conhecidas daquele tipo de renda: histórico ativo (mais recente primeiro) e, em freelance e projeto, os clientes cadastrados."""
    names, seen = [], set()

    def add(name):
        key = _key(name)
        if key and key not in seen and key not in _PLACEHOLDER_PLACES:
            seen.add(key)
            names.append(str(name).strip())

    for row in state.get("ledger") or []:
        if row.get("status") != "cancelled" and row.get("income_category") == category:
            add(row.get("source"))
    if category in ("freelance", "project"):
        # Clientes cadastrados do tipo (cadastro sem tipo, de retrato antigo, é freelance).
        for place in state.get("workplaces") or []:
            entry = _entry_for(place.get("name"), index)
            if (place.get("category") or "freelance") == category and (not entry or entry["category"] in (None, category)):
                add(place.get("name"))
    return names


def _guided_usual_amount(d, state):
    """Valor fixo combinado com o cliente (cadastro ou resposta desta conversa), para virar um botão na pergunta do valor."""
    if d["category"] not in ("freelance", "project") or d.get("mode") == "hourly":
        return None
    if d.get("mode") == "fixed" and d.get("rate") and _parse_number(d["rate"]):
        return _parse_number(d["rate"])
    place = next((p for p in state.get("workplaces") or [] if _key(p.get("name")) == _key(d["source"])), None)
    return place["amount_cents"] if place and place.get("mode") == "fixed" and (place.get("amount_cents") or 0) > 0 else None


def _guided_asks_terms(d):
    """Pergunta "Valor fixo ou por hora?" depois do cliente, sempre, em freelance e projeto (issue #45); no cadastrado, a forma do
    cadastro vem como primeira opção. Salário não tem forma de pagamento."""
    return d["category"] in ("freelance", "project")


def _guided_needs_rate(d):
    """Depois da forma: cliente novo ou sem cadastro informa o valor; cadastrado que troca a forma também. Por hora confirma o valor da
    hora (o do cadastro vem como botão), menos com comissão, que é lançado em reais. Valor fixo do cadastro segue para o valor."""
    if not d.get("registered") or d["mode"] != d.get("place_mode"):
        return True
    return d["mode"] == "hourly" and not d.get("place_commission")


def _guided_terms_change(d):
    """Troca da forma (ou do valor da hora) do cliente cadastrado escolhida no passo a passo, ou None. Vai no cartão e é gravada na
    mesma transação da confirmação (issue #45)."""
    if not d.get("registered") or not d.get("mode") or not d.get("workplace_id"):
        return None
    rate = _cents_of(d["rate"]) if d.get("rate") is not None else None
    if d["mode"] == d.get("place_mode") and not (d["mode"] == "hourly" and rate is not None and rate != d.get("place_amount")):
        return None
    return {"id": d["workplace_id"], "mode": d["mode"], "amount": d.get("rate") or "0.00",
            "expected": {"mode": d.get("place_mode"), "amount_cents": d.get("place_amount")}}


def _guided_hourly_rate(d, state):
    """Valor da hora do cliente desta conversa (resposta de agora ou cadastro). None quando ele não paga por hora."""
    if d.get("mode") == "fixed":
        return None
    if d.get("mode") == "hourly" and d.get("rate"):
        return _parse_number(d["rate"])
    if not d.get("registered"):
        return None
    place = _guided_place(d, state)
    # Cliente com comissão: horas × valor da hora deixariam a comissão de fora. O lançamento manual pede o valor em reais.
    if place and place.get("commission_divisor"):
        return None
    return place["amount_cents"] if place and place.get("mode") == "hourly" and (place.get("amount_cents") or 0) > 0 else None


def _guided_place(d, state):
    """Cliente cadastrado com o nome da conversa, ou None."""
    return next((p for p in state.get("workplaces") or [] if _key(p.get("name")) == _key(d.get("source"))), None) if d.get("source") else None


def _guided_step(d):
    """Próxima etapa, pela ordem do passo a passo, conforme o que já foi respondido."""
    if not d["category"]:
        return "category"
    if not d["source"]:
        return "source"
    if _guided_asks_terms(d):
        if not d["mode"]:
            return "mode"
        if d["rate"] is None and _guided_needs_rate(d):
            return "rate"
    if not d["situation"]:
        return "situation"
    if not d["amount"]:
        return "amount"
    if d["category"] == "freelance" and d["situation"] in ("pending", "scheduled") and not d["work_date"]:
        return "work_date"
    return "label" if d["date"] else "date"


def _guided_question(d, msg):
    """Pergunta da etapa atual e os botões de resposta: (texto, opções)."""
    step, situation = d["step"], d["situation"]
    if step == "category":
        return "Qual o tipo de renda?", _options("Salário", "Projeto", "Freelance")
    if step == "source":
        names = _guided_companies(d["category"], msg.state, msg.index)
        maybe = d.get("maybe")
        if maybe:
            return (f"Já existe “{maybe['known']}” no histórico. É ela ou uma empresa nova, “{maybe['typed']}”?",
                    [_option(maybe["known"]), _option("Empresa nova", "empresa nova")])
        if d["typing"]:
            return ("Qual o nome do cliente?" if d["category"] == "project" else "Qual o nome da empresa?"), []
        if not names:
            d["typing"] = True
            return f"Ainda não há empresa de {CATEGORY_LABELS[d['category']]} no histórico. Qual o nome dela?", []
        other = OTHER_CLIENT if d["category"] == "project" else OTHER_COMPANY  # Rei 3 (pedido 1): "Outro cliente" em projeto
        return ("De qual cliente? Toque em um ou em “Outro cliente”." if d["category"] == "project" else
                "De qual empresa? Toque em uma ou em “Outra empresa”.",
                [_option(name) for name in names[:MAX_OPTIONS - 1]] + [_option(other)])
    project = d["category"] == "project"
    if step == "mode":
        fixed = "Valor fixo por entrega" if project else "Valor fixo por trabalho"
        # Cliente cadastrado: a forma do cadastro vem primeiro; escolher a outra muda a forma dele daqui em diante (issue #45).
        order = (fixed, "Por hora") if d.get("registered") and d.get("place_mode") == "fixed" else ("Por hora", fixed)
        if d.get("registered") and d.get("place_mode"):
            current = "por hora" if d["place_mode"] == "hourly" else "valor fixo"
            return f"Valor fixo ou por hora? Cadastro de {d['source']}: {current}. Trocar muda o cadastro daqui em diante.", _options(*order)
        if project:
            return "Paga por hora ou valor fixo por entrega?", _options(*order)
        return "Paga por hora ou valor fixo por trabalho?", _options(*order)
    if step == "rate":
        if d["mode"] == "hourly":
            usual = d.get("place_amount") if d.get("registered") and d.get("place_mode") == "hourly" else None
            return "Qual o valor por hora?", [_option(_brl(usual))] if usual else []
        if project:
            return "Qual o valor fixo por entrega?", _options("Varia a cada entrega")
        return "Qual o valor fixo por trabalho?", _options("Varia a cada trabalho")
    if step == "situation":
        return "Qual a situação desse valor?", _options("Já recebi", "Trabalho feito, vão me pagar", "Trabalho futuro combinado")
    if step == "amount":
        rate = _guided_hourly_rate(d, msg.state)
        if rate:
            doubt = d.get("hours_doubt")
            if doubt:
                # "20,00" pode ser hora ou dinheiro: a pessoa escolhe, em vez de o chat anotar 20 horas por conta própria.
                minutes, cents = doubt["minutes"], doubt["cents"]
                hours = f"{minutes // 60}h{minutes % 60:02}"
                return (f"“{doubt['text']}” são {hours} trabalhadas ou {_brl(cents)}?",
                        [_option(f"{hours} trabalhadas", hours), _option(_brl(cents))])
            # Cliente por hora: número sozinho é hora; com R$ ou "reais", é o valor.
            return f"Quantas horas, a {_brl(rate)} por hora? Como 3:30 ou 3,5, ou o valor com R$.", []
        usual = _guided_usual_amount(d, msg.state)
        question = {"received": "Qual o valor recebido?", "pending": "Qual o valor a receber?"}.get(situation, "Qual o valor combinado?")
        place = _guided_place(d, msg.state) if d.get("registered") and d.get("mode") == d.get("place_mode") else None
        if place and place.get("commission_divisor"):
            question = question[:-1] + ", em reais, com a comissão?"
        if not usual:
            habit = _amount_habit({"source": d["source"], "category": d["category"]}, msg.state)  # Rei 3 (D10)
            return question, [habit] if habit else []
        return question, [_option(_brl(usual))]
    if step == "work_date":
        if d["typing"]:
            return "Qual o dia do trabalho? Escreva como 28/12.", []
        if situation == "pending":
            return "Em que dia foi o trabalho?", _options("Hoje", "Ontem", "Outra data")
        return "Qual o dia do trabalho?", _options("Amanhã", "Outra data")
    if step == "date":
        if d["typing"]:
            return "Qual a data? Escreva como 28/12.", []
        if situation == "received":
            return "Em que dia o dinheiro entrou?", _options("Hoje", "Ontem", "Outra data")
        if situation == "scheduled" and d["work_date"]:
            return "Qual a previsão de pagamento?", _options("No dia do trabalho", "Outra data")
        return "Qual a previsão de pagamento?", _options("Hoje", "Amanhã", "Outra data")
    return "Quer uma descrição? Escreva ou toque em “Sem descrição”.", _options("Sem descrição")


def _guided_ask(d, msg, lead="", tail=""):
    """Avança para a etapa seguinte e pergunta; depois da descrição, fecha com o resumo e o cartão."""
    step = _guided_step(d)
    if step != d["step"]:
        d["step"], d["typing"] = step, False
    if step == "label" and d.get("label") is not None:
        return _guided_finish(d, msg)
    question, options = _guided_question(d, msg)
    return _result(_clip(" ".join(part for part in (lead, question) if part) + tail), draft=d, intent="guided", options=options)


def _guided_amount(msg):
    """Valor respondido em uma etapa de valor: centavos, um aviso (a pergunta é repetida) ou None."""
    if msg.amounts:
        value, several = _choose_amount(msg.amounts)
        return value if value else f"Vi mais de um valor ({' e '.join(_brl(v) for v in several[:3])})."
    bare = re.fullmatch(r"(?:r\$\s*)?" + _NUM + r"\s*(?:reais|real)?(?:\s*(?:/|por|a)\s*(?:h|hora))?", msg.plain.strip(" .!"))
    return _parse_number(bare[1]) if bare else None


def _guided_known(entry):
    """Empresa que o passo a passo trata como conhecida: tem lançamento ativo ou cadastro de local.

    Só com lançamentos cancelados (por exemplo, um registro desfeito) ou só na agenda, ela volta a ser nova: o chat avisa e,
    em freelance, pergunta de novo como ela paga.
    """
    return bool(entry and (entry["has_rows"] or entry["workplace_id"] or entry.get("salary_saved")))


def _guided_set_source(d, name, known, entry=None):
    """Guarda a empresa da conversa. ``entry`` é a origem conhecida (histórico e cadastro), quando houver."""
    registered = bool(entry and entry.get("workplace_id"))
    if registered and d["category"] in ("freelance", "project") and entry.get("place_category") not in (None, d["category"]):
        # Um tipo por nome: o cadastro de outro tipo não vira cliente deste.
        d["source"], d["typing"] = None, False
        d.pop("maybe", None)
        other = "freelance" if entry["place_category"] == "freelance" else "projeto"
        return f"“{entry['name']}” está cadastrado como {other}. Escolha outro cliente ou outro nome."
    if not registered and entry and entry.get("salary_saved") and d["category"] != "salary":
        # Salário guardado pelo Rei (D3): o nome já tem tipo, e ele não vira local nem cliente.
        d["source"], d["typing"] = None, False
        d.pop("maybe", None)
        return f"“{entry['name']}” está cadastrada como salário. Escolha outro nome ou recomece o registro como salário."
    if not registered and entry and entry.get("has_rows") and entry.get("category") not in (None, d["category"]):
        # Rei 3 (C6): nome que só existe no histórico com outro tipo ("Empresa Beta" de salário) nunca vira este tipo em silêncio.
        d["source"], d["typing"] = None, False
        d.pop("maybe", None)
        other = CATEGORY_LABELS.get(entry["category"], entry["category"])
        return f"“{entry['name']}” aparece como {other} no histórico. Escolha outro nome ou recomece o registro como {other}."
    d["source"], d["known"], d["registered"], d["typing"] = name, bool(known), registered, False
    d.pop("maybe", None)
    # Forma do cadastro, para sugerir primeiro e para saber se a resposta troca a forma do cliente (issue #45).
    d["mode"] = d["rate"] = None
    d["workplace_id"] = entry.get("workplace_id") if registered else None
    d["place_mode"] = entry.get("place_mode") if registered else None
    d["place_amount"] = (entry.get("place_amount") or 0) if registered else None  # cadastro "varia": 0
    d["place_commission"] = bool(entry.get("place_commission")) if registered else False
    if known:
        if d["category"] == "project" and not registered:
            return f"“{name}” ainda sem forma de pagamento: cadastro junto com o lançamento."
        return True
    if d["category"] == "freelance":
        return f"“{name}” é nova: cadastro o local ao confirmar o lançamento."
    if d["category"] == "project":
        return f"“{name}” é nova: cadastro o cliente ao confirmar o lançamento."
    return f"“{name}” é nova: fica registrada ao confirmar o lançamento."


def _guided_date(d, msg, field):
    """Data respondida em uma etapa de data: True, um aviso (a pergunta é repetida) ou None."""
    answer, ref, situation = msg.plain.strip(" .!"), msg.ref, d["situation"]
    past = situation == "received" or (field == "work_date" and situation == "pending")
    if not d["typing"] and _OTHER_DATE.fullmatch(answer):
        d["typing"] = True
        return True
    if field == "date" and d["work_date"] and _SAME_DAY.fullmatch(answer):
        day = date.fromisoformat(d["work_date"])
    elif field == "date" and situation == "pending" and _NO_FORECAST.fullmatch(answer):
        day = ref  # sem previsão: fica para hoje e aparece em Esperando você
    else:
        tokens = [t for t in msg.dates if t["type"] != "sameday"]
        bare = re.fullmatch(r"(?:dia\s+)?(\d{1,2})(?:[.\-](\d{1,2}))?", answer)
        if not tokens and bare and 1 <= int(bare[1]) <= 31:
            tokens = _Message(f"{bare[1]}/{bare[2]}" if bare[2] else "dia " + bare[1], msg.state).dates
        if not tokens:
            return None
        if tokens[0]["type"] == "vague":
            return "Preciso do dia exato, como 28/12."
        day = _resolve(tokens[0], ref, "past" if past else "future")
        if not day:
            return f"Não reconheci a data {tokens[0]['text']}. Escreva como 20/12."
    iso, today, shown = day.isoformat(), ref.isoformat(), _day(day.isoformat(), ref)
    if situation == "received" and iso > today:
        return f"Recebimento não pode ter data futura ({shown})."
    if field == "work_date" and situation == "pending" and iso > today:
        return f"Trabalho já feito não pode ter data futura ({shown})."
    if field == "work_date" and situation == "scheduled" and iso < today:
        return f"Trabalho futuro precisa ser de hoje em diante ({shown})."
    if field == "date" and situation == "scheduled" and iso < today:
        return f"A previsão de pagamento precisa ser de hoje em diante ({shown})."
    d[field], d["typing"] = iso, False
    return True


def _guided_answer(d, msg):
    """Resposta esperada na etapa atual (botão ou texto equivalente): True, um aviso para repetir a pergunta ou None."""
    step, answer = d["step"], msg.plain.strip(" .!")
    if msg.is_question:
        return None  # uma pergunta ("o que tenho a receber?") nunca é a resposta da etapa
    if step == "category":
        kind = re.fullmatch(r"(?:e |eh |foi |um |uma )?(salario|projeto|freela|freelance)", answer)
        category = {"salario": "salary", "projeto": "project"}.get(kind[1], "freelance") if kind else \
            _strong_category(msg.blank) if len(msg.plain.split()) <= 4 else None
        if not category:
            return None
        d["category"] = category
        return True
    if step == "source":
        exact, maybe = _entry_for(msg.text.strip(" .!?"), msg.index), d.get("maybe")
        if maybe and not exact and _NEW_COMPANY.fullmatch(answer):
            return _guided_set_source(d, maybe["typed"], False)
        same = _entry_for(maybe["known"], msg.index) if maybe and not exact and _SAME_COMPANY.fullmatch(answer) else None
        if same:
            return _guided_set_source(d, same["name"], _guided_known(same), same)
        other = not maybe and _OTHER_COMPANY.fullmatch(answer)
        if other and not d["typing"]:
            # O botão "Outra empresa" sempre abre a digitação, mesmo que exista uma empresa com esse nome.
            d["typing"] = True
            return True
        if exact:
            return _guided_set_source(d, exact["name"], _guided_known(exact), exact)
        if other:
            return "Certo, é outra empresa."
        return None
    if step == "mode":
        if re.search(r"\bhoras?\b", answer):
            d["mode"] = "hourly"
        elif re.search(r"\bfix[oa]\b|\bpor trabalho\b|\bpor turno\b|\bpor evento\b|\bdiaria\b|\bfechado\b", answer):
            d["mode"] = "fixed"
        else:
            return None
        return True
    if step == "rate":
        if d["mode"] == "fixed" and re.fullmatch(r"(?:varia|depende|a combinar|combino|nao sei|sem valor)(?: .*)?", answer):
            d["rate"] = "0.00"
            return True
        value = _guided_amount(msg)
        if isinstance(value, int):
            d["rate"] = _money_str(value)
            return True
        return value
    if step == "situation":
        if re.search(r"\b(?:nao|nem)\s+(?:me\s+)?(?:recebi|pagaram)\b", answer):
            d["situation"] = "pending"
        elif re.search(r"\bfutur[oa]\b|\bcombinad[oa]\b|\bagend\w+|\bvou (?:fazer|trabalhar)\b|\bainda vou\b|\bvai acontecer\b", answer):
            d["situation"] = "scheduled"
        elif re.search(r"\b(?:recebi|recebido|pagaram|pagou|caiu|entrou)\b", answer) and not re.search(r"\bvao (?:me )?pagar\b|\ba receber\b|\bvou receber\b|\bme devem\b", answer):
            d["situation"] = "received"  # "já fiz e já recebi": o recebimento afirmado vence o "feito"
        elif re.search(r"\bfeito\b|\bvao (?:me )?pagar\b|\ba receber\b|\bfiz\b|\btrabalhei\b|\bvou receber\b|\bme devem\b", answer):
            d["situation"] = "pending"
        else:
            return None
        # "já recebi 200 ontem": o valor e o dia ditos junto com a situação já ficam anotados, em vez de serem perguntados de novo.
        value = _guided_amount(msg) if msg.amounts else None
        if isinstance(value, int):
            d["amount"] = _money_str(value)
        if d["situation"] == "received" and any(t["type"] not in ("vague", "sameday") for t in msg.dates):
            probe = dict(d)
            if _guided_date(probe, msg, "date") is True and probe["date"]:
                d["date"] = probe["date"]
        return True
    if step == "amount":
        rate = _guided_hourly_rate(d, msg.state)
        if rate and not re.search(r"r\$|\breais?\b", msg.plain):
            minutes = _guided_hours(answer)
            two_places = re.fullmatch(r"(\d{1,2})[,.](\d{2})", answer)
            if minutes and two_places:
                # Duas casas decimais ("20,00", "12,50") parecem dinheiro: pergunta, com um botão para cada leitura.
                d["hours_doubt"] = {"text": answer, "minutes": minutes, "cents": int(two_places[1]) * 100 + int(two_places[2])}
                return True
            if minutes:
                total = shift_amounts(minutes, rate, 0, 0, None)["total_cents"]
                d["amount"], d["minutes"] = _money_str(total), minutes
                d.pop("hours_doubt", None)
                return f"Anotei {minutes // 60}h{minutes % 60:02} × {_brl(rate)} = {_brl(total)}."
        value = _guided_amount(msg)
        if isinstance(value, int):
            d["amount"], d["minutes"] = _money_str(value), None
            d.pop("hours_doubt", None)
            return True
        return value
    if step in ("work_date", "date"):
        return _guided_date(d, msg, step)
    if _NO_LABEL.fullmatch(answer):
        d["label"] = ""
        return True
    return None


def _guided_hours(answer):
    """Horas respondidas na etapa do valor de um cliente por hora ("3:30", "3h30", "3,5", "3 horas"), em minutos, ou None."""
    text = re.sub(r"\s*(?:horas?|hrs?|hs)$", "h", answer.strip())
    try:
        return hours_minutes(text)
    except ValueError:
        return None  # fora de 1 minuto a 24 horas ("250"): segue como valor em reais


def _guided_reserved(answer):
    """Rótulo de botão ou resposta fechada de alguma etapa ("Sem descrição", "Outra data", "Já recebi"): não é nome de empresa."""
    plain = answer.strip(" .!?")
    return plain in _RESERVED_ANSWERS or any(pattern.fullmatch(plain) for pattern in (_OTHER_COMPANY, _OTHER_DATE, _NO_LABEL, _NO_FORECAST, _SAME_DAY, _GUIDED_START, _BROWSE))


def _guided_free_text(d, msg):
    """Etapas de texto livre: o nome de uma empresa e a descrição. Só chega aqui o que não é botão, consulta nem ajuda."""
    if d["step"] == "source":
        d.pop("maybe", None)  # um nome novo digitado vale mais do que a dúvida anterior
        if _guided_reserved(msg.plain):
            return None
        raw, words = " ".join(msg.text.split()).strip(" .!?"), msg.plain.split()
        generic = len(words) == 1 and words[0] in _GENERIC | _COMMON  # "bar", "projeto": sozinha, a palavra não é o nome de uma empresa
        plausible = bool(raw) and len(raw) <= 60 and len(words) <= 6 and any(c.isalpha() for c in raw) and not msg.is_question and not msg.dates \
            and words[0] not in _NOT_COMPANY and not generic
        found = msg.source(whole=not _launch_intent(msg)[0])
        if found and found.get("ambiguous"):
            d["typing"] = False
            return _clip(f"Tenho mais de uma parecida: {' ou '.join(found['ambiguous'][:4])}.", 160)
        if found and found.get("near") and plausible:
            # conversa-07: "Exemplo Eventos" para Bar Exemplo: pode ser outra; o Rei pergunta, como abaixo.
            d["maybe"], d["typing"] = {"known": found["near"], "typed": _display(raw, 0, len(raw))}, False
            return True
        if found and found["known"]:
            # O texto só contém ou lembra uma empresa conhecida ("Bar Exemplo Centro"): pode ser outra. Depois de "Outra empresa",
            # qualquer nome que não seja exatamente o dela abre a dúvida; antes, só quando há palavras a mais.
            entry = _entry_for(found["name"], msg.index)
            extra = set(_tokens(_key(raw))) - (entry["tokens"] if entry else set()) - _CONNECTORS - {"eh", "foi", "era", "acho", "que"}
            if plausible and (d["typing"] or extra):
                d["maybe"], d["typing"] = {"known": found["name"], "typed": _display(raw, 0, len(raw))}, False
                return True
            return _guided_set_source(d, found["name"], _guided_known(entry), entry)
        if found:
            # Aqui a pessoa está respondendo "qual o nome?": um número no fim ("Studio 54") faz parte do nome, não é um valor.
            start, end = found["span"]
            number = re.fullmatch(r"\s+\d{1,4}\s*[.!]*\s*", msg.norm[end:])
            return _guided_set_source(d, _display(msg.text, start, len(msg.norm.rstrip(" .!")) if number else end), False)
        if plausible:
            return _guided_set_source(d, _display(raw, 0, len(raw)), False)
        return None
    if d["step"] == "label":
        label = " ".join("".join(ch for ch in msg.text if ch.isprintable() or ch.isspace()).split())[:200].strip()
        if not label:
            return None
        d["label"] = label
        return True
    return None


def _guided_remind(d, msg, result, keep_options=False):
    """Acrescenta à resposta de um pedido feito no meio do passo a passo o lembrete da etapa em aberto, com os botões dela."""
    question, options = _guided_question(d, msg)
    if keep_options:
        options = result["options"]
    reminder = "Seu registro continua. " + (question.split("?")[0] + "?" if "?" in question else question)
    lines, room = result["reply"].split("\n"), REPLY_LIMIT - len(reminder) - 1
    while len(lines) > 1 and len("\n".join(lines)) > room:
        lines.pop()  # a resposta perde as últimas linhas inteiras, nunca o lembrete
    return {**result, "reply": _clip("\n".join(lines), room) + "\n" + reminder, "draft": d, "options": options}


def _guided_other_launch(d, msg):
    """A mensagem é outro lançamento escrito por extenso ("recebi 180 de <empresa> ontem"), e não a resposta da etapa."""
    intent, weak = _launch_intent(msg)
    if not intent or weak or msg.is_question or _direct_like(msg) or _not_a_launch(msg):
        return False
    found = msg.source()
    named = bool(found and found.get("name"))
    if msg.amounts and named:
        return True  # completo: valor e empresa
    if named and d["source"] and d["step"] != "source" and _key(found["name"]) != _key(d["source"]):
        return True  # de outra empresa
    dated = any(t["type"] not in ("vague", "sameday") for t in msg.dates)
    clear = {"scheduled": _SCHEDULE_VERB, "pending": _PENDING_VERB, "received": _RECEIVED_VERB}[intent].search(msg.blank)
    if not clear or bool(msg.amounts) + named + dated < 2:
        return False
    # Verbo claro com dois dados: antes da pergunta da situação nada se perde; depois dela, só quando a situação dita é outra.
    return d["step"] in ("category", "source", "mode", "rate") or bool(d["situation"] and intent != d["situation"])


def _guided_detour(d, msg):
    """Pedido claro de outra coisa no meio do passo a passo: recomeçar, turno, comandas ou um lançamento escrito por extenso.

    Passa na frente da resposta da etapa, inclusive nas de texto livre (nome da empresa e descrição).
    """
    restart = _guided_start(msg, d)
    if restart:
        return restart
    shift = bool(re.search(r"\b(?:entrei|comecei|cheguei|sai|encerrei|turno)\b", msg.blank)) and (d["step"] != "label" or bool(msg.times))
    result = _shift(msg) if shift else None
    # Comandas: com a palavra escrita ou, com turno em andamento, vários totais em linhas (nenhuma etapa espera isso).
    if not result and ("comanda" in msg.norm or (msg.state.get("active_shift") and "\n" in msg.text.strip())):
        result = _tickets(msg)
    if result:
        # O turno e as comandas seguem o caminho de sempre; o registro continua de onde parou. Na pergunta "Em qual trabalho?",
        # os botões são os dos clientes (cada um já traz o horário), e não os da etapa.
        pick = result["intent"] == "shift_start" and not result["proposal"] and bool(result["options"])
        if pick and isinstance(result.get("draft"), dict):
            d["shift_time"] = result["draft"].get("time")  # o nome digitado na próxima mensagem vira o cartão de início
        return _guided_remind(d, msg, result, keep_options=pick)
    if _guided_other_launch(d, msg):
        result = _register(msg)
        if result:
            result["reply"] = _fit(["Deixei de lado o registro anterior, incompleto.", _clip(result["reply"], REPLY_LIMIT - 70)])
            return result
    return None


def _guided_aside(d, msg):
    """Pedido claro no meio do passo a passo (consulta, ajuda, cancelamento): responde e lembra a etapa em aberto."""
    if d["step"] == "label" and not (msg.is_question or _HELP.search(msg.plain)):
        # Na descrição, o texto é a descrição. Só passam na frente os pedidos inequívocos: cancelar um lançamento (o pedido cita
        # o lançamento, e não só "o trabalho") e ver os últimos.
        explicit = _CANCEL_ASKED.search(msg.blank) and re.search(r"\b(?:lancamentos?|registros?|recebimentos?|agendamentos?|(?:pen)?ultim[oa]s?)\b", msg.blank)
        result = _cancel(msg) if explicit else None
        recent = None if result else _queries(msg)
        result = result or (recent if recent and recent["intent"] == "q_recent" else None)
    else:
        result = _example_or_simulation(msg) or _help_request(msg) or _cancel(msg) or _queries(msg) \
            or (_result(_incentive(msg.state), intent="incentive") if _INCENTIVE.search(msg.blank) and not msg.amounts else None) or _small_talk(msg)
    if not result:
        return None
    if result["draft"] and result["draft"].get("intent") == "q_pick":
        result = {**result, "draft": None}  # o "Qual delas?" de uma consulta no meio do passo a passo não tira o registro do lugar
    if result["draft"]:
        # Uma lista para escolher o cancelamento ocupa o lugar do registro: o chat avisa que ele ficou de lado.
        notice = "Deixei de lado o registro em andamento."
        return {**result, "reply": notice + "\n" + result["reply"]} if len(result["reply"]) + len(notice) + 1 <= REPLY_LIMIT else result
    return _guided_remind(d, msg, result)


def _guided_finish(d, msg):
    """Fim do passo a passo: as mesmas conferências do texto livre (duplicidade, pagamento já previsto) e o cartão com o resumo."""
    base = _new_draft(d["situation"], msg.state)
    base.update(source=d["source"], source_known=d["known"], amount=d["amount"], date=d["date"], work_date=d["work_date"], category=d["category"], chosen=True,
                guided_flow=True)  # o passo a passo já escolheu cada dado: sem a pergunta "é do trabalho de DD/MM?" (o cartão avisa)
    result = _evaluate(base, msg)
    proposal = result["proposal"]
    if not proposal:
        return result
    proposal["guided"] = True
    if proposal["kind"] != "receive":
        proposal["label"] = d.get("label") or _auto_label(proposal["kind"], proposal["income_category"])
        if _guided_asks_terms(d) and d["mode"] and not d.get("registered"):
            proposal["new_workplace"] = {"mode": d["mode"], "amount": d["rate"] or "0.00"}
        change = _guided_terms_change(d)
        if change:
            # Troca da forma do cliente cadastrado: vai no cartão e é gravada junto com o lançamento, na confirmação.
            proposal["workplace_id"], proposal["workplace_change"] = change["id"], change
        if d.get("minutes"):
            # Horas de cliente por hora: o servidor refaz a conta com o valor da hora e grava as horas nas condições.
            proposal["hours"] = f"{d['minutes'] // 60}:{d['minutes'] % 60:02}"
    elif d.get("label"):
        # Quitação de um valor que já estava lançado: a descrição dele não muda; o que a pessoa escreveu fica como observação.
        proposal["notes"] = d["label"]
    row = next((r for r in msg.state.get("ledger") or [] if r.get("id") == proposal.get("entry_id")), None)
    notes = [note for note in result["reply"].split("\n")[1:] if not note.startswith("Confira o ano")]  # o resumo já mostra o ano
    return _result(_fit([proposal_summary(proposal, msg.state["date"], row)] + notes), proposal, intent="guided_done")


def _guided(d, msg):
    """Uma resposta dentro do passo a passo."""
    d["turns"] += 1
    shift_time = d.pop("shift_time", None)  # horário de "entrei 18h10" à espera do cliente: vale só para a mensagem seguinte
    picked = _shift_pick_answer(msg, shift_time) if shift_time else None
    if picked:
        return _guided_remind(d, msg, picked, keep_options=not picked["proposal"] and bool(picked["options"]))
    detour = _guided_detour(d, msg)
    if detour:
        return detour
    outcome = _guided_answer(d, msg)
    if outcome is None:
        aside = _guided_aside(d, msg)
        if aside:
            return aside
        outcome = _guided_free_text(d, msg)
    if outcome is None:
        d["misses"] += 1
        if d["misses"] >= 3:
            return _result("Não consegui continuar e parei aqui. Nada foi gravado. Para recomeçar, toque em “Fazer um registro”.",
                           intent="draft_cleared", options=_START_OPTIONS[:1])
        return _guided_ask(d, msg, "Não entendi.", " Para sair, escreva “cancelar”.")
    d["misses"] = 0
    return _guided_ask(d, msg, outcome if isinstance(outcome, str) else "")


def _guided_start(msg, d=None):
    """Começo do passo a passo: "fazer um registro", "lançar", "quero lançar um trabalho" (sem valor, empresa nem data).

    Com um passo a passo já aberto, o mesmo pedido recomeça do início, em qualquer etapa.
    """
    if msg.amounts or msg.known or any(t["type"] != "rel" or t["delta"] for t in msg.dates) or not _GUIDED_START.fullmatch(msg.plain.strip(" .!")):
        return None
    lead = ""
    if d and d.get("intent") == "guided":
        lead = "Recomecei o registro do início." if d.get("category") else ""
    elif d and d.get("intent") in (None, "received", "pending", "scheduled"):
        lead = "Deixei de lado o lançamento anterior, incompleto."
    return _guided_ask(_guided_new(msg.state, _strong_category(msg.blank)), msg, lead)


# ---------------------------------------------------------------- abertura do dia

def day_greeting(hour):
    """Saudação pelo horário de São Paulo: 00h–12h bom dia, 12h–18h boa tarde, 18h–00h boa noite."""
    return "Bom dia" if hour < 12 else "Boa tarde" if hour < 18 else "Boa noite"


def _owner(state):
    return " ".join(str(state.get("owner") or "").split())[:40]


def day_opening(state, hour):
    """Primeira conversa do dia: saudação, progresso só com o recebido (#88) e a pergunta do dia. A hora vem de fora: aqui não há relógio."""
    try:
        name = _owner(state)
        greeting = day_greeting(int(hour)) + (f", {name}!" if name else "!")
        reply = _fit([greeting, _rei_progress_line(state), "Vamos fazer algum registro hoje ou veio só conferir?"])
    except Exception:  # retrato estranho não impede a saudação
        greeting = day_greeting(hour if isinstance(hour, int) else 12) + "!"
        reply = greeting + "\nVamos fazer algum registro hoje ou veio só conferir?"
    options = [_option("Fazer um registro", "fazer um registro"), _option("Só vim conferir", "só vim conferir"), _option("Quanto falta?", "quanto falta?")]
    return {"greeting": greeting, "reply": reply, "options": options}


def _browse(msg, draft):
    """"Só vim conferir": o chat agradece em uma frase e pede para fechar o painel. Nada muda."""
    if not _BROWSE.fullmatch(msg.plain.strip(" .!")):
        return None
    name = _owner(msg.state)
    return _result(f"Valeu por conferir{', ' + name if name else ''}! Para registrar algo, é só abrir o chat.", draft=draft, intent="day_browse", close=True)


# ---------------------------------------------------------------- passos sem rascunho

def _example_or_simulation(msg):
    text = msg.blank
    if _EXAMPLE.search(text):
        if re.search(r"\bposso (?:escrever|mandar|digitar)\b", text):
            return _result("Pode. Escreva sem aspas que eu monto o cartão. Nada foi lançado agora.", intent="no_launch")
        return _result("Só um exemplo: nada foi lançado. Para lançar, escreva sem o “por exemplo”.", intent="no_launch")
    if _HYPOTHESIS.search(text) or _PACE.search(text):
        return _simulate(msg)
    return None


def _help_request(msg):
    return _result(_help(msg.state), intent="help", options=_START_OPTIONS) if _HELP.search(msg.plain) else None


def _small_talk(msg):
    who = _who(msg)  # Rei 3: "quem é você?"
    if who:
        return who
    words = len(msg.plain.split())
    if words <= 5 and _GREETING.match(msg.plain):
        hello = _hello(msg.state)  # Rei 3 (A9): "oi rei" com o nome e o progresso, pelo catálogo da voz
        return _result(hello or "Olá! Posso lançar um trabalho, cancelar o último lançamento ou dizer quanto falta.", intent="greeting", options=_START_OPTIONS)
    if words <= 5 and _THANKS.search(msg.plain):
        return _result("Por nada!", intent="thanks")
    return None


def _not_a_launch(msg):
    """Travas: pergunta, negação, fato que não aconteceu, desejo, incerteza e meta nunca viram proposta."""
    text = msg.blank
    if msg.is_question:
        return _unknown(msg.state)
    if re.search(r"\breceb\w+\s+(?:\d+\s+|(?:um|uma|uns|umas|o|a|os|as)\s+)?(?:mensage\w+|ligac\w+|e-?mails?|convites?|propostas?|recados?|noticias?|visitas?)\b", text):
        return _unknown(msg.state)
    if re.search(r"\bnao (?:trabalhei|fiz|fui)\b", text):
        return _result("Certo, nada foi lançado.", intent="no_launch")
    negated = _NEGATED_RECEIPT.search(text)
    unreal = _UNREAL.search(_NEGATED_RECEIPT.sub(" ", text))
    if unreal or (negated and not _WORK_DONE.search(text)):
        # "não recebi", "nunca recebi", "ainda não foi pago", "deveria ter recebido", "quase recebi": mostra o que consta, sem lançar.
        about_money = negated or re.search(r"\breceb\w+|\bpag\w+|\bpix\b|\bcai\w*|\bentrou\b|\bveio\b|\bdeposit\w+|\btransfer\w+", text)
        if about_money and msg.known_source():
            return _result(_q_receivable(msg, statement=True), intent="q_receivable")
        return _result("Certo, nada foi lançado.", intent="no_launch")
    if re.search(r"\b(?:queria|quero|gostaria de)\s+(?:receber|ganhar)\b|\bacho que\b|\btalvez\b|\buns \d", text):
        return _result("Não lancei nada: ainda não é certo. Quando for, escreva “agendar 300 de <empresa> para <data>”.", intent="no_launch")
    if re.search(r"\b(?:minha|a) meta (?:e|de|sera|vai ser)\b", text):
        return _result("O chat não altera a meta: use “Ajustar meta” no painel. Nada foi lançado.", intent="no_launch")
    return None


def _launch_then_question(msg):
    """Lançamento e pergunta na mesma mensagem ("recebi 180 do Bar X ontem, quanto falta?"): monta o lançamento e avisa da pergunta."""
    if not msg.is_question:
        return None
    cut = [m for m in re.finditer(r"[,;.!]\s+", msg.text)]
    if not cut:
        return None
    head, tail = _Message(msg.text[:cut[-1].start()], msg.state), _Message(msg.text[cut[-1].end():], msg.state)
    intent, weak = _launch_intent(head)
    if not tail.is_question or head.is_question or not intent or weak or not (head.amounts and head.source()) or _not_a_launch(head) or _example_or_simulation(head):
        return None
    result = _register(head)
    if result:
        result["reply"] = _fit([_clip(result["reply"], REPLY_LIMIT - 80), "Montei só o lançamento. Pergunte de novo depois de confirmar."])
    return result


def _without_draft(msg):
    """Precedência das regras para uma mensagem sem rascunho em aberto."""
    for step in (_example_or_simulation, _like_start, _help_request, _shift, _tickets, _cancel, _launch_then_question, _queries):
        result = step(msg)
        if result:
            return result
    if _INCENTIVE.search(msg.blank) and not msg.amounts:
        return _result(_incentive(msg.state), intent="incentive")
    talk = _small_talk(msg)
    if talk and not _launch_intent(msg)[0]:
        return talk
    result = _not_a_launch(msg) or _register(msg) or _verbless(msg)
    if result:
        return result
    if re.fullmatch(r"(?:r\$\s*)?[\d.,]+(?:\s*reais)?", msg.plain):
        # Sem rascunho, um número solto não diz nada às regras: com IA configurada, a mensagem segue para ela.
        return _result("Recebi só um número. Para lançar, escreva por exemplo “recebi 200 de <empresa> hoje”.", understood=False, intent="help")
    return _unknown(msg.state)


def _open_guided_card(state):
    """Cartão do passo a passo que ainda espera a escolha, quando ele é o último cartão da conversa e continua recente."""
    messages = [m for m in state.get("messages") or [] if isinstance(m, dict)]
    for age, message in enumerate(reversed(messages)):
        card = message.get("proposal")
        if isinstance(card, dict):
            waiting = card.get("guided") is True and card.get("status") == "pending" and isinstance(card.get("id"), str) and card["id"]
            return card if waiting and age <= CARD_LOOKBACK else None
    return None


def _guided_card_words(card, msg, gives_up):
    """A pessoa escreveu em vez de tocar em um dos três botões do cartão. Descartar pode ser por escrito; gravar, só no cartão."""
    answer, state = msg.plain.strip(" .!"), msg.state
    if gives_up or _CARD_DISCARD.fullmatch(answer):
        row = next((r for r in state.get("ledger") or [] if r.get("id") == card.get("entry_id")), None) if card.get("entry_id") else None
        cents = _cents_of((card.get("amounts") or [None])[0]) if card.get("amounts") else (row or {}).get("amount_cents")
        source = str(card.get("source") or (row or {}).get("source") or "").strip()
        what = " de ".join(part for part in (_brl(cents) if cents else "", _clip(source, 60)) if part)
        return _result(f"Descartei o registro{' de ' + what if what else ''} que esperava confirmação. Nada foi gravado.", intent="guided_discard", discard=card["id"])
    confirm = "Confirmar" if card.get("kind") == "workplace" else "Confirmar lançamento"  # o cartão de cadastro mostra [Confirmar]
    if _CARD_CONFIRM.fullmatch(answer):
        return _result(f"Para gravar, toque em “{confirm}” no cartão. Por mensagem não confirmo: você confere antes.", intent="guided_card")
    if _CARD_EDIT.match(answer) and len(answer.split()) <= 8 and not _launch_intent(msg)[0]:
        return _result(f"Para mudar algo, toque em “Corrigir” no cartão e depois em “{confirm}”.", intent="guided_card")
    return None


# ---------------------------------------------------------------- Rei 2: respostas curtas, voltar, mesmo lugar e "cancela"

_LAUNCH_INTENTS = (None, "received", "pending", "scheduled")
_TRAIL_FIELDS = ("source", "amount", "intent", "done", "category", "date", "work_date", "mode", "rate", "term")
_NEW_PLACE_KEYS = {"mode": "new_mode", "rate": "new_rate", "term": "new_term"}  # Rei 3: etapas da empresa nova no "voltar"
_LINEAGE = "_rei_lineage"  # marca de processamento: o rascunho da resposta continua o rascunho recebido (nunca é gravada)
_SAME_PLACE_SPAN = re.compile(r"(?:\b(?:n[oa]|em|d[oa])\s+)?\bmesmo (?:lugar|local)\b|\bno mesmo\s*(?=$|[.,;!?])|\bla de novo\b")
_DISCARD_CARD_ONLY = re.compile(r"(?:(?:pode|melhor) )?(?:apaga|apague|apagar)(?: (?:isso|esse|este|essa|esse cartao|o cartao))?(?: ai| dai)?(?:,? por favor)?[.!]*"
                                r"|(?:(?:ah|ja|entao),? )?nao quero mais(?: isso| esse| esse cartao)?(?:,? por favor)?[.!]*")
_CANCEL_THIS = re.compile(r"(?:(?:quero|queria|pode|melhor) )?(?:cancela|cancelar|cancele)(?: (?:isso|esse|este|essa|esse cartao|o cartao|esse registro))?(?: ai| dai)?(?:,? por favor)?[.!]*")
_KEEP_ENTRY = re.compile(r"(?:pode )?(?:manter|mantem|mantenha|manter o lancamento|nao|n|deixa|deixa como esta|nao cancela|nao cancelar)")
_CANCEL_ENTRY_WORDS = re.compile(r"(?:sim,? )?(?:quero )?(?:cancelar|cancela)(?: o)?(?: lancamento)?|sim|s")
_WEEKDAY_ALONE = r"(?:segunda|terca|quarta|quinta|sexta)(?:\s*-?\s*feira)?"
_ASKING_INTENTS = ("register_incomplete", "step_back")
_PANEL_KEYS = ("proposal:", "discard:")  # mensagens gravadas por ações do painel, não pela conversa (contrato 2.4)
_DISCARDABLE = ("payment", "pending", "scheduled", "receive")


def _is_launch_draft(d):
    return isinstance(d, dict) and d.get("intent") in _LAUNCH_INTENTS


def _clean_asked_options(options):
    """``asked_options`` do rascunho: até 8 botões, rótulo e valor com até 40 caracteres (aceita só os rótulos, como o corpus)."""
    out = []
    for option in options if isinstance(options, list) else []:
        if isinstance(option, dict) and isinstance(option.get("label"), str) and isinstance(option.get("value"), str) and option["label"] and option["value"]:
            out.append({"label": option["label"][:ASKED_OPTION_LIMIT], "value": option["value"][:ASKED_OPTION_LIMIT]})
        elif isinstance(option, str) and option:
            out.append({"label": option[:ASKED_OPTION_LIMIT], "value": option[:ASKED_OPTION_LIMIT]})
    return out[:MAX_OPTIONS]


def _clean_trail(trail):
    """``trail`` do rascunho: até 5 passos ``{field, before}``, com ``before`` só escalar (texto de até 40 caracteres, centavos ou nada).

    Nome cortado no "voltar" só volta a ser a resposta anterior; o nome inteiro é perguntado de novo pela pergunta repetida."""
    out = []
    for step in trail if isinstance(trail, list) else []:
        if not isinstance(step, dict) or step.get("field") not in _TRAIL_FIELDS:
            continue
        before = step.get("before")
        if isinstance(before, bool) or not (before is None or isinstance(before, (str, int))):
            continue
        out.append({"field": step["field"], "before": before[:ASKED_OPTION_LIMIT] if isinstance(before, str) else before})
    return out[-TRAIL_LIMIT:]


def _trail_value(d, field):
    if field == "done":
        return None
    value = d.get(_NEW_PLACE_KEYS.get(field, field))
    return value if value is None or isinstance(value, (str, int)) and not isinstance(value, bool) else None


def _restore(d, field, before, index):
    """Desfaz a resposta a uma pergunta: o campo volta ao que era, com o que depende dele."""
    if field == "source":
        d["source"], d["candidates"] = before, []
        d["source_known"] = bool(before and _entry_for(before, index))
        d.pop("source_guess", None)
    elif field == "amount":
        d["amount"], d["amount_options"] = before, []
        d.pop("unit_hint", None)
    elif field == "done":
        d["intent"], d["ask_done"] = None, True
    elif field == "date":
        d["date"], d["rejected_date"] = before, None
        for flag in ("vague", "no_forecast", "pay_same_day"):
            d.pop(flag, None)
    elif field == "work_date":
        d["work_date"], d["skip_work_date"] = before, False
    elif field in _NEW_PLACE_KEYS:
        d[_NEW_PLACE_KEYS[field]] = before
        if field == "term":
            d.pop("term_skipped", None)
    else:
        d[field] = before


def _step_back(d, msg):
    """"voltar": desfaz a última resposta e repete a pergunta dela, com os botões. Sem passos guardados, repete a atual."""
    ref, trail = msg.state["date"], _clean_trail(d.get("trail"))
    nd = _copy_draft(d)
    nd["turns"] += 1
    nd["misses"] = 0
    if not trail:
        field = d.get("asked") or "source"
        return _result(_clip("Essa é a primeira pergunta. " + _question(nd, field, msg.index, ref)), draft=nd, intent="step_back",
                       options=_draft_options(nd, field, msg))
    step = trail.pop()
    _restore(nd, step["field"], step["before"], msg.index)
    nd["trail"], nd["asked"] = trail, step["field"]
    nd["missing"] = [step["field"]] + [m for m in d.get("missing") or [] if m != step["field"]]
    return _result(_clip("Voltei uma pergunta. " + _question(nd, step["field"], msg.index, ref)), draft=nd, intent="step_back",
                   options=_draft_options(nd, step["field"], msg))


def _short_reply(d, msg, slot):
    """Resposta curta à última pergunta do Rei (rei_language.short_answer): "o segundo", "2", "sim", "duzentos e cinquenta".

    Devolve ``(mensagem, resultado)``: a mensagem trocada pelo valor do botão escolhido (como se a pessoa o tivesse tocado), ou
    um resultado já montado quando a escolha não existe. Nada aqui grava ou confirma: o cartão continua obrigatório."""
    state, intent = msg.state, d.get("intent")
    if intent in _LAUNCH_INTENTS and d.get("asked"):
        asked, options = d["asked"], _clean_asked_options(d.get("asked_options"))
        bare = msg.plain.strip(" .!")
        if (asked in ("date", "work_date", "rate", "term") and re.fullmatch(r"\d+", bare)) or re.fullmatch(_WEEKDAY_ALONE, bare):
            # "5" na pergunta da data é o dia 5, não o quinto botão; "sexta" sozinha é sempre dia da semana, nunca a 6ª opção.
            return msg, None
        # Na pergunta do dia do trabalho, como na da data, "sexta" e "segunda" são dias da semana, nunca a 6ª ou a 2ª opção.
        sense = "date" if asked == "work_date" else asked
        if asked == "amount" and d.get("commission"):
            sense = "commission"  # Rei 3 (A11): "o primeiro" escolhe um dos dois totais da pergunta da comissão
        answer = rei_language.short_answer(msg.norm, sense, options)
        if not options and asked != "amount" and not re.fullmatch(r"\d+", msg.plain.strip(" .!")) \
                and rei_language.short_answer(msg.norm, sense, ["-"] * MAX_OPTIONS)["kind"] == "option":
            # "o segundo" sem botões na pergunta (rascunho antigo, sem asked_options): nunca vira o nome de uma empresa "Segundo".
            nd = _copy_draft(d)
            nd["turns"] += 1
            return msg, _result(_clip("Essa pergunta não tem opções numeradas. " + _question(nd, asked, msg.index, state["date"])), draft=nd,
                                intent="register_incomplete", options=_draft_options(nd, asked, msg))
        if answer["kind"] == "option":
            if answer["value"] is None:
                nd = _copy_draft(d)
                nd["turns"] += 1
                count = answer.get("count") or len(options)
                return msg, _result(_clip(f"Só há {_plural(count, 'opção', 'opções')}. " + _question(nd, asked, msg.index, state["date"])), draft=nd,
                                    intent="register_incomplete", options=[_option(o["label"], o["value"]) for o in options])
            return _Message(answer["value"], state, slot), None
        if answer["kind"] == "amount":
            return _Message(_brl(answer["value"]), state, slot), None
        if answer["kind"] in ("yes", "no") and asked in ("intent", "done"):
            word = "sim" if answer["kind"] == "yes" else "ainda não" if asked == "intent" else "não"
            return _Message(word, state, slot), None
        if asked == "amount" and _OTHER_AMOUNT.fullmatch(msg.plain.strip(" .!")):
            nd = _copy_draft(d)
            nd["turns"] += 1
            # Mesma pergunta, sem botões: os botões dela continuam valendo no rascunho (a intenção não refaz asked_options).
            return msg, _result("Qual o valor? Escreva só o número, como 250.", draft=nd, intent="amount_typing")
        return msg, None
    if intent in ("receipt_job", "cancel_confirm", "card_choice"):
        answer = rei_language.short_answer(msg.norm, None, [])
        if answer["kind"] in ("yes", "no"):
            return _Message("sim" if answer["kind"] == "yes" else "não", state), None
    if intent == "cancel_pick" and not re.fullmatch(r"\d+", msg.plain.strip(" .!")):
        if re.fullmatch(r"(?:o |a )?ultim[oa](?: (?:lancamento|da lista|opcao))?", msg.plain.strip(" .!?")):
            # A lista vem do mais novo para o mais antigo: "o último" pode ser o lançamento mais recente (o 1) ou o fim da lista.
            # O Rei não escolhe por conta própria: mostra a lista de novo e pede o número.
            ledger = {r["id"]: r for r in state.get("ledger") or [] if r.get("status") != "cancelled"}
            rows = [ledger[i] for i in d.get("candidates") or [] if i in ledger]
            if rows:
                return msg, _cancel_pick(rows, state, "“Último” pode ser o mais recente (o 1) ou o fim da lista. Responda com o número.")
        picks = [str(i + 1) for i in range(len(d.get("candidates") or []))]
        answer = rei_language.short_answer(msg.norm, "pick", picks)
        if answer["kind"] == "option" and answer["value"]:
            return _Message(answer["value"], state), None
    return msg, None


def _chat_memory_place(state, index):
    """Lugar do último lançamento confirmado pelo chat (``state.chat_memory``, calculado pelo servidor e nulo depois do DRAFT_IDLE)."""
    memory = state.get("chat_memory")
    name = memory.get("source") if isinstance(memory, dict) else None
    return _entry_for(name, index) if isinstance(name, str) and name.strip() else None


def _same_place(msg, slot):
    """"no mesmo lugar": troca o trecho pelo lugar guardado (ou o apaga, sem lugar guardado). Devolve (mensagem, nome ou "")."""
    entry = _chat_memory_place(msg.state, msg.index)
    text = msg.text
    for m in reversed(list(_SAME_PLACE_SPAN.finditer(msg.norm))):
        text = text[:m.start()] + ((" em " + entry["name"] + " ") if entry else " " * (m.end() - m.start())) + text[m.end():]
    return _Message(text, msg.state, slot), (entry["name"] if entry else "")


def _same_place_launch(msg, place):
    """Lançamento com "mesmo lugar". Sem verbo ("e amanhã mais 150 no mesmo lugar"), o Rei pergunta a situação: o tipo do último
    lançamento não está em ``chat_memory`` e não é presumido."""
    result = _register(msg)
    if result is None:
        d = _new_draft(None, msg.state)
        _apply_message(d, msg)
        result = _evaluate(d, msg)
    lead = f"Mesmo lugar: {place}." if place else "Não tenho guardado o lugar do último registro."
    result["reply"] = _clip(lead + " " + result["reply"])
    return result


def _last_rei_card(state):
    """Cartão da última mensagem do Rei, se ainda espera confirmação. Mensagens gravadas por ações do painel não contam."""
    for message in reversed([m for m in state.get("messages") or [] if isinstance(m, dict)]):
        if message.get("role") != "assistant" or str(message.get("request_key") or "").startswith(_PANEL_KEYS):
            continue
        card = message.get("proposal")
        waiting = isinstance(card, dict) and card.get("status") == "pending" and isinstance(card.get("id"), str) and card["id"]
        return card if waiting else None
    return None


def _cancel_card(card, state):
    """"cancela" com o cartão do Rei esperando: um lançamento novo é descartado; um cancelamento de lançamento só é perguntado."""
    if card.get("kind") in _DISCARDABLE:
        return _result("Beleza, não anotei nada.", intent="card_discard", discard=card["id"])
    if card.get("kind") == "cancel_entry":
        draft = {"v": DRAFT_VERSION, "intent": "card_choice", "card": card["id"], "day": state["date"], "turns": 0, "misses": 0}
        return _result("Esse cartão cancela um lançamento que já está gravado. Quer cancelar o lançamento ou manter como está?", draft=draft,
                       intent="card_choice", options=[_option("Cancelar lançamento", "cancelar lançamento"), _option("Manter", "manter")])
    return None


def _card_choice(d, msg):
    """Resposta a "Quer cancelar o lançamento ou manter?". Manter descarta o pedido; cancelar, só pelo botão do cartão."""
    answer = msg.plain.strip(" .!")
    keep, cancel = _KEEP_ENTRY.fullmatch(answer), _CANCEL_ENTRY_WORDS.fullmatch(answer)
    if not (keep or cancel):
        return None
    card = next((m.get("proposal") for m in msg.state.get("messages") or [] if isinstance(m, dict) and isinstance(m.get("proposal"), dict)
                 and m["proposal"].get("id") == d.get("card")), None)
    if not card or card.get("status") != "pending":
        return _result("Esse cartão já foi confirmado ou descartado. Nada mudou.", intent="card_choice")
    if keep:
        return _result("Certo, o lançamento continua como está. Descartei o pedido de cancelamento.", intent="card_discard", discard=card["id"])
    return _result("Para cancelar, toque em “Cancelar lançamento” no cartão. Por mensagem não cancelo: você confere antes.", intent="card_choice")


def _orphan(msg):
    """"sim", "não", "o segundo" sem pergunta em aberto: explica, sem cancelar nem lançar nada."""
    answer = rei_language.short_answer(msg.norm, None, [])
    picked = rei_language.short_answer(msg.norm, "date", ["1"] * MAX_OPTIONS)  # "date": "segunda" e "sexta" são dias, não ordinais
    if answer["kind"] not in ("yes", "no") and not (picked["kind"] == "option" and not re.fullmatch(r"\d+", msg.plain.strip(" .!"))):
        return None
    card = _last_rei_card(msg.state)
    if card and answer["kind"] == "no":
        # "não" com o cartão esperando: a orientação é a do botão que recusa o cartão, nunca a de tocar em Confirmar. No cartão de
        # cancelamento, Confirmar cancela um lançamento gravado: quem diz "não" quer o “Manter”.
        if card.get("kind") == "cancel_entry":
            return _result("Se não quer cancelar, toque em “Manter” no cartão. O lançamento continua como está.", intent="orphan_short_answer")
        # Rei 3: todo cartão mostra o link "Descartar" (static/assistant.js, discardLink), no lugar do "Cancelar"/"Desfazer" de antes.
        extra = " (ou escreva “cancela”)" if card.get("kind") in _DISCARDABLE else ""
        return _result(f"Se não quer gravar, toque em “Descartar” no cartão{extra}.", intent="orphan_short_answer")
    if card:
        button = "Confirmar lançamento" if card.get("guided") and card.get("kind") != "workplace" else "Confirmar"
        return _result(f"Para gravar, toque em “{button}” no cartão. Por mensagem não confirmo: você confere antes.", intent="orphan_short_answer")
    return _result("Não sei a que essa resposta se refere: não tenho pergunta em aberto. Quer fazer um registro ou saber quanto falta?",
                   intent="orphan_short_answer", options=_START_OPTIONS)


# Valor do botão [Já recebi] do bom dia (``rei_messages.received_value``): "recebi R$ 200,00 de Clínica Sol previsto para 27/12".
DUE_HINT = re.compile(r"(\s*recebi R\$ [0-9.]+,[0-9]{2} de \S.*?) previsto para ([0-9]{2}/[0-9]{2}(?:/[0-9]{4})?)\s*")
_DUE_HINT_KEY = "_rei_due_hint"


def _interpret(text, state, draft):
    result = _respond(text, state, draft)
    _finish_draft(result, _valid_draft(draft, state))
    return result


def _respond(text, state, draft):
    d = _valid_draft(draft, state)
    if len(text) > MAX_TEXT:
        return {**_unknown(state), "draft": d}
    hint = DUE_HINT.fullmatch(text)
    if hint:
        # Botão [Já recebi] do bom dia: "previsto para 27/12" marca a linha lembrada e nunca vira a data do recebimento.
        text, state = hint[1], {**state, _DUE_HINT_KEY: hint[2]}
    text = rei_language.fix_verb_typos(text, _norm(text))[0]  # "recbi", "agnda", "fata": tabela fechada, sem busca aproximada
    launch = _is_launch_draft(d)
    if launch and d.get("asked"):
        d[_LINEAGE] = True
    slot = launch and d.get("asked") == "amount"
    msg = _Message(text, state, slot)
    if not msg.plain.strip(" ."):
        return _result(_help(state), draft=d, understood=False, intent="help", options=_START_OPTIONS)
    special = _rei3_before(d, msg)  # Rei 3: [Terminar]/[Descartar], [Ainda não], cadastro em andamento, link do formulário
    if special:
        return special
    place = None
    if rei_language.same_place(msg.norm):
        msg, place = _same_place(msg, slot)
    if launch and rei_language.step_back(msg.norm):
        return _step_back(d, msg)
    if d and d.get("intent") != "guided":
        msg, ready = _short_reply(d, msg, slot)
        if ready:
            return ready
    if d and d.get("intent") == "card_choice":
        chosen = _card_choice(d, msg)
        if chosen:
            return chosen
    answer = msg.plain.strip(" .!")
    guided = d if d and d["intent"] == "guided" else None
    if guided and guided["step"] == "label" and _NO_LABEL.fullmatch(answer):
        return _guided(guided, msg)  # "não precisa" na pergunta da descrição é "sem descrição", não uma desistência
    alone = bool(_CANCEL_ALONE.fullmatch(msg.plain))
    # "esquece", "deixa pra lá" com o cartão esperando: descartam o cartão, como "cancela" (nunca "Nada foi lançado" com o Confirmar na tela).
    # "apaga isso" e "não quero mais" (decisão do dono, 30/12/2026) só valem com um cartão esperando; sem cartão, nada muda.
    if not d and (alone or _CANCEL_THIS.fullmatch(answer) or _GIVE_UP_ONLY.fullmatch(answer) or _DISCARD_CARD_ONLY.fullmatch(answer)):
        card = _last_rei_card(state)
        handled = _cancel_card(card, state) if card and not card.get("guided") else None
        if handled:
            return handled
    # Nas etapas de texto livre do passo a passo (nome da empresa e descrição), "não precisa de nota" é texto: só a desistência dita sozinha encerra.
    free_text = bool(guided) and (guided["step"] == "label" or (guided["step"] == "source" and guided["typing"]))
    gives_up = bool(_GIVE_UP_ONLY.fullmatch(answer)) if free_text else bool(_GIVE_UP.search(msg.plain))
    if not d:
        card = _open_guided_card(state)
        handled = _guided_card_words(card, msg, gives_up or alone) if card else None
        if handled:
            return handled
    if gives_up or alone:
        if d and d["intent"] not in ("cancel_confirm",):
            return _result("Tudo bem. Nada foi lançado.", intent="draft_cleared")
        if alone:
            confirm = {"v": DRAFT_VERSION, "intent": "cancel_confirm", "day": state["date"], "turns": 0, "misses": 0}
            return _result("Quer cancelar o último lançamento? Responda “sim” e eu mostro os mais recentes.", draft=confirm,
                           intent="cancel_confirm", options=[_option("Sim", "sim"), _option("Não", "não")])
        return _result("Tudo bem. Nada foi lançado.", intent="no_launch")
    if not d:
        if rei_language.step_back(msg.norm):
            return _result("Não há pergunta em aberto para voltar. Quer fazer um registro ou saber quanto falta?", intent="step_back_empty",
                           options=_START_OPTIONS)
        orphan = _orphan(msg)
        if orphan:
            return orphan
    browse = _browse(msg, d)
    if browse:
        return browse
    if guided:
        return _guided(guided, msg)
    start = _guided_start(msg, d)
    if start:
        return start
    if d:
        result = _with_draft(d, msg)
        if result:
            return result
    elif place is not None and not msg.is_question:
        return _same_place_launch(msg, place)
    return _without_draft(msg)


def _finish_draft(result, before):
    """Rei 2: o rascunho da resposta guarda os botões da pergunta (asked_options) e, quando continua o rascunho recebido e a pergunta
    mudou, o passo para o "voltar" (trail). A marca de processamento nunca sai daqui."""
    draft = result.get("draft")
    if not isinstance(draft, dict):
        return
    lineage = draft.pop(_LINEAGE, False)
    if isinstance(draft.get("saved"), dict):
        draft["saved"].pop(_LINEAGE, None)
    if not _is_launch_draft(draft):
        return
    if "trail" in draft:
        draft["trail"] = _clean_trail(draft["trail"])
    asked = before.get("asked") if isinstance(before, dict) else None
    if lineage and asked and draft.get("asked") and draft["asked"] != asked and result.get("intent") != "step_back":
        draft["trail"] = (_clean_trail(before.get("trail")) + [{"field": asked, "before": _trail_value(before, asked)}])[-TRAIL_LIMIT:]
    if not draft.get("asked"):
        draft.pop("asked_options", None)
    elif result.get("intent") in _ASKING_INTENTS or draft["asked"] != asked:
        # A resposta fez (ou repetiu) a pergunta: os botões dela são os que "o segundo" e "2" escolhem. Uma consulta no meio do
        # caminho ("quanto falta?") mantém o rascunho como estava, com os botões da pergunta que continua em aberto.
        options = [o for o in result.get("options") or [] if isinstance(o, dict) and o.get("label") and o.get("value")][:MAX_OPTIONS]
        draft["asked_options"] = _clean_asked_options(options)


def interpret(text, state, draft=None):
    """Interpreta uma mensagem do chat.

    Devolve ``{"reply", "proposal", "draft", "understood", "intent", "options", "close", "discard"}``: ``options`` são os botões de
    resposta rápida (``{"label", "value"}``), ``close`` pede para o painel do chat fechar e ``discard`` é o id do cartão do passo a
    passo, ainda não confirmado, que a pessoa pediu por escrito para descartar (quem descarta é o servidor). A função é pura:
    não lê relógio, banco nem rede, não altera ``state`` nem ``draft`` e nunca grava nada.
    """
    try:
        result = _interpret(text if isinstance(text, str) else "", state, draft)
    except Exception:  # entrada estranha nunca derruba o chat: vira uma orientação, sem proposta e sem rascunho
        result = _result(_FALLBACK, understood=False, intent="unknown")
    result["reply"] = _clip(result["reply"]) or _FALLBACK
    if result["proposal"] and result["proposal"].get("kind") not in PROPOSAL_KINDS:
        result["proposal"] = None
    result["options"] = [o for o in result.get("options") or [] if isinstance(o, dict) and o.get("label") and o.get("value")][:MAX_OPTIONS]
    result["close"] = bool(result.get("close"))
    result["discard"] = result.get("discard") if isinstance(result.get("discard"), str) and result.get("discard") else None
    return result


# ---------------------------------------------------------------------------------------------------------------------------
# Rei 3 (3.16.0), fatia S1a (docs/rei3/contratos.md, seções 3 e 6.1): "Outra empresa" (pedido 1), tipo citado (pedido 3),
# frases do dono (tema B), gancho da Visão atual (pedido 2) e o tipo pelo histórico (C6). Tudo puro: nada é gravado aqui.
OTHER_COMPANY = "Outra empresa"
OTHER_PLACE = "Outro local"
OTHER_CLIENT = "Outro cliente"
OTHER_VALUE = "outra"
RESUME_VALUE = "terminar o lançamento"
DROP_HALF_VALUE = "descartar o lançamento"

# "outra", "outro", "outra empresa", "outro local", "empresa nova": a resposta é o botão "Outra empresa" (e parecidos).
_OTHER_PICK = re.compile(r"(?:e |eh |uma? )?(?:outr[ao]|nov[ao])(?: (?:empresa|local|lugar|cliente|origem))?|(?:empresa|local|cliente) nov[ao]")
TERM_MAX_DAYS = 365  # prazo do acordo, igual ao formulário (earnings.py:546-554; rei_cadastro.TERM_MAX_DAYS)


def _other_option(d):
    """Último botão de toda lista de cadastros: "Outro cliente" em projeto, "Outra empresa" no resto."""
    return _option(OTHER_CLIENT if (d or {}).get("category") == "project" else OTHER_COMPANY, OTHER_VALUE)


def _with_other(names, d=None):
    """Até 7 nomes e o botão "Outra empresa" por último: no máximo 8 botões (pedido 1)."""
    return [_option(name) for name in list(names)[:MAX_OPTIONS - 1]] + [_other_option(d)]


def _place_word(d):
    return "cliente" if d.get("category") == "project" else "empresa"


# ---------------------------------------------------------------- pedido 1: empresa nova no lançamento escrito

def _is_new_source(d, index):
    """A empresa do rascunho não tem cadastro nem lançamento ativo: é nova para o Rei."""
    if not d.get("source"):
        return False
    entry = _entry_for(d["source"], index)
    return not (entry and (entry["has_rows"] or entry["workplace_id"] or entry["salary_saved"]))


def _terms_field(d, category, index):
    """Etapas do cadastro junto com o lançamento (pedido 1 e D2): forma, valor e prazo, só para freelance e projeto novos."""
    if d.get("guided_flow") or category not in ("freelance", "project") or not _is_new_source(d, index):
        return None  # o passo a passo tem as próprias etapas de forma e valor
    if not d.get("new_mode"):
        return "mode"
    if d.get("new_rate") is None:
        return "rate"
    if d.get("new_term") is None and not d.get("term_skipped"):
        return "term"
    return None


def _history_category(name, state, index):
    """Tipo de renda de um nome que só existe no histórico (C6). Vem de ``rei_names.sources_from_state`` (S2, maioria das
    linhas); enquanto ele não traz o nome, vale o tipo do lançamento ativo mais recente (``_sources``)."""
    key = _key(name)
    try:
        import rei_names  # S2; importado aqui para nunca criar dependência circular no carregamento
        found = next((s for s in rei_names.sources_from_state(state) or [] if isinstance(s, dict) and _key(s.get("key") or s.get("name")) == key), None)
    except Exception:
        found = None
    if found and found.get("category") in CATEGORY_LABELS:
        return found["category"]
    entry = _entry_for(name, index)
    return entry["category"] if entry and entry["has_rows"] else None


def _type_conflict(d, index, state):
    """O tipo dito na frase não é o do nome: cadastro de outro tipo (um tipo por nome) ou histórico de outro tipo (C6).
    Devolve ("cadastro"|"historico", tipo do nome) ou None. Nunca troca o tipo em silêncio."""
    said = d.get("category")
    if not said or not d.get("source") or d.get("type_ok") or d.get("guided_flow"):
        return None  # o passo a passo confere o tipo ao escolher a empresa (_guided_set_source)
    entry = _entry_for(d["source"], index)
    if not entry:
        return None
    if entry["workplace_id"] and said in ("freelance", "project"):
        # Cliente cadastrado: o tipo do cadastro vale (um tipo por nome, como o formulário).
        return ("cadastro", entry["place_category"]) if entry["place_category"] not in (None, said) else None
    if entry["salary_saved"] and said != "salary":
        return "cadastro", "salary"  # salário guardado pelo Rei (D3): um tipo por nome
    history = _history_category(d["source"], state, index)
    if history and history != said:
        return "historico", history
    return None


def _terms_note(d, category, cents):
    """Nota do cartão para a empresa nova: o que entra no cadastro ao confirmar."""
    project = category == "project"
    who = "Cliente novo" if project else "Local novo"
    rate = _parse_number(d["new_rate"]) if d.get("new_rate") not in (None, "0.00") else None
    if d.get("new_mode") == "hourly":
        text = f"{who}: por hora, {_brl(rate)}/h. O valor lançado é o que você disse ({_brl(cents)}); horas não registradas."
    else:
        fixed = f"valor fixo de {_brl(rate)} por {'entrega' if project else 'trabalho'}" if rate else "valor fixo a combinar"
        text = f"{who}: {fixed}. Entra no cadastro ao confirmar."
    if d.get("new_term") is not None:
        days = int(d["new_term"])
        after = "da entrega" if project else "do trabalho"
        text += " Prazo habitual: no mesmo dia." if days == 0 else f" Prazo habitual: {_plural(days, 'dia', 'dias')} depois {after}."
    return text


def _terms_question(d, field, ref):
    project = d.get("category") == "project"
    if field == "mode":
        head = f"“{d['source']}” é nov{'o' if project else 'a'}. " if d.get("source") else ""
        return head + ("Paga por hora ou valor fixo por entrega?" if project else "Paga por hora ou valor fixo por trabalho?")
    if field == "rate":
        if d.get("new_mode") == "hourly":
            return "Qual o valor por hora?"
        return "Qual o valor fixo por entrega?" if project else "Qual o valor fixo por trabalho?"
    if field == "term":
        return ("Tem prazo combinado para pagar? Quantos dias depois " + ("da entrega?" if project else "do trabalho?"))
    if field == "type_conflict":
        kind = (d.get("conflict") or {}).get("category")
        return f"“{d['source']}” aparece como {CATEGORY_LABELS.get(kind, kind)}. É a mesma?"
    return None


def _terms_options(d, field):
    project = d.get("category") == "project"
    if field == "mode":
        return [_option("Por hora", "por hora"), _option("Valor fixo por entrega" if project else "Valor fixo por trabalho", "valor fixo")]
    if field == "rate":
        if d.get("new_mode") == "hourly":
            return []
        amount = _parse_number(d["amount"]) if d.get("amount") else None
        return ([_option(_brl(amount))] if amount else []) + [_option("Varia a cada entrega" if project else "Varia a cada trabalho", "varia")]
    if field == "term":
        return [_option("No mesmo dia", "no mesmo dia"), _option("Pular", "pular")]
    if field == "type_conflict":
        kind = (d.get("conflict") or {}).get("category")
        return [_option(f"Sim, é {CATEGORY_LABELS.get(kind, kind)}", "sim, é a mesma"), _option("Não, é outra", "não, é outra")]
    return []


_TERM_ANSWER = re.compile(r"(?:em |com |de |uns |umas )?(\d{1,3})(?: dias?)?(?: (?:depois|apos)(?: d[oa] (?:trabalho|entrega))?)?")


def _terms_answer(d, msg):
    """Resposta às etapas da empresa nova e à dúvida do tipo. "consumed" quando a mensagem inteira foi a resposta (o número da
    etapa do valor por hora não é o valor do lançamento); um texto quando é preciso repetir a pergunta; None quando não é resposta."""
    asked, answer = d.get("asked"), msg.plain.strip(" .!")
    if asked == "mode":
        if re.search(r"\bhoras?\b", answer):
            d["new_mode"] = "hourly"
        elif re.search(r"\bfix[oa]\b|\bpor (?:trabalho|entrega|turno|evento)\b|\bdiaria\b|\bfechado\b", answer):
            d["new_mode"] = "fixed"
        else:
            return None
        return "consumed"
    if asked == "rate":
        if d.get("new_mode") == "fixed" and re.fullmatch(r"(?:varia|depende|a combinar|combino|nao sei|sem valor)(?: .*)?", answer):
            d["new_rate"] = "0.00"
            return "consumed"
        value = _guided_amount(msg)
        if isinstance(value, int):
            d["new_rate"] = _money_str(value)
            return "consumed"
        if d.get("new_mode") == "hourly" and re.fullmatch(r"(?:varia|depende|a combinar|nao sei|sem valor|0|zero)(?: .*)?", answer):
            return "O valor por hora é obrigatório e maior que zero."
        return value if isinstance(value, str) else None
    if asked == "term":
        if re.fullmatch(r"(?:pular|pula|nao tem|sem prazo|nao sei|nao|nenhum|tanto faz|depois vejo)", answer):
            d["term_skipped"] = True
            return "consumed"
        if _SAME_DAY.fullmatch(answer) or answer in ("0", "zero", "na hora", "no ato"):
            d["new_term"] = 0
            return "consumed"
        m = _TERM_ANSWER.fullmatch(answer)
        if m:
            days = int(m[1])
            if days > TERM_MAX_DAYS:
                return f"O prazo vai de 0 a {TERM_MAX_DAYS} dias."
            d["new_term"] = days
            return "consumed"
        return None
    if asked == "type_conflict":
        conflict = d.get("conflict") or {}
        short = rei_language.short_answer(msg.norm, None, [])["kind"]
        if short == "yes" or re.fullmatch(r"(?:sim,? )?(?:e |eh )?(?:a mesma|mesma|isso|e (?:salario|projeto|freela|freelance))(?:.*)?", answer):
            d["category"], d["type_ok"] = conflict.get("category"), True
            d.pop("conflict", None)
            for field in ("new_mode", "new_rate", "new_term", "term_skipped"):
                d.pop(field, None)
            return "consumed"
        if short == "no" or re.fullmatch(r"(?:nao,? )?(?:e )?outra(?: empresa)?|nao,? e outra", answer):
            d["avoid"], d["source"], d["source_known"], d["typing_source"] = d.get("source"), None, False, True
            d.pop("conflict", None)
            return "consumed"
        return None
    return None


def _numbers_inside_name(msg):
    """Os números da resposta só fazem parte do nome ("Bar 2 Irmãos", "Casa 10 Sabores"): cada um é um inteiro curto, sem marca de
    dinheiro, entre duas palavras do nome (conversa-r1-01) ou no começo, seguido de uma palavra do nome ("2 Irmãos Bar", "3 Corações
    Lanches"; conversa-r2-03). Assim o valor já anotado nunca é trocado pelo número do nome: um número só troca o valor sozinho ou
    marcado (R$, reais)."""
    for _, start, end, marked in msg.amounts:
        token, before, after = msg.norm[start:end].strip(), msg.norm[:start].rstrip(), msg.norm[end:].split()
        if marked or not re.fullmatch(r"\d{1,4}", token) or not (before == "" or re.search(r"[a-z]$", before)) or not after:
            return False
        if not re.fullmatch(r"[a-z]\w*", after[0]) or after[0] in _CAD_MONEY_WORDS or after[0] in _CAD_LINK \
                or after[0] in ("por", "a", "o", "e", "no", "na", "nos", "nas", "pra", "para", "dia", "dias", "hora", "horas", "cada", "mil"):
            return False
    return True


def _typed_source(d, msg):
    """Nome digitado depois de "Outra empresa" (o rascunho espera só o nome): True, um aviso, ou None se não for um nome."""
    raw, words = " ".join(msg.text.split()).strip(" .!?"), msg.plain.split()
    if not raw or msg.is_question or (msg.amounts and not _numbers_inside_name(msg)) or msg.dates or _OTHER_PICK.fullmatch(msg.plain.strip(" .!")) or _guided_reserved(msg.plain):
        return None
    if len(raw) > 100:
        return "O nome pode ter até 100 caracteres."
    if len(words) > 6 or words[0] in _NOT_COMPANY or (len(words) == 1 and words[0] in _GENERIC | _COMMON) or not any(c.isalpha() for c in raw):
        return None
    exact = _entry_for(raw, msg.index)
    if exact and (exact["has_rows"] or exact["workplace_id"] or exact["salary_saved"]):
        d["source"], d["source_known"], d["typing_source"] = exact["name"], True, False
        d["note_known"] = [exact["name"], bool(exact["workplace_id"])]
        return True
    found = msg.source(whole=True)
    near = (found.get("name") if found.get("known") else found.get("near")) if found else None
    if not near:
        near = _approx_name(raw, msg.state)  # Rei 3 (A4): erro de digitação de um nome conhecido também pergunta
    if near:
        # Nome que contém ou começa como um conhecido ("Bar Exemplo Centro", "central"): pode ser outro. O Rei pergunta, como o
        # passo a passo, em vez de trocar ou cadastrar sozinho. (A busca por erro de digitação é da S2, rei_names.)
        d["maybe"], d["typing_source"] = {"known": near, "typed": _display(raw, 0, len(raw))}, False
        return True
    d["source"], d["source_known"], d["typing_source"] = _display(raw, 0, len(raw)), False, False
    return True


def _maybe_answer(d, msg):
    """Resposta a "Já existe “X”. É ela ou uma empresa nova?": True, ou None quando não é essa resposta."""
    maybe, answer = d.get("maybe") or {}, msg.plain.strip(" .!")
    exact = _entry_for(msg.text.strip(" .!?"), msg.index)
    if exact and _key(exact["name"]) == _key(maybe.get("known")) or _SAME_COMPANY.fullmatch(answer):
        entry = _entry_for(maybe.get("known"), msg.index)
        d["source"], d["source_known"] = (entry["name"], True) if entry else (maybe.get("known"), False)
    elif _NEW_COMPANY.fullmatch(answer):
        d["source"], d["source_known"] = maybe.get("typed"), False
    else:
        return None
    d.pop("maybe", None)
    d["candidates"] = []
    return True


# ---------------------------------------------------------------- tema B: consultas e conversa (somente leitura)

_PROGRESS_ASK = re.compile(
    r"\bcomo (?:eu )?(?:to|tou|estou|esta|ta|anda|andam|vai|vao|fica|ficou)\b(?:\s+\S+){0,3}\s+(?:a |na |minha |com a |com minha )?metas?\b"
    r"|\bcomo (?:esta|ta|anda|vai|fica|ficou) (?:a |minha )?metas?\b"
    r"|\bmetas?\b(?:\s+\S+){0,3}\s+(?:batida|bateu|cumprida|fechada|alcancada|atingida)\b"
    r"|\b(?:bati|batemos|cumpri|alcancei|atingi|fechei) (?:a |minha )?meta\b"
    r"|\b(?:ja )?bateu a meta\b")
_TURNS_ASK = re.compile(r"\b(?:quanto|qto)\b.{0,20}\bfalta\w*\b.{0,30}\bem turnos?\b|\bquantos turnos\b.{0,30}\b(?:falta\w*|preciso|tenho que|devo|para|pra)\b"
                        r"|\b(?:falta\w*|preciso de) quantos turnos\b")
_PACE_ASK = re.compile(r"\b(?:qual|como)\b.{0,15}\b(?:meu|o) ritmo\b|\britmo\b.{0,20}\bmeta\b|\b(?:quanto|qto)\b.{0,40}\b(?:preciso|tenho que|devo)\b.{0,60}\bpor mes\b")
_BEST_MONTH = re.compile(r"\b(?:qual|quais)\b.{0,15}\b(?:meu |o )?(?:melhor mes|mes recorde|recorde)\b|\bmeu recorde\b|\bmelhor mes\b")
_WHERE_MOST = re.compile(r"\bonde\b.{0,20}\bmais\b.{0,15}\b(?:trabalh\w+|freela\w*|faco|fiz)\b|\b(?:qual|quais)\b.{0,20}\blocal\w*\b.{0,20}\bmais\b")
_PER_TURN = re.compile(r"\b(?:quanto|qto)\b.{0,25}\b(?:ganho|recebo|tiro|faco|fatur\w+)\b.{0,20}\bpor (?:turno|trabalho|freela|diaria)\b"
                       r"|\b(?:meu )?ticket medio\b|\bmedia por (?:turno|trabalho|freela)\b")
_TURNS_DONE = re.compile(r"\bquant[oa]s (?:turnos|trabalhos|freelas|diarias)\b.{0,25}\b(?:fiz|trabalhei|fizemos|tive|registrei)\b")
_WHO = re.compile(r"^(?:e )?(?:(?:oi|ola),? )?(?:rei,? )?(?:quem (?:e|eh|es) (?:voce|vc|tu|o rei)|o que (?:e|eh) (?:voce|vc|o rei)|voce e (?:uma? )?(?:ia|robo|bot|pessoa|gente))\b")
_LAUNCH_WORDS = re.compile(r"\b(?:lanca\w*|lance|lancei|registr\w+|anot\w+|inclu\w+|agend\w+|recebi|caiu|entrou|fiz|trabalhei|cancel\w+)\b")
WHO_TEXT = ("Sou o Rei, parceiro das suas metas. Respondo por regras: lanço trabalhos, digo quanto falta e lembro dos pagamentos do dia. "
            "Nada é gravado sem você confirmar.")


def asks_progress(text):
    """Pergunta de meta (pedido 2, D4): "quanto falta?", "como estou na meta?", "como tá minha meta?", "meta batida?", "quanto falta
    em turnos?". Nunca um lançamento ("lança 200"), uma simulação ou "quanto falta receber". Pura: sem estado, relógio ou banco."""
    if not isinstance(text, str) or len(text) > MAX_TEXT:
        return False
    plain = " ".join(_norm(text).split())
    if not plain or _LAUNCH_WORDS.search(plain) or _HYPOTHESIS.search(plain) or _EXAMPLE.search(plain):
        return False
    owed = re.search(r"\bfalta\w*\s+(?:(?:pra|para)\s+)?(?:eu\s+)?receber\b|\bfalta\w*\b.*\b(?:me\s+)?pagar(?:em)?\b", plain)
    asks_gap = bool(re.search(r"\b(?:quanto|qto)\b.*\bfalta|\bfalta\w*\s+(?:quanto|qto)\b", plain)) and not owed
    return asks_gap or bool(_PROGRESS_ASK.search(plain) or _TURNS_ASK.search(plain))


def _pct(have, target):
    return have * 100 // target if target else 0


def _q_progress(msg):
    """"Como estou na meta?", "meta batida?" (A3): primeiro meta menos recebido, depois contando o que está a receber (D12)."""
    state = msg.state
    p = _received_progress(state)
    if not p["target"]:
        return "Defina uma meta no painel para eu acompanhar."
    label = f"meta de {MONTH_LABELS[int(state['date'][5:7]) - 1]}" if p["monthly"] else "meta geral"
    have, target, pct = _brl(p["have"]), _brl(p["target"]), _pct(p["have"], p["target"])
    asked_done = bool(re.search(r"\bbat\w+\b|\bcumpri\w*\b|\bfecha\w+\b|\balcanc\w+\b|\batingi\w*\b", msg.blank))
    if p["have"] >= p["target"]:
        return f"{'Sim! ' if asked_done else ''}{label.capitalize()} batida: {have} recebidos de {target}."
    with_pending = max(0, p["target"] - p["have"] - p["pending"])
    lead = "Ainda não. " if asked_done else ""
    near = _near_line(state, p) if p["monthly"] else ""
    line = f"{lead}Você está em {pct}% da {label}: {have} recebidos de {target}. Faltam {_brl(p['gap'])}"
    if p["pending"]:
        line += f"; contando o que está a receber, {_brl(with_pending)}." if with_pending else "; o que está a receber cobre o resto."
    else:
        line += "."
    return _clip(f"{line} {near}" if near else line)


def _q_turns(msg):
    """"Quanto falta em turnos?" (A10): a mesma conta do painel (``insights.js`` turns_remaining = ceil(gap_cents / ticket)), com
    a meta geral e o que está programado, e o ticket médio de ``rei_habits.ticket`` (S3)."""
    import rei_habits
    state = msg.state
    gap, ticket = state.get("gap_cents") or 0, rei_habits.ticket(state)
    if not state.get("goal_cents"):
        return "Defina uma meta no painel para eu acompanhar."
    if not gap:
        return "A meta geral já está coberta pelo recebido e pelo programado."
    if not ticket:
        return f"Para a meta geral faltam {_brl(gap)}, contando o programado. Ainda não há trabalhos de freela com data para eu calcular o ticket médio."
    turns = -(-gap // ticket)
    return (f"Para a meta geral faltam {_brl(gap)}, contando o programado: {_plural(turns, 'turno', 'turnos')} pelo seu ticket médio de "
            f"{_brl(ticket)}.")


def _months_between(ref, end):
    """Meses inteiros do calendário depois do mês de ``ref`` até o mês de ``end`` (o mês corrente fica de fora)."""
    return (end.year - ref.year) * 12 + end.month - ref.month


def _pace_parts(gap, ref, end):
    """"R$ X por mês (de janeiro a abril) ou R$ Y por dia": a divisão por mês usa os meses seguintes até o prazo; por dia, todos os
    dias de hoje até o prazo. Os dois são só a conta, sem regra nova."""
    days = max(1, (end - ref).days + 1)
    months = _months_between(ref, end)
    daily = f"{_brl(_per_day(gap, days))} por dia em {_plural(days, 'dia', 'dias')}"
    if months >= 1:
        first = MONTH_LABELS[ref.month % 12]
        span = f"em {MONTH_LABELS[end.month - 1]}" if months == 1 else f"de {first} a {MONTH_LABELS[end.month - 1]}"
        return f"{_brl(_per_day(gap, months))} por mês ({span}) ou {daily}"
    return daily


def _q_pace(msg):
    """"Qual meu ritmo?", "quanto preciso por mês?" (B2): quanto falta só com o recebido (D12), por mês e por dia, para a meta
    geral; com meta do mês, também o que falta nela por dia."""
    state, ref = msg.state, msg.ref
    if not state.get("goal_cents") or not state.get("deadline"):
        return "Defina uma meta no painel para eu acompanhar."
    deadline = date.fromisoformat(state["deadline"])
    gap = state.get("cash_gap_cents")
    gap = max(0, state["goal_cents"] - (state.get("received_cents") or 0)) if gap is None else gap
    lines = []
    if deadline < ref:
        lines.append(f"O prazo da meta geral ({_dmy(state['deadline'])}) já passou.")
    elif gap:
        lines.append(f"Meta geral ({_brl(state['goal_cents'])} até {_dmy(state['deadline'])}): faltam {_brl(gap)} só com o recebido. "
                     f"Dá {_pace_parts(gap, ref, deadline)}.")
    else:
        lines.append("Meta geral batida só com o recebido.")
    target = state.get("monthly_target_cents")
    if target:
        cash = max(0, target - (state.get("monthly_received_cents") or 0))
        month = MONTH_LABELS[ref.month - 1]
        days = _month_days_left(state)
        lines.append(f"Meta de {month}: faltam {_brl(cash)}, {_brl(_per_day(cash, days))} por dia em {_plural(days, 'dia', 'dias')}." if cash else
                     f"Meta de {month} batida só com o recebido.")
    return _fit(lines)


_BATCH_LABEL = re.compile(r"primeiro lote|pagamento conjunto|sábado \+|sabado \+", re.I)


def _worked(state):
    """Trabalhos de freela com data, como ``worked`` de ``static/insights.js``: recebidos ou a receber, dia do trabalho até hoje, sem
    os lotes importados (a não ser com turno)."""
    from calculations import is_freelance
    return [r for r in state.get("ledger") or [] if r.get("status") in ("received", "pending") and is_freelance(r) and r.get("work_on")
            and r["work_on"] <= state["date"] and (r.get("shift_id") or not _BATCH_LABEL.search(str(r.get("label") or "")))]


def _q_best_month(msg):
    """"Qual meu melhor mês?" (C4): o recebido de freela por mês no período da meta geral, a mesma base do recorde do painel
    (``insights.js`` achievements)."""
    from calculations import is_freelance
    state = msg.state
    start, today = state.get("goal_start") or "0000-00-00", state["date"]
    totals = {}
    for r in state.get("ledger") or []:
        if r.get("status") == "received" and r.get("received_on") and start <= r["received_on"] <= today and is_freelance(r):
            totals[r["received_on"][:7]] = totals.get(r["received_on"][:7], 0) + r["amount_cents"]
    if not totals:
        return "Ainda não há recebimentos de freela no período da meta para comparar os meses."
    month, cents = max(sorted(totals.items()), key=lambda item: item[1])
    name = MONTH_LABELS[int(month[5:7]) - 1] + ("" if month[:4] == today[:4] else f" de {month[:4]}")
    current = " (até hoje)" if month == today[:7] else ""
    return f"Seu melhor mês em freela foi {name}{current}: {_brl(cents)} recebidos. Contei os meses desde o início da meta geral."


def _q_where_most(msg):
    """"Onde eu mais trabalho?" (C4): os locais com mais trabalhos de freela com data (``worked`` do painel)."""
    counts = {}
    for r in _worked(msg.state):
        counts[r["source"]] = counts.get(r["source"], 0) + 1
    if not counts:
        return "Ainda não há trabalhos de freela com data para eu contar."
    top = sorted(counts.items(), key=lambda item: (-item[1], _key(item[0])))[:3]
    return _fit(["Onde você mais trabalha (freela com data):"] + [f"{name}: {_plural(n, 'trabalho', 'trabalhos')}" for name, n in top])


def _c4_scope(msg):
    """Local e período citados numa consulta C4 (conversa-04): (entrada ou None, período ou None, resultado que já responde ou None).
    O local usa a mesma busca das consultas de recebido (``_query_source``: "Qual delas?" e "não achei"); o período, o mesmo leitor
    de "quanto recebi" (``_past_period``). Nunca o total geral calado no lugar do que foi perguntado."""
    source, asked = _query_source(msg)
    if asked:
        return None, None, asked
    period = _past_period(msg)
    if period == _UNKNOWN_PERIOD:
        return None, None, _result("Não entendi o período. Diga como “em novembro”, “nesta semana” ou “ontem”.", intent="q_period")
    return source, period, None


def _c4_rows(rows, source, period):
    if source:
        rows = [r for r in rows if _key(r.get("source")) == source["key"]]
    if period:
        rows = [r for r in rows if period[0] <= str(r.get("work_on") or "") <= period[1]]
    return rows


def _c4_label(period, ref):
    """"em novembro", "em dezembro até hoje", "nesta semana, de 21/12 a 23/12", "ontem, 22/12"."""
    label = period[2]
    if label.startswith("em ") and period[0] <= ref.isoformat() <= period[1] and period[0] != period[1]:
        label += " até hoje"
    return label


def _q_per_turn(msg):
    """"Quanto ganho por turno?" (C4): o ticket médio do painel (``rei_habits.ticket``, S3). Com local ou período citados, a média
    só desses trabalhos, com a contagem."""
    import rei_habits
    source, period, answered = _c4_scope(msg)
    if answered:
        return answered
    if not source and not period:
        ticket = rei_habits.ticket(msg.state)
        if not ticket:
            return _result("Ainda não há trabalhos de freela com data para eu calcular a média.", intent="q_per_turn")
        return _result(f"Em média, {_brl(ticket)} por trabalho de freela (a mesma média do painel).", intent="q_per_turn")
    rows = _c4_rows(rei_habits.worked(msg.state), source, period)
    where = (f" em {source['name']}" if source else "") + (f" {_c4_label(period, msg.ref)}" if period else "")
    if not rows:
        return _result(f"Nenhum trabalho de freela com data{where} para calcular a média.", intent="q_per_turn")
    average = rei_habits._round(sum(r["amount_cents"] for r in rows), len(rows))
    return _result(f"Em média, {_brl(average)} por trabalho de freela{where} ({_plural(len(rows), 'trabalho', 'trabalhos')}).", intent="q_per_turn")


def _q_turns_done(msg):
    """"Quantos turnos fiz esse mês?" (C4): trabalhos de freela com data (``worked`` do painel), no mês corrente ou no período e
    no local citados."""
    source, period, answered = _c4_scope(msg)
    if answered:
        return answered
    ref = msg.ref
    period = period or (*_month_bounds(ref.year, ref.month), "em " + MONTH_LABELS[ref.month - 1], False)
    rows = _c4_rows(_worked(msg.state), source, period)
    label = _c4_label(period, ref)
    where = f", em {source['name']}" if source else ""
    if not rows:
        return _result(f"Nenhum trabalho de freela com data {label}{where.replace(',', '')}.", intent="q_turns_done")
    lead = label[:1].upper() + label[1:]
    return _result(f"{lead}{where}: {_plural(len(rows), 'trabalho', 'trabalhos')} de freela com data, "
                   f"{_brl(sum(r['amount_cents'] for r in rows))} no total.", intent="q_turns_done")


def _rei3_queries(msg):
    """Consultas novas da Rei 3 (só leitura), antes das da Rei 2."""
    text = msg.blank
    if _TURNS_ASK.search(text):
        return _result(_q_turns(msg), intent="q_turns")
    if _PROGRESS_ASK.search(text):
        return _result(_q_progress(msg), intent="q_progress")
    if _PACE_ASK.search(text):
        return _result(_q_pace(msg), intent="q_pace")
    if _BEST_MONTH.search(text):
        return _result(_q_best_month(msg), intent="q_best_month")
    if _WHERE_MOST.search(text):
        return _result(_q_where_most(msg), intent="q_where_most")
    if _PER_TURN.search(text):
        return _q_per_turn(msg)
    if _TURNS_DONE.search(text):
        return _q_turns_done(msg)
    return None


# Período e tipo de renda nas consultas: nunca são o nome de uma empresa ("quanto recebi de freela esse mês").
_QUERY_NOISE = re.compile(r"\b(?:(?:n?ess[ea]|n?est[ea]|n?[oa]|d[oa]|ultim[oa]s?|proxim[oa]s?)\s+)?(?:mes(?:es)?|semanas?|anos?|dias?|trimestre|semestre|quinzena)"
                          r"(?:\s+(?:passad[oa]|que vem|atual|inteiro))?\b|\b(?:freelas?|freelances?|projetos?|salarios?|extras?|bicos?|trabalhos?|turnos?)\b"
                          r"|\b(?:total|geral|tudo|ao todo|no total|ate hoje|ate agora)\b")


def _query_source(msg, receivable=False):
    """Empresa citada numa consulta (A2): (entrada, None), (None, resultado com a pergunta) ou (None, None) sem empresa citada.

    Nome parcial ("da RT") resolve pelo começo do nome; dois nomes possíveis ("da central" com Café Central e Central Freela)
    perguntam "Qual delas?", com botões que reenviam a consulta inteira; nome que não existe diz "não achei", em vez de devolver
    o total geral calado. Nada é gravado."""
    if msg.known:
        return msg.known[0][2], None  # nome inteiro; pela palavra distintiva, o caminho abaixo confere "evento beta" (conversa-07)
    norm = _blank(msg.norm, [m.span() for m in _QUERY_NOISE.finditer(msg.norm)])
    found = _find_source(norm, msg.text, msg.index, msg.stops, "from", False, msg.amounts)
    by_token = _token_matches(norm, msg.index)
    if found and found.get("known") and len(by_token) > 1 and any(e["name"] == found["name"] for e in by_token):
        found = {"ambiguous": [e["name"] for e in by_token]}  # o começo do nome não escolhe entre duas que têm a mesma palavra
    if not found:
        generic = _generic_sources(msg)  # "do bar": a palavra genérica aponta para a única empresa que a tem
        if len(generic) == 1:
            return generic[0], None
        if generic:
            found = {"ambiguous": [e["name"] for e in generic]}
        else:
            noun = re.search(r"\b(?:d[aeo]s?|n[ao]s?)\s+(" + "|".join(sorted(_GENERIC_NOUNS)) + r")\b", norm)
            found = {"name": noun[1], "known": False} if noun else None
    if not found:
        return None, None
    if found.get("known"):
        return _entry_for(found["name"], msg.index), None
    if found.get("span") and not re.search(r"\b(?:d[aeo]s?|n[ao]s?|pel[ao]s?)\s+$", norm[:found["span"][0]]):
        return None, None  # só "de/do/da/no/na/pelo <nome>" aponta uma empresa numa consulta ("pra eu receber" não)
    if found.get("ambiguous"):
        names = found["ambiguous"][:MAX_OPTIONS - 1]
        shared = set(_tokens(msg.norm)) & set().union(*(e["tokens"] for e in msg.index if e["name"] in names))
        options = []
        for name in names:
            text = msg.text
            for token in shared:
                m = re.search(r"(?<![a-z0-9])" + re.escape(token) + r"(?![a-z0-9])", _norm(text))
                if m:
                    text = text[:m.start()] + name + text[m.end():]
                    break
            options.append(_option(name, text))
        # conversa-09: a pergunta deixa um rascunho curto para que o nome digitado (inteiro ou em parte) e o ordinal refaçam a
        # consulta, como os botões. Qualquer outra mensagem segue o caminho normal, sem ele.
        pick = {"v": DRAFT_VERSION, "intent": "q_pick", "day": msg.state["date"], "turns": 0, "misses": 0, "candidates": names,
                "values": [o["value"] for o in options]}
        return None, _result(_clip("Qual delas: " + " ou ".join(names) + "?"), draft=pick, intent="q_which", options=options)
    name = found["name"]
    if receivable:
        total = _option("Tudo a receber", "o que tenho a receber?")
    else:
        period = _past_period(msg)
        total = _option("Total do mês", f"quanto recebi em {MONTH_LABELS[msg.ref.month - 1]}")
        if period and period != _UNKNOWN_PERIOD:
            total = _option("Total do período", "quanto recebi " + period[2])
    near = _approx_name(name, msg.state)  # Rei 3 (A4, S2): erro de digitação pergunta, com o botão que refaz a consulta
    span = found.get("span")
    if near and span and len(msg.text) == len(msg.norm):
        again = msg.text[:span[0]] + near + msg.text[span[1]:]
        return None, _result(_clip(f"Não achei “{name}”. Você quis dizer {near}?"), intent="q_which",
                             options=[_option(near, again), total])
    return None, _result(f"Não achei “{name}” entre suas empresas e locais. Quer o total sem filtrar a empresa?", intent="q_unknown_source",
                         options=[total])


def _who(msg):
    if not _WHO.match(msg.plain):
        return None
    try:
        import rei_voice
        text = rei_voice.pick("who", msg.state["date"]) or WHO_TEXT
        if "sem ia" in _norm(text):
            text = WHO_TEXT  # S1b: com IA configurada no servidor, "sem IA" seria falso; fica o texto da S1
    except Exception:
        text = WHO_TEXT
    return _result(text, intent="who", options=_START_OPTIONS)


# ---------------------------------------------------------------- B1: simulação com prazo

_WANT = re.compile(r"\b(?:quiser|quero|queria|quisesse|pretendo|bater|chegar (?:a|em|nos?)|juntar)\b")
_UNTIL = re.compile(r"\bate\s+(?:o\s+)?(?:(?:fim|final)\s+(?:de|do)\s+)?(?:(?P<m>" + _MONTH_ALT + r")(?:\s+de\s+(?P<y>\d{4}))?|(?:dia\s+)?(?P<d>\d{1,2}/\d{1,2}(?:/\d{2,4})?)"
                    r"|(?:dia\s+)?(?P<dd>\d{1,2})(?:o|°)?\s+de\s+(?P<dm>" + _MONTH_ALT + "|" + _MONTH_SHORT_ALT + r")\.?(?:\s+de\s+(?P<dy>\d{4}))?)\b")


def _deadline_of(msg):
    """Prazo dito numa simulação ("até abril", "até 30/04"): o último dia do mês, o próximo que ainda não terminou; ou None."""
    m = _UNTIL.search(msg.norm)
    if not m:
        return None
    ref = msg.ref
    if m["dd"]:
        # "até 10 de janeiro", "até o dia 10 de janeiro de 2027" (conversa-r1-06): o mesmo que "até 10/01". Também "até 10 de jan"
        # e "até 1º de janeiro"; sem ano, só um mês anterior ao atual passa para o ano seguinte, como "até 20/12" e "até abril":
        # "até 20 de dezembro" em 23/12 é um prazo que já passou, não 20/12 do ano seguinte (conversa-r2-06).
        # O ano sai da mesma escolha de "até 20/12" (`_resolve`, "future"): em 01/01, "até 20 de dezembro" é 20/12 que passou, não
        # dezembro do ano seguinte (tempo-r3-01).
        month = (MONTHS.index(m["dm"]) if m["dm"] in MONTHS else MONTH_SHORT.index(m["dm"])) + 1
        day = int(m["dd"])
        if m["dy"]:
            return _safe_date(int(m["dy"]), month, day)
        return _resolve({"type": "dm", "day": day, "month": month, "year": None}, ref, "future")
    if m["m"]:
        month = MONTHS.index(m["m"]) + 1
        year = int(m["y"]) if m["y"] else ref.year if month >= ref.month else ref.year + 1
        return date.fromisoformat(_month_bounds(year, month)[1])
    tokens, _ = _scan_dates(m["d"])
    return _resolve(tokens[0], ref, "future") if tokens else None


def _target_simulation(msg):
    """"E se eu quiser 30 mil até abril?" (B1): a conta para chegar a um valor até um prazo. Só simula: nada é lançado e a meta não
    muda. Antes, "quiser 30 mil" virava "com mais R$ 30.000,00 você cobre a meta; faltariam R$ 0,00"."""
    text, state = msg.blank, msg.state
    want, end = _WANT.search(text), _deadline_of(msg)
    meta = re.search(r"\b(?:bater|fechar|chegar (?:a|na)|alcancar|atingir) (?:a |minha )?meta\b", text)
    value, _ = _choose_amount(msg.amounts) if msg.amounts else (None, [])
    if not want or not (value or (meta and end)) or re.search(r"\breceb\w+|\bcai\w*|\bentra\w*", text):
        return None
    ref = msg.ref
    more = bool(re.search(r"\bmais\b|\ba mais\b|\boutros\b", text)) and value
    over = _goal_ended(state)
    if over and not more:
        # dados-r4-01: com a meta geral encerrada, o recebido dela não serve de base para chegar a um valor.
        return _result(f"A meta geral terminou em {_dmy(over.isoformat())}: o que entrar agora não conta nela. Para simular, diga quanto quer "
                       "juntar, por exemplo “e se eu quiser juntar mais 5 mil até abril?”. Só simulação, nada lançado.", intent="simulate")
    if end is None:
        if not state.get("deadline"):
            return _result("Diga também o prazo, por exemplo “e se eu quiser 30 mil até abril?”. Só simulação, nada lançado.", intent="simulate")
        end, when = date.fromisoformat(state["deadline"]), f"até {_dmy(state['deadline'])} (prazo da meta geral)"
    else:
        when = f"até {_dm(end.isoformat()) if end.year == ref.year else _dmy(end.isoformat())}"
    if end < ref:
        return _result(f"Esse prazo ({_dmy(end.isoformat())}) já passou. Só simulação, nada lançado.", intent="simulate")
    received = state.get("received_cents") or 0
    if more:
        gap, lead = value, f"Para juntar mais {_brl(value)} {when}"
    else:
        target = value or state.get("goal_cents") or 0
        gap = max(0, target - received)
        lead = f"Para chegar a {_brl(target)} {when}, com {_brl(received)} já recebidos na meta geral"
        if not gap:
            return _result(f"Com {_brl(received)} já recebidos na meta geral, {_brl(target)} já estão cobertos. Só simulei; sua meta continua a mesma.",
                           intent="simulate")
        lead += f", faltam {_brl(gap)}"
    return _result(_clip(f"{lead}: {_pace_parts(gap, ref, end)}. Só simulei; sua meta continua a mesma."), intent="simulate")


# ---------------------------------------------------------------- A11 (parte P): comissão dita junto com o valor

_COMMISSION_AFTER = re.compile(r"\s*(?:reais\s+|real\s+)?(?:de|em|na|da)\s+comiss(?:ao|oes)\b")


def _commission_split(msg):
    """"recebi 200 da rt e 20 de comissão": (mensagem sem o trecho da comissão, centavos do valor, centavos da comissão) ou None.
    O Rei não decide se a comissão está dentro do valor: pergunta (sem a #91 não há comissão separada)."""
    if len(msg.amounts) != 2:
        return None
    for i, (cents, start, end, _) in enumerate(msg.amounts):
        m = _COMMISSION_AFTER.match(msg.norm, end)
        if not m:
            continue
        base = msg.amounts[1 - i][0]
        joint = re.search(r"\s+(?:e|mais|\+)\s+(?:(?:mais|outros)\s+)?(?:r\$\s*)?$", msg.norm[:start])
        cut = joint.start() if joint else start
        text = msg.text[:cut] + " " * (m.end() - cut) + msg.text[m.end():]
        return _Message(text, msg.state), base, cents
    return None


# ---------------------------------------------------------------- A1: frase sem verbo e situação pela data

def _future_pay_intent(d, ref):
    """Sem verbo de situação, mas com a data do pagamento no futuro ("incluir 200 hoje ..., recebimento amanhã"): não pode ser um
    recebimento. Com o dia do trabalho dito, a situação sai dele (feito = a receber; futuro = agendado), a mesma regra de
    ``_evaluate``. Sem o dia do trabalho, o Rei pergunta (sem o "Já recebi")."""
    if d.get("intent") is not None or not d.get("date") or d["date"] <= ref:
        return
    if d.get("work_date"):
        d["intent"] = "pending" if d["work_date"] <= ref else "scheduled"


def _verbless(msg):
    """"Central 200 amanhã", "Freelance central freela 200 reais" (A1): empresa conhecida e um valor, sem verbo. O Rei pergunta a
    situação; com data futura, sem o "Já recebi"."""
    if msg.is_question or len(msg.plain.split()) > 8 or len(msg.amounts) != 1 or msg.unit:
        return None
    found = msg.source()
    if not found or not (found.get("known") or found.get("ambiguous")):
        return None  # nome novo sem verbo fica para a ajuda: o Rei não abre lançamento só com um nome que não conhece
    if not (msg.amounts[0][3] or msg.dates or _strong_category(msg.blank)):
        return None  # "Bar Exemplo 2026": número solto sem data, tipo ou marca de dinheiro não é um valor
    if _UNREAL.search(msg.blank) or _NEGATED_RECEIPT.search(msg.blank) or re.search(r"\bmeta\b", msg.blank):
        return None
    d = _new_draft(None, msg.state)
    _apply_message(d, msg)
    _future_pay_intent(d, msg.state["date"])
    return _evaluate(d, msg)


def _when_label(iso, ref):
    delta = (date.fromisoformat(iso) - date.fromisoformat(ref)).days
    return {0: "hoje", 1: "amanhã", -1: "ontem"}.get(delta, f"dia {_day(iso, ref)}")


def _intent_dates(d, ref):
    """Datas já ditas num lançamento sem situação: (a futura, a passada), em ISO ou None."""
    days = [x for x in (d.get("date"), d.get("work_date")) if x]
    future = next((x for x in days if x > ref), None)
    past = next((x for x in days if x < ref), None)
    return future, past


def _intent_question(d, ref):
    future, past = _intent_dates(d, ref)
    if future and not past:
        when = _when_label(future, ref)
        return f"É um pagamento que cai {when} ou um trabalho agendado para {when}?"
    if past and not future:
        return "Você já recebeu ou é um trabalho feito que vão pagar depois?"
    return "Você já recebeu, vai receber depois ou é um trabalho agendado?"


def _intent_options(d, ref):
    """Botões da situação. Com data futura, nunca "Já recebi" (recebido não tem data futura); com data passada, sem "agendado"."""
    future, past = _intent_dates(d, ref)
    received = _option("Já recebi", "já recebi")
    later = _option("Vou receber depois", "vou receber depois")
    scheduled = _option("É um trabalho agendado", "trabalho agendado")
    if future and not past:
        return [_option(f"Vou receber {_when_label(future, ref)}", "vou receber depois"), _option("Trabalho agendado", "trabalho agendado")]
    if past and not future:
        return [received, later]
    return [received, later, scheduled]




# ---------------------------------------------------------------------------------------------------------------------------
# Rei 3 (3.16.0), fatia S1b (docs/rei3/contratos.md, seções 3 e 6.1): cadastro pelo Rei (pedido 5, D2, D3), ajuda em níveis (C1),
# "igual ao de sexta passada" (A6), rascunho pela metade (C3), nomes (S2: D9, A4) e hábitos (S3: D10) pelas interfaces do
# contrato, "oi rei" e "quase lá" (A9) e a resposta do [Ainda não] dos pagamentos do dia (D6). Tudo puro: nada é gravado aqui.
# Os módulos das outras fatias são chamados só pelo contrato e sempre por _safe: um stub ou um erro nunca derruba a conversa.

NO_HALF_DRAFT = "Não há lançamento pela metade agora."
HALF_DROPPED = "Certo, deixei de lado. Nada foi lançado."
FORM_LINK = "#novo-lancamento"  # [Abrir formulário]: link de painel (seção 9.3); a S6 abre o formulário do lançamento
FORM_FALLBACK = "O formulário fica no painel: toque em “＋” e escolha o tipo. Nada foi gravado."
_RESUME_KEY, _DROP_KEY, _NOT_YET_KEY = _key(RESUME_VALUE), _key(DROP_HALF_VALUE), "ainda nao recebi"
_RESUMABLE = (None, "received", "pending", "scheduled", "guided", "cadastro")


def _safe(fn, *args, default=None):
    """Chama uma função de outra fatia; qualquer erro vira ``default`` (a conversa segue como antes)."""
    try:
        return fn(*args)
    except Exception:
        return default


def _rei3_before(d, msg):
    """Pedidos da Rei 3 que passam na frente das regras de sempre: [Terminar]/[Descartar] do rascunho pela metade, o link do
    formulário digitado, o cadastro em andamento ou pedido agora e o [Ainda não] dos pagamentos do dia."""
    plain = msg.plain.strip(" .!")
    if plain in (_RESUME_KEY, _DROP_KEY):
        return _half_answer(d, msg, plain)
    if msg.text.strip() == FORM_LINK:
        return _result(FORM_FALLBACK, draft=d, intent="help")
    if d and d.get("intent") == "cadastro":
        return _cadastro(d, msg)
    if not d or d.get("intent") in _LAUNCH_INTENTS or d.get("intent") == "guided":
        start = _cadastro_start(msg, d)
        if start:
            return start
    if not d and plain == _NOT_YET_KEY:
        return _not_yet(msg)
    idle = _idle_place_answer(d, msg, plain)
    if idle:
        return idle
    return None


# ---------------------------------------------------------------- botões do local sem trabalho recente (A7)

_READY_MESSAGE = re.compile(r"^mensagem pronta para (?P<place>\S.*)$", re.I)
IDLE_READY_LEAD = "Se quiser, copie e mande para lá:"
IDLE_READY_TAIL = "O app não envia nada a ninguém. Nada foi gravado."
IDLE_LATER_REPLY = "Tudo bem. Nada foi gravado."


def _idle_place_answer(d, msg, plain):
    # Os dois botões do lembrete do local sem trabalho recente (A7, seção 6.6): o texto de ``rei_messages.place_message``
    # para a pessoa copiar, ou só um "tudo bem". Nada é gravado e o app não envia nada.
    found = _READY_MESSAGE.match(msg.text.strip())
    if found:
        import rei_messages  # na hora: rei_messages importa este módulo
        text = _safe(rei_messages.place_message, found.group("place").strip(" .!?"), default="")
        if text:
            return _result(f"{IDLE_READY_LEAD}\n“{text}”\n{IDLE_READY_TAIL}", draft=d, intent="idle_place")
    if not d and plain == "agora nao":
        return _result(IDLE_LATER_REPLY, intent="idle_place")
    return None


# ---------------------------------------------------------------- [Ainda não] dos pagamentos do dia (D6)

def _not_yet(msg):
    """[Ainda não] (``rei_messages.NOT_YET_VALUE``): nada é gravado. Com pagamento de hoje ainda pendente e outro horário pela
    frente (``rei.payday.next_slot``), o Rei diz quando pergunta de novo."""
    payday = ((msg.state.get("rei") or {}).get("payday") or {}) if isinstance(msg.state.get("rei"), dict) else {}
    slot = payday.get("next_slot") if isinstance(payday, dict) else None
    # Só o [Ainda não] da mensagem dos pagamentos do dia ganha a promessa: o do vencido no bom dia não volta nos horários,
    # que falam só dos pagamentos de hoje (tempo-ainda-nao-bom-dia).
    last = next((m for m in reversed([m for m in msg.state.get("messages") or [] if isinstance(m, dict)])
                 if m.get("role") == "assistant" and not str(m.get("request_key") or "").startswith(_PANEL_KEYS)), None)
    asked_payday = bool(last) and str(last.get("request_key") or "").startswith("payday:")  # rei_messages.is_payday_message
    # Com o horário atual ainda devido (``rei.payday.due``: a mensagem dele não foi gravada, por exemplo no intervalo de nova tentativa),
    # a próxima pergunta é a desse horário, não a de ``next_slot``: nenhuma promessa de horário (tempo-ainda-nao-promete-19h-e-pergunta-as-13h).
    tail = f" Pergunto de novo às {int(slot)}h." if asked_payday and isinstance(payday, dict) and payday.get("items") and slot in ("09", "13", "19") \
        and not payday.get("due") else ""
    return _result("Certo, nada foi lançado." + tail, intent="no_launch")


# ---------------------------------------------------------------- ajuda em níveis (C1)

_HELP_LEADS = ("Ainda não sei responder isso.", "Ainda não entendi. Tente assim", "Ainda não entendi. Pelo formulário")


def _help_level(state):
    """1, 2 ou 3: quantas respostas "não entendi" seguidas o Rei já deu (as mensagens da pessoa no meio não contam), mais um.
    Sem relógio e sem gravar: vem só de ``state["messages"]``."""
    level = 1
    for message in reversed([m for m in state.get("messages") or [] if isinstance(m, dict)]):
        if message.get("role") == "user":
            continue
        if any(lead in str(message.get("text") or "") for lead in _HELP_LEADS):
            level += 1
            continue
        break
    return min(level, 3)


def _example_names(state, limit=2):
    """Até dois nomes curtos da própria pessoa (cadastro primeiro, depois o histórico ativo), para os exemplos clicáveis."""
    names, seen = [], set()
    for name in [p.get("name") for p in state.get("workplaces") or []] + \
                [r.get("source") for r in state.get("ledger") or [] if r.get("status") != "cancelled"]:
        key = _key(name)
        if key and key not in seen and key not in _PLACEHOLDER_PLACES and len(str(name).strip()) <= 20:
            seen.add(key)
            names.append(" ".join(str(name).split()))
    return names[:limit]


def _help_levels(state):
    level = _help_level(state)
    if level == 1:
        return _result("Ainda não sei responder isso. Você quer lançar um valor, saber quanto falta ou cancelar um lançamento? "
                       "Nada é gravado sem você confirmar no cartão.",
                       understood=False, intent="unknown", options=_START_OPTIONS)
    if level == 2:
        names = _example_names(state)
        options = []
        if names:
            options.append(_option(_clip(f"Recebi de {names[0]} hoje", ASKED_OPTION_LIMIT), f"recebi de {names[0]} hoje"))
            other = names[1] if len(names) > 1 else names[0]
            options.append(_option(_clip(f"Vou receber de {other}", ASKED_OPTION_LIMIT), f"vou receber de {other}"))
        options += [_option("Quanto falta?", "quanto falta?"), _option("Fazer um registro", "fazer um registro")]
        return _result("Ainda não entendi. Tente assim, tocando num exemplo: eu pergunto o que faltar, e nada é gravado sem você confirmar.",
                       understood=False, intent="unknown", options=options)
    return _result("Ainda não entendi. Pelo formulário você preenche campo a campo; ou toque em “Fazer um registro” e eu pergunto um "
                   "dado por vez. Nada foi gravado.", understood=False, intent="unknown",
                   options=[_option("Abrir formulário", FORM_LINK), _option("Fazer um registro", "fazer um registro")])


# ---------------------------------------------------------------- voz: "oi rei" e "quase lá" (A9, S3)

def _month_ctx(state, emoji=True):
    """Valores da meta do mês para o catálogo da voz (só o recebido; o previsto nunca entra), ou None sem meta do mês."""
    target = state.get("monthly_target_cents")
    if not target:
        return None
    have = state.get("monthly_received_cents") or 0
    return {"mes": MONTH_LABELS[int(state["date"][5:7]) - 1], "percent": f"{_pct(have, target)}%", "falta": _brl(max(0, target - have)),
            "emoji": emoji, "have": have, "target": target}


def _hello(state):
    """"Oi, Ana! Dezembro está em 78%: faltam R$ 660,00. Bora fechar?" (frases do catálogo da S3); None sem catálogo."""
    first = (_owner(state).split() or [""])[0]
    greeting = _safe(rei_voice.pick, "greeting", state.get("date"), {"nome": first}, default="") or ""
    if not greeting:
        return None
    ctx = _month_ctx(state)
    line = ""
    if ctx:
        kind = "done" if ctx["have"] >= ctx["target"] else "near" if _safe(rei_voice.near_goal, state, default=False) else "progress"
        line = _safe(rei_voice.pick, kind, state.get("date"), ctx, default="") or ""
    return _clip(" ".join(part for part in (greeting, line) if part))


def _near_line(state, p):
    """"Quase lá" (90% da meta do mês recebidos ou falta 1 turno), pelo catálogo e sem marca; "" fora disso."""
    if p["have"] >= p["target"] or not _safe(rei_voice.near_goal, state, default=False):
        return ""
    return _safe(rei_voice.pick, "near", state.get("date"), _month_ctx(state), default="") or ""


# ---------------------------------------------------------------- nomes (S2: D9 e A4)

def _name_sources(state):
    found = _safe(rei_names.sources_from_state, state, default=[])
    return [s for s in found or [] if isinstance(s, dict) and s.get("name")]


def _resolve_name(term, state):
    """``rei_names.resolve`` sobre as origens do retrato e os apelidos ativos; {"kind": "none"} se nada servir."""
    found = _safe(rei_names.resolve, term, _name_sources(state), state.get("aliases") or [], default=None)
    if not isinstance(found, dict) or found.get("kind") not in ("exact", "alias", "prefix", "approx", "ambiguous"):
        return {"kind": "none", "match": None, "candidates": []}
    return found


def _learnable(term, match):
    """[Sim, sempre] aparece só quando o termo pode virar apelido (``rei_names.alias_ok``; com a conferência mais estrita da S2,
    quando ela existe: palavra curta trocada, como "clinica sel", fica só com [Só dessa vez])."""
    learn = getattr(rei_names, "learnable", None)
    if callable(learn):
        return bool(_safe(learn, term, match, default=False))
    return bool(_safe(rei_names.alias_ok, term, default=False))


def _approx_name(raw, state):
    """Nome conhecido de que ``raw`` parece erro de digitação, ou None."""
    found = _resolve_name(raw, state)
    match = found.get("match") if isinstance(found.get("match"), dict) else None
    return match["name"] if found["kind"] == "approx" and match and match.get("name") else None


def _named_source(d, found, msg):
    """Nome novo citado num lançamento: (origem, perguntou). Apelido ativo vira o nome dele; parecido com um conhecido vira a
    pergunta "Você quis dizer…?" (``d["approx"]``); dois parecidos viram "Qual delas?". O nome que a pessoa já disse que é
    novo ("Empresa nova") não é perguntado de novo."""
    term = found["name"]
    if _key(term) in (d.get("approx_no") or []):
        return found, False
    resolved = _resolve_name(term, msg.state)
    match = resolved.get("match") if isinstance(resolved.get("match"), dict) else None
    if resolved["kind"] == "alias" and match:
        entry = _entry_for(match.get("name"), msg.index)
        d["alias_used"] = [term[:ASKED_OPTION_LIMIT], (entry or match)["name"]]
        return {"name": (entry or match)["name"], "known": bool(entry)}, False
    if resolved["kind"] == "approx" and match:
        entry = _entry_for(match.get("name"), msg.index)
        # O apelido é guardado como a pessoa digitou ("centrl", não "Centrl"); o nome novo, se for o caso, segue com ``term``.
        span = found.get("span")
        typed = " ".join(msg.text[span[0]:span[1]].split()).strip(" .-") if span else ""
        d["approx"] = {"term": term[:60], "match": (entry or match)["name"], "learn": _learnable(term, match),
                       "workplace_id": (entry or {}).get("workplace_id"), "typed": (typed or term)[:60]}
        d["source"], d["source_known"], d["candidates"] = None, False, []
        return None, True
    if found.get("near") and resolved["kind"] == "none":
        # conversa-07: palavra de tipo de lugar diferente ("evento beta" para Empresa Beta): pergunta, sem [Sim, sempre].
        entry = _entry_for(found["near"], msg.index)
        d["approx"] = {"term": term[:60], "match": found["near"], "learn": False, "workplace_id": (entry or {}).get("workplace_id")}
        d["source"], d["source_known"], d["candidates"] = None, False, []
        return None, True
    names = [c["name"] for c in resolved.get("candidates") or [] if isinstance(c, dict) and c.get("name")]
    if resolved["kind"] == "ambiguous" and len(names) > 1:
        return {"ambiguous": names[:4]}, True
    return found, False


def _approx_question(d):
    return f"Você quis dizer {(d.get('approx') or {}).get('match')}?"


def _approx_options(d):
    approx = d.get("approx") or {}
    always = [_option("Sim, sempre", "sim, sempre")] if approx.get("learn") else []
    new = "Cliente novo" if d.get("category") == "project" else "Empresa nova"
    return always + [_option("Só dessa vez", "só dessa vez"), _option(new, "empresa nova")]


_ALWAYS = re.compile(r"(?:sim,? )?sempre(?: (?:ela|essa|isso|e ela|e essa))?")
_JUST_ONCE = re.compile(r"(?:sim,? )?(?:so|apenas) (?:dessa|desta|essa|esta|por essa|por esta) vez|sim|s|isso|isso mesmo|ela|essa|e ela|e essa|sim,? e (?:ela|essa)|essa mesma")
_NOT_THAT = re.compile(r"(?:nao,? )?(?:e )?(?:uma? )?(?:outr[ao]|nov[ao])(?: (?:empresa|local|cliente))?|(?:empresa|cliente|local) nov[ao]|nao|n|nao e(?: ela| essa)?")


def _approx_answer(d, msg):
    """Resposta a "Você quis dizer X?": [Sim, sempre] (o apelido vai no cartão e só é gravado no Confirmar), [Só dessa vez] ou
    [Empresa nova] (segue com o nome digitado). "consumed", ou None quando não é essa resposta."""
    approx, answer = d.get("approx"), msg.plain.strip(" .!")
    if not isinstance(approx, dict):
        return None
    always = bool(_ALWAYS.fullmatch(answer))
    if always or _JUST_ONCE.fullmatch(answer) or _key(answer) == _key(approx.get("match")):
        d["source"], d["source_known"], d["candidates"] = approx["match"], True, []
        if always and approx.get("learn"):
            d["alias"] = {"term": approx.get("typed") or approx["term"], "target": approx["match"], "target_key": _key(approx["match"]),
                          "workplace_id": approx.get("workplace_id")}
    elif _NOT_THAT.fullmatch(answer):
        d["source"], d["source_known"], d["candidates"] = approx["term"], False, []
        d["approx_no"] = (list(d.get("approx_no") or []) + [_key(approx["term"])])[-3:]
    else:
        return None
    d.pop("approx", None)
    return "consumed"


# ---------------------------------------------------------------- hábitos (S3: D10) e salário guardado (D3)

def _habit(state, source):
    found = _safe(rei_habits.compute, state, source, default=None)
    return found if isinstance(found, dict) else {}


def _salary_source(state, source):
    key = _key(source)
    return next((s for s in state.get("salary_sources") or [] if isinstance(s, dict) and key and _key(s.get("name")) == key), None)


def _amount_habit(d, state):
    """Primeiro botão da pergunta do valor: o salário guardado ("(cadastro)", D3) ou o valor de costume ("(de costume)", D10)."""
    source = d.get("source")
    if not source or d.get("commission") or d.get("unit_hint"):
        return None
    salary = _salary_source(state, source)
    if salary and d.get("category") in (None, "salary"):
        cents = salary.get("amount_cents")
        return _option(f"{_brl(cents)} (cadastro)", _brl(cents)) if isinstance(cents, int) and not isinstance(cents, bool) and cents > 0 else None
    if d.get("category") == "salary":
        return None
    cents = _habit(state, source).get("amount_cents")
    if isinstance(cents, int) and not isinstance(cents, bool) and cents > 0:
        return _option(f"{_brl(cents)} (de costume)", _brl(cents))
    return None


def _pay_day_date(ref, pay_day, past):
    """O dia ``pay_day`` deste mês (ou do anterior, ``past``; do seguinte, senão) mais perto de ``ref``; mês curto usa o último dia."""
    import calendar
    today = date.fromisoformat(ref)

    def at(year, month):
        return date(year, month, min(pay_day, calendar.monthrange(year, month)[1]))

    current = at(today.year, today.month)
    if past:
        if current <= today:
            return current
        return at(today.year - 1, 12) if today.month == 1 else at(today.year, today.month - 1)
    if current >= today:
        return current
    return at(today.year + 1, 1) if today.month == 12 else at(today.year, today.month + 1)


def _date_habit(d, field, state):
    """Primeiro botão da pergunta da data: o dia de costume do salário guardado (D3) ou, no "a receber" com o dia do trabalho, a
    data pelo prazo do acordo ou de costume (D10). Só botão: as datas presumidas em silêncio não mudam."""
    source, ref, intent = d.get("source"), state["date"], d.get("intent")
    if not source or field != "date":
        return None
    salary = _salary_source(state, source)
    if salary and d.get("category") in (None, "salary"):
        day = salary.get("pay_day")
        if isinstance(day, int) and not isinstance(day, bool) and 1 <= day <= 31:
            when = _pay_day_date(ref, day, intent == "received").isoformat()
            return _option(f"{_dm(when)} (dia de costume)", _dm(when))
        return None
    if intent not in ("pending", "scheduled") or not d.get("work_date"):
        return None
    habit = _habit(state, source)
    days = habit.get("term_days")
    if not isinstance(days, int) or isinstance(days, bool) or not 0 <= days <= TERM_MAX_DAYS:
        return None
    due = (date.fromisoformat(d["work_date"]) + timedelta(days=days)).isoformat()
    if due < ref:
        return None  # já passou: não serve para um "a receber"
    agreed = habit.get("term_from") == "acordo"
    d["term_hint"] = {"date": due, "days": days, "agreed": agreed}
    return _option(f"{_dm(due)} ({'prazo do acordo' if agreed else 'prazo de costume'})", _dm(due))


def _habit_first(habit, buttons):
    """O botão do hábito em primeiro, sem repetir valor; os outros na ordem em que vieram."""
    if not habit:
        return buttons
    return [habit] + [b for b in buttons if _key(b.get("value")) != _key(habit["value"])]


def _term_note(d, source):
    hint = d.get("term_hint") or {}
    days = hint.get("days")
    when = "no mesmo dia do trabalho" if days == 0 else ("1 dia depois do trabalho" if days == 1 else f"{days} dias depois do trabalho")
    name = _clip(source, 48)
    return f"Usei o prazo do acordo com {name}: {when}." if hint.get("agreed") else f"Usei o prazo de costume de {name}: em média {when}."


# ---------------------------------------------------------------- lançamento: nome aproximado, apelido, cópia e prazo

def _evaluate(d, msg):
    """``_evaluate_base`` com a Rei 3: a pergunta "Você quis dizer…?" vem antes de tudo (o aproximado nunca vai ao cartão), e o
    cartão leva o apelido ensinado por [Sim, sempre] e as notas da cópia de outro dia e do prazo de costume."""
    if d.get("approx"):
        d["missing"], d["asked"] = ["approx"], "approx"
        return _result(_clip(_recap(d, msg.state["date"]) + _approx_question(d)), draft=d, intent="register_incomplete", options=_approx_options(d))
    return _decorate(d, _evaluate_base(d, msg), msg)


def _decorate(d, result, msg):
    proposal = result.get("proposal")
    if not isinstance(proposal, dict) or proposal.get("kind") not in ("payment", "pending", "scheduled", "receive"):
        return result
    source = proposal.get("source") or next((r.get("source") for r in msg.state.get("ledger") or [] if r.get("id") == proposal.get("entry_id")), None) \
        or d.get("source") or ""
    first, later = [], []
    alias = d.get("alias")
    if isinstance(alias, dict) and _key(alias.get("target")) == _key(source):
        proposal["alias"] = dict(alias)
        first.append(f"Da próxima vez, “{alias['term']}” será {alias['target']}. Dá para remover em Ajustes.")
    elif isinstance(d.get("alias_used"), list) and len(d["alias_used"]) == 2 and _key(d["alias_used"][1]) == _key(source):
        later.append(f"Usei {d['alias_used'][1]}, o nome que o Rei conhece por “{d['alias_used'][0]}”.")
    if d.get("like_note"):
        first.append(str(d["like_note"]))
    hint = d.get("term_hint")
    if isinstance(hint, dict) and proposal.get("kind") in ("pending", "scheduled") and proposal.get("date") == hint.get("date"):
        later.append(_term_note(d, source))
    if first or later:
        lines = result["reply"].split("\n")
        result["reply"] = _fit(lines[:1] + first + lines[1:] + later)
    return result


# ---------------------------------------------------------------- "igual ao de sexta passada" (A6, regra da S0 na seção 6.4)

_LIKE = re.compile(r"\b(?:igual|mesmo|repet\w*)\b(?: (?:a|ao|o|aquele))?(?: (?:trabalho|lancamento|freela|registro))?"
                   r"(?: (?:d[aeo]|que (?:fiz|fizemos|lancei)(?: n[ao])?|n[ao]))?\s*(?:(?:ultim[ao]|passad[ao]) )?"
                   r"(?P<w>segunda|terca|quarta|quinta|sexta|sabado|domingo|ontem|anteontem|\d{1,2}/\d{1,2}(?:/\d{2,4})?)\b")


def _like_day(word, ref):
    today = date.fromisoformat(ref)
    if word == "ontem":
        return (today - timedelta(days=1)).isoformat()
    if word == "anteontem":
        return (today - timedelta(days=2)).isoformat()
    if word in WEEKDAYS:
        return _safe(rei_habits.last_weekday, ref, WEEKDAYS[word], default=None)
    tokens, _ = _scan_dates(word)
    day = _resolve(tokens[0], today, "past") if tokens else None
    return day.isoformat() if day else None


_LIKE_CHANGE = re.compile(r"\ba mais\b|\ba menos\b|\b(?:mais|menos)\s+(?:r\$\s*)?(?:\d|(?:" + "|".join(sorted(rei_language.NUMBER_WORDS, key=len, reverse=True))
                          + r")\b)|(?<![\w/.-])[+-]\s*(?:r\$\s*)?\d|\bacrescimos?\b|\bdescontos?\b|\bgorjetas?\b|\bextras?\b|\b(?:o )?(?:dobro|triplo|metade)\b")


def _like_start(msg):
    """"Lança igual ao de sexta passada" (A6): copia só a origem e o valor de UM trabalho daquele dia; a situação e a data são
    sempre perguntadas. Por hora não copia o valor; com comissão por comanda, manda para o contador ou as comandas."""
    if msg.is_question:
        return None
    # conversa-r1-08: "lança igual ao de sexta com 250": copia a origem e usa o valor dito; a situação e a data continuam perguntadas.
    said = _choose_amount(msg.amounts)[0] if msg.amounts else None
    # conversa-r2-08: "com 10 a mais", "mais 50" ou "com 3 turnos de 200" não dizem o valor do trabalho: nada é presumido. Com
    # "a mais", o Rei pergunta o valor; com quantidade, vale a dica do valor de cada um, como no lançamento comum. Também com o
    # número por extenso ("dez a mais", "mais dez reais"; dados-r3-06), "+ 50", "acréscimo", "desconto", "gorjeta", "extra" e
    # "o dobro" (conversa-r3-03): o Rei copia a origem e pergunta o valor.
    unsure = bool(_LIKE_CHANGE.search(msg.blank) or (said and msg.unit))
    if unsure:
        said = "ask"
    elif msg.amounts and not said:
        return None
    m = _LIKE.search(msg.plain)
    if not m or not (_IMPERATIVE_LAUNCH.search(msg.plain) or re.match(r"(?:e |o |um |uma )?(?:igual|mesmo|repet)", msg.plain)):
        return None
    ref = msg.state["date"]
    day = _like_day(m["w"], ref)
    if not day or day >= ref:
        return None
    entry = msg.known_source()
    rows = _safe(rei_habits.like_entries, msg.state, day, entry["key"] if entry else None, default=[]) or []
    rows = [r for r in rows if isinstance(r, dict) and r.get("id") and isinstance(r.get("amount_cents"), int) and r.get("source")]
    distinct = list({(_key(r["source"]), r["amount_cents"]): r for r in reversed(rows)}.values())[::-1]
    where = f" de {entry['name']}" if entry else ""
    if not distinct:
        return _result(f"Não achei trabalho{where} em {_day(day, ref)}. Nada foi lançado.", intent="like_none")
    if len(distinct) == 1:
        return _like_build(distinct[0], day, msg, said)
    picks = distinct[:MAX_OPTIONS]
    draft = {"v": DRAFT_VERSION, "intent": "like_pick", "day": ref, "turns": 0, "misses": 0, "candidates": [r["id"] for r in picks], "like_day": day,
             "like_amount": said}
    options = [_option(_clip(f"{_brl(r['amount_cents'])} · {r['source']}", ASKED_OPTION_LIMIT), str(i + 1)) for i, r in enumerate(picks)]
    return _result(f"Em {_day(day, ref)} há {len(picks)} trabalhos{where}. Qual deles?", draft=draft, intent="like_pick", options=options)


def _like_pick_answer(d, msg):
    ids = [i for i in d.get("candidates") or [] if isinstance(i, str)]
    answer = rei_language.short_answer(msg.norm, "pick", [str(i + 1) for i in range(len(ids))])
    picked = answer["value"] if answer["kind"] == "option" and answer["value"] else msg.plain.strip(" .!")
    ledger = {r.get("id"): r for r in msg.state.get("ledger") or [] if r.get("status") != "cancelled"}
    row = None
    if re.fullmatch(r"\d{1,2}", picked) and 1 <= int(picked) <= len(ids):
        row = ledger.get(ids[int(picked) - 1])
    else:
        named = [ledger[i] for i in ids if i in ledger and _key(ledger[i].get("source")) and _key(ledger[i]["source"]) in _key(picked)]
        row = named[0] if len(named) == 1 else None
    if row is None:
        return None
    said = d.get("like_amount") if (isinstance(d.get("like_amount"), int) and d["like_amount"] > 0) or d.get("like_amount") == "ask" else None
    return _like_build(row, d.get("like_day") or row.get("work_on"), msg, said)


def _q_pick_answer(d, msg):
    """Resposta digitada ao "Qual delas?" de uma consulta (conversa-09): o nome, uma parte dele ou o ordinal refaz a consulta
    guardada no botão; outra coisa devolve None e a mensagem segue sem o rascunho."""
    names, values = list(d.get("candidates") or []), list(d.get("values") or [])
    if not names or len(names) != len(values) or not all(isinstance(v, str) for v in values):
        return None
    answer = rei_language.short_answer(msg.norm, "pick", [str(i + 1) for i in range(len(names))])
    picked = None
    if answer["kind"] == "option" and answer["value"] and answer["value"].isdigit():
        picked = int(answer["value"]) - 1
    else:
        said = set(_tokens(msg.plain.strip(" .!?"))) - _CONNECTORS
        hits = [i for i, name in enumerate(names) if said and said <= set(_tokens(_key(name)))]
        picked = hits[0] if len(hits) == 1 else None
    if picked is None or not 0 <= picked < len(values):
        return None
    return _respond(values[picked], msg.state, None)


def _like_build(row, day, msg, said=None):
    state, ref = msg.state, msg.state["date"]
    source = " ".join(str(row["source"]).split())
    place = next((p for p in state.get("workplaces") or [] if _key(p.get("name")) == _key(source)), None)
    when = _day(day, ref)
    if place and place.get("commission_divisor"):
        return _result(f"O trabalho de {when} em {source} tem comissão por comanda: para lançar, use o contador (“entrei …” e “saí …”) "
                       "ou mande as comandas. Nada foi lançado.", intent="like_counter")
    # A forma de um trabalho já lançado vem do próprio trabalho (#45): turno de valor fixo (aberto por versão anterior) não é por
    # hora; sem turno, vale a forma do cadastro.
    shift = row.get("shift_detail") if isinstance(row.get("shift_detail"), dict) else None
    if row.get("shift_id"):
        hourly, why = not (shift and shift.get("fixed_cents") and not shift.get("rate_cents")), "esse trabalho foi por hora"
    else:
        hourly, why = bool(place and place.get("mode") == "hourly"), "esse local paga por hora"
    d = _new_draft(None, state)
    d.update(source=source, source_known=True, category=row.get("income_category") or "freelance", ask_date=True,
             like_note=f"Copiei de {_clip(source, 48)} · {when}.")
    if said == "ask":
        if msg.unit:
            d["unit_hint"] = msg.unit  # "com 3 turnos de 200": a mesma dica do lançamento comum ("Qual o total?")
    elif said:
        d["amount"] = _money_str(said)  # o valor dito na frase vence o copiado
    elif not hourly:
        d["amount"] = _money_str(row["amount_cents"])
    result = _evaluate(d, msg)
    if said == "ask":
        lead = f"Copiei de {source} · {when}, sem o valor: ele não ficou claro na frase."
    elif said:
        lead = f"Copiei de {source} · {when}, com o valor que você disse."
    else:
        lead = f"Copiei de {source} · {when}" + (f": {why}, então o valor deste trabalho é outro." if hourly else ".")
    result["reply"] = _clip(lead + " " + result["reply"])
    return result


# ---------------------------------------------------------------- rascunho pela metade (C3, seção 6.1)

def _resumable(d):
    return isinstance(d, dict) and d.get("intent") in _RESUMABLE


def draft_summary(draft, state):
    """Resumo do rascunho parado ("R$ 200,00 de Central Freela Exemplo"; no cadastro, o nome entre aspas), ou None sem valor e
    sem origem. Puro."""
    try:
        if not _resumable(draft):
            return None
        if draft.get("intent") == "cadastro":
            name = " ".join(str(draft.get("name") or "").split())
            return f"“{_clip(name, 48)}”" if name else None
        cents = _parse_number(str(draft["amount"])) if draft.get("amount") else None
        source = " ".join(str(draft.get("source") or "").split())
        parts = ([_brl(cents)] if cents else []) + ([("de " if cents else "") + _clip(source, 48)] if source else [])
        return " ".join(parts) or None
    except Exception:
        return None


def half_draft_text(draft, state):
    """"Aquele lançamento de R$ 200,00 de Central Freela Exemplo ficou pela metade. Quer terminar?", ou None."""
    summary = draft_summary(draft, state)
    if not summary:
        return None
    what = "cadastro" if draft.get("intent") == "cadastro" else "lançamento"
    return _clip(f"Aquele {what} de {summary} ficou pela metade. Quer terminar?")


def _resume(d, msg):
    """Refaz a pergunta em aberto do rascunho, sem perder nada do que já foi dito."""
    lead = "Vamos terminar."
    d["turns"], d["misses"] = (d.get("turns") or 0) + 1, 0
    if d.get("intent") == "guided":
        return _guided_ask(d, msg, lead)
    if d.get("intent") == "cadastro":
        return _cadastro_ask(d, msg, lead)
    result = _evaluate(d, msg)
    result["reply"] = _clip(lead + " " + result["reply"])
    return result


def _half_answer(d, msg, key):
    """[Terminar] e [Descartar] chegando ao interpretador (o servidor responde antes quando há rascunho parado)."""
    if key == _RESUME_KEY:
        if _resumable(d) and draft_summary(d, msg.state):
            return _resume(d, msg)
        return _result(NO_HALF_DRAFT, draft=d, intent="resume_draft")
    if _resumable(d):
        return _result(HALF_DROPPED, intent="draft_cleared")
    return _result(NO_HALF_DRAFT, draft=d, intent="resume_draft")


def resume_draft(draft, state):
    """Retoma o rascunho parado refazendo a pergunta em aberto; mesmo formato de ``interpret``. Pura."""
    try:
        d = _valid_draft(draft, state)
        if not _resumable(d) or not draft_summary(d, state):
            result = _result(NO_HALF_DRAFT, intent="resume_draft")
        else:
            result = _resume(d, _Message("", state))
            _finish_draft(result, d)
    except Exception:
        result = _result(NO_HALF_DRAFT, intent="resume_draft")
    result["reply"] = _clip(result["reply"]) or NO_HALF_DRAFT
    if result["proposal"] and result["proposal"].get("kind") not in PROPOSAL_KINDS:
        result["proposal"] = None
    result["options"] = [o for o in result.get("options") or [] if isinstance(o, dict) and o.get("label") and o.get("value")][:MAX_OPTIONS]
    result["close"], result["discard"] = bool(result.get("close")), None
    return result


# ---------------------------------------------------------------- cadastro pelo Rei (pedido 5, D2, D3)

CADASTRO_STEPS = ("category", "name", "mode", "rate", "term", "salary_amount", "pay_day")
_CAD_NOUN = {"freelance": "local", "project": "cliente", "salary": "empresa"}
_CAD_PREFIX = r"(?:(?:eu )?(?:quero|queria|gostaria de|preciso|vou|vamos|bora|pode|posso|da pra|me ajuda a|como(?: que)?(?: eu)?) )?"
_CAD_VERB = re.compile(_CAD_PREFIX + r"(?:fazer (?:um |o )?cadastro|cadastro|cadastr(?:ar|a|e|o))\b(?P<rest>.*)$")
_CAD_NEW = re.compile(_CAD_PREFIX + r"(?:(?:registrar|adicionar|adiciona|incluir|inclui|criar|cria|abrir) (?:um |uma )?)?"
                      r"(?:nov[oa] (?:empresa|cliente|local|lugar)|(?:empresa|cliente|local) nov[oa])\b(?P<rest>.*)$")
_CAD_NOT = re.compile(r"\s*(?:(?:o|a|um|uma|meu|minha|esse|essa|mais um|mais uma)\s+)?(?:recebimentos?|lancamentos?|pagamentos?|trabalhos?|turnos?|metas?"
                      r"|registros?|comandas?|gastos?|despesas?|valor|valores|horas?|agendas?)\b")
_CAD_SKIP = frozenset("o a os as um uma meu minha nova novo nov empresa cliente local lugar salario freela freelance projeto fixo".split())
_CAD_LINK = frozenset("de do da dos das chamado chamada chamad com nome".split())
_CAD_STOP = frozenset("freela freelance projeto salario por paga pagam pagando que valor fixo dia dias r como recebo ganho".split())
# Desistência do cadastro, também com complemento ("não quero mais cadastrar nada") ou depois de "deixa pra lá," (conversa-r1-09).
_CAD_QUIT = re.compile(r"(?:(?:ah|entao|ok|nao|deixa (?:pra|para) la|esquece(?: isso)?|desisto|melhor nao),? )?"
                       r"(?:nao quero(?: mais)?(?: (?:cadastrar|fazer|o cadastro|fazer o cadastro|cadastro))?(?: (?:nada|isso|nao|agora|mais)){0,2}"
                       r"|nao vou (?:mais )?cadastrar(?: (?:nada|isso))?(?: nao)?|nao precisa(?: mais)?(?: cadastrar)?|para|pare|parar|parei|chega"
                       r"|sair|sai|desisto|desisti|cancela(?:r)? (?:o )?cadastro)(?:,? (?:por favor|obrigad[oa]|valeu))?")
# conversa-r2-11: desistência dita de outro jeito. Em qualquer etapa, "não quero/vou (mais) ... cadastrar/cadastro/ninguém"; na
# etapa do nome, também "não quero ...", "deixa para depois", "outra hora" e "desiste" (nunca viram nome).
_CAD_QUIT_MORE = re.compile(r"(?:(?:ah|entao|ok),? )?nao (?:quero|vou|preciso)\b(?:(?! nao ).)*\b(?:cadastr\w*|ninguem)\b.*")
_CAD_QUIT_NAME = re.compile(r"(?:(?:ah|entao|ok),? )?(?:nao quero|nao vou|deixa (?:pra|para|p) (?:depois|outra hora|outro dia)|outra hora|outro dia|depois eu (?:vejo|cadastro|faco)"
                            r"|desiste|desistir|esquece)\b")
# "não quero cadastrar prazo", "não vou cadastrar valor", "não quero cadastrar o dia": fala de um campo, não do cadastro inteiro.
# Nunca encerra o cadastro; no prazo, vale como [Pular]; nos outros campos, a pergunta se repete (conversa-r3-06).
_CAD_FIELD_WORD = re.compile(r"\b(?:prazos?|valor(?:es)?|dias?|data|forma|preco|precos)\b")
_CAD_NO_TERM = re.compile(r"(?:(?:ah|entao|ok),? )?nao (?:quero|vou|preciso)\b.*\bprazos?\b.*")
# "não tem prazo", "sem prazo combinado": a resposta natural a "Tem prazo combinado para pagar?" vale como [Pular] (conversa-r3-12).
_CAD_NO_TERM_SAID = re.compile(r"(?:nao|sem|nao tem|nao ha|nao existe|nao temos)(?: nenhum)? prazos?(?: combinados?| definidos?| fixos?)?(?: nao)?")
_CAD_PULAR = re.compile(r"(?:pular|pula|nao tem|sem prazo|nao sei|nao|nenhum|nenhuma|tanto faz|depois vejo|sem dia)")
_CAD_VARIA = re.compile(r"(?:varia|variavel|depende|nao sei|nao tem|a combinar|sem valor fixo)(?: .*)?")


def _cadastro_new(state, category=None):
    return {"v": DRAFT_VERSION, "intent": "cadastro", "step": "category", "day": state["date"], "turns": 0, "misses": 0,
            "category": category, "name": None, "mode": None, "rate": None, "term": None, "term_done": False,
            "salary_amount": None, "salary_done": False, "pay_day": None, "pay_day_done": False}


def _s2_ready():
    """As conferências da S2 já são as de verdade (o stub recusa tudo, inclusive o [Pular] do prazo)."""
    found = _safe(rei_cadastro.check_term, None, default=None)
    return isinstance(found, dict) and found.get("ok") is True


def _cad_name_question(d):
    noun = _CAD_NOUN.get(d.get("category"), "empresa")
    question = "Qual o nome da empresa?" if noun == "empresa" else f"Qual o nome do {noun}?"
    if d.get("avoid"):
        question += f" Use um nome diferente de “{d['avoid']}”."
    return question


def _match(name, key, category, origin):
    return {"name": name, "key": key, "category": category, "origin": origin}


def _local_check_name(name, category, state):
    """Conferência mínima do nome enquanto a da S2 (``rei_cadastro.check_name``) não chegou: os mesmos motivos e textos."""
    clean = " ".join(str(name or "").split()).strip(" .,;:!?\"'“”")
    key = _key(clean)
    question = _cad_name_question({"category": category})
    if not key or not any(c.isalnum() for c in clean):
        return {"ok": False, "reason": "empty", "message": question, "match": None}
    if len(clean) > 100:
        return {"ok": False, "reason": "too_long", "message": "O nome pode ter até 100 caracteres. Pode escrever um nome mais curto?", "match": None}
    words = key.split()
    if _guided_reserved(key) or (len(words) == 1 and words[0] in _NOT_COMPANY | _GENERIC | _COMMON):
        return {"ok": False, "reason": "reserved", "message": f"“{clean}” não serve como nome. {question}", "match": None}
    entry = _entry_for(clean, _sources(state))
    salary = _salary_source(state, clean)
    if entry and entry["workplace_id"]:
        found = _match(entry["name"], key, entry["place_category"] or "freelance", "cadastro")
        if found["category"] == category:
            return {"ok": False, "reason": "same_type", "message": f"“{entry['name']}” já está cadastrado.", "match": found}
        return {"ok": False, "reason": "other_type", "match": found,
                "message": f"Já existe um cadastro chamado “{entry['name']}”. Cada nome tem um tipo só; use outro nome."}
    if salary:
        found = _match(salary.get("name"), key, "salary", "cadastro")
        if category == "salary":
            return {"ok": False, "reason": "same_type", "message": f"“{salary.get('name')}” já está cadastrada como salário.", "match": found}
        return {"ok": False, "reason": "other_type", "match": found,
                "message": f"Já existe um cadastro chamado “{salary.get('name')}”. Cada nome tem um tipo só; use outro nome."}
    if entry and entry["has_rows"]:
        found = _match(entry["name"], key, entry["category"] or "freelance", "historico")
        if found["category"] != category:
            return {"ok": False, "reason": "history_other_type", "match": found,
                    "message": f"“{entry['name']}” aparece como {CATEGORY_LABELS.get(found['category'], found['category'])}. É a mesma?"}
        return {"ok": True, "reason": None, "message": "", "match": found}
    return {"ok": True, "reason": None, "message": "", "match": None}


def _check_name(name, category, state):
    if _s2_ready():
        found = _safe(rei_cadastro.check_name, name, category, state, default=None)
        if isinstance(found, dict) and "ok" in found and "reason" in found:
            return found
    return _local_check_name(name, category, state)


def _cad_display(raw):
    raw = " ".join(str(raw).split()).strip(" .,;:!?\"'“”")
    return _display(raw, 0, len(raw))


def _cad_quote(raw):
    """O texto da pessoa para citar entre aspas: inteiro até 100 caracteres (o limite do formulário); mais que isso, cortado com "…"
    (tela-r3-02). Antes, o corte seco em 60 fechava as aspas no meio do que ela escreveu."""
    # O mesmo recorte de ``_cad_display`` sem o limite de 100: o hífen ou o ponto do fim que ele tira não é corte (tela-1).
    full = " ".join(" ".join(str(raw).split()).strip(" .,;:!?\"'“”").split()).strip(" .-")
    shown = _cad_display(raw)
    return shown if len(full) <= len(shown) else shown[:99].rstrip() + "…"


def _cad_set_name(d, raw, state, forced=False):
    """Confere o nome dito (como o formulário) e guarda ou abre a dúvida. True, ou o texto do problema (a pergunta repete)."""
    for field in ("similar", "conflict", "registered"):
        d.pop(field, None)
    plain = _norm(" ".join(str(raw or "").split())).strip(" .,;:!?\"'")
    if re.match(r"nao (?:sugerir|sugira|quero|vou|precis\w*|sei|lembro|tenho|tem|lanca\w*)\b", plain):
        # conversa-r2-11: "não sugerir mais esse local" (o texto do botão da D13), "não sei" e parecidas nunca viram nome.
        return f"“{_cad_quote(raw)}” não parece um nome. {_cad_name_question(d)}"
    if re.match(r"nao\b", plain) and d.pop("not_name", None) != _key(plain):
        # Outro nome que começa por "não": o Rei confere uma vez e aceita o nome repetido.
        d["not_name"] = _key(plain)
        return f"“{_cad_quote(raw)}” não parece um nome. Se o nome for esse mesmo, escreva de novo. {_cad_name_question(d)}"
    d.pop("not_name", None)
    launch = _LAUNCH_START.match(plain)
    if launch and d.pop("launch_like", None) != _key(plain) and (
            not plain[launch.end():].strip() or _LAUNCH_TAIL.match(plain[launch.end():])):
        # dados-r4-02: "recebi do bar exemplo" é um lançamento, não um nome; o nome é perguntado de novo. Só o verbo seguido de
        # ligação de lançamento ("do", "no", "um", valor, data) é recusado, e o nome repetido vale ("Caiu do Céu"; dados-r2-05).
        tail = bool(plain[launch.end():].strip())
        if tail:
            d["launch_like"] = _key(plain)
        return (f"“{_cad_quote(raw)}” parece um lançamento, não um nome. " + ("Se o nome for esse mesmo, escreva de novo. " if tail else "")
                + _cad_name_question(d))
    d.pop("launch_like", None)
    found = _check_name(raw, d["category"], state)
    reason, match = found.get("reason"), found.get("match") if isinstance(found.get("match"), dict) else None
    if found.get("ok") or (forced and reason == "similar"):
        d["name"] = match["name"] if match and _key(match.get("name")) == _key(raw) else _cad_display(raw)
        d.pop("avoid", None)
        return True
    if reason == "similar" and match:
        d["similar"] = {"match": match["name"], "typed": _cad_display(raw)[:100]}
        return True
    if reason == "history_other_type" and match and match.get("category") in CATEGORY_LABELS:
        d["conflict"] = {"name": match["name"], "category": match["category"]}
        return True
    if reason == "same_type" and match:
        d["registered"] = {"name": match["name"], "message": _clip(found.get("message") or f"“{match['name']}” já está cadastrado.", 200)}
        return True
    return found.get("message") or _cad_name_question(d)


def _cadastro_step(d):
    if not d.get("category"):
        return "category"
    if not d.get("name"):
        return "name"
    if d["category"] == "salary":
        if not d.get("salary_done"):
            return "salary_amount"
        return None if d.get("pay_day_done") else "pay_day"
    if not d.get("mode"):
        return "mode"
    if d.get("rate") is None:
        return "rate"
    return None if d.get("term_done") else "term"


def _cadastro_question(d):
    step, project = d["step"], d.get("category") == "project"
    if step == "category":
        return "Qual o tipo?", [_option("Freelance", "freelance"), _option("Projeto", "projeto"), _option("Salário", "salário")]
    if step == "name":
        if d.get("similar"):
            similar = d["similar"]
            new = "Cliente novo" if project else "Empresa nova"
            return (f"Já existe “{similar['match']}”. É ela ou um cadastro novo, “{similar['typed']}”?",
                    [_option(similar["match"]), _option(new, "empresa nova")])
        if d.get("conflict"):
            conflict = d["conflict"]
            label = CATEGORY_LABELS[conflict["category"]]
            return f"“{conflict['name']}” aparece como {label}. É a mesma?", [_option(f"Sim, é {label}", "sim, é a mesma"), _option("Não, é outra", "não, é outra")]
        if d.get("registered"):
            name = d["registered"]["name"]
            launch = _option("Lançar salário", f"lançar um valor de salário de {name}") if d["category"] == "salary" else \
                _option("Lançar trabalho", f"lançar trabalho de {name}")
            return d["registered"]["message"], [launch, _option("Outro nome", "outro nome")]
        return _cad_name_question(d), []
    if step == "mode":
        fixed = "Valor fixo por entrega" if project else "Valor fixo por trabalho"
        return ("Paga por hora ou valor fixo por entrega?" if project else "Paga por hora ou valor fixo por trabalho?"), \
            [_option("Por hora", "por hora"), _option(fixed, "valor fixo")]
    if step == "rate":
        if d.get("mode") == "hourly":
            return "Qual o valor por hora?", []
        return ("Qual o valor fixo por entrega?" if project else "Qual o valor fixo por trabalho?"), \
            [_option("Varia a cada entrega" if project else "Varia a cada trabalho", "varia")]
    if step == "term":
        return ("Tem prazo combinado para pagar? Quantos dias depois " + ("da entrega?" if project else "do trabalho?")), \
            [_option("No mesmo dia", "no mesmo dia"), _option("Pular", "pular")]
    if step == "salary_amount":
        return "Qual o valor do salário por mês?", [_option("Varia", "varia")]
    return "Em que dia do mês costuma cair?", [_option("Varia", "varia")]


def _cadastro_ask(d, msg, lead=""):
    step = _cadastro_step(d)
    if step is None:
        return _cadastro_finish(d, msg, lead)
    d["step"] = step
    question, options = _cadastro_question(d)
    plain_name = step == "name" and not (d.get("similar") or d.get("conflict") or d.get("registered"))
    reply = lead if lead and plain_name and lead.rstrip().endswith("?") else " ".join(part for part in (lead, question) if part)
    return _result(_clip(reply), draft=d, intent="cadastro", options=options)


def _cadastro_finish(d, msg, lead=""):
    """Cartão kind 'workplace' (seção 7.4). Nada é gravado aqui: o servidor confere de novo e grava só no Confirmar."""
    category, name = d["category"], d["name"]
    if any(isinstance(p, dict) and p.get("kind") == "workplace" and _key(p.get("name")) == _key(name) for p in msg.state.get("pending_proposals") or []):
        return _result("Já existe um cartão aberto para esse cadastro. Confirme ou descarte o que está na conversa; não criei outro.",
                       intent="register_duplicate")
    proposal = {"kind": "workplace", "category": category, "name": name}
    if category == "salary":
        proposal.update(mode=None, amount=d.get("salary_amount") or "0.00", payment_days=None, pay_day=d.get("pay_day"))
    else:
        proposal.update(mode=d["mode"], amount=d.get("rate") or "0.00", payment_days=d.get("term"), pay_day=None)
    reply = "Confira o cadastro no cartão. Só entra ao confirmar, e nenhum valor é lançado."
    return _result(_clip(" ".join(part for part in (lead, reply) if part)), proposal, intent="cadastro_done")


def _cad_money(msg):
    """Valor dito numa etapa de valor do cadastro (centavos), um aviso, ou None."""
    value = _guided_amount(msg)
    if value is None:
        bare = re.fullmatch(r"(?:r\$\s*)?" + _NUM + r"\s*(?:reais|real)?(?:\s*(?:/|por|a)\s*(?:h|hora|mes|trabalho|entrega))?", msg.plain.strip(" .!"))
        value = _parse_number(bare[1]) if bare else None
    return value


def _cad_rate(d, text, msg):
    if d["mode"] == "hourly" and (_CAD_VARIA.fullmatch(msg.plain.strip(" .!")) or msg.plain.strip(" .!") in ("0", "zero", "0,00")):
        return "O valor da hora precisa ser maior que zero."  # como o formulário: por hora é obrigatório e maior que 0
    if _s2_ready():
        found = _safe(rei_cadastro.check_rate, d["mode"], text, default=None)
        if isinstance(found, dict) and found.get("ok") and isinstance(found.get("cents"), int):
            d["rate"] = _money_str(found["cents"])
            return True
        if isinstance(found, dict) and found.get("message"):
            return found["message"]
    answer = msg.plain.strip(" .!")
    if _CAD_VARIA.fullmatch(answer) or answer in ("0", "zero"):
        if d["mode"] == "hourly":
            return "O valor da hora precisa ser maior que zero."
        d["rate"] = "0.00"
        return True
    value = _cad_money(msg)
    if isinstance(value, int):
        d["rate"] = _money_str(value)
        return True
    return value


def _cad_term(d, text, msg):
    answer = msg.plain.strip(" .!")
    if _CAD_PULAR.fullmatch(answer) or _CAD_NO_TERM.fullmatch(answer) or _CAD_NO_TERM_SAID.fullmatch(answer):
        d["term"], d["term_done"] = None, True
        return True
    spoken = re.fullmatch(r"(?:(?:em|de|com) )?(" + _COUNT_ALT + r"|um|uma)\s+dias?(?: depois| apos o trabalho)?", answer)
    if spoken and not spoken[1].isdigit():
        # "trinta dias", "dez dias": a quantidade por extenso vira o número de dias (conversa-r3-12).
        days = 1 if spoken[1] in ("um", "uma") else _count_value(" ".join(spoken[1].split()))
        text = f"{days} dias"
        msg = _Message(text, msg.state)
        answer = msg.plain
    if _s2_ready():
        found = _safe(rei_cadastro.check_term, text, default=None)
        if isinstance(found, dict) and found.get("ok") and isinstance(found.get("days"), int):
            d["term"], d["term_done"] = found["days"], True
            return True
        if isinstance(found, dict) and found.get("message"):
            return found["message"]
    if _SAME_DAY.fullmatch(answer) or answer in ("0", "zero"):
        d["term"], d["term_done"] = 0, True
        return True
    m = _TERM_ANSWER.fullmatch(answer)
    if m:
        if int(m[1]) > TERM_MAX_DAYS:
            return f"O prazo vai de 0 a {TERM_MAX_DAYS} dias."
        d["term"], d["term_done"] = int(m[1]), True
        return True
    return None


def _cad_salary_amount(d, text, msg):
    answer = msg.plain.strip(" .!")
    if _s2_ready():
        found = _safe(rei_cadastro.check_salary, text, None, default=None)
        if isinstance(found, dict) and found.get("ok"):
            cents = found.get("cents")
            d["salary_amount"], d["salary_done"] = _money_str(cents) if isinstance(cents, int) and cents > 0 else "0.00", True
            return True
        if isinstance(found, dict) and found.get("message") and not _CAD_VARIA.fullmatch(answer):
            return found["message"]
    if _CAD_VARIA.fullmatch(answer) or answer in ("0", "zero"):
        d["salary_amount"], d["salary_done"] = "0.00", True
        return True
    value = _cad_money(msg)
    if isinstance(value, int):
        d["salary_amount"], d["salary_done"] = _money_str(value), True
        return True
    return value


def _cad_pay_day(d, text, msg):
    answer = msg.plain.strip(" .!")
    if _CAD_VARIA.fullmatch(answer) or _CAD_PULAR.fullmatch(answer):
        d["pay_day"], d["pay_day_done"] = None, True
        return True
    if _s2_ready():
        amount = d.get("salary_amount") if d.get("salary_amount") not in (None, "0.00") else "varia"
        found = _safe(rei_cadastro.check_salary, amount, text, default=None)
        if isinstance(found, dict) and found.get("ok"):
            d["pay_day"], d["pay_day_done"] = found.get("pay_day"), True
            return True
        if isinstance(found, dict) and found.get("message"):
            return found["message"]
    m = re.fullmatch(r"(?:todo )?(?:dia )?(\d{1,2})(?: de cada mes| do mes)?", answer)
    if m and 1 <= int(m[1]) <= 31:
        d["pay_day"], d["pay_day_done"] = int(m[1]), True
        return True
    return "Informe o dia do mês em que costuma cair, de 1 a 31." if m else None


def _cadastro_answer(d, msg):
    """Resposta à etapa em aberto: True, um aviso (a pergunta repete) ou None quando não é resposta."""
    step, answer, text = d["step"], msg.plain.strip(" .!"), " ".join(msg.text.split())
    if step == "category":
        kind = re.fullmatch(r"(?:e |eh |um |uma |de |do tipo )?(salario|projeto|freela|freelance|local)s?", answer)
        category = {"salario": "salary", "projeto": "project"}.get(kind[1], "freelance") if kind else \
            (_strong_category(msg.blank) if len(answer.split()) <= 4 else None)
        if not category:
            return None
        d["category"] = category
        typed = d.pop("typed_name", None)
        return _cad_set_name(d, typed, msg.state) if typed else True
    if step == "name":
        if msg.is_question:
            return None
        if d.get("similar"):
            similar = d.pop("similar")
            if _key(answer) == _key(similar["match"]) or _SAME_COMPANY.fullmatch(answer):
                return _cad_set_name(d, similar["match"], msg.state, forced=True)
            if _NEW_COMPANY.fullmatch(answer) or _NOT_THAT.fullmatch(answer) or answer in ("cadastro novo", "e novo", "nova", "novo"):
                return _cad_set_name(d, similar["typed"], msg.state, forced=True)
        if d.get("conflict"):
            conflict = d.pop("conflict")
            short = rei_language.short_answer(msg.norm, None, [])["kind"]
            if short == "yes" or re.fullmatch(r"(?:sim,? )?(?:e |eh )?(?:a mesma|mesma|isso|e (?:salario|projeto|freela|freelance))(?: .*)?", answer):
                d["category"], d["name"] = conflict["category"], conflict["name"]
                return True
            if short == "no" or _NOT_THAT.fullmatch(answer) or re.fullmatch(r"(?:nao,? )?(?:e )?outra(?: empresa)?", answer):
                d["avoid"] = conflict["name"]
                return True
        if d.get("registered"):
            d.pop("registered")
            if re.fullmatch(r"(?:um |uma )?outro nome|outr[ao]|nao", answer):
                return True
        if re.fullmatch(r"(?:um |uma )?outro nome", answer):
            return True
        return _cad_set_name(d, text, msg.state)
    if step == "mode":
        if re.search(r"\bhoras?\b", answer):
            d["mode"] = "hourly"
        elif re.search(r"\bfix[oa]\b|\bpor (?:trabalho|entrega|turno|evento)\b|\bdiaria\b|\bfechado\b", answer):
            d["mode"] = "fixed"
        else:
            return None
        return True
    if step == "rate":
        return _cad_rate(d, text, msg)
    if step == "term":
        return _cad_term(d, text, msg)
    if step == "salary_amount":
        return _cad_salary_amount(d, text, msg)
    return _cad_pay_day(d, text, msg)


def _cad_back(d):
    """"voltar" no cadastro: desfaz a última resposta e repete a pergunta dela."""
    order = ["category", "name"] + (["salary_amount", "pay_day"] if d.get("category") == "salary" else ["mode", "rate", "term"])
    current = _cadastro_step(d) or order[-1]
    at = order.index(current) if current in order else len(order)
    if at == 0:
        return False
    previous = order[at - 1] if _cadastro_step(d) else order[-1]
    reset = {"category": {"category": None}, "name": {"name": None}, "mode": {"mode": None}, "rate": {"rate": None},
             "term": {"term": None, "term_done": False}, "salary_amount": {"salary_amount": None, "salary_done": False},
             "pay_day": {"pay_day": None, "pay_day_done": False}}[previous]
    d.update(reset)
    for field in ("similar", "conflict", "registered"):
        d.pop(field, None)
    return True


# Frase que começa como um lançamento ("recebi do bar exemplo", "fiz um freela no ...", "vou receber o salário da ..."): nunca é
# nome de empresa (dados-r4-02).
_LAUNCH_START = re.compile(r"(?:eu |ja |hoje |ontem )*(?:recebi|recebemos|fiz|fizemos|trabalhei|trabalhamos|vou receber|vai cair|caiu|cairam|entrou"
                           r"|entraram|me pagaram|pagaram|lancei)\b")


# Depois do verbo de lançamento, o que diz que a frase é um lançamento e não um nome ("recebi do", "fiz um", "caiu 200", "entrou hoje").
_LAUNCH_TAIL = re.compile(r"\s*(?:(?:do|da|dos|das|de|no|na|nos|nas|um|uma|o|a|os|as|meu|minha|pelo|pela|com|valor|hoje|ontem|agora|ja)\b"
                          r"|r?\$|\d)")


def _leaves_cadastro(msg, d=None):
    """Um lançamento escrito por extenso no meio do cadastro: o cadastro fica de lado. Também sem valor, quando a frase começa por
    um verbo de lançamento e diz de onde ("recebi o salário da empresa exemplo", "fiz um freela no bar exemplo ontem"; dados-r4-02),
    mas só nas etapas do tipo e do nome: nas etapas de forma, valor, prazo e dia, "recebi no mesmo dia" ou "me pagaram no dia 5" respondem a
    pergunta (ou ela se repete), e nenhuma origem nova sai de "no mesmo dia" (conversa-r2-01)."""
    intent, weak = _launch_intent(msg)
    if _WANTS_TO_LAUNCH.search(msg.blank):
        return True
    if d is not None and d.get("step") not in ("category", "name"):
        return bool(intent and not weak and msg.amounts and msg.known)
    if intent and not weak and msg.amounts and (msg.known or msg.source()):
        return True
    return bool(intent and not weak and _LAUNCH_START.match(msg.plain)
                and (msg.known or msg.source() or re.search(r"\b(?:do|da|dos|das|no|na|nos|nas|de|o|a|um|uma|meu|minha)\s+\w", msg.plain)))


def _cadastro(d, msg):
    """Uma resposta dentro do cadastro pelo Rei."""
    d["turns"] += 1
    answer = msg.plain.strip(" .!")
    if _GIVE_UP_ONLY.fullmatch(answer) or _CANCEL_ALONE.fullmatch(msg.plain) or _CANCEL_THIS.fullmatch(answer) or _CAD_QUIT.fullmatch(answer) \
            or (_CAD_QUIT_MORE.fullmatch(answer) and not _CAD_FIELD_WORD.search(answer)) or (d.get("step") == "name" and not d.get("similar") and _CAD_QUIT_NAME.match(answer)):
        return _result("Tudo bem. Nada foi cadastrado.", intent="draft_cleared")
    restart = _cadastro_start(msg, d)
    if restart:
        return restart
    if rei_language.step_back(msg.norm):
        if not _cad_back(d):
            return _cadastro_ask(d, msg, "Essa é a primeira pergunta.")
        return _cadastro_ask(d, msg, "Voltei uma pergunta.")
    if _leaves_cadastro(msg, d):
        result = _without_draft(msg)
        result["reply"] = _fit(["Deixei de lado o cadastro, incompleto.", _clip(result["reply"], REPLY_LIMIT - 50)])
        return result
    step_options = _cadastro_question(d)[1] if d["step"] in ("category", "mode", "name") else []
    if step_options:
        picked = rei_language.short_answer(msg.norm, None, step_options)
        if picked["kind"] == "option" and picked["value"]:
            msg = _Message(picked["value"], msg.state)
    outcome = None if (msg.is_question or _HELP.search(msg.plain)) and d["step"] != "name" else _cadastro_answer(d, msg)
    if outcome is None:
        aside = _help_request(msg) or _queries(msg) if (msg.is_question or _HELP.search(msg.plain)) else None
        if aside:
            question = _cadastro_question(d)[0]
            reminder = "Seu cadastro continua. " + (question.split("?")[0] + "?" if "?" in question else question)
            return {**aside, "reply": _fit([_clip(aside["reply"], REPLY_LIMIT - len(reminder) - 1), reminder]), "draft": d,
                    "options": _cadastro_question(d)[1]}
        d["misses"] += 1
        if d["misses"] >= 3:
            return _result("Não consegui continuar e parei aqui. Nada foi gravado. Para recomeçar, escreva “cadastrar empresa”.", intent="draft_cleared")
        return _cadastro_ask(d, msg, "Não entendi.")
    d["misses"] = 0
    return _cadastro_ask(d, msg, outcome if isinstance(outcome, str) else "")


_CAD_ARTICLES = frozenset("o a os as um uma meu minha".split())
_CAD_NOUNS = frozenset("empresa cliente local lugar".split())
_CAD_NEWS = frozenset("nova novo nov".split())
_CAD_OTHERS = frozenset("outro outra outros outras".split())
_CAD_MONEY_WORDS = frozenset("reais real mil k centavos centavo conto contos pila pilas".split())
_CAD_TIED = re.compile(r"\s*(?:reais |real )?(?:por hora|a hora|/\s*h\b|por (?:trabalho|entrega|mes)|fix[oa]\b)")
_CAD_TIED_BEFORE = re.compile(r"(?:por hora|a hora|fix[oa]|por (?:trabalho|entrega|mes))\s*(?:de\s+)?,?\s*$")
# Data do trabalho depois de um número ("Bar Novo 200 ontem", "150 sexta"): o número é o valor, não parte do nome (dados-r2-01).
_CAD_DATE_WORDS = frozenset(("hoje", "hj", "ontem", "amanha", "anteontem", "feira") + tuple(WEEKDAYS) + MONTHS + MONTH_SHORT)
_CAD_TYPES = {"salario": "salary", "salarios": "salary", "projeto": "project", "projetos": "project", "freela": "freelance",
              "freelas": "freelance", "freelance": "freelance", "freelances": "freelance", "frela": "freelance", "frila": "freelance"}


_CAD_ORDINALS = frozenset("primeiro segundo terceiro quarto quinto sexto setimo oitavo nono decimo ultimo".split())
# Verbo de pagamento depois do valor ("3500 cai todo dia 5", "3500 pago dia 5"): o número é o valor e o nome acaba antes (conversa-r2-05).
_CAD_PAY_VERBS = frozenset("""cai caem cair caindo pago paga pagam pagos pagas entra entram recebo recebe recebem depositado depositam deposita
 vem chega chegam pagamento pagamentos sempre""".split())  # "vem/chega/deposita/sempre dia 5", "pagamento dia 5" (conversa-r3-02)
# Ligação ou data depois do valor ("3500 no dia 5", "desde janeiro", "a partir de 05/01", "em janeiro"): o nome acaba no número
# (dados-r3-07).
_CAD_AFTER_VALUE = frozenset("no na nos nas em desde a ate partir apartir".split())
_CAD_SINCE = frozenset("desde partir apartir".split())


def _cad_date_after_link(words, k):
    """``words[k]`` é uma ligação seguida de data ("no dia 5", "em janeiro", "a partir de 05/01", "até 31/01"): o número antes dela é
    o valor. Ligação seguida de palavra comum ("Casa 1 na Praia", "Buffet 100 em Festa") continua o nome (conferência final, dados-2)."""
    word = words[k][0] if k < len(words) else ""
    if word in _CAD_SINCE:
        return True
    if word not in _CAD_AFTER_VALUE:
        return False
    nxt = words[k + 1][0] if k + 1 < len(words) else ""
    return nxt in ("dia", "dias") or nxt in _CAD_SINCE or nxt in _CAD_DATE_WORDS or bool(re.fullmatch(r"\d{1,2}(?:/\d{1,2}(?:/\d{2,4})?)?", nxt))


def _cad_period_at(words, k):
    """"todo dia", "toda semana", "todo mês", "mensal" a partir de ``words[k]``: a frequência do pagamento, que nunca é nome."""
    word = words[k][0] if k < len(words) else ""
    after = words[k + 1][0] if k + 1 < len(words) else ""
    return word in ("mensal", "mensais", "mensalmente") or (word in ("todo", "toda", "todos", "todas") and (
        after in ("dia", "dias", "mes", "meses", "semana", "semanas", "quinzena") or after in _CAD_ORDINALS
        or re.fullmatch(r"\d{1,2}[o°ºa]", after)))  # "todo quinto dia útil", "todo 5º dia útil" (conversa-r3-02)


def _cad_name_goes_on(words, k):
    """A palavra ``words[k]`` continua um nome: palavra comum, que não é forma, valor, ligação nem frequência."""
    word = words[k][0] if k < len(words) else ""
    return bool(re.fullmatch(r"[a-z]\w*", word)) and word not in _CAD_STOP and word not in _CAD_LINK and word not in _CAD_MONEY_WORDS \
        and not _cad_period_at(words, k)


def _cad_name_span(words, local=False, text=None):
    """Começo e fim (índices em ``words``) do nome dito no atalho, e o tipo dito antes dele (ou None).

    Depois do verbo saem só o artigo, "nova"/"novo" e UM substantivo ("empresa", "cliente", "local") ou UMA palavra de tipo
    ("freela", "salário", "projeto"), além de "de"/"chamado". O que vem depois é o nome, inteiro: "cadastrar empresa Empresa Beta"
    é "Empresa Beta", e em "cadastrar freela empresa salário exemplo" o "salário" é parte do nome (conversa-02).

    "local" ou "lugar" antes do nome dizem freelance (``local``: dito antes do trecho, como em "novo local ..."). Com um
    substantivo antes do nome, a palavra de tipo no meio dele fica no nome ("cadastrar novo local Bar Projeto Vida",
    "cadastrar empresa Restaurante Freela Feliz"; conversa-r1-04).

    "outro", "outra" e "mais um" também só valem antes do substantivo ("cadastrar outro local Bar Sul"); "nova"/"novo" depois do
    substantivo ou do tipo é parte do nome ("cadastrar empresa Nova Era Eventos"), salvo escrito em minúscula logo depois do
    substantivo ("cadastrar empresa nova Bar Sul"; ``text``, o trecho original com as maiúsculas; conversa-r2-04)."""
    i, before, noun = 0, None, local
    while i < len(words):
        word = words[i][0]
        nxt = words[i + 1][0] if i + 1 < len(words) else ""
        if word in _CAD_ARTICLES or (word in _CAD_OTHERS and before is None and not noun):
            i += 1
        elif word == "mais" and nxt in ("um", "uma") and before is None and not noun:
            i += 2
        elif word in _CAD_NEWS and (before is None and not noun or (
                i > 0 and words[i - 1][0] in _CAD_NOUNS and text is not None and not text[words[i][1]:words[i][1] + 1].isupper())):
            i += 1
        elif word in _CAD_TYPES and before is None and not noun:
            before, i = _CAD_TYPES[word], i + 1
        elif word in _CAD_NOUNS and not noun and before is None:
            noun, local, i = True, local or word in ("local", "lugar"), i + 1
        elif word == "fixo" and before is None and not noun:
            i += 1
        else:
            break
    while i < len(words) and words[i][0] in _CAD_LINK:
        i += 1
        if i < len(words) and words[i][0] in _CAD_TYPES and before is None and i + 1 < len(words):
            before, i = _CAD_TYPES[words[i][0]], i + 1  # "cadastrar cliente de projeto Estúdio X"
    if local and before is None:
        before = "freelance"
    start, end = i, i
    for k, (word, _, _) in enumerate(words[i:], i):
        if word in ",;:" or word in ("r$", "$") or re.match(r"r?\$?\d", word):  # "R$ 3.500": o "R$" solto encerra o nome
            # Número no meio do nome ("Loja 2 Irmãos", "Padaria 24 horas"): o nome continua quando uma palavra vem logo depois.
            after = words[k + 1][0] if k + 1 < len(words) else ""
            # Número seguido de ligação e data é o valor ("Loja Sul 3500 desde janeiro", "3500 no dia 5"); seguido de palavra comum,
            # inclusive ligação sem data, parte do nome ("Bar 100 Limites", "Casa 1 na Praia", "Estúdio 360 graus"). "dia N" logo
            # depois também encerra o nome (dados-r3-07, conversa-r3-02; conferência final, dados-2).
            day_after = after == "dia" and k + 2 < len(words) and re.fullmatch(r"\d{1,2}", words[k + 2][0])
            if not (re.fullmatch(r"\d{1,4}", word) and end > start and re.fullmatch(r"[a-z]\w*", after)
                    and after not in _CAD_STOP and after not in _CAD_LINK and after not in _CAD_MONEY_WORDS
                    and after not in _CAD_DATE_WORDS and after not in _CAD_PAY_VERBS and not _cad_date_after_link(words, k + 1)
                    and not day_after and not _cad_period_at(words, k + 1)):
                break
            end += 1
            continue
        if word in _CAD_STOP and not (before and word in _CAD_TYPES) and not (noun and word in _CAD_TYPES and end > start and _cad_name_goes_on(words, k + 1)):
            break  # sem tipo antes do nome, a palavra de tipo depois dele diz o tipo ("bar exemplo centro freela")
        if end > start and _cad_period_at(words, k):
            break  # "3500 todo dia 5", "3500 mensal": a frequência fica fora do nome (conversa-r1-05)
        end += 1
    return start, end, before


def _cad_amount(cut, name_span, category):
    """Valor do atalho, lido como o resto do chat (``_amounts``: "30 centavos", "2 mil", "R$"), fora do nome. Vale só o valor com
    marca (R$, reais, centavos, vírgula) ou ligado à forma ("30 por hora", "por hora 30", "fixo 150"); no salário, também um único
    número solto. Dois candidatos, ou "1,200" (R$ 1,20 ou R$ 1.200,00?), ficam sem valor: o Rei pergunta (conversa-01)."""
    work = _blank(cut, [name_span]) if name_span else cut
    if re.search(r"\d,\d{3}(?!\d)", work):
        return None
    masked, _ = _mask_non_money(work, [])
    found = _amounts(work, masked)
    tied = [a for a in found if a[3] or _CAD_TIED.match(work, a[2]) or _CAD_TIED_BEFORE.search(work, 0, a[1])]
    if not tied and category == "salary" and len(found) == 1:
        tied = found
    return tied[0][0] if len(tied) == 1 else None


def _cad_parse(d, rest_norm, rest_text, whole, state):
    """Atalho: "cadastrar o bar exemplo centro, freela, 80 por hora" pula o que a frase já disse. Valor sem a forma (por hora ou
    fixo) não é presumido: a forma é perguntada e o valor também."""
    words = [(m.group(), m.start(), m.end()) for m in re.finditer(r"[^\s,;:]+|[,;:]", rest_norm)]
    local = bool(re.search(r"\b(?:nov[oa]|outro|mais um) (?:local|lugar)\b|\b(?:local|lugar) novo\b|^\s*cadastr\w* (?:um |o )?(?:novo )?(?:local|lugar)\b", whole))
    first, last, before = _cad_name_span(words, local=local and not re.match(r"\s*(?:(?:o|a|um|uma|nov[oa]|outr[oa]|mais) )*(?:local|lugar)\b", rest_norm),
                                         text=rest_text if len(rest_text) == len(rest_norm) else None)
    # Tipo: o dito antes do nome; sem ele, o dito fora do nome. Dois tipos diferentes fora do nome: o Rei pergunta.
    outside = {_CAD_TYPES[w] for k, (w, _, _) in enumerate(words) if w in _CAD_TYPES and not first <= k < last}
    if before:
        d["category"] = before
    elif len(outside) == 1:
        d["category"] = outside.pop()
    elif not outside and re.search(r"\b(?:novo|outro|mais um) (?:local|lugar)\b|\b(?:local|lugar) novo\b|^\s*cadastr\w* (?:um |o )?(?:local|lugar)\b", whole):
        d["category"] = "freelance"
    hourly = bool(re.search(r"\bpor hora\b|\ba hora\b|/\s*h\b|\bhora\b", rest_norm))
    fixed = bool(re.search(r"\bfix[oa]\b|\bpor (?:trabalho|entrega)\b", rest_norm))
    cut = rest_norm
    pay_day = re.search(r"\bdia (\d{1,2})\b", cut)
    term = re.search(r"\b(\d{1,3}) dias\b", cut)
    for m in (pay_day, term):
        if m:
            cut = cut[:m.start()] + " " * (m.end() - m.start()) + cut[m.end():]
    cents = _cad_amount(cut, (words[first][1], words[last - 1][2]) if last > first else None, d["category"])
    if d["category"] == "salary":
        if cents:
            d["salary_amount"], d["salary_done"] = _money_str(cents), True
        if pay_day and 1 <= int(pay_day[1]) <= 31:
            d["pay_day"], d["pay_day_done"] = int(pay_day[1]), True
    elif d["category"] in ("freelance", "project"):
        if hourly != fixed:
            d["mode"] = "hourly" if hourly else "fixed"
            if cents:
                d["rate"] = _money_str(cents)
        if term and int(term[1]) <= TERM_MAX_DAYS:
            d["term"], d["term_done"] = int(term[1]), True
        elif re.search(r"\bno mesmo dia\b|\bno dia do trabalho\b", rest_norm):
            d["term"], d["term_done"] = 0, True
    if last > first:
        start, end = words[first][1], words[last - 1][2]
        raw = rest_text[start:end] if len(rest_text) == len(rest_norm) else rest_norm[start:end]
        raw = re.sub(r"\s+(?:de|do|da|e|com)$", "", raw.strip(), flags=re.I)
        if raw and _key(raw) not in _CAD_SKIP and not _guided_reserved(_key(raw)):
            return raw
    return None


# Palavra de lançamento ou de unidade: "cadastrar uma diária de 150", "cadastrar gorjeta 50", "cadastrar freela extra 120" falam
# de um valor, não de um nome novo (conversa-r2-02).
_CAD_LAUNCH_WORDS = frozenset("""diaria diarias extra extras gorjeta gorjetas comissao comissoes renda rendas entrada entradas festa festas
 bico bicos turno turnos plantao plantoes trabalho trabalhos freela freelas freelance evento eventos servico servicos job jobs dobra dobras
 pagamento pagamentos pix valor valores hora horas noite noites parcela parcelas adiantamento bonus premio""".split())


def _cad_new_name(name, msg):
    """O nome dito no atalho não é de nenhum cadastro, histórico ou salário guardado (o cadastro dele é o pedido). Para abrir o
    cadastro com um valor sem forma, o trecho também precisa parecer nome: não começa por palavra de lançamento ou de unidade
    ("Diaria", "Extra", "Festa") e, se for uma palavra só, vem com letra maiúscula no texto (conversa-r2-02). Na dúvida, não é
    cadastro: o Rei responde como a um lançamento."""
    words = _key(name).split()
    if not words or words[0] in _CAD_LAUNCH_WORDS or (len(words) == 1 and not str(name).strip()[:1].isupper()):
        return False
    entry = _entry_for(name, msg.index)
    return not (entry and (entry["has_rows"] or entry["workplace_id"] or entry.get("salary_saved"))) and not _salary_source(msg.state, name)


def _cad_work_date(msg):
    """A frase tem a data de um trabalho: "hoje", "ontem", "amanhã", dia da semana ou uma data logo depois do número ("200 31/01",
    "200 dia 5"). "até 31/01", "prazo 15/02" e "entrega em janeiro" são prazo, não trabalho (dados-r3-01)."""
    for token in msg.dates:
        if token["type"] in ("rel", "weekday"):
            return True
        if token["type"] in ("dm", "day") and re.search(r"\d\s*(?:reais|real|mil|k)?\s*(?:(?:em|no|dia|de)\s+)?$", msg.blank[:token["start"]]):
            return True
    return False


def _cadastro_start(msg, d=None):
    """"cadastrar empresa", "nova empresa", "novo cliente", "novo local", "quero cadastrar um cliente" (pedido 5). Com um
    lançamento em andamento, só o verbo "cadastrar" começa o cadastro ("empresa nova" responde a pergunta do nome)."""
    plain = msg.plain.strip(" .!?")
    m = _CAD_VERB.match(plain) or (None if d else _CAD_NEW.match(plain))
    if not m or _CAD_NOT.match(m["rest"]):
        return None
    rest_norm = m["rest"]
    text_plain = " ".join(msg.text.split()).strip(" .!?")
    rest_text = text_plain[len(text_plain) - len(rest_norm):] if len(text_plain) == len(plain) else rest_norm
    nd = _cadastro_new(msg.state)
    name = _cad_parse(nd, rest_norm, rest_text, plain, msg.state)
    if re.search(r"\d", rest_norm) and not re.search(r"\bpor hora\b|\ba hora\b|/\s*h\b|\bfix[oa]\b|\bsalarios?\b|\bdia \d|\b\d+ dias\b|\bpor (?:trabalho|entrega)\b", rest_norm) \
            and not (name and not _cad_work_date(msg) and _cad_new_name(name, msg)):
        # "cadastrar um freela de 200": valor sem forma nem salário, sem nome novo, é um lançamento, não um cadastro. Com um nome
        # novo ("cadastrar projeto Studio Exemplo 30 mil"), é o cadastro: a forma e o valor são perguntados (conversa-r1-02). Com
        # a data de um trabalho ("cadastrar freela Bar Novo 200 ontem"), a frase fala do trabalho: não abre o cadastro (dados-r2-01).
        # O prazo do cadastro ("até 31/01", "prazo 15/02", "entrega em janeiro") não é data de trabalho (dados-r3-01).
        return None
    lead = ""
    if d and d.get("intent") == "cadastro":
        lead = "Recomecei o cadastro."
    elif d:
        lead = "Deixei de lado o lançamento anterior, incompleto."
    if name and nd["category"]:
        problem = _cad_set_name(nd, name, msg.state)
        if isinstance(problem, str):
            lead = " ".join(part for part in (lead, problem) if part)
    elif name:
        nd["typed_name"] = _cad_display(name)[:100]  # o tipo vem antes da conferência do nome
    return _cadastro_ask(nd, msg, lead)
