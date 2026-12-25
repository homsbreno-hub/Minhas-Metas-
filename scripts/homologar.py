"""Homologação antes do deploy: a versão candidata contra a versão publicada, sobre a MESMA cópia do banco. Só biblioteca padrão.

Uso (no console da hospedagem, antes do instalador, com o mesmo Python da aplicação web):
    python3.13 scripts/homologar.py --dados /home/Behoms/metas/data --publicada /home/Behoms/metas --candidata ~/deploy-3.6.0

No CI, sobre a base fictícia (tests/homologacao/base_dono.py):
    python3 scripts/homologar.py --dados <pasta> --publicada <código da publicada> --candidata . --dia 2026-12-24

``--candidata`` aceita a pasta do pacote extraído (com ``payload/``) ou uma pasta de código. ``--dados`` é a pasta de dados
(com ``metas.sqlite3`` e ``config.json``) ou o próprio arquivo ``.sqlite3``. O banco de origem só é lido (modo somente
leitura, pela API de backup do SQLite): tudo acontece numa cópia própria, numa pasta temporária (0700) que é apagada no
fim, inclusive em erro, Ctrl+C ou console fechado. Senha, chave da IA e fotos não são copiadas: a cópia usa um acesso
fictício e a aplicação sobe sem IA e sem rede (a chamada é feita direto ao WSGI, sem servidor).

Ordem:
 1. cópia do banco; leitura dos fatos (lançamentos, agenda, turnos abertos, tabelas financeiras, integridade);
 2. a versão publicada sobe pela ``wsgi.py`` dela sobre a cópia (como no Reload): /health e /api/state;
 3. a candidata sobe sobre a MESMA cópia (como depois da troca dos arquivos): /health e /api/state;
 4. sondas da candidata, cada uma numa cópia descartável: turno pela agenda (regra da #45) e encerramento do turno aberto;
 5. a publicada sobe de novo sobre a cópia (reversão): /api/state.
Relógio: as versões veem o mesmo instante (``--dia`` e ``--hora``; padrão: agora, em São Paulo).

Regras (cada uma aprovada ou reprovada):
 - integridade: PRAGMA integrity_check, chaves estrangeiras e /health em cada abertura;
 - totais: recebido, programado, a receber, quanto falta, metas do mês e geral e "Esperando você", iguais entre a
   publicada e a candidata e entre a candidata e a reversão;
 - lancamentos: nenhum lançamento muda de valor, data prevista, forma, tipo, situação, recebimento ou dia do trabalho,
   nem aparece ou some, em nenhuma abertura; tabelas financeiras idênticas;
 - agenda: cada trabalho com a mesma situação e o mesmo vínculo nas duas versões;
 - regra_45: trabalho de valor fixo não tem turno (o servidor recusa o turno pela agenda) e a tela recebe a forma do trabalho
   (``pay_mode``); trabalho por hora tem turno no dia (o servidor aceita). A forma esperada é decidida aqui, pelos dados: as
   condições gravadas do lançamento (``entry_terms``) ou, sem elas, a forma do cliente quando o lançamento nasceu;
 - turnos_abertos: cada turno aberto continua igual (com vínculo e comandas) e a candidata o encerra sem mudar o valor, a
   data prevista, a forma ou o tipo do lançamento reaproveitado, e sem lançamento duplicado.

A saída mostra só regras e contagens: nunca valores, nomes de clientes, textos de lançamentos ou mensagens de erro da
aplicação. Saída 0 = aprovado; 1 = reprovado (inclusive quando uma versão não sobe).
"""
import argparse
import hashlib
import json
import os
import secrets
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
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
LEDGER_FIELDS = ('valor', 'prevista', 'forma', 'tipo', 'situacao', 'recebido_em', 'trabalho')
FIELD_NAMES = {'valor': 'valor', 'prevista': 'data prevista', 'forma': 'forma', 'tipo': 'tipo', 'situacao': 'situação',
               'recebido_em': 'data de recebimento', 'trabalho': 'dia do trabalho'}
CHILD_TIMEOUT = 900


class HomologacaoError(RuntimeError):
    """Parada antes da comparação (pasta errada, banco ilegível). A mensagem não traz dados do banco."""


# --------------------------------------------------------------------------------------------------------------------
# Processo filho: sobe uma versão sobre a cópia, sempre isolado (módulos de mesmo nome nas duas versões).
# Recebe um JSON de argumentos e grava o resultado num arquivo da pasta de trabalho; nada vai para o console.
# --------------------------------------------------------------------------------------------------------------------
CHILD = r'''
import datetime as _dt, hashlib, io, json, secrets, shutil, sqlite3, sys, time
from pathlib import Path
from zoneinfo import ZoneInfo
args = json.loads(sys.argv[1])
tree = Path(args["arvore"]).resolve()
result = {"ok": False}
TZ = ZoneInfo("America/Sao_Paulo")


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
    corpo_resposta = b"".join(app(environ, lambda status, headers: resposta.update(status=status)))
    return int(resposta.get("status", "0").split()[0]), corpo_resposta


def sessao(app):
    """Sessão do dono criada direto no banco de acesso da CÓPIA (a senha real não é usada nem copiada)."""
    token = secrets.token_urlsafe(32)
    with sqlite3.connect(str(app.auth.path)) as db:
        db.execute("INSERT INTO sessions VALUES(?,?)", (hashlib.sha256(token.encode()).hexdigest(), time.time() + 3600))
    return token


def resumo(state):
    """Só o que as regras comparam. Fica entre os processos da homologação; nunca vai para o console."""
    totais = {}
    for chave, valor in state.items():
        if chave.endswith("_cents") and (valor is None or isinstance(valor, int)):
            totais[chave] = valor
    for chave in ("goal_start", "deadline", "goal_id", "month"):
        if chave in state:
            totais[chave] = state[chave]
    for mes, valor in (state.get("monthly_goals") or {}).items():
        totais["monthly_goals." + str(mes)] = valor
    for nome in ("monthly_cycles", "general_goals", "general_cycles"):
        lista = state.get(nome)
        if isinstance(lista, list):
            for i, item in enumerate(lista):
                if isinstance(item, dict):
                    for chave, valor in item.items():
                        if isinstance(valor, int) and not isinstance(valor, bool) and chave.endswith("_cents"):
                            totais[nome + "[" + str(i) + "]." + chave] = valor
    lancamentos = {}
    for row in state.get("ledger", []):
        lancamentos[row["id"]] = {"valor": row.get("amount_cents"), "prevista": row.get("due_on"), "situacao": row.get("status"),
                                  "tipo": row.get("income_category"), "recebido_em": row.get("received_on"),
                                  "trabalho": row.get("work_on"), "exata": row.get("received_date_exact")}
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
            "agenda": agenda, "turno_aberto": turno}


def copiar_banco(origem, destino):
    with sqlite3.connect("file:" + str(origem) + "?mode=ro", uri=True) as fonte, sqlite3.connect(str(destino)) as copia:
        fonte.backup(copia)


def fatos_lancamentos(banco):
    db = sqlite3.connect("file:" + str(banco) + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    try:
        nomes = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        termos = {r["entry_id"]: [r["mode"], r["rate_cents"], r["minutes"]] for r in db.execute("SELECT * FROM entry_terms")} if "entry_terms" in nomes else {}
        tipos = {r["key"].split(":", 1)[1]: r["value"] for r in db.execute("SELECT key,value FROM meta WHERE key LIKE 'income_category:%'")}
        versoes = {r["entry_id"]: r["status_override"] for r in db.execute("SELECT * FROM entry_versions")} if "entry_versions" in nomes else {}
        saida = {}
        for r in db.execute("SELECT * FROM ledger"):
            saida[r["id"]] = {"valor": r["amount_cents"], "prevista": r["due_on"], "forma": termos.get(r["id"]), "tipo": tipos.get(r["id"]),
                              "situacao": versoes.get(r["id"]) or r["status"], "turno": r["shift_id"]}
        return saida
    finally:
        db.close()


def abrir():
    """Sobe a versão pela wsgi.py dela (como no Reload) e lê /health e /api/state com uma sessão do dono."""
    if (tree / "wsgi.py").is_symlink() or (tree / "wsgi.py").resolve().parent != tree:
        raise SystemExit("wsgi.py da árvore de homologação não é um arquivo próprio")
    if (tree / "data").resolve() != Path(args["dados"]).resolve():
        raise SystemExit("a pasta de dados da árvore não é a cópia da homologação")
    fixar(args["relogio"])
    carregar("domain", "cloud_app", "wsgi")
    import wsgi
    app = wsgi.application
    if not hasattr(app, "auth") or Path(app.server.store.db_path).resolve().parent != Path(args["dados"]).resolve():
        raise SystemExit("a aplicação não abriu a cópia da homologação")
    status, corpo = pedir(app, "GET", "/health")
    result["health"] = status == 200 and json.loads(corpo).get("status") == "ok"
    status, corpo = pedir(app, "GET", "/api/state", token=sessao(app))
    if status != 200:
        raise SystemExit("/api/state respondeu " + str(status))
    result["resumo"] = resumo(json.loads(corpo))


def sondar():
    """Cada sonda numa cópia descartável do banco já aberto pela candidata. Nada volta para a cópia principal."""
    fixar(args["relogio"])
    carregar("domain", "cloud_app")
    import cloud_app
    base = Path(args["pasta_sondas"])
    dados = Path(args["dados"])
    respostas = []
    for i, sonda in enumerate(args["sondas"]):
        pasta = base / ("sonda-" + str(i))
        pasta.mkdir(mode=0o700)
        try:
            copiar_banco(dados / "metas.sqlite3", pasta / "metas.sqlite3")
            for nome in ("config.json", "owner-auth.json"):
                shutil.copy2(str(dados / nome), str(pasta / nome))
            if sonda["tipo"] in ("recusa", "aceite"):
                # Sem turno aberto na cópia descartável: a recusa ou o aceite são do trabalho, não do turno que já está aberto.
                with sqlite3.connect(str(pasta / "metas.sqlite3")) as db:
                    db.execute("UPDATE shifts SET status='closed',ended_at=started_at WHERE status='open'")
            fixar(sonda["relogio"])
            antes = fatos_lancamentos(pasta / "metas.sqlite3")
            app = cloud_app.create_app(pasta, args["origem"])
            token = sessao(app)
            status, corpo = pedir(app, "POST", "/api/propose", dict(sonda["pedido"], request_key="homologar-" + secrets.token_hex(8)), token)
            if status == 200:
                status, corpo = pedir(app, "POST", "/api/apply", {"id": json.loads(corpo)["id"], "revision": 0}, token)
            depois = fatos_lancamentos(pasta / "metas.sqlite3")
            respostas.append({"aceito": status == 200, "status": status, "antes": antes, "depois": depois})
        finally:
            shutil.rmtree(str(pasta), ignore_errors=True)
    result["sondas"] = respostas


try:
    sys.path.insert(0, str(tree))
    {"abrir": abrir, "sondar": sondar}[args["acao"]]()
    result["ok"] = True
except BaseException as error:  # o tipo basta: a mensagem pode trazer valores ou nomes
    result["erro"] = type(error).__name__
finally:
    Path(args["saida"]).write_text(json.dumps(result))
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


def prepare(work, database, config, published, candidate):
    data = work / 'dados'
    data.mkdir(mode=0o700)
    backup_database(database, data / 'metas.sqlite3')
    shutil.copy2(config, data / 'config.json')
    (data / 'deployment.json').write_text(json.dumps({'origin': ORIGIN}))
    # Acesso fictício: ninguém entra com senha nesta cópia; a homologação cria a própria sessão no banco de acesso da cópia.
    (data / 'owner-auth.json').write_text(json.dumps({'salt': secrets.token_hex(16), 'iterations': 600000,
                                                      'password_hash': secrets.token_hex(32)}))
    root_config = published.parent / 'config.json' if published.name == 'payload' else published / 'config.json'
    trees = {}
    for name, source in (('publicada', published), ('candidata', candidate)):
        tree = work / name
        copy_code(source, tree)
        shutil.copy2(root_config if root_config.is_file() else config, tree / 'config.json')
        (tree / 'data').symlink_to(data, target_is_directory=True)
        trees[name] = tree
    return data, trees


def run_child(work, tree, data, action, extra):
    output = work / (action + '-' + tree.name + '-' + secrets.token_hex(4) + '.json')
    arguments = {'arvore': str(tree), 'dados': str(data), 'acao': action, 'saida': str(output), 'cookie': SESSION_COOKIE,
                 'origem': ORIGIN, **extra}
    env = {k: v for k, v in os.environ.items() if not k.startswith(('OPENAI_', 'META_AI_', 'PYTHON'))}
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    try:
        subprocess.run([sys.executable, '-I', '-c', CHILD, json.dumps(arguments)], cwd=str(tree), env=env,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=CHILD_TIMEOUT)
    except subprocess.TimeoutExpired:
        return {'ok': False, 'erro': 'tempo esgotado'}
    try:
        return json.loads(output.read_text())
    except (OSError, ValueError):
        return {'ok': False, 'erro': 'sem resposta'}
    finally:
        output.unlink(missing_ok=True)


# --------------------------------------------------------------------------------------------------------------------
# Fatos lidos direto do banco pela homologação (somente leitura).
# --------------------------------------------------------------------------------------------------------------------
def _digest(rows):
    digest = hashlib.sha256()
    for row in rows:
        digest.update(json.dumps(list(row), ensure_ascii=False, default=str).encode())
        digest.update(b'\n')
    return digest.hexdigest()


def read_facts(database):
    with closing(sqlite3.connect('file:' + str(database) + '?mode=ro', uri=True, timeout=30)) as db:
        db.row_factory = sqlite3.Row
        names = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        integrity = db.execute('PRAGMA integrity_check').fetchone()[0]
        foreign = len(db.execute('PRAGMA foreign_key_check').fetchall())
        financial = {}
        for table in FINANCIAL_TABLES:
            if table in names:
                columns = [r[1] for r in db.execute(f'PRAGMA table_info("{table}")')]
                listed = ', '.join('"' + c + '"' for c in columns)
                financial[table] = _digest(db.execute(f'SELECT {listed} FROM "{table}" ORDER BY {listed}'))
        terms = {r['entry_id']: [r['mode'], r['rate_cents'], r['minutes'], r['workplace_id']] for r in db.execute('SELECT * FROM entry_terms')} if 'entry_terms' in names else {}
        kinds = {r['key'].split(':', 1)[1]: r['value'] for r in db.execute("SELECT key,value FROM meta WHERE key LIKE 'income_category:%'")}
        overrides = {r['entry_id']: r['status_override'] for r in db.execute('SELECT * FROM entry_versions')} if 'entry_versions' in names else {}
        work = {r['entry_id']: r['work_on'] for r in db.execute('SELECT * FROM job_dates')} if 'job_dates' in names else {}
        ledger = {}
        for r in db.execute('SELECT * FROM ledger'):
            ledger[r['id']] = {'valor': r['amount_cents'], 'prevista': r['due_on'], 'forma': terms.get(r['id']), 'tipo': kinds.get(r['id']),
                               'situacao': overrides.get(r['id']) or r['status'], 'recebido_em': r['received_on'], 'trabalho': work.get(r['id']),
                               'turno': r['shift_id'], 'criado': r['created_at']}
        agenda = {r['id']: json.loads(r['payload']) for r in db.execute('SELECT * FROM agenda')} if 'agenda' in names else {}
        workplaces = {r['id']: dict(r) for r in db.execute('SELECT * FROM workplaces')} if 'workplaces' in names else {}
        open_shifts = {}
        for r in db.execute("SELECT * FROM shifts WHERE status='open'"):
            link = db.execute('SELECT agenda_id FROM shift_agenda WHERE shift_id=?', (r['id'],)).fetchone() if 'shift_agenda' in names else None
            tickets = db.execute('SELECT COUNT(*),COALESCE(SUM(total_cents),0) FROM tickets WHERE shift_id=? AND id NOT IN '
                                 '(SELECT ticket_id FROM ticket_cancellations)' if 'ticket_cancellations' in names else
                                 'SELECT COUNT(*),COALESCE(SUM(total_cents),0) FROM tickets WHERE shift_id=?', (r['id'],)).fetchone()
            open_shifts[r['id']] = {'linha': [r[k] for k in r.keys()], 'agenda': link[0] if link else None, 'comandas': list(tickets),
                                    **{k: r[k] for k in r.keys()}}
        edits = {}
        if 'action_events' in names:
            for r in db.execute("SELECT entity_id,before_json,created_at FROM action_events WHERE entity='workplace' AND undone=0 ORDER BY created_at"):
                edits.setdefault(r['entity_id'], []).append((r['created_at'], r['before_json']))
    return {'integridade': integrity, 'chaves_estrangeiras': foreign, 'financeiro': financial, 'lancamentos': ledger,
            'agenda': agenda, 'clientes': workplaces, 'turnos_abertos': open_shifts, 'mudancas_de_forma': edits}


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


def _cents_text(cents):
    return f'{cents // 100}.{cents % 100:02d}' if isinstance(cents, int) and cents > 0 else ''


# --------------------------------------------------------------------------------------------------------------------
# Regras. Cada uma devolve (aprovada, linhas); as linhas só têm contagens e nomes de regras ou de campos.
# --------------------------------------------------------------------------------------------------------------------
def rule_integrity(openings, facts):
    lines, problems = [], 0
    base = facts[0]['chaves_estrangeiras']
    bad = sum(1 for f in facts if f['integridade'] != 'ok')
    worse = sum(1 for f in facts[1:] if f['chaves_estrangeiras'] > base)
    failed = [name for name, result in openings if not result.get('ok')]
    unhealthy = [name for name, result in openings if result.get('ok') and not result.get('health')]
    problems = bad + worse + len(failed) + len(unhealthy)
    lines.append(f'{len(facts)} leituras do banco: {bad} sem integridade; {worse} com chave estrangeira quebrada a mais que a cópia original')
    lines.append(f'{len(openings)} aberturas pela wsgi.py: {len(failed)} não subiram, {len(unhealthy)} sem /health')
    for name, result in openings:
        if not result.get('ok'):
            lines.append(f'  - {name}: não subiu ({result.get("erro") or "erro"})')
    return problems == 0, lines


def compare_totals(a, b):
    keys = sorted(set(a['totais']) & set(b['totais']))
    different = [k for k in keys if a['totais'][k] != b['totais'][k]]
    missing = sorted(set(a['totais']) - set(b['totais']))
    waiting = a['esperando'] != b['esperando']
    return keys, different, missing, waiting


def rule_totals(published, candidate, reverted):
    lines, ok = [], True
    for label, a, b in (('publicada x candidata', published, candidate), ('publicada x reversão', published, reverted)):
        if not a or not b:
            lines.append(f'{label}: sem comparação (uma das versões não subiu)')
            ok = False
            continue
        keys, different, missing, waiting = compare_totals(a, b)
        ok = ok and not different and not missing and not waiting
        lines.append(f'{label}: {len(keys)} totais conferidos, {len(different)} diferentes; "Esperando você": '
                     f'{len(a["esperando"])} item(ns), {"lista diferente" if waiting else "igual"}')
        if different:
            lines.append('  - diferentes: ' + ', '.join(different))
        if missing:
            lines.append('  - ausentes na segunda: ' + ', '.join(missing))
    return ok, lines


def ledger_changes(before, after):
    """Contagem por campo dos lançamentos que mudaram, apareceram ou sumiram."""
    counts = {field: 0 for field in LEDGER_FIELDS}
    for ident in set(before) & set(after):
        for field in LEDGER_FIELDS:
            if field in before[ident] and field in after[ident] and before[ident][field] != after[ident][field]:
                counts[field] += 1
    return counts, len(set(after) - set(before)), len(set(before) - set(after))


def rule_ledger(facts, labels, published, candidate, reverted):
    lines, ok = [], True
    lines.append(f'{len(facts[0]["lancamentos"])} lançamentos na cópia')
    for (label, before, after) in ((labels[i], facts[i], facts[i + 1]) for i in range(len(facts) - 1)):
        counts, new, gone = ledger_changes(before['lancamentos'], after['lancamentos'])
        tables = sorted(t for t in set(before['financeiro']) | set(after['financeiro']) if before['financeiro'].get(t) != after['financeiro'].get(t))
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
        exact = sum(1 for i in set(a['lancamentos']) & set(b['lancamentos']) if a['lancamentos'][i].get('exata') != b['lancamentos'][i].get('exata'))
        changed = sum(counts.values()) + exact
        ok = ok and not changed and not new and not gone
        lines.append(f'{label}: {sum(1 for _ in a["lancamentos"])} lançamentos; '
                     + ', '.join(f'{n} com {FIELD_NAMES[f]} diferente' for f, n in counts.items() if f != 'forma')
                     + f', {exact} com "data exata" diferente; {new} só na segunda, {gone} só na primeira')
    return ok, lines


def rule_agenda(facts, labels, published, candidate, reverted):
    lines, ok = [], True
    for (label, before, after) in ((labels[i], facts[i], facts[i + 1]) for i in range(len(facts) - 1)):
        changed = sum(1 for i in set(before['agenda']) & set(after['agenda']) if before['agenda'][i] != after['agenda'][i])
        new, gone = len(set(after['agenda']) - set(before['agenda'])), len(set(before['agenda']) - set(after['agenda']))
        if label != labels[0]:  # a primeira abertura pela publicada pode reconciliar a agenda, como no ar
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


def plan_probes(facts, summary, day):
    """Sondas da regra da #45 (turno pela agenda) e do encerramento de cada turno aberto, a partir dos dados."""
    probes, classes = [], {'fixo': 0, 'hora_no_dia': 0, 'hora_outro_dia': 0, 'sem_forma': 0, 'projeto': 0}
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
        request = {'kind': 'start', 'date': job['date'], 'start_time': '08:00', 'workplace_id': job['workplace_id'],
                   'fixed_amount': _cents_text(agreed) if mode == 'fixed' else '', 'expected_end': None, 'agenda_id': ident}
        moment = job['date'] + 'T20:00:00'
        if mode == 'fixed':
            classes['fixo'] += 1
            probes.append({'tipo': 'recusa', 'trabalho': ident, 'forma': mode, 'pedido': request, 'relogio': moment})
        elif mode == 'hourly' and place and place['mode'] == 'hourly':
            if job['date'] == day:
                classes['hora_no_dia'] += 1
                probes.append({'tipo': 'aceite', 'trabalho': ident, 'forma': mode, 'pedido': request, 'relogio': moment})
            else:
                classes['hora_outro_dia'] += 1
        else:
            classes['sem_forma'] += 1
    for ident, shift in sorted(facts['turnos_abertos'].items()):
        started = datetime.fromisoformat(shift['started_at'])
        if TZ is not None:
            started = started.astimezone(TZ) if started.tzinfo else started.replace(tzinfo=TZ)
        end = started + timedelta(hours=1)
        fixed = bool(shift['fixed_cents']) and not shift['rate_cents']
        job = facts['agenda'].get(shift['agenda']) if shift['agenda'] else None
        linked = facts['lancamentos'].get(job.get('entry_id')) if job and job.get('entry_id') else None
        linked = linked if linked and linked['situacao'] in ('scheduled', 'pending') else None
        request = {'kind': 'close', 'date': end.date().isoformat(), 'end_time': end.strftime('%H:%M'), 'workplace_id': shift['workplace_id'],
                   'fixed_amount': '', 'expected_end': None, 'payment_date': (linked or {}).get('prevista') or end.date().isoformat()}
        if fixed and linked:
            request['agreed_amount'] = _cents_text(linked['valor'])
        if shift['workplace_id'] == 'rt166':
            request['closed_total'] = _cents_text(shift['comandas'][1]) or '0'
        probes.append({'tipo': 'encerrar', 'turno': ident, 'fixo': fixed, 'vinculado': job.get('entry_id') if linked else None,
                       'pedido': request, 'relogio': (started + timedelta(hours=3)).strftime('%Y-%m-%dT%H:%M:%S')})
    return probes, classes


def rule_45(facts, summary, probes, classes, answers):
    lines = []
    if summary is None or answers is None:
        return False, ['sem verificação: a candidata não subiu ou as sondas não rodaram']
    jobs = summary['agenda']
    by_job = {p['trabalho']: (p, a) for p, a in zip(probes, answers) if p['tipo'] in ('recusa', 'aceite')}
    fixed = [(p, a) for p, a in by_job.values() if p['tipo'] == 'recusa']
    hourly = [(p, a) for p, a in by_job.values() if p['tipo'] == 'aceite']
    fixed_shift = sum(1 for p, a in fixed if a['aceito'])
    hourly_without = sum(1 for p, a in hourly if not a['aceito'])
    wrong_mode = sum(1 for p, a in list(fixed) + list(hourly) if jobs.get(p['trabalho'], {}).get('forma') != p['forma'])
    missing = sum(1 for p, a in list(fixed) + list(hourly) if jobs.get(p['trabalho'], {}).get('forma') == 'ausente')
    waiting = sum(1 for p, a in fixed if facts['lancamentos'].get(facts['agenda'][p['trabalho']].get('entry_id') or '', {}).get('situacao') in ('scheduled', 'pending'))
    lines.append(f'trabalhos de valor fixo (confirmados ou pagos antes): {len(fixed)}, {waiting} com lançamento programado ou a receber '
                 f'("Aguardando recebimento"); {fixed_shift} aceitaram turno pela agenda')
    lines.append(f'trabalhos por hora no dia do painel: {len(hourly)}; {hourly_without} sem turno; por hora em outro dia: {classes["hora_outro_dia"]}')
    lines.append(f'forma do trabalho informada à tela (pay_mode): {len(fixed) + len(hourly) - wrong_mode} certas, {wrong_mode} erradas '
                 f'(das quais {missing} ausentes)')
    if classes['sem_forma'] or classes['projeto']:
        lines.append(f'fora da regra: {classes["sem_forma"]} sem cliente ou forma definida, {classes["projeto"]} de projeto')
    return not fixed_shift and not hourly_without and not wrong_mode, lines


def _changed(field, before, after):
    """Forma: muda quando o lançamento tinha condições gravadas e a forma delas é outra (lançamento antigo, sem condições, não
    tem forma gravada a preservar)."""
    if field == 'forma':
        return before is not None and (after is None or before[0] != after[0])
    return before != after


def rule_open_shifts(facts, labels, published, candidate, reverted, probes, answers):
    lines, ok = [], True
    count = len(facts[0]['turnos_abertos'])
    lines.append(f'{count} turno(s) aberto(s) na cópia')
    for (label, before, after) in ((labels[i], facts[i], facts[i + 1]) for i in range(len(facts) - 1)):
        a, b = before['turnos_abertos'], after['turnos_abertos']
        changed = sum(1 for i in set(a) & set(b) if (a[i]['linha'], a[i]['agenda'], a[i]['comandas']) != (b[i]['linha'], b[i]['agenda'], b[i]['comandas']))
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
    closing_probes = [(p, r) for p, r in zip(probes, answers or []) if p['tipo'] == 'encerrar']
    if count and answers is None:
        return False, lines + ['encerramento pela candidata: sem verificação (as sondas não rodaram)']
    refused = changed_entries = duplicated = 0
    for probe, answer in closing_probes:
        if not answer['aceito']:
            refused += 1
            continue
        before, after = answer['antes'], answer['depois']
        holders = [i for i, row in after.items() if row['turno'] == probe['turno']]
        if len(holders) != 1 or (probe['vinculado'] and holders != [probe['vinculado']]):
            duplicated += 1
        for ident, row in before.items():
            later = after.get(ident)
            if later is None:
                changed_entries += 1
                continue
            fields = ('prevista', 'tipo') if ident in holders and not probe['fixo'] else ('valor', 'prevista', 'tipo', 'forma') if ident in holders else ('valor', 'prevista', 'tipo', 'forma', 'situacao', 'turno')
            if any(_changed(f, row[f], later[f]) for f in fields):
                changed_entries += 1
    ok = ok and not refused and not changed_entries and not duplicated
    lines.append(f'encerramento pela candidata (cópia descartável): {len(closing_probes)} tentado(s), {refused} recusado(s); '
                 f'{changed_entries} lançamento(s) mudaram de valor, data prevista, forma ou tipo; {duplicated} com lançamento duplicado ou fora do trabalho ligado')
    return ok, lines


# --------------------------------------------------------------------------------------------------------------------
def default_moment():
    now = datetime.now(TZ) if TZ is not None else datetime.now()
    return now.date().isoformat(), now.strftime('%H:%M')


def homologar(dados, publicada, candidata, dia=None, hora=None, trabalho=None, out=print):
    """Roda a homologação. Devolve (aprovado, relatório); o relatório só tem regras e contagens."""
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
    work = Path(tempfile.mkdtemp(prefix='homologar-', dir=str(trabalho) if trabalho else None))
    work.chmod(0o700)
    try:
        data, trees = prepare(work, database, config, published, candidate)
        db = data / 'metas.sqlite3'
        facts = [read_facts(db)]
        openings = []
        labels = ['abertura pela publicada', 'troca para a candidata', 'reversão para a publicada']
        first = run_child(work, trees['publicada'], data, 'abrir', {'relogio': moment})
        openings.append(('publicada', first))
        facts.append(read_facts(db))
        second = run_child(work, trees['candidata'], data, 'abrir', {'relogio': moment})
        openings.append(('candidata', second))
        facts.append(read_facts(db))
        cand_summary = second.get('resumo') if second.get('ok') else None
        probes, classes = plan_probes(facts[2], cand_summary, day)
        answers = None
        if cand_summary is not None:
            probe_folder = work / 'sondas'
            probe_folder.mkdir(mode=0o700)
            result = run_child(work, trees['candidata'], data, 'sondar', {'sondas': probes, 'pasta_sondas': str(probe_folder),
                                                                           'relogio': moment})
            openings.append(('candidata (sondas)', {**result, 'health': True}))
            answers = result.get('sondas') if result.get('ok') else None
        third = run_child(work, trees['publicada'], data, 'abrir', {'relogio': moment})
        openings.append(('reversão', third))
        facts.append(read_facts(db))
        summaries = [r.get('resumo') if r.get('ok') else None for r in (first, second, third)]
        rules = [
            ('integridade', rule_integrity(openings, facts)),
            ('totais', rule_totals(*summaries)),
            ('lancamentos', rule_ledger(facts, labels, *summaries)),
            ('agenda', rule_agenda(facts, labels, *summaries)),
            ('regra_45', rule_45(facts[2], cand_summary, probes, classes, answers)),
            ('turnos_abertos', rule_open_shifts(facts, labels, *summaries, probes, answers)),
        ]
    finally:
        shutil.rmtree(work, ignore_errors=True)
    approved = all(ok for _, (ok, _) in rules)
    report = {'aprovado': approved, 'dia': day, 'regras': {name: {'aprovada': ok, 'linhas': lines} for name, (ok, lines) in rules},
              'copia_apagada': not work.exists()}
    out(f'Homologação do Minhas Metas: versão publicada x candidata, na mesma cópia do banco (dia do painel {day}).')
    out('A cópia fica numa pasta temporária própria; o banco de origem só é lido.')
    for name, (ok, lines) in rules:
        out(f'[{"OK" if ok else "REPROVADA"}] {name}')
        for line in lines:
            out('    ' + line)
    failed = [name for name, (ok, _) in rules if not ok]
    out(f'Cópia de trabalho {"apagada" if report["copia_apagada"] else "NÃO apagada: apague a pasta temporária homologar-*"}.')
    out('RESULTADO: APROVADO' if approved else f'RESULTADO: REPROVADO ({len(failed)} regra(s): {", ".join(failed)})')
    return approved, report


def _stop(signum, frame):
    raise SystemExit(1)


def main(argv=None):
    parser = argparse.ArgumentParser(description='Compara a versão candidata com a publicada sobre uma cópia própria do banco. '
                                                 'Saída 0 = aprovado, 1 = reprovado.')
    parser.add_argument('--dados', required=True, help='pasta de dados (metas.sqlite3 e config.json) ou o arquivo .sqlite3; só é lida')
    parser.add_argument('--publicada', required=True, help='pasta do código no ar (ou outra pasta com o código da versão publicada)')
    parser.add_argument('--candidata', required=True, help='pasta do pacote extraído (com payload/) ou pasta de código da candidata')
    parser.add_argument('--dia', help='dia do painel, AAAA-MM-DD (padrão: hoje em São Paulo)')
    parser.add_argument('--hora', help='hora do painel, HH:MM (padrão: agora em São Paulo)')
    parser.add_argument('--trabalho', help='pasta onde criar a cópia temporária (padrão: a pasta temporária do sistema)')
    args = parser.parse_args(argv)
    try:
        approved, _ = homologar(args.dados, args.publicada, args.candidata, args.dia, args.hora, args.trabalho)
    except HomologacaoError as error:
        print('Homologação interrompida: ' + str(error))
        return 1
    except KeyboardInterrupt:
        print('Homologação interrompida (Ctrl+C). A cópia temporária foi apagada.')
        return 1
    except Exception as error:  # nunca a mensagem: pode trazer dados do banco
        print(f'Homologação interrompida por erro ({type(error).__name__}). A cópia temporária foi apagada. RESULTADO: REPROVADO')
        return 1
    return 0 if approved else 1


if __name__ == '__main__':
    for _name in ('SIGTERM', 'SIGHUP'):  # console fechado: a cópia ainda é apagada (o finally roda com o SystemExit)
        if hasattr(signal, _name):
            signal.signal(getattr(signal, _name), _stop)
    sys.exit(main())
