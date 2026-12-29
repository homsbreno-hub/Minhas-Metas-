"""Pacote e scripts de publicação da versão 3.13.0 (deploy/versao-3.13.0, #49 nova estética e #94 nova landing): gerar,
instalar sobre a 3.12.0 publicada, conferir que nada muda em metas.sqlite3, em access.sqlite3 nem em owner-auth.json e reverter
o código para o exato da 3.12.0, removendo o arquivo novo ``static/rei.webp``. No molde de test_deploy_3120.py, com o arquivo
novo tratado como o access_users.py da 3.10.0 (test_deploy_3100.py): sem migração e sem script de console.

A hospedagem fictícia é a de test_deploy_3100.py (3.5.0 e os instaladores da 3.6.0 à 3.9.0, com os pacotes publicados), mais
o usuário 1 criado pelo criar_usuario_dono.py da 3.10.0 e os pacotes publicados da 3.10.0, da 3.10.1, da 3.11.0 e da 3.12.0
(gerados aqui dos commits registrados em ``deploy/versao-x/publicacao.json``, com o mesmo sha256), cada um instalado pelo
instalador dele. Só dados fictícios, nada de rede e nenhum acesso à hospedagem real. Os commits: ``METAS_COMMIT_3100``,
``METAS_COMMIT_3101``, ``METAS_COMMIT_3110`` e ``METAS_COMMIT_3120`` ou os dos registros.
"""
import io
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import zipfile
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import acesso_console
import acesso_ficticio
import test_deploy_370 as d370  # o módulo, não as classes: classes de teste importadas rodariam de novo aqui
import test_deploy_3100 as d3100
import test_deploy_3101 as d3101
import test_deploy_3110 as d3110
import test_deploy_3120 as d3120
import versao_350

REPO = Path(__file__).resolve().parents[1]
HERE = REPO / 'deploy' / 'versao-3.13.0'
arquivos, gerar_pacote, instalar, reverter = d370._load(HERE)
a3100, g3100, i3100 = d3100.arquivos, d3100.gerar_pacote, d3100.instalar
a3101, g3101, i3101 = d3101.arquivos, d3101.gerar_pacote, d3101.instalar
a3110, g3110, i3110 = d3110.arquivos, d3110.gerar_pacote, d3110.instalar
a3120, g3120, i3120 = d3120.arquivos, d3120.gerar_pacote, d3120.instalar

PUBLISHED_3100, PUBLISHED_3101, PUBLISHED_3110 = d3120.PUBLISHED_3100, d3120.PUBLISHED_3101, d3120.PUBLISHED_3110
package_3100, package_3101, package_3110 = d3120.package_3100, d3120.package_3101, d3120.package_3110
RECORD_3120 = 'deploy/versao-3.12.0/publicacao.json'
PUBLISHED_3120 = json.loads((REPO / RECORD_3120).read_text())
COMMIT_3120 = os.environ.get('METAS_COMMIT_3120') or PUBLISHED_3120['commit']
git, commit_all, code_tree = d370.git, d370.commit_all, d370.code_tree
EMAIL, SENHA, APELIDO = acesso_ficticio.EMAIL, acesso_ficticio.SENHA, acesso_ficticio.APELIDO
NEW = 'static/rei.webp'
# Os 13 arquivos da lista da 3.12.0 que a 3.13.0 muda (git diff dca2de7..HEAD, restrito à lista do pacote).
CHANGED = ['cloud_app.py', 'server.py', 'static/analysis.js', 'static/demo/agenda.webp', 'static/demo/inicio.webp',
           'static/demo/registros.webp', 'static/display-mode.css', 'static/display-mode.js', 'static/experience.js',
           'static/general.js', 'static/landing.css', 'static/landing.html', 'static/tokens.css']

# O visitante sem sessão pede a página pública, o retrato do Rei e o leão grande do painel (que continua fechado).
VISITOR = r'''
import io, json, sys
from pathlib import Path
code = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(code))
import wsgi
origin = json.loads((code / "data" / "deployment.json").read_text())["origin"]
result = {}
for path in ("/", "/rei.webp", "/lion-real.png"):
    answer = {}
    environ = {"PATH_INFO": path, "REQUEST_METHOD": "GET", "HTTP_HOST": origin.split("//", 1)[1], "wsgi.url_scheme": "https",
               "QUERY_STRING": "", "wsgi.input": io.BytesIO(b""), "REMOTE_ADDR": "127.0.0.1"}
    out = b"".join(wsgi.application(environ, lambda status, headers: answer.update(status=int(status.split()[0]), headers=headers)))
    kind = next((value for name, value in answer["headers"] if name.lower() == "content-type"), "")
    result[path] = [answer["status"], kind.split(";")[0], len(out)]
print(json.dumps(result))
'''


def visitor(root):
    shutil.rmtree(root / '__pycache__', ignore_errors=True)
    done = subprocess.run([sys.executable, '-I', '-B', '-c', VISITOR, str(root)], cwd=str(root), capture_output=True, text=True,
                          timeout=300)
    if done.returncode:
        raise AssertionError(done.stderr.strip()[-1500:])
    return json.loads(done.stdout.strip().splitlines()[-1])


def package_3120():
    """O pacote 3.12.0 que o gerador da 3.12.0 produz do commit publicado: (nome, bytes, manifesto)."""
    return g3120.build(REPO, COMMIT_3120, PUBLISHED_3120['previous_commit'])


def show(commit, name):
    return subprocess.run(['git', '-C', str(REPO), 'show', f'{commit}:{name}'], check=True, capture_output=True).stdout


def make_repo_3120(folder):
    """Repositório temporário com um commit da 3.12.0 publicada (código e scripts lidos do commit dela)."""
    for name in list(a3120.FILES) + list(a3120.SCRIPT_SOURCES.values()):
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(show(COMMIT_3120, name))
    git(folder, 'init', '-q')
    return folder, commit_all(folder, '3.12.0')


def add_3130(folder, sha3120, record=True, change=None):
    """Commit da 3.13.0 por cima: código da 3.13.0 (desta árvore enquanto não publicada; do commit publicado depois), scripts
    da 3.13.0 e o registro da 3.12.0."""
    for name in arquivos.FILES:
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(d370.version_bytes('3.13.0', name))
    for source in arquivos.SCRIPT_SOURCES.values():
        (folder / source).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO / source, folder / source)
    if record:
        content = record if isinstance(record, dict) else {'version': '3.12.0', 'commit': sha3120, 'package_sha256': 'f' * 64}
        (folder / RECORD_3120).parent.mkdir(parents=True, exist_ok=True)
        (folder / RECORD_3120).write_text(json.dumps(content))
    if change:
        change(folder)
    return commit_all(folder, '3.13.0 ficticia')


def changed_since_3120():
    """Arquivos da lista da 3.13.0 diferentes do commit da 3.12.0 publicada (o novo, que não existe nela, entra)."""
    present = set(subprocess.run(['git', '-C', str(REPO), 'ls-tree', '-r', '--name-only', COMMIT_3120], check=True,
                                 capture_output=True, text=True).stdout.splitlines())
    return sorted(n for n in arquivos.FILES if n not in present or show(COMMIT_3120, n) != d370.version_bytes('3.13.0', n))


class ListTest(unittest.TestCase):
    def test_list_is_the_3120_list_plus_rei_webp(self):
        self.assertEqual((arquivos.VERSION, arquivos.PREVIOUS), ('3.13.0', '3.12.0'))
        self.assertEqual((arquivos.NEW_FILES, arquivos.LEFT_BEHIND), ((NEW,), ()))
        self.assertEqual(arquivos.PYTHON_FILES, a3120.PYTHON_FILES)
        self.assertEqual(set(arquivos.FILES), set(a3120.FILES) | {NEW})
        self.assertEqual((len(arquivos.FILES), len(set(arquivos.FILES))), (46, 46))
        self.assertEqual(set(package_3120()[2]['arquivos']), set(a3120.FILES))  # o pacote publicado não tinha o rei.webp
        self.assertEqual((arquivos.FINANCIAL_TABLES, arquivos.SCHEMA_MARKS), (a3120.FINANCIAL_TABLES, a3120.SCHEMA_MARKS))
        self.assertEqual(arquivos.PREVIOUS_TABLES, a3100.PREVIOUS_TABLES)
        self.assertEqual(set(arquivos.SCRIPTS), {'arquivos.py', 'instalar.py', 'reverter.py'})
        self.assertEqual(set(arquivos.REVERT_SCRIPTS), {'arquivos.py', 'instalar.py', 'reverter.py'})
        for name, source in arquivos.SCRIPT_SOURCES.items():
            self.assertTrue((REPO / source).is_file(), source)
            self.assertEqual(Path(source).name, name)
        self.assertTrue(arquivos.safe_path(NEW))

    def test_list_covers_every_module_and_file_the_app_loads(self):
        self.assertEqual({m + '.py' for m in d370.version_modules('3.13.0')}, set(arquivos.PYTHON_FILES))
        existing, served = d370.assert_static_of_version(self, '3.13.0', arquivos.STATIC_FILES)
        self.assertEqual(served, existing)  # nada entregue sem arquivo
        self.assertIn('rei.webp', existing)

    def test_code_changes_are_exactly_the_declared_ones(self):
        # A lista registrada no ROTEIRO e no CHANGELOG: 13 alterados e o novo.
        self.assertEqual(changed_since_3120(), sorted(CHANGED + [NEW]))
        self.assertNotIn(NEW, show(COMMIT_3120, 'cloud_app.py').decode())

    def test_approved_changes_only_inherit_every_entry_of_the_3120(self):
        mine = json.loads((HERE / 'mudancas_aprovadas.json').read_text())
        published = json.loads(show(COMMIT_3120, 'deploy/versao-3.12.0/mudancas_aprovadas.json'))
        self.assertEqual(mine['versao'], '3.13.0')
        # #49 e #94 não mudam nada que o verificador compara (tela, textos e página pública ficam fora dele): só herdadas.
        # A 3.12.0 não trouxe entrada própria, então nenhuma fica marcada 3.12.0; cada uma mantém a versão que a trouxe.
        self.assertEqual([m['id'] for m in mine['mudancas'] if not m.get('herdada')], [])
        self.assertEqual(mine['mudancas'], [dict(m, herdada=m.get('herdada') or '3.12.0') for m in published['mudancas']])
        self.assertEqual([m['herdada'] for m in mine['mudancas'] if m['tipo'] == 'meta.mensal_projetos_desde'], ['3.11.0'])
        self.assertNotIn('≈', mine['explicacao'])
        self.assertNotIn('~', mine['explicacao'])
        sys.path.insert(0, str(REPO / 'scripts'))
        try:
            import homologar
        finally:
            sys.path.remove(str(REPO / 'scripts'))
        self.assertEqual(len(homologar.load_changes([HERE / 'mudancas_aprovadas.json'], '3.13.0').entries), len(mine['mudancas']))


class PackageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shared = Path(tempfile.mkdtemp())
        cls.repo, cls.sha3120 = make_repo_3120(cls.shared / 'repo')
        cls.sha3130 = add_3130(cls.repo, cls.sha3120)
        cls.name, cls.data, cls.manifest = gerar_pacote.build(cls.repo, cls.sha3130, cls.sha3120)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.shared, True)

    def test_package_is_reproducible_and_starts_from_the_published_3120(self):
        self.assertEqual(arquivos.sha256(gerar_pacote.build(self.repo, self.sha3130, self.sha3120)[1]), arquivos.sha256(self.data))
        self.assertEqual(self.name, f'minhas-metas-3.13.0-{self.sha3130[:7]}.zip')
        with zipfile.ZipFile(io.BytesIO(self.data)) as package:
            names = set(package.namelist())
            payload = {n[len('payload/'):]: package.read(n) for n in names if n.startswith('payload/')}
        self.assertEqual(names, {'manifest.json'} | {'payload/' + n for n in arquivos.FILES} | {'scripts/' + n for n in arquivos.SCRIPTS})
        self.assertEqual(payload[NEW], (REPO / NEW).read_bytes())
        published = {n: item['sha256'] for n, item in package_3120()[2]['arquivos'].items()}
        self.assertEqual(self.manifest['base_publicada'], published)
        self.assertNotIn(NEW, self.manifest['base_publicada'])
        self.assertEqual((self.manifest['versao_anterior']['versao'], self.manifest['versao_anterior']['arquivos']), ('3.12.0', 45))
        self.assertEqual((len(self.manifest['arquivos']), self.manifest['deixados_na_hospedagem']), (46, {}))
        self.assertEqual(self.manifest['alterados'], changed_since_3120())
        # #49 e #94: tela, textos, página pública e o servidor só para entregar o rei.webp; nenhum cálculo (calculations.py,
        # presentation.js, insights.js) nem regra do chat (chat_rules.py) muda.
        self.assertEqual(self.manifest['alterados'], sorted(CHANGED + [NEW]))

    def test_the_published_packages_built_here_are_the_published_ones(self):
        for (name, data, _), record in ((package_3100(), PUBLISHED_3100), (package_3101(), PUBLISHED_3101),
                                        (package_3110(), PUBLISHED_3110), (package_3120(), PUBLISHED_3120)):
            self.assertEqual((name, arquivos.sha256(data)), (record['uploaded_name'], record['package_sha256']))

    def test_generator_refusals(self):
        repo, sha = make_repo_3120(self.shared / 'sem-registro')
        repo2, sha2 = make_repo_3120(self.shared / 'outro-registro')
        repo3, sha3 = make_repo_3120(self.shared / 'sem-rei')
        # Um commit dado como 3.12.0 que já tem o rei.webp não é o da 3.12.0 publicada.
        repo4 = self.shared / 'rei-na-3120'
        repo4.mkdir()
        _, sha4 = make_repo_3120(repo4)
        (repo4 / NEW).write_bytes((REPO / NEW).read_bytes())
        sha4 = commit_all(repo4, '3.12.0 com rei.webp')
        cases = [((repo, add_3130(repo, sha, record=None), sha), 'não tem deploy/versao-3.12.0/publicacao.json'),
                 ((repo2, add_3130(repo2, sha2, record={'version': '3.12.0', 'commit': '0' * 40}), sha2), 'registra o commit 000000000000'),
                 ((repo3, add_3130(repo3, sha3, change=lambda folder: (folder / NEW).unlink()), sha3), 'não tem static/rei.webp'),
                 ((repo4, add_3130(repo4, sha4), sha4), 'já tem static/rei.webp'),
                 ((self.repo, self.sha3130, self.sha3130), 'são o mesmo commit')]
        for args, message in cases:
            with self.subTest(message=message), self.assertRaises(SystemExit) as stopped:
                gerar_pacote.build(*args)
            self.assertIn(message, str(stopped.exception))
        with patch.object(gerar_pacote, 'NEW_FILES', ()), self.assertRaises(SystemExit) as stopped:
            gerar_pacote.build(self.repo, self.sha3130, self.sha3120)
        self.assertIn('não é a da 3.12.0 mais nada e menos nada', str(stopped.exception))
        with self.assertRaises(SystemExit), patch('sys.stderr'):
            gerar_pacote.main(['--commit', 'HEAD'])  # --commit-3120 é obrigatório


class InstallTest(unittest.TestCase):
    """3.12.0 publicada → 3.13.0 → reversão → 3.12.0 → 3.13.0 de novo, na hospedagem fictícia copiada para cada teste."""

    @classmethod
    def setUpClass(cls):
        d3100.InstallTest.setUpClass.__func__(cls)  # hospedagem 3.9.0 publicada com acesso fictício (pasta cls.shared)
        cls.archive_name, cls.archive_bytes, cls.manifest = _build_3130(cls.shared / 'repo-3130')
        module = acesso_console.carregar('criar_usuario_dono.py', REPO / 'deploy' / 'versao-3.10.0')
        code, output = acesso_console.rodar(module, cls.golden, acesso_console.respostas(apelido=APELIDO))
        assert code == 0, output
        lines = []
        for (name, data, _), installer in ((package_3100(), i3100), (package_3101(), i3101), (package_3110(), i3110),
                                           (package_3120(), i3120)):
            (cls.shared / name).write_bytes(data)
            receipt = installer.install(cls.shared / name, cls.golden, cls.shared / 'home' / 'Behoms' / 'backups', out=lines.append)
            assert receipt['status'] == 'instalado_aguardando_reload', lines
        shutil.rmtree(cls.golden / '__pycache__', ignore_errors=True)
        cls.code_3120 = code_tree(cls.golden)
        cls.extracted = cls.shared / 'home' / 'Behoms' / 'deploy-3.13.0'
        with zipfile.ZipFile(io.BytesIO(cls.archive_bytes)) as package:
            package.extractall(cls.extracted)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.shared, True)

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = self.tmp / 'home' / 'Behoms' / 'metas'
        shutil.copytree(self.golden, self.root, symlinks=True)
        self.backups = self.tmp / 'home' / 'Behoms' / 'backups'
        self.database, self.access = self.root / 'data' / 'metas.sqlite3', self.root / 'data' / 'access.sqlite3'
        self.archive = self.tmp / self.archive_name
        self.archive.write_bytes(self.archive_bytes)
        self.lines = []

    def cli(self, script, *args):
        return subprocess.run([sys.executable, '-I', str(self.extracted / 'scripts' / script), *map(str, args)],
                              capture_output=True, text=True, timeout=900)

    def test_hosting_is_the_published_3120(self):
        for name, item in package_3120()[2]['arquivos'].items():
            self.assertEqual(arquivos.sha256((self.root / name).read_bytes()), item['sha256'], name)
        self.assertFalse((self.root / NEW).exists())
        self.assertEqual(d3100.probe(self.root)['entrar'], 200)

    def test_rehearsal_3120_to_3130_and_back_and_again(self):
        totals = versao_350.open_with(self.root, self.root / 'data', d370.CONFIG)
        money, schema = arquivos.financial_summary(self.database), arquivos.schema_summary(self.database)
        access = acesso_console.esquema(self.access), acesso_console.conteudo(self.access, 'users'), acesso_console.conteudo(self.access, 'session_users')
        auth_sha = acesso_console.sha256_arquivo(self.root / 'data' / 'owner-auth.json')
        data_backups = instalar.data_backups(self.root / 'data')
        before = visitor(self.root)
        self.assertEqual(before['/'][0], 200)
        self.assertNotEqual(before['/rei.webp'][0], 200)  # a 3.12.0 não tem o retrato
        done = self.cli('instalar.py', self.archive, '--raiz', self.root, '--backups', self.backups)
        self.assertEqual(done.returncode, 0, done.stderr + done.stdout)
        receipt = json.loads(done.stdout.splitlines()[0])
        self.assertEqual((receipt['status'], receipt['financeiro_igual'], receipt['esquema_igual'], receipt['migracao']),
                         ('instalado_aguardando_reload', True, True, None))
        self.assertEqual((receipt['arquivos_atualizados'], receipt['arquivos_novos'], receipt['arquivos_alterados']),
                         (46, [NEW], changed_since_3120()))
        self.assertEqual(receipt['deixados_na_hospedagem'], [])
        self.assertIn('e-mail e senha fictícios entraram', receipt['ensaio_entrada'])
        self.assertNotIn(EMAIL, done.stdout + done.stderr)
        self.assertNotIn(SENHA, done.stdout + done.stderr)
        backup_dir = Path(receipt['backup'])
        self.assertTrue((backup_dir / 'access.sqlite3').is_file())
        self.assertEqual((self.root / NEW).read_bytes(), (REPO / NEW).read_bytes())
        # Nada muda em nenhum banco nem em owner-auth.json; nenhum backup novo da abertura.
        self.assertEqual((arquivos.financial_summary(self.database), arquivos.schema_summary(self.database)), (money, schema))
        self.assertEqual((acesso_console.esquema(self.access), acesso_console.conteudo(self.access, 'users'),
                          acesso_console.conteudo(self.access, 'session_users')), access)
        self.assertEqual(acesso_console.sha256_arquivo(self.root / 'data' / 'owner-auth.json'), auth_sha)
        self.assertEqual(instalar.data_backups(self.root / 'data'), data_backups)
        shutil.rmtree(self.root / '__pycache__', ignore_errors=True)
        self.assertIsNone(instalar.run_startup(sys.executable, self.root))
        self.assertEqual(d3100.probe(self.root)['entrar'], 200)
        self.assertEqual(versao_350.open_with(self.root, self.root / 'data', d370.CONFIG), totals)
        # O visitante recebe a página nova e o retrato; o leão grande do painel continua fechado para ele.
        seen = visitor(self.root)
        self.assertEqual(seen['/'][0], 200)
        self.assertEqual(seen['/rei.webp'], [200, 'image/webp', len((REPO / NEW).read_bytes())])
        self.assertNotEqual(seen['/lion-real.png'][0], 200)
        # Reversão: só o código, para o da 3.12.0 byte a byte; o rei.webp sai; os bancos não mudam.
        hashes = arquivos.sha256(self.database.read_bytes()), arquivos.sha256(self.access.read_bytes())
        done = subprocess.run([sys.executable, '-I', str(backup_dir / 'scripts' / 'reverter.py'), str(backup_dir)],
                              capture_output=True, text=True, timeout=600)
        self.assertEqual(done.returncode, 0, done.stderr)
        result = json.loads(done.stdout.splitlines()[0])
        self.assertEqual((result['status'], result['esquema_igual_ao_de_antes'], result['removidos'], result['restaurados']),
                         ('codigo_anterior_restaurado', True, [NEW], 45))
        self.assertNotIn('continua na pasta', done.stdout)
        self.assertFalse((self.root / NEW).exists())
        self.assertEqual((arquivos.sha256(self.database.read_bytes()), arquivos.sha256(self.access.read_bytes())), hashes)
        self.assertEqual(code_tree(self.root), self.code_3120)
        self.assertEqual(d3100.probe(self.root)['entrar'], 200)
        self.assertEqual(visitor(self.root), before)
        # Reinstalação.
        receipt = instalar.install(self.archive, self.root, self.backups, out=self.lines.append)
        self.assertEqual((receipt['status'], receipt['arquivos_novos']), ('instalado_aguardando_reload', [NEW]))
        self.assertTrue((self.root / NEW).is_file())

    def test_install_refuses_when_rei_webp_is_already_there(self):
        # Um rei.webp na hospedagem antes da instalação não é do pacote 3.12.0 publicado: o instalador para sem mudar nada.
        (self.root / NEW).write_bytes(b'nao e o retrato')
        code = code_tree(self.root)
        with self.assertRaises(instalar.InstallError) as stopped:
            instalar.install(self.archive, self.root, self.backups, out=self.lines.append)
        self.assertIn(NEW, str(stopped.exception))
        self.assertEqual(code_tree(self.root), code)
        self.assertEqual(list(self.backups.glob('antes-3.13.0-*')) if self.backups.is_dir() else [], [])

    def test_install_refuses_when_the_access_is_not_the_3120_one(self):
        with closing(sqlite3.connect(self.access)) as db, db:
            db.execute("UPDATE users SET password_hash=? WHERE id=1", ('cd' * 32,))
        code = code_tree(self.root)
        with self.assertRaises(instalar.InstallError) as stopped:
            instalar.install(self.archive, self.root, self.backups, out=self.lines.append)
        self.assertIn('O acesso não está como a 3.12.0 deixou', str(stopped.exception))
        self.assertEqual(code_tree(self.root), code)
        self.assertEqual(list(self.backups.glob('antes-3.13.0-*')) if self.backups.is_dir() else [], [])


def _build_3130(folder):
    repo, sha3120 = make_repo_3120(folder)
    return gerar_pacote.build(repo, add_3130(repo, sha3120), sha3120)


if __name__ == '__main__':
    unittest.main()
