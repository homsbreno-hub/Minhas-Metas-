"""Pacote e scripts de publicação da versão 3.16.0 (deploy/versao-3.16.0, Rei 3): gerar, instalar sobre a 3.15.0 publicada,
conferir que o instalador não grava nada em metas.sqlite3 (nem as chaves da Rei 3, ``rei_payday:``, ``rei_alias:``,
``salary_source:``, ``rei_record:``, ``created_workplace_card:`` e ``rei_place_off:``, que só o uso do app grava), em
access.sqlite3 nem em owner-auth.json, e reverter o código para o exato da 3.15.0, removendo os 4 módulos novos. No molde de
test_deploy_3150.py: sem migração e sem script de console.

A hospedagem fictícia é a de test_deploy_3100.py (3.5.0 e os instaladores da 3.6.0 à 3.9.0, com os pacotes publicados), mais
o usuário 1 criado pelo criar_usuario_dono.py da 3.10.0 e os pacotes publicados da 3.10.0 à 3.15.0 (gerados aqui dos commits
registrados em ``deploy/versao-x/publicacao.json``, com o mesmo sha256), cada um instalado pelo instalador dele. Só dados
fictícios, nada de rede e nenhum acesso à hospedagem real. Os commits: ``METAS_COMMIT_3100`` ... ``METAS_COMMIT_3150`` ou os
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
import test_deploy_3150 as d3150
import versao_350

REPO = Path(__file__).resolve().parents[1]
HERE = REPO / 'deploy' / 'versao-3.16.0'
arquivos, gerar_pacote, instalar, reverter = d370._load(HERE)
i3100, i3101, i3110, i3120 = d3100.instalar, d3101.instalar, d3110.instalar, d3120.instalar
i3130, i3131, i3140 = d3130.instalar, d3131.instalar, d3140.instalar
a3150, g3150, i3150 = d3150.arquivos, d3150.gerar_pacote, d3150.instalar

PUBLISHED_3100, PUBLISHED_3101, PUBLISHED_3110 = d3120.PUBLISHED_3100, d3120.PUBLISHED_3101, d3120.PUBLISHED_3110
PUBLISHED_3120, PUBLISHED_3130, PUBLISHED_3131 = d3130.PUBLISHED_3120, d3131.PUBLISHED_3130, d3140.PUBLISHED_3131
PUBLISHED_3140 = d3150.PUBLISHED_3140
package_3100, package_3101, package_3110, package_3120 = d3120.package_3100, d3120.package_3101, d3120.package_3110, d3130.package_3120
package_3130, package_3131, package_3140 = d3131.package_3130, d3140.package_3131, d3150.package_3140
RECORD_3150 = 'deploy/versao-3.15.0/publicacao.json'
PUBLISHED_3150 = json.loads((REPO / RECORD_3150).read_text())
COMMIT_3150 = os.environ.get('METAS_COMMIT_3150') or PUBLISHED_3150['commit']
git, commit_all, code_tree = d370.git, d370.commit_all, d370.code_tree
show = d3130.show
visitor = d3150.visitor
EMAIL, SENHA = acesso_ficticio.EMAIL, acesso_ficticio.SENHA
# Os 21 arquivos da lista da 3.15.0 que a 3.16.0 muda (git diff dd89b60..HEAD, restrito à lista do pacote) e os 4 novos.
CHANGED = ['chat_rules.py', 'domain.py', 'operations.py', 'rei_events.py', 'rei_initiatives.py', 'rei_messages.py', 'rei_state.py',
           'server.py', 'static/app.js', 'static/assistant.js', 'static/celebration.js', 'static/display-mode.css',
           'static/emotion.js', 'static/experience.js', 'static/index.html', 'static/landing.html', 'static/presentation.js',
           'static/rei-screens.css', 'static/rei-screens.js', 'static/rei-sync.js', 'static/style.css']
NEW = ('rei_cadastro.py', 'rei_names.py', 'rei_habits.py', 'rei_voice.py')
# Chaves novas de meta que só o uso do app grava (D1 e D13 da Rei 3).
REI3_KEYS = ('rei_payday:', 'rei_alias:', 'salary_source:', 'rei_record:', 'created_workplace_card:', 'rei_place_off:')


def package_3150():
    """O pacote 3.15.0 que o gerador da 3.15.0 produz do commit publicado: (nome, bytes, manifesto)."""
    return g3150.build(REPO, COMMIT_3150, PUBLISHED_3150['previous_commit'])


def make_repo_3150(folder):
    """Repositório temporário com um commit da 3.15.0 publicada (código e scripts lidos do commit dela)."""
    for name in list(a3150.FILES) + list(a3150.SCRIPT_SOURCES.values()):
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(show(COMMIT_3150, name))
    git(folder, 'init', '-q')
    return folder, commit_all(folder, '3.15.0')


def add_3160(folder, sha3150, record=True, change=None):
    """Commit da 3.16.0 por cima: código da 3.16.0 (desta árvore enquanto não publicada; do commit publicado depois), scripts
    da 3.16.0 e o registro da 3.15.0."""
    for name in arquivos.FILES:
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(d370.version_bytes('3.16.0', name))
    for source in arquivos.SCRIPT_SOURCES.values():
        (folder / source).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO / source, folder / source)
    if record:
        content = record if isinstance(record, dict) else {'version': '3.15.0', 'commit': sha3150, 'package_sha256': 'f' * 64}
        (folder / RECORD_3150).parent.mkdir(parents=True, exist_ok=True)
        (folder / RECORD_3150).write_text(json.dumps(content))
    if change:
        change(folder)
    return commit_all(folder, '3.16.0 ficticia')


def changed_since_3150():
    """Arquivos da lista da 3.16.0 diferentes do commit da 3.15.0 publicada (os novos, que não existem nela, entram)."""
    present = set(subprocess.run(['git', '-C', str(REPO), 'ls-tree', '-r', '--name-only', COMMIT_3150], check=True,
                                 capture_output=True, text=True).stdout.splitlines())
    return sorted(n for n in arquivos.FILES if n not in present or show(COMMIT_3150, n) != d370.version_bytes('3.16.0', n))


def rei3_marks(database):
    """Chaves novas da Rei 3 em meta (lidas só para conferência)."""
    with closing(sqlite3.connect('file:' + str(database) + '?mode=ro', uri=True)) as db:
        where = ' OR '.join('key LIKE ?' for _ in REI3_KEYS)
        return [row[0] for row in db.execute(f'SELECT key FROM meta WHERE {where} ORDER BY key', [k + '%' for k in REI3_KEYS])]


def meta_rows(database):
    with closing(sqlite3.connect('file:' + str(database) + '?mode=ro', uri=True)) as db:
        return db.execute('SELECT key,value FROM meta ORDER BY key').fetchall()


class ListTest(unittest.TestCase):
    def test_list_is_the_3150_list_plus_the_new_files(self):
        self.assertEqual((arquivos.VERSION, arquivos.PREVIOUS), ('3.16.0', '3.15.0'))
        self.assertEqual((arquivos.NEW_FILES, arquivos.LEFT_BEHIND), (NEW, ()))
        self.assertEqual(arquivos.PYTHON_FILES, a3150.PYTHON_FILES + NEW)
        self.assertEqual(arquivos.STATIC_FILES, a3150.STATIC_FILES)  # nenhum arquivo novo em static/
        self.assertEqual(set(arquivos.FILES), set(a3150.FILES) | set(NEW))
        self.assertEqual((len(arquivos.FILES), len(set(arquivos.FILES))), (61, 61))
        self.assertEqual(set(package_3150()[2]['arquivos']), set(a3150.FILES))  # o pacote publicado não tinha os novos
        self.assertEqual((arquivos.FINANCIAL_TABLES, arquivos.SCHEMA_MARKS), (a3150.FINANCIAL_TABLES, a3150.SCHEMA_MARKS))
        self.assertEqual(arquivos.PREVIOUS_TABLES, d3100.arquivos.PREVIOUS_TABLES)
        self.assertEqual(set(arquivos.SCRIPTS), {'arquivos.py', 'instalar.py', 'reverter.py'})
        self.assertEqual(set(arquivos.REVERT_SCRIPTS), {'arquivos.py', 'instalar.py', 'reverter.py'})
        for name, source in arquivos.SCRIPT_SOURCES.items():
            self.assertTrue((REPO / source).is_file(), source)
            self.assertEqual(Path(source).name, name)
            self.assertTrue(source.startswith('deploy/versao-3.16.0/'), source)

    def test_list_covers_every_module_and_file_the_app_loads(self):
        self.assertEqual({m + '.py' for m in d370.version_modules('3.16.0')}, set(arquivos.PYTHON_FILES))
        existing, served = d370.assert_static_of_version(self, '3.16.0', arquivos.STATIC_FILES)
        self.assertEqual(served, existing)  # nada entregue sem arquivo

    def test_new_files_are_exactly_what_the_server_now_loads(self):
        # Os novos são os módulos da versão que a 3.15.0 publicada não tinha: nenhum a mais, nenhum a menos.
        self.assertEqual(set(arquivos.FILES) - set(a3150.FILES), set(NEW))
        self.assertEqual({m + '.py' for m in d370.version_modules('3.16.0')} - {m + '.py' for m in d370.version_modules('3.15.0')},
                         set(NEW))
        self.assertEqual(d370.version_served('3.16.0'), d370.version_served('3.15.0'))

    def test_code_changes_are_exactly_the_declared_ones(self):
        # A lista registrada no ROTEIRO: 21 alterados e os 4 novos.
        self.assertEqual(changed_since_3150(), sorted(CHANGED + list(NEW)))

    def test_the_3150_publication_record_is_the_real_one(self):
        self.assertEqual((PUBLISHED_3150['version'], PUBLISHED_3150['commit'][:7], PUBLISHED_3150['previous_commit'][:7]),
                         ('3.15.0', 'dd89b60', '81e1277'))
        self.assertEqual(PUBLISHED_3150['package_sha256'], '101521c17a62c0f4f204696c855b6fa11984d639ff7f172a8838662d0626e3fa')
        self.assertEqual(PUBLISHED_3150['uploaded_name'], 'minhas-metas-3.15.0-dd89b60.zip')
        self.assertEqual(PUBLISHED_3150['files_new'], list(a3150.NEW_FILES))

    def test_approved_changes_only_inherit_every_entry_of_the_3150(self):
        mine = json.loads((HERE / 'mudancas_aprovadas.json').read_text())
        published = json.loads(show(COMMIT_3150, 'deploy/versao-3.15.0/mudancas_aprovadas.json'))
        self.assertEqual(mine['versao'], '3.16.0')
        # As chaves novas da Rei 3 em meta não aparecem em nenhuma comparação do verificador (aberturas sem gravar; sondas em
        # cópias descartáveis): nenhum tipo novo, só as 23 herdadas, e as decisões do dono vão na explicação.
        self.assertEqual([m['id'] for m in mine['mudancas'] if not m.get('herdada')], [])
        self.assertEqual(len(mine['mudancas']), 23)
        self.assertEqual(mine['mudancas'], [dict(m, herdada=m.get('herdada') or '3.15.0') for m in published['mudancas']])
        for item in ('rei_payday:base:AAAA-MM-DD:HH', 'rei_alias:base:', 'salary_source:base:', 'rei_record:base:AAAA-MM',
                     'created_workplace_card:base:', 'rei_place_off:base:', 'INSERT OR IGNORE', 'seen_at', 'removed_at', 'D1', 'D13'):
            self.assertIn(item, mine['explicacao'])
        self.assertNotIn('≈', mine['explicacao'])
        self.assertNotIn('~', mine['explicacao'])
        sys.path.insert(0, str(REPO / 'scripts'))
        sys.path.insert(0, str(REPO / 'tests' / 'homologacao'))
        try:
            import homologar
            import versao_publicada
        finally:
            sys.path.remove(str(REPO / 'scripts'))
            sys.path.remove(str(REPO / 'tests' / 'homologacao'))
        self.assertEqual(len(homologar.load_changes([HERE / 'mudancas_aprovadas.json'], '3.16.0').entries), 23)
        self.assertEqual(versao_publicada.next_keeps_published(REPO), [])
        self.assertEqual(versao_publicada.candidate(REPO), HERE)

    def test_roteiro_says_the_installer_writes_nothing(self):
        text = (HERE / 'ROTEIRO.md').read_text()
        for item in REI3_KEYS + ('O instalador não grava nada nos bancos', '--commit-315 dd89b60', '"arquivos": 61',
                                 'publicar à noite', 'removed_at'):
            self.assertIn(item, text)
        for name in CHANGED + list(NEW):
            self.assertIn('`' + name + '`', text, name)
        self.assertNotIn('≈', text)
        self.assertNotIn('~', text)

    def test_installer_next_steps_are_the_checks_of_this_roteiro(self):
        # Os "Próximos passos" do instalador remetem às conferências da seção 4 do ROTEIRO desta versão, não às da 3.15.0.
        source = (HERE / 'instalar.py').read_text()
        steps = source[source.index('Próximos passos:'):source.index('Backup desta instalação')]
        section = (HERE / 'ROTEIRO.md').read_text().split('## 4.', 1)[1].split('\n## 5.', 1)[0]
        for item in ('/entrar', '401', '/rei-sync.js', '/rei-screens.js', '/rei-screens.css', 'sha256', 'números anotados') + REI3_KEYS:
            self.assertIn(item, section, item)
            self.assertIn(item, steps, item)
        for stale in ('rei_initiative:', 'rei_missed_shown:', '/celebration.js', 'canvas-confetti', 'rei_celebrated:'):
            self.assertNotIn(stale, section, stale)
            self.assertNotIn(stale, steps, stale)


class PackageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shared = Path(tempfile.mkdtemp())
        cls.repo, cls.sha3150 = make_repo_3150(cls.shared / 'repo')
        cls.sha3160 = add_3160(cls.repo, cls.sha3150)
        cls.name, cls.data, cls.manifest = gerar_pacote.build(cls.repo, cls.sha3160, cls.sha3150)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.shared, True)

    def test_package_is_reproducible_and_starts_from_the_published_3150(self):
        self.assertEqual(arquivos.sha256(gerar_pacote.build(self.repo, self.sha3160, self.sha3150)[1]), arquivos.sha256(self.data))
        self.assertEqual(self.name, f'minhas-metas-3.16.0-{self.sha3160[:7]}.zip')
        with zipfile.ZipFile(io.BytesIO(self.data)) as package:
            names = set(package.namelist())
        self.assertEqual(names, {'manifest.json'} | {'payload/' + n for n in arquivos.FILES} | {'scripts/' + n for n in arquivos.SCRIPTS})
        published = {n: item['sha256'] for n, item in package_3150()[2]['arquivos'].items()}
        self.assertEqual(self.manifest['base_publicada'], published)
        self.assertEqual((self.manifest['versao_anterior']['versao'], self.manifest['versao_anterior']['arquivos']), ('3.15.0', 57))
        self.assertEqual((len(self.manifest['arquivos']), self.manifest['deixados_na_hospedagem']), (61, {}))
        self.assertEqual(self.manifest['alterados'], sorted(CHANGED + list(NEW)))
        for name in arquivos.FILES:
            self.assertEqual(self.manifest['arquivos'][name]['sha256'], arquivos.sha256(d370.version_bytes('3.16.0', name)), name)

    def test_the_published_packages_built_here_are_the_published_ones(self):
        for (name, data, _), record in ((package_3140(), PUBLISHED_3140), (package_3150(), PUBLISHED_3150)):
            self.assertEqual((name, arquivos.sha256(data)), (record['uploaded_name'], record['package_sha256']))

    def test_generator_refusals(self):
        repo, sha = make_repo_3150(self.shared / 'sem-registro')
        repo2, sha2 = make_repo_3150(self.shared / 'outro-registro')
        repo3, sha3 = make_repo_3150(self.shared / 'sem-novo')
        repo4, _ = make_repo_3150(self.shared / 'com-novo')
        (repo4 / NEW[0]).write_bytes(b'ja estava')
        sha4 = commit_all(repo4, '3.15.0 com rei_cadastro.py')
        cases = [((repo, add_3160(repo, sha, record=None), sha), 'não tem deploy/versao-3.15.0/publicacao.json'),
                 ((repo2, add_3160(repo2, sha2, record={'version': '3.15.0', 'commit': '0' * 40}), sha2), 'registra o commit 000000000000'),
                 ((repo3, add_3160(repo3, sha3, change=lambda folder: (folder / NEW[3]).unlink()), sha3), 'não tem rei_voice.py'),
                 ((repo4, add_3160(repo4, sha4), sha4), 'já tem rei_cadastro.py'),
                 ((self.repo, self.sha3160, self.sha3160), 'são o mesmo commit')]
        for args, message in cases:
            with self.subTest(message=message), self.assertRaises(SystemExit) as stopped:
                gerar_pacote.build(*args)
            self.assertIn(message, str(stopped.exception))
        with patch.object(gerar_pacote, 'NEW_FILES', ()), self.assertRaises(SystemExit) as stopped:
            gerar_pacote.build(self.repo, self.sha3160, self.sha3150)
        self.assertIn('Corrija LEFT_BEHIND ou NEW_FILES', str(stopped.exception))
        with self.assertRaises(SystemExit), patch('sys.stderr'):
            gerar_pacote.main(['--commit', 'HEAD'])  # --commit-315 é obrigatório


class InstallTest(unittest.TestCase):
    """3.15.0 publicada → 3.16.0 → reversão → 3.15.0 → 3.16.0 de novo, na hospedagem fictícia copiada para cada teste."""

    @classmethod
    def setUpClass(cls):
        d3100.InstallTest.setUpClass.__func__(cls)  # hospedagem 3.9.0 publicada com acesso fictício (pasta cls.shared)
        cls.archive_name, cls.archive_bytes, cls.manifest = _build_3160(cls.shared / 'repo-3160')
        module = acesso_console.carregar('criar_usuario_dono.py', REPO / 'deploy' / 'versao-3.10.0')
        code, output = acesso_console.rodar(module, cls.golden, acesso_console.respostas(apelido=acesso_ficticio.APELIDO))
        assert code == 0, output
        lines = []
        for (name, data, _), installer in ((package_3100(), i3100), (package_3101(), i3101), (package_3110(), i3110),
                                           (package_3120(), i3120), (package_3130(), i3130), (package_3131(), i3131),
                                           (package_3140(), i3140), (package_3150(), i3150)):
            (cls.shared / name).write_bytes(data)
            receipt = installer.install(cls.shared / name, cls.golden, cls.shared / 'home' / 'Behoms' / 'backups', out=lines.append)
            assert receipt['status'] == 'instalado_aguardando_reload', lines
        shutil.rmtree(cls.golden / '__pycache__', ignore_errors=True)
        cls.code_3150 = code_tree(cls.golden)
        cls.extracted = cls.shared / 'home' / 'Behoms' / 'deploy-3.16.0'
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

    def test_hosting_is_the_published_3150(self):
        for name, item in package_3150()[2]['arquivos'].items():
            self.assertEqual(arquivos.sha256((self.root / name).read_bytes()), item['sha256'], name)
        for name in NEW:
            self.assertFalse((self.root / name).exists(), name)
        self.assertEqual(d3100.probe(self.root)['entrar'], 200)

    def test_rehearsal_3150_to_3160_and_back_and_again(self):
        totals = versao_350.open_with(self.root, self.root / 'data', d370.CONFIG)
        money, schema = arquivos.financial_summary(self.database), arquivos.schema_summary(self.database)
        meta = meta_rows(self.database)
        access = acesso_console.esquema(self.access), acesso_console.conteudo(self.access, 'users'), acesso_console.conteudo(self.access, 'session_users')
        auth_sha = acesso_console.sha256_arquivo(self.root / 'data' / 'owner-auth.json')
        data_backups = instalar.data_backups(self.root / 'data')
        before = visitor(self.root)
        self.assertEqual((before['/'][0], before['/rei.webp'][0]), (200, 200))
        self.assertEqual(rei3_marks(self.database), [])
        done = self.cli('instalar.py', self.archive, '--raiz', self.root, '--backups', self.backups)
        self.assertEqual(done.returncode, 0, done.stderr + done.stdout)
        receipt = json.loads(done.stdout.splitlines()[0])
        self.assertEqual((receipt['status'], receipt['financeiro_igual'], receipt['esquema_igual'], receipt['migracao']),
                         ('instalado_aguardando_reload', True, True, None))
        self.assertEqual((receipt['arquivos_atualizados'], receipt['arquivos_novos'], receipt['arquivos_alterados']),
                         (61, list(NEW), sorted(CHANGED + list(NEW))))
        self.assertEqual(receipt['deixados_na_hospedagem'], [])
        self.assertIn('e-mail e senha fictícios entraram', receipt['ensaio_entrada'])
        steps = done.stdout[done.stdout.index('Próximos passos:'):]
        self.assertIn('rei_place_off:', steps)
        self.assertNotIn('rei_missed_shown:', steps)
        self.assertNotIn(EMAIL, done.stdout + done.stderr)
        self.assertNotIn(SENHA, done.stdout + done.stderr)
        backup_dir = Path(receipt['backup'])
        self.assertTrue((backup_dir / 'access.sqlite3').is_file())
        for name in CHANGED + list(NEW):
            self.assertEqual((self.root / name).read_bytes(), d370.version_bytes('3.16.0', name), name)
        # O instalador e a abertura não gravam nada: nem as chaves da Rei 3 (só o uso do app grava), nem outra chave em meta.
        self.assertEqual((arquivos.financial_summary(self.database), arquivos.schema_summary(self.database)), (money, schema))
        self.assertEqual(meta_rows(self.database), meta)
        self.assertEqual(rei3_marks(self.database), [])
        self.assertEqual((acesso_console.esquema(self.access), acesso_console.conteudo(self.access, 'users'),
                          acesso_console.conteudo(self.access, 'session_users')), access)
        self.assertEqual(acesso_console.sha256_arquivo(self.root / 'data' / 'owner-auth.json'), auth_sha)
        self.assertEqual(instalar.data_backups(self.root / 'data'), data_backups)
        shutil.rmtree(self.root / '__pycache__', ignore_errors=True)
        self.assertIsNone(instalar.run_startup(sys.executable, self.root))
        self.assertEqual(d3100.probe(self.root)['entrar'], 200)
        self.assertEqual(versao_350.open_with(self.root, self.root / 'data', d370.CONFIG), totals)
        self.assertEqual(meta_rows(self.database), meta)
        # O visitante recebe a página pública e o retrato como antes; os arquivos do painel continuam não sendo para ele.
        seen = visitor(self.root)
        self.assertEqual((seen['/'][0], seen['/rei.webp'][:2]), (200, [200, 'image/webp']))
        for path in ('/lion-real.png', '/celebration.js', '/rei-sync.js', '/rei-screens.js', '/rei-screens.css'):
            self.assertNotEqual(seen[path][0], 200, path)
        # Reversão: só o código, para o da 3.15.0 byte a byte; os 4 novos saem; os bancos não mudam.
        hashes = arquivos.sha256(self.database.read_bytes()), arquivos.sha256(self.access.read_bytes())
        done = subprocess.run([sys.executable, '-I', str(backup_dir / 'scripts' / 'reverter.py'), str(backup_dir)],
                              capture_output=True, text=True, timeout=600)
        self.assertEqual(done.returncode, 0, done.stderr)
        result = json.loads(done.stdout.splitlines()[0])
        self.assertEqual((result['status'], result['esquema_igual_ao_de_antes'], sorted(result['removidos']), result['restaurados']),
                         ('codigo_anterior_restaurado', True, sorted(NEW), 57))
        self.assertNotIn('continua na pasta', done.stdout)
        self.assertEqual((arquivos.sha256(self.database.read_bytes()), arquivos.sha256(self.access.read_bytes())), hashes)
        self.assertEqual(code_tree(self.root), self.code_3150)
        self.assertTrue((self.root / 'static' / 'vendor').is_dir())  # pasta da 3.14.0, não da 3.16.0: fica
        self.assertEqual(d3100.probe(self.root)['entrar'], 200)
        self.assertEqual(visitor(self.root), before)
        # Reinstalação.
        receipt = instalar.install(self.archive, self.root, self.backups, out=self.lines.append)
        self.assertEqual((receipt['status'], receipt['arquivos_novos']), ('instalado_aguardando_reload', list(NEW)))
        for name in NEW:
            self.assertTrue((self.root / name).is_file(), name)

    def test_revert_keeps_the_rei3_keys_written_by_the_app(self):
        # Depois da instalação, o uso do app grava as chaves da Rei 3 (aqui, à mão, com a forma da 3.16.0, docs/rei3/contratos.md
        # 5.1); a reversão não as apaga e a 3.15.0 abre a base com os mesmos totais.
        receipt = instalar.install(self.archive, self.root, self.backups, out=self.lines.append)
        self.assertEqual(receipt['status'], 'instalado_aguardando_reload')
        totals = versao_350.open_with(self.root, self.root / 'data', d370.CONFIG)
        at = '2027-01-05T20:00:00-03:00'
        marks = [('rei_payday:base:2027-01-05:19', {'message_id': 1, 'entry_ids': [1], 'at': at, 'seen_at': None, 'user': None}),
                 ('rei_alias:base:cafe', {'alias': 'Cafe', 'target': 'Café Exemplo', 'target_key': 'cafe exemplo', 'workplace_id': 1,
                                          'proposal_id': 'p-1', 'created_at': at, 'user': None, 'removed_at': None, 'history': []}),
                 ('salary_source:base:empresa exemplo', {'name': 'Empresa Exemplo', 'amount_cents': 300000, 'pay_day': 5,
                                                          'proposal_id': 'p-2', 'created_at': at, 'user': None, 'removed_at': None,
                                                          'history': []}),
                 ('rei_record:base:2027-01', {'request_key': 'r-1', 'text': 'Recorde do mês.', 'entry_id': 1, 'at': at, 'user': None}),
                 ('created_workplace_card:base:p-3', {'workplace_id': 1, 'category': 'freelance', 'at': at, 'user': None}),
                 ('rei_place_off:base:cafe exemplo', {'place': 'Café Exemplo', 'message_id': 2, 'created_at': at, 'user': None,
                                                      'removed_at': None, 'history': []})]
        with closing(sqlite3.connect(self.database)) as db, db:
            db.executemany('INSERT OR IGNORE INTO meta(key,value) VALUES(?,?)', [(k, json.dumps(v, ensure_ascii=False)) for k, v in marks])
        done = subprocess.run([sys.executable, '-I', str(Path(receipt['backup']) / 'scripts' / 'reverter.py'), receipt['backup']],
                              capture_output=True, text=True, timeout=600)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(rei3_marks(self.database), sorted(key for key, _ in marks))
        self.assertEqual(code_tree(self.root), self.code_3150)
        shutil.rmtree(self.root / '__pycache__', ignore_errors=True)
        self.assertIsNone(instalar.run_startup(sys.executable, self.root))
        self.assertEqual(d3100.probe(self.root)['entrar'], 200)
        self.assertEqual(versao_350.open_with(self.root, self.root / 'data', d370.CONFIG), totals)

    def test_install_refuses_when_a_new_file_is_already_there(self):
        # Um arquivo novo na hospedagem antes da instalação não é do pacote 3.15.0 publicado: o instalador para sem mudar nada.
        (self.root / NEW[0]).write_bytes(b'# nao e o da 3.16.0\n')
        code = code_tree(self.root)
        with self.assertRaises(instalar.InstallError) as stopped:
            instalar.install(self.archive, self.root, self.backups, out=self.lines.append)
        self.assertIn(NEW[0], str(stopped.exception))
        self.assertEqual(code_tree(self.root), code)
        self.assertEqual(list(self.backups.glob('antes-3.16.0-*')) if self.backups.is_dir() else [], [])

    def test_install_refuses_when_the_access_is_not_the_3150_one(self):
        with closing(sqlite3.connect(self.access)) as db, db:
            db.execute("UPDATE users SET password_hash=? WHERE id=1", ('cd' * 32,))
        code = code_tree(self.root)
        with self.assertRaises(instalar.InstallError) as stopped:
            instalar.install(self.archive, self.root, self.backups, out=self.lines.append)
        self.assertIn('O acesso não está como a 3.15.0 deixou', str(stopped.exception))
        self.assertEqual(code_tree(self.root), code)
        self.assertEqual(list(self.backups.glob('antes-3.16.0-*')) if self.backups.is_dir() else [], [])


def _build_3160(folder):
    repo, sha3150 = make_repo_3150(folder)
    return gerar_pacote.build(repo, add_3160(repo, sha3150), sha3150)


if __name__ == '__main__':
    unittest.main()
