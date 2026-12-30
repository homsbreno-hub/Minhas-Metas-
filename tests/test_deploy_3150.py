"""Pacote e scripts de publicação da versão 3.15.0 (deploy/versao-3.15.0, Rei 2): gerar, instalar sobre a 3.14.0 publicada,
conferir que o instalador não grava nada em metas.sqlite3 (nem as chaves ``rei_initiative:``, ``rei_missed_shown:`` e
``rei_reminders``, que só o uso do app grava), em access.sqlite3 nem em owner-auth.json, e reverter o código para o exato da
3.14.0, removendo os 7 arquivos novos. No molde de test_deploy_3140.py: sem migração e sem script de console.

A hospedagem fictícia é a de test_deploy_3100.py (3.5.0 e os instaladores da 3.6.0 à 3.9.0, com os pacotes publicados), mais
o usuário 1 criado pelo criar_usuario_dono.py da 3.10.0 e os pacotes publicados da 3.10.0 à 3.14.0 (gerados aqui dos commits
registrados em ``deploy/versao-x/publicacao.json``, com o mesmo sha256), cada um instalado pelo instalador dele. Só dados
fictícios, nada de rede e nenhum acesso à hospedagem real. Os commits: ``METAS_COMMIT_3100`` ... ``METAS_COMMIT_3140`` ou os
dos registros.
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
import test_deploy_3130 as d3130
import test_deploy_3131 as d3131
import test_deploy_3140 as d3140
import versao_350

REPO = Path(__file__).resolve().parents[1]
HERE = REPO / 'deploy' / 'versao-3.15.0'
arquivos, gerar_pacote, instalar, reverter = d370._load(HERE)
a3100, i3100 = d3100.arquivos, d3100.instalar
a3101, i3101 = d3101.arquivos, d3101.instalar
a3110, i3110 = d3110.arquivos, d3110.instalar
a3120, i3120 = d3120.arquivos, d3120.instalar
a3130, i3130 = d3130.arquivos, d3130.instalar
a3131, i3131 = d3131.arquivos, d3131.instalar
a3140, g3140, i3140 = d3140.arquivos, d3140.gerar_pacote, d3140.instalar

PUBLISHED_3100, PUBLISHED_3101, PUBLISHED_3110 = d3120.PUBLISHED_3100, d3120.PUBLISHED_3101, d3120.PUBLISHED_3110
PUBLISHED_3120, PUBLISHED_3130, PUBLISHED_3131 = d3130.PUBLISHED_3120, d3131.PUBLISHED_3130, d3140.PUBLISHED_3131
package_3100, package_3101, package_3110, package_3120 = d3120.package_3100, d3120.package_3101, d3120.package_3110, d3130.package_3120
package_3130, package_3131 = d3131.package_3130, d3140.package_3131
RECORD_3140 = 'deploy/versao-3.14.0/publicacao.json'
PUBLISHED_3140 = json.loads((REPO / RECORD_3140).read_text())
COMMIT_3140 = os.environ.get('METAS_COMMIT_3140') or PUBLISHED_3140['commit']
git, commit_all, code_tree = d370.git, d370.commit_all, d370.code_tree
show = d3130.show
EMAIL, SENHA = acesso_ficticio.EMAIL, acesso_ficticio.SENHA
# Os 14 arquivos da lista da 3.14.0 que a 3.15.0 muda (git diff 81e1277..HEAD, restrito à lista do pacote) e os 7 novos.
CHANGED = ['chat_rules.py', 'cloud_app.py', 'domain.py', 'rei_events.py', 'server.py', 'static/app.js', 'static/assistant.js',
           'static/central.js', 'static/earnings.js', 'static/emotion.js', 'static/experience.css', 'static/general.js',
           'static/index.html', 'static/monthly.js']
NEW = ('rei_state.py', 'rei_messages.py', 'rei_initiatives.py', 'rei_language.py', 'static/rei-sync.js',
       'static/rei-screens.js', 'static/rei-screens.css')
NEW_MODULES = {'rei_state.py', 'rei_messages.py', 'rei_initiatives.py', 'rei_language.py'}
# Chaves novas de meta que só o uso do app grava (D2 e D3 da Rei 2).
REI2_KEYS = ('rei_initiative:', 'rei_missed_shown:', 'rei_reminders')

# O visitante sem sessão pede a página pública, o retrato do Rei e os arquivos novos do painel (que ele não recebe).
VISITOR = d3140.VISITOR.replace(
    '''for path in ("/", "/rei.webp", "/lion-real.png", "/celebration.js", "/vendor/canvas-confetti-1.9.4.js",
             "/vendor/canvas-confetti-LICENSE.txt"):''',
    '''for path in ("/", "/rei.webp", "/lion-real.png", "/celebration.js", "/rei-sync.js", "/rei-screens.js",
             "/rei-screens.css"):''')
assert VISITOR != d3140.VISITOR


def visitor(root):
    shutil.rmtree(root / '__pycache__', ignore_errors=True)
    done = subprocess.run([sys.executable, '-I', '-B', '-c', VISITOR, str(root)], cwd=str(root), capture_output=True, text=True,
                          timeout=300)
    if done.returncode:
        raise AssertionError(done.stderr.strip()[-1500:])
    return json.loads(done.stdout.strip().splitlines()[-1])


def package_3140():
    """O pacote 3.14.0 que o gerador da 3.14.0 produz do commit publicado: (nome, bytes, manifesto)."""
    return g3140.build(REPO, COMMIT_3140, PUBLISHED_3140['previous_commit'])


def make_repo_3140(folder):
    """Repositório temporário com um commit da 3.14.0 publicada (código e scripts lidos do commit dela)."""
    for name in list(a3140.FILES) + list(a3140.SCRIPT_SOURCES.values()):
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(show(COMMIT_3140, name))
    git(folder, 'init', '-q')
    return folder, commit_all(folder, '3.14.0')


def add_3150(folder, sha3140, record=True, change=None):
    """Commit da 3.15.0 por cima: código da 3.15.0 (desta árvore enquanto não publicada; do commit publicado depois), scripts
    da 3.15.0 e o registro da 3.14.0."""
    for name in arquivos.FILES:
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(d370.version_bytes('3.15.0', name))
    for source in arquivos.SCRIPT_SOURCES.values():
        (folder / source).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO / source, folder / source)
    if record:
        content = record if isinstance(record, dict) else {'version': '3.14.0', 'commit': sha3140, 'package_sha256': 'f' * 64}
        (folder / RECORD_3140).parent.mkdir(parents=True, exist_ok=True)
        (folder / RECORD_3140).write_text(json.dumps(content))
    if change:
        change(folder)
    return commit_all(folder, '3.15.0 ficticia')


def changed_since_3140():
    """Arquivos da lista da 3.15.0 diferentes do commit da 3.14.0 publicada (os novos, que não existem nela, entram)."""
    present = set(subprocess.run(['git', '-C', str(REPO), 'ls-tree', '-r', '--name-only', COMMIT_3140], check=True,
                                 capture_output=True, text=True).stdout.splitlines())
    return sorted(n for n in arquivos.FILES if n not in present or show(COMMIT_3140, n) != d370.version_bytes('3.15.0', n))


def rei2_marks(database):
    """Chaves novas da Rei 2 em meta (lidas só para conferência)."""
    with closing(sqlite3.connect('file:' + str(database) + '?mode=ro', uri=True)) as db:
        return [row[0] for row in db.execute("SELECT key FROM meta WHERE key LIKE 'rei_initiative:%' OR key LIKE 'rei_missed_shown:%' "
                                             "OR key='rei_reminders' ORDER BY key")]


def meta_rows(database):
    with closing(sqlite3.connect('file:' + str(database) + '?mode=ro', uri=True)) as db:
        return db.execute('SELECT key,value FROM meta ORDER BY key').fetchall()


class ListTest(unittest.TestCase):
    def test_list_is_the_3140_list_plus_the_new_files(self):
        self.assertEqual((arquivos.VERSION, arquivos.PREVIOUS), ('3.15.0', '3.14.0'))
        self.assertEqual((arquivos.NEW_FILES, arquivos.LEFT_BEHIND), (NEW, ()))
        self.assertEqual(arquivos.PYTHON_FILES, a3140.PYTHON_FILES + ('rei_state.py', 'rei_messages.py', 'rei_initiatives.py',
                                                                      'rei_language.py'))
        self.assertEqual(set(arquivos.STATIC_FILES) - set(a3140.STATIC_FILES), set(NEW) - NEW_MODULES)
        self.assertLessEqual(set(a3140.STATIC_FILES), set(arquivos.STATIC_FILES))
        self.assertEqual(set(arquivos.FILES), set(a3140.FILES) | set(NEW))
        self.assertEqual((len(arquivos.FILES), len(set(arquivos.FILES))), (57, 57))
        self.assertEqual(set(package_3140()[2]['arquivos']), set(a3140.FILES))  # o pacote publicado não tinha os novos
        self.assertEqual((arquivos.FINANCIAL_TABLES, arquivos.SCHEMA_MARKS), (a3140.FINANCIAL_TABLES, a3140.SCHEMA_MARKS))
        self.assertEqual(arquivos.PREVIOUS_TABLES, a3100.PREVIOUS_TABLES)
        self.assertEqual(set(arquivos.SCRIPTS), {'arquivos.py', 'instalar.py', 'reverter.py'})
        self.assertEqual(set(arquivos.REVERT_SCRIPTS), {'arquivos.py', 'instalar.py', 'reverter.py'})
        for name, source in arquivos.SCRIPT_SOURCES.items():
            self.assertTrue((REPO / source).is_file(), source)
            self.assertEqual(Path(source).name, name)

    def test_list_covers_every_module_and_file_the_app_loads(self):
        self.assertEqual({m + '.py' for m in d370.version_modules('3.15.0')}, set(arquivos.PYTHON_FILES))
        self.assertLessEqual({m[:-3] for m in NEW_MODULES}, d370.version_modules('3.15.0'))
        existing, served = d370.assert_static_of_version(self, '3.15.0', arquivos.STATIC_FILES)
        self.assertEqual(served, existing)  # nada entregue sem arquivo
        self.assertLessEqual({'rei-sync.js', 'rei-screens.js', 'rei-screens.css'}, existing)

    def test_new_files_are_exactly_what_the_server_now_loads_or_serves(self):
        # Os novos são os arquivos da versão que a 3.14.0 publicada não tinha: nenhum a mais, nenhum a menos.
        self.assertEqual(set(arquivos.FILES) - set(a3140.FILES), set(NEW))
        self.assertEqual({m + '.py' for m in d370.version_modules('3.15.0')} - {m + '.py' for m in d370.version_modules('3.14.0')},
                         NEW_MODULES)
        self.assertEqual({'static/' + n for n in d370.version_served('3.15.0') - d370.version_served('3.14.0')},
                         set(NEW) - NEW_MODULES)

    def test_code_changes_are_exactly_the_declared_ones(self):
        # A lista registrada no ROTEIRO e no CHANGELOG: 14 alterados e os 7 novos.
        self.assertEqual(changed_since_3140(), sorted(CHANGED + list(NEW)))

    def test_the_3140_publication_record_is_the_real_one(self):
        self.assertEqual((PUBLISHED_3140['version'], PUBLISHED_3140['commit'][:7], PUBLISHED_3140['previous_commit'][:7]),
                         ('3.14.0', '81e1277', 'c0d5af5'))
        self.assertEqual(PUBLISHED_3140['package_sha256'], '50095436fc7340621cf2d99fc03e60162ef359ceaa556341ce3d6b3975538418')
        self.assertEqual(PUBLISHED_3140['uploaded_name'], 'minhas-metas-3.14.0-81e1277.zip')
        self.assertEqual(PUBLISHED_3140['files_new'], list(a3140.NEW_FILES))

    def test_approved_changes_only_inherit_every_entry_of_the_3140(self):
        mine = json.loads((HERE / 'mudancas_aprovadas.json').read_text())
        published = json.loads(show(COMMIT_3140, 'deploy/versao-3.14.0/mudancas_aprovadas.json'))
        self.assertEqual(mine['versao'], '3.15.0')
        # As chaves novas da Rei 2 em meta não aparecem em nenhuma comparação do verificador (aberturas sem gravar; sondas em
        # cópias descartáveis): nenhum tipo novo, só herdadas, e as decisões do dono vão na explicação.
        self.assertEqual([m['id'] for m in mine['mudancas'] if not m.get('herdada')], [])
        self.assertEqual(mine['mudancas'], [dict(m, herdada=m.get('herdada') or '3.14.0') for m in published['mudancas']])
        self.assertEqual([m['herdada'] for m in mine['mudancas'] if m['tipo'] == 'meta.mensal_projetos_desde'], ['3.11.0'])
        for item in ('rei_initiative:AAAA-MM-DD', 'rei_missed_shown:AAAA-MM', 'rei_reminders', 'INSERT OR IGNORE', 'seen_at', 'D2', 'D3'):
            self.assertIn(item, mine['explicacao'])
        self.assertNotIn('≈', mine['explicacao'])
        self.assertNotIn('~', mine['explicacao'])
        sys.path.insert(0, str(REPO / 'scripts'))
        try:
            import homologar
        finally:
            sys.path.remove(str(REPO / 'scripts'))
        self.assertEqual(len(homologar.load_changes([HERE / 'mudancas_aprovadas.json'], '3.15.0').entries), len(mine['mudancas']))

    def test_roteiro_says_the_installer_writes_nothing(self):
        text = (HERE / 'ROTEIRO.md').read_text()
        for item in ('rei_initiative:AAAA-MM-DD', 'rei_missed_shown:AAAA-MM', 'rei_reminders', 'O instalador não grava nada nos bancos',
                     '--commit-314 81e1277', '"arquivos": 57', 'publicar à noite'):
            self.assertIn(item, text)
        for name in CHANGED + list(NEW):
            self.assertIn('`' + name + '`', text, name)
        self.assertNotIn('≈', text)
        self.assertNotIn('~', text)

    def test_installer_next_steps_are_the_checks_of_this_roteiro(self):
        # Os "Próximos passos" do instalador remetem às conferências da seção 4 do ROTEIRO desta versão, não às da 3.14.0.
        source = (HERE / 'instalar.py').read_text()
        steps = source[source.index('Próximos passos:'):source.index('Backup desta instalação')]
        section = (HERE / 'ROTEIRO.md').read_text().split('## 4.', 1)[1].split('\n## 5.', 1)[0]
        for item in ('/entrar', '401', '/rei-sync.js', '/rei-screens.js', '/rei-screens.css', 'sha256', 'rei_initiative:',
                     'rei_missed_shown:', 'rei_reminders', 'números anotados'):
            self.assertIn(item, section, item)
            self.assertIn(item, steps, item)
        for stale in ('Meta de freelance', '/celebration.js', 'canvas-confetti', 'rei_celebrated:'):
            self.assertNotIn(stale, section, stale)
            self.assertNotIn(stale, steps, stale)


class PackageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shared = Path(tempfile.mkdtemp())
        cls.repo, cls.sha3140 = make_repo_3140(cls.shared / 'repo')
        cls.sha3150 = add_3150(cls.repo, cls.sha3140)
        cls.name, cls.data, cls.manifest = gerar_pacote.build(cls.repo, cls.sha3150, cls.sha3140)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.shared, True)

    def test_package_is_reproducible_and_starts_from_the_published_3140(self):
        self.assertEqual(arquivos.sha256(gerar_pacote.build(self.repo, self.sha3150, self.sha3140)[1]), arquivos.sha256(self.data))
        self.assertEqual(self.name, f'minhas-metas-3.15.0-{self.sha3150[:7]}.zip')
        with zipfile.ZipFile(io.BytesIO(self.data)) as package:
            names = set(package.namelist())
        self.assertEqual(names, {'manifest.json'} | {'payload/' + n for n in arquivos.FILES} | {'scripts/' + n for n in arquivos.SCRIPTS})
        published = {n: item['sha256'] for n, item in package_3140()[2]['arquivos'].items()}
        self.assertEqual(self.manifest['base_publicada'], published)
        self.assertEqual((self.manifest['versao_anterior']['versao'], self.manifest['versao_anterior']['arquivos']), ('3.14.0', 50))
        self.assertEqual((len(self.manifest['arquivos']), self.manifest['deixados_na_hospedagem']), (57, {}))
        self.assertEqual(self.manifest['alterados'], sorted(CHANGED + list(NEW)))
        for name in arquivos.FILES:
            self.assertEqual(self.manifest['arquivos'][name]['sha256'], arquivos.sha256(d370.version_bytes('3.15.0', name)), name)

    def test_the_published_packages_built_here_are_the_published_ones(self):
        for (name, data, _), record in ((package_3100(), PUBLISHED_3100), (package_3101(), PUBLISHED_3101),
                                        (package_3110(), PUBLISHED_3110), (package_3120(), PUBLISHED_3120),
                                        (package_3130(), PUBLISHED_3130), (package_3131(), PUBLISHED_3131),
                                        (package_3140(), PUBLISHED_3140)):
            self.assertEqual((name, arquivos.sha256(data)), (record['uploaded_name'], record['package_sha256']))

    def test_generator_refusals(self):
        repo, sha = make_repo_3140(self.shared / 'sem-registro')
        repo2, sha2 = make_repo_3140(self.shared / 'outro-registro')
        repo3, sha3 = make_repo_3140(self.shared / 'sem-novo')
        repo4, _ = make_repo_3140(self.shared / 'com-novo')
        (repo4 / NEW[0]).write_bytes(b'ja estava')
        sha4 = commit_all(repo4, '3.14.0 com rei_state.py')
        cases = [((repo, add_3150(repo, sha, record=None), sha), 'não tem deploy/versao-3.14.0/publicacao.json'),
                 ((repo2, add_3150(repo2, sha2, record={'version': '3.14.0', 'commit': '0' * 40}), sha2), 'registra o commit 000000000000'),
                 ((repo3, add_3150(repo3, sha3, change=lambda folder: (folder / NEW[4]).unlink()), sha3),
                  'não tem static/rei-sync.js'),
                 ((repo4, add_3150(repo4, sha4), sha4), 'já tem rei_state.py'),
                 ((self.repo, self.sha3150, self.sha3150), 'são o mesmo commit')]
        for args, message in cases:
            with self.subTest(message=message), self.assertRaises(SystemExit) as stopped:
                gerar_pacote.build(*args)
            self.assertIn(message, str(stopped.exception))
        with patch.object(gerar_pacote, 'NEW_FILES', ()), self.assertRaises(SystemExit) as stopped:
            gerar_pacote.build(self.repo, self.sha3150, self.sha3140)
        self.assertIn('Corrija LEFT_BEHIND ou NEW_FILES', str(stopped.exception))
        with self.assertRaises(SystemExit), patch('sys.stderr'):
            gerar_pacote.main(['--commit', 'HEAD'])  # --commit-314 é obrigatório


class InstallTest(unittest.TestCase):
    """3.14.0 publicada → 3.15.0 → reversão → 3.14.0 → 3.15.0 de novo, na hospedagem fictícia copiada para cada teste."""

    @classmethod
    def setUpClass(cls):
        d3100.InstallTest.setUpClass.__func__(cls)  # hospedagem 3.9.0 publicada com acesso fictício (pasta cls.shared)
        cls.archive_name, cls.archive_bytes, cls.manifest = _build_3150(cls.shared / 'repo-3150')
        module = acesso_console.carregar('criar_usuario_dono.py', REPO / 'deploy' / 'versao-3.10.0')
        code, output = acesso_console.rodar(module, cls.golden, acesso_console.respostas(apelido=acesso_ficticio.APELIDO))
        assert code == 0, output
        lines = []
        for (name, data, _), installer in ((package_3100(), i3100), (package_3101(), i3101), (package_3110(), i3110),
                                           (package_3120(), i3120), (package_3130(), i3130), (package_3131(), i3131),
                                           (package_3140(), i3140)):
            (cls.shared / name).write_bytes(data)
            receipt = installer.install(cls.shared / name, cls.golden, cls.shared / 'home' / 'Behoms' / 'backups', out=lines.append)
            assert receipt['status'] == 'instalado_aguardando_reload', lines
        shutil.rmtree(cls.golden / '__pycache__', ignore_errors=True)
        cls.code_3140 = code_tree(cls.golden)
        cls.extracted = cls.shared / 'home' / 'Behoms' / 'deploy-3.15.0'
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

    def test_hosting_is_the_published_3140(self):
        for name, item in package_3140()[2]['arquivos'].items():
            self.assertEqual(arquivos.sha256((self.root / name).read_bytes()), item['sha256'], name)
        for name in NEW:
            self.assertFalse((self.root / name).exists(), name)
        self.assertEqual(d3100.probe(self.root)['entrar'], 200)

    def test_rehearsal_3140_to_3150_and_back_and_again(self):
        totals = versao_350.open_with(self.root, self.root / 'data', d370.CONFIG)
        money, schema = arquivos.financial_summary(self.database), arquivos.schema_summary(self.database)
        meta = meta_rows(self.database)
        access = acesso_console.esquema(self.access), acesso_console.conteudo(self.access, 'users'), acesso_console.conteudo(self.access, 'session_users')
        auth_sha = acesso_console.sha256_arquivo(self.root / 'data' / 'owner-auth.json')
        data_backups = instalar.data_backups(self.root / 'data')
        before = visitor(self.root)
        self.assertEqual((before['/'][0], before['/rei.webp'][0]), (200, 200))
        self.assertEqual(rei2_marks(self.database), [])
        done = self.cli('instalar.py', self.archive, '--raiz', self.root, '--backups', self.backups)
        self.assertEqual(done.returncode, 0, done.stderr + done.stdout)
        receipt = json.loads(done.stdout.splitlines()[0])
        self.assertEqual((receipt['status'], receipt['financeiro_igual'], receipt['esquema_igual'], receipt['migracao']),
                         ('instalado_aguardando_reload', True, True, None))
        self.assertEqual((receipt['arquivos_atualizados'], receipt['arquivos_novos'], receipt['arquivos_alterados']),
                         (57, list(NEW), sorted(CHANGED + list(NEW))))
        self.assertEqual(receipt['deixados_na_hospedagem'], [])
        self.assertIn('e-mail e senha fictícios entraram', receipt['ensaio_entrada'])
        steps = done.stdout[done.stdout.index('Próximos passos:'):]
        self.assertIn('rei_initiative:', steps)
        self.assertNotIn('/celebration.js', steps)
        self.assertNotIn(EMAIL, done.stdout + done.stderr)
        self.assertNotIn(SENHA, done.stdout + done.stderr)
        backup_dir = Path(receipt['backup'])
        self.assertTrue((backup_dir / 'access.sqlite3').is_file())
        for name in CHANGED + list(NEW):
            self.assertEqual((self.root / name).read_bytes(), d370.version_bytes('3.15.0', name), name)
        # O instalador e a abertura não gravam nada: nem as chaves da Rei 2 (só o uso do app grava), nem outra chave em meta.
        self.assertEqual((arquivos.financial_summary(self.database), arquivos.schema_summary(self.database)), (money, schema))
        self.assertEqual(meta_rows(self.database), meta)
        self.assertEqual(rei2_marks(self.database), [])
        self.assertEqual((acesso_console.esquema(self.access), acesso_console.conteudo(self.access, 'users'),
                          acesso_console.conteudo(self.access, 'session_users')), access)
        self.assertEqual(acesso_console.sha256_arquivo(self.root / 'data' / 'owner-auth.json'), auth_sha)
        self.assertEqual(instalar.data_backups(self.root / 'data'), data_backups)
        shutil.rmtree(self.root / '__pycache__', ignore_errors=True)
        self.assertIsNone(instalar.run_startup(sys.executable, self.root))
        self.assertEqual(d3100.probe(self.root)['entrar'], 200)
        self.assertEqual(versao_350.open_with(self.root, self.root / 'data', d370.CONFIG), totals)
        self.assertEqual(meta_rows(self.database), meta)
        # O visitante recebe a página pública e o retrato como antes; os arquivos novos do painel não são para ele.
        seen = visitor(self.root)
        self.assertEqual((seen['/'][0], seen['/rei.webp'][:2]), (200, [200, 'image/webp']))
        for path in ('/lion-real.png', '/celebration.js', '/rei-sync.js', '/rei-screens.js', '/rei-screens.css'):
            self.assertNotEqual(seen[path][0], 200, path)
        # Reversão: só o código, para o da 3.14.0 byte a byte; os 7 novos saem; os bancos não mudam.
        hashes = arquivos.sha256(self.database.read_bytes()), arquivos.sha256(self.access.read_bytes())
        done = subprocess.run([sys.executable, '-I', str(backup_dir / 'scripts' / 'reverter.py'), str(backup_dir)],
                              capture_output=True, text=True, timeout=600)
        self.assertEqual(done.returncode, 0, done.stderr)
        result = json.loads(done.stdout.splitlines()[0])
        self.assertEqual((result['status'], result['esquema_igual_ao_de_antes'], sorted(result['removidos']), result['restaurados']),
                         ('codigo_anterior_restaurado', True, sorted(NEW), 50))
        self.assertNotIn('continua na pasta', done.stdout)
        self.assertEqual((arquivos.sha256(self.database.read_bytes()), arquivos.sha256(self.access.read_bytes())), hashes)
        self.assertEqual(code_tree(self.root), self.code_3140)
        self.assertTrue((self.root / 'static' / 'vendor').is_dir())  # pasta da 3.14.0, não da 3.15.0: fica
        self.assertTrue((self.root / 'static' / 'demo').is_dir())
        self.assertEqual(d3100.probe(self.root)['entrar'], 200)
        self.assertEqual(visitor(self.root), before)
        # Reinstalação.
        receipt = instalar.install(self.archive, self.root, self.backups, out=self.lines.append)
        self.assertEqual((receipt['status'], receipt['arquivos_novos']), ('instalado_aguardando_reload', list(NEW)))
        for name in NEW:
            self.assertTrue((self.root / name).is_file(), name)

    def test_revert_keeps_the_rei2_keys_written_by_the_app(self):
        # Depois da instalação, o uso do app grava as chaves da Rei 2 (aqui, à mão, com a forma da 3.15.0); a reversão não as
        # apaga e a 3.14.0 abre a base normalmente.
        receipt = instalar.install(self.archive, self.root, self.backups, out=self.lines.append)
        self.assertEqual(receipt['status'], 'instalado_aguardando_reload')
        marks = [('rei_initiative:2026-12-30', json.dumps({'kind': 'opening', 'message_id': 1, 'reminder_kind': None,
                                                           'at': '2026-12-30T08:00:00-03:00', 'seen_at': '2026-12-30T08:01:00-03:00'})),
                 ('rei_missed_shown:2027-01', json.dumps({'target_cents': 800000, 'received_cents': 500000, 'source': 'cycle',
                                                         'shown_at': '2027-02-01T09:00:00-03:00'})),
                 ('rei_reminders', 'off')]
        with closing(sqlite3.connect(self.database)) as db, db:
            db.executemany('INSERT OR IGNORE INTO meta(key,value) VALUES(?,?)', marks)
        done = subprocess.run([sys.executable, '-I', str(Path(receipt['backup']) / 'scripts' / 'reverter.py'), receipt['backup']],
                              capture_output=True, text=True, timeout=600)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(rei2_marks(self.database), sorted(key for key, _ in marks))
        self.assertEqual(code_tree(self.root), self.code_3140)
        shutil.rmtree(self.root / '__pycache__', ignore_errors=True)
        self.assertIsNone(instalar.run_startup(sys.executable, self.root))
        self.assertEqual(d3100.probe(self.root)['entrar'], 200)

    def test_install_refuses_when_a_new_file_is_already_there(self):
        # Um arquivo novo na hospedagem antes da instalação não é do pacote 3.14.0 publicado: o instalador para sem mudar nada.
        (self.root / NEW[0]).write_bytes(b'# nao e o da 3.15.0\n')
        code = code_tree(self.root)
        with self.assertRaises(instalar.InstallError) as stopped:
            instalar.install(self.archive, self.root, self.backups, out=self.lines.append)
        self.assertIn(NEW[0], str(stopped.exception))
        self.assertEqual(code_tree(self.root), code)
        self.assertEqual(list(self.backups.glob('antes-3.15.0-*')) if self.backups.is_dir() else [], [])

    def test_install_refuses_when_the_access_is_not_the_3140_one(self):
        with closing(sqlite3.connect(self.access)) as db, db:
            db.execute("UPDATE users SET password_hash=? WHERE id=1", ('cd' * 32,))
        code = code_tree(self.root)
        with self.assertRaises(instalar.InstallError) as stopped:
            instalar.install(self.archive, self.root, self.backups, out=self.lines.append)
        self.assertIn('O acesso não está como a 3.14.0 deixou', str(stopped.exception))
        self.assertEqual(code_tree(self.root), code)
        self.assertEqual(list(self.backups.glob('antes-3.15.0-*')) if self.backups.is_dir() else [], [])


def _build_3150(folder):
    repo, sha3140 = make_repo_3140(folder)
    return gerar_pacote.build(repo, add_3150(repo, sha3140), sha3140)


if __name__ == '__main__':
    unittest.main()
