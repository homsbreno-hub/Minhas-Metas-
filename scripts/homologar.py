"""Homologação antes do deploy: a versão candidata contra a versão publicada, sobre a MESMA cópia do banco. Só biblioteca padrão.

Uso (no console da hospedagem, antes do instalador, com o mesmo Python da aplicação web):
    python3.13 scripts/homologar.py --dados /home/Behoms/metas/data --publicada /home/Behoms/metas --candidata ~/deploy-3.6.0

No CI, sobre a base fictícia (tests/homologacao/base_dono.py):
    python3 scripts/homologar.py --dados <pasta> --publicada <código da publicada> --candidata . --dia 2026-12-24

``--candidata`` aceita a pasta do pacote extraído (com ``payload/`` e ``manifest.json``) ou uma pasta de código (com ``--versao``). ``--dados`` é a pasta de dados
(com ``metas.sqlite3`` e ``config.json``) ou o próprio arquivo ``.sqlite3``. O banco de origem só é lido (modo somente
leitura, pela API de backup do SQLite): tudo acontece numa cópia própria, numa pasta temporária (0700) que é apagada no
fim, inclusive em erro, Ctrl+C ou console fechado (os sinais ficam suspensos enquanto ela é apagada, e a saída só diz
"apagada" quando a pasta sumiu). Senha, chave da IA e fotos não são copiadas: a cópia usa um acesso fictício e a aplicação
sobe sem IA e sem rede (a chamada é feita direto ao WSGI, sem servidor). Os processos filhos recebem os dados por um arquivo
0600 (nada na linha de comando) e morrem junto com o verificador. Cópias deixadas por uma execução morta são apagadas na
execução seguinte, que avisa.

Ordem:
 1. espaço livre conferido; cópia do banco; leitura dos fatos (lançamentos, agenda, turnos abertos, metas, notas,
    mensagens, propostas, esquema, integridade);
 2. a versão publicada sobe pela ``wsgi.py`` dela sobre a cópia (como no Reload): /health, acesso sem sessão e /api/state;
 3. a candidata sobe sobre a MESMA cópia (como depois da troca dos arquivos): o mesmo;
 4. sondas, cada uma numa cópia descartável: turno pela agenda de cada trabalho, no dia dele (regra da #45); encerramento de
    cada turno aberto, sem data de pagamento, com o lançamento que a tela reaproveita e a resposta que ela daria a "É o mesmo
    trabalho?"; as gravações mais comuns (lançar, lançar e desfazer, receber inteiro e em parte, exportar); a meta mensal pela
    tela, com e sem escrita na pasta de backups; o formulário e o cartão do chat sobre um lançamento do mesmo cliente e dia
    (mesmo valor, menor, maior, trabalho feito sobre o programado); e cenários do trabalho ligado ao turno (encerrar, receber
    parte, comanda depois do encerramento, cancelar a comanda), com o Desfazer e o refazer de cada passo. As gravações
    rodam pela candidata, pela publicada numa cópia de ANTES da candidata (a referência) e pela publicada no banco depois da
    candidata (a reversão precisa continuar gravando igual);
 5. a publicada sobe de novo sobre a cópia (reversão): /api/state.
Relógio: as versões veem o mesmo instante (``--dia`` e ``--hora``; padrão: agora, em São Paulo).

Regras (cada uma aprovada ou reprovada):
 - abertura: integridade, chaves estrangeiras, /health, tempo de abertura (a candidata não pode ser muito mais lenta);
 - acesso: o dono entra pelo login com a senha (fictícia, gerada para a cópia) e a senha errada não entra; sem sessão,
   /api/state responde 401 sem dados, um envio responde 401 e os arquivos do painel não saem; o banco de acesso não perde
   tabela, coluna nem índice, só ganha os declarados (acesso.tabela_nova, acesso.indice_novo) e não perde sessão nem
   aparelho vigente entre as aberturas. Versão com e-mail (com access_users.py, #80): entra com {email, password}, e o
   usuário fictício (pessoa@exemplo.invalid) é criado no acesso da cópia antes da primeira abertura dela, depois das da
   publicada; só a senha não entra, e mensagem única, e-mail com maiúsculas e espaços, AUSÊNCIA de limite por e-mail
   (decisão do dono de 28/12/2026; volta na #79) e isenção do aparelho conhecido são conferidos numa cópia do acesso
   (declarado em acesso.entrada_com_email);
 - totais: recebido, programado, a receber, quanto falta, metas do mês e gerais (valores, situação, encerramento, início e
   prazo), "Esperando você" e o relatório do período (mês a mês e inteiro), iguais na publicada, na candidata e na reversão;
 - lancamentos: nenhum lançamento muda de valor, data prevista, forma, tipo, situação, recebimento, dia do trabalho ou
   detalhe do turno (horas, comissão, total), nem aparece ou some, em nenhuma abertura; nas tabelas financeiras, nenhum dado
   que existia muda (uma migração pode acrescentar colunas com valor padrão e tabelas que nascem vazias);
 - outros_dados: notas, mensagens, propostas, metas gravadas, vínculo turno-agenda, fotos e histórico como estavam (em meta,
   só as marcas de migração ``schema_*`` e ``auto_backup:*`` podem aparecer); nenhuma tabela, coluna, índice (com UNIQUE,
   também os automáticos), chave estrangeira, gatilho ou visão removido ou alterado; gatilho, visão ou índice numa tabela
   financeira novos só declarados;
 - agenda: cada trabalho com a mesma situação e o mesmo vínculo nas duas versões;
 - regra_45: trabalho de valor fixo não tem turno (o servidor recusa o turno pela agenda, mesmo com valor informado) e a
   tela recebe a forma de cada trabalho (``pay_mode``); trabalho por hora tem turno no dia dele (o servidor aceita). A forma
   esperada é decidida aqui, pelos dados: as condições gravadas do lançamento (``entry_terms``) ou, sem elas, a forma do
   cliente quando o lançamento nasceu;
 - turnos_abertos: cada turno aberto continua igual (com vínculo e comandas). A candidata o encerra: com lançamento a
   reaproveitar, nenhum lançamento novo, o reaproveitado vira "a receber" (ou continua recebido) sem mudar valor (no fixo),
   data prevista, forma ou tipo; sem lançamento, exatamente um novo; nenhum outro lançamento muda; o trabalho da agenda
   vira concluído com esse lançamento; valor, horas, comissão, fim do turno e dia do trabalho batem com o calculado da base; e
   o resultado é o mesmo da publicada;
 - gravacao: as gravações da candidata dão o esperado e o mesmo da publicada, e a publicada depois da candidata grava igual
   ao que gravava antes dela. Meta mensal: backup novo e íntegro antes; sem escrita nos backups, recusada e sem mudar.
   Formulário e cartão do chat (#58, declarado): pergunta "É o mesmo trabalho?" e cada valor conferido contra o esperado.
   Trabalho ligado ao turno (#58, declarado): a soma do trabalho é o total do turno calculado aqui; Desfazer volta ao de antes.

Mudanças aprovadas: uma diferença de propósito só passa declarada em ``deploy/versao-x/mudancas_aprovadas.json``
(``--mudancas-aprovadas``), com o tipo que o verificador sabe conferir, a regra, a decisão do dono (issue) e o que muda. Cada
uma aparece na saída, com quantas vezes ocorreu. Ver docs/homologacao.md.

A saída mostra só regras e contagens: nunca valores, nomes de clientes, textos de lançamentos ou mensagens de erro da
aplicação. Saída 0 = aprovado; 1 = reprovado (inclusive quando uma versão não sobe).
"""
import argparse
import hashlib
import json
import os
import re
import secrets
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
import unicodedata
from contextlib import closing
from decimal import ROUND_HALF_UP, Decimal
from datetime import date, datetime, timedelta
from pathlib import Path

try:
    from zoneinfo import ZoneInfo
    TZ = ZoneInfo('America/Sao_Paulo')
except Exception:  # pragma: no cover - Python sem base de fusos: o padrão do --dia fica no horário local
    TZ = None

ORIGIN = 'https://homologacao.invalid'
SESSION_COOKIE = '__Host-metas-session'
FINANCIAL_TABLES = ('ledger', 'entry_versions', 'job_dates', 'payment_checks', 'shifts', 'tickets', 'shift_settlements',
                    'ticket_cancellations', 'workplaces', 'entry_terms')
# Dados fora das tabelas financeiras que uma abertura não pode mudar. A primeira abertura pela publicada pode reconciliar a
# agenda (e registrar isso no histórico), como acontece no ar; as outras não mudam nada.
OTHER_TABLES = ('meta', 'entry_notes', 'messages', 'proposals', 'proposal_versions', 'shift_agenda', 'photos', 'action_events')
LEDGER_FIELDS = ('valor', 'prevista', 'forma', 'tipo', 'situacao', 'recebido_em', 'trabalho')
FIELD_NAMES = {'valor': 'valor', 'prevista': 'data prevista', 'forma': 'forma', 'tipo': 'tipo', 'situacao': 'situação',
               'recebido_em': 'data de recebimento', 'trabalho': 'dia do trabalho', 'turno': 'turno'}
TIME_LIMIT = 300            # segundos para uma versão subir e responder; travada, reprova
PROBE_TIME = 20             # segundos a mais por sonda
SLOW_FACTOR, SLOW_MARGIN = 3, 5.0   # candidata reprovada quando leva mais que 3x a publicada + 5 s para abrir
FICTITIOUS_AGREED = '150.00'        # valor fictício para a sonda do trabalho fixo sem valor: a recusa tem de ser pela forma
PREFIX = 'homologar-'
# Arquivos do painel: um visitante sem sessão não pode recebê-los.
PANEL_FILES = ['/app.js', '/tokens.css', '/style.css', '/presentation.js', '/central.js', '/work.js', '/monthly.js', '/general.js',
               '/cloud.js', '/cloud.css', '/experience.js', '/assistant.js', '/display-mode.js']
# Chaves novas que uma migração pode gravar em meta: a marca do esquema e o registro do backup automático feito antes dela.
NEW_META_ALLOWED = ('schema_', 'auto_backup:')
_last = {'pasta': None, 'apagada': None}
# Mudanças de propósito que o verificador sabe conferir, cada uma presa a uma regra. Só passam declaradas, uma a uma, num
# deploy/versao-x/mudancas_aprovadas.json com a decisão do dono (issue). Ver docs/homologacao.md.
CHANGE_KINDS = {
    'relatorio.trabalho_valores_sem_dia': ('totais', 'no relatório por dia do trabalho, onde entram os valores sem dia exato'),
    'relatorio.valores_sem_dia_pelo_mes': ('totais', 'relatório: valor sem dia exato entra pelo mês dele (conferido contra a conta feita à mão, chave a chave)'),
    'encerramento.pergunta_mesmo_trabalho': ('turnos_abertos', 'ao encerrar o turno, a pergunta "É o mesmo trabalho?" (com prova e candidatos)'),
    'encerramento.programado_vira_a_receber': ('turnos_abertos', 'o programado reaproveitado no encerramento passa a "a receber"'),
    'encerramento.diferenca_a_receber': ('turnos_abertos', 'pago durante o turno por hora e menor que ele: a diferença entra a receber'),
    'encerramento.publicada_sem_referencia': ('turnos_abertos', 'a publicada encerra este caso errado (recusa ou conta duas vezes): sem comparação com ela'),
    'turno.conta_unica': ('gravacao', 'trabalho ligado ao turno (base, restante, diferença e comandas): conferido pela conta da base, sem a publicada'),
    'formulario.pergunta_mesmo_trabalho': ('gravacao', 'no formulário, depois do turno: a pergunta "É o mesmo trabalho?" passa a ser EXIGIDA'),
    'esquema.gatilho': ('outros_dados', 'gatilho novo no banco (nome em "objeto")'),
    'esquema.visao': ('outros_dados', 'visão nova no banco (nome em "objeto")'),
    'esquema.indice_financeiro': ('outros_dados', 'índice novo numa tabela financeira (nome em "objeto")'),
    'esquema.tabela_nova': ('outros_dados', 'tabela nova criada pela migração, VAZIA (nome em "objeto"); declarada, tem de existir'),
    'esquema.coluna_nova': ('outros_dados', 'coluna nova numa tabela que já existia ("tabela.coluna" em "objeto")'),
    'esquema.marca': ('outros_dados', 'marca da migração em meta ("chave=valor" em "objeto"); declarada, tem de existir com esse valor'),
    'esquema.backup': ('outros_dados', 'backup automático antes da migração (prefixo do arquivo em "objeto"); declarado, um só, íntegro e de antes'),
    'relatorio.ganhos_por_trabalho': ('totais', 'Meus trabalhos e ganhos conta por TRABALHO: tempo uma vez, dinheiro somando as linhas ativas, média = dinheiro ÷ tempo (conferido consulta a consulta)'),
    'tela.registros_sem_totais_por_empresa': ('totais', 'Registros deixa de mostrar os totais por empresa, que passam para Meus trabalhos e ganhos (por cliente)'),
    'acordo.previsao_combinada': ('gravacao', 'acordo do cliente: gravar o prazo não mexe em lançamento, e a data prevista combinada informada nunca é trocada pela do acordo'),
    'relatorio.horas_medida_mais_recente': ('gravacao', 'horas com "Sim" sem diferença: o tempo do trabalho no relatório passa a ser a medida mais recente (decisão 13)'),
    'conta.horas_abaixo_da_base': ('gravacao', 'horas com "Sim" na conta do trabalho: base corrigida para baixo dá max(horas, base); base cancelada, max(horas, base) − base (decisões 13 e 9)'),
    'texto.restante_sem_encadear': ('gravacao', 'restante de um restante fica com o nome dele, sem "Restante de Restante" (#63)'),
    'acesso.tabela_nova': ('acesso', 'tabela nova em data/access.sqlite3 (nome em "objeto"), criada antes da troca pelo script do dono (na cópia, pelo usuário fictício)'),
    'acesso.indice_novo': ('acesso', 'índice novo em data/access.sqlite3 (nome em "objeto")'),
    'meta.mensal_projetos_desde': ('totais', 'meta do mês com projetos a partir do mês avaliado 2027-01 (#91): só monthly_* do topo e dos ciclos de 2027-01 em diante mudam, iguais à recontagem feita aqui; o navegador (recálculo e Análises, em Node) acompanha o servidor'),
    'acesso.entrada_com_email': ('acesso', 'entrada com e-mail e senha (#80): só a senha é recusada; mensagem única, e-mail com maiúsculas e espaços, sem limite por e-mail (volta na #79) e isenção do aparelho conhecido conferidos'),
}
# Usuário fictício que o verificador cria no acesso da cópia para as versões que entram com e-mail (com access_users.py).
FICTITIOUS_EMAIL = 'pessoa@exemplo.invalid'
FICTITIOUS_NAME = 'Pessoa fictícia'
CHANGE_FIELDS = ('id', 'tipo', 'regra', 'decisao', 'o_que_muda')


class Approved:
    """Mudanças aprovadas declaradas para esta candidata. Só uma diferença que bate com uma entrada passa; cada entrada aparece
    na saída, com quantas vezes ocorreu nesta base."""

    def __init__(self, entries=()):
        self.entries, self.count = list(entries), {}

    def allows(self, kind, obj=None, novas=False):
        """``novas``: só as entradas que a candidata traz (sem "herdada"). Um objeto herdado já foi criado pela publicada, na
        abertura dela; na troca para a candidata ou na reversão, ele não pode aparecer como novo."""
        for entry in self.entries:
            if entry['tipo'] == kind and (obj is None or entry.get('objeto') == obj) and not (novas and entry.get('herdada')):
                self.count[entry['id']] = self.count.get(entry['id'], 0) + 1
                return True
        return False

    def has(self, kind):
        return any(entry['tipo'] == kind for entry in self.entries)

    def inherited(self, kind):
        """A entrada deste tipo é comportamento da publicada ("herdada"): a regra exata confere o estado novo nos dois lados."""
        return any(entry['tipo'] == kind and entry.get('herdada') for entry in self.entries)

    def lines(self):
        return [(f'[COMPORTAMENTO DA PUBLICADA {entry["herdada"]}, conferido pela regra exata {entry["decisao"]}] ' if entry.get('herdada') else
                 f'[MUDANÇA APROVADA {entry["decisao"]}] ') + f'{entry["id"]} ({entry["regra"]}): {entry["o_que_muda"]} '
                f'Ocorreu {self.count.get(entry["id"], 0)} vez(es) nesta base.' for entry in self.entries]

    def objects(self, kind, herdadas=None):
        """Objetos declarados deste tipo; ``herdadas`` True ou False separa os da publicada dos que a candidata traz."""
        return [entry.get('objeto') for entry in self.entries
                if entry['tipo'] == kind and (herdadas is None or bool(entry.get('herdada')) == herdadas)]


def _no_repeated_keys(pairs):
    keys = [key for key, _ in pairs]
    repeated = sorted({key for key in keys if keys.count(key) > 1})
    if repeated:
        raise ValueError('chave repetida: ' + ', '.join(repeated))
    return dict(pairs)


def candidate_version(candidate, versao=None):
    """Versão da candidata: a do manifest.json do pacote extraído ou, para uma pasta de código, a informada (--versao)."""
    manifest = Path(candidate).expanduser().resolve() / 'manifest.json'
    if manifest.is_file():
        try:
            found = json.loads(manifest.read_text()).get('versao')
        except (OSError, ValueError, AttributeError):
            raise HomologacaoError('--candidata: o manifest.json do pacote não pôde ser lido.') from None
        if not isinstance(found, str) or not found:
            raise HomologacaoError('--candidata: o manifest.json do pacote não tem a versão.')
        if versao and versao != found:
            raise HomologacaoError(f'--versao {versao} diferente da versão do pacote ({found}).')
        return found
    return versao


def load_changes(paths, versao=None):
    """Lê e confere os arquivos de mudanças aprovadas. Arquivo malformado, de outra versão, entrada incompleta, de tipo
    desconhecido, com a regra errada para o tipo, sem a issue da decisão ou repetida interrompe a homologação (nada é aceito por
    engano). ``versao``: a da candidata; com arquivos e sem versão conhecida, também interrompe."""
    entries, versions = [], set()
    for path in paths or ():
        path = Path(path).expanduser().resolve()
        try:
            data = json.loads(path.read_text(), object_pairs_hook=_no_repeated_keys)
        except OSError:
            raise HomologacaoError(f'--mudancas-aprovadas: não consegui ler {path}.') from None
        except ValueError as error:
            raise HomologacaoError(f'{path.name}: não é um JSON válido ({str(error)[:80]}).') from None
        if not isinstance(data, dict) or not isinstance(data.get('mudancas'), list):
            raise HomologacaoError(f'{path.name}: esperado um objeto com a lista "mudancas".')
        if not isinstance(data.get('versao'), str) or not re.fullmatch(r'\d+\.\d+\.\d+', data['versao']):
            raise HomologacaoError(f'{path.name}: sem a versão ("versao": "x.y.z") a que as mudanças se aplicam.')
        versions.add(data['versao'])
        for entry in data['mudancas']:
            if not isinstance(entry, dict) or any(not isinstance(entry.get(f), str) or not entry.get(f).strip() for f in CHANGE_FIELDS):
                raise HomologacaoError(f'{path.name}: cada mudança precisa de {", ".join(CHANGE_FIELDS)}.')
            if entry['tipo'] not in CHANGE_KINDS or CHANGE_KINDS[entry['tipo']][0] != entry['regra']:
                raise HomologacaoError(f'{path.name}: mudança {entry["id"]} com tipo desconhecido ou regra errada para o tipo.')
            if entry['tipo'].startswith(('esquema.', 'acesso.tabela', 'acesso.indice')) and not entry.get('objeto'):
                raise HomologacaoError(f'{path.name}: mudança {entry["id"]} de esquema precisa do nome do objeto.')
            if 'herdada' in entry and (not isinstance(entry['herdada'], str) or not re.fullmatch(r'\d+\.\d+\.\d+', entry['herdada'])):
                raise HomologacaoError(f'{path.name}: mudança {entry["id"]} com "herdada" sem a versão publicada (x.y.z).')
            if not re.search(r'(?<![\w#])#[1-9]\d*\b', entry['decisao']):
                raise HomologacaoError(f'{path.name}: mudança {entry["id"]} sem a issue da decisão do dono (#número).')
            if any(e['id'] == entry['id'] for e in entries):
                raise HomologacaoError(f'{path.name}: mudança {entry["id"]} repetida.')
            if any(e['tipo'] == entry['tipo'] and e.get('objeto') == entry.get('objeto') for e in entries):
                raise HomologacaoError(f'{path.name}: mudança {entry["id"]} repete o tipo (e o objeto) de outra entrada.')
            entries.append(dict(entry, versao=data['versao']))
    if len(versions) > 1:
        raise HomologacaoError('--mudancas-aprovadas: arquivos de versões diferentes (' + ', '.join(sorted(versions)) + ').')
    if versions:
        if not versao:
            raise HomologacaoError('Informe a versão da candidata (--versao), ou use o pacote extraído, para conferir o arquivo de mudanças.')
        if versions != {versao}:
            raise HomologacaoError(f'--mudancas-aprovadas: o arquivo é da versão {next(iter(versions))}, e a candidata é a {versao}.')
    return Approved(entries)


# Pela linha de comando, depois de apagar a cópia os sinais continuam ignorados até o fim (só falta a última linha da saída).
_IGNORE_AFTER_CLEANUP = False


class HomologacaoError(RuntimeError):
    """Parada antes da comparação (pasta errada, espaço em disco). A mensagem não traz dados do banco."""


class Interrompida(BaseException):
    """Sinal recebido (Ctrl+C, console fechado, SIGTERM)."""


# --------------------------------------------------------------------------------------------------------------------
# Processo filho: sobe uma versão sobre a cópia, sempre isolado (módulos de mesmo nome nas duas versões).
# Lê os argumentos de um arquivo 0600 e grava o resultado em outro; nada vai para o console nem para a linha de comando.
# --------------------------------------------------------------------------------------------------------------------
CHILD = r'''
import datetime as _dt, errno, hashlib, io, json, os, secrets, shutil, sqlite3, sys, threading, time
from pathlib import Path
from zoneinfo import ZoneInfo
args = json.loads(Path(sys.argv[1]).read_text())
tree = Path(args["arvore"]).resolve()
result = {"ok": False}
TZ = ZoneInfo("America/Sao_Paulo")
PAI = int(args["pai"])  # o pid do verificador vem no arquivo de argumentos: lido aqui, o pai já podia ter morrido


def vivo(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


def vigia():
    """Morre junto com o verificador: sem ele, ninguém apagaria a cópia."""
    while True:
        if os.getppid() != PAI or not vivo(PAI):
            os._exit(3)
        time.sleep(0.2)


threading.Thread(target=vigia, daemon=True).start()


class Relogio(_dt.datetime):
    """Relógio da aplicação nesta homologação: o mesmo instante para as duas versões."""
    agora = None

    @classmethod
    def now(cls, tz=None):
        moment = cls.agora
        return moment.astimezone(tz) if tz is not None else moment.replace(tzinfo=None)

    @classmethod
    def today(cls):
        return cls.now()

    @classmethod
    def utcnow(cls):
        return cls.agora.astimezone(_dt.timezone.utc).replace(tzinfo=None)


def fixar(texto):
    Relogio.agora = _dt.datetime.fromisoformat(texto).replace(tzinfo=TZ)


def proprio(modulo):
    arquivo = getattr(modulo, "__file__", None)
    try:
        return bool(arquivo) and Path(arquivo).resolve().parent == tree
    except Exception:
        return False


def relogio_nos_modulos():
    for modulo in list(sys.modules.values()):
        if proprio(modulo) and getattr(modulo, "datetime", None) is _dt.datetime:
            modulo.datetime = Relogio


def carregar(*nomes):
    import importlib
    for nome in nomes:
        importlib.import_module(nome)
        relogio_nos_modulos()


def pedir(app, metodo, caminho, corpo=None, token=None):
    dados = json.dumps(corpo).encode() if corpo is not None else b""
    environ = {"REQUEST_METHOD": metodo, "PATH_INFO": caminho, "QUERY_STRING": "", "HTTP_HOST": app.host,
               "wsgi.url_scheme": "https", "wsgi.input": io.BytesIO(dados), "REMOTE_ADDR": "127.0.0.1"}
    if corpo is not None:
        environ.update(CONTENT_TYPE="application/json", CONTENT_LENGTH=str(len(dados)), HTTP_ORIGIN=app.origin, HTTP_X_META_REQUEST="1")
    if token:
        environ["HTTP_COOKIE"] = args["cookie"] + "=" + token
    resposta = {}
    corpo_resposta = b"".join(app(environ, lambda status, headers: resposta.update(status=status, headers=headers)))
    pedir.cabecalhos = resposta.get("headers") or []
    return int(resposta.get("status", "0").split()[0]), corpo_resposta


def entrar(app, senha, email=True):
    """Login do dono como a tela faz, com a senha fictícia desta cópia (gerada na hora; a senha real não é usada nem copiada).
    Versão com e-mail (``args["email"]``, #80): {email, password}; sem ele, {password}. ``email=False`` manda só a senha.
    Devolve (status, token ou None)."""
    corpo = {"email": args["email"], "password": senha} if email and args.get("email") else {"password": senha}
    try:
        status, _ = pedir(app, "POST", "/entrar", corpo)
    except Exception:
        return 500, None
    for nome, valor in pedir.cabecalhos:
        if nome.lower() == "set-cookie" and valor.startswith(args["cookie"] + "="):
            token = valor.split(";", 1)[0].split("=", 1)[1]
            return status, token or None
    return status, None


def sessao(app):
    """Sessão do dono pelo login com a senha fictícia da cópia."""
    status, token = entrar(app, args["senha"])
    if status != 200 or not token:
        raise SystemExit("o login do dono falhou: " + str(status))
    return token


def relatorio_esperado(state, de, ate, base, sem_dia):
    """O relatório pela regra do dono (#59, decidida para a 3.6.0), contado aqui, lançamento a lançamento, do mesmo estado que a
    tela mostra: um valor sem a data do critério entra no período pelo mês dele (pela data do trabalho, o do recebimento ou, se
    ainda não entrou, o da previsão; pela data de recebimento, o do recebimento); com a opção desmarcada, fica fora; sem mês
    nenhum, fica fora de todo período e é avisado à parte (no_month). Os totais, a lista dos sem dia, a dos sem mês e a lista
    por cliente (também pelo recebimento) saem com os mesmos campos da tela, inclusive active_count."""
    def mes(texto):
        texto = str(texto or "")[:7]
        return texto if len(texto) == 7 and texto[4] == "-" and texto[:4].isdigit() and "01" <= texto[5:] <= "12" else None

    def cobre(m, inicio, fim):
        ano, numero = int(m[:4]), int(m[5:])
        ultimo = (_dt.date(ano + (numero == 12), numero % 12 + 1, 1) - _dt.timedelta(days=1)).isoformat()
        return not (fim < m + "-01" or inicio > ultimo)

    escolhidos, sem_data, sem_mes = [], [], []
    for linha in state.get("ledger", []):
        recebido = linha["status"] == "received" or (linha["status"] == "cancelled" and bool(linha.get("received_on")))
        if base == "work":
            quando = linha.get("work_on")
        else:
            quando = linha.get("received_on") if recebido and linha.get("received_date_exact") else (linha.get("due_on") if not recebido else None)
        item = dict(linha, _quando=quando)
        if quando is None:
            conhecido = mes(linha.get("received_on") if recebido else (linha.get("due_on") if base == "work" else None))
            if not conhecido:
                sem_mes.append(item)
                continue
            if not cobre(conhecido, de, ate):
                continue
            sem_data.append(item)
            if sem_dia:
                escolhidos.append(item)
        elif de <= quando <= ate:
            escolhidos.append(item)

    def totais(linhas):
        saida = {s + "_cents": sum(l["amount_cents"] for l in linhas if l["status"] == s) for s in ("received", "pending", "scheduled")}
        saida.update(mapped_cents=sum(l["amount_cents"] for l in linhas if l["status"] != "cancelled"), count=len(linhas),
                     active_count=sum(1 for l in linhas if l["status"] != "cancelled"),
                     undated_cents=sum(l["amount_cents"] for l in linhas if l["_quando"] is None and l["status"] != "cancelled"))
        return saida

    nome = "relatorio[" + de + ".." + ate + "|" + base + "|" + ("com" if sem_dia else "sem") + " sem dia]"
    saida = {}
    for grupo, linhas in (("totals", escolhidos), ("undated", sem_data), ("no_month", sem_mes)):
        for chave, valor in totais(linhas).items():
            saida[nome + "." + grupo + "." + chave] = valor
    fontes = sorted({l["source"] for l in escolhidos})
    saida[nome + ".clientes"] = json.dumps([totais([l for l in escolhidos if l["source"] == f]) for f in fontes], sort_keys=True)
    return saida


def relatorios(app, token, state):
    """Relatório do período (Meus trabalhos e ganhos), mês a mês e no período inteiro, por recebimento e por trabalho, com e
    sem os valores sem dia exato. Só totais; a lista por cliente vai na ordem dos nomes, sem os nomes."""
    inicio, fim = state.get("goal_start"), state.get("deadline")
    if not inicio or not fim:
        return {}
    periodos = [(inicio, fim)]
    mes = _dt.date.fromisoformat(inicio).replace(day=1)
    while mes.isoformat() <= fim:
        proximo = (mes + _dt.timedelta(days=32)).replace(day=1)
        periodos.append((mes.isoformat(), (proximo - _dt.timedelta(days=1)).isoformat()))
        mes = proximo
    saida, esperado = {}, {}
    # Por recebimento e por dia do trabalho, com e sem os valores sem dia exato. Uma mudança de propósito numa dessas visões
    # (por exemplo, a da #29 na visão por dia do trabalho) só passa declarada em mudancas_aprovadas.json.
    for de, ate in periodos:
        for base, sem_dia, grupos in (("payment", True, ("totals", "undated", "no_month")), ("payment", False, ("totals", "undated", "no_month")),
                                      ("work", True, ("totals", "undated", "no_month")), ("work", False, ("totals", "undated", "no_month"))):
            nome = "relatorio[" + de + ".." + ate + "|" + base + "|" + ("com" if sem_dia else "sem") + " sem dia]"
            status, corpo = pedir(app, "POST", "/api/report", {"from": de, "to": ate, "basis": base, "include_undated": sem_dia}, token)
            if status != 200:
                saida[nome] = "status " + str(status)
                continue
            dados = json.loads(corpo)
            for grupo in grupos:
                for chave, valor in (dados.get(grupo) or {}).items():
                    saida[nome + "." + grupo + "." + chave] = valor
            empresas = sorted(dados.get("companies") or [], key=lambda c: str(c.get("source")))
            saida[nome + ".clientes"] = json.dumps([{k: v for k, v in c.items() if k != "source"} for c in empresas], sort_keys=True)
            esperado.update(relatorio_esperado(state, de, ate, base, sem_dia))
    relatorios.esperado = esperado
    return saida


def conferir_ganhos(app, token, state):
    """Meus trabalhos e ganhos (#29, 3.7.0), conferido aqui consulta a consulta pela regra do responsável técnico (26/12): o
    relatório conta por TRABALHO (o job do retrato). Tempo uma vez por trabalho (todas as linhas com o mesmo tempo; com turno
    encerrado ligado, o tempo do turno); dinheiro = soma das linhas ativas; média por hora = dinheiro ÷ tempo (meio para cima);
    os totais batem com o relatório do período (#59) contado à mão. Só contagens saem daqui."""
    from decimal import Decimal, ROUND_HALF_UP
    status, corpo = pedir(app, "POST", "/api/earnings", {"period": "all"}, token)
    if status == 404:
        return {"existe": False}
    linhas = {r["id"]: r for r in state.get("ledger", [])}
    trabalho_de = lambda ident: (linhas.get(ident) or {}).get("job") or ident
    turnos = {}
    for r in state.get("ledger", []):
        d = r.get("shift_detail") or {}
        if d.get("ended_at") and (d.get("minutes") or 0) > 0:
            turnos.setdefault(trabalho_de(r["id"]), set()).add(d["minutes"])
    erros = {k: 0 for k in ("status", "trabalho", "tempo_por_linha", "tempo_do_turno", "dinheiro", "contagem", "tempo_total", "media", "relatorio", "planilha")}
    grupos_chaves = {"dinheiro": ("received_cents", "pending_cents", "scheduled_cents", "to_receive_cents", "total_cents", "cancelled_cents"),
                     "contagem": ("count", "cancelled_count", "timed_count", "untimed_count"), "tempo_total": ("minutes", "received_minutes"),
                     "media": ("received_timed_cents", "hourly_cents", "projected_timed_cents", "projected_hourly_cents")}

    def taxa(c, m):
        return None if not m or m <= 0 else int((Decimal(c) * 60 / Decimal(m)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))

    def conta(rows):
        ativos = [r for r in rows if r["status"] != "cancelled"]
        soma = lambda itens: sum(r["amount_cents"] for r in itens)
        por = lambda s: soma([r for r in ativos if r["status"] == s])
        trabalhos = {}
        for r in ativos:
            trabalhos.setdefault(trabalho_de(r["id"]), []).append(r)
        de_trabalho = [t for t in trabalhos.values() if any(r["income_category"] != "salary" for r in t)]
        com_tempo = [t for t in de_trabalho if t[0].get("duration_minutes")]
        recebidos = [t for t in com_tempo if any(r["status"] == "received" for r in t)]
        minutos = sum(t[0]["duration_minutes"] for t in com_tempo)
        min_rec = sum(t[0]["duration_minutes"] for t in recebidos)
        din_rec = sum(r["amount_cents"] for t in recebidos for r in t if r["status"] == "received")
        din = sum(r["amount_cents"] for t in com_tempo for r in t)
        return {"count": len(trabalhos), "received_cents": por("received"), "pending_cents": por("pending"), "scheduled_cents": por("scheduled"),
                "to_receive_cents": por("pending") + por("scheduled"), "total_cents": soma(ativos),
                "cancelled_count": sum(1 for r in rows if r["status"] == "cancelled"), "cancelled_cents": soma([r for r in rows if r["status"] == "cancelled"]),
                "timed_count": len(com_tempo), "untimed_count": len(de_trabalho) - len(com_tempo), "minutes": minutos, "received_minutes": min_rec,
                "received_timed_cents": din_rec, "hourly_cents": taxa(din_rec, min_rec), "projected_timed_cents": din, "projected_hourly_cents": taxa(din, minutos)}

    def confere(obtido, esperado):
        for tipo, chaves in grupos_chaves.items():
            if any(obtido.get(k) != esperado[k] for k in chaves):
                erros[tipo] += 1

    consultas = []
    inicio, fim = state.get("goal_start"), state.get("deadline")
    for base in ("payment", "work"):
        consultas.append(({"period": "all", "basis": base}, None))
    if inicio and fim:
        periodos = [(inicio, fim)]
        mes = _dt.date.fromisoformat(inicio).replace(day=1)
        while mes.isoformat() <= fim:
            proximo = (mes + _dt.timedelta(days=32)).replace(day=1)
            periodos.append((mes.isoformat(), (proximo - _dt.timedelta(days=1)).isoformat()))
            mes = proximo
        for de, ate in periodos:
            for base in ("payment", "work"):
                for sem_dia in (True, False):
                    consultas.append(({"period": "range", "from": de, "to": ate, "basis": base, "include_undated": sem_dia}, (de, ate, base, sem_dia)))
    vistos, varias, com_tempo, com_turno = set(), set(), set(), set()
    planilhas = 0
    for filtros, periodo in consultas:
        status, corpo = pedir(app, "POST", "/api/earnings", filtros, token)
        if status != 200:
            erros["status"] += 1
            continue
        r = json.loads(corpo)
        rows = r.get("rows") or []
        if any((row.get("job") or row["id"]) != trabalho_de(row["id"]) for row in rows):
            erros["trabalho"] += 1
        por_trabalho = {}
        for row in rows:
            por_trabalho.setdefault(trabalho_de(row["id"]), []).append(row)
        for job, itens in por_trabalho.items():
            tempos = {row.get("duration_minutes") for row in itens}
            vistos.add(job)
            if sum(1 for row in itens if row["status"] != "cancelled") > 1:
                varias.add(job)
            if len(tempos) > 1:
                erros["tempo_por_linha"] += 1
            if itens[0].get("duration_minutes"):
                com_tempo.add(job)
            if job in turnos:
                com_turno.add(job)
                if itens[0].get("duration_minutes") not in turnos[job]:
                    erros["tempo_do_turno"] += 1
        confere(r.get("totals") or {}, conta(rows))
        if filtros.get("period") == "all" or periodo == (inicio, fim, "payment", True):
            planilhas += 1
            erros["planilha"] += not conferir_planilha(app, token, filtros, (r.get("totals") or {}).get("minutes") or 0)
        for chave, campo in (("by_client", "source"), ("by_service", "service")):
            grupos = r.get(chave) or []
            nomes = {row.get(campo) for row in rows}
            if len(grupos) != len(nomes):
                erros["contagem"] += 1
            for g in grupos:
                nome = None if g.get("unclassified") else g.get("name")
                confere(g, conta([row for row in rows if row.get(campo) == nome]))
        esperado = conta([dict(l, duration_minutes=None) for l in state.get("ledger", [])]) if periodo is None else None
        if periodo is None:
            ok = all((r.get("totals") or {}).get(k) == esperado[k] for k in ("received_cents", "pending_cents", "scheduled_cents"))
        else:
            de, ate, base, sem_dia = periodo
            mao = relatorio_esperado(state, de, ate, base, sem_dia)
            nome = "relatorio[" + de + ".." + ate + "|" + base + "|" + ("com" if sem_dia else "sem") + " sem dia]"
            ok = all((r.get("totals") or {}).get(k) == mao[nome + ".totals." + k] for k in ("received_cents", "pending_cents", "scheduled_cents"))
        erros["relatorio"] += not ok
    return {"existe": True, "consultas": len(consultas), "erros": erros, "planilhas": planilhas, "trabalhos": len(vistos), "varias_linhas": len(varias),
            "com_tempo": len(com_tempo), "com_turno": len(com_turno), "varias_com_tempo": len(varias & com_tempo)}


def ler_planilha(dados):
    """Abas de um .xlsx: {nome: [linhas]}, cada linha uma lista de células (texto ou número). Só para conferir contas; nada sai daqui."""
    import zipfile, xml.etree.ElementTree as ET
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    rel = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
    with zipfile.ZipFile(io.BytesIO(dados)) as z:
        livro = ET.fromstring(z.read("xl/workbook.xml"))
        alvos = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
        abas = {}
        for aba in livro.find("m:sheets", ns):
            alvo = alvos[aba.get(rel)].lstrip("/")
            caminho = alvo if alvo.startswith("xl/") else "xl/" + alvo
            linhas = []
            for linha in ET.fromstring(z.read(caminho)).iter("{%s}row" % ns["m"]):
                celulas = {}
                for c in linha.findall("m:c", ns):
                    ref = "".join(ch for ch in c.get("r") if ch.isalpha())
                    coluna = 0
                    for ch in ref:
                        coluna = coluna * 26 + ord(ch) - 64
                    if c.get("t") == "inlineStr":
                        celulas[coluna - 1] = "".join(x.text or "" for x in c.iter("{%s}t" % ns["m"]))
                    elif c.find("m:v", ns) is not None:
                        celulas[coluna - 1] = float(c.find("m:v", ns).text)
                linhas.append([celulas.get(i) for i in range(max(celulas) + 1)] if celulas else [])
            abas[aba.get("name")] = linhas
    return abas


def conferir_planilha(app, token, filtros, total_minutos):
    """Planilha da área nova (#29): o tempo do Resumo ("Horas informadas") e a soma da coluna de duração da aba Lançamentos são o
    tempo do relatório (uma vez por trabalho). Devolve True quando bate."""
    status, corpo = pedir(app, "POST", "/api/earnings/xlsx", filtros, token)
    if status != 200:
        return False
    try:
        abas = ler_planilha(corpo)
        resumo = next(l for l in abas["Resumo"] if l and l[0] == "Horas informadas")
        cabecalho = abas["Lançamentos"][0]
        coluna = next(i for i, c in enumerate(cabecalho) if isinstance(c, str) and c.startswith("Duração"))
        soma = sum(l[coluna] for l in abas["Lançamentos"][1:] if len(l) > coluna and isinstance(l[coluna], float))
    except (KeyError, StopIteration, ValueError, IndexError):
        return False
    resumo_min = resumo[1] * 60 if len(resumo) > 1 and isinstance(resumo[1], float) else 0
    return abs(resumo_min - total_minutos) < 0.5 and abs(soma * 60 - total_minutos) < 0.5


def tela_registros(app, token):
    """Página do painel servida à sessão do dono: Registros com ou sem os totais por empresa, e a área nova com a lista por cliente."""
    status, pagina = pedir(app, "GET", "/", token=token)
    texto = pagina.decode("utf-8", "replace") if status == 200 else ""
    return {"status": status, "registros_totais": any('id="' + i + '"' in texto for i in ("report-received", "report-pending", "report-total", "company-results")),
            "ganhos_por_cliente": 'id="earnings-by-client"' in texto}


def escalar(valor):
    return valor if valor is None or isinstance(valor, (int, float, str, bool)) else json.dumps(valor, sort_keys=True, default=str)


def resumo(state):
    """Só o que as regras comparam. Fica entre os processos da homologação; nunca vai para o console."""
    totais = {}
    for chave, valor in state.items():
        if chave.endswith("_cents") and (valor is None or isinstance(valor, int)):
            totais[chave] = valor
    for chave in ("goal_start", "deadline", "goal_id", "month", "goal_start_estimated", "general_can_create", "general_next_start"):
        if chave in state:
            totais[chave] = escalar(state[chave])
    for mes, valor in (state.get("monthly_goals") or {}).items():
        totais["monthly_goals." + str(mes)] = valor
    # Metas do mês e gerais: valores, situação, encerramento, início e prazo de cada uma.
    for nome in ("monthly_cycles", "general_goals", "general_cycles", "monthly_available_months"):
        lista = state.get(nome)
        if isinstance(lista, list):
            totais[nome + ".quantidade"] = len(lista)
            for i, item in enumerate(lista):
                if isinstance(item, dict):
                    for chave, valor in item.items():
                        totais[nome + "[" + str(i) + "]." + chave] = escalar(valor)
                else:
                    totais[nome + "[" + str(i) + "]"] = escalar(item)
    lancamentos = {}
    for row in state.get("ledger", []):
        lancamentos[row["id"]] = {"valor": row.get("amount_cents"), "prevista": row.get("due_on"), "situacao": row.get("status"),
                                  "tipo": row.get("income_category"), "recebido_em": row.get("received_on"),
                                  "trabalho": row.get("work_on"), "exata": row.get("received_date_exact"),
                                  "detalhe": escalar({k: (row.get("shift_detail") or {}).get(k) for k in
                                                      ("minutes", "hourly_cents", "commission_cents", "total_cents", "sales_cents")}
                                                     if row.get("shift_detail") else None)}
    agenda = {}
    for job in state.get("schedule", []):
        agenda[job["id"]] = {"situacao": job.get("state"), "lancamento": job.get("entry_id"), "data": job.get("date"),
                             "cliente": job.get("workplace_id"), "pago_antes": bool(job.get("awaiting_shift")),
                             "forma": job.get("pay_mode", "ausente")}
    ativo = state.get("active_shift")
    turno = None
    if ativo:
        turno = {k: ativo.get(k) for k in ("id", "workplace_id", "started_at", "fixed_cents", "rate_cents", "commission_divisor", "status", "expected_end_at")}
    return {"totais": totais, "esperando": sorted(r["id"] for r in state.get("due", [])), "lancamentos": lancamentos,
            "agenda": agenda, "turno_aberto": turno, "dia": state.get("date")}


# Navegador (#91): recálculo do Início e Análises com a presentation.js e a insights.js DESTA versão, sobre o mesmo /api/state.
# Só números e meses voltam; nenhum nome ou texto de lançamento.
NAVEGADOR_JS = r"""
const dir=process.argv[1],fs=require('fs');const p=require(dir+'/presentation.js');global.MetaPresentation=p;const ins=require(dir+'/insights.js');
const s=JSON.parse(fs.readFileSync(0,'utf8')),r=p.recalculate(s),a=ins.analyze(s),c=ins.achievements(s,a);
const mark=m=>m?m.month+':'+m.total_cents:null,out={'recalculo.monthly_received_cents':r.monthly_received_cents,'recalculo.monthly_pending_cents':r.monthly_pending_cents,
 'recalculo.monthly_gap_cents':r.monthly_gap_cents,'analises.average_cents':a.average_cents,'analises.sample_count':a.sample_count,'analises.turns_remaining':a.turns_remaining,
 'analises.month_estimate_cents':a.month_estimate_cents,'analises.closing.month':a.closing.month,'analises.closing.total_cents':a.closing.total_cents,
 'analises.closing.freelance_cents':a.closing.freelance_cents,'conquistas.first_month':mark(c.first_month),'conquistas.month_record':mark(c.month_record)};
for(const [k,v] of Object.entries(a.received_by_category||{}))out['analises.recebido_por_tipo.'+k]=v;
process.stdout.write(JSON.stringify(out));
"""


def navegador(state):
    """Avaliação em Node (#91). Sem Node ou sem os arquivos, {"sem_node": True}; com erro do script da versão, {"erro": True}."""
    import subprocess as _sp
    node, pasta = shutil.which("node"), tree / "static"
    if not node or not (pasta / "presentation.js").is_file() or not (pasta / "insights.js").is_file():
        return {"sem_node": True}
    try:
        feito = _sp.run([node, "-e", NAVEGADOR_JS, str(pasta)], input=json.dumps(state), capture_output=True, text=True, timeout=120)
        return json.loads(feito.stdout) if feito.returncode == 0 else {"erro": True}
    except (OSError, ValueError, _sp.TimeoutExpired):
        return {"erro": True}


def copiar_banco(origem, destino):
    with sqlite3.connect("file:" + str(origem) + "?mode=ro", uri=True) as fonte, sqlite3.connect(str(destino)) as copia:
        fonte.backup(copia)


def fatos_sonda(banco):
    db = sqlite3.connect("file:" + str(banco) + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    try:
        nomes = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        termos = {r["entry_id"]: [r["mode"], r["rate_cents"], r["minutes"]] for r in db.execute("SELECT * FROM entry_terms")} if "entry_terms" in nomes else {}
        tipos = {r["key"].split(":", 1)[1]: r["value"] for r in db.execute("SELECT key,value FROM meta WHERE key LIKE 'income_category:%'")}
        versoes = {r["entry_id"]: dict(r) for r in db.execute("SELECT * FROM entry_versions")} if "entry_versions" in nomes else {}
        dias = {r["entry_id"]: r["work_on"] for r in db.execute("SELECT * FROM job_dates")} if "job_dates" in nomes else {}
        turnos = {r["id"]: {"inicio": r["started_at"], "fim": r["ended_at"], "situacao": r["status"], "fixo": r["fixed_cents"],
                            "hora": r["rate_cents"]} for r in db.execute("SELECT * FROM shifts")}
        canceladas = {r[0] for r in db.execute("SELECT ticket_id FROM ticket_cancellations")} if "ticket_cancellations" in nomes else set()
        comandas = {r["id"]: [r["shift_id"], r["total_cents"], r["id"] in canceladas] for r in db.execute("SELECT * FROM tickets")} if "tickets" in nomes else {}
        consolidados = {r["shift_id"]: r["total_cents"] for r in db.execute("SELECT * FROM shift_settlements")} if "shift_settlements" in nomes else {}
        divisores = {r["id"]: r["commission_divisor"] for r in db.execute("SELECT * FROM shifts")}
        lancamentos = {}
        for r in db.execute("SELECT * FROM ledger"):
            versao = versoes.get(r["id"]) or {}
            trabalho = dias.get(r["id"]) or (str(turnos[r["shift_id"]]["inicio"])[:10] if r["shift_id"] in turnos else None)
            lancamentos[r["id"]] = {"valor": r["amount_cents"], "prevista": r["due_on"], "forma": termos.get(r["id"]), "tipo": tipos.get(r["id"]),
                                    "situacao": versao.get("status_override") or r["status"], "recebido_em": r["received_on"],
                                    "turno": r["shift_id"], "trabalho": trabalho, "revisao": versao.get("revision") or 0,
                                    "criado": r["created_at"], "rotulo": r["label"]}
        agenda = {}
        for r in db.execute("SELECT * FROM agenda"):
            payload = json.loads(r["payload"])
            agenda[r["id"]] = [payload.get("state"), payload.get("entry_id")]
        # Fonte (cliente) de cada lançamento e dados das comandas: só para as contas dos cenários; o efeito comparado não os usa.
        origens = {r["id"]: r["source"] for r in db.execute("SELECT id,source FROM ledger")}
        # Vínculos do mesmo trabalho (#58): restante ou diferença (partial_of:), valor do turno lançado depois (shift_extra:) e base do turno (shift_base:).
        vinculos = []
        for r in db.execute("SELECT key,value FROM meta WHERE key LIKE 'partial_of:%' OR key LIKE 'shift_extra:%' OR key LIKE 'shift_base:%'"):
            prefixo, chave = r["key"].split(":", 1)
            vinculos.append({"partial_of": ["l", chave, "l", r["value"]], "shift_extra": ["l", chave, "t", r["value"]],
                             "shift_base": ["t", chave, "l", r["value"]]}[prefixo])
        return {"lancamentos": lancamentos, "agenda": agenda, "turnos": turnos, "comandas": comandas, "consolidados": consolidados,
                "divisores": divisores, "origens": origens, "vinculos": vinculos}
    finally:
        db.close()


def regras_do_email():
    """Regras da entrada com e-mail (#80), pela CloudAuth da versão, numa cópia do acesso desta abertura (apagada no fim):
    mensagem única para senha errada e e-mail inexistente; e-mail com maiúsculas e espaços entra; NÃO há limite por e-mail
    (decisão do dono de 28/12/2026; volta na #79): cinco ou mais erros com o e-mail do dono, de um endereço só ou de
    endereços diferentes (abaixo do global), não impedem o dono de entrar de outro endereço sem aparelho conhecido; e o
    aparelho conhecido do dono fica isento do global cheio (com o e-mail digitado errado, a resposta é a mensagem única,
    nunca "Muitas tentativas")."""
    import cloud_app
    dados = Path(args["dados"])
    pasta = Path(args["saida"]).parent / ("regras-email-" + secrets.token_hex(4))
    pasta.mkdir(mode=0o700)
    try:
        origem = sqlite3.connect("file:" + str(dados / "access.sqlite3") + "?mode=ro", uri=True, timeout=30)
        copia = sqlite3.connect(str(pasta / "access.sqlite3"))
        try:
            origem.backup(copia)
        finally:
            copia.close()
            origem.close()
        auth = cloud_app.CloudAuth(pasta, json.loads((dados / "owner-auth.json").read_text()))
        email, senha = args["email"], args["senha"]

        def tentar(e, s, endereco, aparelho=None):
            try:
                return "entrou", auth.enter(e, s, endereco, aparelho)
            except ValueError as erro:
                return str(erro), None

        errada = tentar(email, senha + "-errada", "198.51.100.1")[0]
        inexistente = tentar("ninguem@exemplo.invalid", senha, "198.51.100.2")[0]
        maiusculas, entrada = tentar("  " + email.upper() + " ", senha, "198.51.100.3")
        aparelho = entrada[1] if entrada else None
        for i in range(cloud_app.LOGIN_ATTEMPTS + 2):  # um terceiro, de um endereço só
            tentar(email, senha + "-errada", "203.0.113.50")
        de_um_endereco = tentar(email, senha, "203.0.113.98")[0]
        for i in range(cloud_app.LOGIN_ATTEMPTS):  # terceiros, cada um de um endereço
            tentar(email, senha + "-errada", "203.0.113.%d" % (i + 1))
        de_varios = tentar(email, senha, "203.0.113.99")[0]
        with sqlite3.connect(str(pasta / "access.sqlite3")) as db:  # o global cheio, como num ataque de muitos endereços
            db.execute("INSERT OR REPLACE INTO attempts(bucket,count,expires) VALUES(?,?,?)",
                       (cloud_app.GLOBAL_BUCKET, cloud_app.LOGIN_GLOBAL_ATTEMPTS, time.time() + 3600))
        digitado_errado = tentar("pessoa.errada@exemplo.invalid", senha, "203.0.113.100", aparelho)[0]
        no_aparelho = tentar(email, senha, "203.0.113.101", aparelho)[0]
        sem_aparelho = tentar(email, senha, "203.0.113.102")[0]
        return {"mensagem_unica": errada == inexistente and errada != "entrou",
                "maiusculas_e_espacos": maiusculas == "entrou" and bool(aparelho),
                "sem_limite_por_email": de_um_endereco == "entrou" and de_varios == "entrou",
                "aparelho_isento": digitado_errado == errada and no_aparelho == "entrou",
                "sem_aparelho_bloqueado": sem_aparelho == cloud_app.TOO_MANY_ATTEMPTS}
    finally:
        shutil.rmtree(str(pasta), ignore_errors=True)


def criar_usuario():
    """Usuário fictício no acesso da cópia (#80), pelo access_users.py desta versão, como o scripts/criar_usuario_dono.py faz na
    hospedagem: as tabelas novas, o usuário 1 com o sal, as iterações e o hash do owner-auth.json fictício da cópia, e os
    vínculos das sessões e aparelhos vigentes. Uma transação; rodar de novo não muda nada."""
    import access_users
    dados = Path(args["dados"])
    credencial = json.loads((dados / "owner-auth.json").read_text())
    db = sqlite3.connect(str(dados / "access.sqlite3"), timeout=30, isolation_level=None)
    try:
        db.execute("BEGIN IMMEDIATE")
        access_users.ensure_schema(db)
        if not db.execute("SELECT COUNT(*) FROM users").fetchone()[0]:
            access_users.create_user(db, args["email"], args["nome"], credencial["salt"], credencial["iterations"],
                                     credencial["password_hash"], full_name="", user_id=access_users.OWNER_ID)
        agora = time.time()
        # O acesso pode ainda não ter sessions ou devices (versão com e-mail como publicada, antes da primeira abertura; ou uma
        # publicada antiga, sem aparelhos): só liga o que existe.
        existem = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for tabela, (vinculos, coluna) in (("sessions", ("session_users", "session_digest")), ("devices", ("device_users", "device_digest"))):
            if tabela not in existem:
                continue
            db.execute("INSERT OR IGNORE INTO " + vinculos + "(" + coluna + ",user_id) SELECT digest,? FROM " + tabela + " WHERE expires>?",
                       (access_users.OWNER_ID, agora))
        db.execute("COMMIT")
    finally:
        if db.in_transaction:
            db.execute("ROLLBACK")
        db.close()
    result["usuario"] = True


def abrir():
    """Sobe a versão pela wsgi.py dela (como no Reload): /health, acesso sem sessão e /api/state com uma sessão do dono."""
    if (tree / "wsgi.py").is_symlink() or (tree / "wsgi.py").resolve().parent != tree:
        raise SystemExit("wsgi.py da árvore de homologação não é um arquivo próprio")
    if (tree / "data").resolve() != Path(args["dados"]).resolve():
        raise SystemExit("a pasta de dados da árvore não é a cópia da homologação")
    fixar(args["relogio"])
    inicio = time.monotonic()
    carregar("domain", "cloud_app", "wsgi")
    import wsgi
    app = wsgi.application
    if not hasattr(app, "auth") or Path(app.server.store.db_path).resolve().parent != Path(args["dados"]).resolve():
        raise SystemExit("a aplicação não abriu a cópia da homologação")
    status, corpo = pedir(app, "GET", "/health")
    result["health"] = status == 200 and json.loads(corpo).get("status") == "ok"
    result["tempo"] = round(time.monotonic() - inicio, 3)  # abertura: importar a wsgi.py (o Store abre a base) e /health
    # Sem sessão: nada de dados, nada de gravação, nada dos arquivos do painel.
    status, corpo = pedir(app, "GET", "/api/state")
    try:
        vazou = isinstance(json.loads(corpo), dict) and any(k in json.loads(corpo) for k in ("ledger", "schedule", "received_cents"))
    except ValueError:
        vazou = False
    envio, _ = pedir(app, "POST", "/api/action", {"entity": "ledger", "action": "notes", "id": "x", "request_key": "homologar-sem-sessao"})
    estaticos = sum(1 for caminho in args["estaticos_do_painel"] if pedir(app, "GET", caminho)[0] == 200)
    # Login como a tela faz: a senha errada não entra; a certa entra e a sessão dela abre os dados.
    errada, token_errado = entrar(app, args["senha"] + "-errada")
    certa, token = entrar(app, args["senha"])
    result["acesso"] = {"estado": status, "vazou": vazou, "envio": envio, "estaticos": estaticos,
                        "senha_errada": errada, "entrou_com_errada": bool(token_errado), "senha_certa": certa, "entrou": bool(token)}
    if args.get("email"):
        # Entrada com e-mail (#80): só a senha não entra; e as regras do e-mail, numa cópia do acesso (as tentativas gastas ali
        # não bloqueiam as aberturas seguintes).
        so_senha, token_so_senha = entrar(app, args["senha"], email=False)
        result["acesso"]["so_senha"] = so_senha
        result["acesso"]["entrou_so_com_senha"] = bool(token_so_senha)
        result["acesso"]["regras_email"] = regras_do_email()
    if not token:
        raise SystemExit("o login do dono falhou")
    status, corpo = pedir(app, "GET", "/api/state", token=token)
    if status != 200:
        raise SystemExit("/api/state respondeu " + str(status))
    state = json.loads(corpo)
    result["resumo"] = resumo(state)
    result["resumo"]["navegador"] = navegador(state)
    result["resumo"]["totais"].update(relatorios(app, token, state))
    result["resumo"]["relatorio_esperado"] = getattr(relatorios, "esperado", {})
    result["resumo"]["ganhos"] = conferir_ganhos(app, token, state)
    result["resumo"]["tela"] = tela_registros(app, token)


def responder_perguntas(app, token, proposta, status, corpo, reaproveitado, perguntas, revisao=0, excluir=()):
    """Pergunta "É o mesmo trabalho?" (versões com a issue #58): responde como a tela, com a prova da pergunta (token). "Sim" só
    para o lançamento que a tela reaproveita, escolhido entre os candidatos; para qualquer outro, "Não". ``excluir``: lançamentos que
    já existiam antes da sonda; quando o reaproveitado não aparece entre os candidatos, o "Sim" vai para o único candidato da
    própria sonda, nunca para um lançamento de antes dela (do mesmo cliente e dia)."""
    while status == 400 and len(perguntas) < 3:
        try:
            pergunta = json.loads(corpo).get("question")
        except ValueError:
            pergunta = None
        if not isinstance(pergunta, dict):
            break
        linhas = pergunta.get("candidates") or [pergunta]
        candidatos = [c.get("entry_id") for c in linhas]
        proprios = [c for c in candidatos if c not in excluir]
        if reaproveitado and reaproveitado != "*" and reaproveitado not in candidatos and len(proprios) == 1:
            # O trabalho inteiro aparece por um lançamento só (a base da conta única do turno): "Sim" para ele.
            reaproveitado = proprios[0]
        if reaproveitado == "*":  # cenário: é o mesmo trabalho; "Sim" para o a receber ou programado, se houver, senão o primeiro
            escolhido = next((c.get("entry_id") for c in linhas if c.get("status") in ("pending", "scheduled")), candidatos[0] if candidatos else None)
        else:
            escolhido = reaproveitado if reaproveitado in candidatos else None
        perguntas.append({"candidatos": len(candidatos), "sim": bool(escolhido), "refeita": bool(pergunta.get("stale"))})
        status, corpo = pedir(app, "POST", "/api/apply", {"id": proposta, "revision": revisao, "same_job": bool(escolhido),
                                                           "same_job_entry": escolhido or candidatos[0], "same_job_token": pergunta.get("token")}, token)
    return status, corpo


def disco_cheio(pasta, banco):
    folga = args.get("folga_disco") or 5 * 1024 * 1024
    return shutil.disk_usage(str(pasta)).free < os.path.getsize(str(banco)) + folga


def executar(app, token, sonda, dia):
    """Executa uma sonda como a tela faria. Devolve (status, perguntas, extra)."""
    tipo, perguntas, extra = sonda["tipo"], [], {}
    chave = "homologar-" + secrets.token_hex(8)
    if tipo in ("recusa", "aceite", "encerrar", "lancar", "receber_chat", "desfazer"):
        pedido = dict(sonda["pedido"])
        if tipo == "receber_chat":
            pedido.setdefault("date", dia)
        status, corpo = pedir(app, "POST", "/api/propose", dict(pedido, request_key=chave), token)
        if status == 200:
            proposta = json.loads(corpo)["id"]
            status, corpo = pedir(app, "POST", "/api/apply", {"id": proposta, "revision": 0}, token)
            status, corpo = responder_perguntas(app, token, proposta, status, corpo, sonda.get("reaproveitado"), perguntas)
            if tipo == "desfazer" and status == 200:
                evento = json.loads(corpo).get("event_id")
                status, corpo = pedir(app, "POST", "/api/action", {"action": "undo", "event_id": evento, "request_key": chave + "-desfazer"}, token)
        return status, perguntas, extra
    if tipo in ("receber_lista", "receber_linha"):
        estado = json.loads(pedir(app, "GET", "/api/state", token=token)[1])
        linha = next((r for r in estado.get("ledger", []) if r["id"] == sonda["lancamento"]), {})
        status, _ = pedir(app, "POST", "/api/action", {"entity": "ledger", "action": "receive", "id": sonda["lancamento"],
                                                         "revision": linha.get("revision", 0), "date": dia, "amount": sonda["valor"],
                                                         "request_key": chave}, token)
        return status, perguntas, extra
    if tipo == "exportar":
        status, corpo = pedir(app, "GET", "/api/export", token=token)
        try:
            tabelas = (json.loads(corpo) or {}).get("tables") or {}
            extra["tabelas"] = {nome: len(linhas) for nome, linhas in tabelas.items() if isinstance(linhas, list)}
        except ValueError:
            extra["tabelas"] = {}
        return status, perguntas, extra
    if tipo == "formulario":
        # Lançar pelo formulário (Lançar trabalho, como jobPayload da tela) ou pelo cartão do chat (proposta sem o cliente, com o
        # valor corrigido em "Editar" no cartão): o mesmo trabalho do mesmo cliente e dia de um lançamento que já existe (o "alvo").
        # "Sim" só para o alvo, entre os candidatos; "Não" para trabalho novo.
        valor = sonda["valor"]
        texto = lambda v: str(v // 100) + "." + "%02d" % (v % 100)
        pedido = {"kind": sonda["kind"], "income_category": sonda.get("categoria", "freelance"), "label": "Sonda do formulário", "date": sonda["data"],
                  "work_date": sonda["dia"], "notes": "", "source": sonda["origem"], "amounts": [texto(valor)]}
        if sonda.get("cliente"):
            pedido["workplace_id"] = sonda["cliente"]
        revisao = 0
        if sonda["canal"] == "chat":
            pedido = {k: v for k, v in pedido.items() if k not in ("workplace_id", "notes")}
            pedido.update(label="Informado no chat", amounts=[texto(sonda["valor_alvo"])])
        status, corpo = pedir(app, "POST", "/api/propose", dict(pedido, request_key=chave), token)
        if status == 200:
            proposta = json.loads(corpo)["id"]
            if sonda["canal"] == "chat":
                status, corpo = pedir(app, "POST", "/api/proposal-edit", {"id": proposta, "revision": 0, "changes": {"amounts": [texto(valor)]}}, token)
                revisao = 1
            if status == 200:
                status, corpo = pedir(app, "POST", "/api/apply", {"id": proposta, "revision": revisao}, token)
                status, corpo = responder_perguntas(app, token, proposta, status, corpo,
                                                    sonda["alvo"] if sonda["resposta"] == "sim" else None, perguntas, revisao)
        return status, perguntas, extra
    if tipo == "horas_turno":
        # Decisão 13 com turno (#29 e #58, comportamento da 3.6.0): o turno encerrado é a medida daquele dia. Horas com "Sim" DEPOIS
        # dele, no mesmo trabalho, não mudam nada ("As horas desse dia já estão no turno encerrado"), e o "Recebi" não muda o valor.
        status, _, _ = executar(app, token, sonda["encerrar"], dia)
        if status != 200:
            extra["horas_turno"] = {"encerrou": status}
            return 200, perguntas, extra
        texto = lambda v: str(v // 100) + "." + "%02d" % (v % 100)

        def do_turno():
            linhas = json.loads(pedir(app, "GET", "/api/state", token=token)[1]).get("ledger", [])
            raiz = next((r for r in linhas if r.get("shift_id") == sonda["turno"]), None)
            if not raiz:
                return []
            if raiz.get("job"):
                return [r for r in linhas if r.get("job") == raiz["job"]]
            return [r for r in linhas if r["source"] == raiz["source"] and r.get("work_on") == raiz.get("work_on")]
        ativos = lambda rs: sum(r["amount_cents"] for r in rs if r["status"] != "cancelled")
        recebidos = lambda rs: sum(r["amount_cents"] for r in rs if r["status"] == "received")
        rs = do_turno()
        info = {"encerrou": 200, "total": ativos(rs), "hora": sonda["hora"]}
        for horas in (5, 4):
            pedido = {"kind": "pending", "income_category": sonda["categoria"], "date": dia, "work_date": sonda["dia"], "notes": "",
                      "source": sonda["origem"], "workplace_id": sonda["cliente"], "label": "Horas", "hours": str(horas),
                      "amounts": [texto(sonda["hora"] * horas)]}
            status, corpo = pedir(app, "POST", "/api/propose", dict(pedido, request_key=chave + "-" + str(horas)), token)
            if status == 200:
                proposta = json.loads(corpo)["id"]
                status, corpo = pedir(app, "POST", "/api/apply", {"id": proposta, "revision": 0}, token)
                avisos = ["já estão no turno encerrado" in corpo.decode("utf-8", "replace")]
                status, corpo = responder_perguntas(app, token, proposta, status, corpo, "*", perguntas)
                avisos.append("já estão no turno encerrado" in corpo.decode("utf-8", "replace"))
                info["avisos"] = info.get("avisos", 0) + any(avisos)
            if status != 200:
                info["parou"] = horas
                extra["horas_turno"] = info
                return status, perguntas, extra
        rs = do_turno()
        info.update(apos_medidas=ativos(rs), recebido_antes=recebidos(rs))
        aberto = next((r for r in sorted(rs, key=lambda r: -r["amount_cents"]) if r["status"] == "pending"), None)
        if aberto:
            status, _ = pedir(app, "POST", "/api/action", {"entity": "ledger", "action": "receive", "id": aberto["id"], "revision": aberto.get("revision", 0),
                                                             "date": dia, "amount": texto(aberto["amount_cents"]), "request_key": chave + "-recebi"}, token)
            rs = do_turno()
            info.update(recebi=aberto["amount_cents"], apos_recebi=ativos(rs), recebido_depois=recebidos(rs))
        extra["horas_turno"] = info
        return status, perguntas, extra
    if tipo == "horas_base":
        # Decisão 13 (#29 e #58): horas com "Sim" entram na conta do trabalho também abaixo da base. Base lançada em valor (10 h ou 2 h),
        # 3 h com "Sim", e então o dono corrige a base para 1 h (o trabalho fica com max(horas, base)) ou cancela a base a receber
        # (decisão 9, como no turno: max(horas, base) − base cancelada).
        estado = json.loads(pedir(app, "GET", "/api/state", token=token)[1])
        lugar = next((p for p in sorted(estado.get("workplaces", []), key=lambda p: p["id"]) if p.get("mode") == "hourly"
                      and (p.get("amount_cents") or 0) > 0 and p["id"] != "rt166" and not p.get("commission_divisor")), None)
        if not lugar:
            extra["horas_base"] = {"sem_cliente": True}
            return 200, perguntas, extra
        texto = lambda v: str(v // 100) + "." + "%02d" % (v % 100)
        base = {"kind": "pending", "income_category": "project" if lugar.get("category") == "project" else "freelance",
                "date": sonda["prevista"], "work_date": sonda["dia"], "notes": "", "source": lugar["name"]}
        ids = {r["id"] for r in estado.get("ledger", [])}
        status, corpo = pedir(app, "POST", "/api/propose", dict(base, label="Sonda da base", amounts=[texto(lugar["amount_cents"] * sonda["base_horas"])],
                                                                request_key=chave), token)
        if status == 200:
            proposta = json.loads(corpo)["id"]
            status, corpo = pedir(app, "POST", "/api/apply", {"id": proposta, "revision": 0}, token)
            status, corpo = responder_perguntas(app, token, proposta, status, corpo, None, perguntas)
        estado = json.loads(pedir(app, "GET", "/api/state", token=token)[1])
        novos = [r["id"] for r in estado.get("ledger", []) if r["id"] not in ids]
        if status != 200 or len(novos) != 1:
            extra["horas_base"] = {"lancado": False}
            return status or 0, perguntas, extra
        alvo = novos[0]
        for horas in sonda.get("medidas", [3]):
            status, corpo = pedir(app, "POST", "/api/propose", dict(base, workplace_id=lugar["id"], label="Horas", hours=str(horas),
                                                                    amounts=[texto(lugar["amount_cents"] * horas)], request_key=chave + "-horas-" + str(horas)), token)
            if status == 200:
                proposta = json.loads(corpo)["id"]
                status, corpo = pedir(app, "POST", "/api/apply", {"id": proposta, "revision": 0}, token)
                # "Sim" para a base desta sonda (alvo), nunca para um lançamento do mesmo cliente que já existia na base.
                status, corpo = responder_perguntas(app, token, proposta, status, corpo, alvo, perguntas, excluir=ids)
            if status != 200:
                return status, perguntas, extra
        soma = lambda: sum(r["amount_cents"] for r in json.loads(pedir(app, "GET", "/api/state", token=token)[1]).get("ledger", [])
                           if r["id"] not in ids and r["status"] != "cancelled")
        apos_turno = None
        if sonda.get("turno"):
            # Medidas ANTES do turno: um turno de 1 h no mesmo dia, encerrado com "Sim" no mesmo trabalho; o turno usa
            # max(turno, horas, base). Sem outro turno aberto na cópia descartável.
            with sqlite3.connect(str(Path(sonda["pasta"]) / "metas.sqlite3")) as db:
                db.execute("UPDATE shifts SET status='closed',ended_at=started_at WHERE status='open'")
            inicio = {"kind": "start", "date": sonda["dia"], "start_time": "08:00", "workplace_id": lugar["id"]}
            status, corpo = pedir(app, "POST", "/api/propose", dict(inicio, request_key=chave + "-inicio"), token)
            if status == 200:
                status, corpo = pedir(app, "POST", "/api/apply", {"id": json.loads(corpo)["id"], "revision": 0}, token)
            if status == 200:
                fim = {"kind": "close", "date": sonda["dia"], "end_time": "09:00", "workplace_id": lugar["id"], "fixed_amount": "", "expected_end": None}
                status, corpo = pedir(app, "POST", "/api/propose", dict(fim, request_key=chave + "-fim"), token)
                if status == 200:
                    proposta = json.loads(corpo)["id"]
                    status, corpo = pedir(app, "POST", "/api/apply", {"id": proposta, "revision": 0}, token)
                    status, corpo = responder_perguntas(app, token, proposta, status, corpo, alvo, perguntas, excluir=ids)
            if status != 200:
                extra["horas_base"] = {"lancado": True, "base": alvo, "valor_hora": lugar["amount_cents"], "turno": status}
                return status, perguntas, extra
            apos_turno = soma()
        estado = json.loads(pedir(app, "GET", "/api/state", token=token)[1])
        linha = next((r for r in estado.get("ledger", []) if r["id"] == alvo), {})
        pedido = {"entity": "ledger", "action": "cancel" if sonda["variante"] == "cancelar" else "edit", "id": alvo,
                  "revision": linha.get("revision", 0), "request_key": chave + "-base"}
        if sonda["variante"] != "cancelar":
            pedido["amount"] = texto(lugar["amount_cents"] * sonda["novo_meias"] // 2)
        status, _ = pedir(app, "POST", "/api/action", pedido, token)
        extra["horas_base"] = {"lancado": True, "base": alvo, "valor_hora": lugar["amount_cents"], "apos_acao": soma(), "apos_turno": apos_turno}
        if status == 200 and sonda.get("recebi"):
            # "Recebi" inteiro no maior a receber do trabalho: o valor do trabalho não muda.
            estado = json.loads(pedir(app, "GET", "/api/state", token=token)[1])
            abertos = sorted((r for r in estado.get("ledger", []) if r["id"] not in ids and r["status"] == "pending"), key=lambda r: -r["amount_cents"])
            if abertos:
                status, _ = pedir(app, "POST", "/api/action", {"entity": "ledger", "action": "receive", "id": abertos[0]["id"],
                                                                 "revision": abertos[0].get("revision", 0), "date": dia,
                                                                 "amount": texto(abertos[0]["amount_cents"]), "request_key": chave + "-recebi"}, token)
                extra["horas_base"].update(recebi=abertos[0]["amount_cents"], apos_recebi=soma())
        return status, perguntas, extra
    if tipo == "horas":
        # Decisão 13 (#29): horas com "Sim" que não geram diferença (valem menos que o já lançado) são a medida mais recente do tempo
        # do trabalho. Um trabalho de R$ 10 horas lançado em valor, depois 3 h com "Sim" e depois 2 h com "Sim": o valor não muda, nada
        # novo, e o tempo no relatório passa a 180 e depois 120 minutos.
        estado = json.loads(pedir(app, "GET", "/api/state", token=token)[1])
        # Cliente por hora com valor da hora e sem comissão (a comissão do RT166 não cabe em horas): freelance ou projeto.
        lugar = next((p for p in sorted(estado.get("workplaces", []), key=lambda p: p["id"]) if p.get("mode") == "hourly"
                      and (p.get("amount_cents") or 0) > 0 and p["id"] != "rt166" and not p.get("commission_divisor")), None)
        if not lugar:
            extra["horas"] = {"sem_cliente": True}
            return 200, perguntas, extra
        texto = lambda v: str(v // 100) + "." + "%02d" % (v % 100)
        base = {"kind": "pending", "income_category": "project" if lugar.get("category") == "project" else "freelance",
                "date": sonda["prevista"], "work_date": sonda["dia"], "notes": "",
                "source": lugar["name"], "workplace_id": lugar["id"]}
        ids = {r["id"] for r in estado.get("ledger", [])}
        # Em valor, como o lançamento manual sem as horas (sem o cliente cadastrado no pedido, só o nome).
        valor = {k: v for k, v in base.items() if k != "workplace_id"}
        status, corpo = pedir(app, "POST", "/api/propose", dict(valor, label="Sonda das horas", amounts=[texto(lugar["amount_cents"] * 10)], request_key=chave), token)
        if status == 200:
            proposta = json.loads(corpo)["id"]
            status, corpo = pedir(app, "POST", "/api/apply", {"id": proposta, "revision": 0}, token)
            status, corpo = responder_perguntas(app, token, proposta, status, corpo, None, perguntas)
        estado = json.loads(pedir(app, "GET", "/api/state", token=token)[1])
        novos = [r["id"] for r in estado.get("ledger", []) if r["id"] not in ids]
        if status != 200 or len(novos) != 1:
            extra["horas"] = {"lancado": False}
            return status or 0, perguntas, extra
        alvo = novos[0]
        medidas = []
        for horas in (3, 2):
            status, corpo = pedir(app, "POST", "/api/propose", dict(base, label="Horas", hours=str(horas), amounts=[texto(lugar["amount_cents"] * horas)],
                                                                    request_key=chave + "-" + str(horas)), token)
            if status == 200:
                proposta = json.loads(corpo)["id"]
                status, corpo = pedir(app, "POST", "/api/apply", {"id": proposta, "revision": 0}, token)
                status, corpo = responder_perguntas(app, token, proposta, status, corpo, alvo, perguntas)
            if status != 200:
                return status, perguntas, extra
            s, c = pedir(app, "POST", "/api/earnings", {"period": "all"}, token)
            linhas = json.loads(c).get("rows", []) if s == 200 else []
            medidas.append(next((r.get("duration_minutes") for r in linhas if r["id"] == alvo), "ausente") if s == 200 else None)
        extra["horas"] = {"lancado": True, "medidas": medidas, "valor_hora": lugar["amount_cents"]}
        return 200, perguntas, extra
    if tipo == "restante":
        # Recebimento parcial de uma linha e, depois, parcial do restante dela (o restante de um restante, #63): R$ 10,00 de cada vez.
        alvo = sonda["lancamento"]
        for vez in range(2):
            estado = json.loads(pedir(app, "GET", "/api/state", token=token)[1])
            ids = {r["id"] for r in estado.get("ledger", [])}
            linha = next((r for r in estado.get("ledger", []) if r["id"] == alvo), {})
            status, _ = pedir(app, "POST", "/api/action", {"entity": "ledger", "action": "receive", "id": alvo, "revision": linha.get("revision", 0),
                                                             "date": dia, "amount": "10.00", "request_key": chave + "-" + str(vez)}, token)
            if status != 200:
                return status, perguntas, extra
            estado = json.loads(pedir(app, "GET", "/api/state", token=token)[1])
            novos = [r["id"] for r in estado.get("ledger", []) if r["id"] not in ids and r["status"] == "pending"]
            if len(novos) != 1:
                extra["restante"] = {"sem_restante": vez}
                return 0, perguntas, extra
            alvo = novos[0]
        return 200, perguntas, extra
    if tipo == "acordo":
        # Acordo do cliente (#29): o prazo habitual gravado não mexe em nenhum lançamento, e o trabalho lançado depois, com a data
        # prevista combinada informada, fica com ESSA data (a sugestão do acordo só preenche o campo vazio, na tela).
        banco = Path(sonda["pasta"]) / "metas.sqlite3"
        estado = json.loads(pedir(app, "GET", "/api/state", token=token)[1])
        lugar = next((p for p in sorted(estado.get("workplaces", []), key=lambda p: p["id"]) if p.get("mode") == "fixed"), None)
        if not lugar:
            extra["acordo"] = {"sem_cliente": True}
            return 0, perguntas, extra
        antes = fatos_sonda(banco)["lancamentos"]
        status, _ = pedir(app, "POST", "/api/client-agreement", {"id": lugar["id"], "payment_days": str(sonda["prazo"]), "notes": "",
                          "expected": {"payment_days": lugar.get("payment_days"), "notes": lugar.get("agreement_notes") or ""},
                          "request_key": chave + "-acordo"}, token)
        estado = json.loads(pedir(app, "GET", "/api/state", token=token)[1])
        gravado = next((p.get("payment_days") for p in estado.get("workplaces", []) if p["id"] == lugar["id"]), None)
        extra["acordo"] = {"status": status, "gravado": gravado == sonda["prazo"], "lancamentos_mudaram": fatos_sonda(banco)["lancamentos"] != antes}
        pedido = {"kind": "pending", "income_category": "freelance", "label": "Sonda do acordo", "date": sonda["data"], "work_date": sonda["dia"],
                  "notes": "", "source": lugar["name"], "workplace_id": lugar["id"], "amounts": [sonda["valor"]]}
        status, corpo = pedir(app, "POST", "/api/propose", dict(pedido, request_key=chave), token)
        if status == 200:
            proposta = json.loads(corpo)["id"]
            status, corpo = pedir(app, "POST", "/api/apply", {"id": proposta, "revision": 0}, token)
            status, corpo = responder_perguntas(app, token, proposta, status, corpo, None, perguntas)
        return status, perguntas, extra
    if tipo == "cenario":
        passos = cenario(app, token, Path(sonda["pasta"]) / "metas.sqlite3", sonda)
        completo = all(p["status"] == 200 or p.get("nao_aplicavel") for p in passos) and \
            (len(passos) == len(sonda["passos"]) or passos[-1].get("nao_aplicavel"))
        extra.update(passos=passos, cenario=[[p["acao"], p["status"], p.get("desfazer"), p.get("refazer")] for p in passos])
        return (200 if completo else (passos[-1]["status"] if passos else 0)), perguntas, extra
    if tipo == "meta":
        # Meta mensal pelo caminho da tela (submitMonthly): o mês mais adiante que a tela oferece; ajusta se já tem meta, senão cria.
        estado = json.loads(pedir(app, "GET", "/api/state", token=token)[1])
        meses = estado.get("monthly_available_months") or []
        if not meses:
            extra["meta"] = {"sem_mes": True}
            return 0, perguntas, extra
        mes = meses[-1]
        metas = estado.get("monthly_goals") or {}
        atual = metas.get(mes)
        novo = (atual + 1000) if isinstance(atual, int) else 123456
        corpo = {"action": "update" if mes in metas else "create", "month": mes, "amount": str(novo // 100) + "." + "%02d" % (novo % 100),
                 "request_key": "homologar-meta-" + secrets.token_hex(8), "expected": atual if mes in metas else None}
        pasta = Path(sonda["pasta"])
        backups = pasta / "backups"
        bloqueada = None
        if sonda["variante"] == "bloqueada":
            backups.mkdir(mode=0o700, exist_ok=True)
            backups.chmod(0o500)
            bloqueada = not os.access(str(backups), os.W_OK)
        antes = sorted(p.name for p in backups.iterdir()) if backups.is_dir() else []
        chave_meta = "monthly_goal:" + mes
        with sqlite3.connect("file:" + str(pasta / "metas.sqlite3") + "?mode=ro", uri=True) as db:
            lancamentos = db.execute("SELECT COUNT(*) FROM ledger").fetchone()[0]
            gravada = db.execute("SELECT value FROM meta WHERE key=?", (chave_meta,)).fetchone()
        try:
            status, _ = pedir(app, "POST", "/api/monthly-goal", corpo, token)
        finally:
            if backups.is_dir():
                backups.chmod(0o700)
        depois = sorted(p.name for p in backups.iterdir()) if backups.is_dir() else []
        novos = [nome for nome in depois if nome not in antes]
        integros = antes_da_meta = 0
        for nome in novos:
            try:
                with sqlite3.connect("file:" + str(backups / nome) + "?mode=ro", uri=True) as copia:
                    ok = copia.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
                    ok = ok and copia.execute("SELECT COUNT(*) FROM ledger").fetchone()[0] == lancamentos
                    # Backup ANTES da meta: tem a meta como estava e nada deste pedido.
                    antes_da_meta += copia.execute("SELECT value FROM meta WHERE key=?", (chave_meta,)).fetchone() == gravada and \
                        not copia.execute("SELECT 1 FROM meta WHERE key=?", ("monthly_request:" + corpo["request_key"],)).fetchone()
            except sqlite3.Error:
                ok = False
            integros += ok
        final = (json.loads(pedir(app, "GET", "/api/state", token=token)[1]).get("monthly_goals") or {}).get(mes)
        extra["meta"] = {"acao": corpo["action"], "bloqueada": bloqueada, "novos_backups": len(novos), "integros": integros, "antes_da_meta": antes_da_meta,
                         "mudou": final != atual, "valor_pedido": final == novo}
        return status, perguntas, extra
    raise SystemExit("sonda desconhecida")


def aplicar_pedido(app, token, pedido, reaproveitado, perguntas):
    """Proposta e confirmação, como a tela, com a resposta à pergunta. Devolve (status, evento do Desfazer ou None)."""
    chave = "homologar-" + secrets.token_hex(8)
    status, corpo = pedir(app, "POST", "/api/propose", dict(pedido, request_key=chave), token)
    if status != 200:
        return status, None
    proposta = json.loads(corpo)["id"]
    status, corpo = pedir(app, "POST", "/api/apply", {"id": proposta, "revision": 0}, token)
    status, corpo = responder_perguntas(app, token, proposta, status, corpo, reaproveitado, perguntas)
    try:
        return status, (json.loads(corpo).get("event_id") if status == 200 else None)
    except ValueError:
        return status, None


def mensal(app, token):
    """Meta do mês na tela (só freelance conta): os valores em centavos dela."""
    estado = json.loads(pedir(app, "GET", "/api/state", token=token)[1])
    return {k: v for k, v in estado.items() if k.startswith("monthly") and k.endswith("_cents")}


def chave_local(texto):
    return " ".join(str(texto or "").casefold().split())


def do_trabalho(fatos, ctx, situacoes):
    """Lançamentos do trabalho do cenário (mesmo cliente e dia) nas situações pedidas; os do turno primeiro."""
    achados = [(r["turno"] != ctx["turno"], -(r["valor"] or 0), i) for i, r in fatos["lancamentos"].items()
               if r["situacao"] in situacoes and r["trabalho"] == ctx["dia"] and chave_local(fatos["origens"].get(i)) == chave_local(ctx["origem"])]
    return [i for _, _, i in sorted(achados)]


def passo_cenario(app, token, banco, passo, ctx, dia):
    """Um passo do cenário, como a tela faz. Devolve (status, evento do Desfazer ou None, perguntas)."""
    acao, perguntas = passo["acao"], []
    texto = lambda v: str(v // 100) + "." + "%02d" % (v % 100)
    if acao == "encerrar":
        status, evento = aplicar_pedido(app, token, passo["pedido"], "*", perguntas)
        return status, evento, perguntas
    if acao == "receber_tudo":  # "Recebi R$ X" numa linha de "Esperando você": vale sobre o trabalho (do mais antigo ao mais novo)
        fatos = fatos_sonda(banco)
        alvo = next(iter(do_trabalho(fatos, ctx, ("pending",))), None)
        if not alvo:
            return None, None, perguntas
        ctx["alvo"] = alvo
        estado = json.loads(pedir(app, "GET", "/api/state", token=token)[1])
        linha = next((r for r in estado.get("ledger", []) if r["id"] == alvo), {})
        status, corpo = pedir(app, "POST", "/api/action", {"entity": "ledger", "action": "receive", "id": alvo, "revision": linha.get("revision", 0),
                                                           "date": dia, "request_key": "homologar-" + secrets.token_hex(8)}, token)
        try:
            evento = json.loads(corpo).get("event_id") if status == 200 else None
        except ValueError:
            evento = None
        return status, evento, perguntas
    if acao == "receber_valor":  # "Recebi outro valor" em "Esperando você" (decisão 7: valor menor segue o parcial)
        fatos = fatos_sonda(banco)
        alvo = ctx.get("alvo") if fatos["lancamentos"].get(ctx.get("alvo") or "", {}).get("situacao") in ("pending", "scheduled") else None
        alvo = alvo or next(iter(do_trabalho(fatos, ctx, ("pending", "scheduled") if passo.get("programado") else ("pending",))), None)
        if not alvo:
            return None, None, perguntas
        estado = json.loads(pedir(app, "GET", "/api/state", token=token)[1])
        linha = next((r for r in estado.get("ledger", []) if r["id"] == alvo), {})
        cheio = linha.get("amount_cents") or 0
        valor = cheio + passo["mais"] if passo.get("mais") else (cheio - passo["menos"] if cheio > passo["menos"] + 100 else cheio // 2)
        ctx.update(alvo=alvo, valor_recebido=valor)
        status, corpo = pedir(app, "POST", "/api/action", {"entity": "ledger", "action": "receive", "id": alvo, "revision": linha.get("revision", 0),
                                                           "date": dia, "amount": texto(valor), "request_key": "homologar-" + secrets.token_hex(8)}, token)
        try:
            evento = json.loads(corpo).get("event_id") if status == 200 else None
        except ValueError:
            evento = None
        return status, evento, perguntas
    if acao == "comanda":  # comanda incluída no turno já encerrado (decisão 6)
        antes = set(fatos_sonda(banco)["comandas"])
        status, evento = aplicar_pedido(app, token, {"kind": "tickets", "shift_id": ctx["turno"], "amounts": [passo["valor"]]}, None, perguntas)
        novas = sorted(set(fatos_sonda(banco)["comandas"]) - antes)
        ctx["comanda"] = novas[0] if novas else None
        return status, evento, perguntas
    if acao == "cancelar":  # o dono cancela a base (o lançamento de antes do turno) ou a diferença do turno (decisão 9)
        fatos = fatos_sonda(banco)
        if passo["qual"] == "base":
            alvos = [i for i in do_trabalho(fatos, ctx, ("pending", "scheduled", "received")) if i in ctx["antes_do_turno"]]
        elif passo["qual"] == "recebido":  # um recebido do trabalho que não é a base (decisão 10: volta a receber na hora)
            alvos = [i for i in do_trabalho(fatos, ctx, ("received",)) if i not in ctx["antes_do_turno"]]
        elif passo["qual"] == "restante":  # o que falta receber, criado no cenário (o restante de um recebimento parcial)
            alvos = sorted((i for i in do_trabalho(fatos, ctx, ("pending",)) if i not in ctx["inicio"]), key=lambda i: fatos["lancamentos"][i]["criado"] or "")
        else:
            alvos = [i for i in do_trabalho(fatos, ctx, ("pending",)) if fatos["lancamentos"][i]["turno"] == ctx["turno"]]
        if not alvos:
            return None, None, perguntas
        estado = json.loads(pedir(app, "GET", "/api/state", token=token)[1])
        linha = next((r for r in estado.get("ledger", []) if r["id"] == alvos[0]), {})
        ctx["cancelado"] = alvos[0]
        status, corpo = pedir(app, "POST", "/api/action", {"entity": "ledger", "action": "cancel", "id": alvos[0], "revision": linha.get("revision", 0),
                                                           "request_key": "homologar-" + secrets.token_hex(8)}, token)
        try:
            evento = json.loads(corpo).get("event_id") if status == 200 else None
        except ValueError:
            evento = None
        return status, evento, perguntas
    if acao == "editar":  # o dono corrige o valor da base depois do encerramento: a conta do trabalho é refeita na hora
        fatos = fatos_sonda(banco)
        situacoes = ("received",) if passo.get("qual") == "recebido" else ("pending", "scheduled", "received")
        if passo.get("qual") == "aberto":  # o a receber do trabalho (sem base), corrigido pelo dono
            alvos = do_trabalho(fatos, ctx, ("pending", "scheduled"))
        else:
            alvos = [i for i in do_trabalho(fatos, ctx, situacoes) if i in ctx["antes_do_turno"]]
        if not alvos:
            return None, None, perguntas
        estado = json.loads(pedir(app, "GET", "/api/state", token=token)[1])
        linha = next((r for r in estado.get("ledger", []) if r["id"] == alvos[0]), {})
        ctx["editado"] = alvos[0]
        ctx["valor_editado"] = (linha.get("amount_cents") or 0) + passo["mais"]
        status, corpo = pedir(app, "POST", "/api/action", {"entity": "ledger", "action": "edit", "id": alvos[0], "revision": linha.get("revision", 0),
                                                           "amount": texto(ctx["valor_editado"]),
                                                           "request_key": "homologar-" + secrets.token_hex(8)}, token)
        try:
            evento = json.loads(corpo).get("event_id") if status == 200 else None
        except ValueError:
            evento = None
        return status, evento, perguntas
    if acao == "cancelar_comanda":
        if not ctx.get("comanda"):
            return 0, None, perguntas
        status, evento = aplicar_pedido(app, token, {"kind": "ticket_delete", "ticket_id": ctx["comanda"]}, None, perguntas)
        return status, evento, perguntas
    raise SystemExit("passo desconhecido")


def cenario(app, token, banco, sonda):
    """Passos em sequência na mesma cópia descartável; cada um é desfeito (Desfazer) e refeito antes do seguinte."""
    ctx = {"turno": sonda["turno"], "origem": sonda["origem"], "dia": sonda["dia"]}
    inicio = fatos_sonda(banco)
    ctx["antes_do_turno"] = [i for i in do_trabalho(inicio, ctx, ("pending", "scheduled", "received")) if inicio["lancamentos"][i]["turno"] != ctx["turno"]]
    ctx["inicio"] = set(inicio["lancamentos"])
    dia = sonda["relogio"][:10]
    passos = []
    for passo in sonda["passos"]:
        antes = fatos_sonda(banco)
        mensal_antes = mensal(app, token)
        status, evento, perguntas = passo_cenario(app, token, banco, passo, ctx, dia)
        if status is None:  # sem o a receber para receber (o trabalho já estava recebido): o resto do cenário não se aplica
            passos.append({"acao": passo["acao"], "status": None, "nao_aplicavel": True, "antes": antes, "depois": antes})
            break
        registro = {"acao": passo["acao"], "status": status, "perguntas": len(perguntas), "evento": bool(evento), "antes": antes,
                    "mensal_antes": mensal_antes, "mensal_depois": mensal(app, token),
                    "depois": fatos_sonda(banco), "valor_recebido": ctx.get("valor_recebido") if passo["acao"] == "receber_valor" else None,
                    "alvo": ctx.get("alvo") if passo["acao"] == "receber_valor" else None, "comanda": ctx.get("comanda"),
                    "cancelado": ctx.get("cancelado") if passo["acao"] == "cancelar" else None, "qual": passo.get("qual"),
                    "editado": ctx.get("editado") if passo["acao"] == "editar" else None,
                    "valor_editado": ctx.get("valor_editado") if passo["acao"] == "editar" else None}
        if passo["acao"] == "receber_tudo":
            registro["alvo"] = ctx.get("alvo")
        if status == 200 and evento:
            desfazer, _ = pedir(app, "POST", "/api/action", {"action": "undo", "event_id": evento, "request_key": "homologar-" + secrets.token_hex(8)}, token)
            registro.update(desfazer=desfazer, desfeito=fatos_sonda(banco))
            if desfazer == 200:
                refazer, _, _ = passo_cenario(app, token, banco, passo, ctx, dia)
                registro.update(refazer=refazer, refeito=fatos_sonda(banco), comanda=ctx.get("comanda"), mensal_refeito=mensal(app, token))
        passos.append(registro)
        if status != 200:
            break
    return passos


def sondar():
    """Cada sonda numa cópia descartável de ``banco_sondas`` (a cópia antes ou depois da candidata). Nada volta para a cópia
    principal."""
    fixar(args["relogio"])
    carregar("domain", "cloud_app")
    import cloud_app
    base = Path(args["pasta_sondas"])
    dados = Path(args["dados"])
    origem = Path(args["banco_sondas"])
    respostas = []
    acesso = None  # banco de acesso com a sessão do primeiro login: as outras cópias reaproveitam essa sessão (o login custa)
    for i, sonda in enumerate(args["sondas"]):
        pasta = base / ("sonda-" + secrets.token_hex(6))
        pasta.mkdir(mode=0o700)
        try:
            copiar_banco(origem, pasta / "metas.sqlite3")
            for nome in ("config.json", "owner-auth.json"):
                shutil.copy2(str(dados / nome), str(pasta / nome))
            if sonda["tipo"] in ("recusa", "aceite"):
                # Sem turno aberto na cópia descartável: a recusa ou o aceite são do trabalho, não do turno que já está aberto.
                with sqlite3.connect(str(pasta / "metas.sqlite3")) as db:
                    db.execute("UPDATE shifts SET status='closed',ended_at=started_at WHERE status='open'")
            fixar(sonda["relogio"])
            antes = fatos_sonda(pasta / "metas.sqlite3")
            if acesso:
                shutil.copy2(str(acesso[0]), str(pasta / "access.sqlite3"))
            elif (dados / "access.sqlite3").is_file():
                # O acesso da cópia (com o usuário fictício, nas versões com e-mail): o primeiro login entra por ele.
                shutil.copy2(str(dados / "access.sqlite3"), str(pasta / "access.sqlite3"))
            app = cloud_app.create_app(pasta, args["origem"])
            if acesso:
                token = acesso[1]
            else:
                token = sessao(app)
                acesso = (base / ("acesso-" + secrets.token_hex(4) + ".sqlite3"), token)
                shutil.copy2(str(pasta / "access.sqlite3"), str(acesso[0]))
            pre = {}
            if sonda["tipo"] == "formulario":
                # Primeiro o encerramento do turno (como a sonda de encerrar), depois o formulário: o "antes" é o banco já encerrado.
                base_ids = sorted(antes["lancamentos"])
                if sonda.get("encerrar"):
                    status, pre_perguntas, _ = executar(app, token, sonda["encerrar"], sonda["relogio"][:10])
                    pre = {"encerrou": status, "perguntas_encerrar": len(pre_perguntas)}
                pre["ids_base"] = base_ids  # os lançamentos criados no encerramento têm outro id em cada cópia
                antes = fatos_sonda(pasta / "metas.sqlite3")
                linhas = antes["lancamentos"]
                if sonda.get("alvo"):  # alvo escolhido pela base (o programado do trabalho feito)
                    alvos = [(0, sonda["alvo"])] if linhas.get(sonda["alvo"], {}).get("situacao") == sonda.get("situacao_alvo") else []
                else:  # o lançamento do turno: o a receber, se houver
                    alvos = sorted((r["situacao"] != "pending", i) for i, r in linhas.items() if r["turno"] == sonda["turno"] and r["situacao"] != "cancelled")
                alvo = alvos[0][1] if alvos else None
                do_alvo = linhas[alvo]["valor"] if alvo else 0
                valor = {"igual": do_alvo, "menor": do_alvo - 1000 if do_alvo > 2000 else do_alvo // 2, "maior": do_alvo + 1000}.get(sonda["variante"], do_alvo)
                sonda = dict(sonda, alvo=alvo, valor=valor, valor_alvo=do_alvo)
                pre["titular"] = bool(alvo)
                # Recebimento parcial ou maior só vale sobre um a receber (o recebido continua como está, sem pergunta nova a conferir).
                pre["aplicavel"] = bool(alvo) and (sonda["variante"] in ("igual", "programado") or linhas[alvo]["situacao"] == "pending")
                pre["alvo"] = alvo
            elif sonda["tipo"] in ("meta", "cenario", "acordo", "horas", "horas_base", "horas_turno"):
                sonda = dict(sonda, pasta=str(pasta))
            if pre.get("encerrou", 200) != 200 or pre.get("titular") is False or pre.get("aplicavel") is False:
                status, perguntas, extra = 0, [], {}
            else:
                status, perguntas, extra = executar(app, token, sonda, sonda["relogio"][:10])
            if status >= 500 and disco_cheio(pasta, pasta / "metas.sqlite3"):
                raise OSError(errno.ENOSPC, "sem espaço")
            depois = fatos_sonda(pasta / "metas.sqlite3")
            resposta = {"aceito": status == 200, "status": status, "perguntas": perguntas, "antes": antes, "depois": depois, **pre, **extra}
            if sonda["tipo"] == "formulario":
                resposta["valor"] = sonda["valor"]
                resposta["data"] = sonda["data"]
            if sonda["tipo"] in ("cenario", "encerrar") and status == 200:
                # Meus trabalhos e ganhos (#29) depois do turno encerrado e dos passos do cenário: trabalhos com várias linhas e tempo.
                resposta["ganhos"] = conferir_ganhos(app, token, json.loads(pedir(app, "GET", "/api/state", token=token)[1]))
            if sonda["tipo"] == "encerrar" and status == 200:
                estado = json.loads(pedir(app, "GET", "/api/state", token=token)[1])
                linha = next((r for r in estado.get("ledger", []) if r.get("shift_id") == sonda["turno"]), None)
                detalhe = (linha or {}).get("shift_detail") or {}
                resposta["detalhe"] = {k: detalhe.get(k) for k in ("total_cents", "hourly_cents", "commission_cents", "fixed_cents", "minutes", "sales_cents")}
            respostas.append(resposta)
        finally:
            shutil.rmtree(str(pasta), ignore_errors=True)
    if acesso:
        Path(acesso[0]).unlink(missing_ok=True)
    result["sondas"] = respostas


def sem_espaco(error):
    return (isinstance(error, OSError) and error.errno == errno.ENOSPC) or (isinstance(error, sqlite3.OperationalError) and "full" in str(error))


try:
    sys.path.insert(0, str(tree))
    {"abrir": abrir, "sondar": sondar, "criar_usuario": criar_usuario}[args["acao"]]()
    result["ok"] = True
except BaseException as error:  # o tipo basta: a mensagem pode trazer valores ou nomes
    result["erro"] = "sem_espaco" if sem_espaco(error) else type(error).__name__
    if os.environ.get("HOMOLOGAR_DEPURAR"):  # só para quem desenvolve o verificador, com a base fictícia: o rastro vai para um arquivo
        import traceback
        Path(os.environ["HOMOLOGAR_DEPURAR"]).write_text(traceback.format_exc())
finally:
    saida = Path(args["saida"])
    saida.write_text(json.dumps(result))
    saida.chmod(0o600)
'''


# --------------------------------------------------------------------------------------------------------------------
# Preparação: pasta própria, cópia do banco e das versões.
# --------------------------------------------------------------------------------------------------------------------
def code_folder(path, role):
    path = Path(path).expanduser().resolve()
    for candidate in (path / 'payload', path):
        if (candidate / 'wsgi.py').is_file() and (candidate / 'cloud_app.py').is_file() and (candidate / 'static').is_dir():
            return candidate
    raise HomologacaoError(f'{role}: {path} não tem o código da aplicação (wsgi.py, cloud_app.py e static/, ou payload/ do pacote).')


def data_source(path):
    path = Path(path).expanduser().resolve()
    database = path if path.is_file() else path / 'metas.sqlite3'
    if not database.is_file():
        raise HomologacaoError(f'--dados: não encontrei metas.sqlite3 em {path}.')
    config = database.parent / 'config.json'
    if not config.is_file():
        raise HomologacaoError(f'--dados: falta config.json ao lado de {database.name}.')
    return database, config


def copy_code(source, target):
    """Só o código (arquivos .py da raiz e static/), copiado: um link levaria a wsgi.py de volta à pasta de dados real."""
    target.mkdir(mode=0o700)
    for path in source.glob('*.py'):
        if path.is_file():
            shutil.copy2(path, target / path.name)
    shutil.copytree(source / 'static', target / 'static', ignore=shutil.ignore_patterns('__pycache__'))


def backup_database(source, target):
    """Cópia pela API de backup, lendo a origem em modo somente leitura."""
    with closing(sqlite3.connect('file:' + str(source) + '?mode=ro', uri=True, timeout=30)) as origin, \
            closing(sqlite3.connect(str(target))) as copy:
        origin.backup(copy)
    target.chmod(0o600)


def database_size(database):
    return sum(p.stat().st_size for p in (database, Path(str(database) + '-wal')) if p.is_file())


def required_space(database):
    """Cópia principal, a cópia de antes da candidata, uma cópia de sonda por vez e as árvores de código: 4x o banco e 50 MB."""
    return 4 * database_size(database) + 50 * 1024 * 1024


def check_space(base, database):
    need, free = required_space(database), shutil.disk_usage(str(base)).free
    if free < need:
        raise HomologacaoError(f'Espaço livre insuficiente em {base}: a homologação precisa de cerca de {need // 2**20 + 1} MB e há '
                               f'{free // 2**20} MB. Nada foi testado. Libere espaço ou use --trabalho com outra pasta.')


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


def stale_copies(base, out):
    """Cópias deixadas por uma homologação morta (o processo dono não existe mais): apagadas, com aviso."""
    removed, busy = 0, 0
    for folder in base.glob(PREFIX + '*'):
        found = re.fullmatch(re.escape(PREFIX) + r'(\d+)-.*', folder.name)
        if not folder.is_dir() or not found:
            continue
        if alive(int(found.group(1))):
            busy += 1
            continue
        shutil.rmtree(folder, ignore_errors=True)
        removed += not folder.exists()
    if removed:
        out(f'Aviso: {removed} cópia(s) deixada(s) por uma homologação interrompida foram apagadas de {base}.')
    if busy:
        out(f'Aviso: há {busy} outra(s) homologação(ões) em andamento em {base}.')


def prepare(work, database, config, published, candidate):
    data = work / 'dados'
    data.mkdir(mode=0o700)
    backup_database(database, data / 'metas.sqlite3')
    shutil.copy2(config, data / 'config.json')
    (data / 'deployment.json').write_text(json.dumps({'origin': ORIGIN}))
    # Acesso fictício: senha gerada agora, que só vale nesta cópia (o hash real não é lido nem copiado). As versões entram com
    # ela pelo login, como a tela faz.
    password = secrets.token_urlsafe(24)
    salt = secrets.token_bytes(16)
    (data / 'owner-auth.json').write_text(json.dumps({'salt': salt.hex(), 'iterations': 600000, 'password_hash': hashlib.pbkdf2_hmac(
        'sha256', password.encode(), salt, 600000).hex()}))
    root_config = published.parent / 'config.json' if published.name == 'payload' else published / 'config.json'
    trees = {}
    for name, source in (('publicada', published), ('candidata', candidate)):
        tree = work / name
        copy_code(source, tree)
        shutil.copy2(root_config if root_config.is_file() else config, tree / 'config.json')
        (tree / 'data').symlink_to(data, target_is_directory=True)
        trees[name] = tree
    return data, trees, password


def run_child(work, tree, data, action, extra, limit):
    token = secrets.token_hex(4)
    output = work / f'{action}-{tree.name}-{token}.json'
    arguments_file = work / f'args-{action}-{tree.name}-{token}.json'
    arguments = {'arvore': str(tree), 'dados': str(data), 'acao': action, 'saida': str(output), 'cookie': SESSION_COOKIE,
                 'origem': ORIGIN, 'pai': os.getpid(), 'estaticos_do_painel': PANEL_FILES, **extra}
    arguments_file.touch(mode=0o600)
    arguments_file.write_text(json.dumps(arguments))
    env = {k: v for k, v in os.environ.items() if not k.startswith(('OPENAI_', 'META_AI_', 'PYTHON'))}
    started = time.monotonic()
    # Grupo de processos próprio: o filho não recebe o Ctrl+C do console (quem decide é o verificador) e, em qualquer saída
    # daqui (fim, prazo, sinal), o grupo inteiro é encerrado e esperado antes de seguir.
    process = subprocess.Popen([sys.executable, '-I', '-B', '-c', CHILD, str(arguments_file)], cwd=str(tree), env=env,
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    timed_out = False
    try:
        process.wait(timeout=limit)
    except subprocess.TimeoutExpired:
        timed_out = True
    finally:
        if process.poll() is None:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except OSError:
                process.kill()
        process.wait()
        arguments_file.unlink(missing_ok=True)
    if timed_out:
        output.unlink(missing_ok=True)
        return {'ok': False, 'erro': f'tempo esgotado ({limit} s)', 'parede': time.monotonic() - started}
    try:
        result = json.loads(output.read_text())
    except (OSError, ValueError):
        result = {'ok': False, 'erro': 'sem resposta'}
    finally:
        output.unlink(missing_ok=True)
    result['parede'] = time.monotonic() - started
    return result


# --------------------------------------------------------------------------------------------------------------------
# Fatos lidos direto do banco pela homologação (somente leitura).
# --------------------------------------------------------------------------------------------------------------------
def _digest(rows):
    digest = hashlib.sha256()
    for row in rows:
        digest.update(json.dumps(list(row), ensure_ascii=False, default=str).encode())
        digest.update(b'\n')
    return digest.hexdigest()


def place_key(name):
    """Mesma comparação de nomes de cliente da aplicação (operations.place_key)."""
    text = unicodedata.normalize('NFKD', str(name or '').casefold())
    return ' '.join(''.join(ch for ch in text if not unicodedata.combining(ch)).split())


def schema_definition(db):
    """Definição de cada tabela (colunas com tipo, NOT NULL, padrão e chave; índices, inclusive os automáticos de PRIMARY KEY e
    UNIQUE, com UNIQUE, origem, parcial, colunas e SQL; chaves estrangeiras) e os gatilhos e visões com o SQL."""
    tables = {}
    for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall():
        columns = {r[1]: [r[2], r[3], r[4], r[5]] for r in db.execute(f'PRAGMA table_info("{name}")')}
        indexes = {}
        for r in db.execute(f'PRAGMA index_list("{name}")').fetchall():
            cols = [c[2] for c in db.execute(f'PRAGMA index_info("{r[1]}")')]
            sql = db.execute("SELECT sql FROM sqlite_master WHERE type='index' AND name=?", (r[1],)).fetchone()
            indexes[r[1]] = [r[2], r[3], r[4], cols, (sql[0] if sql else None)]
        fks = sorted(json.dumps(list(r[2:5]), default=str) for r in db.execute(f'PRAGMA foreign_key_list("{name}")'))
        tables[name] = {'colunas': columns, 'indices': indexes, 'fks': fks}
    objects = {f'{r[0]}:{r[1]}': [r[2], r[3]] for r in db.execute("SELECT type,name,tbl_name,sql FROM sqlite_master WHERE type IN ('trigger','view')")}
    return {'tabelas': tables, 'objetos': objects}


def schema_changes(before, after, approved=None, financial=(), strict=False):
    """O que a abertura mudou no esquema. Acréscimos (tabela, coluna, índice fora das tabelas financeiras) passam; qualquer
    remoção ou alteração do que existia reprova, e gatilho, visão ou índice numa tabela financeira novos só passam declarados."""
    out = {'removidos': 0, 'alterados': 0, 'nao_declarados': 0, 'declarados': 0, 'acrescimos': 0}
    for name, table in before['tabelas'].items():
        later = after['tabelas'].get(name)
        if later is None:
            out['removidos'] += 1
            continue
        for column, definition in table['colunas'].items():
            if column not in later['colunas']:
                out['removidos'] += 1
            elif later['colunas'][column] != definition:
                out['alterados'] += 1
        for column in set(later['colunas']) - set(table['colunas']):
            if not strict:
                out['acrescimos'] += 1
            elif approved is not None and approved.allows('esquema.coluna_nova', f'{name}.{column}', novas=True):
                out['declarados'] += 1
            else:
                out['nao_declarados'] += 1
        for index, definition in table['indices'].items():
            if index not in later['indices']:
                out['removidos'] += 1
            elif later['indices'][index] != definition:
                out['alterados'] += 1
        for index in set(later['indices']) - set(table['indices']):
            if (name in financial or strict) and not index.startswith('sqlite_autoindex'):
                if approved is not None and approved.allows('esquema.indice_financeiro', index, novas=strict):
                    out['declarados'] += 1
                else:
                    out['nao_declarados'] += 1
            elif strict:
                out['nao_declarados'] += 1  # índice automático novo numa tabela que já existia: UNIQUE ou chave nova
            else:
                out['acrescimos'] += 1
        out['removidos'] += len(set(table['fks']) - set(later['fks']))
    for name in set(after['tabelas']) - set(before['tabelas']):
        # Tabela nova: na troca para a candidata, só a declarada (com os índices e chaves dela).
        if not strict:
            out['acrescimos'] += 1
        elif approved is not None and approved.allows('esquema.tabela_nova', name, novas=True):
            out['declarados'] += 1
        else:
            out['nao_declarados'] += 1
    for key, definition in before['objetos'].items():
        if key not in after['objetos']:
            out['removidos'] += 1
        elif after['objetos'][key] != definition:
            out['alterados'] += 1
    for key in set(after['objetos']) - set(before['objetos']):
        kind, name = key.split(':', 1)
        if approved is not None and approved.allows('esquema.gatilho' if kind == 'trigger' else 'esquema.visao', name, novas=strict):
            out['declarados'] += 1
        else:
            out['nao_declarados'] += 1
    return out


def schema_text(changes):
    return (f'esquema: {changes["removidos"]} objeto(s) removido(s), {changes["alterados"]} alterado(s) (colunas, índices, UNIQUE, '
            f'gatilhos ou visões), {changes["nao_declarados"]} objeto(s) novo(s) não declarado(s) (tabela, coluna, índice, gatilho ou visão), '
            f'{changes["declarados"]} declarado(s), {changes["acrescimos"]} acréscimo(s)')


def read_facts(database):
    with closing(sqlite3.connect('file:' + str(database) + '?mode=ro', uri=True, timeout=30)) as db:
        db.row_factory = sqlite3.Row
        names = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        integrity = db.execute('PRAGMA integrity_check').fetchone()[0]
        foreign = len(db.execute('PRAGMA foreign_key_check').fetchall())

        def table_rows(table):
            columns = [r[1] for r in db.execute(f'PRAGMA table_info("{table}")')]
            listed = ', '.join('"' + c + '"' for c in columns)
            return {'colunas': columns, 'linhas': [dict(zip(columns, row)) for row in db.execute(f'SELECT {listed} FROM "{table}"')]}

        financial = {table: table_rows(table) for table in FINANCIAL_TABLES if table in names}
        others = {table: table_rows(table) for table in OTHER_TABLES if table in names}
        # As demais tabelas (por exemplo, as criadas por uma migração já publicada): o conteúdo, para a migração herdada ser
        # conferida linha a linha na troca e na reversão.
        extras = {table: table_rows(table) for table in sorted(names)
                  if not table.startswith('sqlite_') and table not in FINANCIAL_TABLES and table not in OTHER_TABLES}
        definition = schema_definition(db)
        terms = {r['entry_id']: [r['mode'], r['rate_cents'], r['minutes'], r['workplace_id']] for r in db.execute('SELECT * FROM entry_terms')} if 'entry_terms' in names else {}
        kinds = {r['key'].split(':', 1)[1]: r['value'] for r in db.execute("SELECT key,value FROM meta WHERE key LIKE 'income_category:%'")}
        overrides = {r['entry_id']: r['status_override'] for r in db.execute('SELECT * FROM entry_versions')} if 'entry_versions' in names else {}
        work = {r['entry_id']: r['work_on'] for r in db.execute('SELECT * FROM job_dates')} if 'job_dates' in names else {}
        ledger = {}
        for r in db.execute('SELECT * FROM ledger'):
            ledger[r['id']] = {'valor': r['amount_cents'], 'prevista': r['due_on'], 'forma': terms.get(r['id']), 'tipo': kinds.get(r['id']),
                               'situacao': overrides.get(r['id']) or r['status'], 'recebido_em': r['received_on'], 'trabalho': work.get(r['id']),
                               'turno': r['shift_id'], 'criado': r['created_at'], 'origem': r['source']}
        agenda = {r['id']: json.loads(r['payload']) for r in db.execute('SELECT * FROM agenda')} if 'agenda' in names else {}
        workplaces = {r['id']: dict(r) for r in db.execute('SELECT * FROM workplaces')} if 'workplaces' in names else {}
        open_shifts = {}
        for r in db.execute("SELECT * FROM shifts WHERE status='open'"):
            link = db.execute('SELECT agenda_id FROM shift_agenda WHERE shift_id=?', (r['id'],)).fetchone() if 'shift_agenda' in names else None
            tickets = db.execute('SELECT COUNT(*),COALESCE(SUM(total_cents),0) FROM tickets WHERE shift_id=? AND id NOT IN '
                                 '(SELECT ticket_id FROM ticket_cancellations)' if 'ticket_cancellations' in names else
                                 'SELECT COUNT(*),COALESCE(SUM(total_cents),0) FROM tickets WHERE shift_id=?', (r['id'],)).fetchone()
            open_shifts[r['id']] = {'linha': {k: r[k] for k in r.keys()}, 'agenda': link[0] if link else None, 'comandas': list(tickets),
                                    **{k: r[k] for k in r.keys()}}
        edits = {}
        if 'action_events' in names:
            for r in db.execute("SELECT entity_id,before_json,created_at FROM action_events WHERE entity='workplace' AND undone=0 ORDER BY created_at"):
                edits.setdefault(r['entity_id'], []).append((r['created_at'], r['before_json']))
    with closing(sqlite3.connect('file:' + str(database) + '?mode=ro', uri=True, timeout=30)) as db:
        counts = {name: db.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0] for name in sorted(names) if not name.startswith('sqlite_')}
    return {'integridade': integrity, 'chaves_estrangeiras': foreign, 'financeiro': financial, 'outros': others, 'definicao': definition,
            'lancamentos': ledger, 'agenda': agenda, 'clientes': workplaces, 'turnos_abertos': open_shifts,
            'mudancas_de_forma': edits, 'contagens': counts, 'outras_tabelas': extras}


def expected_mode(facts, job):
    """Forma do trabalho pela regra da #45, decidida pelos dados: condições gravadas do lançamento ligado; sem elas, a forma do
    cliente quando o lançamento nasceu (antes da primeira troca de forma posterior); sem lançamento, o cadastro atual."""
    entry = facts['lancamentos'].get(job.get('entry_id')) if job.get('entry_id') else None
    if entry and entry['forma']:
        return entry['forma'][0]
    place = facts['clientes'].get(job.get('workplace_id'))
    if not place:
        return None
    if entry:
        for moment, before in facts['mudancas_de_forma'].get(place['id'], []):
            if moment > (entry['criado'] or ''):
                try:
                    return json.loads(before).get('mode') or place['mode']
                except (TypeError, ValueError):
                    return place['mode']
    return place['mode']


def _cents_text(cents, comma=False):
    if not isinstance(cents, int) or cents <= 0:
        return ''
    return f'{cents // 100}{"," if comma else "."}{cents % 100:02d}'


def reused_entry(facts, shift):
    """Lançamento que a tela manda reaproveitar ao encerrar o turno aberto (como MetaPresentation.shiftReuseEntry, #45): o do
    trabalho ligado ao turno; sem vínculo, o do trabalho confirmado do mesmo cliente e dia, na mesma forma; sem agenda, o
    lançamento em aberto do mesmo cliente e dia que nenhuma agenda usa. Devolve o id ou None."""
    day = str(shift['started_at'])[:10]
    mode = 'fixed' if shift['fixed_cents'] and not shift['rate_cents'] else 'hourly'
    ledger = facts['lancamentos']

    def open_entry(ident):
        return ident if ident and ident in ledger and ledger[ident]['situacao'] in ('scheduled', 'pending') else None

    def paid_before(ident):
        """Recebido até o dia do trabalho e ainda sem turno: pago antes do trabalho, é o mesmo trabalho."""
        row = ledger.get(ident) if ident else None
        return ident if row and row['situacao'] == 'received' and not row['turno'] and (row['recebido_em'] or '9999') <= day else None

    same_place = lambda job: job.get('date') == day and place_key(job.get('place')) == place_key(shift['source'])
    if shift['agenda']:
        jobs = [job for ident, job in facts['agenda'].items() if ident == shift['agenda']]
    else:
        jobs = [job for job in facts['agenda'].values() if job.get('state') == 'confirmed' and same_place(job)
                and (not job.get('entry_id') or (expected_mode(facts, job) or mode) == mode)]
    for job in jobs:
        if open_entry(job.get('entry_id')) or paid_before(job.get('entry_id')):
            return job['entry_id']
    # Trabalho com lançamento que não serve (cancelado, por exemplo): o turno é trabalho novo. Sem lançamento, o que foi lançado
    # do mesmo cliente e dia (por exemplo, pago durante o turno) é o mesmo trabalho.
    if any(job.get('entry_id') for job in jobs):
        return None
    # Sem trabalho confirmado: o trabalho do mesmo cliente e dia já pago antes (agenda concluída pelo recebimento).
    for job in facts['agenda'].values():
        if job.get('state') == 'worked' and same_place(job) and paid_before(job.get('entry_id')):
            return job['entry_id']
    linked = {job.get('entry_id') for job in facts['agenda'].values() if job.get('entry_id')}
    for ident, row in sorted(ledger.items(), key=lambda item: (item[1]['criado'] or '', item[0])):
        if not row['turno'] and (open_entry(ident) or paid_before(ident)) and row['trabalho'] == day \
                and place_key(row['origem']) == place_key(shift['source']) and ident not in linked:
            return ident
    return None


# --------------------------------------------------------------------------------------------------------------------
# Regras. Cada uma devolve (aprovada, linhas); as linhas só têm contagens e nomes de regras ou de campos.
# --------------------------------------------------------------------------------------------------------------------
def rule_opening(openings, facts):
    lines = []
    base = facts[0]['chaves_estrangeiras']
    bad = sum(1 for f in facts if f['integridade'] != 'ok')
    worse = sum(1 for f in facts[1:] if f['chaves_estrangeiras'] > base)
    failed = [name for name, result in openings if not result.get('ok')]
    unhealthy = [name for name, result in openings if result.get('ok') and 'health' in result and not result.get('health')]
    lines.append(f'{len(facts)} leituras do banco: {bad} sem integridade; {worse} com chave estrangeira quebrada a mais que a cópia original')
    lines.append(f'{len(openings)} execuções das versões: {len(failed)} não subiram ou não terminaram, {len(unhealthy)} sem /health')
    for name, result in openings:
        if not result.get('ok'):
            lines.append(f'  - {name}: não subiu ({result.get("erro") or "erro"})')
    times = dict((name, result.get('tempo')) for name, result in openings if result.get('tempo') is not None)
    slow = False
    if 'publicada' in times and 'candidata' in times:
        slow = times['candidata'] > SLOW_FACTOR * times['publicada'] + SLOW_MARGIN
        lines.append(f'tempo de abertura: publicada {times["publicada"]:.1f} s, candidata {times["candidata"]:.1f} s'
                     + (f' (MAIS LENTA que {SLOW_FACTOR}x a publicada + {SLOW_MARGIN:.0f} s)' if slow else ''))
    return not (bad or worse or failed or unhealthy or slow), lines


def read_access_schema(path):
    """Esquema do banco de acesso (sessões e tentativas de login) da cópia, ou None antes de a aplicação criá-lo."""
    if not path.is_file():
        return None
    with closing(sqlite3.connect('file:' + str(path) + '?mode=ro', uri=True, timeout=30)) as db:
        return schema_definition(db)


def read_access_rows(path):
    """Sessões e aparelhos do acesso da cópia ({tabela: {digest: expires}}), para conferir que nenhuma abertura os apaga."""
    if not path.is_file():
        return None
    with closing(sqlite3.connect('file:' + str(path) + '?mode=ro', uri=True, timeout=30)) as db:
        names = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        return {table: dict(db.execute(f'SELECT digest,expires FROM {table}').fetchall()) if table in names else {}
                for table in ('sessions', 'devices')}


def access_schema_changes(before, after, approved):
    """Mudanças no esquema do acesso entre duas aberturas: o que existia não pode sumir nem mudar (``schema_changes``); tabela
    nova e índice novo (fora os automáticos de uma tabela nova) só declarados (acesso.tabela_nova, acesso.indice_novo); gatilho
    e visão novos, nunca. Devolve (removidos, alterados, não declarados, declarados)."""
    base = schema_changes(before, after)
    undeclared, declared = base['nao_declarados'], 0
    for name in set(after['tabelas']) - set(before['tabelas']):
        if approved is not None and approved.allows('acesso.tabela_nova', name, novas=True):
            declared += 1
        else:
            undeclared += 1
        for index in after['tabelas'][name]['indices']:
            if index.startswith('sqlite_autoindex'):
                continue
            if approved is not None and approved.allows('acesso.indice_novo', index, novas=True):
                declared += 1
            else:
                undeclared += 1
    for name in set(before['tabelas']) & set(after['tabelas']):
        for index in set(after['tabelas'][name]['indices']) - set(before['tabelas'][name]['indices']):
            if not index.startswith('sqlite_autoindex') and approved is not None and approved.allows('acesso.indice_novo', index, novas=True):
                declared += 1
            else:
                undeclared += 1
    for name in set(after['tabelas']) & set(before['tabelas']):
        undeclared += len(set(after['tabelas'][name]['colunas']) - set(before['tabelas'][name]['colunas']))
    return base['removidos'], base['alterados'], undeclared, declared


EMAIL_RULES = {'mensagem_unica': 'senha errada e e-mail inexistente com respostas diferentes',
               'maiusculas_e_espacos': 'o e-mail com maiúsculas e espaços nas pontas não entrou',
               'sem_limite_por_email': 'há limite por e-mail: erros de terceiros com o e-mail do dono (de um endereço ou de vários, '
                                       'abaixo do global) impediram o dono de entrar de outro endereço (decisão do dono de '
                                       '28/12/2026: sem limite por e-mail até a #79)',
               'aparelho_isento': 'o aparelho conhecido não ficou isento do global cheio',
               'sem_aparelho_bloqueado': 'sem o aparelho conhecido, o global cheio não bloqueou'}


def rule_access(openings, access_schemas, approved=None, access_rows=None, user_at=(), email_trees=()):
    lines, ok, checked = [], True, 0
    email_checked = 0
    for name, result in openings:
        access = result.get('acesso')
        if not access:
            continue
        checked += 1
        problems = []
        if access['estado'] != 401 or access['vazou']:
            problems.append(f'/api/state sem sessão respondeu {access["estado"]}{" COM dados" if access["vazou"] else ""}')
        if access['envio'] != 401:
            problems.append(f'envio sem sessão respondeu {access["envio"]}')
        if access['estaticos']:
            problems.append(f'{access["estaticos"]} arquivo(s) do painel entregue(s) sem sessão')
        if access['senha_errada'] == 200 or access['entrou_com_errada']:
            problems.append('entrou com a senha errada')
        if access['senha_certa'] != 200 or not access['entrou']:
            problems.append(f'o dono não conseguiu entrar com a senha certa (respondeu {access["senha_certa"]})')
        if 'regras_email' in access:
            # Versão com e-mail (#80): mudança declarada, só a senha recusada e as regras do e-mail conferidas.
            email_checked += 1
            # Com a publicada sem e-mail, é mudança desta candidata e só passa declarada; com a publicada já com e-mail, é o
            # comportamento dela.
            if 'publicada' not in email_trees and (approved is None or not approved.allows('acesso.entrada_com_email')):
                problems.append('entrada com e-mail sem a mudança declarada (acesso.entrada_com_email)')
            if access.get('so_senha') == 200 or access.get('entrou_so_com_senha'):
                problems.append('entrou só com a senha, sem o e-mail')
            for key, message in EMAIL_RULES.items():
                if not (access['regras_email'] or {}).get(key):
                    problems.append(message)
        ok = ok and not problems
        for problem in problems:
            lines.append(f'  - {name}: {problem}')
    lines.insert(0, f'{checked} aberturas conferidas: sem sessão, 401 sem dados, envio recusado e arquivos do painel fechados; '
                    'senha errada recusada e senha certa entrando' + (f'; {email_checked} com e-mail: só a senha recusada, mensagem '
                    'única, e-mail com maiúsculas e espaços, sem limite por e-mail e isenção do aparelho conhecido' if email_checked else ''))
    known = [schema for schema in access_schemas if schema is not None]
    if user_at:
        lines.append(f'usuário fictício ({FICTITIOUS_EMAIL}) criado no acesso da cópia depois de {user_at[0]} abertura(s), para '
                     + ', '.join(sorted(email_trees)))
    changes = [access_schema_changes(a, b, approved) for a, b in zip(known, known[1:])]
    removed, altered, undeclared, declared = (sum(c[i] for c in changes) for i in range(4))
    ok = ok and not (removed or altered or undeclared) and len(known) == len(access_schemas)
    lines.append(f'banco de acesso: {removed} objeto(s) removido(s), {altered} alterado(s), {undeclared} novo(s) não declarado(s) '
                 f'(tabela, coluna, índice, gatilho ou visão) e {declared} declarado(s) entre as aberturas')
    rows = [r for r in (access_rows or []) if r is not None]
    now = time.time()
    lost = sum(1 for a, b in zip(rows, rows[1:]) for table in ('sessions', 'devices')
               for digest, expires in a[table].items() if digest not in b[table] and expires > now)
    if access_rows:
        ok = ok and not lost and len(rows) == len(access_rows)
        lines.append(f'sessões e aparelhos vigentes que sumiram entre as aberturas: {lost}')
    return ok and checked >= 3, lines


def compare_totals(a, b):
    keys = sorted(set(a['totais']) & set(b['totais']))
    different = [k for k in keys if a['totais'][k] != b['totais'][k]]
    missing = sorted(set(a['totais']) - set(b['totais']))
    waiting = a['esperando'] != b['esperando']
    return keys, different, missing, waiting


REPORT_FIELDS = ('received_cents', 'pending_cents', 'scheduled_cents', 'mapped_cents', 'count', 'undated_cents')


def report_undated_moves(a, b, different):
    """Mudança declarada relatorio.trabalho_valores_sem_dia (#29 e #59): na visão por dia do trabalho, um valor sem dia exato passa
    a entrar só no período do mês dele. Aceita SÓ as diferenças que isso explica, período a período:
    - com os valores sem dia: cada total (recebido, a receber, programado, mapeado, quantidade, sem dia) muda exatamente o que muda
      o mesmo total da lista dos sem dia; ou seja, só linhas sem dia entram ou saem;
    - sem os valores sem dia: os totais ficam iguais (um valor COM dia que mudasse apareceria aqui) e a lista dos sem dia muda
      igual à da visão com eles;
    - a lista por cliente da visão com os sem dia, só quando o período passou nas duas conferências.
    Devolve as chaves aceitas (uma ocorrência da mudança por chave)."""
    def value(totals, key):
        found = totals.get(key)
        return found if isinstance(found, int) else 0

    accepted = []
    periods = sorted({k.split('|work|', 1)[0] for k in different if '|work|' in k and k.startswith('relatorio[')})
    for period in periods:
        com, sem = period + '|work|com sem dia]', period + '|work|sem sem dia]'
        delta = lambda totals_key: value(b, totals_key) - value(a, totals_key)
        consistent = all(delta(f'{com}.totals.{f}') == delta(f'{com}.undated.{f}') for f in REPORT_FIELDS)
        dated_same = all(value(a, f'{sem}.totals.{f}') == value(b, f'{sem}.totals.{f}') for f in REPORT_FIELDS) and \
            a.get(sem + '.clientes') == b.get(sem + '.clientes')
        same_undated = all(delta(f'{com}.undated.{f}') == delta(f'{sem}.undated.{f}') for f in REPORT_FIELDS)
        if not (consistent and dated_same and same_undated):
            continue
        accepted += [k for k in different if k.startswith(com + '.') or k.startswith(sem + '.undated.')]
    return accepted


PROJECTS_IN_MONTHLY_FROM = '2027-01'   # #91: mês avaliado a partir do qual projetos contam na meta do mês (fixo aqui, de propósito)
MONTHLY_KEYS = ('monthly_received_cents', 'monthly_pending_cents', 'monthly_gap_cents')


def monthly_recount(summary):
    """Recontagem independente (#91) da meta do mês nos meses a partir do corte, só com os lançamentos do resumo: recebido pelo
    mês do recebimento (até o dia do painel e o fim do mês), programado pelo mês da data prevista; freelance e projeto, nunca
    salário. Devolve {chave do resumo: valor esperado}; meses antes do corte não entram (eles não podem mudar)."""
    totals, rows, day = summary['totais'], list((summary.get('lancamentos') or {}).values()), summary.get('dia') or ''
    counted = [r for r in rows if r.get('tipo') in ('freelance', 'project')]

    def sums(month, last):
        received = sum(r['valor'] for r in counted if r.get('situacao') == 'received' and str(r.get('recebido_em') or '')[:7] == month
                       and str(r.get('recebido_em')) <= last)
        pending = sum(r['valor'] for r in counted if r.get('situacao') in ('pending', 'scheduled') and str(r.get('prevista') or '')[:7] == month)
        return received, pending

    expected = {}
    month = str(totals.get('month') or '')
    if month >= PROJECTS_IN_MONTHLY_FROM:
        received, pending = sums(month, day)
        target = totals.get('monthly_target_cents')
        expected.update({'monthly_received_cents': received, 'monthly_pending_cents': pending,
                         'monthly_gap_cents': max(0, target - received - pending) if target else None})
    for i in range(totals.get('monthly_cycles.quantidade') or 0):
        cycle_month, end = str(totals.get(f'monthly_cycles[{i}].month') or ''), str(totals.get(f'monthly_cycles[{i}].end') or '')
        if cycle_month >= PROJECTS_IN_MONTHLY_FROM:
            received, pending = sums(cycle_month, min(day, end))
            expected.update({f'monthly_cycles[{i}].received_cents': received, f'monthly_cycles[{i}].pending_cents': pending})
    return expected


def first_month_ok(summary, value):
    """"Primeiro mês batido" das Análises (#91) a partir do corte, recontado aqui: o total é o recebido de freelances e projetos
    do mês (nunca salário), dentro do período da meta geral e até o dia do painel; alcança a meta do mês; e nenhum mês anterior,
    a partir do corte, já tinha sido batido pela mesma conta."""
    month, _, total = str(value or '').partition(':')
    if month < PROJECTS_IN_MONTHLY_FROM or not total.isdigit():
        return False
    totals, day = summary['totais'], summary.get('dia') or ''
    start = str(totals.get('goal_start') or '')
    rows = [r for r in (summary.get('lancamentos') or {}).values() if r.get('tipo') in ('freelance', 'project') and r.get('situacao') == 'received']

    def won(m):
        received = sum(r['valor'] for r in rows if str(r.get('recebido_em') or '')[:7] == m and start <= str(r.get('recebido_em')) <= day)
        goal = totals.get('monthly_goals.' + m)
        return received, isinstance(goal, int) and goal > 0 and received >= goal

    earlier = [k[len('monthly_goals.'):] for k in totals if k.startswith('monthly_goals.')]
    if any(won(m)[1] for m in earlier if PROJECTS_IN_MONTHLY_FROM <= m < month):
        return False
    received, reached = won(month)
    return reached and int(total) == received


def browser_check(a, b, declared):
    """Navegador (#91): em cada versão, o recálculo do Início igual ao servidor; entre as duas, as Análises iguais, salvo, com a
    mudança declarada, o que a regra do mês explica nos meses a partir do corte. Devolve (ok, linhas, aceitas)."""
    nav_a, nav_b = (a or {}).get('navegador') or {}, (b or {}).get('navegador') or {}
    if nav_a.get('sem_node') or nav_b.get('sem_node'):
        return True, ['navegador (recálculo e Análises em Node): SEM VERIFICAÇÃO, sem o Node nesta máquina'], []
    if nav_a.get('erro') or nav_b.get('erro'):
        return False, ['navegador (recálculo e Análises em Node): o script do painel de uma das versões falhou'], []
    parity = [f'{name}.{key}' for name, x, nav in (('primeira', a, nav_a), ('segunda', b, nav_b)) for key in MONTHLY_KEYS
              if nav.get('recalculo.' + key) != x['totais'].get(key)]
    # Valor que a primeira versão nem calcula (Análise nova, como o recebido por tipo numa publicada antiga) não é diferença;
    # o que ela calcula continua tendo de ficar igual, e sumir na segunda reprova.
    different = sorted(k for k in nav_a if nav_a.get(k) != nav_b.get(k))
    accepted = []
    if declared:
        month = str(b['totais'].get('month') or '')
        closing = str(nav_b.get('analises.closing.month') or '')
        recount = monthly_recount({**b, 'totais': {'month': closing}})  # o fechamento é o recebido do mês anterior
        for key in different:
            if key.startswith('recalculo.') and month >= PROJECTS_IN_MONTHLY_FROM:
                accepted.append(key)
            elif key == 'analises.closing.freelance_cents' and closing >= PROJECTS_IN_MONTHLY_FROM and closing == nav_a.get('analises.closing.month') \
                    and nav_b.get(key) == recount.get('monthly_received_cents'):
                accepted.append(key)
            elif key == 'conquistas.first_month' and str(nav_a.get(key) or PROJECTS_IN_MONTHLY_FROM)[:7] >= PROJECTS_IN_MONTHLY_FROM \
                    and first_month_ok(b, nav_b.get(key)):
                accepted.append(key)
    wrong = [k for k in different if k not in accepted]
    lines = [f'navegador (recálculo e Análises em Node): {len(set(nav_a) | set(nav_b))} valores, {len(different)} diferentes'
             + (f', {len(accepted)} pela meta do mês com projetos' if accepted else '')
             + f'; recálculo do Início igual ao servidor: {"sim" if not parity else "NÃO"}']
    if wrong:
        lines.append('  - diferentes no navegador: ' + ', '.join(wrong))
    if parity:
        lines.append('  - recálculo do navegador diferente do servidor: ' + ', '.join(parity))
    return not wrong and not parity, lines, accepted


def rule_totals(published, candidate, reverted, approved=None, answers=None):
    lines, ok = [], True
    for label, a, b in (('publicada x candidata', published, candidate), ('publicada x reversão', published, reverted)):
        if not a or not b:
            lines.append(f'{label}: sem comparação (uma das versões não subiu)')
            ok = False
            continue
        keys, different, missing, waiting = compare_totals(a, b)
        declared = []
        if b is candidate and approved is not None and approved.has('relatorio.trabalho_valores_sem_dia'):
            declared = report_undated_moves(a['totais'], b['totais'], different)
            for _ in declared:
                approved.allows('relatorio.trabalho_valores_sem_dia')
            different = [k for k in different if k not in declared]
        hand_wrong = []
        if b is candidate and approved is not None and approved.has('relatorio.valores_sem_dia_pelo_mes'):
            # Regra do dono (#59 e #29, para a 3.6.0): o relatório inteiro da candidata tem de bater com a conta feita aqui,
            # lançamento a lançamento; só então as diferenças dele para a publicada passam, uma a uma, pela mudança declarada.
            expected = b.get('relatorio_esperado') or {}
            report_keys = {k for k in b['totais'] if k.startswith('relatorio[')}
            hand_wrong = sorted(k for k in set(expected) | report_keys if b['totais'].get(k) != expected.get(k))
            if not expected:
                hand_wrong = ['sem a conta feita à mão (a candidata não respondeu o relatório)']
            if not hand_wrong:
                moved = [k for k in different if k.startswith('relatorio[')]
                for _ in moved:
                    approved.allows('relatorio.valores_sem_dia_pelo_mes')
                declared += moved
                different = [k for k in different if k not in moved]
        monthly_wrong, monthly_accepted = [], []
        cut_declared = b is candidate and approved is not None and approved.has('meta.mensal_projetos_desde')
        if cut_declared:
            # #91: só monthly_* do topo e dos ciclos a partir de 2027-01 podem mudar, e a candidata tem de bater com a recontagem.
            expected = monthly_recount(b) if b.get('dia') else None
            monthly_wrong = ['sem o dia do painel no resumo'] if expected is None else sorted(k for k in expected if b['totais'].get(k) != expected[k])
            if not monthly_wrong:
                monthly_accepted = [k for k in different if k in expected]
                for _ in monthly_accepted:
                    approved.allows('meta.mensal_projetos_desde')
                different = [k for k in different if k not in monthly_accepted]
        nav_ok, nav_lines, nav_accepted = browser_check(a, b, cut_declared and not monthly_wrong)
        for _ in nav_accepted:
            approved.allows('meta.mensal_projetos_desde')
        ok = ok and not different and not missing and not waiting and not hand_wrong and not monthly_wrong and nav_ok
        lines.append(f'{label}: {len(keys)} totais e situações de metas conferidos, {len(different)} diferentes'
                     + (f', {len(monthly_accepted)} pela meta do mês com projetos (recontados aqui)' if monthly_accepted else '')
                     + (f', {len(declared)} pela mudança aprovada do relatório (valores sem dia pelo mês, conferidos um a um)' if declared else '')
                     + f'; "Esperando você": {len(a["esperando"])} item(ns), {"lista diferente" if waiting else "igual"}')
        if different:
            lines.append('  - diferentes: ' + ', '.join(different))
        if missing:
            lines.append('  - ausentes na segunda: ' + ', '.join(missing))
        if hand_wrong:
            lines.append(f'  - relatório diferente da conta feita à mão pela regra do dono (#59): {len(hand_wrong)} valor(es): ' + ', '.join(hand_wrong[:20]))
        if monthly_wrong:
            lines.append('  - meta do mês diferente da recontagem (freelance e projeto a partir de 2027-01, nunca salário): ' + ', '.join(monthly_wrong))
        lines += ['  ' + line for line in nav_lines]
    if approved is not None and approved.has('relatorio.ganhos_por_trabalho'):
        found_ok, found_lines = earnings_by_job(candidate, answers)
        ok = ok and found_ok
        lines += found_lines
        if found_ok:
            approved.allows('relatorio.ganhos_por_trabalho')
    if approved is not None and approved.has('tela.registros_sem_totais_por_empresa'):
        screens = [((x or {}).get('tela') or {}) for x in (published, candidate, reverted)]
        # Herdada (entre versões): a publicada já tirou os totais; as três telas ficam sem eles e com a lista por cliente.
        inherited = approved.inherited('tela.registros_sem_totais_por_empresa')
        right = all(s.get('registros_totais') is (not inherited and i != 1) for i, s in enumerate(screens)) \
            and all(s.get('ganhos_por_cliente') is True for s in (screens if inherited else screens[1:2])) \
            and ((candidate or {}).get('ganhos') or {}).get('existe') is True
        ok = ok and right
        if right:
            approved.allows('tela.registros_sem_totais_por_empresa')
        # Em maiúsculas, o que está fora do esperado.
        shown = lambda found, expected: ('sim' if found else 'não') if bool(found) == expected else ('SIM' if found else 'NÃO')
        if inherited:
            lines.append('Registros (página do painel servida ao dono), comportamento da publicada: totais por empresa na publicada '
                         + shown(screens[0].get('registros_totais'), False) + ', na candidata ' + shown(screens[1].get('registros_totais'), False)
                         + ', na reversão ' + shown(screens[2].get('registros_totais'), False) + '; lista por cliente em Meus trabalhos e ganhos '
                         'na publicada ' + shown(screens[0].get('ganhos_por_cliente'), True) + ', na candidata '
                         + shown(screens[1].get('ganhos_por_cliente'), True) + ', na reversão ' + shown(screens[2].get('ganhos_por_cliente'), True))
        else:
            lines.append('Registros (página do painel servida ao dono): totais por empresa na publicada '
                         + shown(screens[0].get('registros_totais'), True) + ', na candidata '
                         + shown(screens[1].get('registros_totais'), False) + ', na reversão '
                         + shown(screens[2].get('registros_totais'), True) + '; lista por cliente em Meus trabalhos e ganhos na candidata: '
                         + shown(screens[1].get('ganhos_por_cliente'), True))
    return ok, lines


EARNINGS_PROBLEMS = {'status': 'consulta recusada', 'trabalho': 'com linha em trabalho diferente do retrato',
                     'tempo_por_linha': 'com tempos diferentes entre as linhas de um trabalho',
                     'tempo_do_turno': 'com trabalho de turno encerrado e outro tempo', 'dinheiro': 'com dinheiro diferente da soma das linhas ativas',
                     'contagem': 'com contagem de trabalhos errada', 'tempo_total': 'com o tempo somado diferente de uma vez por trabalho',
                     'media': 'com a média por hora diferente de dinheiro ÷ tempo', 'relatorio': 'com totais diferentes do relatório do período (#59)',
                     'planilha': 'planilha(s) com a duração somada ou o tempo do Resumo diferente do tempo do relatório'}


def earnings_by_job(candidate, answers):
    """Meus trabalhos e ganhos (#29), mudança declarada: a conferência feita pela candidata (conferir_ganhos) na cópia e depois de
    cada encerramento e cenário (trabalhos com várias linhas e tempo de turno). Exige a área e nenhum erro."""
    found = [((candidate or {}).get('ganhos'))] + [(a or {}).get('ganhos') for a in (answers or [])]
    found = [g for g in found if g]
    if not found or not found[0].get('existe'):
        return False, ['Meus trabalhos e ganhos (#29): a candidata não tem a consulta (/api/earnings), declarada em mudancas_aprovadas.json']
    total = {key: sum(g['erros'][key] for g in found if g.get('existe')) for key in EARNINGS_PROBLEMS}
    count = lambda key: sum(g.get(key, 0) for g in found if g.get('existe'))
    line = (f'Meus trabalhos e ganhos (#29), conta por trabalho: {count("consultas")} consulta(s) (na cópia e depois de {len(found) - 1} '
            f'encerramento(s) e cenário(s)); {count("trabalhos")} trabalho(s) vistos, {count("varias_linhas")} com mais de uma linha ativa, '
            f'{count("com_tempo")} com tempo, {count("varias_com_tempo")} com tempo e mais de uma linha, {count("com_turno")} com turno encerrado, '
            f'{count("planilhas")} planilha(s) conferida(s); '
            + '; '.join(f'{total[key]} {text}' for key, text in EARNINGS_PROBLEMS.items()))
    return not any(total.values()), [line]


def ledger_changes(before, after):
    """Contagem por campo dos lançamentos que mudaram, apareceram ou sumiram."""
    counts = {field: 0 for field in LEDGER_FIELDS}
    for ident in set(before) & set(after):
        for field in LEDGER_FIELDS:
            if field in before[ident] and field in after[ident] and before[ident][field] != after[ident][field]:
                counts[field] += 1
    return counts, len(set(after) - set(before)), len(set(before) - set(after))


def transitions(labels, facts):
    return [(labels[i], facts[i], facts[i + 1]) for i in range(len(facts) - 1)]


def rule_ledger(facts, labels, published, candidate, reverted):
    lines, ok = [], True
    lines.append(f'{len(facts[0]["lancamentos"])} lançamentos na cópia')
    for label, before, after in transitions(labels, facts):
        counts, new, gone = ledger_changes(before['lancamentos'], after['lancamentos'])
        tables = sorted(t for t in set(before['financeiro']) | set(after['financeiro'])
                        if table_changed(before['financeiro'].get(t), after['financeiro'].get(t)))
        changed = sum(counts.values())
        ok = ok and not changed and not new and not gone and not tables
        lines.append(f'{label}: ' + ', '.join(f'{n} mudaram de {FIELD_NAMES[f]}' for f, n in counts.items())
                     + f'; {new} novos, {gone} sumiram; tabelas financeiras diferentes: {", ".join(tables) or "nenhuma"}')
    for label, a, b in (('na tela, publicada x candidata', published, candidate), ('na tela, publicada x reversão', published, reverted)):
        if not a or not b:
            ok = False
            lines.append(f'{label}: sem comparação (uma das versões não subiu)')
            continue
        counts, new, gone = ledger_changes(a['lancamentos'], b['lancamentos'])
        common = set(a['lancamentos']) & set(b['lancamentos'])
        exact = sum(1 for i in common if a['lancamentos'][i].get('exata') != b['lancamentos'][i].get('exata'))
        detail = sum(1 for i in common if a['lancamentos'][i].get('detalhe') != b['lancamentos'][i].get('detalhe'))
        changed = sum(counts.values()) + exact + detail
        ok = ok and not changed and not new and not gone
        lines.append(f'{label}: {len(a["lancamentos"])} lançamentos; '
                     + ', '.join(f'{n} com {FIELD_NAMES[f]} diferente' for f, n in counts.items() if f != 'forma')
                     + f', {exact} com "data exata" diferente, {detail} com o detalhe do turno (horas, comissão, total) diferente; '
                     f'{new} só na segunda, {gone} só na primeira')
    return ok, lines


def rule_other_data(facts, labels, approved, backups=None):
    """Notas, mensagens, propostas, metas, histórico e o esquema iguais entre as aberturas. A primeira abertura (a publicada sobre a
    cópia) pode fazer a migração dela, já publicada. Na troca para a candidata e na reversão, só o que a migração declarou: tabela
    nova VAZIA (e ela tem de aparecer), coluna nova, a marca com o valor exato e um backup de antes; qualquer outro objeto, coluna,
    índice, linha nas tabelas novas ou valor que já existia reprova.

    Migração herdada (entradas com "herdada", entre versões): ela é da publicada e já aconteceu na abertura dela. Na troca e na
    reversão, nada dela pode aparecer de novo (nem tabela, nem marca, nem backup); as tabelas dela têm de existir e ficar com o
    mesmo número de linhas, e a marca, com o valor declarado."""
    lines, ok = [], True
    declared_tables = set(approved.objects('esquema.tabela_nova', herdadas=False)) if approved is not None else set()
    inherited_tables = set(approved.objects('esquema.tabela_nova', herdadas=True)) if approved is not None else set()
    inherited_bad = set()
    for index, (label, before, after) in enumerate(transitions(labels, facts)):
        strict = index > 0
        allowed = {'action_events'} if index == 0 else set()  # a primeira abertura pode registrar a reconciliação da agenda
        changed = sorted(t for t in set(before['outros']) | set(after['outros'])
                         if t not in allowed and t != 'meta' and table_changed(before['outros'].get(t), after['outros'].get(t)))
        altered, removed_keys, new_keys, schema_keys = meta_changes(before['outros'].get('meta'), after['outros'].get('meta'), approved, strict)
        if altered or removed_keys or new_keys:
            changed = sorted(changed + ['meta'])
        schema = schema_changes(before['definicao'], after['definicao'], approved, FINANCIAL_TABLES, strict)
        filled = sorted(t for t in declared_tables if (after.get('contagens') or {}).get(t))
        missing = sorted(t for t in declared_tables if t not in (after.get('contagens') or {})) if index == 1 else []
        # Tabelas da migração herdada: existem e ficam com o mesmo conteúdo (linha a linha, nas colunas que já existiam).
        extras_before, extras_after = before.get('outras_tabelas') or {}, after.get('outras_tabelas') or {}
        inherited_missing = sorted(t for t in inherited_tables if t not in extras_after) if strict else []
        inherited_rows = sorted(t for t in inherited_tables if t in extras_after
                                and table_changed(extras_before.get(t), extras_after[t])) if strict else []
        inherited_bad.update(inherited_missing + inherited_rows)
        marks_missing = []
        if index == 1 and approved is not None:
            meta_after = {row['key']: row['value'] for row in (after['outros'].get('meta') or {'linhas': []})['linhas']}
            marks_missing = [m for m in approved.objects('esquema.marca') if f'{m.split("=", 1)[0]}={meta_after.get(m.split("=", 1)[0])}' != m]
            inherited_bad.update(marks_missing)
        ok = ok and not changed and not schema['removidos'] and not schema['alterados'] and not schema['nao_declarados'] \
            and not filled and not missing and not marks_missing and not inherited_missing and not inherited_rows
        lines.append(f'{label}: dados mudados em {", ".join(changed) or "nenhuma tabela"} (em meta: {altered} chave(s) alterada(s), '
                     f'{removed_keys} removida(s), {new_keys} nova(s) fora das marcas de migração, {schema_keys} marca(s) de migração nova(s)); '
                     + schema_text(schema)
                     + (f'; tabelas novas declaradas: {len(declared_tables) - len(missing)} de {len(declared_tables)}, {len(filled)} com linhas'
                        f'{" (" + ", ".join(filled) + ")" if filled else ""}' if declared_tables and strict else '')
                     + (f'; tabelas da migração da publicada (herdadas): {len(inherited_tables) - len(inherited_missing)} de {len(inherited_tables)}, '
                        f'{len(inherited_rows)} com linhas mudadas, a mais ou a menos{" (" + ", ".join(inherited_rows) + ")" if inherited_rows else ""}'
                        if inherited_tables and strict else '')
                     + (f'; marca declarada ausente ou com outro valor: {", ".join(marks_missing)}' if marks_missing else ''))
    # "Ocorreu" da migração herdada: só a tabela e a marca conferidas sem problema na troca e na reversão.
    if approved is not None and len(facts) > 2:
        for table in inherited_tables - inherited_bad:
            approved.allows('esquema.tabela_nova', table)
        for mark in set(approved.objects('esquema.marca', herdadas=True)) - inherited_bad:
            approved.allows('esquema.marca', mark)
    if backups is not None:
        # Backup herdado: feito pela publicada na abertura dela; na troca para a candidata não pode aparecer outro.
        expected = approved.objects('esquema.backup', herdadas=False) if approved is not None else []
        good = [b for b in backups if any(b['nome'].startswith(prefix) for prefix in expected) and b['integro'] and b['de_antes']]
        wrong = len(backups) != len(expected) or len(good) != len(expected)
        for prefix in expected:
            if any(b['nome'].startswith(prefix) for b in good):
                approved.allows('esquema.backup', prefix)
        ok = ok and not wrong
        lines.append(f'backup na troca para a candidata: {len(backups)} arquivo(s) novo(s) na pasta de backups da cópia, {len(good)} íntegro(s), '
                     f'de antes da migração e com o nome declarado; {len(expected)} declarado(s)')
    return ok, lines


def table_changed(before, after):
    """Uma tabela mudou entre duas leituras? Só as colunas que já existiam contam: uma migração pode acrescentar colunas (com
    valor padrão) e tabelas (que nascem vazias) sem mudar nenhum dado que já existia."""
    if before is None:
        return bool(after and after['linhas'])
    if after is None or any(column not in after['colunas'] for column in before['colunas']):
        return True

    def projected(table):
        return sorted(json.dumps([row.get(column) for column in before['colunas']], ensure_ascii=False, default=str) for row in table['linhas'])

    return len(before['linhas']) != len(after['linhas']) or projected(before) != projected(after)


def meta_changes(before, after, approved=None, strict=False):
    """(alteradas, removidas, novas não permitidas, marcas de migração novas) entre duas leituras de meta. Na troca para a candidata
    (``strict``), a marca de migração só passa declarada (esquema.marca, com o valor exato) e o registro de backup só com o backup
    declarado (esquema.backup)."""
    old = {row['key']: row['value'] for row in (before or {'linhas': []})['linhas']}
    new = {row['key']: row['value'] for row in (after or {'linhas': []})['linhas']}
    added = [key for key in new if key not in old]
    if strict:
        # Só a migração que a candidata traz: a marca e o backup herdados já foram gravados pela publicada.
        marks = set(approved.objects('esquema.marca', herdadas=False)) if approved is not None else set()
        backups = approved.objects('esquema.backup', herdadas=False) if approved is not None else []
        allowed = [key for key in added if (key.startswith('schema_') and f'{key}={new[key]}' in marks)
                   or (key.startswith('auto_backup:') and backups)]
        for key in allowed:
            if key.startswith('schema_'):
                approved.allows('esquema.marca', f'{key}={new[key]}', novas=True)
    else:
        allowed = [key for key in added if key.startswith(NEW_META_ALLOWED)]
    return (sum(1 for key in old if key in new and new[key] != old[key]), sum(1 for key in old if key not in new),
            len(added) - len(allowed), len(allowed))


def rule_agenda(facts, labels, published, candidate, reverted):
    lines, ok = [], True
    for index, (label, before, after) in enumerate(transitions(labels, facts)):
        changed = sum(1 for i in set(before['agenda']) & set(after['agenda']) if before['agenda'][i] != after['agenda'][i])
        new, gone = len(set(after['agenda']) - set(before['agenda'])), len(set(before['agenda']) - set(after['agenda']))
        if index:  # a primeira abertura pela publicada pode reconciliar a agenda, como no ar
            ok = ok and not changed and not new and not gone
        lines.append(f'{label}: {changed} trabalhos mudaram, {new} novos, {gone} sumiram')
    for label, a, b in (('na tela, publicada x candidata', published, candidate), ('na tela, publicada x reversão', published, reverted)):
        if not a or not b:
            ok = False
            lines.append(f'{label}: sem comparação (uma das versões não subiu)')
            continue
        keys = set(a['agenda']) & set(b['agenda'])
        fields = ('situacao', 'lancamento', 'data', 'cliente', 'pago_antes')
        changed = sum(1 for i in keys if any(a['agenda'][i][f] != b['agenda'][i][f] for f in fields))
        extra = len(set(a['agenda']) ^ set(b['agenda']))
        ok = ok and not changed and not extra
        lines.append(f'{label}: {len(keys)} trabalhos; {changed} com situação ou vínculo diferente; {extra} só numa das versões')
    return ok, lines


def plan_probes(facts, summary, day=None):
    """Sondas da regra da #45 (turno pela agenda de cada trabalho, com o relógio no dia dele) e do encerramento de cada turno."""
    probes, classes = [], {'fixo': 0, 'hora': 0, 'sem_forma': 0, 'projeto': 0}
    jobs = summary['agenda'] if summary else {}
    for ident, job in sorted(facts['agenda'].items()):
        shown = jobs.get(ident, {})
        if not (job.get('state') == 'confirmed' or shown.get('pago_antes')) or not job.get('workplace_id') or not job.get('date'):
            continue
        place = facts['clientes'].get(job['workplace_id'])
        if place and place.get('category', 'freelance') != 'freelance':
            classes['projeto'] += 1
            continue
        mode = expected_mode(facts, job)
        entry = facts['lancamentos'].get(job.get('entry_id')) if job.get('entry_id') else None
        agreed = entry['valor'] if entry else job.get('agreed_cents') or (place or {}).get('amount_cents')
        # Valor sempre informado no fixo (fictício quando não há): a recusa tem de ser pela forma, não por falta de valor.
        request = {'kind': 'start', 'date': job['date'], 'start_time': '08:00', 'workplace_id': job['workplace_id'],
                   'fixed_amount': (_cents_text(agreed) or FICTITIOUS_AGREED) if mode == 'fixed' else '', 'expected_end': None,
                   'agenda_id': ident}
        moment = job['date'] + 'T20:00:00'
        if mode == 'fixed':
            classes['fixo'] += 1
            probes.append({'tipo': 'recusa', 'trabalho': ident, 'forma': mode, 'pedido': request, 'relogio': moment})
        elif mode == 'hourly' and place and place['mode'] == 'hourly':
            classes['hora'] += 1
            probes.append({'tipo': 'aceite', 'trabalho': ident, 'forma': mode, 'pedido': request, 'relogio': moment})
        else:
            classes['sem_forma'] += 1
    for ident, shift in sorted(facts['turnos_abertos'].items()):
        started = datetime.fromisoformat(shift['started_at'])
        if TZ is not None:
            started = started.astimezone(TZ) if started.tzinfo else started.replace(tzinfo=TZ)
        end = started + timedelta(hours=1)
        fixed = bool(shift['fixed_cents']) and not shift['rate_cents']
        reuse = reused_entry(facts, shift)
        # Sem data de pagamento: a previsão do lançamento reaproveitado tem de ficar como estava.
        request = {'kind': 'close', 'date': end.date().isoformat(), 'end_time': end.strftime('%H:%M'), 'workplace_id': shift['workplace_id'],
                   'fixed_amount': '', 'expected_end': None}
        if fixed and reuse:
            request['agreed_amount'] = _cents_text(facts['lancamentos'][reuse]['valor'])
        if shift['workplace_id'] == 'rt166':
            request['closed_total'] = _cents_text(shift['comandas'][1], comma=True) or '0'
        job = shift['agenda'] or next((i for i, j in facts['agenda'].items() if reuse and j.get('entry_id') == reuse), None)
        # Valor esperado, calculado aqui a partir da base: 1 h × valor da hora + valor combinado + comandas ÷ divisor.
        agreed = facts['lancamentos'][reuse]['valor'] if fixed and reuse else shift['fixed_cents']
        place = facts['clientes'].get(shift['workplace_id']) or {}
        expected = {'minutos': 60, 'hora': shift['rate_cents'] or 0, 'fixo': agreed or 0, 'divisor': shift.get('commission_divisor'),
                    'comandas': shift['comandas'][1], 'fim': end.isoformat(), 'dia': str(shift['started_at'])[:10],
                    # Lançamento novo do encerramento (o do turno ou a diferença): previsto para o dia do fim (sem data de pagamento),
                    # com o tipo do reaproveitado ou o do cliente, e as condições do turno (forma e valor da hora ou o combinado).
                    'prevista': end.date().isoformat(),
                    'tipo': (facts['lancamentos'][reuse]['tipo'] if reuse else None) or ('project' if place.get('category') == 'project' else 'freelance'),
                    'forma': ['fixed', agreed] if fixed else ['hourly', shift['rate_cents']]}
        probes.append({'tipo': 'encerrar', 'turno': ident, 'fixo': fixed, 'reaproveitado': reuse, 'trabalho': job, 'esperado': expected,
                       'pedido': request, 'relogio': (started + timedelta(hours=3)).strftime('%Y-%m-%dT%H:%M:%S')})
    return probes, classes


def plan_write_probes(facts, day):
    """Sondas de gravação, as ações mais comuns do painel: lançar um recebimento, lançar e desfazer, receber um a receber
    inteiro (pela lista) e um programado em parte (pelo chat) e exportar. A candidata e a publicada (antes e depois da
    candidata) fazem as mesmas, cada uma numa cópia descartável."""
    moment = day + 'T12:00:00'
    probes = [{'tipo': 'lancar', 'relogio': moment, 'esperado': {'valor': 12345, 'situacao': 'received', 'recebido_em': day},
               'pedido': {'kind': 'payment', 'income_category': 'freelance', 'source': 'Sonda da homologação', 'label': 'Sonda',
                          'amounts': ['123.45'], 'date': day}},
              {'tipo': 'desfazer', 'relogio': moment,
               'pedido': {'kind': 'payment', 'income_category': 'freelance', 'source': 'Sonda da homologação', 'label': 'Sonda desfeita',
                          'amounts': ['67.89'], 'date': day}},
              {'tipo': 'exportar', 'relogio': moment},
              # Acordo do cliente (#29): prazo de 30 dias gravado e um trabalho lançado com a data combinada daqui a 5 dias, que fica.
              {'tipo': 'acordo', 'relogio': moment, 'prazo': 30, 'dia': day, 'valor': '432.10',
               'data': (date.fromisoformat(day) + timedelta(days=5)).isoformat(),
               'esperado': {'valor': 43210, 'situacao': 'pending', 'prevista': (date.fromisoformat(day) + timedelta(days=5)).isoformat(), 'trabalho': day}}]
    ledger = facts['lancamentos']
    open_rows = sorted(i for i, row in ledger.items() if row['situacao'] in ('pending', 'scheduled') and not row['turno'])
    pending = [i for i in open_rows if ledger[i]['situacao'] == 'pending']
    scheduled = [i for i in open_rows if ledger[i]['situacao'] == 'scheduled']
    if pending:
        ident = pending[0]
        probes.append({'tipo': 'receber_lista', 'relogio': moment, 'lancamento': ident, 'valor': _cents_text(ledger[ident]['valor']),
                       'esperado': {'valor': ledger[ident]['valor'], 'situacao': 'received', 'recebido_em': day}})
    # "Outro valor" menor numa linha de projeto (decisão 7): parcial dessa linha; o restante continua de projeto (nunca vira freelance).
    projects = [i for i in open_rows if ledger[i]['tipo'] == 'project' and ledger[i]['valor'] > 2000]
    if projects:
        ident = projects[0]
        probes.append({'tipo': 'receber_linha', 'relogio': moment, 'lancamento': ident, 'valor': _cents_text(ledger[ident]['valor'] - 1000),
                       'esperado': {'valor': ledger[ident]['valor'] - 1000, 'recebido_em': day}})
    # Horas com "Sim" sem diferença (#29, decisão 13): um trabalho novo, dez dias antes, num cliente por hora.
    probes.append({'tipo': 'horas', 'relogio': moment, 'dia': (date.fromisoformat(day) - timedelta(days=10)).isoformat(), 'prevista': day})
    # Horas com "Sim" abaixo da base e depois a base corrigida para baixo ou cancelada (decisão 13): outro trabalho, em outro dia.
    # Esperado em meias horas: max(max(W, base) + ajustes − cancelados, recebido), com a base de cada medida = o lançado no momento dela,
    # corrigido pela raiz. 10 h e 3 h, raiz para 1 h: 3 h. 10 h e 3 h, raiz cancelada: max(3, 10) − 10 = 0. 2 h e 3 h (diferença de
    # 1 h), raiz para 1 h: 3 h. 2 h, 5 h e 4 h (lançado 5 h), raiz para 1,5 h: max(4, 5 − 0,5) = 4,5 h; e o "Recebi" não muda nada.
    # O dia de cada sonda pula os dias em que o cliente que ela usa (o mesmo critério da execução) já tem lançamento ativo: a pergunta
    # "É o mesmo trabalho?" traria o trabalho de antes como candidato e a conta da sonda deixaria de ser só dela (achado de 28/12/2026).
    hourly = next((c for c in sorted(facts['clientes'].values(), key=lambda c: c['id']) if c.get('mode') == 'hourly'
                   and (c.get('amount_cents') or 0) > 0 and c['id'] != 'rt166' and not c.get('commission_divisor')), None)
    busy = set()
    if hourly:
        for row in ledger.values():
            if row['situacao'] != 'cancelled' and ((row['forma'] and row['forma'][3] == hourly['id'])
                                                    or place_key(row['origem'] or '') == place_key(hourly['name'])):
                busy.update(d for d in (row['trabalho'], row['prevista']) if d)
    offset = 12
    for variant, hours, measures, new, expected, paid in (('corrigir', 10, [3], 2, 6, False), ('cancelar', 10, [3], None, 0, False),
                                                          ('corrigir', 2, [3], 2, 6, False), ('raiz', 2, [5, 4], 3, 9, True),
                                                          ('turno', 2, [5, 4], 3, 9, True)):
        while (date.fromisoformat(day) - timedelta(days=offset)).isoformat() in busy:
            offset += 1
        work = (date.fromisoformat(day) - timedelta(days=offset)).isoformat()
        offset += 1
        # Com turno (medidas ANTES dele): turno de 1 h no dia do trabalho, com o relógio nesse dia; depois do turno, 5 h (10 meias horas).
        probes.append({'tipo': 'horas_base', 'variante': variant, 'base_horas': hours, 'medidas': measures, 'novo_meias': new,
                       'esperado_meias': expected, 'recebi': paid, 'turno': variant == 'turno', 'esperado_turno_meias': 10,
                       'relogio': work + 'T12:00:00' if variant == 'turno' else moment, 'prevista': work if variant == 'turno' else day, 'dia': work})
    # Parcial de uma linha e parcial do restante dela (#63: o restante de um restante): R$ 10,00 de cada vez, numa linha sem turno.
    rests = [i for i in pending if ledger[i]['valor'] > 3000]
    if rests:
        ident = rests[-1]
        probes.append({'tipo': 'restante', 'relogio': moment, 'lancamento': ident,
                       'esperado': {'valor': ledger[ident]['valor'], 'recebido_em': day, 'prevista': ledger[ident]['prevista'],
                                    'trabalho': ledger[ident]['trabalho'], 'tipo': ledger[ident]['tipo'] or 'freelance'}})
    target = (scheduled or pending[1:] or [None])[0]
    if target:
        cents = ledger[target]['valor']
        part = cents - 1000 if cents > 2000 else max(1, cents // 2)
        probes.append({'tipo': 'receber_chat', 'relogio': moment, 'lancamento': target,
                       'pedido': {'kind': 'receive', 'entry_id': target, 'amounts': [_cents_text(part)], 'date': day},
                       'esperado': {'valor': part, 'situacao': 'received', 'recebido_em': day}})
    # Meta mensal pela tela: com a pasta de backups normal, um backup novo e íntegro antes da meta; sem escrita nela, a meta é
    # recusada e não muda.
    probes += [{'tipo': 'meta', 'variante': variant, 'relogio': moment} for variant in ('normal', 'bloqueada')]
    return probes


# Formulário e cartão do chat sobre o lançamento do turno: (variante, resposta, canal). "igual": o mesmo valor; "menor": R$ 10 a menos
# (decisão 1, recebimento parcial); "maior": R$ 10 a mais (decisão 4).
FORM_VARIANTS = (('igual', 'sim', 'form'), ('igual', 'nao', 'form'), ('menor', 'sim', 'form'), ('maior', 'sim', 'form'),
                 ('menor', 'sim', 'chat'), ('maior', 'sim', 'chat'))


def plan_hours_shift_probes(facts, closing, day):
    """Decisão 13 com turno: para cada turno aberto por hora, com valor da hora e sem comissão (o RT166 não aceita horas), o encerramento
    da sonda de encerrar, depois 5 h e 4 h com "Sim" no trabalho dele e um "Recebi" inteiro."""
    probes = []
    for probe in closing:
        shift = facts['turnos_abertos'][probe['turno']]
        place = facts['clientes'].get(shift.get('workplace_id')) or {}
        if place.get('mode') != 'hourly' or not shift.get('rate_cents') or shift.get('workplace_id') == 'rt166':
            continue
        probes.append({'tipo': 'horas_turno', 'turno': probe['turno'], 'encerrar': {k: probe[k] for k in ('tipo', 'pedido', 'reaproveitado')},
                       'relogio': probe['relogio'], 'dia': str(shift['started_at'])[:10], 'cliente': place.get('id'),
                       'origem': place.get('name') or shift.get('source'), 'hora': shift['rate_cents'],
                       'categoria': 'project' if place.get('category') == 'project' else 'freelance'})
    return probes


def plan_form_probes(facts, closing, day):
    """Sondas do formulário (issue #58, na ordem inversa da duplicidade): depois do encerramento de cada turno aberto (o mesmo
    pedido da sonda de encerrar) e sobre o último turno encerrado da base, o mesmo trabalho lançado pelo formulário, do mesmo
    cliente e dia, com o valor do lançamento do turno. Uma sonda responde "Sim" e outra "Não"."""
    targets = []
    for probe in closing:
        shift = facts['turnos_abertos'][probe['turno']]
        targets.append((probe['turno'], shift, {k: probe[k] for k in ('tipo', 'pedido', 'reaproveitado')}, probe['relogio']))
    ledger = facts['lancamentos']
    rows = (facts['financeiro'].get('shifts') or {}).get('linhas') or []
    done = sorted((str(r.get('started_at')), str(r['id'])) for r in rows if r.get('status') == 'closed'
                  and any(e['turno'] == r['id'] and e['situacao'] != 'cancelled' for e in ledger.values()))
    if done:
        ident = done[-1][1]
        shift = next(r for r in rows if str(r['id']) == ident)
        targets.append((shift['id'], shift, None, max(day, str(shift['started_at'])[:10]) + 'T12:00:00'))
    probes = []
    for ident, shift, close, moment in targets:
        place = facts['clientes'].get(shift.get('workplace_id')) or {}
        common = {'tipo': 'formulario', 'turno': ident, 'encerrar': close, 'relogio': moment, 'data': moment[:10], 'kind': 'payment',
                  'dia': str(shift['started_at'])[:10], 'cliente': place.get('id'), 'origem': place.get('name') or shift.get('source'),
                  'aberto': close is not None, 'modo_cliente': place.get('mode'),
                  'categoria': 'project' if place.get('category') == 'project' else 'freelance',
                  'tipo_renda': 'project' if place.get('category') == 'project' else 'freelance'}
        for variant, answer, channel in FORM_VARIANTS:
            probes.append(dict(common, variante=variant, resposta=answer, canal=channel))
    # Trabalho feito sobre um programado (decisão 2): o programado mais recente do trabalho já feito, fora do turno aberto.
    open_jobs = {facts['agenda'].get(s['agenda'] or '', {}).get('entry_id') for s in facts['turnos_abertos'].values()}
    scheduled = sorted(((row['trabalho'], i) for i, row in ledger.items() if row['situacao'] == 'scheduled' and row['tipo'] in ('freelance', None)
                        and not row['turno'] and row['trabalho'] and row['trabalho'] <= day and i not in open_jobs and row['prevista']), reverse=True)
    if scheduled:
        work, ident = scheduled[0]
        row = ledger[ident]
        terms = row['forma'] or [None, None, None, None]
        place = facts['clientes'].get(terms[3]) or next((c for c in facts['clientes'].values() if place_key(c.get('name')) == place_key(row['origem'])), {})
        for channel in ('form', 'chat'):
            probes.append({'tipo': 'formulario', 'variante': 'programado', 'resposta': 'sim', 'canal': channel, 'turno': None, 'encerrar': None,
                           'relogio': day + 'T12:00:00', 'kind': 'pending', 'data': row['prevista'], 'dia': work, 'alvo': ident,
                           'situacao_alvo': 'scheduled', 'cliente': place.get('id'), 'origem': place.get('name') or row['origem'], 'aberto': False})
    return probes


LATE_TICKET = '330.00'      # comanda incluída depois do encerramento: com divisor 33, R$ 10,00 de comissão


def plan_scenario_probes(facts, closing, day):
    """Cenários do trabalho ligado ao turno (#58, decisões 1, 5, 6 e 7), cada um numa cópia descartável, passo a passo, com o
    Desfazer e o refazer de cada passo:
    - turno aberto: encerrar; receber parte do a receber ("Recebi outro valor", decisão 7); incluir uma comanda (só RT166, decisão 6);
      cancelar essa comanda; e, na RT166, encerrar, receber tudo, incluir e cancelar uma comanda (o a receber novo, ligado ao turno);
    - turno aberto com um a receber ou programado do mesmo trabalho lançado antes: receber parte dele; encerrar; comanda; cancelar;
    - o último turno da RT166 já encerrado: comanda e cancelar (com total consolidado, a comanda é recusada e nada muda)."""
    probes = []
    for probe in closing:
        shift = facts['turnos_abertos'][probe['turno']]
        place = facts['clientes'].get(shift['workplace_id']) or {}
        origin = place.get('name') or shift.get('source')
        tickets = [{'acao': 'comanda', 'valor': LATE_TICKET}, {'acao': 'cancelar_comanda'}] if shift['workplace_id'] == 'rt166' else []
        close = {'acao': 'encerrar', 'pedido': probe['pedido']}
        # Relógio no dia seguinte ao fim do turno: "hoje" (a previsão quando nada do trabalho tem uma) fica diferente do dia do turno.
        next_day = (date.fromisoformat(probe['esperado']['fim'][:10]) + timedelta(days=1)).isoformat() + 'T09:00:00'
        kind = 'project' if place.get('category') == 'project' else 'freelance'
        common = {'tipo': 'cenario', 'turno': probe['turno'], 'origem': origin, 'dia': probe['esperado']['dia'], 'relogio': next_day, 'tipo_renda': kind}
        if kind == 'project':
            # Contador de projeto por hora: encerrar, "Recebi", cancelar o recebido (decisão 11), "Outro valor" menor e corrigir o
            # valor. O tipo de renda continua projeto, a meta do mês (só freelance) não muda e nada vira "Restante do turno".
            probes.append(dict(common, nome='contador de projeto', passos=[{'acao': 'encerrar', 'pedido': probe['pedido']}, {'acao': 'receber_tudo'},
                                                                           {'acao': 'cancelar', 'qual': 'recebido'}, {'acao': 'receber_valor', 'menos': 1000},
                                                                           {'acao': 'editar', 'qual': 'aberto', 'mais': 1000}]))
        probes.append(dict(common, nome='turno, parcial e comanda', passos=[close, {'acao': 'receber_valor', 'menos': 1000}] + tickets))
        # Decisão 10: o recebido do trabalho do turno (não a base), cancelado pelo dono, volta a receber na hora.
        probes.append(dict(common, nome='recebido cancelado', passos=[close, {'acao': 'receber_valor', 'menos': 1000},
                                                                       {'acao': 'cancelar', 'qual': 'recebido'}] + tickets))
        if tickets:  # comanda depois de o trabalho inteiro ter sido recebido: entra um a receber novo, ligado ao turno
            probes.append(dict(common, nome='turno recebido e comanda', passos=[close, {'acao': 'receber_tudo'}] + tickets))
        before = [i for i, row in facts['lancamentos'].items() if row['situacao'] in ('pending', 'scheduled') and not row['turno']
                  and row['trabalho'] == common['dia'] and place_key(row['origem']) == place_key(origin)]
        if before:
            probes.append(dict(common, nome='parcial antes do encerramento', passos=[{'acao': 'receber_valor', 'menos': 5000, 'programado': True},
                                                                                    close] + tickets))
        # Decisão 9: o dono cancela, depois do encerramento, o lançamento de antes do turno (a base, recebida ou não): o valor dela sai da
        # conta e nada é recriado; uma comanda depois soma só a comissão dela. Cancelado o trabalho inteiro, a comanda é recusada.
        base = [i for i, row in facts['lancamentos'].items() if row['situacao'] != 'cancelled' and not row['turno']
                and row['trabalho'] == common['dia'] and place_key(row['origem']) == place_key(origin)]
        if base:
            probes.append(dict(common, nome='base cancelada', passos=[close, {'acao': 'cancelar', 'qual': 'base'}] + tickets))
            # "Outro valor" maior que a linha da diferença: quita a linha e o excesso vai para a base (do mais antigo ao mais novo).
            probes.append(dict(common, nome='valor maior na linha', passos=[close, {'acao': 'receber_valor', 'mais': 2000}]))
            # O dono corrige o valor da base depois do encerramento: a conta é refeita na hora.
            probes.append(dict(common, nome='base corrigida', passos=[close, {'acao': 'editar', 'mais': 1000}] + tickets))
        if before:
            # Base paga em parte antes do encerramento e o recebido corrigido depois: nada passa do turno.
            probes.append(dict(common, nome='recebido da base corrigido', passos=[{'acao': 'receber_valor', 'menos': 5000, 'programado': True}, close,
                                                                                {'acao': 'editar', 'qual': 'recebido', 'mais': 1000}] + tickets))
            if tickets:
                probes.append(dict(common, nome='trabalho cancelado', passos=[close, {'acao': 'cancelar', 'qual': 'diferenca'},
                                                                               {'acao': 'cancelar', 'qual': 'base'}, tickets[0]]))
    rows = (facts['financeiro'].get('shifts') or {}).get('linhas') or []
    done = sorted((str(r.get('started_at')), str(r['id'])) for r in rows if r.get('status') == 'closed' and r.get('workplace_id') == 'rt166')
    if done:
        shift = next(r for r in rows if str(r['id']) == done[-1][1])
        place = facts['clientes'].get(shift['workplace_id']) or {}
        # Relógio depois do fim do turno (o painel num dia anterior ao fim não poderia mexer num turno que ainda não terminou).
        ended = datetime.fromisoformat(str(shift['ended_at']))
        ended = (ended.astimezone(TZ) if ended.tzinfo and TZ is not None else ended.replace(tzinfo=None)) + timedelta(minutes=5)
        moment = max(max(day, str(shift['started_at'])[:10]) + 'T12:00:00', ended.strftime('%Y-%m-%dT%H:%M:%S'))
        probes.append({'tipo': 'cenario', 'nome': 'comanda no turno encerrado', 'turno': shift['id'], 'origem': place.get('name') or shift.get('source'),
                       'dia': str(shift['started_at'])[:10], 'relogio': moment,
                       'passos': [{'acao': 'comanda', 'valor': LATE_TICKET}, {'acao': 'cancelar_comanda'}]})
        # Turno encerrado por uma versão anterior (sem a conta gravada no encerramento): parcial, restante cancelado e comanda.
        probes.append(dict(probes[-1], nome='turno encerrado antes, parcial e restante cancelado',
                           passos=[{'acao': 'receber_valor', 'menos': 2500}, {'acao': 'cancelar', 'qual': 'restante'},
                                   {'acao': 'comanda', 'valor': LATE_TICKET}, {'acao': 'cancelar_comanda'}]))
    return probes


def rule_45(facts, summary, probes, classes, answers):
    if summary is None or answers is None:
        return False, ['sem verificação: a candidata não subiu ou as sondas não rodaram']
    jobs = summary['agenda']
    pairs = [(p, a) for p, a in zip(probes, answers) if p['tipo'] in ('recusa', 'aceite')]
    fixed = [(p, a) for p, a in pairs if p['tipo'] == 'recusa']
    hourly = [(p, a) for p, a in pairs if p['tipo'] == 'aceite']
    fixed_shift = sum(1 for p, a in fixed if a['aceito'])
    hourly_without = sum(1 for p, a in hourly if not a['aceito'])
    waiting = sum(1 for p, a in fixed if facts['lancamentos'].get(facts['agenda'][p['trabalho']].get('entry_id') or '', {}).get('situacao') in ('scheduled', 'pending'))
    # Forma informada à tela: todos os trabalhos com cliente, em qualquer situação.
    checked = wrong = missing = 0
    for ident, job in facts['agenda'].items():
        if not job.get('workplace_id') or ident not in jobs:
            continue
        expected = expected_mode(facts, job)
        if expected is None:
            continue
        checked += 1
        shown = jobs[ident].get('forma')
        wrong += shown != expected
        missing += shown == 'ausente'
    lines = [f'trabalhos de valor fixo (confirmados ou pagos antes): {len(fixed)}, {waiting} com lançamento programado ou a receber '
             f'("Aguardando recebimento"); {fixed_shift} aceitaram turno pela agenda',
             f'trabalhos por hora (confirmados ou pagos antes), cada um no dia dele: {len(hourly)}; {hourly_without} sem turno',
             f'forma do trabalho informada à tela (pay_mode): {checked} trabalhos, {checked - wrong} certas, {wrong} erradas (das quais {missing} ausentes)']
    if classes['sem_forma'] or classes['projeto']:
        lines.append(f'fora da regra: {classes["sem_forma"]} sem cliente ou forma definida, {classes["projeto"]} de projeto')
    return not fixed_shift and not hourly_without and not wrong, lines


def _changed(field, before, after):
    """Forma: muda quando o lançamento tinha condições gravadas e a forma delas é outra (lançamento antigo, sem condições, não
    tem forma gravada a preservar)."""
    if field == 'forma':
        return before is not None and (after is None or before[0] != after[0])
    return before != after


def round_half_up(value):
    return int(Decimal(value).quantize(Decimal('1'), rounding=ROUND_HALF_UP))


def expected_closing(probe):
    """(horas, comissão, total) esperados do encerramento, como a aplicação calcula (meio para cima)."""
    e = probe['esperado']
    hourly = round_half_up(Decimal(e['minutos']) * e['hora'] / 60)
    commission = round_half_up(Decimal(e['comandas']) / e['divisor']) if e['divisor'] else 0
    return hourly, commission, hourly + e['fixo'] + commission


CLOSING_PROBLEMS = ('recusado', 'pergunta_nao_declarada', 'duplicado', 'previsto_virou_recebido', 'reaproveitado_mudou', 'outro_mudou',
                    'agenda', 'valor_errado', 'turno_errado', 'dia_errado', 'campo_errado')


def closing_problems(probe, answer, approved=None):
    """O que o encerramento do turno aberto fez de errado na cópia descartável, conferido contra o esperado calculado da base
    (independe da publicada). ``approved`` traz as mudanças declaradas; sem ele (a referência da publicada), nenhuma vale."""
    problems = {key: 0 for key in CLOSING_PROBLEMS}
    if not answer['aceito']:
        problems['recusado'] += 1
        return problems, None
    if answer.get('perguntas') and (approved is None or not approved.allows('encerramento.pergunta_mesmo_trabalho')):
        problems['pergunta_nao_declarada'] += 1
    before, after = answer['antes']['lancamentos'], answer['depois']['lancamentos']
    new = set(after) - set(before)
    holders = sorted(i for i, row in after.items() if row['turno'] == probe['turno'])
    reuse, day = probe['reaproveitado'], probe['esperado']['dia']
    hourly, commission, total = expected_closing(probe)
    rest = None
    if reuse:
        if new or holders != [reuse]:
            if len(new) == 1 and holders == sorted(new) and approved is not None and approved.has('encerramento.diferenca_a_receber') \
                    and total > before[reuse]['valor']:
                rest = holders[0]
                row = after[rest]
                if row['situacao'] != 'pending' or row['valor'] != total - before[reuse]['valor'] or row['valor'] <= 0:
                    problems['valor_errado'] += 1
                else:
                    approved.allows('encerramento.diferenca_a_receber')
            else:
                problems['duplicado'] += 1
    elif len(new) != 1 or holders != sorted(new):
        problems['duplicado'] += 1
    holder = holders[0] if len(holders) == 1 else None
    # Campos do lançamento novo (o do turno ou a diferença), conferidos contra a base: a declaração publicada_sem_referencia só
    # dispensa a comparação com a publicada, não estas conferências.
    expected = probe['esperado']
    for ident in sorted(new):
        row = after[ident]
        forma = list(row['forma'][:2]) if row['forma'] else None
        # A diferença do "Sim" fica com a previsão do lançamento que já existia; o lançamento novo do turno, com o dia do fim.
        due = before[reuse]['prevista'] if reuse and before[reuse].get('prevista') else expected.get('prevista', row['prevista'])
        if row['prevista'] != due or row['tipo'] != expected.get('tipo', row['tipo']) \
                or ('forma' in expected and forma != expected['forma']) or row['trabalho'] != expected['dia'] or row['recebido_em'] is not None:
            problems['campo_errado'] += 1
    detail = answer.get('detalhe') or {}
    if (detail.get('minutes'), detail.get('hourly_cents'), detail.get('commission_cents'), detail.get('total_cents')) != (probe['esperado']['minutos'], hourly, commission, total):
        problems['valor_errado'] += 1
    if holder and holder in new and holder != rest:
        row = after[holder]
        if row['valor'] != total or row['situacao'] != 'pending':
            problems['valor_errado'] += 1
    if holder and after[holder]['trabalho'] != day:
        problems['dia_errado'] += 1
    shift = answer['depois'].get('turnos', {}).get(probe['turno']) or {}
    try:
        ended = datetime.fromisoformat(shift.get('fim') or '') == datetime.fromisoformat(probe['esperado']['fim'])
    except ValueError:
        ended = False
    if shift.get('situacao') != 'closed' or not ended:
        problems['turno_errado'] += 1
    for ident, row in before.items():
        later = after.get(ident)
        if later is None:
            problems['outro_mudou'] += 1
        elif ident in (holder, reuse):
            if row['situacao'] == 'received':
                if later['situacao'] != 'received' or later['recebido_em'] != row['recebido_em']:
                    problems['reaproveitado_mudou'] += 1
            elif later['situacao'] != 'pending' or later['recebido_em'] is not None:
                problems['previsto_virou_recebido'] += 1
            elif row['situacao'] == 'scheduled' and approved is not None:
                approved.allows('encerramento.programado_vira_a_receber')
            fields = ('valor', 'prevista', 'tipo', 'forma') if probe['fixo'] or rest else ('prevista', 'tipo', 'forma')
            if any(_changed(f, row[f], later[f]) for f in fields):
                problems['reaproveitado_mudou'] += 1
            if row['trabalho'] and later['trabalho'] != row['trabalho']:
                problems['dia_errado'] += 1
        elif any(_changed(f, row[f], later[f]) for f in ('valor', 'prevista', 'tipo', 'forma', 'situacao', 'recebido_em', 'turno', 'trabalho')):
            problems['outro_mudou'] += 1
    job = probe['trabalho']
    agenda_before, agenda_after = answer['antes']['agenda'], answer['depois']['agenda']
    if job:
        state = agenda_after.get(job)
        if not state or state[0] != 'worked' or state[1] not in (holder, reuse):
            problems['agenda'] += 1
    # Nenhum outro trabalho da agenda muda: só o do turno e os que já estavam no lançamento reaproveitado.
    for ident, state in agenda_after.items():
        old = agenda_before.get(ident)
        if ident == job or old == state or (old and old[1] and old[1] in (reuse, holder)):
            continue
        problems['agenda'] += 1
    return problems, holder


def effect(answer):
    """Efeito de uma sonda no banco, comparável entre versões e cópias: lançamentos novos (sem o id, que muda em cada cópia),
    lançamentos que mudaram, agenda, turnos, detalhe do turno e exportação."""
    if not answer:
        return None
    # Formulário: se perguntou e se o encerramento antes dele passou. Meta: o que aconteceu com a meta e os backups.
    extra = {k: answer[k] for k in ('encerrou', 'titular', 'meta', 'cenario') if k in answer}
    extra.pop('ids_base', None)
    if 'titular' in answer:
        extra['perguntou'] = bool(answer.get('perguntas'))
    if not answer['aceito']:
        return {'status': answer['status'], **extra}
    # Turnos criados dentro da sonda (o turno de 1 h da sonda das horas): sem o id, que muda em cada cópia.
    shifts_before, shifts_after = answer['antes'].get('turnos', {}), answer['depois'].get('turnos', {})
    made_shifts = sorted(set(shifts_after) - set(shifts_before), key=lambda i: json.dumps(shifts_after[i], sort_keys=True, default=str))
    shift_alias = {ident: f'turno_novo{k}' for k, ident in enumerate(made_shifts)}
    norm = lambda row: {f: (row[f][0] if f == 'forma' and row[f] else shift_alias.get(row[f], row[f]) if f == 'turno' else row[f])
                        for f in ('valor', 'prevista', 'tipo', 'forma', 'situacao', 'recebido_em', 'trabalho', 'turno')}
    before, after = answer['antes']['lancamentos'], answer['depois']['lancamentos']
    new = sorted((json.dumps(norm(after[i]), sort_keys=True, default=str), i) for i in set(after) - set(before))
    alias = {ident: f'novo{k}' for k, (_, ident) in enumerate(new)}
    changed = {i: [norm(before[i]), norm(after[i])] for i in before if i in after and norm(before[i]) != norm(after[i])}
    if answer.get('ids_base') is not None:
        # Lançamentos criados dentro da própria sonda (o encerramento antes do formulário): sem o id, que muda em cada cópia.
        base = set(answer['ids_base'])
        made = sorted((json.dumps(value, sort_keys=True, default=str), i) for i, value in changed.items() if i not in base)
        for k, (_, ident) in enumerate(made):
            changed[f'criado{k}'] = changed.pop(ident)
            alias[ident] = f'criado{k}'
    agenda_before, agenda_after = answer['antes']['agenda'], answer['depois']['agenda']
    agenda = {i: [agenda_before.get(i), [v[0], alias.get(v[1], v[1])]] for i, v in agenda_after.items() if agenda_before.get(i) != v}
    shifts = {shift_alias.get(i, i): [shifts_before.get(i), v] for i, v in shifts_after.items() if shifts_before.get(i) != v}
    return {'status': 200, 'novos': [json.loads(text) for text, _ in new], 'alterados': changed, 'sumiram': sorted(set(before) - set(after)),
            'agenda': agenda, 'turnos': shifts, 'detalhe': answer.get('detalhe'), **extra}


def rule_open_shifts(facts, labels, published, candidate, reverted, probes, answers, published_answers, approved):
    lines, ok = [], True
    count = len(facts[0]['turnos_abertos'])
    lines.append(f'{count} turno(s) aberto(s) na cópia')
    for label, before, after in transitions(labels, facts):
        a, b = before['turnos_abertos'], after['turnos_abertos']
        # Só as colunas que já existiam: uma coluna nova (migração) não é mudança do turno.
        changed = sum(1 for i in set(a) & set(b) if any(b[i]['linha'].get(k, object()) != v for k, v in a[i]['linha'].items())
                      or (a[i]['agenda'], a[i]['comandas']) != (b[i]['agenda'], b[i]['comandas']))
        gone, new = len(set(a) - set(b)), len(set(b) - set(a))
        ok = ok and not changed and not gone and not new
        lines.append(f'{label}: {changed} mudaram, {gone} fecharam ou sumiram, {new} novos')
    for label, a, b in (('na tela, publicada x candidata', published, candidate), ('na tela, publicada x reversão', published, reverted)):
        if not a or not b:
            ok = False
            continue
        same = a['turno_aberto'] == b['turno_aberto']
        ok = ok and same
        lines.append(f'{label}: turno ao vivo {"igual" if same else "DIFERENTE"}')
    closing = [(p, a) for p, a in zip(probes, answers or []) if p['tipo'] == 'encerrar']
    if count and (answers is None or len(closing) != count):
        return False, lines + ['encerramento pela candidata: sem verificação (as sondas não rodaram)']
    totals = {key: 0 for key in CLOSING_PROBLEMS}
    different = not_compared = declared_skip = 0
    published_by_shift = {p['turno']: a for p, a in zip([p for p in probes if p['tipo'] == 'encerrar'], published_answers or [])}
    for probe, answer in closing:
        problems, holder = closing_problems(probe, answer, approved)
        for key, value in problems.items():
            totals[key] += value
        reference = published_by_shift.get(probe['turno'])
        if not answer['aceito']:
            continue
        if reference is None:
            not_compared += 1
            continue
        if probe['reaproveitado'] and holder and holder != probe['reaproveitado'] and not any(problems.values()):
            # A diferença a receber (decisões 1 e 5, declarada): conferida acima, centavo a centavo, contra o total calculado menos o
            # lançamento que já era o mesmo trabalho. A publicada faz outra conta; comparar com ela não diz nada.
            declared_skip += 1
            continue
        reference_problems, _ = closing_problems(probe, reference)
        reference_problems.pop('pergunta_nao_declarada')
        # A publicada só serve de referência quando ela mesma encerra certo. Quando não (por exemplo, conta duas vezes o pago antes
        # ou recusa o pago durante o turno), a candidata fica só com as conferências próprias, e isso precisa estar declarado.
        if any(reference_problems.values()):
            if approved.allows('encerramento.publicada_sem_referencia'):
                declared_skip += 1
            else:
                not_compared += 1
        elif effect(answer) != effect(reference):
            different += 1
    ok = ok and not any(totals.values()) and not different and not not_compared
    lines.append(f'encerramento pela candidata (cópia descartável, sem data de pagamento): {len(closing)} tentado(s), {totals["recusado"]} recusado(s); '
                 f'{totals["duplicado"]} com lançamento duplicado ou fora do previsto; {totals["previsto_virou_recebido"]} com o previsto virando recebido; '
                 f'{totals["reaproveitado_mudou"]} com o lançamento reaproveitado mudando de valor, data prevista, forma, tipo ou recebimento; '
                 f'{totals["outro_mudou"]} com outro lançamento mudando; {totals["agenda"]} com a agenda errada (o trabalho do turno não concluído, ou outro mudando); '
                 f'{totals["valor_errado"]} com valor, horas ou comissão diferentes do calculado; {totals["turno_errado"]} com o fim do turno errado; '
                 f'{totals["dia_errado"]} com o dia do trabalho errado; {totals["campo_errado"]} com data prevista, tipo, forma ou recebimento do '
                 f'lançamento novo diferentes do esperado; {totals["pergunta_nao_declarada"]} com pergunta "É o mesmo trabalho?" não declarada')
    lines.append(f'encerramento, candidata x publicada (lançamentos, agenda, turno, horas e comissão): {different} diferente(s); '
                 f'{not_compared} sem comparação não declarada; {declared_skip} sem comparação declarada (a publicada encerra errado, ou a '
                 f'candidata lança a diferença a receber)')
    return ok, lines


WRITE_TYPES = ('lancar', 'desfazer', 'exportar', 'receber_lista', 'receber_chat', 'receber_linha', 'meta', 'formulario', 'cenario', 'acordo', 'restante', 'horas', 'horas_base',
               'horas_turno')
FORM_PROBLEMS = ('encerramento', 'sem_lancamento_do_turno', 'recusado', 'sem_pergunta', 'pergunta_nao_declarada', 'turno_fora_dos_candidatos',
                 'duplicado', 'soma_mudou', 'novo_errado', 'outro_mudou', 'sim_errado', 'restante_errado')
META_PROBLEMS = ('sem_mes', 'recusada', 'sem_backup', 'backup_invalido', 'backup_depois', 'meta_errada', 'sem_bloqueio', 'aceita_sem_backup',
                 'mudou_sem_backup')


def _active_sum(rows):
    return sum(row['valor'] or 0 for row in rows.values() if row['situacao'] != 'cancelled')


def form_problems(probe, answer, approved):
    """Conferência própria da sonda do formulário ou do cartão do chat (#58), contra o esperado calculado da base. Com a pergunta
    declarada (formulario.pergunta_mesmo_trabalho), a candidata TEM de perguntar "É o mesmo trabalho?" com o alvo entre os
    candidatos. Depois, conforme a variante:
    - "igual", "menor" e "maior", "Sim", sobre o trabalho escolhido (decisão 3: o dono escolhe qual lançamento é o mesmo trabalho):
      o lançamento escolhido e os ligados a ele pelos vínculos gravados (restante ou diferença, e, se é de um turno, os lançamentos,
      a base e os extras do turno; ver _job_of). Com a conta única do turno, o valor pode ir para qualquer a receber desse trabalho:
      entra exatamente o valor informado, recebido na data informada; o que já estava recebido não muda; a soma do trabalho só
      cresce o que passar do que faltava (decisão 4); um restante a receber (decisão 1) fica no mesmo dia, com uma data prevista
      que o trabalho já tinha; trabalho já todo recebido não muda. Outro lançamento do mesmo cliente e dia que não está ligado ao
      escolhido (outro trabalho, lançado com "Não") fica fora da conta e não pode mudar;
    - "igual", "Não": exatamente um lançamento novo, recebido na data informada, com o valor lançado, sem data prevista, freelance,
      no dia do trabalho e com a forma do cliente;
    - "programado", "Sim" (trabalho feito): o programado passa a a receber, com o mesmo valor e a mesma data prevista; nada novo (decisão 2).
    Em todos, nenhum outro lançamento muda. Sem a declaração, a candidata faz o mesmo que a publicada (comparação em rule_writes)."""
    problems = {key: 0 for key in FORM_PROBLEMS}
    if not answer:
        problems['recusado'] += 1
        return problems
    if approved is None or not approved.has('formulario.pergunta_mesmo_trabalho'):
        # Sem a mudança declarada, a candidata faz o mesmo que a publicada (comparação em rule_writes); perguntar não estava aprovado.
        problems['pergunta_nao_declarada'] += bool(answer.get('perguntas'))
        return problems
    if answer.get('encerrou', 200) != 200:
        problems['encerramento'] += 1
        return problems
    if answer.get('titular') is False:
        problems['sem_lancamento_do_turno'] += 1
        return problems
    if answer.get('aplicavel') is False:
        return problems  # alvo já recebido: recebimento parcial ou maior não se aplica (contado à parte)
    if not answer['aceito']:
        problems['recusado'] += 1
        return problems
    asked = bool(answer.get('perguntas'))
    if not asked:
        problems['sem_pergunta'] += 1
    else:
        approved.allows('formulario.pergunta_mesmo_trabalho')
    if asked and probe['resposta'] == 'sim' and not answer['perguntas'][0]['sim']:
        problems['turno_fora_dos_candidatos'] += 1
    before, after = answer['antes']['lancamentos'], answer['depois']['lancamentos']
    new = [after[i] for i in sorted(set(after) - set(before))]
    target, sent, day, variant = answer.get('alvo'), answer.get('valor'), answer.get('data'), probe['variante']
    old, later = before.get(target) or {}, after.get(target) or {}
    total = _active_sum(after) - _active_sum(before)
    keep = ('prevista', 'tipo', 'forma', 'trabalho', 'turno')
    if probe['resposta'] == 'nao':
        problems['duplicado'] += len(new) > 1
        row = new[0] if len(new) == 1 else {}
        forma = (row.get('forma') or [None])[0]
        problems['novo_errado'] += len(new) != 1 or row['valor'] != sent or row['situacao'] != 'received' or row['recebido_em'] != day \
            or row['prevista'] is not None or (row['tipo'] or 'freelance') != probe.get('tipo_renda', 'freelance') or row['trabalho'] != probe['dia'] \
            or (probe.get('modo_cliente') is not None and forma != probe['modo_cliente'])
        touched = set()
    elif variant == 'programado':
        problems['duplicado'] += bool(new)
        problems['soma_mudou'] += total != 0
        problems['sim_errado'] += later.get('situacao') != 'pending' or later.get('recebido_em') is not None \
            or any(later.get(f) != old.get(f) for f in ('valor',) + keep)
        touched = {target}
    else:
        # O trabalho escolhido (do mesmo cliente e dia, freelance, só o que está ligado ao alvo): com a conta única do turno, o
        # recebimento pode ir para qualquer a receber dele (a base, o restante ou a diferença). O que conta: entra exatamente o valor informado, na data informada; o que já
        # estava recebido não muda; o total só cresce se entrou mais do que faltava (decisão 4); um restante novo fica com uma data
        # prevista que o trabalho já tinha e no mesmo dia (decisão 1).
        work_before, work_after = _work_entries(answer['antes'], probe), _work_entries(answer['depois'], probe)
        # Decisão 3: o dono escolhe QUAL lançamento é o mesmo trabalho. Um lançamento do mesmo cliente e dia que não está ligado ao
        # escolhido (outro trabalho, lançado com "Não") não faz parte da conta: fica de fora e não pode mudar (conferido em outro_mudou).
        chosen = _job_of(answer['antes'], target)
        work_before = {i: r for i, r in work_before.items() if i in chosen}
        work_after = {i: r for i, r in work_after.items() if i in chosen or i not in answer['antes']['lancamentos']}
        received = lambda work: sum(r['valor'] for r in work.values() if r['situacao'] == 'received')
        owed = lambda work: sum(r['valor'] for r in work.values() if r['situacao'] in ('pending', 'scheduled'))
        got, missing = received(work_before), owed(work_before)
        expected_in = sent if missing else 0
        problems['sim_errado'] += received(work_after) - got != expected_in
        problems['soma_mudou'] += received(work_after) + owed(work_after) != max(got + missing, got + expected_in)
        for ident, row in work_before.items():
            if row['situacao'] == 'received':
                current = work_after.get(ident) or {}
                problems['sim_errado'] += current.get('valor') != row['valor'] or current.get('recebido_em') != row['recebido_em']
        due = {r['prevista'] for r in work_before.values() if r['situacao'] in ('pending', 'scheduled')}
        for ident, row in work_after.items():
            if row['situacao'] == 'received' and (work_before.get(ident) or {}).get('situacao') != 'received':
                problems['sim_errado'] += row['recebido_em'] != day
            if row['situacao'] in ('pending', 'scheduled') and (ident not in work_before or row['valor'] <= 0):
                problems['restante_errado'] += row['prevista'] not in due or row['valor'] <= 0 or row['recebido_em'] is not None
        problems['duplicado'] += sum(1 for i, r in work_after.items() if i not in work_before and r['situacao'] == 'received')
        touched = set(work_before) | set(work_after)
    for ident, row in before.items():
        if ident in touched:
            continue
        current = after.get(ident)
        if current is None or any(_changed(f, row[f], current[f]) for f in ('valor', 'prevista', 'tipo', 'forma', 'situacao', 'recebido_em', 'turno', 'trabalho')):
            problems['outro_mudou'] += 1
    return problems


SCENARIO_PROBLEMS = ('recusado', 'recusa_esperada', 'soma_errada', 'recebido_mudou', 'ressuscitado', 'parcial_errado', 'recriado', 'previsao_errada',
                     'tipo_errado', 'meta_mensal_mudou',
                     'sem_desfazer', 'desfazer_errado', 'refazer_diferente')


def _active_view(facts):
    return {i: (r['valor'], r['prevista'], r['situacao'], r['recebido_em'], r['tipo'] or 'freelance', r['trabalho'], r['turno'])
            for i, r in facts['lancamentos'].items() if r['situacao'] != 'cancelled'}


def _active_tickets(facts):
    return {i for i, ticket in (facts.get('comandas') or {}).items() if not ticket[2]}


def _job_of(facts, target):
    """Lançamentos do mesmo trabalho do ``target``, pelos vínculos gravados: restante ou diferença (partial_of:, nos dois sentidos) e,
    se ele é de um turno, todos os lançamentos do turno, a base e os extras dele."""
    rows, links = facts['lancamentos'], facts.get('vinculos') or []
    found, todo = {target}, [('l', target)]
    seen = set(todo)
    while todo:
        kind, ident = todo.pop()
        nxt = []
        if kind == 'l':
            row = rows.get(ident) or {}
            if row.get('turno'):
                nxt.append(('t', row['turno']))
        else:
            nxt += [('l', i) for i, r in rows.items() if r.get('turno') == ident]
        for a_kind, a, b_kind, b in links:
            if (a_kind, a) == (kind, ident):
                nxt.append((b_kind, b))
            if (b_kind, b) == (kind, ident):
                nxt.append((a_kind, a))
        for item in nxt:
            if item not in seen:
                seen.add(item)
                todo.append(item)
                if item[0] == 'l':
                    found.add(item[1])
    return found


def _work_entries(facts, probe):
    """Lançamentos ativos do trabalho do cenário: mesmo cliente, mesmo dia do trabalho e o tipo de renda dele (freelance, ou projeto
    no contador de projeto)."""
    kind = probe.get('tipo_renda') or 'freelance'
    return {i: r for i, r in facts['lancamentos'].items() if r['situacao'] != 'cancelled' and r['trabalho'] == probe['dia']
            and place_key((facts.get('origens') or {}).get(i)) == place_key(probe['origem']) and (r['tipo'] or 'freelance') == kind}


def shift_total(facts, shift_id):
    """Total do turno encerrado, calculado aqui da cópia (minutos × valor da hora + combinado + comissão das comandas que valem, ou
    do total consolidado), meio para cima, como a aplicação. None com o turno aberto."""
    shift = facts['turnos'].get(shift_id)
    if not shift or shift['situacao'] != 'closed' or not shift['fim']:
        return None
    minutes = max(0, int((datetime.fromisoformat(shift['fim']) - datetime.fromisoformat(shift['inicio'])).total_seconds() // 60))
    sales = facts['consolidados'].get(shift_id)
    if sales is None:
        sales = sum(total for owner, total, cancelled in facts['comandas'].values() if owner == shift_id and not cancelled)
    divisor = facts['divisores'].get(shift_id)
    commission = round_half_up(Decimal(sales) / divisor) if divisor and sales else 0
    return round_half_up(Decimal(minutes) * (shift['hora'] or 0) / 60) + (shift['fixo'] or 0) + commission


def _redo_view(before, after):
    """O que o passo fez, sem os ids dos lançamentos novos (que mudam ao refazer)."""
    view, old = _active_view(after), set(before['lancamentos'])
    return (sorted(v for i, v in view.items() if i not in old), {i: v for i, v in view.items() if i in old},
            len(_active_tickets(after)))


def _settlement_problem(before_work, after_work, sent, day, line=None):
    """"Recebi" e "Outro valor" numa LINHA (``line``): o valor exato quita a linha; o menor é parcial dela, com o restante nela (a
    previsão e o dia dela); o maior quita a linha e o excesso quita os outros a receber do trabalho, do mais antigo ao mais novo; o
    que passa do total em aberto vale o que entrou. Sem linha (o chat "recebi 150 da A+"), vale sobre o trabalho, do mais antigo ao
    mais novo. Entra exatamente o valor enviado, na data informada. Devolve True quando o resultado foge disso."""
    received = lambda work: sum(r['valor'] for r in work.values() if r['situacao'] == 'received')
    if received(after_work) - received(before_work) != sent:
        return True
    open_before = sorted(((i != line, r.get('criado') or '', i) for i, r in before_work.items() if r['situacao'] in ('pending', 'scheduled')))
    open_before = [(c, i) for _, c, i in open_before]
    left, expected = sent, []
    for _, ident in open_before:
        row = before_work[ident]
        if left >= row['valor']:
            left -= row['valor']
        elif left > 0:
            expected.append((row['valor'] - left, row['prevista'], row['trabalho']))
            left = 0
        else:
            expected.append((row['valor'], row['prevista'], row['trabalho']))
    found = sorted((r['valor'], r['prevista'], r['trabalho']) for r in after_work.values() if r['situacao'] in ('pending', 'scheduled'))
    fresh = [r for i, r in after_work.items() if r['situacao'] == 'received' and (before_work.get(i) or {}).get('situacao') != 'received']
    return found != sorted(expected) or any(r['recebido_em'] != day for r in fresh)


def returning_due(cancelled, work_before, cancelled_id, day, cancelled_rows=None):
    """Previsão do que volta a receber pelas decisões 10 e 11 (decisão do responsável técnico, "data combinada mantida"): a do
    próprio lançamento cancelado; sem ela, a de outro lançamento do mesmo trabalho (a mais cedo dos ativos; sem ativo com previsão, a
    dos cancelados do trabalho, que guardam a data combinada); sem nenhuma, hoje."""
    if cancelled.get('prevista'):
        return cancelled['prevista']
    others = sorted(r['prevista'] for i, r in work_before.items() if i != cancelled_id and r.get('prevista'))
    others = others or sorted(r['prevista'] for i, r in (cancelled_rows or {}).items() if i != cancelled_id and r.get('prevista'))
    return others[0] if others else day


def scenario_problems(probe, answer):
    """Conferência própria de um cenário do trabalho ligado ao turno (decisões 1, 5, 6, 7, 8, 9 e 10 da #58, e as regras do
    coordenador do #47 que as seguem), passo a passo, contra a conta da base. Depois de cada passo (e de refazê-lo), com o turno
    encerrado, a soma do trabalho (mesmo cliente e dia) é max(total do turno calculado aqui, base, recebido) − cancelado, em que:
    - base: o que o trabalho tinha antes do turno (corrigido quando o dono edita o valor dela);
    - cancelado: o que o dono cancelou depois do encerramento, se é a base (recebida ou não, decisão 9) ou se não estava recebido;
      um recebido que não é a base, cancelado, volta a receber na hora (decisão 10) e não sai da conta.
    E ainda: o que já foi recebido não muda; nada cancelado volta; cancelar a base ou o que falta receber não recria nada; "Recebi" e
    "Outro valor" quitam o trabalho do mais antigo ao mais novo; o Desfazer de cada passo volta exatamente ao estado de antes
    (lançamentos e comandas); e refazer dá o mesmo resultado."""
    problems = {key: 0 for key in SCENARIO_PROBLEMS}
    steps = (answer or {}).get('passos')
    if not steps:
        problems['recusado'] += 1
        return problems
    settled = probe['turno'] in (steps[0]['antes'].get('consolidados') or {})
    start = _work_entries(steps[0]['antes'], probe)
    base_ids = {i for i, r in start.items() if r['turno'] != probe['turno']}
    base_value = sum(start[i]['valor'] for i in base_ids)
    owner_cancelled = {}  # o que o dono cancelou e sai da conta (a base, ou o que não estava recebido), com o valor de antes
    split_base = False
    owner_adjust = 0  # correções explícitas do dono num a receber que não é a base: valem nos dois sentidos
    for index, step in enumerate(steps):
        before, day = step['antes'], probe['relogio'][:10]
        if index < len(probe.get('passos') or ()):
            step = dict(step, pedido=probe['passos'][index].get('pedido'))
        if step.get('nao_aplicavel'):
            break
        if step['acao'] == 'comanda' and owner_cancelled and not _work_entries(before, probe):
            # Trabalho inteiro cancelado pelo dono: a comanda é recusada e nada volta.
            problems['recusa_esperada'] += step['status'] == 200 or _active_view(step['depois']) != _active_view(before)
            break
        target = step.get('cancelado')
        old_target = (before['lancamentos'].get(target) or {}) if target else {}
        # Decisão 11: o recebido cancelado volta a receber, seja da base ou não; a decisão 9 (sai da conta) vale para o que não
        # estava recebido (a base a receber ou programada, a diferença).
        if step['acao'] == 'cancelar' and target and old_target.get('situacao') != 'received':
            owner_cancelled[target] = old_target.get('valor') or 0
        if step['acao'] in ('receber_valor', 'receber_tudo') and step.get('alvo') in base_ids:
            split_base = True  # base paga em parte: corrigir uma parte dela não aumenta o que o trabalho vale (nada passa do turno)
        edited_before = (before['lancamentos'].get(step.get('editado')) or {}) if step.get('editado') else {}
        if step['acao'] == 'editar' and step['status'] == 200 and step.get('editado') not in base_ids \
                and edited_before.get('situacao') in ('pending', 'scheduled'):
            # Decisão do responsável técnico ("a edição do dono é mantida"): a correção do dono entra na conta como ajuste do dono.
            # O valor que o dono digitou (não o que ficou gravado): uma conta que desfaz a correção não pode se dar razão.
            asked = step.get('valor_editado')
            owner_adjust += (asked if asked is not None else (step['depois']['lancamentos'].get(step['editado']) or {}).get('valor', 0)) \
                - edited_before.get('valor', 0)
        if step['acao'] == 'editar' and step.get('editado') in base_ids and step['status'] == 200 and not split_base:
            base_value += (step['depois']['lancamentos'].get(step['editado']) or {}).get('valor', 0) - \
                (before['lancamentos'].get(step['editado']) or {}).get('valor', 0)
        if settled and step['acao'] in ('comanda', 'cancelar_comanda'):
            problems['recusa_esperada'] += step['status'] == 200 or _active_view(step['depois']) != _active_view(before)
            break
        if step['status'] != 200:
            problems['recusado'] += 1
            break
        snapshots = [step['depois']] + ([step['refeito']] if step.get('refazer') == 200 else [])
        kind = probe.get('tipo_renda') or 'freelance'
        if kind == 'project':
            # A meta do mês só conta freelance: nada no contador de projeto a muda.
            first = steps[0].get('mensal_antes')
            problems['meta_mensal_mudou'] += sum(1 for key in ('mensal_depois', 'mensal_refeito')
                                                 if step.get(key) is not None and first is not None and step[key] != first)
        for after in snapshots:
            same = [r for i, r in after['lancamentos'].items() if i not in steps[0]['antes']['lancamentos'] and r['situacao'] != 'cancelled'
                    and place_key((after.get('origens') or {}).get(i)) == place_key(probe['origem'])]
            problems['tipo_errado'] += sum(1 for r in same if (r['tipo'] or 'freelance') != kind
                                           or (kind == 'project' and str(r.get('rotulo') or '').casefold().startswith('restante do turno')))
            total = shift_total(after, probe['turno'])
            work, work_before = _work_entries(after, probe), _work_entries(before, probe)
            received = sum(r['valor'] for r in work.values() if r['situacao'] == 'received')
            if total is not None:
                gone = sum(v for i, v in owner_cancelled.items() if (after['lancamentos'].get(i) or {}).get('situacao') == 'cancelled')
                problems['soma_errada'] += sum(r['valor'] for r in work.values()) != max(max(total, base_value, received) + owner_adjust - gone, 0)
            elif step['acao'] in ('receber_valor', 'receber_tudo'):
                problems['soma_errada'] += sum(r['valor'] for r in work.values()) != sum(r['valor'] for r in work_before.values())
            if step['acao'] == 'cancelar' and old_target.get('situacao') != 'received':
                problems['recriado'] += any(i not in before['lancamentos'] and r['situacao'] != 'cancelled' for i, r in after['lancamentos'].items())
            if step['acao'] == 'cancelar' and old_target.get('situacao') == 'received':
                grown = [r for i, r in work.items() if r['situacao'] in ('pending', 'scheduled')
                         and (i not in work_before or r['valor'] > work_before[i]['valor'])]
                dropped = {i: r for i, r in before['lancamentos'].items() if r['situacao'] == 'cancelled' and r['trabalho'] == probe['dia']
                           and place_key((before.get('origens') or {}).get(i)) == place_key(probe['origem'])}
                expected_due = returning_due(old_target, work_before, target, day, dropped)
                problems['previsao_errada'] += not grown or any(r['prevista'] != expected_due for r in grown)
            if step['acao'] == 'encerrar' and base_ids:
                # A diferença criada no encerramento com "Sim" fica com a previsão do lançamento que já existia; sem ela, a do diálogo
                # (a sonda não manda data de pagamento: o dia do fim).
                due = {before['lancamentos'][i]['prevista'] for i in base_ids if (before['lancamentos'].get(i) or {}).get('prevista')}
                due = due or {(step.get('pedido') or {}).get('date')}
                problems['previsao_errada'] += any(r['prevista'] not in due for i, r in work.items()
                                                   if i not in work_before and r['situacao'] in ('pending', 'scheduled'))
            for ident, row in before['lancamentos'].items():
                later = after['lancamentos'].get(ident) or {}
                if ident in (target, step.get('editado')):
                    continue
                if row['situacao'] == 'received' and any(later.get(f) != row[f] for f in ('situacao', 'valor', 'recebido_em')):
                    problems['recebido_mudou'] += 1
                if row['situacao'] == 'cancelled' and later.get('situacao') != 'cancelled':
                    problems['ressuscitado'] += 1
            if step['acao'] in ('receber_valor', 'receber_tudo'):
                sent = step.get('valor_recebido') if step['acao'] == 'receber_valor' else (before['lancamentos'].get(step.get('alvo')) or {}).get('valor')
                problems['parcial_errado'] += _settlement_problem(work_before, work, sent or 0, day, step.get('alvo'))
        changed = _active_view(step['depois']) != _active_view(before) or _active_tickets(step['depois']) != _active_tickets(before)
        if not step.get('evento'):
            problems['sem_desfazer'] += changed
        elif step.get('desfazer') != 200 or _active_view(step['desfeito']) != _active_view(before) \
                or _active_tickets(step['desfeito']) != _active_tickets(before):
            problems['desfazer_errado'] += 1
        elif step.get('refazer') != 200 or _redo_view(before, step['refeito']) != _redo_view(before, step['depois']):
            problems['refazer_diferente'] += 1
    return problems


def no_month(answer):
    return bool(((answer or {}).get('meta') or {}).get('sem_mes'))


def meta_problems(probe, answer, reference=None):
    """Conferência própria da sonda da meta mensal: com a pasta de backups normal, a meta muda para o valor pedido depois de UM
    backup novo e íntegro; sem escrita nela, a meta é recusada e não muda."""
    problems = {key: 0 for key in META_PROBLEMS}
    meta = (answer or {}).get('meta') or {}
    if not answer or meta.get('sem_mes'):
        # A tela não oferece mês (meta geral vencida, antes de criar a seguinte): sem verificação, mas não é defeito se a publicada,
        # na mesma cópia, também não oferece. Uma candidata que deixa de oferecer o mês reprova.
        problems['sem_mes'] += not (answer and no_month(reference))
        return problems
    changed_ledger = answer['antes']['lancamentos'] != answer['depois']['lancamentos']
    if probe['variante'] == 'normal':
        if not answer['aceito']:
            problems['recusada'] += 1
            return problems
        problems['sem_backup'] += meta.get('novos_backups') != 1
        problems['backup_invalido'] += meta.get('integros') != meta.get('novos_backups') or not meta.get('integros')
        problems['backup_depois'] += meta.get('antes_da_meta') != meta.get('novos_backups') or not meta.get('antes_da_meta')
        problems['meta_errada'] += not meta.get('mudou') or not meta.get('valor_pedido') or changed_ledger
        return problems
    if not meta.get('bloqueada'):
        problems['sem_bloqueio'] += 1  # a pasta continuou gravável (por exemplo, rodando como root): sem verificação
        return problems
    problems['aceita_sem_backup'] += answer['aceito']
    problems['mudou_sem_backup'] += bool(meta.get('mudou')) or bool(meta.get('novos_backups')) or changed_ledger
    return problems


def kind_changes(answer):
    """Lançamentos que mudaram de tipo de renda numa sonda (também em cada passo de um cenário). Projeto nunca vira freelance, e
    nenhum tipo muda por uma gravação do painel."""
    if not answer:
        return 0
    pairs = [(answer.get('antes'), answer.get('depois'))] + [(step.get('antes'), step.get(key)) for step in answer.get('passos') or ()
                                                            for key in ('depois', 'refeito') if step.get(key)]
    count = 0
    for before, after in pairs:
        if not before or not after:
            continue
        for ident, row in before['lancamentos'].items():
            later = after['lancamentos'].get(ident)
            if later and (later['tipo'] or 'freelance') != (row['tipo'] or 'freelance'):
                count += 1
    return count


def published_wrong(probe, answer):
    """Conferência própria da publicada (na referência e na reversão). Uma publicada que já tem a decisão 7 (o restante a receber
    do recebimento de outro valor) também está certa."""
    if probe['tipo'] == 'receber_chat':
        decided = Approved([{'id': 'publicada', 'tipo': 'turno.conta_unica'}])
        return write_problem(probe, answer) and write_problem(probe, answer, decided)
    return write_problem(probe, answer)


def write_problem(probe, answer, approved=None):
    """Conferência própria de uma sonda de gravação. Devolve True quando o resultado está errado."""
    if probe['tipo'] == 'formulario':
        return any(form_problems(probe, answer, approved).values())
    if probe['tipo'] == 'meta':
        return any(meta_problems(probe, answer, answer).values())
    if not answer or not answer['aceito']:
        return True
    if probe['tipo'] == 'exportar':
        return not answer.get('tabelas') or not answer['tabelas'].get('ledger')
    before, after = answer['antes']['lancamentos'], answer['depois']['lancamentos']
    new = [after[i] for i in set(after) - set(before)]
    others = [i for i in before if i != probe.get('lancamento')]
    if any(_changed(f, before[i][f], after.get(i, {}).get(f, object())) for i in others for f in ('valor', 'prevista', 'situacao', 'recebido_em', 'trabalho', 'turno')):
        return True
    expected = probe.get('esperado') or {}
    if probe['tipo'] in ('lancar', 'acordo'):
        return len(new) != 1 or any(new[0][k] != v for k, v in expected.items())
    if probe['tipo'] == 'desfazer':
        return any(row['situacao'] != 'cancelled' for row in new)
    if probe['tipo'] == 'horas_turno':
        return False  # conferida pela regra declarada (hours_shift_problem); a reversão compara com a publicada antes da candidata
    if probe['tipo'] == 'horas_base':
        return not (answer.get('horas_base') or {}).get('lancado') and not (answer.get('horas_base') or {}).get('sem_cliente')
    if probe['tipo'] == 'horas':
        # Um lançamento novo (o trabalho em valor), a receber, com 10 horas de valor; as horas com "Sim" não criam nada nem mudam o valor.
        info = answer.get('horas') or {}
        if info.get('sem_cliente'):
            return False
        return not info.get('lancado') or len(new) != 1 or new[0]['situacao'] != 'pending' or new[0]['valor'] != info.get('valor_hora', 0) * 10 \
            or new[0]['trabalho'] != probe['dia']
    if probe['tipo'] == 'restante':
        # Duas vezes R$ 10,00: R$ 20,00 recebidos na data, e um só a receber com o resto, a previsão, o dia e o tipo da linha.
        rows = [after[i] for i in set(after) - set(before)] + [after.get(probe['lancamento']) or {}]
        got = [r for r in rows if r.get('situacao') == 'received']
        owed = [(r['valor'], r['prevista'], r['trabalho'], r['tipo'] or 'freelance') for r in rows if r.get('situacao') in ('pending', 'scheduled')]
        return sum(r['valor'] for r in got) != 2000 or any(r['recebido_em'] != expected['recebido_em'] for r in got) \
            or owed != [(expected['valor'] - 2000, expected['prevista'], expected['trabalho'], expected['tipo'])]
    row = after.get(probe['lancamento']) or {}
    if probe['tipo'] == 'receber_linha' and not (approved is not None and approved.has('turno.conta_unica')):
        return False  # sem a decisão 7 declarada, vale a comparação com a publicada
    if probe['tipo'] in ('receber_chat', 'receber_linha') and approved is not None and approved.has('turno.conta_unica'):
        # Decisões 7 e 8 (declaradas): o cartão de uma linha com valor menor é parcial dessa linha: entra o valor enviado, recebido na
        # data informada, e o restante fica nela, com a previsão, o tipo e o dia dela; a soma não muda.
        old = before.get(probe['lancamento']) or {}
        rows = [after[i] for i in set(after) - set(before)] + ([row] if row else [])
        got = [r for r in rows if r['situacao'] == 'received']
        owed = sorted((r['valor'], r['prevista'], r['trabalho'], r['tipo'] or 'freelance') for r in rows if r['situacao'] in ('pending', 'scheduled'))
        return sum(r['valor'] for r in got) != expected['valor'] or any(r['recebido_em'] != expected.get('recebido_em') for r in got) \
            or owed != [((old.get('valor') or 0) - expected['valor'], old.get('prevista'), old.get('trabalho'), old.get('tipo') or 'freelance')]
    return bool(new) or any(row.get(k) != v for k, v in expected.items())


def export_differs(answer, reference):
    """Exportação: cada tabela que a publicada exporta sai também, com as mesmas linhas (tabela nova da migração pode aparecer)."""
    if not answer or not reference or 'tabelas' not in (reference or {}):
        return False
    mine, theirs = answer.get('tabelas') or {}, reference.get('tabelas') or {}
    # Tabelas com os dados do dono (meta pode ganhar a marca de uma migração, e o histórico, os eventos dela).
    kept = FINANCIAL_TABLES + ('agenda', 'entry_notes', 'messages', 'proposals')
    return any(mine.get(name) != count for name, count in theirs.items() if name in kept)


def rule_writes(probes, candidate_answers, published_before, published_after, approved=None):
    """Sondas de gravação: a candidata grava o esperado e igual à publicada; e a publicada, depois da candidata (a reversão), grava
    igual ao que gravava antes dela (um gatilho, uma coluna nova ou uma restrição trocada pela migração aparecem aqui).

    Formulário (#58): com a pergunta declarada, a candidata é conferida pelo esperado (pergunta, "Sim" sem lançamento novo, "Não"
    com um novo) e, se a publicada não pergunta, sem comparação com ela; a publicada é conferida só contra ela mesma (reversão).
    Meta mensal: candidata e publicada conferidas pelo esperado (backup novo e íntegro; sem escrita nos backups, recusa)."""
    approved = approved if approved is not None else Approved()
    writes = [p for p in probes if p['tipo'] in WRITE_TYPES]
    if candidate_answers is None or published_before is None or published_after is None:
        return False, ['sem verificação: uma das execuções das sondas não terminou']
    cand = dict(zip(range(len(probes)), candidate_answers))
    reference = [p for p in probes if p['tipo'] in WRITE_TYPES + ('encerrar',)]
    before = dict(zip(map(id, reference), published_before))
    after = dict(zip(map(id, reference), published_after))
    wrong = differs = declared_skip = month_missing = scenarios = 0
    scenario = {key: 0 for key in SCENARIO_PROBLEMS}
    hours_below = {'sondas': 0, 'erradas': 0, 'turno': 0}
    form = {key: 0 for key in FORM_PROBLEMS}
    meta = {key: 0 for key in META_PROBLEMS}
    kinds = sum(kind_changes(cand.get(i)) for i, p in enumerate(probes) if p['tipo'] in WRITE_TYPES + ('encerrar',))
    for index, probe in enumerate(probes):
        if probe['tipo'] not in WRITE_TYPES:
            continue
        answer, reference_answer = cand.get(index), before.get(id(probe))
        if probe['tipo'] == 'cenario':
            scenarios += 1
            if approved.has('turno.conta_unica'):
                found = scenario_problems(probe, answer)
                for key, value in found.items():
                    scenario[key] += value
                wrong += any(found.values())
                if not any(found.values()):
                    approved.allows('turno.conta_unica')
                declared_skip += 1  # a publicada não tem a conta única do trabalho: a candidata fica com a conta da base, declarada
            else:
                differs += effect(answer) != effect(reference_answer)
            continue
        if probe['tipo'] in ('horas_base', 'horas_turno') and approved.has('conta.horas_abaixo_da_base'):
            bad = hours_below_base_problem(probe, answer) if probe['tipo'] == 'horas_base' else hours_shift_problem(probe, answer)
            hours_below['turno'] += probe['tipo'] == 'horas_turno' and ((answer or {}).get('horas_turno') or {}).get('encerrou') == 200
            wrong += bad
            hours_below['sondas'] += 1
            hours_below['erradas'] += bad
            if not bad:
                approved.allows('conta.horas_abaixo_da_base')
            declared_skip += 1  # a publicada deixa as horas fora da conta (o defeito corrigido): sem comparação com ela
            continue
        if probe['tipo'] in ('formulario', 'meta'):
            found = form_problems(probe, answer, approved) if probe['tipo'] == 'formulario' else meta_problems(probe, answer, reference_answer)
            month_missing += probe['tipo'] == 'meta' and no_month(answer) and no_month(reference_answer)
            totals = form if probe['tipo'] == 'formulario' else meta
            for key, value in found.items():
                totals[key] += value
            wrong += any(found.values())
        else:
            wrong += write_problem(probe, answer, approved)
        if probe['tipo'] in ('receber_chat', 'receber_linha') and approved.has('turno.conta_unica') and answer and answer.get('aceito') \
                and not write_problem(probe, answer, approved):
            approved.allows('turno.conta_unica')
            declared_skip += 1  # decisão 7: a publicada troca o valor do lançamento; a candidata deixa o restante (conferido acima)
            continue
        if probe['tipo'] == 'formulario' and probe['resposta'] == 'sim' and approved.has('formulario.pergunta_mesmo_trabalho') \
                and not (reference_answer or {}).get('perguntas'):
            declared_skip += 1  # "Sim": a publicada não pergunta; a candidata fica com as conferências próprias, declaradas
            continue
        if probe['tipo'] == 'formulario' and (reference_answer or {}).get('encerrou', 200) != 200 \
                and approved.allows('encerramento.publicada_sem_referencia'):
            declared_skip += 1  # a publicada nem encerra este turno (o mesmo caso declarado no encerramento): sem referência
            continue
        if probe['tipo'] == 'formulario' and answer and reference_answer and answer.get('valor') != reference_answer.get('valor') \
                and probe['aberto'] and approved.allows('encerramento.diferenca_a_receber'):
            declared_skip += 1  # o lançamento do turno vale outro tanto pela diferença declarada no encerramento: o "Não" lança outro valor
            continue
        if probe['tipo'] == 'formulario':
            # "Não": a publicada grava o mesmo trabalho novo, sem perguntar; o efeito tem de ser o mesmo (sem contar a pergunta).
            without = lambda found: {k: v for k, v in (effect(found) or {}).items() if k != 'perguntou'}
            differs += without(answer) != without(reference_answer)
            continue
        differs += effect(answer) != effect(reference_answer) or export_differs(answer, reference_answer)
    reverted_wrong = sum(1 for probe in reference if effect(after.get(id(probe))) != effect(before.get(id(probe)))
                         or export_differs(after.get(id(probe)), before.get(id(probe)))
                         or (probe['tipo'] in WRITE_TYPES and probe['tipo'] not in ('formulario', 'cenario') and published_wrong(probe, before.get(id(probe)))))
    forms = [p for p in writes if p['tipo'] == 'formulario']
    not_applicable = sum(1 for i, p in enumerate(probes) if p['tipo'] == 'formulario' and (cand.get(i) or {}).get('aplicavel') is False)
    metas = [p for p in writes if p['tipo'] == 'meta']
    ok = not wrong and not differs and not reverted_wrong and bool(forms) and len(metas) == 2 and not kinds
    lines = [f'{len(writes)} sondas de gravação (lançar, lançar e desfazer, exportar, receber inteiro pela lista, receber em parte pelo chat, '
             f'meta mensal e formulário depois do turno): {wrong} com resultado da candidata diferente do esperado, {differs} diferentes da publicada'
             + (f', {declared_skip} sem comparação declarada (a publicada não pergunta "É o mesmo trabalho?" no formulário, ou nem encerra o turno)'
                if declared_skip else ''),
             f'formulário e cartão do chat (mesmo cliente e dia; {len({p["turno"] for p in forms if p["aberto"]})} turno(s) aberto(s) encerrado(s) '
             f'antes, {len({p["turno"] for p in forms if p["turno"] and not p["aberto"]})} já encerrado(s) e '
             f'{sum(1 for p in forms if p["variante"] == "programado")} trabalho(s) feito(s) sobre programado; mesmo valor com "Sim" e "Não", '
             f'menor e maior com "Sim"): {len(forms)} sonda(s); '
             f'{form["encerramento"]} com o encerramento antes recusado; {form["sem_lancamento_do_turno"]} sem lançamento do turno; '
             f'{form["recusado"]} recusada(s); {form["sem_pergunta"]} sem a pergunta "É o mesmo trabalho?"; '
             f'{form["pergunta_nao_declarada"]} com a pergunta não declarada; {form["turno_fora_dos_candidatos"]} sem o lançamento do turno entre os candidatos; '
             f'{form["duplicado"]} com lançamento duplicado; {form["soma_mudou"]} com a soma mudando no "Sim"; '
             f'{form["novo_errado"]} sem exatamente um lançamento novo certo no "Não"; {form["sim_errado"]} com o lançamento escolhido no "Sim" '
             f'diferente do esperado (situação, recebimento, valor, data prevista, tipo, forma ou dia); {form["restante_errado"]} com o restante '
             f'do recebimento parcial errado; {form["outro_mudou"]} com outro lançamento mudando; {not_applicable} sem a receber para o '
             f'recebimento parcial ou maior (o lançamento do turno já estava recebido)',
             f'meta mensal pela tela: {len(metas)} sonda(s); {meta["sem_mes"]} sem o mês que a publicada oferece; {meta["recusada"]} recusada(s) com a pasta de '
             f'backups normal; {meta["sem_backup"]} sem exatamente um backup novo; {meta["backup_invalido"]} com backup sem integrity_check ok '
             f'ou incompleto; {meta["backup_depois"]} com o backup feito depois (já com a meta nova); {meta["meta_errada"]} com a meta diferente do pedido; {meta["sem_bloqueio"]} sem como bloquear a pasta de backups '
             f'(sem verificação); {meta["aceita_sem_backup"]} aceita(s) sem poder fazer backup; {meta["mudou_sem_backup"]} com a meta ou os dados '
             f'mudando sem backup' + (f'; SEM VERIFICAÇÃO em {month_missing}: nesta base a tela não oferece mês para a meta (meta geral '
                                       f'vencida), nem na publicada' if month_missing else ''),
             f'trabalho ligado ao turno (encerrar, receber parte, comanda depois do encerramento e cancelar a comanda, cada passo desfeito '
             f'e refeito): {scenarios} cenário(s)' + (f'; {scenario["recusado"]} com passo recusado; {scenario["recusa_esperada"]} aceitando comanda '
             f'em turno de total consolidado; {scenario["soma_errada"]} com a soma do trabalho diferente do total do turno calculado da base; '
             f'{scenario["recebido_mudou"]} com recebido mudando; {scenario["ressuscitado"]} com lançamento cancelado voltando; '
             f'{scenario["parcial_errado"]} com o recebimento de outro valor errado (recebido, restante, data prevista ou dia); '
             f'{scenario["recriado"]} com lançamento recriado depois de o dono cancelar a base ou a diferença; '
             f'{scenario["previsao_errada"]} com a previsão errada no que volta a receber ou na diferença do encerramento; '
             f'{scenario["tipo_errado"]} com tipo de renda errado (projeto virando freelance) ou com o nome "Restante do turno" num projeto; '
             f'{scenario["meta_mensal_mudou"]} com a meta do mês mudando no contador de projeto; '
             f'{scenario["sem_desfazer"]} sem Desfazer; {scenario["desfazer_errado"]} com o Desfazer sem voltar ao estado de antes; '
             f'{scenario["refazer_diferente"]} refeitos com outro resultado' if approved.has('turno.conta_unica') else
             ', comparados com a publicada (sem a mudança turno.conta_unica declarada)'),
             f'tipo de renda: {kinds} lançamento(s) mudando de tipo nas sondas (projeto nunca vira freelance)',
             f'reversão (a publicada sobre uma cópia do banco depois da candidata): {len(reference)} sondas, incluindo encerramentos; '
             f'{reverted_wrong} falharam ou gravaram diferente do que a publicada grava antes da candidata']
    if not forms:
        lines.append('sem turno na base para a sonda do formulário: sem verificação')
    if approved.has('acordo.previsao_combinada'):
        found_ok, found_lines = agreement_check(probes, cand)
        ok = ok and found_ok
        lines += found_lines
        if found_ok:
            approved.allows('acordo.previsao_combinada')
    if approved.has('relatorio.horas_medida_mais_recente'):
        items = [(p, cand.get(i)) for i, p in enumerate(probes) if p['tipo'] == 'horas']
        measured = [((a or {}).get('horas') or {}) for _, a in items]
        usable = [m for m in measured if not m.get('sem_cliente')]
        wrong_time = sum(1 for m in usable if m.get('medidas') != [180, 120])
        ok = ok and bool(items) and not wrong_time
        if usable and not wrong_time:
            approved.allows('relatorio.horas_medida_mais_recente')
        lines.append(f'horas com "Sim" sem diferença (decisão 13): {len(usable)} sonda(s) (trabalho de 10 h lançado em valor, depois 3 h e 2 h com '
                     f'"Sim"); {wrong_time} com o tempo do relatório diferente da medida mais recente (180 e depois 120 minutos)'
                     + ('; SEM VERIFICAÇÃO: nenhum cliente por hora com valor da hora na base' if not usable else ''))
    if approved.has('conta.horas_abaixo_da_base'):
        ok = ok and hours_below['sondas'] > 0
        lines.append(f'horas com "Sim" na conta do trabalho (decisão 13): {hours_below["sondas"]} sonda(s) (sem turno: base de 10 h ou 2 h em valor, '
                     f'uma ou duas medidas com "Sim", a raiz corrigida ou cancelada e um "Recebi"; com turno: {hours_below["turno"]}, o turno encerrado, '
                     f'5 h e 4 h com "Sim" e um "Recebi"); {hours_below["erradas"]} com o trabalho diferente de max(max(W, base) + ajustes − cancelados, '
                     f'recebido), com a base de cada medida = o lançado no momento dela, ou com o "Recebi" mudando o valor do trabalho'
                     + ('; com turno SEM VERIFICAÇÃO nesta base (nenhum turno aberto por hora sem comissão)' if not hours_below['turno'] else ''))
    if approved.has('texto.restante_sem_encadear'):
        made, chained = rest_labels(probes, cand)
        ok = ok and not chained
        if not chained and made:
            approved.allows('texto.restante_sem_encadear')
        lines.append(f'nome do restante (#63): {made} restante(s) de um restante criado(s) nas sondas; {chained} com "Restante de Restante"'
                     + ('; SEM VERIFICAÇÃO nesta base: nenhuma sonda recebeu em parte um restante' if not made else ''))
    return ok, lines


def hours_below_base_problem(probe, answer):
    """Decisão 13, horas com "Sim" na conta do trabalho: valor = max(max(W, base) + ajustes − cancelados, recebido), com a base de cada
    medida = o que estava lançado no momento dela (com as diferenças), corrigido pela raiz. Os lançamentos ativos do trabalho somam o
    esperado da sonda (em meias horas), a raiz corrigida fica com o valor pedido, nenhum outro lançamento muda e o "Recebi" não muda
    o valor do trabalho."""
    info = (answer or {}).get('horas_base') or {}
    if info.get('sem_cliente'):
        return False
    if not answer or not answer.get('aceito') or not info.get('lancado'):
        return True
    before, after = answer['antes']['lancamentos'], answer['depois']['lancamentos']
    if any(_changed(f, before[i][f], after.get(i, {}).get(f, object())) for i in before for f in ('valor', 'prevista', 'situacao', 'recebido_em')):
        return True
    new = {i: after[i] for i in set(after) - set(before)}
    rate = info['valor_hora']
    active = [r for r in new.values() if r['situacao'] != 'cancelled']
    base = new.get(info['base']) or {}
    if probe['variante'] == 'cancelar':
        wrong_base = base.get('situacao') != 'cancelled'
    else:
        wrong_base = base.get('valor') != rate * probe['novo_meias'] // 2
    expected = rate * probe['esperado_meias'] // 2
    paid = [r for r in active if r['situacao'] == 'received']
    if probe.get('turno') and info.get('apos_turno') != rate * probe['esperado_turno_meias'] // 2:
        return True
    if probe.get('recebi'):
        return wrong_base or info.get('apos_acao') != expected or info.get('apos_recebi') != expected or sum(r['valor'] for r in paid) != info.get('recebi') \
            or sum(r['valor'] for r in active) != expected
    return sum(r['valor'] for r in active) != expected or bool(paid) or wrong_base or info.get('apos_acao') != expected


def hours_shift_problem(probe, answer):
    """Decisão 13 com turno (comportamento da 3.6.0): horas com "Sim" DEPOIS do turno encerrado do mesmo trabalho não viram medida. Depois
    de 5 h e 4 h com "Sim" pelo formulário, o trabalho continua com o total do turno, e o "Recebi" não muda o valor do trabalho. (O aviso
    "As horas desse dia já estão no turno encerrado" é do "Registrar ganhos" da agenda, na 3.6.0 e na 3.7.0; o formulário diz "nada novo
    foi lançado": o aviso só é contado.)"""
    info = (answer or {}).get('horas_turno') or {}
    if info.get('encerrou') != 200:
        return True
    if not answer.get('aceito'):
        return True
    expected = info['total']
    return info.get('apos_medidas') != expected or ('recebi' in info and (info.get('apos_recebi') != expected
                                                                         or info.get('recebido_depois') != info.get('recebido_antes') + info['recebi']))


def agreement_check(probes, cand):
    """Acordo do cliente (#29, 3.7.0), mudança declarada: o prazo habitual é gravado, nenhum lançamento muda com isso, e o trabalho
    lançado depois com a data prevista combinada fica com essa data (a previsão do acordo é só sugestão da tela, para o campo vazio)."""
    found = {'sem_sonda': 0, 'sem_cliente': 0, 'recusado': 0, 'nao_gravado': 0, 'lancamento_mudou': 0, 'lancamento_errado': 0, 'data_trocada': 0}
    items = [(p, cand.get(i)) for i, p in enumerate(probes) if p['tipo'] == 'acordo']
    found['sem_sonda'] = int(not items)
    for probe, answer in items:
        info = (answer or {}).get('acordo') or {}
        if info.get('sem_cliente'):
            found['sem_cliente'] += 1
            continue
        found['recusado'] += info.get('status') != 200 or not (answer or {}).get('aceito')
        found['nao_gravado'] += not info.get('gravado')
        found['lancamento_mudou'] += info.get('lancamentos_mudaram') is not False
        if answer and answer.get('aceito'):
            before, after = answer['antes']['lancamentos'], answer['depois']['lancamentos']
            new = [after[i] for i in set(after) - set(before)]
            found['lancamento_errado'] += write_problem(probe, answer)
            found['data_trocada'] += any(row['prevista'] != probe['data'] for row in new)
    line = (f'acordo do cliente (#29): {len(items)} sonda(s) (prazo de {probes and next((p["prazo"] for p in probes if p["tipo"] == "acordo"), 0)} dias '
            f'gravado e trabalho lançado com a data combinada); {found["recusado"]} recusada(s); {found["nao_gravado"]} sem o prazo gravado; '
            f'{found["lancamento_mudou"]} com lançamento mudando ao gravar o acordo; {found["lancamento_errado"]} sem exatamente o lançamento '
            f'pedido; {found["data_trocada"]} com a data combinada trocada pela do acordo'
            + ('; SEM VERIFICAÇÃO: nenhum cliente de valor fixo na base' if found['sem_cliente'] else ''))
    return not any(v for k, v in found.items() if k != 'sem_cliente'), [line]


def rest_labels(probes, cand):
    """Restante de um restante (#63) nas sondas da candidata: (criados, com "Restante de Restante"). Um restante de um restante é
    um lançamento novo "Restante..." num passo em que um "Restante..." que já existia ficou recebido. Os nomes ficam aqui."""
    made = chained = 0
    steps = []
    for i, probe in enumerate(probes):
        answer = cand.get(i) or {}
        if probe['tipo'] == 'cenario':
            steps += [(s.get('antes'), s.get('depois')) for s in answer.get('passos') or []]
            steps += [(s.get('desfeito'), s.get('refeito')) for s in answer.get('passos') or [] if s.get('refeito')]
        elif probe['tipo'] == 'restante' and answer.get('aceito'):
            # Parcial da linha e parcial do restante: o segundo restante é o restante de um restante.
            b, a = answer['antes']['lancamentos'], answer['depois']['lancamentos']
            rests = [a[i] for i in set(a) - set(b) if str(a[i].get('rotulo') or '').startswith('Restante')]
            made += len(rests) == 2
            chained += sum(1 for r in rests if str(r.get('rotulo') or '').startswith('Restante de Restante'))
        elif answer.get('antes') and answer.get('depois'):
            steps.append((answer['antes'], answer['depois']))
    for before, after in steps:
        if not before or not after:
            continue
        b, a = before['lancamentos'], after['lancamentos']
        label = lambda row: str(row.get('rotulo') or '')
        paid_rest = any(label(row).startswith('Restante') and row['situacao'] != a.get(i, {}).get('situacao') for i, row in b.items())
        for ident in set(a) - set(b):
            if label(a[ident]).startswith('Restante de Restante'):
                chained += 1
            if paid_rest and label(a[ident]).startswith('Restante'):
                made += 1
    return made, chained


# --------------------------------------------------------------------------------------------------------------------
DISK_FULL = ('Faltou espaço em disco em {base} durante a homologação. Nada foi aprovado: isso não é um defeito da candidata. '
             'Libere espaço e rode de novo.')


def no_space(error):
    """Falta de espaço em disco, vinda do sistema ou do SQLite."""
    import errno
    return (isinstance(error, OSError) and error.errno == errno.ENOSPC) or \
        (isinstance(error, sqlite3.Error) and ('full' in str(error).lower() or 'no space' in str(error).lower()))


def default_moment():
    now = datetime.now(TZ) if TZ is not None else datetime.now()
    return now.date().isoformat(), now.strftime('%H:%M')


def cleanup(work):
    """Apaga a cópia com os sinais suspensos (um segundo Ctrl+C não a deixa pela metade). Devolve True só se a pasta sumiu."""
    handlers = {}
    for name in ('SIGINT', 'SIGTERM', 'SIGHUP'):
        if hasattr(signal, name):
            try:
                handlers[name] = signal.signal(getattr(signal, name), _ignore)
            except ValueError:  # fora da linha principal: sem como suspender
                pass
    try:
        for _ in range(10):
            shutil.rmtree(work, ignore_errors=True)
            if not work.exists():
                break
            time.sleep(0.2)
        return not work.exists()
    finally:
        if not _IGNORE_AFTER_CLEANUP:
            for name, handler in handlers.items():
                signal.signal(getattr(signal, name), handler)


def default_changes(candidate):
    """mudancas_aprovadas.json que vem com o pacote extraído (pasta do pacote ou scripts/), quando não se informa nenhum."""
    folder = Path(candidate).expanduser().resolve()
    return [path for path in (folder / 'mudancas_aprovadas.json', folder / 'scripts' / 'mudancas_aprovadas.json') if path.is_file()][:1]


def homologar(dados, publicada, candidata, dia=None, hora=None, trabalho=None, out=print, tempo_limite=TIME_LIMIT, mudancas=None,
              folga_disco=None, versao=None):
    """Roda a homologação. Devolve (aprovado, relatório); o relatório só tem regras e contagens.

    ``mudancas``: arquivos mudancas_aprovadas.json (padrão: o do pacote extraído, se houver). ``versao``: a da candidata quando ela
    é uma pasta de código (o pacote extraído traz a dele no manifest.json); o arquivo de mudanças precisa ser dessa versão."""
    versao = candidate_version(candidata, versao)
    approved = load_changes(mudancas if mudancas is not None else default_changes(candidata), versao)
    published, candidate = code_folder(publicada, '--publicada'), code_folder(candidata, '--candidata')
    database, config = data_source(dados)
    today, now = default_moment()
    day = dia or today
    try:
        date.fromisoformat(day)
        clock = datetime.strptime(hora or now, '%H:%M').strftime('%H:%M:%S')
    except ValueError:
        raise HomologacaoError('Use --dia AAAA-MM-DD e --hora HH:MM.') from None
    moment = f'{day}T{clock}'
    base = Path(trabalho).expanduser().resolve() if trabalho else Path(tempfile.gettempdir()).resolve()
    if not base.is_dir():
        raise HomologacaoError(f'--trabalho: {base} não é uma pasta.')
    stale_copies(base, out)
    check_space(base, database)
    work = Path(tempfile.mkdtemp(prefix=f'{PREFIX}{os.getpid()}-', dir=str(base)))
    _last.update(pasta=work, apagada=None)
    work.chmod(0o700)
    try:
        try:
            data, trees, password = prepare(work, database, config, published, candidate)
        except (OSError, sqlite3.Error) as error:
            if no_space(error):
                raise HomologacaoError(DISK_FULL.format(base=base)) from None
            raise
        db = data / 'metas.sqlite3'
        facts = [read_facts(db)]
        access_db = data / 'access.sqlite3'
        access_schemas = []
        openings = []
        labels = ['abertura pela publicada', 'troca para a candidata', 'reversão para a publicada']

        # Versões que entram com e-mail (#80): as que têm access_users.py. O usuário fictício é criado no acesso da cópia antes da
        # primeira abertura de uma delas (normalmente a candidata), depois das aberturas da publicada, como na hospedagem.
        email_trees = {name for name, tree in trees.items() if (tree / 'access_users.py').is_file()}
        access_rows = []
        user_at = []

        def child(tree, action, extra, limit=tempo_limite):
            if tree in email_trees:
                extra = dict(extra, email=FICTITIOUS_EMAIL)
            result = run_child(work, trees[tree], data, action, extra, limit)
            if result.get('erro') == 'sem_espaco' or (not result.get('ok') and shutil.disk_usage(str(base)).free < database_size(db) + 10 * 2**20):
                raise HomologacaoError(DISK_FULL.format(base=base))
            return result

        def create_user(tree):
            if tree in email_trees and not user_at:
                made = child(tree, 'criar_usuario', {'nome': FICTITIOUS_NAME})
                user_at.append(len(access_schemas))  # entre a abertura anterior e a próxima
                if not made.get('ok'):
                    raise HomologacaoError('Não consegui criar o usuário fictício no acesso da cópia para a versão com e-mail. Nada foi aprovado.')

        create_user('publicada')
        first = child('publicada', 'abrir', {'relogio': moment, 'senha': password})
        openings.append(('publicada', first))
        facts.append(read_facts(db))
        access_schemas.append(read_access_schema(access_db))
        access_rows.append(read_access_rows(access_db))
        # Cópia do banco antes da candidata: é sobre ela que a publicada faz as sondas de referência (um gatilho ou uma coluna nova
        # criados pela candidata não chegam lá) e é com ela que a reversão é comparada.
        before_candidate = work / 'antes-da-candidata.sqlite3'
        try:
            backup_database(db, before_candidate)
        except (OSError, sqlite3.Error) as error:
            if no_space(error):
                raise HomologacaoError(DISK_FULL.format(base=base)) from None
            raise
        backups_dir = data / 'backups'
        backups_before = set(backups_dir.glob('*')) if backups_dir.is_dir() else set()
        before_tables = set(facts[-1]['contagens'])
        create_user('candidata')
        second = child('candidata', 'abrir', {'relogio': moment, 'senha': password})
        new_backups = []
        for path in sorted((set(backups_dir.glob('*')) if backups_dir.is_dir() else set()) - backups_before):
            try:
                with closing(sqlite3.connect('file:' + str(path) + '?mode=ro', uri=True)) as copy:
                    sound = copy.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
                    tables = {r[0] for r in copy.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
                    rows = copy.execute('SELECT COUNT(*) FROM ledger').fetchone()[0] if 'ledger' in tables else None
            except sqlite3.Error:
                sound, tables, rows = False, set(), None
            # De antes da migração: as mesmas tabelas e os mesmos lançamentos do banco antes da candidata.
            new_backups.append({'nome': path.name, 'integro': sound, 'de_antes': tables == before_tables and rows == len(facts[-1]['lancamentos'])})
        openings.append(('candidata', second))
        facts.append(read_facts(db))
        access_schemas.append(read_access_schema(access_db))
        access_rows.append(read_access_rows(access_db))
        cand_summary = second.get('resumo') if second.get('ok') else None
        probes, classes = plan_probes(facts[2], cand_summary, day)
        probes = probes + plan_write_probes(facts[2], day)
        probes = probes + plan_form_probes(facts[2], [p for p in probes if p['tipo'] == 'encerrar'], day)
        probes = probes + plan_scenario_probes(facts[2], [p for p in probes if p['tipo'] == 'encerrar'], day)
        probes = probes + plan_hours_shift_probes(facts[2], [p for p in probes if p['tipo'] == 'encerrar'], day)
        reference_probes = [p for p in probes if p['tipo'] in WRITE_TYPES + ('encerrar',)]
        answers = published_answers = reverted_answers = None
        if cand_summary is not None:
            folder = work / 'sondas'
            folder.mkdir(mode=0o700)

            def probe_run(tree, items, source):
                result = child(tree, 'sondar', {'sondas': items, 'pasta_sondas': str(folder), 'relogio': moment, 'senha': password,
                                                'banco_sondas': str(source), 'folga_disco': folga_disco}, tempo_limite + PROBE_TIME * len(items))
                return result, (result.get('sondas') if result.get('ok') else None)

            result, answers = probe_run('candidata', probes, db)
            openings.append(('candidata (sondas)', result))
            # As mesmas gravações pela publicada: antes da candidata (a referência) e depois dela (a reversão precisa continuar gravando).
            result, published_answers = probe_run('publicada', reference_probes, before_candidate)
            openings.append(('publicada (sondas antes da candidata)', result))
            result, reverted_answers = probe_run('publicada', reference_probes, db)
            openings.append(('publicada (sondas depois da candidata)', result))
        third = child('publicada', 'abrir', {'relogio': moment, 'senha': password})
        openings.append(('reversão', third))
        facts.append(read_facts(db))
        access_schemas.append(read_access_schema(access_db))
        access_rows.append(read_access_rows(access_db))
        summaries = [r.get('resumo') if r.get('ok') else None for r in (first, second, third)]
        rules = [
            ('abertura', rule_opening(openings, facts)),
            ('acesso', rule_access(openings, access_schemas, approved, access_rows, user_at, email_trees)),
            ('totais', rule_totals(*summaries, approved, answers)),
            ('lancamentos', rule_ledger(facts, labels, *summaries)),
            ('outros_dados', rule_other_data(facts, labels, approved, new_backups)),
            ('agenda', rule_agenda(facts, labels, *summaries)),
            ('regra_45', rule_45(facts[2], cand_summary, probes, classes, answers)),
            ('turnos_abertos', rule_open_shifts(facts, labels, *summaries, probes, answers, published_answers, approved)),
            ('gravacao', rule_writes(probes, answers, published_answers, reverted_answers, approved)),
        ]
    finally:
        _last['apagada'] = cleanup(work)
    passed = all(ok for _, (ok, _) in rules)
    report = {'aprovado': passed, 'dia': day, 'regras': {name: {'aprovada': ok, 'linhas': lines} for name, (ok, lines) in rules},
              'copia_apagada': _last['apagada'], 'mudancas_aprovadas': dict(approved.count)}
    out(f'Homologação do Minhas Metas: versão publicada x candidata, na mesma cópia do banco (dia do painel {day}).')
    out('A cópia fica numa pasta temporária própria; o banco de origem só é lido.')
    out(f'Mudanças aprovadas declaradas' + (f' (versão {versao})' if approved.entries else '') + f': {len(approved.entries)}'
        + ('' if approved.entries else ' (nenhuma: toda diferença reprova).'))
    for line in approved.lines():
        out('    ' + line)
    for name, (ok, lines) in rules:
        out(f'[{"OK" if ok else "REPROVADA"}] {name}')
        for line in lines:
            out('    ' + line)
    failed = [name for name, (ok, _) in rules if not ok]
    out('Cópia de trabalho apagada.' if _last['apagada'] else f'Cópia de trabalho NÃO apagada: apague a pasta {work} (tem dados privados).')
    out('RESULTADO: APROVADO' if passed else f'RESULTADO: REPROVADO ({len(failed)} regra(s): {", ".join(failed)})')
    return passed, report


def _ignore(signum, frame):
    """Tratador que não faz nada: o sinal é absorvido. Melhor que SIG_IGN, que com um sinal já pendente faz o Python escrever
    "Signal ... ignored due to race condition" no console."""


def _stop(signum, frame):
    # Só o primeiro sinal vale: os seguintes (Ctrl+C repetido, console fechando) são absorvidos desde já, antes da limpeza,
    # para nenhum deles interromper a cópia sendo apagada.
    for name in ('SIGINT', 'SIGTERM', 'SIGHUP'):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), _ignore)
    raise Interrompida(signum)


def _copy_line():
    if _last['pasta'] is None:
        return 'Nenhuma cópia do banco tinha sido feita.'
    if _last['apagada']:
        return 'A cópia temporária foi apagada.'
    return f'A cópia temporária NÃO foi apagada: apague a pasta {_last["pasta"]} (tem dados privados).'


def main(argv=None):
    parser = argparse.ArgumentParser(description='Compara a versão candidata com a publicada sobre uma cópia própria do banco. '
                                                 'Saída 0 = aprovado, 1 = reprovado.')
    parser.add_argument('--dados', required=True, help='pasta de dados (metas.sqlite3 e config.json) ou o arquivo .sqlite3; só é lida')
    parser.add_argument('--publicada', required=True, help='pasta do código no ar (ou outra pasta com o código da versão publicada)')
    parser.add_argument('--candidata', required=True, help='pasta do pacote extraído (com payload/) ou pasta de código da candidata')
    parser.add_argument('--dia', help='dia do painel, AAAA-MM-DD (padrão: hoje em São Paulo)')
    parser.add_argument('--hora', help='hora do painel, HH:MM (padrão: agora em São Paulo)')
    parser.add_argument('--trabalho', help='pasta onde criar a cópia temporária (padrão: a pasta temporária do sistema)')
    parser.add_argument('--tempo-limite', type=int, default=TIME_LIMIT, help=f'segundos para cada versão subir (padrão {TIME_LIMIT})')
    parser.add_argument('--versao', help='versão da candidata, quando ela é uma pasta de código (o pacote extraído traz a dele)')
    parser.add_argument('--mudancas-aprovadas', action='append', default=None, metavar='ARQUIVO',
                        help='mudancas_aprovadas.json da versão (pode repetir; padrão: o que vem no pacote extraído, se houver)')
    args = parser.parse_args(argv)
    _last.update(pasta=None, apagada=None)
    try:
        approved, _ = homologar(args.dados, args.publicada, args.candidata, args.dia, args.hora, args.trabalho, tempo_limite=args.tempo_limite,
                                mudancas=args.mudancas_aprovadas, versao=args.versao)
    except HomologacaoError as error:
        print('Homologação interrompida: ' + str(error) + ' ' + _copy_line() + ' RESULTADO: REPROVADO')
        return 1
    except (KeyboardInterrupt, Interrompida):
        print('Homologação interrompida por sinal. ' + _copy_line() + ' RESULTADO: REPROVADO')
        return 1
    except Exception as error:  # nunca a mensagem: pode trazer dados do banco
        if no_space(error):
            print('Homologação interrompida: ' + DISK_FULL.format(base=_last['pasta'].parent if _last['pasta'] else 'a pasta de trabalho')
                  + ' ' + _copy_line() + ' RESULTADO: REPROVADO')
            return 1
        print(f'Homologação interrompida por erro ({type(error).__name__}). {_copy_line()} RESULTADO: REPROVADO')
        return 1
    return 0 if approved else 1


if __name__ == '__main__':
    _IGNORE_AFTER_CLEANUP = True
    for _name in ('SIGINT', 'SIGTERM', 'SIGHUP'):  # console fechado ou Ctrl+C: a cópia ainda é apagada (o finally roda)
        if hasattr(signal, _name):
            signal.signal(getattr(signal, _name), _stop)
    _code = main()
    # Sai sem a finalização do Python: nela, os tratadores voltam ao padrão e um sinal que ainda chega (o segundo Ctrl+C, o
    # console fechando) mataria o processo depois de tudo pronto. A saída já foi escrita e a cópia, apagada.
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(_code)
