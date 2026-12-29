"""Pacote e scripts de publicação da versão 3.7.0 (deploy/versao-3.7.0): gerar, instalar sobre a 3.6.0 publicada, conferir
a migração da issue #29 e reverter o código.

A hospedagem fictícia imita /home/Behoms/metas numa pasta temporária: código da 3.5.0 publicada (do commit registrado,
tests/versao_350.py), base criada por esse código e a 3.6.0 instalada por cima pelo próprio instalador da 3.6.0, com o
pacote que o gerador da 3.6.0 produz do commit dela. Só dados fictícios, nada de rede e nenhum acesso à hospedagem real.

O commit da 3.6.0, nesta ordem (o mesmo critério de tests/versao_360.py da #29): ``METAS_COMMIT_360``; o registrado em
``deploy/versao-3.6.0/publicacao.json`` depois da publicação; senão, a ``main`` de antes da #29 (``fd4f749``, com a #30).
A 3.7.0 é o código da raiz. A lista de arquivos alterados é a que o gerador calcula comparando os dois.

As classes que precisam do código da 3.7.0 (issue #29: earnings.py na raiz) são puladas enquanto ela não estiver nesta
árvore. Para o ensaio completo antes do merge, rode num worktree descartável com a branch do pacote e a
feat/meus-trabalhos-e-ganhos mescladas. A conferência de que o código da 3.6.0 abre a base migrada roda sempre: a migração
é refeita com o mesmo SQL de earnings.py (e, com a #29 presente, o teste confere que o SQL é o mesmo).
"""
import ast
import importlib
import io
import json
import os
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import zipfile
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import test_deploy_340 as d340  # o módulo, não as classes: classes de teste importadas rodariam de novo aqui
import versao_350

REPO = Path(__file__).resolve().parents[1]
HERE = REPO / 'deploy' / 'versao-3.7.0'
HERE_360 = REPO / 'deploy' / 'versao-3.6.0'
NAMES = ('arquivos', 'gerar_pacote', 'instalar', 'reverter')


def _load(folder):
    """Carrega os scripts de uma versão sem misturar com os das outras, que têm os mesmos nomes de módulo."""
    saved = {name: sys.modules.pop(name) for name in NAMES if name in sys.modules}
    sys.path.insert(0, str(folder))
    try:
        return [importlib.import_module(name) for name in NAMES]
    finally:
        while str(folder) in sys.path:
            sys.path.remove(str(folder))
        for name in NAMES:
            sys.modules.pop(name, None)
        sys.modules.update(saved)


arquivos, gerar_pacote, instalar, reverter = _load(HERE)
a360, g360, i360, r360 = _load(HERE_360)

CONFIG = d340.CONFIG
ENV = {**os.environ, 'GIT_AUTHOR_NAME': 'Teste', 'GIT_AUTHOR_EMAIL': 'teste@example.invalid', 'GIT_COMMITTER_NAME': 'Teste',
       'GIT_COMMITTER_EMAIL': 'teste@example.invalid', 'GIT_AUTHOR_DATE': '2026-12-24T20:00:00-03:00',
       'GIT_COMMITTER_DATE': '2026-12-24T20:00:00-03:00'}
RECORD_350 = 'deploy/versao-3.5.0/publicacao.json'
RECORD_360 = 'deploy/versao-3.6.0/publicacao.json'
HAS_29 = (REPO / 'earnings.py').is_file()
needs_29 = unittest.skipUnless(HAS_29, 'a issue #29 (earnings.py) ainda não está nesta árvore: o ensaio 3.6.0 → 3.7.0 roda num '
                                       'worktree com a feat/meus-trabalhos-e-ganhos mesclada, ou depois do merge dela')


def published_commits():
    """Commits das versões publicadas, da mais nova para a mais antiga (pelo publicacao.json de cada versão em deploy/)."""
    records = sorted(REPO.glob('deploy/versao-*/publicacao.json'), key=lambda p: tuple(int(x) for x in p.parent.name.split('-')[1].split('.')))
    return [json.loads(record.read_text())['commit'] for record in reversed(records)]


def published_commit():
    """Commit da última versão publicada: o do publicacao.json da versão mais alta em deploy/."""
    return published_commits()[0]


def removed_after_publication(names):
    """Os arquivos de uma lista de pacote publicado que já saíram da árvore. A limpeza da #16 (3.9.0, decisão do dono de
    27/12/2026) tirou a consulta pública: public_server.py, static/public.js e static/public.css continuam nas listas dos
    pacotes publicados, que não mudam, mas não existem mais aqui."""
    return {n for n in names if not (REPO / n).is_file()}


def tree_bytes(name):
    """Conteúdo de ``name`` na árvore. Um arquivo que saiu depois de uma publicação vem do commit publicado mais recente que
    ainda o tem: os ensaios das versões publicadas continuam montando os pacotes delas, com a lista que elas têm, também depois
    de publicada a versão que o tirou (a 3.9.0 tirou a consulta pública; o commit dela já não tem esses arquivos)."""
    path = REPO / name
    if path.is_file():
        return path.read_bytes()
    for commit in published_commits():
        if subprocess.run(['git', '-C', str(REPO), 'cat-file', '-e', f'{commit}:{name}'], capture_output=True).returncode == 0:
            return subprocess.run(['git', '-C', str(REPO), 'show', f'{commit}:{name}'], check=True, capture_output=True).stdout
    raise FileNotFoundError(f'{name} não existe na árvore nem em nenhum commit publicado')


# Versão ainda sem publicação sobre a qual uma versão seguinte já está sendo feita: o código dela é o do commit em que o branch
# seguinte partiu, não a árvore (que já traz a versão seguinte). A 3.15.0 (#88, bloco B) parte da 3.13.0 do branch
# feat/49-94-design (96ee503). O publicacao.json da versão, quando existir, prevalece; com ele esta entrada deixa de valer.
UNPUBLISHED_BASES = {'3.13.0': '96ee5038e37277a541868cfa7d7e79be5155de4d'}


def version_commit(version):
    """Commit registrado em deploy/versao-<version>/publicacao.json; sem ele, o commit base de UNPUBLISHED_BASES; ou None
    enquanto a versão não foi publicada (o código dela é o da árvore)."""
    record = REPO / 'deploy' / f'versao-{version}' / 'publicacao.json'
    return json.loads(record.read_text()).get('commit') if record.is_file() else UNPUBLISHED_BASES.get(version)


def version_bytes(version, name):
    """Conteúdo de ``name`` no código da versão: do commit publicado dela, quando já publicada; senão, da árvore (tree_bytes).

    Depois da publicação, o código da raiz segue adiante e pode carregar módulos que a lista da versão não tem (a 3.10.0, #80,
    traz access_users.py, importado por cloud_app.py). O ensaio de uma versão publicada monta o pacote dela com o código dela,
    como já fazem os testes da 3.6.0 (tests/versao_360.py)."""
    commit = version_commit(version)
    if commit is None:
        return tree_bytes(name)
    return subprocess.run(['git', '-C', str(REPO), 'show', f'{commit}:{name}'], check=True, capture_output=True).stdout


def version_static(version):
    """Arquivos de static/ no código da versão (nomes relativos a static/): os do commit publicado dela, quando já publicada;
    senão, os da árvore. Assim a lista de uma versão publicada é conferida com o que ela tinha, e um arquivo novo de uma versão
    seguinte (a 3.13.0 traz static/rei.webp) não entra na conta das anteriores."""
    commit = version_commit(version)
    if commit is None:
        return {str(p.relative_to(REPO / 'static')) for p in (REPO / 'static').rglob('*') if p.is_file()}
    listed = subprocess.run(['git', '-C', str(REPO), 'ls-tree', '-r', '--name-only', commit, '--', 'static'],
                            check=True, capture_output=True, text=True).stdout
    return {name[len('static/'):] for name in listed.splitlines()}


def version_served(version):
    """Arquivos de static/ que o código da versão entrega: ``allowed_files`` de server.py, ``PUBLIC_ASSETS`` e ``CLOUD_ASSETS``
    de cloud_app.py (lidos do código, sem executar) e as três páginas. Do commit publicado, quando já publicada."""
    server = version_bytes(version, 'server.py').decode()
    served = set(re.findall(r'"/[^"]+":\s*"([^"]+)"', re.search(r'allowed_files = \{[^}]+\}', server)[0]))
    found = {}
    for node in ast.parse(version_bytes(version, 'cloud_app.py').decode()).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and getattr(node.targets[0], 'id', None) in ('PUBLIC_ASSETS', 'CLOUD_ASSETS'):
            found[node.targets[0].id] = ast.literal_eval(node.value)
    served |= {name for name, kind in found['PUBLIC_ASSETS'].values()} | set(found['CLOUD_ASSETS'].values())
    return served | {'landing.html', 'entrar.html', 'index.html'}


# Arquivos de static/ da consulta pública, entregues pelo public_server.py (nas listas até a 3.8.0), não pelo server.py nem pelo
# cloud_app.py.
PUBLIC_CONSULT_STATIC = frozenset({'public.js', 'public.css'})


def assert_static_of_version(test, version, static_files, removed=frozenset()):
    """A parte de static/ da lista de uma versão é exatamente o que o código dela tem em static/, e todo arquivo dela é
    entregue (pelo server.py ou pelo cloud_app.py; a consulta pública, pelo public_server.py). Lido do commit publicado da
    versão (``version_static`` e ``version_served``), não da árvore: um arquivo novo de uma versão seguinte não pede exceção.
    ``removed`` (os que saíram da árvore depois da publicação) só conta enquanto a versão não tem registro de publicação.
    Devolve (existentes, entregues), para conferências próprias da versão."""
    existing, served = version_static(version), version_served(version)
    listed = {name[len('static/'):] for name in static_files}
    if version_commit(version) is None:
        listed -= {name[len('static/'):] for name in removed if name.startswith('static/')}
    test.assertEqual(existing, listed)  # nada em static/ fora do pacote e nada listado sem arquivo
    test.assertLessEqual(existing - served, PUBLIC_CONSULT_STATIC)  # todo arquivo listado é entregue
    return existing, served


def version_modules(version):
    """Módulos carregados a partir de wsgi.py no código da versão (imports lidos do código, sem executar)."""
    commit = version_commit(version)
    if commit is None:
        local = {p.stem for p in REPO.glob('*.py')}
    else:
        listed = subprocess.run(['git', '-C', str(REPO), 'ls-tree', '--name-only', commit], check=True, capture_output=True, text=True).stdout
        local = {name[:-3] for name in listed.splitlines() if name.endswith('.py')}
    needed, queue = set(), ['wsgi']
    while queue:
        module = queue.pop()
        if module in needed:
            continue
        needed.add(module)
        for node in ast.walk(ast.parse(version_bytes(version, module + '.py').decode())):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module] if isinstance(node, ast.ImportFrom) and node.module else []
            queue.extend(n.split('.')[0] for n in names if n.split('.')[0] in local)
    return needed


# main de 24/12/2026 com o pacote da 3.6.0 (PR #44) e a issue #30 (PR #50), antes da issue #29.
MAIN_BEFORE_29 = 'fd4f749eea8fd0fdabac28575565e809ccc39b47'


def commit_360():
    """Commit da 3.6.0: METAS_COMMIT_360, o do registro da publicação ou, antes dele, a main de antes da #29."""
    if os.environ.get('METAS_COMMIT_360'):
        return os.environ['METAS_COMMIT_360']
    record = REPO / RECORD_360
    if record.is_file() and json.loads(record.read_text()).get('commit'):
        return json.loads(record.read_text())['commit']
    return MAIN_BEFORE_29


def extract_360(target, names=None):
    """Grava em ``target`` os arquivos do commit da 3.6.0 (por padrão, os do pacote 3.6.0)."""
    for name in list(names or a360.FILES):
        path = Path(target) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(subprocess.run(['git', '-C', str(REPO), 'show', f'{commit_360()}:{name}'], check=True, capture_output=True).stdout)

# Migração da #29 refeita à mão, para conferir a 3.6.0 sobre a base migrada mesmo sem earnings.py na árvore. Precisa ser o
# mesmo SQL de earnings.py (conferido quando ele existe).
ENTRY_DETAILS = ("CREATE TABLE IF NOT EXISTS entry_details(entry_id TEXT PRIMARY KEY REFERENCES ledger(id),"
                 "service TEXT CHECK(service IS NULL OR length(service) BETWEEN 1 AND 100),"
                 "minutes INTEGER CHECK(minutes IS NULL OR minutes>0),request_key TEXT,created_at TEXT NOT NULL,previous TEXT)")
CLIENT_AGREEMENTS = ("CREATE TABLE IF NOT EXISTS client_agreements(workplace_id TEXT PRIMARY KEY,"
                     "payment_days INTEGER CHECK(payment_days IS NULL OR payment_days BETWEEN 0 AND 365),"
                     "notes TEXT NOT NULL DEFAULT '' CHECK(length(notes)<=1000),updated_at TEXT NOT NULL)")

# Com a 3.7.0: cliente com acordo (prazo e observações) e um recebimento com serviço e duração. Grava nas duas tabelas novas.
WORK_370 = r'''
import copy, json, sys
from pathlib import Path
code, data, config = Path(sys.argv[1]), Path(sys.argv[2]), json.loads(sys.argv[3])
sys.path.insert(0, str(code))
from domain import Store
store = Store(data, copy.deepcopy(config))
place = store.add_workplace({"name": "Cliente Acordo Fictício", "mode": "fixed", "amount": "150"})
store.edit_agreement({"request_key": "acordo-ficticio", "id": place, "expected": {"payment_days": None, "notes": ""},
                      "payment_days": 15, "notes": "Acordo fictício"})
store.apply(store.proposal({"kind": "payment", "source": "Bar Fictício", "amounts": ["50"], "date": "2026-12-21",
                            "income_category": "freelance", "service": "Show fictício", "duration": "3:30", "label": "Com a 3.7.0"}))
report = store.earnings_report({"period": "all"})
print(json.dumps({"servico_na_consulta": "Show fictício" in json.dumps(report, ensure_ascii=False)}))
'''

# Com a 3.6.0, sobre a base migrada: abre, mostra os totais, grava um recebimento, desfaz e grava de novo, e exporta.
WORK_360 = r'''
import copy, json, sys
from pathlib import Path
code, data, config = Path(sys.argv[1]), Path(sys.argv[2]), json.loads(sys.argv[3])
sys.path.insert(0, str(code))
from domain import Store
store = Store(data, copy.deepcopy(config))
def launch(label):
    pid = store.proposal({"kind": "payment", "source": "Bar Fictício", "amounts": ["70"], "date": "2026-12-22",
                          "income_category": "freelance", "label": label})
    store.apply(pid)
    with store.connection() as db:
        return db.execute("SELECT id FROM action_events WHERE request_key=?", (pid,)).fetchone()["id"]
before = store.snapshot("2026-12-22")["received_cents"]
event = launch("Com a 3.6.0, desfeito")
launched = store.snapshot("2026-12-22")["received_cents"]
undo = store.command({"action": "undo", "event_id": event, "request_key": "desfaz-na-360"})
undone = store.snapshot("2026-12-22")["received_cents"]
launch("Com a 3.6.0 depois da reversão")
after = store.snapshot("2026-12-22")["received_cents"]
exported = store.export()["tables"]
print(json.dumps({"antes": before, "lancado": launched, "desfeito": undone, "depois": after, "undo": undo.get("undone"),
                  "tabelas_exportadas": sorted(exported), "lancamentos_exportados": len(exported["ledger"])}))
'''

# Instalador do pacote extraído que recebe SIGTERM (sem tratamento: o processo morre na hora, como com o console fechado)
# logo DEPOIS de a aplicação nova subir sobre a base real (a migração da base real já aconteceu), antes da conferência.
DIE_AFTER_REAL_MIGRATION = r'''
import os, signal, sys
from pathlib import Path
scripts, archive, root, backups = map(Path, sys.argv[1:5])
sys.path.insert(0, str(scripts))
import instalar
real = instalar.run_startup
def dying(python, code):
    result = real(python, code)
    if Path(code).resolve() == root.resolve():
        os.kill(os.getpid(), signal.SIGTERM)
    return result
instalar.run_startup = dying
instalar.install(archive, root, backups)
'''

# Instalador do pacote extraído morto com SIGKILL (sem chance de limpar nada) num ponto escolhido:
#  - backup: logo depois da cópia do banco, antes do backup do código;
#  - ensaio: a aplicação nova já subiu sobre a cópia do banco na pasta de ensaio (migração feita nela), antes da limpeza;
#  - depois-do-ensaio: ensaio concluído e apagado, antes do marcador;
#  - marcador: marcador gravado, antes de troca-iniciada.json (nenhum arquivo do código trocado);
#  - troca: troca-iniciada.json gravado e 3 arquivos do código já trocados.
DIE_AT = r'''
import os, signal, sys
from pathlib import Path
scripts, archive, root, backups = map(Path, sys.argv[1:5])
point = sys.argv[5]
sys.path.insert(0, str(scripts))
import instalar
def die():
    os.kill(os.getpid(), signal.SIGKILL)
if point == "backup":
    instalar.code_backup = lambda *args: die()
elif point == "ensaio":
    real_startup = instalar.run_startup
    def startup(python, code):
        result = real_startup(python, code)
        if "conferencia" in Path(code).parts:
            die()
        return result
    instalar.run_startup = startup
elif point == "depois-do-ensaio":
    real_trial = instalar.trial
    def trial(*args):
        real_trial(*args)
        die()
    instalar.trial = trial
else:
    real_write = instalar.atomic_write
    written = []
    def write(path, data):
        if point == "marcador" and Path(path).name == "troca-iniciada.json":
            die()
        real_write(path, data)
        if point == "troca" and str(Path(path).resolve()).startswith(str(root.resolve()) + os.sep):
            written.append(path)
            if len(written) == 3:
                die()
    instalar.atomic_write = write
instalar.install(archive, root, backups)
'''

# Hash e sal fictícios do "dono" nas hospedagens de teste: nenhum dos dois pode aparecer na cópia de ensaio.
OWNER_AUTH = {'salt': bytes(range(16)).hex(), 'iterations': 600000, 'password_hash': 'ab' * 32}


def tampering(target, statement):
    """Troca o ``closing`` do instalador: ao fechar a conexão da cópia ``target``, roda ``statement`` nela. Simula uma cópia
    do banco que saiu diferente do original numa tabela, depois do PRAGMA integrity_check."""
    @contextmanager
    def closing_and_changing(connection):
        try:
            yield connection
        finally:
            try:
                if Path(connection.execute('PRAGMA database_list').fetchone()[2]).resolve() == Path(target).resolve():
                    connection.execute(statement)
                    connection.commit()
            finally:
                connection.close()
    return closing_and_changing


def unlock_tree(folder):
    for path in [folder, *folder.rglob('*')] if folder.exists() else []:
        if path.is_dir() and not path.is_symlink():
            path.chmod(0o700)


def git(folder, *args):
    return subprocess.run(('git', '-C', str(folder)) + args, check=True, env=ENV, capture_output=True).stdout.decode().strip()


def commit_all(folder, message):
    git(folder, 'add', '-A')
    git(folder, '-c', 'commit.gpgsign=false', 'commit', '-q', '-m', message)
    return git(folder, 'rev-parse', 'HEAD')


def make_repo_360(folder):
    """Repositório temporário com um commit da 3.6.0 (código e scripts lidos do commit dela). Devolve (repo, commit, pacote
    3.6.0 como (nome, bytes, manifesto)), com o pacote gerado pelo gerador da 3.6.0 a partir do repositório de verdade."""
    extract_360(folder, list(a360.FILES) + list(a360.SCRIPT_SOURCES.values()))
    git(folder, 'init', '-q')
    sha360 = commit_all(folder, '3.6.0')
    return folder, sha360, g360.build(REPO, commit_360(), versao_350.COMMIT_350)


def add_370(folder, sha360, package_360, record=True, change=None):
    """Commit da 3.7.0 por cima: código da raiz, scripts da 3.7.0 e o registro da 3.6.0."""
    for name in arquivos.FILES:
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(version_bytes('3.7.0', name))
    for source in arquivos.SCRIPT_SOURCES.values():
        (folder / source).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO / source, folder / source)
    if record:
        content = record if isinstance(record, dict) else {'version': '3.6.0', 'commit': sha360, 'package_sha256': arquivos.sha256(package_360[1])}
        (folder / RECORD_360).write_text(json.dumps(content))
    elif (folder / RECORD_360).exists():
        (folder / RECORD_360).unlink()
    if change:
        change(folder)
    return commit_all(folder, '3.7.0 ficticia')


def migrate_by_hand(database):
    """A migração da #29 com o SQL de earnings.py, sem o código dela (para a conferência da 3.6.0 rodar sempre)."""
    with sqlite3.connect(database) as db:
        db.execute(ENTRY_DETAILS)
        db.execute(CLIENT_AGREEMENTS)
        db.execute("INSERT INTO meta(key,value) VALUES('schema_trabalhos','1') ON CONFLICT(key) DO UPDATE SET value=excluded.value")


def assert_360_works(test, shown):
    """A 3.6.0 lançou (+R$ 70), desfez (de volta ao total de antes), lançou de novo e exportou, sobre a base migrada."""
    test.assertEqual((shown['lancado'] - shown['antes'], shown['desfeito'], shown['undo'], shown['depois'] - shown['antes']),
                     (7000, shown['antes'], True, 7000))
    test.assertNotIn('entry_details', shown['tabelas_exportadas'])  # a 3.6.0 ignora as tabelas novas
    test.assertNotIn('client_agreements', shown['tabelas_exportadas'])


def run_code(script, code, data):
    done = subprocess.run([sys.executable, '-I', '-c', script, str(code), str(data), json.dumps(CONFIG)], cwd=str(code),
                          capture_output=True, text=True, timeout=300)
    if done.returncode:
        raise AssertionError(done.stderr.strip()[-1500:])
    return json.loads(done.stdout.strip().splitlines()[-1])


def make_hosting_350(root):
    """Árvore como estava no ar com a 3.5.0: o pacote 3.5.0, configuração, dados criados pela 3.5.0 e um arquivo fora do pacote."""
    versao_350.extract(root)
    (root / 'setup_cloud.py').write_text('# ferramenta da instalação inicial, fora do pacote\n')
    (root / 'config.json').write_text(json.dumps(CONFIG))
    data = root / 'data'
    versao_350.make_base(root, data, CONFIG)
    (data / 'config.json').write_text(json.dumps(CONFIG))
    (data / 'deployment.json').write_text(json.dumps({'origin': 'https://exemplo.test'}))
    (data / 'owner-auth.json').write_text(json.dumps(OWNER_AUTH))
    shutil.rmtree(root / '__pycache__', ignore_errors=True)
    return root


def tree(root):
    return {str(p.relative_to(root)): arquivos.sha256(p.read_bytes()) for p in sorted(root.rglob('*'))
            if p.is_file() and '__pycache__' not in p.parts}


def code_tree(root):
    return {k: v for k, v in tree(root).items() if not k.startswith('data/')}


def trabalhos_backups(root):
    folder = root / 'data' / 'backups'
    return sorted(p.name for p in folder.glob(arquivos.MIGRATION_BACKUP_PREFIX + '*')) if folder.is_dir() else []


class ListTest(unittest.TestCase):
    """Roda sempre, com ou sem a #29 na árvore."""

    def test_list_is_the_360_plus_the_new_files_of_the_29(self):
        self.assertEqual(set(arquivos.FILES) - set(a360.FILES), set(arquivos.NEW_FILES))
        self.assertEqual(set(a360.FILES) - set(arquivos.FILES), set())  # nada da 3.6.0 sai sem reversão
        self.assertEqual(set(arquivos.NEW_FILES), {'earnings.py', 'xlsx.py', 'static/earnings.css', 'static/earnings.js'})
        self.assertEqual(len(arquivos.FILES), 47)
        self.assertEqual(set(arquivos.FINANCIAL_TABLES) - set(a360.FINANCIAL_TABLES), set(arquivos.NEW_TABLES))
        # Os 2 scripts do plano aprovado (backup manual e conferência só leitura) vão no pacote; a reversão usa só 3.
        self.assertEqual(set(arquivos.SCRIPTS), {'arquivos.py', 'instalar.py', 'reverter.py', 'backup_antes_370.py',
                                                 'conferir_depois_370.py'})
        self.assertEqual(set(arquivos.REVERT_SCRIPTS), {'arquivos.py', 'instalar.py', 'reverter.py'})
        for name, source in arquivos.SCRIPT_SOURCES.items():
            self.assertTrue((REPO / source).is_file(), source)
            self.assertEqual(Path(source).name, name)
        for name in ('../wsgi.py', 'data/metas.sqlite3', 'config.json', 'tests/x.py', '.env', 'deploy/x.py', 'scripts/x.py', '/etc/x.py'):
            with self.subTest(name=name):
                self.assertFalse(arquivos.safe_path(name))

    def test_hand_migration_is_the_one_in_earnings(self):
        if not HAS_29:
            self.skipTest('earnings.py ainda não está nesta árvore')
        source = (REPO / 'earnings.py').read_text()
        values = {node.targets[0].id: ast.literal_eval(node.value) for node in ast.parse(source).body
                  if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
                  and node.targets[0].id in ('ENTRY_DETAILS', 'CLIENT_AGREEMENTS', 'BACKUP_PREFIX', 'SCHEMA_KEY')}
        self.assertEqual(values, {'ENTRY_DETAILS': ENTRY_DETAILS, 'CLIENT_AGREEMENTS': CLIENT_AGREEMENTS,
                                  'BACKUP_PREFIX': arquivos.MIGRATION_BACKUP_PREFIX, 'SCHEMA_KEY': arquivos.SCHEMA_KEY})


class CheckTest(unittest.TestCase):
    """Conferências da migração sobre uma base de verdade da 3.6.0 (criada pelo código do commit da 3.6.0). Roda sempre."""

    @classmethod
    def setUpClass(cls):
        cls.shared = Path(tempfile.mkdtemp())
        cls.code = cls.shared / 'codigo-360'
        extract_360(cls.code)
        versao_350.make_base(cls.code, cls.shared / 'data', CONFIG)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.shared, True)

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.data = self.tmp / 'data'
        shutil.copytree(self.shared / 'data', self.data)
        self.database = self.data / 'metas.sqlite3'
        self.before = arquivos.financial_summary(self.database)
        self.schema = arquivos.schema_summary(self.database)

    def migrated_copy(self):
        """Como a 3.7.0 faria: backup antes-trabalhos da base de antes, depois as duas tabelas e a marca."""
        (self.data / 'backups').mkdir(exist_ok=True)
        shutil.copy2(self.database, self.data / 'backups' / (arquivos.MIGRATION_BACKUP_PREFIX + 'teste.sqlite3'))
        migrate_by_hand(self.database)

    def check(self, known=()):
        return instalar.check_opening(self.data, set(known), self.before, self.schema, 'teste')['problemas']

    def test_base_of_the_360_is_accepted_and_not_migrated(self):
        self.assertEqual(arquivos.schema_360_problems(self.schema), [])
        self.assertFalse(arquivos.migrated(self.schema))
        self.assertEqual(self.before['entry_details'], {'linhas': 0, 'hash': arquivos.sha256(b'')})

    def test_expected_migration_passes(self):
        self.migrated_copy()
        self.assertEqual(self.check(), [])
        after = arquivos.schema_summary(self.database)
        self.assertTrue(arquivos.migrated(after))
        self.assertEqual(arquivos.schema_360_problems(after), [])  # reinstalação depois de uma reversão só do código
        self.assertEqual(arquivos.financial_summary(self.database), self.before)  # tabelas novas vazias = ausentes

    def test_migration_without_backup_or_with_two_is_caught(self):
        migrate_by_hand(self.database)
        self.assertIn('esperado 1 backup antes-trabalhos-*, encontrados 0', self.check())
        self.migrated_copy()
        shutil.copy2(self.database, self.data / 'backups' / (arquivos.MIGRATION_BACKUP_PREFIX + 'outro.sqlite3'))
        self.assertTrue(any('encontrados 2' in p for p in self.check()))

    def test_backup_that_is_not_the_base_of_before_is_caught(self):
        migrate_by_hand(self.database)
        (self.data / 'backups').mkdir()
        shutil.copy2(self.database, self.data / 'backups' / (arquivos.MIGRATION_BACKUP_PREFIX + 'teste.sqlite3'))  # já migrado
        self.assertTrue(any('não corresponde à base de antes da migração' in p for p in self.check()))

    def test_money_schema_and_other_backups_are_caught(self):
        cases = {
            'tabelas financeiras mudaram: ledger': "UPDATE ledger SET amount_cents=amount_cents+1",
            'tabelas financeiras mudaram: entry_details': "INSERT INTO entry_details(entry_id,service,minutes,request_key,created_at) VALUES((SELECT id FROM ledger LIMIT 1),'x',10,'k','2026-12-24')",
            'objetos novos inesperados no esquema: extra': 'CREATE TABLE extra(x)',
            'objetos removidos do esquema: action_events_entity': 'DROP INDEX action_events_entity',
            'objetos do esquema alterados: workplaces': 'ALTER TABLE workplaces ADD COLUMN extra TEXT',
            'a marca schema_trabalhos não foi gravada em meta': "DELETE FROM meta WHERE key='schema_trabalhos'",
        }
        for expected, statement in cases.items():
            with self.subTest(expected=expected):
                shutil.rmtree(self.data)
                shutil.copytree(self.shared / 'data', self.data)
                self.migrated_copy()
                with sqlite3.connect(self.database) as db:
                    db.execute(statement)
                self.assertTrue(any(p.startswith(expected) for p in self.check()), self.check())
        shutil.rmtree(self.data)
        shutil.copytree(self.shared / 'data', self.data)
        self.migrated_copy()
        (self.data / 'backups' / 'antes-outra-coisa.sqlite3').write_bytes(b'')
        self.assertIn('a abertura da base fez backup inesperado: antes-outra-coisa.sqlite3', self.check())

    def test_already_migrated_base_must_not_change_or_back_up(self):
        self.migrated_copy()
        self.before, self.schema = arquivos.financial_summary(self.database), arquivos.schema_summary(self.database)
        known = set(os.listdir(self.data / 'backups'))
        self.assertEqual(self.check(known), [])
        shutil.copy2(self.database, self.data / 'backups' / (arquivos.MIGRATION_BACKUP_PREFIX + 'de-novo.sqlite3'))
        self.assertTrue(any('fez backup numa base que já tinha as tabelas' in p for p in self.check(known)))

    def test_half_migration_stops_the_install(self):
        with sqlite3.connect(self.database) as db:
            db.execute(ENTRY_DETAILS)
        problems = arquivos.schema_360_problems(arquivos.schema_summary(self.database))
        self.assertTrue(any('migração da 3.7.0 pela metade' in p for p in problems), problems)
        with sqlite3.connect(self.database) as db:
            db.execute('DROP TABLE entry_details')
            db.execute("INSERT INTO meta VALUES('schema_trabalhos','1')")
        self.assertIn('a marca schema_trabalhos está em meta sem as tabelas da 3.7.0',
                      arquivos.schema_360_problems(arquivos.schema_summary(self.database)))

    def test_backup_of_the_installer_is_compared_in_every_table(self):
        # Pendência 3 do plano: a conferência do backup olhava só as tabelas de dinheiro e o esquema.
        target = self.tmp / 'copia.sqlite3'
        done = instalar.database_backup(self.database, target)
        self.assertEqual(done[:2], (self.before, self.schema))
        with sqlite3.connect(self.database) as db:
            others = [t for (t,) in db.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
                      if t not in arquivos.FINANCIAL_TABLES and db.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]]
        self.assertTrue({'meta', 'agenda', 'action_events', 'proposals', 'messages', 'sqlite_sequence'} <= set(others), others)
        for table in others:
            # Uma linha a menos (em meta, uma que não é marca de migração) numa tabela fora das de dinheiro.
            where = " AND key NOT LIKE 'schema_%'" if table == 'meta' else ''
            statement = f'DELETE FROM "{table}" WHERE rowid=(SELECT MAX(rowid) FROM "{table}" WHERE 1{where})'
            with self.subTest(table=table):
                target.unlink()
                with patch.object(instalar, 'closing', tampering(target, statement)):
                    with self.assertRaisesRegex(instalar.InstallError, 'O backup não corresponde ao banco atual.*' + table):
                        instalar.database_backup(self.database, target)
        target.unlink()
        changed = "UPDATE meta SET value=value||' mudado' WHERE rowid=(SELECT MAX(rowid) FROM meta WHERE key NOT LIKE 'schema_%')"
        with patch.object(instalar, 'closing', tampering(target, changed)):
            with self.assertRaisesRegex(instalar.InstallError, 'O backup não corresponde ao banco atual.*meta'):
                instalar.database_backup(self.database, target)
        target.unlink()
        self.assertEqual(instalar.database_backup(self.database, target)[2], len(arquivos.content_summary(self.database)))
        self.assertEqual(arquivos.content_summary(target), arquivos.content_summary(self.database))

    def test_rehearsal_does_not_get_the_owner_password_hash(self):
        # Pendência 2 do plano: o ensaio copiava owner-auth.json (o hash da senha) para a pasta de ensaio.
        root = self.tmp / 'metas'
        extract_360(root)
        (root / 'config.json').write_text(json.dumps(CONFIG))
        shutil.copytree(self.data, root / 'data')
        (root / 'data' / 'config.json').write_text(json.dumps(CONFIG))
        (root / 'data' / 'deployment.json').write_text(json.dumps({'origin': 'https://exemplo.test'}))
        (root / 'data' / 'owner-auth.json').write_text(json.dumps(OWNER_AUTH))
        with sqlite3.connect(root / 'data' / 'access.sqlite3') as db:
            db.execute('CREATE TABLE sessions(digest TEXT PRIMARY KEY,expires REAL NOT NULL)')
            db.execute("INSERT INTO sessions VALUES('sessao-ficticia', 9999999999)")
        backup = self.tmp / 'backups' / 'antes-3.7.0-teste'
        backup.mkdir(parents=True)
        shutil.copy2(self.database, backup / 'metas.sqlite3')
        seen = {}

        def look(python, code):
            data = Path(code) / 'data'
            seen['auth'] = json.loads((data / 'owner-auth.json').read_text())
            seen['files'] = sorted(p.name for p in data.iterdir())
            seen['config'] = (data / 'config.json').read_text()
            return 'parada do teste'

        payload = {name: (root / name).read_bytes() for name in a360.FILES}
        with patch.object(instalar, 'run_startup', look):
            with self.assertRaisesRegex(instalar.InstallError, 'parada do teste'):
                instalar.trial(sys.executable, root, backup, payload, self.before, self.schema)
        self.assertEqual(seen['config'], json.dumps(CONFIG))
        self.assertNotEqual(seen['auth']['password_hash'], OWNER_AUTH['password_hash'])
        self.assertNotEqual(seen['auth']['salt'], OWNER_AUTH['salt'])
        self.assertGreaterEqual(seen['auth']['iterations'], 600000)  # válida para a aplicação subir
        self.assertEqual((len(bytes.fromhex(seen['auth']['salt'])), len(bytes.fromhex(seen['auth']['password_hash']))), (16, 32))
        self.assertEqual(seen['files'], ['config.json', 'deployment.json', 'metas.sqlite3', 'owner-auth.json'])  # sem access.sqlite3
        self.assertFalse((backup / 'conferencia').exists())

    def test_only_attempts_that_died_before_the_swap_are_discarded(self):
        backups = self.tmp / 'backups'

        def attempt(name, *files):
            folder = backups / f'antes-3.7.0-{name}'
            (folder / 'conferencia' / 'codigo' / 'data').mkdir(parents=True)
            shutil.copy2(self.database, folder / 'metas.sqlite3')
            for item in files:
                (folder / item).write_text('{}')
            return folder

        dead = attempt('1-morta-antes-da-troca', 'reversao.json')
        kept = [attempt('2-morta-na-troca', 'reversao.json', instalar.INSTALL_MARKER, instalar.SWAP_STARTED),
                attempt('3-morta-com-marcador', 'reversao.json', instalar.INSTALL_MARKER),
                attempt('4-concluida', 'reversao.json', instalar.SWAP_STARTED, 'recibo.json'),
                attempt('5-restaurada-ou-revertida', 'reversao.json', instalar.SWAP_STARTED)]
        other = backups / 'antes-3.6.0-20261224T120000000000Z'  # de outra versão: não é deste instalador
        other.mkdir(parents=True)
        self.assertEqual(instalar.discard_stale_attempts(backups), [(dead, True, True, [])])
        self.assertFalse(dead.exists())
        for folder in kept + [other]:
            self.assertTrue(folder.is_dir(), folder)
        for folder in kept:
            self.assertTrue((folder / 'metas.sqlite3').is_file(), folder)
        self.assertEqual(instalar.discard_stale_attempts(backups), [])
        self.assertEqual(instalar.discard_stale_attempts(self.tmp / 'nao-existe'), [])
        # Sem permissão para apagar: a pasta é dita como não apagada, com a cópia do banco que ficou.
        stuck = attempt('6-presa')
        stuck.chmod(0o500)
        self.addCleanup(unlock_tree, stuck)
        [(folder, copied, gone, left)] = instalar.discard_stale_attempts(backups)
        self.assertEqual((folder, copied, gone), (stuck, True, False))
        self.assertIn(stuck / 'metas.sqlite3', left)

    def test_revert_uses_the_install_lock(self):
        root = self.tmp / 'metas'
        (root / 'data').mkdir(parents=True)
        (root / 'wsgi.py').write_text('# código fictício\n')
        shutil.copy2(self.database, root / 'data' / 'metas.sqlite3')
        backup = self.tmp / 'antes-3.7.0-teste'
        backup.mkdir()
        (backup / 'reversao.json').write_text(json.dumps({'versao': '3.7.0', 'raiz': str(root), 'arquivos': {}}))
        import fcntl
        handle = os.open(root, os.O_RDONLY)
        self.addCleanup(os.close, handle)
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)  # uma instalação (ou outra reversão) em curso
        before = tree(root)
        with self.assertRaisesRegex(reverter.RevertError, 'Uma instalação ou outra reversão está rodando'):
            reverter.revert(backup, out=lambda line: None)
        self.assertEqual(tree(root), before)

    def test_code_of_the_360_opens_the_migrated_base(self):
        # Decide a reversão: se a 3.6.0 abre a base migrada (com linhas nas tabelas novas), a reversão é só do código.
        self.migrated_copy()
        with sqlite3.connect(self.database) as db:
            entry, place = db.execute('SELECT id FROM ledger LIMIT 1').fetchone()[0], db.execute('SELECT id FROM workplaces LIMIT 1').fetchone()[0]
            db.execute("INSERT INTO entry_details VALUES(?,'Serviço fictício',90,'k','2026-12-24T20:00:00-03:00',"
                       "'{\"service\": null, \"minutes\": null, \"request_key\": \"k0\", \"previous\": null}')", (entry,))
            db.execute("INSERT INTO client_agreements VALUES(?,15,'Acordo fictício','2026-12-24T20:00:00-03:00')", (place,))
        shown = run_code(WORK_360, self.code, self.data)
        assert_360_works(self, shown)
        self.assertNotIn('entry_details', shown['tabelas_exportadas'])  # a 3.6.0 ignora as tabelas novas
        with sqlite3.connect(self.database) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM entry_details').fetchone()[0], 1)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM client_agreements').fetchone()[0], 1)
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(), [])


class PlanScriptsTest(unittest.TestCase):
    """Os 2 scripts do plano aprovado, que agora vão no pacote: backup manual e conferência só leitura. Roda sempre, sobre uma
    base de verdade da 3.6.0 numa pasta que imita /home/Behoms/metas (dados fictícios)."""

    @classmethod
    def setUpClass(cls):
        cls.shared = Path(tempfile.mkdtemp())
        cls.root = cls.shared / 'metas'
        extract_360(cls.root)
        versao_350.make_base(cls.root, cls.root / 'data', CONFIG)
        (cls.root / 'config.json').write_text(json.dumps(CONFIG))
        (cls.root / 'data' / 'config.json').write_text(json.dumps(CONFIG))
        (cls.root / 'data' / 'deployment.json').write_text(json.dumps({'origin': 'https://exemplo.test'}))
        (cls.root / 'data' / 'owner-auth.json').write_text(json.dumps(OWNER_AUTH))
        with sqlite3.connect(cls.root / 'data' / 'access.sqlite3') as db:
            db.execute('CREATE TABLE sessions(digest TEXT PRIMARY KEY,expires REAL NOT NULL)')
            db.execute("INSERT INTO sessions VALUES('sessao-ficticia', 9999999999)")
        shutil.rmtree(cls.root / '__pycache__', ignore_errors=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.shared, True)

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def run_script(self, name, *args):
        return subprocess.run([sys.executable, '-I', str(HERE / name), *map(str, args)], capture_output=True, text=True, timeout=300)

    def test_manual_backup_copies_without_credentials_and_stops_on_a_wrong_root(self):
        target = self.tmp / 'manual-antes-3.7.0-20261225'
        done = self.run_script('backup_antes_370.py', '--raiz', self.root, '--destino', target)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.strip().splitlines()[-1], 'OK')
        self.assertEqual(sorted(p.name for p in target.iterdir()),
                         ['SHA256SUMS.txt', 'access.sqlite3', 'codigo.zip', 'config-raiz.json', 'data-config.json',
                          'data-deployment.json', 'metas.sqlite3'])
        self.assertEqual(oct(target.stat().st_mode & 0o777), '0o700')
        self.assertEqual({oct(p.stat().st_mode & 0o777) for p in target.iterdir()}, {'0o600'})
        self.assertEqual(arquivos.content_summary(target / 'metas.sqlite3'), arquivos.content_summary(self.root / 'data' / 'metas.sqlite3'))
        for line in (target / 'SHA256SUMS.txt').read_text().splitlines():
            digest, name = line.split('  ')
            self.assertEqual(arquivos.sha256((target / name).read_bytes()), digest, name)
        self.assertNotIn(OWNER_AUTH['password_hash'], (target / 'SHA256SUMS.txt').read_text() + done.stdout)
        wrong = self.tmp / 'manual-raiz-errada'
        done = self.run_script('backup_antes_370.py', '--raiz', self.tmp / 'nao-e-a-raiz', '--destino', wrong)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn('ERRO', done.stderr)
        self.assertFalse(wrong.exists())
        done = self.run_script('backup_antes_370.py', '--raiz', self.root, '--destino', target)  # destino já existe
        self.assertNotEqual(done.returncode, 0)

    def test_read_only_check_says_ok_only_for_the_expected_migration(self):
        before = self.tmp / 'antes.sqlite3'
        shutil.copy2(self.root / 'data' / 'metas.sqlite3', before)
        cases = {'migrada': (0, None), 'nao-migrada': (1, None),
                 'valor-mudado': (1, 'UPDATE ledger SET amount_cents=amount_cents+1 WHERE rowid=(SELECT MIN(rowid) FROM ledger)'),
                 'linha-nova': (1, "INSERT INTO client_agreements VALUES((SELECT id FROM workplaces LIMIT 1),7,'','2026-12-25')")}
        for case, (code, statement) in cases.items():
            with self.subTest(case=case):
                after = self.tmp / f'{case}.sqlite3'
                shutil.copy2(before, after)
                if case != 'nao-migrada':
                    migrate_by_hand(after)
                if statement:
                    with sqlite3.connect(after) as db:
                        db.execute(statement)
                digest = arquivos.sha256(after.read_bytes())
                done = self.run_script('conferir_depois_370.py', before, after)
                self.assertEqual(done.returncode, code, done.stdout + done.stderr)
                result = json.loads(done.stdout)
                self.assertEqual(result['conferencia'] == 'OK', code == 0)
                self.assertEqual(arquivos.sha256(after.read_bytes()), digest)  # só leitura


@needs_29
class PackageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shared = Path(tempfile.mkdtemp())
        cls.repo, cls.sha360, cls.package_360 = make_repo_360(cls.shared / 'repo')
        cls.sha370 = add_370(cls.repo, cls.sha360, cls.package_360)
        cls.name, cls.data, cls.manifest = gerar_pacote.build(cls.repo, cls.sha370, cls.sha360)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.shared, True)

    def test_package_is_reproducible_and_starts_from_the_published_360(self):
        self.assertEqual(arquivos.sha256(gerar_pacote.build(self.repo, self.sha370, self.sha360)[1]), arquivos.sha256(self.data))
        self.assertEqual(self.name, f'minhas-metas-3.7.0-{self.sha370[:7]}.zip')
        with zipfile.ZipFile(io.BytesIO(self.data)) as package:
            names = set(package.namelist())
            payload = {n[len('payload/'):]: package.read(n) for n in names if n.startswith('payload/')}
            scripts = {n[len('scripts/'):]: package.read(n) for n in names if n.startswith('scripts/')}
        self.assertEqual(names, {'manifest.json'} | {'payload/' + n for n in arquivos.FILES} | {'scripts/' + n for n in arquivos.SCRIPTS})
        for name, content in payload.items():
            self.assertEqual(content, version_bytes('3.7.0', name), name)
        for name, source in arquivos.SCRIPT_SOURCES.items():
            self.assertEqual(scripts[name], (REPO / source).read_bytes())
            self.assertEqual(self.manifest['scripts'][name], arquivos.sha256((REPO / source).read_bytes()))
        self.assertTrue({'backup_antes_370.py', 'conferir_depois_370.py'} <= set(scripts))
        # A base publicada é exatamente o manifesto do pacote 3.6.0 que o gerador da 3.6.0 produz do commit dela.
        self.assertEqual(self.manifest['base_publicada'], {n: item['sha256'] for n, item in self.package_360[2]['arquivos'].items()})
        self.assertEqual(self.manifest['versao_anterior']['arquivos'], 43)
        self.assertEqual((self.manifest['versao_anterior']['versao'], self.manifest['versao_anterior']['commit']), ('3.6.0', self.sha360))
        # Alterados: o que o gerador calcula comparando com a 3.6.0, sem lista fixa (a 3.6.0 ainda pode receber o PR #47).
        changed = sorted(n for n in arquivos.FILES if arquivos.sha256(version_bytes('3.7.0', n)) != self.manifest['base_publicada'].get(n))
        self.assertEqual(self.manifest['alterados'], changed)
        self.assertTrue(set(arquivos.NEW_FILES) <= set(changed))

    def test_generator_refusals(self):
        cases = []
        bare = self.shared / 'sem-registro'
        repo, sha360, package = make_repo_360(bare)
        sha370 = add_370(repo, sha360, package, record=None)
        cases.append(((repo, sha370, sha360), 'não tem deploy/versao-3.6.0/publicacao.json'))
        other = self.shared / 'outro-registro'
        repo2, sha360b, package2 = make_repo_360(other)
        sha370b = add_370(repo2, sha360b, package2, record={'version': '3.6.0', 'commit': '0' * 40})
        cases.append(((repo2, sha370b, sha360b), 'registra o commit 000000000000'))
        cases.append(((self.repo, self.sha370, self.sha370), 'são o mesmo commit'))
        cases.append(((self.repo, self.sha360, self.sha360), 'a issue #29 ainda não entrou'))
        for args, message in cases:
            with self.subTest(message=message):
                with self.assertRaises(SystemExit) as stopped:
                    gerar_pacote.build(*args)
                self.assertIn(message, str(stopped.exception))
        with self.assertRaises(SystemExit), patch('sys.stderr'):
            gerar_pacote.main(['--commit', 'HEAD'])  # --commit-360 é obrigatório

    def test_commit_with_the_29_is_not_the_360(self):
        repo = self.shared / 'depois-da-370'
        shutil.copytree(self.repo, repo)
        with (repo / 'wsgi.py').open('a') as code:
            code.write('\n# depois da 3.7.0\n')
        later = commit_all(repo, 'depois da 3.7.0')
        with self.assertRaises(SystemExit) as stopped:
            gerar_pacote.build(repo, later, self.sha370)  # a 3.7.0 passada como se fosse a 3.6.0
        self.assertIn('já tem earnings.py', str(stopped.exception))

    def test_list_covers_every_module_and_file_the_app_loads(self):
        needed = version_modules('3.7.0')
        # Saíram depois da publicação (consulta pública, limpeza da #16): ficam na lista publicada, fora da árvore e do que o app carrega.
        removed = removed_after_publication(set(arquivos.FILES))
        self.assertLessEqual(removed, {'public_server.py', 'static/public.js', 'static/public.css'})
        # Os módulos vêm do código da versão (do commit publicado dela, quando já publicada): a lista não perde o que ela carrega.
        published = version_commit('3.7.0') is not None
        self.assertEqual({m + '.py' for m in needed}, set(arquivos.PYTHON_FILES) - (set() if published else removed))
        assert_static_of_version(self, '3.7.0', arquivos.STATIC_FILES, removed)


@needs_29
class InstallTest(unittest.TestCase):
    """Ensaio 3.6.0 → 3.7.0 → reversão. A hospedagem com a 3.6.0 é montada uma vez (3.5.0 + instalador da 3.6.0) e copiada."""

    @classmethod
    def setUpClass(cls):
        cls.shared = Path(tempfile.mkdtemp())
        repo, sha360, package_360 = make_repo_360(cls.shared / 'repo')
        sha370 = add_370(repo, sha360, package_360)
        name, data, cls.manifest = gerar_pacote.build(repo, sha370, sha360)
        cls.archive_bytes, cls.archive_name = data, name
        golden = cls.shared / 'home' / 'Behoms' / 'metas'
        make_hosting_350(golden)
        path_360 = cls.shared / package_360[0]
        path_360.write_bytes(package_360[1])
        lines = []
        receipt = i360.install(path_360, golden, cls.shared / 'home' / 'Behoms' / 'backups', out=lines.append)
        assert receipt['status'] == 'instalado_aguardando_reload', lines
        shutil.rmtree(golden / '__pycache__', ignore_errors=True)
        cls.golden = golden
        cls.code_360 = code_tree(golden)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.shared, True)

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = self.tmp / 'home' / 'Behoms' / 'metas'
        shutil.copytree(self.golden, self.root)
        self.backups = self.tmp / 'home' / 'Behoms' / 'backups'
        self.database = self.root / 'data' / 'metas.sqlite3'
        self.archive = self.tmp / self.archive_name
        self.archive.write_bytes(self.archive_bytes)
        self.lines = []

    def install(self, **extra):
        return instalar.install(self.archive, self.root, self.backups, out=self.lines.append, **extra)

    def startup(self):
        shutil.rmtree(self.root / '__pycache__', ignore_errors=True)
        return instalar.run_startup(sys.executable, self.root)

    def staging(self):
        staging = self.tmp / 'home' / 'Behoms' / 'deploy-3.7.0'
        if not staging.exists():
            with zipfile.ZipFile(self.archive) as package:
                package.extractall(staging)
        return staging

    def die_at(self, point):
        staging = self.staging()
        return subprocess.run([sys.executable, '-I', '-c', DIE_AT, str(staging / 'scripts'), str(self.archive), str(self.root),
                               str(self.backups), point], capture_output=True, text=True, timeout=600)

    def attempts(self):
        return sorted(p.resolve() for p in self.backups.glob('antes-3.7.0-*'))

    def cli(self, script, *args):
        return subprocess.run([sys.executable, '-I', str(self.staging() / 'scripts' / script), *map(str, args)],
                              capture_output=True, text=True, timeout=600)

    def test_rehearsal_360_to_370_and_back_and_again(self):
        totals_360 = versao_350.open_with(self.root, self.root / 'data', CONFIG)
        money = arquivos.financial_summary(self.database)
        schema = arquivos.schema_summary(self.database)
        self.assertFalse(arquivos.migrated(schema))
        # Instalação pela linha de comando, a partir do pacote extraído, como no console.
        done = self.cli('instalar.py', self.archive, '--raiz', self.root, '--backups', self.backups)
        self.assertEqual(done.returncode, 0, done.stderr)
        receipt = json.loads(done.stdout.splitlines()[0])
        self.assertEqual((receipt['status'], receipt['financeiro_igual'], receipt['integridade']), ('instalado_aguardando_reload', True, 'ok'))
        self.assertEqual(receipt['arquivos_novos'], list(arquivos.NEW_FILES))
        self.assertEqual(receipt['arquivos_atualizados'], 47)
        migration = receipt['migracao']
        self.assertEqual((migration['tabelas_criadas'], migration['base_ja_migrada'], migration['schema_trabalhos']),
                         (list(arquivos.NEW_TABLES), False, '1'))
        self.assertEqual(migration['linhas_nas_tabelas_novas'], {'entry_details': 0, 'client_agreements': 0})
        backups = trabalhos_backups(self.root)
        self.assertEqual(len(backups), 1)  # o backup da migração aparece uma vez (o do ensaio ficou na cópia, já apagada)
        self.assertEqual(migration['backup_antes_trabalhos'], str((self.root / 'data' / 'backups' / backups[0]).resolve()))
        backup_dir = Path(receipt['backup'])
        self.assertFalse((backup_dir / 'conferencia').exists())
        self.assertFalse((backup_dir / instalar.INSTALL_MARKER).exists())
        self.assertTrue((backup_dir / instalar.SWAP_STARTED).is_file())
        self.assertEqual({oct(p.stat().st_mode & 0o777) for p in backup_dir.rglob('*') if p.is_file()}, {'0o600'})
        self.assertIn('1 backup antes-trabalhos conferido', done.stdout)
        with sqlite3.connect(backup_dir / 'metas.sqlite3') as db:
            tables = db.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table'").fetchone()[0]
        self.assertEqual(receipt['backup_tabelas_conferidas'], tables)
        self.assertEqual(sorted(p.name for p in (backup_dir / 'scripts').iterdir()), sorted(arquivos.REVERT_SCRIPTS))
        self.assertIn(f'python3.13 "{backup_dir / "scripts" / "reverter.py"}" "{backup_dir}"', done.stdout)
        # Tabelas financeiras idênticas, esquema anterior intacto, só as duas tabelas novas a mais.
        self.assertEqual(arquivos.financial_summary(self.database), money)
        after = arquivos.schema_summary(self.database)
        self.assertEqual(set(after['objetos']) - set(schema['objetos']), set(arquivos.NEW_TABLES))
        self.assertTrue(all(after['objetos'][k] == v for k, v in schema['objetos'].items()))
        self.assertEqual(arquivos.schema_summary(self.root / 'data' / 'backups' / backups[0])['hash'], schema['hash'])
        for name, item in self.manifest['arquivos'].items():
            self.assertEqual(arquivos.sha256((self.root / name).read_bytes()), item['sha256'], name)
        self.assertEqual(versao_350.open_with(self.root, self.root / 'data', CONFIG), totals_360)  # a 3.7.0 mostra os mesmos totais
        # Uso da 3.7.0: acordo de cliente e recebimento com serviço e duração.
        self.assertEqual(run_code(WORK_370, self.root, self.root / 'data'), {'servico_na_consulta': True})
        with sqlite3.connect(self.database) as db:
            self.assertEqual(db.execute('SELECT service,minutes FROM entry_details').fetchall(), [('Show fictício', 210)])
            self.assertEqual(db.execute('SELECT payment_days,notes FROM client_agreements').fetchall(), [(15, 'Acordo fictício')])
        totals_370 = versao_350.open_with(self.root, self.root / 'data', CONFIG)
        # Reversão: só o código; o banco não muda nem um byte.
        db_bytes = arquivos.sha256(self.database.read_bytes())
        done = self.cli('reverter.py', backup_dir)
        self.assertEqual(done.returncode, 0, done.stderr)
        result = json.loads(done.stdout.splitlines()[0])
        self.assertEqual((result['esquema_anterior_igual'], result['tabelas_da_versao_que_ficam'], sorted(result['removidos'])),
                         (True, sorted(arquivos.NEW_TABLES), sorted(arquivos.NEW_FILES)))
        self.assertIn('Ficam no banco as tabelas', done.stdout)
        self.assertEqual(arquivos.sha256(self.database.read_bytes()), db_bytes)
        self.assertEqual(code_tree(self.root), self.code_360)
        # A 3.6.0 de volta: sobe como no Reload, mostra os totais com o lançamento da 3.7.0 e grava.
        self.assertIsNone(self.startup())
        self.assertEqual(versao_350.open_with(self.root, self.root / 'data', CONFIG), totals_370)
        shown = run_code(WORK_360, self.root, self.root / 'data')
        assert_360_works(self, shown)
        # De novo a 3.7.0: base já migrada, nenhum backup novo da migração, e o que foi gravado com a 3.7.0 continua lá.
        receipt = self.install()
        self.assertEqual((receipt['status'], receipt['migracao']['base_ja_migrada'], receipt['migracao']['tabelas_criadas']),
                         ('instalado_aguardando_reload', True, []))
        self.assertEqual(trabalhos_backups(self.root), backups)
        self.assertEqual(receipt['migracao']['linhas_nas_tabelas_novas'], {'entry_details': 1, 'client_agreements': 1})
        self.assertTrue(any('nenhum backup (base já migrada)' in line for line in self.lines))

    def test_revert_does_not_need_the_package_folder(self):
        # Pendência 1 do plano: o reverter.py só existia na pasta do pacote extraído (~/deploy-3.7.0).
        receipt = self.install()
        backup = Path(receipt['backup'])
        with zipfile.ZipFile(self.archive) as package:
            for name in arquivos.REVERT_SCRIPTS:
                self.assertEqual((backup / 'scripts' / name).read_bytes(), package.read('scripts/' + name), name)
        self.assertEqual(oct((backup / 'scripts').stat().st_mode & 0o777), '0o700')
        self.assertFalse((self.tmp / 'home' / 'Behoms' / 'deploy-3.7.0').exists())  # nenhuma pasta do pacote extraída
        db_bytes = arquivos.sha256(self.database.read_bytes())
        done = subprocess.run([sys.executable, '-I', str(backup / 'scripts' / 'reverter.py'), str(backup)], capture_output=True,
                              text=True, timeout=600)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout.splitlines()[0])['esquema_anterior_igual'], True)
        self.assertEqual(code_tree(self.root), self.code_360)
        self.assertEqual(arquivos.sha256(self.database.read_bytes()), db_bytes)

    def test_install_killed_before_the_swap_is_discarded_by_the_next_run(self):
        # Morto antes da troca (no backup, no meio do ensaio, logo depois dele), sobrava a pasta inteira da tentativa, com
        # cópias do banco (e, no ensaio, o hash da senha). A execução seguinte a apaga antes de qualquer outra coisa.
        before = tree(self.root)
        dead = []
        for point in ('backup', 'ensaio', 'depois-do-ensaio'):
            with self.subTest(point=point):
                done = self.die_at(point)
                self.assertEqual(done.returncode, -signal.SIGKILL, done.stderr)
                folders = self.attempts()
                self.assertEqual(len(folders), 1, folders)  # a morta anterior foi apagada por esta execução
                self.assertNotIn(folders[0], dead)
                dead.append(folders[0])
                self.assertTrue((folders[0] / 'metas.sqlite3').is_file())  # sobrou a cópia do banco
                self.assertFalse((folders[0] / instalar.SWAP_STARTED).exists())
                self.assertFalse((folders[0] / instalar.INSTALL_MARKER).exists())
                if point == 'ensaio':
                    left = folders[0] / 'conferencia' / 'codigo' / 'data'
                    self.assertEqual(len(list((left / 'backups').glob(arquivos.MIGRATION_BACKUP_PREFIX + '*'))), 1)  # no meio
                    self.assertNotEqual(json.loads((left / 'owner-auth.json').read_text())['password_hash'], OWNER_AUTH['password_hash'])
                self.assertEqual(tree(self.root), before)  # nada mudou no ar
        last = dead[-1]
        # Execução seguinte sem conseguir apagar a pasta: para sem mudar nada e diz qual pasta, com a cópia que ficou.
        last.chmod(0o500)
        self.addCleanup(unlock_tree, last)
        with self.assertRaises(instalar.InstallError) as stopped:
            self.install()
        self.assertIn(f'Não consegui apagar a pasta de uma tentativa interrompida antes da troca dos arquivos: {last} (ainda com '
                      'cópia do banco, dados privados)', str(stopped.exception))
        self.assertEqual(tree(self.root), before)
        self.assertEqual(self.attempts(), [last])  # nenhuma tentativa nova
        last.chmod(0o700)
        # Execução seguinte normal: apaga a pasta inteira da tentativa morta e instala.
        receipt = self.install()
        self.assertEqual(receipt['status'], 'instalado_aguardando_reload')
        self.assertIn(f'Tentativa interrompida antes da troca dos arquivos apagada, com a cópia do banco dela: {last}', self.lines)
        self.assertEqual(self.attempts(), [Path(receipt['backup'])])
        self.assertEqual(list(self.backups.glob('*/conferencia')), [])
        self.assertEqual(list(self.backups.rglob('owner-auth.json')), [])
        self.assertEqual(len(trabalhos_backups(self.root)), 1)

    def test_install_killed_after_the_swap_started_is_never_discarded(self):
        # Morto com o marcador gravado (antes ou depois de troca-iniciada.json): a pasta é backup de retorno e fica. A execução
        # seguinte para e manda voltar com o reverter.py guardado nela; depois, a instalação segue.
        for point in ('marcador', 'troca'):
            with self.subTest(point=point):
                done = self.die_at(point)
                self.assertEqual(done.returncode, -signal.SIGKILL, done.stderr)
                attempt = self.attempts()[-1]
                self.assertTrue((attempt / instalar.INSTALL_MARKER).is_file())
                self.assertEqual((attempt / instalar.SWAP_STARTED).is_file(), point == 'troca')
                self.assertEqual(code_tree(self.root) == self.code_360, point == 'marcador')  # na troca, código misturado
                kept = tree(attempt)
                with self.assertRaises(instalar.InstallError) as stopped:
                    self.install()
                message = str(stopped.exception)
                self.assertIn(f'interrompida em {attempt}', message)
                self.assertIn(f'python3.13 "{attempt / "scripts" / "reverter.py"}" "{attempt}"', message)
                self.assertEqual(tree(attempt), kept)  # nada da pasta saiu
                done = subprocess.run([sys.executable, '-I', str(attempt / 'scripts' / 'reverter.py'), str(attempt)],
                                      capture_output=True, text=True, timeout=600)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(code_tree(self.root), self.code_360)
                self.assertFalse((attempt / instalar.INSTALL_MARKER).exists())
        swapped = self.attempts()[-1]
        receipt = self.install()
        self.assertEqual(receipt['status'], 'instalado_aguardando_reload')
        # A que chegou à troca fica para sempre; a do marcador, revertida sem troca nenhuma, saiu como tentativa de antes da troca.
        self.assertEqual(self.attempts(), sorted([swapped, Path(receipt['backup'])]))
        self.assertTrue((swapped / 'metas.sqlite3').is_file() and (swapped / 'reversao.json').is_file())

    def test_rehearsal_copy_that_cannot_be_removed_stops_before_the_swap(self):
        real = shutil.rmtree

        def keeps_the_rehearsal(path, *args, **kwargs):
            if Path(path).name == 'conferencia':
                return None
            return real(path, *args, **kwargs)

        before = tree(self.root)
        with patch.object(instalar.shutil, 'rmtree', keeps_the_rehearsal):
            with self.assertRaisesRegex(instalar.InstallError, 'Não consegui apagar a cópia do banco usada no ensaio.*'
                                                               'A cópia do banco feita para esta tentativa foi apagada'):
                self.install()
        self.assertEqual(tree(self.root), before)
        self.assertEqual(self.attempts(), [])  # falha antes da troca: a pasta desta tentativa sai inteira na hora
        receipt = self.install()
        self.assertEqual(receipt['status'], 'instalado_aguardando_reload')
        self.assertEqual(list(self.backups.glob('*/conferencia')), [])

    def test_second_install_at_the_same_time_stops(self):
        import fcntl
        handle = os.open(self.root, os.O_RDONLY)
        self.addCleanup(os.close, handle)
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        before = tree(self.root)
        with self.assertRaisesRegex(instalar.InstallError, 'Outra instalação ou reversão está rodando'):
            self.install()
        self.assertEqual(tree(self.root), before)
        self.assertEqual(list(self.backups.glob('antes-3.7.0-*')), [])

    def test_package_with_a_script_outside_the_list_is_refused(self):
        before = tree(self.root)
        with zipfile.ZipFile(self.archive) as package:
            entries = {name: package.read(name) for name in package.namelist()}
        variants = {'extra': {**entries, 'scripts/outro.py': b'print(1)\n'},
                    'sem-conferir': {k: v for k, v in entries.items() if k != 'scripts/conferir_depois_370.py'}}
        for case, content in variants.items():
            with self.subTest(case=case):
                archive = self.tmp / f'{case}.zip'
                with zipfile.ZipFile(archive, 'w') as output:
                    for name, data in content.items():
                        output.writestr(name, data)
                with self.assertRaisesRegex(instalar.InstallError, 'arquivos inesperados ou faltando'):
                    instalar.install(archive, self.root, self.backups, out=self.lines.append)
        self.assertEqual(tree(self.root), before)
        self.assertEqual(list(self.backups.glob('antes-3.7.0-*')), [])

    def test_code_that_is_not_the_360_stops_before_any_change(self):
        (self.root / 'static' / 'display-mode.js').write_text('// mudado à mão\n')
        before = tree(self.root)
        with self.assertRaisesRegex(instalar.InstallError, 'não é o do pacote 3.6.0.*static/display-mode.js'):
            self.install()
        self.assertEqual(tree(self.root), before)
        self.assertEqual(list(self.backups.glob('antes-3.7.0-*')), [])

    def test_base_outside_the_360_schema_stops(self):
        with sqlite3.connect(self.database) as db:
            db.execute(ENTRY_DETAILS)
        before = tree(self.root)
        with self.assertRaisesRegex(instalar.InstallError, 'não está no esquema da 3.6.0.*pela metade'):
            self.install()
        self.assertEqual(tree(self.root), before)

    def test_installing_twice_changes_nothing(self):
        self.install()
        before = tree(self.root)
        with self.assertRaisesRegex(instalar.InstallError, 'já está instalada'):
            self.install()
        self.assertEqual(tree(self.root), before)

    def test_failure_on_the_real_base_puts_back_the_code_and_the_360_opens_the_migrated_base(self):
        real = instalar.run_startup

        def fails_after_migrating(python, code):
            result = real(python, code)
            return 'falha simulada depois da migração' if Path(code).resolve() == self.root.resolve() else result

        with patch.object(instalar, 'run_startup', fails_after_migrating):
            with self.assertRaises(instalar.InstallError) as stopped:
                self.install()
        message = str(stopped.exception)
        self.assertIn('O código anterior foi restaurado e conferido arquivo a arquivo.', message)
        self.assertIn('A base real já tinha sido migrada e ficou com as tabelas entry_details e client_agreements', message)
        self.assertEqual(code_tree(self.root), self.code_360)
        self.assertEqual(len(trabalhos_backups(self.root)), 1)
        self.assertIsNone(self.startup())  # a 3.6.0 sobe sobre a base migrada
        receipt = self.install()  # e a instalação seguinte reaproveita a migração
        self.assertEqual((receipt['status'], receipt['migracao']['base_ja_migrada']), ('instalado_aguardando_reload', True))
        self.assertEqual(len(trabalhos_backups(self.root)), 1)

    def test_install_killed_after_migrating_the_real_base_is_resumed(self):
        staging = self.staging()
        done = subprocess.run([sys.executable, '-I', '-c', DIE_AFTER_REAL_MIGRATION, str(staging / 'scripts'), str(self.archive),
                               str(self.root), str(self.backups)], capture_output=True, text=True, timeout=600)
        self.assertEqual(done.returncode, -signal.SIGTERM, done.stderr)
        backup = next(self.backups.glob('antes-3.7.0-*')).resolve()
        self.assertTrue((backup / instalar.INSTALL_MARKER).is_file())
        self.assertTrue((backup / instalar.SWAP_STARTED).is_file())
        self.assertTrue(arquivos.migrated(arquivos.schema_summary(self.database)))  # a base real já foi migrada
        receipt = self.install()
        self.assertEqual((receipt['status'], receipt['conferencia_final_retomada'], receipt['backup']),
                         ('instalado_aguardando_reload', True, str(backup)))
        self.assertEqual(receipt['migracao']['tabelas_criadas'], list(arquivos.NEW_TABLES))
        self.assertEqual(len(trabalhos_backups(self.root)), 1)
        self.assertFalse((backup / instalar.INSTALL_MARKER).exists())
        self.assertTrue((backup / instalar.SWAP_STARTED).is_file())  # a pasta fica: chegou à troca
        self.assertEqual(self.attempts(), [backup])

    def test_damaged_or_other_version_package_changes_nothing(self):
        before = tree(self.root)
        damaged = self.tmp / 'danificado.zip'
        damaged.write_bytes(self.archive_bytes[:-200])
        with self.assertRaises(instalar.InstallError):
            instalar.install(damaged, self.root, self.backups, out=self.lines.append)
        self.assertEqual(tree(self.root), before)
        self.assertEqual(list(self.backups.glob('antes-3.7.0-*')), [])


if __name__ == '__main__':
    unittest.main()
