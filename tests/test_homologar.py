"""Verificador de homologação (scripts/homologar.py) sobre a base fictícia do dono (tests/homologacao/base_dono.py).

A base é criada pelo código da 3.5.0 (``versao_publicada.BASE_COMMIT``, lido do Git), como na produção: com ele, o turno de
valor fixo aberto pela agenda existe. A "publicada" é o código do ``deploy/versao-x/publicacao.json`` mais recente e a
"candidata" é uma cópia do código desta árvore. Cada defeito proposital (mutação) entra só na candidata:
- num trecho acrescentado à wsgi.py, que mexe na cópia do banco ao subir (como uma migração errada);
- num trecho acrescentado à domain.py, que mexe no banco logo depois de um encerramento de turno ou recusa um turno;
- num trecho acrescentado à cloud_app.py, que abre os dados sem sessão.
O verificador precisa reprovar exatamente a regra quebrada e nunca mostrar valores, nomes ou textos de lançamentos.

Regra da #45: enquanto o PR #47 não estiver nesta árvore, o código daqui oferece turno para trabalho de valor fixo (é o erro
que está na produção), e o verificador reprova a regra_45 mesmo sem nenhuma mudança. Quando o #47 entrar (``_job_pay_mode``
em operations.py), a mesma comparação passa a aprovar tudo. Os testes conferem os dois lados, conforme o código presente.
"""
import hashlib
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
import textwrap
import time
import unittest
from collections import namedtuple
from contextlib import closing, redirect_stdout
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / 'scripts'))
sys.path.insert(0, str(REPO / 'tests' / 'homologacao'))
import base_dono  # noqa: E402
import homologar  # noqa: E402
import versao_publicada  # noqa: E402

HAS_45 = '_job_pay_mode' in (REPO / 'operations.py').read_text()
# Issue #58 ("É o mesmo trabalho?"): sem ela, o encerramento de um turno sem agenda não reaproveita o recebido antes do
# trabalho e conta o mesmo trabalho duas vezes (o erro que está na produção).
HAS_58 = 'SameJobQuestion' in (REPO / 'domain.py').read_text()
# 3.7.0 (#29, PR #53): a migração cria entry_details e client_agreements.
HAS_37 = (REPO / 'earnings.py').is_file() and 'entry_details' in (REPO / 'earnings.py').read_text()
# As classes que rodam o verificador inteiro (cerca de 50 execuções, alguns minutos) rodam no job de homologação do CI, que
# define METAS_HOMOLOGACAO=1. Na suíte geral (workflow "Testes"), só as regras, o workflow e a base rodam.
FULL = os.environ.get('METAS_HOMOLOGACAO') == '1'
full_run = unittest.skipUnless(FULL, 'rode com METAS_HOMOLOGACAO=1 (job de homologação do CI)')
OTHER_RULES = ('abertura', 'acesso', 'totais', 'lancamentos', 'outros_dados', 'agenda', 'turnos_abertos', 'gravacao')
# Nada disso pode aparecer na saída: nomes de clientes, textos de lançamentos e valores da base fictícia.
SECRETS = ('Central Freela', 'A+ Gastronomia', 'Esfiharia', 'RT166', 'Buffet', 'Projeto Exemplo', 'Empresa Exemplo', 'Pessoa fictícia',
           'Rodízio', 'Jantar', 'Evento', 'Salário', 'Importado', 'Nota fictícia', 'Proposta fictícia', 'R$', '250,00', '25000',
           '8.500', '850000', '2.035', '203500', '180,00', '18000', '220,00', '22000', '1.200', '120000', '98000', '132000', '412,00')

LAST_SHIFT = "(SELECT id FROM shifts WHERE status='closed' ORDER BY ended_at DESC LIMIT 1)"
SCHEDULED_IN_GOAL = "(SELECT id FROM ledger WHERE status='scheduled' AND due_on BETWEEN '2026-12-01' AND '2026-12-31' ORDER BY id LIMIT 1)"
FIRST_SCHEDULED = "(SELECT id FROM ledger WHERE status='scheduled' ORDER BY id LIMIT 1)"
# Mudanças aprovadas da próxima versão (as decisões do dono de 25/12 na #58) e da 3.7.0 (#29).
CHANGES_36 = REPO / 'deploy' / 'versao-3.6.0' / 'mudancas_aprovadas.json'
CHANGES_37 = REPO / 'deploy' / 'versao-3.7.0' / 'mudancas_aprovadas.json'
LEDGER_NAMED = ("INSERT INTO ledger(id,source,label,amount_cents,status,received_on,due_on,shift_id,created_at,request_key) "
                "VALUES(?,?,?,?,?,?,?,?,?,?)")


def copy_code(source, target):
    target.mkdir(parents=True)
    for path in Path(source).glob('*.py'):
        shutil.copy2(path, target / path.name)
    shutil.copytree(Path(source) / 'static', target / 'static')
    return target


def already_published(ref):
    """O commit ``ref`` já está no código publicado (é ancestral do commit do publicacao.json mais recente)."""
    found = subprocess.run(['git', '-C', str(REPO), 'merge-base', '--is-ancestor', ref, versao_publicada.published()[1]], capture_output=True)
    return found.returncode == 0


def on_open(sql):
    """Trecho da wsgi.py da candidata que muda a cópia do banco ao subir."""
    return ('\nimport sqlite3 as _teste\n_base = _teste.connect(str(DATA / "metas.sqlite3"))\n'
            f'_base.executescript({sql!r})\n_base.commit()\n_base.close()\n')


def after_close(sql):
    """Trecho da domain.py da candidata: depois de encerrar um turno, mexe no banco (a aplicação errando no encerramento)."""
    return f'''
import json as _hj
_h_apply = Store.apply
def _h_apply_mutado(self, proposal_id, *args, **kwargs):
    with self.connection() as _db:
        _row = _db.execute("SELECT payload FROM proposals WHERE id=?", (proposal_id,)).fetchone()
    _kind = _hj.loads(_row["payload"]).get("kind") if _row else None
    _result = _h_apply(self, proposal_id, *args, **kwargs)
    if _kind == "close":
        with self.connection() as _db:
            _db.executescript({sql!r})
    return _result
Store.apply = _h_apply_mutado
'''


def refuse_start(unless_date):
    """Trecho da domain.py da candidata: recusa o turno pela agenda fora de um dia (o por hora sem turno no dia dele)."""
    return f'''
import json as _hj
_h_apply2 = Store.apply
def _h_apply_recusa(self, proposal_id, *args, **kwargs):
    with self.connection() as _db:
        _row = _db.execute("SELECT payload FROM proposals WHERE id=?", (proposal_id,)).fetchone()
    _payload = _hj.loads(_row["payload"]) if _row else {{}}
    if _payload.get("kind") == "start" and _payload.get("agenda_id") and _payload.get("date") != {unless_date!r}:
        raise ValueError("Recusa fictícia.")
    return _h_apply2(self, proposal_id, *args, **kwargs)
Store.apply = _h_apply_recusa
'''


def after_write(when, code):
    """Trecho da domain.py da candidata: depois de uma confirmação (Store.apply) ou de uma ação do painel (Store.command) que
    satisfaz ``when``, mexe no banco com ``code``, de forma independente de como a versão grava (a decisão do dono errada por um
    centavo, um campo trocado). Variáveis: _p (proposta ou ação), _k (resposta "É o mesmo trabalho?"), _db, _novos (lançamentos
    criados), _antes (valor e situação de cada lançamento antes), _hoje."""
    return f'''
import json as _wj
def _w_estado(self):
    with self.connection() as _db:
        return {{r["id"]: (r["amount_cents"], r["status"]) for r in _db.execute(
            "SELECT l.id,l.amount_cents,COALESCE(v.status_override,l.status) AS status FROM ledger l LEFT JOIN entry_versions v ON v.entry_id=l.id")}}
def _w_mexer(self, _p, _k, _antes):
    _hoje = today()
    with self.connection() as _db:
        _novos = [r[0] for r in _db.execute("SELECT id FROM ledger") if r[0] not in _antes]
        if {when}:
{textwrap.indent(code, '            ')}
_w_apply = Store.apply
def _w_apply_mutado(self, proposal_id, *args, **kwargs):
    with self.connection() as _db:
        _row = _db.execute("SELECT payload FROM proposals WHERE id=?", (proposal_id,)).fetchone()
    _p = _wj.loads(_row["payload"]) if _row else {{}}
    _antes = _w_estado(self)
    _r = _w_apply(self, proposal_id, *args, **kwargs)
    _w_mexer(self, _p, kwargs, _antes)
    return _r
Store.apply = _w_apply_mutado
_w_command = Store.command
def _w_command_mutado(self, a):
    _antes = _w_estado(self)
    _r = _w_command(self, a)
    _w_mexer(self, dict(a, kind="acao:" + str(a.get("action"))), {{}}, _antes)
    return _r
Store.command = _w_command_mutado
'''


def goal_wrapper(before='', after='', cleanup=''):
    """Trecho da domain.py da candidata em volta de Store.manage_monthly_goal (a meta mensal pela tela), sem depender do texto do
    código: ``before`` roda antes da meta, ``cleanup`` depois dela (também em erro) e ``after`` com ``_novos``, os backups novos."""
    indent = lambda code: textwrap.indent(code or 'pass', '    ')
    return f'''
import os as _go, sqlite3 as _gs
_g_original = Store.manage_monthly_goal
def _g_mutada(self, *args, **kwargs):
    _pasta = self.folder / 'backups'
    _antes = set(_pasta.glob('*')) if _pasta.is_dir() else set()
{indent(before)}
    try:
        _resultado = _g_original(self, *args, **kwargs)
    finally:
{textwrap.indent(cleanup or 'pass', '        ')}
    _novos = (set(_pasta.glob('*')) if _pasta.is_dir() else set()) - _antes
{indent(after)}
    return _resultado
Store.manage_monthly_goal = _g_mutada
'''


# Cenário C (reprovação do verificador na hospedagem, 26/12/2026), só com dados fictícios: com o código da publicada, em 26/12,
# encerra o turno fixo aberto da Central Freela (de 24/12) com "Sim" no lançamento da agenda, recebe inteiro o lançamento do turno
# e, pelo cartão do chat, lança um freelance PROGRAMADO de R$ 200 da mesma Central Freela e do mesmo dia (24/12), com "Não" na
# pergunta "É o mesmo trabalho?" (outro trabalho).
SCENARIO_C = r'''
import copy, datetime as _dt, importlib, json, sys
from pathlib import Path
from zoneinfo import ZoneInfo
code, data = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
sys.path.insert(0, str(code))
TZ = ZoneInfo("America/Sao_Paulo")
class Relogio(_dt.datetime):
    agora = None
    @classmethod
    def now(cls, tz=None):
        return cls.agora.astimezone(tz) if tz is not None else cls.agora.replace(tzinfo=None)
def fixar(texto):
    Relogio.agora = _dt.datetime.fromisoformat(texto).replace(tzinfo=TZ)
for nome in ("domain", "operations", "clients", "monthly_goals", "general_goals", "calculations", "chat_rules", "earnings"):
    try:
        modulo = importlib.import_module(nome)
    except ImportError:
        continue
    if getattr(modulo, "datetime", None) is _dt.datetime:
        modulo.datetime = Relogio
from domain import Store, SameJobQuestion
H = "2026-12-26"
fixar(H + "T09:00:00")
store = Store(data, copy.deepcopy(json.loads((data / "config.json").read_text())))
def lancar(escolher, **payload):
    pid = store.proposal(payload)
    try:
        return store.apply(pid)
    except SameJobQuestion as q:
        cands = q.question["candidates"]
        escolha = escolher(cands) if escolher else None
        return store.apply(pid, same_job=bool(escolha), same_job_entry=escolha or cands[0]["entry_id"], same_job_token=q.question["token"])
fixar(H + "T15:00:00")
shift = store.snapshot(H)["active_shift"]
lancar(lambda cs: next((c["entry_id"] for c in cs if c["status"] in ("pending", "scheduled")), cs[0]["entry_id"]),
       kind="close", date=shift["started_at"][:10], end_time="17:00", workplace_id=shift["workplace_id"], payment_date=None)
fixar(H + "T15:30:00")
row = next(r for r in store.snapshot(H)["ledger"] if r.get("shift_id") and r["status"] == "pending")
store.command({"entity": "ledger", "action": "receive", "id": row["id"], "revision": row["revision"], "request_key": "cenario-c-1",
               "date": H, "amount": "%d.%02d" % divmod(row["amount_cents"], 100)})
fixar(H + "T16:00:00")
lancar(None, kind="scheduled", income_category="freelance", source="Central Freela", label="Informado no chat",
       amounts=["200,00"], date="2027-01-05", work_date="2026-12-24")
linhas = [r for r in store.snapshot(H)["ledger"] if r["source"] == "Central Freela" and r.get("work_on") == "2026-12-24"]
print(json.dumps(sorted([r["status"], bool(r.get("shift_id"))] for r in linhas)))
'''


# #91 (3.11.0): a base do dono com uma meta geral até fev/2027, meta de jan/2027 e projetos dos dois lados da virada, gravados
# pela publicada: um a receber de dez (trabalho de dez), um programado de dez remarcado para jan e um programado de jan.
JANUARY = r'''
import copy, json, sys
from pathlib import Path
from unittest.mock import patch
code, data = Path(sys.argv[1]), Path(sys.argv[2])
sys.path.insert(0, str(code))
from domain import Store
config = json.loads((data / "config.json").read_text())
config["goal_deadline"] = "2027-02-28"
config["monthly_goals"]["2027-01"] = 350000
(data / "config.json").write_text(json.dumps(config))
with patch("domain.today", return_value="2026-12-24"):
    store = Store(data, copy.deepcopy(config))
    places = {p["name"]: p["id"] for p in store.snapshot("2026-12-24")["workplaces"]}
    for kind, date, amount, work in (("scheduled", "2027-01-04", "900,00", None), ("pending", "2026-12-30", "300,00", "2026-12-20"),
                                     ("scheduled", "2027-01-20", "650,00", None)):
        store.apply(store.proposal({"kind": kind, "income_category": "project", "source": "Projeto Exemplo", "label": "Projeto fictício",
                                    "workplace_id": places["Projeto Exemplo"], "amounts": [amount], "date": date,
                                    **({"work_date": work} if work else {})}))
print("ok")
'''


def evolve_january(code, data):
    done = subprocess.run([sys.executable, '-I', '-B', '-c', JANUARY, str(code), str(data)], cwd=str(code), capture_output=True,
                          text=True, timeout=600)
    if done.returncode or done.stdout.strip().splitlines()[-1:] != ['ok']:
        raise AssertionError('base de janeiro não foi montada: ' + done.stderr.strip()[-2000:])


def evolve_scenario_c(code, data):
    """Evolui a base com o código ``code`` (a publicada) pelo cenário C. Confere que ficaram dois trabalhos do mesmo cliente e
    dia: o do turno, recebido, e o outro, programado."""
    done = subprocess.run([sys.executable, '-I', '-B', '-c', SCENARIO_C, str(code), str(data)], cwd=str(code), capture_output=True,
                          text=True, timeout=600)
    if done.returncode:
        raise AssertionError('cenário C não foi montado: ' + done.stderr.strip()[-2000:])
    rows = json.loads(done.stdout.strip().splitlines()[-1])
    if rows != [['received', True], ['scheduled', False]]:
        raise AssertionError(f'cenário C com outra forma: {rows}')


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix='teste-homologar-'))
        cls.addClassCleanup(shutil.rmtree, cls.tmp, True)  # também quando a criação da base falha
        cls.base_code = cls.tmp / 'codigo-da-base'
        versao_publicada.extract(versao_publicada.BASE_COMMIT, cls.base_code)
        cls.code = cls.tmp / 'publicada'
        versao_publicada.extract(versao_publicada.published()[1], cls.code)
        cls.current = copy_code(REPO, cls.tmp / 'candidata')
        cls.bases = {}
        # Com a próxima versão (deploy/versao-y sem publicacao.json, com instalar.py), as mudanças dela: o comportamento da publicada
        # ("herdada", conferido pela regra exata) e o que ela traz, que, declarado, tem de acontecer; ``herdadas`` tem só as herdadas.
        # Entre versões (a última publicada já registrada e nenhuma próxima), as mudanças da publicada, todas herdadas: esta árvore é
        # o código dela, conferido pelas mesmas regras exatas (a mesma escolha do ensaio do CI).
        cls.changes, cls.herdadas = versao_publicada.changes_for_tests(cls.tmp / 'mudancas-herdadas.json')

    @classmethod
    def base(cls, turno='fixo'):
        if turno not in cls.bases:
            folder = cls.tmp / ('dados-' + turno)
            if turno == 'janeiro':
                base_dono.criar(cls.base_code, folder, turno='fixo')
                evolve_january(cls.code, folder)
            elif turno == 'C':
                # Cenário C da hospedagem (26/12/2026): a base com o turno fixo, evoluída pela publicada como o dono fez.
                base_dono.criar(cls.base_code, folder, turno='fixo')
                evolve_scenario_c(cls.code, folder)
            else:
                base_dono.criar(cls.base_code, folder, turno=turno)
            cls.bases[turno] = (folder, hashlib.sha256((folder / 'metas.sqlite3').read_bytes()).hexdigest())
        return cls.bases[turno][0]

    def candidate(self, name, wsgi='', domain='', cloud='', replace=(), source=REPO):
        """Cópia desta árvore (ou de ``source``) com trechos acrescentados e trocas de texto (arquivo, trecho, troca)."""
        folder = self.tmp / ('candidata-' + name)
        if not folder.exists():
            copy_code(source, folder)
            for file, text in (('wsgi.py', wsgi), ('domain.py', domain), ('cloud_app.py', cloud)):
                with (folder / file).open('a') as code:
                    code.write(text)
            for file, old, new in replace:
                paths = list(folder.glob('*.py')) if file == '*.py' else [folder / file]
                hits = 0
                for path in paths:
                    source = path.read_text()
                    hits += source.count(old)
                    path.write_text(source.replace(old, new))
                self.assertTrue(hits, f'mutação sem o trecho em {file}')
        return folder

    def run_check(self, candidate, day=base_dono.HOJE, turno='fixo', published=None, hora='12:00', **options):
        work = self.tmp / 'trabalho'
        work.mkdir(exist_ok=True)
        data = self.base(turno)
        output = io.StringIO()
        with redirect_stdout(output):
            options.setdefault('mudancas', [self.changes])
            # A candidata é uma pasta de código: a versão vem do próprio arquivo de mudanças (a conferência da versão tem teste próprio).
            if options['mudancas'] and 'versao' not in options:
                options['versao'] = json.loads(Path(options['mudancas'][0]).read_text())['versao']
            approved, report = homologar.homologar(data, published or self.code, candidate, dia=day, hora=hora, trabalho=work, **options)
        text = output.getvalue()
        self.assertEqual(list(work.iterdir()), [], 'a cópia de trabalho precisa ser apagada')
        self.assertTrue(report['copia_apagada'])
        self.assertEqual(hashlib.sha256((data / 'metas.sqlite3').read_bytes()).hexdigest(), self.bases[turno][1], 'o banco de origem não pode mudar')
        for secret in SECRETS:
            self.assertNotIn(secret, text, 'a saída mostrou um nome, texto ou valor')
        return approved, report, text

    def rule(self, report, name):
        return report['regras'][name]

    def lines(self, report, name):
        return ' | '.join(self.rule(report, name)['linhas'])

    def assert_only(self, report, *failed):
        """As regras em ``failed`` reprovam; as outras aprovam (a regra_45 conforme o código presente)."""
        for name, rule in report['regras'].items():
            expected = name not in failed and (name != 'regra_45' or HAS_45)
            self.assertEqual(rule['aprovada'], expected, f'{name}: {" | ".join(rule["linhas"])}')


@full_run
class NothingChangesTest(Base):
    def test_every_rule_approves_and_rule_45_follows_the_code(self):
        for day in ('2026-12-23', base_dono.HOJE, '2026-12-25'):
            with self.subTest(dia=day):
                approved, report, text = self.run_check(self.current, day)
                self.assert_only(report)
                self.assertEqual(approved, HAS_45)
                self.assertIn('RESULTADO: ' + ('APROVADO' if HAS_45 else 'REPROVADO (1 regra(s): regra_45)'), text)
                self.assertIn('1 turno(s) aberto(s) na cópia', self.rule(report, 'turnos_abertos')['linhas'])
                self.assertIn('1 tentado(s), 0 recusado(s); 0 com lançamento duplicado', self.lines(report, 'turnos_abertos'))
                self.assertIn('encerramento, candidata x publicada (lançamentos, agenda, turno, horas e comissão): 0 diferente(s)',
                              self.lines(report, 'turnos_abertos'))
                self.assertIn('16 lançamentos na cópia', self.rule(report, 'lancamentos')['linhas'])

    def test_hourly_open_shift_and_fixed_shift_without_link(self):
        # Achados 3 e 18 (1ª rodada) e 4 (2ª): turno por hora aberto (RT166), turno fixo sem vínculo com valor diferente do
        # agendado e turno de um trabalho pago antes pela agenda (o recebido é reaproveitado, nada novo).
        for turno in ('hora', 'fixo-sem-vinculo', 'pago-antes-agenda'):
            with self.subTest(turno=turno):
                _, report, _ = self.run_check(self.current, turno=turno)
                self.assert_only(report)
                self.assertIn('1 tentado(s), 0 recusado(s); 0 com lançamento duplicado', self.lines(report, 'turnos_abertos'))

    def test_payment_during_the_hourly_shift(self):
        # 3ª revisão, achado 10 (decisão 1 da #58): pago durante o turno por hora e menor que ele. Com a #58, a diferença entra a
        # receber (mudança declarada) e a publicada, que recusa, fica sem comparação declarada. Sem a #58 (a main), o encerramento é
        # recusado: o verificador reprova.
        approved, report, _ = self.run_check(self.current, turno='hora-pago-parcial')
        if HAS_58:
            self.assert_only(report)
            self.assertEqual(report['mudancas_aprovadas'].get('58-diferenca-a-receber'), 1)
            _, report, _ = self.run_check(self.current, turno='hora-pago-parcial', mudancas=[])
            self.assertFalse(self.rule(report, 'turnos_abertos')['aprovada'])
        else:
            self.assertFalse(approved)
            self.assertIn('1 recusado(s)', self.lines(report, 'turnos_abertos'))

    def test_pr_47_tip_with_the_question_token_is_approved(self):
        # 3ª revisão, achados 1 e 3: a ponta do #47 exige a prova da pergunta (same_job_token) e mostra candidatos. Com as mudanças
        # declaradas da 3.6.0, aprova em todas as bases; sem elas, reprova onde a pergunta aparece.
        try:
            subprocess.run(['git', '-C', str(REPO), 'rev-parse', '--verify', 'origin/fix/turno-valor-fixo^{commit}'], check=True, capture_output=True)
        except subprocess.CalledProcessError:
            self.skipTest('o branch do PR #47 não está neste clone')
        if already_published('origin/fix/turno-valor-fixo'):
            self.skipTest('a ponta do #47 já está no código publicado: comparada com a publicada, não há o que conferir')
        folder = self.tmp / 'candidata-47'
        if not folder.exists():
            versao_publicada.extract('origin/fix/turno-valor-fixo', folder)
        if 'same_job_token' not in (folder / 'domain.py').read_text():
            self.skipTest('a ponta do #47 ainda não tem a prova da pergunta')
        for turno in base_dono.TURNOS:
            with self.subTest(turno=turno):
                approved, report, text = self.run_check(folder, turno=turno, mudancas=[CHANGES_36])
                self.assertTrue(approved, ' | '.join(f'{n}: {" ".join(r["linhas"])}' for n, r in report['regras'].items() if not r['aprovada']))
                self.assertIn('[MUDANÇA APROVADA #58', text)
                self.assertRegex(text, r'58-formulario-pergunta-mesmo-trabalho \(gravacao\).*Ocorreu [1-9]\d* vez')
        _, report, _ = self.run_check(folder, turno='fixo-sem-vinculo', mudancas=[])
        self.assertIn('1 com pergunta "É o mesmo trabalho?" não declarada', self.lines(report, 'turnos_abertos'))

    def test_paid_before_without_agenda_is_reused(self):
        # Achado 4 (2ª rodada): sem agenda, o recebido antes do trabalho é o mesmo trabalho. Sem a #58 (a main de hoje), o
        # encerramento cria outro lançamento: o verificador reprova a contagem dupla. Com a #58, aprova; e a mutação m03 (o
        # encerramento ignora o recebido) reprova.
        if HAS_58:
            _, report, _ = self.run_check(self.current, turno='pago-antes')
            self.assert_only(report)
            # Sem depender do código: depois do encerramento com "Sim" sobre o recebido antes do trabalho, um lançamento novo do mesmo
            # valor (o encerramento que ignora o recebido e conta o trabalho de novo).
            mutated = self.candidate('m03', domain=after_write(
                "_p.get('kind') == 'close' and _k.get('same_job') is True and _antes.get(_k.get('same_job_entry'), (0, ''))[1] == 'received'",
                "_db.execute(\"INSERT INTO ledger(id,source,label,amount_cents,status,received_on,due_on,shift_id,created_at,request_key) \"\n"
                "            \"SELECT lower(hex(randomblob(16))),source,label,amount_cents,'pending',NULL,due_on,NULL,created_at,'mutacao-'||lower(hex(randomblob(8))) \"\n"
                "            \"FROM ledger WHERE id=?\", (_k.get('same_job_entry'),))"))
            approved, report, _ = self.run_check(mutated, turno='pago-antes')
        else:
            approved, report, _ = self.run_check(self.current, turno='pago-antes')
        self.assertFalse(approved)
        self.assertIn('1 com lançamento duplicado ou fora do previsto', self.lines(report, 'turnos_abertos'))

    def test_base_is_created_by_the_350_code_even_when_the_published_one_is_newer(self):
        # Achado 8: a base nasce do commit fixo da 3.5.0 e uma publicada mais nova (aqui, esta árvore) a abre depois.
        self.assertEqual(versao_publicada.BASE_COMMIT, '4caafd940b07ee0b96f754e54bd2f3cc91a7376e')
        # A publicada aqui é esta árvore: as mudanças de tela da próxima versão não se aplicam (sem diferença), só as herdadas.
        _, report, _ = self.run_check(self.current, published=self.current, mudancas=[self.herdadas])
        self.assert_only(report)

    def test_main_without_pr_47_offers_shift_for_fixed_jobs(self):
        if HAS_45:
            self.skipTest('o PR #47 (regra da #45) já está nesta árvore')
        _, report, _ = self.run_check(self.current)
        lines = self.lines(report, 'regra_45')
        # Achado 6: o Buffet, sem lançamento e sem valor cadastrado, entra entre os fixos que aceitam turno.
        self.assertIn('trabalhos de valor fixo (confirmados ou pagos antes): 5, 3 com lançamento programado ou a receber', lines)
        self.assertIn('5 aceitaram turno pela agenda', lines)
        self.assertIn('cada um no dia dele: 2; 0 sem turno', lines)
        self.assertIn('8 erradas (das quais 8 ausentes)', lines)


@full_run
class MonthlyCutTest(Base):
    """#91 (3.11.0), com o código de verdade: a candidata passa nas datas do esboço; o corte pela data de hoje e o corte ausente
    no navegador reprovam."""

    COMMIT_3101 = '721d32ed1893782d6ed9dd1fb8281c542eefa46b'  # 3.10.1 publicada: sem projetos na meta do mês
    COMMIT_3110 = 'ac92db012df6207e94c3d23c354ed6440efa21e3'  # 3.11.0: projetos na meta do mês desde 2027-01 (#91)

    def test_candidate_passes_on_both_sides_of_the_cut(self):
        # O cenário da #91 é a 3.10.1 publicada e a candidata com o corte. Com a 3.11.0 publicada (29/12/2026), o corte é
        # comportamento herdado e não "ocorre" como mudança: fixa a 3.10.1 e as mudanças da 3.11.0 como no commit dela.
        published = self.tmp / 'publicada-3.10.1'
        if not published.is_dir():
            versao_publicada.extract(self.COMMIT_3101, published)
        changes = self.tmp / 'mudancas-3.11.0.json'
        changes.write_bytes(subprocess.run(['git', '-C', str(REPO), 'show', f'{self.COMMIT_3110}:deploy/versao-3.11.0/mudancas_aprovadas.json'],
                                           capture_output=True, check=True).stdout)
        for day, hour in (('2026-12-31', '23:59'), ('2027-01-02', '12:00')):
            with self.subTest(dia=day):
                approved, report, text = self.run_check(self.current, day, turno='janeiro', hora=hour, published=published,
                                                        mudancas=[changes])
                self.assert_only(report)
                self.assertIn('recálculo do Início igual ao servidor: sim', self.lines(report, 'totais'))
        self.assertGreater(report['mudancas_aprovadas'].get('91-projetos-na-meta-do-mes', 0), 0)

    def test_same_hourly_client_on_day_minus_12_passes_with_the_published_as_candidate(self):
        # Achado de 28/12/2026: na base de janeiro, "Projeto Exemplo" (por hora) tem um a receber com trabalho em 20/12, o dia−12
        # de 2027-01-01. A sonda "horas com Sim" respondia "Sim" com "*" e o trabalho de antes entrava na conta dela: reprovava
        # até com a publicada como candidata. Com o "Sim" para a base da própria sonda e o dia pulado, aprova.
        approved, report, _ = self.run_check(self.code, '2027-01-01', turno='janeiro', mudancas=[self.herdadas])
        self.assertTrue(approved, ' || '.join(f'{n}: {self.lines(report, n)}' for n, r in report['regras'].items() if not r['aprovada']))
        self.assert_only(report)

    def test_cut_by_today_and_cut_missing_in_the_browser_fail(self):
        today = self.candidate('m91-hoje', replace=[('calculations.py', "    return str(month or '')[:7] >= PROJETOS_NA_META_DO_MES_DESDE",
                                                     "    import domain\n    return domain.today()[:7] >= PROJETOS_NA_META_DO_MES_DESDE")])
        browser = self.candidate('m91-navegador', replace=[('static/presentation.js', "category==='freelance'||(category==='project'&&projectsInMonthly(month))",
                                                            "category==='freelance'")])
        for name, mutated, piece in (('hoje', today, 'monthly_cycles['), ('navegador', browser, 'recálculo do navegador diferente do servidor')):
            with self.subTest(mutacao=name):
                approved, report, _ = self.run_check(mutated, '2027-01-02', turno='janeiro')
                self.assertFalse(approved)
                self.assertFalse(self.rule(report, 'totais')['aprovada'])
                self.assertIn(piece, self.lines(report, 'totais'))


class HoursBaseProbeDayTest(unittest.TestCase):
    """Sonda "horas com Sim" (achado de 28/12/2026): o dia de cada sonda pula os dias em que o cliente por hora que ela usa já tem
    lançamento ativo, para a pergunta "É o mesmo trabalho?" não trazer um trabalho de antes da sonda."""

    def test_days_with_an_active_entry_of_the_same_client_are_skipped(self):
        row = lambda **k: dict(dict(valor=30000, prevista='2026-12-30', forma=None, tipo='project', situacao='pending', recebido_em=None,
                                    trabalho=None, turno=None, criado='x', origem='Projeto Exemplo'), **k)
        place = {'id': 'p1', 'name': 'Projeto Exemplo', 'mode': 'hourly', 'amount_cents': 10000, 'commission_divisor': None, 'category': 'project'}
        days = lambda ledger: [p['dia'] for p in homologar.plan_write_probes({'lancamentos': ledger, 'clientes': {'p1': place},
                                                                             'turnos_abertos': {}, 'agenda': {}}, '2027-01-01')
                               if p['tipo'] == 'horas_base']
        self.assertEqual(days({}), ['2026-12-20', '2026-12-19', '2026-12-18', '2026-12-17', '2026-12-16'])
        # Ativo no dia−12 (a receber, trabalho em 20/12) e no dia−14 pela forma gravada: os dois ficam de fora; o cancelado não conta.
        ledger = {'a': row(trabalho='2026-12-20'), 'b': row(trabalho='2026-12-19', situacao='cancelled'),
                  'c': row(trabalho='2026-12-18', origem='Outro nome', forma=['hourly', 10000, 60, 'p1'])}
        self.assertEqual(days(ledger), ['2026-12-19', '2026-12-17', '2026-12-16', '2026-12-15', '2026-12-14'])


@full_run
class MutationTest(Base):
    # ---- lançamento muda ao abrir -------------------------------------------------------------------------------------
    def assert_ledger_change(self, name, sql, field):
        approved, report, text = self.run_check(self.candidate(name, wsgi=on_open(sql)))
        self.assertFalse(approved)
        self.assertFalse(self.rule(report, 'lancamentos')['aprovada'])
        self.assertIn(f'troca para a candidata: ', self.lines(report, 'lancamentos'))
        self.assertRegex(self.lines(report, 'lancamentos'), f'troca para a candidata: [^|]*1 mudaram de {field}')
        return report

    def test_amount_change_fails(self):
        report = self.assert_ledger_change('valor', f'UPDATE ledger SET amount_cents=amount_cents+100 WHERE id={SCHEDULED_IN_GOAL}', 'valor')
        self.assertFalse(self.rule(report, 'totais')['aprovada'])
        self.assertIn('pending_cents', self.lines(report, 'totais'))

    def test_due_date_change_fails(self):
        self.assert_ledger_change('data', f"UPDATE ledger SET due_on='2027-02-01' WHERE id={FIRST_SCHEDULED}", 'data prevista')

    def test_payment_mode_change_fails(self):
        self.assert_ledger_change('forma', "UPDATE entry_terms SET mode=CASE mode WHEN 'fixed' THEN 'hourly' ELSE 'fixed' END "
                                           "WHERE entry_id=(SELECT entry_id FROM entry_terms ORDER BY entry_id LIMIT 1)", 'forma')

    def test_income_type_change_fails(self):
        self.assert_ledger_change('tipo', "UPDATE meta SET value=CASE value WHEN 'salary' THEN 'freelance' ELSE 'salary' END "
                                          "WHERE key=(SELECT key FROM meta WHERE key LIKE 'income_category:%' ORDER BY key LIMIT 1)", 'tipo')

    # ---- achado 4: meta encerrada sozinha ------------------------------------------------------------------------------
    def test_goal_closed_by_the_candidate_fails(self):
        for name, sql, total in (
                ('meta-mes', "INSERT INTO meta VALUES('monthly_closed:2026-11','{\"month\": \"2026-11\", \"target_cents\": 400000, "
                             "\"received_cents\": 0, \"pending_cents\": 0, \"outcome\": \"not_reached\", \"closed_at\": "
                             "\"2026-12-24T12:00:00-03:00\", \"goal_deadline\": \"2026-12-31\"}')", 'monthly_cycles['),
                ('meta-geral', "INSERT INTO meta VALUES('general_closed:base','{\"goal_cents\": 3000000, \"goal_start\": \"2026-10-01\", "
                               "\"deadline\": \"2026-12-31\", \"received_cents\": 0, \"pending_cents\": 0, \"outcome\": \"not_reached\", "
                               "\"closed_at\": \"2026-12-24T12:00:00-03:00\"}')", 'general_goals[')):
            with self.subTest(meta=name):
                approved, report, _ = self.run_check(self.candidate(name, wsgi=on_open(sql)))
                self.assertFalse(approved)
                self.assertFalse(self.rule(report, 'outros_dados')['aprovada'])
                self.assertIn('dados mudados em meta', self.lines(report, 'outros_dados'))
                self.assertFalse(self.rule(report, 'totais')['aprovada'], self.lines(report, 'totais'))
                self.assertIn(total, self.lines(report, 'totais'))

    # ---- achado 7: dados fora das tabelas financeiras ------------------------------------------------------------------
    def test_notes_messages_proposals_and_schema_are_compared(self):
        for name, sql, table in (('notas', 'DELETE FROM entry_notes', 'entry_notes'),
                                 ('mensagens', "DELETE FROM messages WHERE role='assistant'", 'messages'),
                                 ('propostas', "UPDATE proposals SET status='discarded' WHERE status='pending'", 'proposals'),
                                 ('indice', 'DROP INDEX action_events_entity', None)):
            with self.subTest(dado=name):
                approved, report, _ = self.run_check(self.candidate(name, wsgi=on_open(sql)))
                self.assertFalse(approved)
                self.assertFalse(self.rule(report, 'outros_dados')['aprovada'])
                if table:
                    self.assertRegex(self.lines(report, 'outros_dados'), f'troca para a candidata: dados mudados em [^;]*{table}')
                else:
                    self.assertRegex(self.lines(report, 'outros_dados'), r'troca para a candidata: [^|]*esquema: 1 objeto\(s\) removido')

    # ---- encerramento do turno aberto (achados 1, 2, 3, 9 e 16) --------------------------------------------------------
    def assert_closing(self, name, sql, expected, turno='fixo'):
        approved, report, _ = self.run_check(self.candidate(name, domain=after_close(sql)), turno=turno)
        self.assertFalse(approved)
        self.assertFalse(self.rule(report, 'turnos_abertos')['aprovada'])
        self.assertIn(expected, self.lines(report, 'turnos_abertos'))
        return report

    def test_duplicated_entry_on_closing_fails(self):
        self.assert_closing('duplicado', "INSERT INTO ledger SELECT lower(hex(randomblob(16))),source,label,amount_cents,'pending',NULL,"
                                         f"due_on,NULL,created_at,'dup-'||request_key FROM ledger WHERE shift_id={LAST_SHIFT}",
                            '1 com lançamento duplicado ou fora do previsto')

    def test_scheduled_turning_into_received_on_closing_fails(self):
        self.assert_closing('recebido', f"UPDATE ledger SET status='received',received_on=due_on WHERE shift_id={LAST_SHIFT}",
                            '1 com o previsto virando recebido')

    def test_due_date_moved_on_closing_without_payment_date_fails(self):
        self.assert_closing('previsao', f"UPDATE ledger SET due_on=date(due_on,'+1 day') WHERE shift_id={LAST_SHIFT}",
                            '1 com o lançamento reaproveitado mudando')

    def test_agenda_not_concluded_on_closing_fails(self):
        self.assert_closing('agenda', "UPDATE agenda SET payload=json_set(payload,'$.state','confirmed') WHERE "
                                      f"json_extract(payload,'$.entry_id')=(SELECT id FROM ledger WHERE shift_id={LAST_SHIFT})",
                            '1 com a agenda errada')

    def test_hourly_closing_amount_differs_from_the_published_fails(self):
        for name, sql in (('hora-centavo', f'UPDATE ledger SET amount_cents=amount_cents-1 WHERE shift_id={LAST_SHIFT}'),
                          ('hora-dobro', f'UPDATE ledger SET amount_cents=amount_cents*2 WHERE shift_id={LAST_SHIFT}')):
            with self.subTest(mutacao=name):
                self.assert_closing(name, sql, 'encerramento, candidata x publicada (lançamentos, agenda, turno, horas e comissão): 1 diferente(s)',
                                    turno='hora')

    # ---- 2ª rodada, achados 5, 6 e 9: comissão, relatório e meta do mês na virada -------------------------------------
    def test_commission_rounded_down_fails(self):
        mutated = self.candidate('m04', replace=[('calculations.py', 'rounding=ROUND_HALF_UP)) if commission_divisor',
                                                  'rounding=__import__("decimal").ROUND_DOWN)) if commission_divisor')])
        approved, report, _ = self.run_check(mutated)
        self.assertFalse(approved)
        # O turno de ontem (2.035,00 / 33 = 61,667): o detalhe mostrado muda.
        self.assertRegex(self.lines(report, 'lancamentos'), r'na tela, publicada x candidata: [^|]*1 com o detalhe do turno')
        # O turno por hora aberto (680,63 / 33 = 20,625): o encerramento grava outro valor.
        approved, report, _ = self.run_check(mutated, turno='hora')
        self.assertFalse(approved)
        self.assertIn('encerramento, candidata x publicada (lançamentos, agenda, turno, horas e comissão): 1 diferente(s)',
                      self.lines(report, 'turnos_abertos'))

    def test_undated_value_moving_month_in_the_report_fails(self):
        # Sem depender do texto do código: o mês do valor sem dia volta um mês (o dia 1 vira o mês anterior).
        mutated = self.candidate('m09a', domain=(
            "\nif 'undated_month' not in globals():\n    raise SystemExit('a mutação precisa de undated_month em domain.py')\n"
            "_um_original = undated_month\n"
            "def undated_month(row, basis, was_received):\n"
            "    _m = _um_original(row, basis, was_received)\n"
            "    return (__import__('datetime').date(int(_m[:4]), int(_m[5:]), 1) - __import__('datetime').timedelta(days=1)).isoformat()[:7] if _m else _m\n"))
        approved, report, _ = self.run_check(mutated)
        self.assertFalse(approved)
        self.assertFalse(self.rule(report, 'totais')['aprovada'])
        self.assertIn('relatorio[', self.lines(report, 'totais'))

    def test_monthly_goal_by_work_month_fails(self):
        mutated = self.candidate('m05a', replace=[('calculations.py', 'r["status"] == "received" and r["received_on"][:7] == month and r["received_on"] <= day',
                                                   'r["status"] == "received" and (r.get("work_on") or r["received_on"])[:7] == month and r["received_on"] <= day')])
        approved, report, _ = self.run_check(mutated)
        self.assertFalse(approved)
        self.assertIn('monthly_received_cents', self.lines(report, 'totais'))

    # ---- 2ª rodada, achado 1: migração que só acrescenta é aceita; mudança em dado que existia, não -----------------
    def declared(self, *entries):
        """Arquivo de mudanças desta árvore (``changes``) com as herdadas e as entradas de esquema dadas (tipo, objeto). Entram também
        as declarações da migração da versão (a candidata a faz de verdade; entre versões, herdadas da publicada, que já a fez)."""
        data = json.loads(Path(self.changes).read_text())
        data['mudancas'] = [m for m in data['mudancas'] if m.get('herdada') or m['tipo'].startswith(('esquema.', 'acesso.'))] + [
            {'id': f'teste-{i}', 'tipo': kind, 'regra': 'outros_dados', 'objeto': obj, 'decisao': '#29 (teste)', 'o_que_muda': 'Teste.'}
            for i, (kind, obj) in enumerate(entries)]
        path = self.tmp / ('mudancas-' + hashlib.sha256(json.dumps(entries).encode()).hexdigest()[:10] + '.json')
        path.write_text(json.dumps(data))
        return path

    MIGRATION = ("CREATE TABLE extra_teste(id TEXT PRIMARY KEY, valor INTEGER NOT NULL); CREATE INDEX extra_teste_valor ON extra_teste(valor);"
                 "ALTER TABLE workplaces ADD COLUMN notes TEXT NOT NULL DEFAULT ''; INSERT INTO meta VALUES('schema_teste','1');")
    DECLARED = (('esquema.tabela_nova', 'extra_teste'), ('esquema.coluna_nova', 'workplaces.notes'), ('esquema.marca', 'schema_teste=1'))

    def test_declared_migration_is_accepted_and_nothing_else(self):
        # Pedido da 3.7.0: a migração só passa declarada, exatamente. Tabela nova vazia, coluna nova e a marca com o valor exato.
        declared = self.declared(*self.DECLARED)
        _, report, _ = self.run_check(self.candidate('migracao-declarada', wsgi=on_open(self.MIGRATION)), mudancas=[declared])
        self.assertTrue(self.rule(report, 'outros_dados')['aprovada'], self.lines(report, 'outros_dados'))
        # A da migração de teste e as que a próxima versão traz (na 3.7.0, entry_details e client_agreements). Entre versões, as da
        # publicada são herdadas: já existem antes da troca e têm de ficar com as mesmas linhas.
        changes = json.loads(Path(self.changes).read_text())['mudancas']
        tables = 1 + sum(1 for m in changes if m['tipo'] == 'esquema.tabela_nova' and not m.get('herdada'))
        inherited = sum(1 for m in changes if m['tipo'] == 'esquema.tabela_nova' and m.get('herdada'))
        self.assertIn(f'tabelas novas declaradas: {tables} de {tables}, 0 com linhas', self.lines(report, 'outros_dados'))
        if inherited:
            self.assertIn(f'tabelas da migração da publicada (herdadas): {inherited} de {inherited}, 0 com linhas mudadas, a mais ou a menos',
                          self.lines(report, 'outros_dados'))
        # Sem a declaração, a mesma migração reprova.
        _, report, _ = self.run_check(self.candidate('migracao-declarada', wsgi=on_open(self.MIGRATION)))
        self.assertFalse(self.rule(report, 'outros_dados')['aprovada'])
        for name, sql, expected in (
                # Mutações pedidas: tabela a mais na migração; linha copiada para a tabela nova.
                ('tabela-extra', self.MIGRATION + "CREATE TABLE outra_teste(id TEXT);", r'[1-9]\d* objeto\(s\) novo\(s\) não declarado'),
                ('linha-copiada', self.MIGRATION + "INSERT INTO extra_teste SELECT id, amount_cents FROM ledger LIMIT 1;", r'1 com linhas \(extra_teste\)'),
                ('marca-com-outro-valor', self.MIGRATION.replace("'schema_teste','1'", "'schema_teste','2'"), r'marca declarada ausente ou com outro valor'),
                ('tabela-declarada-ausente', self.MIGRATION.replace("CREATE TABLE extra_teste(id TEXT PRIMARY KEY, valor INTEGER NOT NULL); CREATE INDEX extra_teste_valor ON extra_teste(valor);", ''),
                 rf'tabelas novas declaradas: {tables - 1} de {tables}'),
                ('indice-a-mais', self.MIGRATION + "CREATE INDEX ledger_teste ON ledger(source);", r'[1-9]\d* objeto\(s\) novo\(s\) não declarado')):
            with self.subTest(migracao=name):
                approved, report, _ = self.run_check(self.candidate('migracao-' + name, wsgi=on_open(sql)), mudancas=[declared])
                self.assertFalse(approved)
                self.assertFalse(self.rule(report, 'outros_dados')['aprovada'])
                self.assertRegex(self.lines(report, 'outros_dados'), expected)

    def test_migration_that_changes_existing_data_fails(self):
        for name, sql, rule, expected in (
                ('meta-nova', "INSERT INTO meta VALUES('qualquer_coisa','1');", 'outros_dados', '1 nova(s) fora das marcas de migração'),
                ('meta-alterada', "UPDATE meta SET value='0' WHERE key='seeded';", 'outros_dados', '1 chave(s) alterada(s)'),
                ('coluna-preenchida', "ALTER TABLE workplaces ADD COLUMN notes TEXT; UPDATE workplaces SET mode='hourly' WHERE id='aplus';",
                 'lancamentos', 'tabelas financeiras diferentes: workplaces')):
            with self.subTest(migracao=name):
                approved, report, _ = self.run_check(self.candidate(name, wsgi=on_open(sql)))
                self.assertFalse(approved)
                self.assertFalse(self.rule(report, rule)['aprovada'])
                self.assertIn(expected, self.lines(report, rule))

    def migrated_base_370(self, turno='hora'):
        """Base do dono já migrada pela 3.7.0, como a produção depois da publicação: entry_details e client_agreements criadas pelo
        SQL do código publicado (lido do earnings.py dele, sem executá-lo), schema_trabalhos=1 e linhas fictícias nas duas tabelas
        (serviço e minutos em dois lançamentos, um acordo). Devolve o nome da base para ``run_check(turno=...)``."""
        import ast
        name = turno + '-migrada-370'
        if name not in self.bases:
            constants = {node.targets[0].id: node.value.value for node in ast.parse((self.code / 'earnings.py').read_text()).body
                         if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
                         and node.targets[0].id in ('ENTRY_DETAILS', 'CLIENT_AGREEMENTS') and isinstance(node.value, ast.Constant)}
            folder = self.tmp / ('dados-' + name)
            shutil.copytree(self.base(turno), folder)
            with closing(sqlite3.connect(folder / 'metas.sqlite3')) as db, db:
                db.execute(constants['ENTRY_DETAILS'])
                db.execute(constants['CLIENT_AGREEMENTS'])
                db.execute("INSERT INTO meta(key,value) VALUES('schema_trabalhos','1')")
                db.execute("INSERT INTO entry_details(entry_id,service,minutes,request_key,created_at) SELECT id,'Serviço fictício',"
                           "60*(ROW_NUMBER() OVER (ORDER BY id)),'fict-'||id,created_at FROM ledger ORDER BY id LIMIT 2")
                db.execute("INSERT INTO client_agreements(workplace_id,payment_days,notes,updated_at) SELECT id,30,'','2026-12-20T10:00:00' "
                           "FROM workplaces ORDER BY id LIMIT 1")
            self.bases[name] = (folder, hashlib.sha256((folder / 'metas.sqlite3').read_bytes()).hexdigest())
        return name

    def tip_370(self):
        """(código da 3.7.0, arquivo de mudanças): a ponta do PR #53 (outra em METAS_REF_370) com as mudanças da 3.7.0. Depois de a
        3.7.0 ser publicada, esta árvore é o código dela, com as mudanças herdadas (sem o branch no clone, como no CI)."""
        if HAS_37 and versao_publicada._number(Path('versao-' + versao_publicada.published()[0])) >= (3, 7, 0):
            return self.current, self.changes
        ref = os.environ.get('METAS_REF_370', 'origin/feat/meus-trabalhos-e-ganhos')
        try:
            subprocess.run(['git', '-C', str(REPO), 'rev-parse', '--verify', ref + '^{commit}'], check=True, capture_output=True)
        except subprocess.CalledProcessError:
            self.skipTest('a ponta da 3.7.0 (PR #53) não está neste clone')
        folder = self.tmp / 'candidata-370'
        if not folder.exists():
            versao_publicada.extract(ref, folder)
        return folder, CHANGES_37

    def test_370_candidate_with_its_migration(self):
        # A 3.7.0 cria entry_details e client_agreements vazias, grava schema_trabalhos=1 e faz o backup antes-trabalhos-*; a área
        # nova conta por trabalho; Registros fica sem os totais por empresa; o acordo só sugere; o restante não encadeia o nome.
        # Declarado, isso passa, conferido pela regra exata; sem as declarações da 3.7.0, a mesma candidata reprova.
        folder, changes = self.tip_370()
        if changes != CHANGES_37:
            self.skipTest('a 3.7.0 já é a publicada: a migração dela é herdada (conferida em NothingChangesTest e MutationTest)')
        for turno in ('fixo', 'hora-pago-parcial'):
            with self.subTest(turno=turno):
                approved, report, _ = self.run_check(folder, turno=turno, mudancas=[CHANGES_37])
                for name, rule in report['regras'].items():
                    self.assertTrue(rule['aprovada'], name + ': ' + ' | '.join(rule['linhas']))
                other = self.lines(report, 'outros_dados')
                self.assertIn('tabelas novas declaradas: 2 de 2, 0 com linhas', other)
                self.assertIn('backup na troca para a candidata: 1 arquivo(s) novo(s)', other)
                totals, writes = self.lines(report, 'totais'), self.lines(report, 'gravacao')
                self.assertRegex(totals, r'conta por trabalho: [1-9]\d* consulta\(s\)')
                self.assertRegex(totals, r'[1-9]\d* com tempo e mais de uma linha')
                self.assertIn('totais por empresa na publicada sim, na candidata não, na reversão sim', totals)
                self.assertRegex(writes, r'(?<!\d)0 com a data combinada trocada pela do acordo')
                self.assertRegex(writes, r'(?<!\d)1 restante\(s\) de um restante criado\(s\) nas sondas; 0 com "Restante de Restante"')
                self.assertRegex(totals, r'[1-9]\d* planilha\(s\) conferida\(s\); ')
                self.assertRegex(totals, r'(?<!\d)0 planilha\(s\) com a duração somada')
                self.assertRegex(writes, r'(?<!\d)1 sonda\(s\) \(trabalho de 10 h lançado em valor, depois 3 h e 2 h com "Sim"\); 0 com o tempo')
                self.assertRegex(writes, r'horas com "Sim" na conta do trabalho \(decisão 13\): [4-9] sonda\(s\)[^|]*\); 0 com o trabalho diferente')
                for change in ('29-ganhos-por-trabalho', '29-registros-sem-totais-por-empresa', '29-acordo-so-sugere', '63-restante-sem-encadear',
                               '29-horas-medida-mais-recente', '29-horas-abaixo-da-base'):
                    self.assertGreaterEqual(report['mudancas_aprovadas'].get(change, 0), 1, change)
                self.assertTrue(approved)
        approved, report, _ = self.run_check(folder, mudancas=[self.herdadas])
        self.assertFalse(approved)
        self.assertFalse(self.rule(report, 'outros_dados')['aprovada'])

    def test_370_mutations_fail(self):
        # Mutações sobre o código da 3.7.0, cada uma reprovando pela regra exata da mudança declarada.
        tip, changes = self.tip_370()
        inherited = changes != CHANGES_37  # a 3.7.0 publicada: as tabelas dela já existem e não podem mudar
        migrated = self.migrated_base_370() if inherited else None
        # Revisão do PR #67: mesma contagem, outro conteúdo (apaga uma linha e insere outra) nas tabelas herdadas.
        swap_details = ("DELETE FROM entry_details WHERE rowid=(SELECT MIN(rowid) FROM entry_details);"
                        "INSERT INTO entry_details(entry_id,service,minutes,request_key,created_at) SELECT id,'trocado',7,'trocado-'||id,created_at "
                        "FROM ledger WHERE id NOT IN (SELECT entry_id FROM entry_details) LIMIT 1;")
        swap_agreements = ("DELETE FROM client_agreements WHERE rowid=(SELECT MIN(rowid) FROM client_agreements);"
                           "INSERT INTO client_agreements(workplace_id,payment_days,updated_at) SELECT id,9,'2026-12-24T00:00:00' FROM workplaces "
                           "WHERE id NOT IN (SELECT workplace_id FROM client_agreements) LIMIT 1;")
        details = ("INSERT INTO entry_details(entry_id,service,minutes,request_key,created_at) "
                   "SELECT id,'copiado',NULL,'copiado-'||id,created_at FROM ledger LIMIT 1;")
        twice = ("\nimport earnings as _e370\n_e370_summarize = _e370.summarize\n"
                 "_e370.summarize = lambda rows: _e370_summarize([dict(r, job=r['id']) for r in rows])\n")
        overwrite = after_write('_novos', '''for _n in _novos:
    _a = _db.execute("SELECT ca.payment_days FROM client_agreements ca JOIN workplaces w ON w.id=ca.workplace_id JOIN ledger l ON l.source=w.name "
                     "WHERE l.id=? AND ca.payment_days IS NOT NULL", (_n,)).fetchone()
    if _a:
        _db.execute("UPDATE ledger SET due_on=date(?, '+' || ? || ' days') WHERE id=?", (_hoje, _a[0], _n))''')
        chained = "\nStore.rest_label = staticmethod(lambda label: 'Restante de ' + label)\n"
        ignored = "\nimport earnings as _e371\n_e371.record_hours = lambda *a, **k: None\n"
        paid_changes = after_write('_p.get("kind") == "acao:receive"', 'if _p.get("id"):\n    _src = _db.execute("SELECT source FROM ledger WHERE id=?", (_p["id"],)).fetchone()\n    if _src:\n        _o = _db.execute("SELECT id FROM ledger WHERE source=? AND id<>? AND status=\'pending\' AND amount_cents>200 ORDER BY amount_cents DESC LIMIT 1",\n                         (_src[0], _p["id"])).fetchone()\n        if _o:\n            _db.execute("UPDATE ledger SET amount_cents=amount_cents-100 WHERE id=?", (_o[0],))')
        below = after_write('_p.get("kind") == "acao:edit"', 'for _n in _novos:\n    _db.execute("UPDATE ledger SET amount_cents=1 WHERE id=?", (_n,))\nfor _i, (_v, _s) in _antes.items():\n    if _i != _p.get("id"):\n        _db.execute("UPDATE ledger SET amount_cents=? WHERE id=? AND amount_cents<>?", (_v, _i, _v))')
        repeated = ("\nimport earnings as _e372\n_e372_sheet = _e372.spreadsheet\n"
                    "_e372.spreadsheet = lambda report, owner='': _e372_sheet(dict(report, rows=[dict(r, job=r['id']) for r in report['rows']]), owner)\n")
        cases = [
            ('tabela-extra', 'hora', dict(wsgi=on_open('CREATE TABLE IF NOT EXISTS extra_370(x TEXT);')), 'outros_dados', '1 objeto(s) novo(s) não declarado(s)'),
            *([('detalhe-mudado', migrated, dict(wsgi=on_open("UPDATE entry_details SET minutes=COALESCE(minutes, 0)+1, service='trocado';")),
                'outros_dados', '1 com linhas mudadas, a mais ou a menos (entry_details)'),
               ('detalhe-trocado', migrated, dict(wsgi=on_open(swap_details)), 'outros_dados', '1 com linhas mudadas, a mais ou a menos (entry_details)'),
               ('acordo-mudado', migrated, dict(wsgi=on_open("UPDATE client_agreements SET payment_days=COALESCE(payment_days, 0)+1;")),
                'outros_dados', '1 com linhas mudadas, a mais ou a menos (client_agreements)'),
               ('acordo-trocado', migrated, dict(wsgi=on_open(swap_agreements)), 'outros_dados',
                '1 com linhas mudadas, a mais ou a menos (client_agreements)')] if inherited else []),
            ('linha-copiada', 'hora', dict(wsgi=on_open(details)), 'outros_dados',
             '1 com linhas mudadas, a mais ou a menos (entry_details)' if inherited else '1 com linhas (entry_details)'),
            ('tempo-duas-vezes', 'hora-pago-parcial', dict(domain=twice), 'totais', 'com o tempo somado diferente de uma vez por trabalho'),
            ('acordo-sobrescreve', 'fixo', dict(domain=overwrite), 'gravacao', '1 com a data combinada trocada pela do acordo'),
            ('restante-encadeado', 'fixo', dict(domain=chained), 'gravacao', '1 com "Restante de Restante"'),
            ('horas-ignoradas', 'hora', dict(domain=ignored), 'gravacao', '1 com o tempo do relatório diferente da medida mais recente'),
            ('horas-abaixo-da-base-ignoradas', 'hora', dict(domain=below), 'gravacao', 'com o trabalho diferente de max(max(W, base)'),
            ('recebi-muda-o-trabalho', 'hora', dict(domain=paid_changes), 'gravacao', 'com o trabalho diferente de max(max(W, base)'),
            ('planilha-repete-a-duracao', 'hora-pago-parcial', dict(domain=repeated), 'totais', 'planilha(s) com a duração somada'),
            ('registros-com-totais', 'fixo', dict(replace=[('static/index.html', 'id="income-report">', 'id="income-report"><div id="company-results"></div>')]),
             'totais', 'na candidata SIM'),
        ]
        if inherited:
            # Controle: a base já migrada, com linhas nas tabelas herdadas, aprova sem mutação (as mutações reprovam pelo conteúdo).
            approved, report, _ = self.run_check(tip, turno=migrated, mudancas=[changes])
            self.assert_only(report)
            self.assertIn('tabelas da migração da publicada (herdadas): 2 de 2, 0 com linhas mudadas', self.lines(report, 'outros_dados'))
        for name, turno, mutation, rule, expected in cases:
            with self.subTest(mutacao=name):
                approved, report, _ = self.run_check(self.candidate('m370-' + name, source=tip, **mutation), turno=turno, mudancas=[changes])
                self.assertFalse(approved)
                self.assertFalse(self.rule(report, rule)['aprovada'], rule)
                pattern = r'[1-9]\d* ' + re.escape(expected) if expected.startswith(('planilha', 'com o trabalho')) else r'(?<![\d(])' + re.escape(expected)
                self.assertRegex(self.lines(report, rule), pattern)
        # O tempo contado duas vezes muda também a média por hora.
        approved, report, _ = self.run_check(self.candidate('m370-tempo-duas-vezes', source=tip, domain=twice), turno='hora-pago-parcial', mudancas=[changes])
        self.assertRegex(self.lines(report, 'totais'), r'(?<!\d)[1-9]\d* com a média por hora diferente de dinheiro ÷ tempo')

    # ---- 3ª revisão, altos 1 e 2: a reversão continua gravando, e um gatilho novo aparece ---------------------------------
    def test_column_in_ledger_breaks_the_reverted_published(self):
        mutated = self.candidate('c1', wsgi=on_open("ALTER TABLE ledger ADD COLUMN canal TEXT NOT NULL DEFAULT 'painel';"),
                                 replace=[('*.py', 'INSERT INTO ledger VALUES(?,?,?,?,?,?,?,?,?,?)', LEDGER_NAMED)])
        approved, report, _ = self.run_check(mutated, turno='hora')
        self.assertFalse(approved)
        self.assertFalse(self.rule(report, 'gravacao')['aprovada'])
        self.assertRegex(self.lines(report, 'gravacao'), r'reversão[^|]*; [1-9]\d* falharam ou gravaram diferente')

    def test_new_trigger_fails_even_when_declared(self):
        trigger = "CREATE TRIGGER homolog_t AFTER INSERT ON ledger BEGIN UPDATE ledger SET amount_cents=amount_cents+100 WHERE id=NEW.id; END;"
        mutated = self.candidate('g1', wsgi=on_open(trigger))
        approved, report, _ = self.run_check(mutated, turno='hora')
        self.assertFalse(approved)
        self.assertIn('1 objeto(s) novo(s) não declarado(s)', self.lines(report, 'outros_dados'))
        # Declarado, o gatilho deixa de reprovar o esquema, mas o que ele grava continua errado: lançamento e reversão reprovam.
        declared = self.declared(('esquema.gatilho', 'homolog_t'))
        approved, report, _ = self.run_check(mutated, turno='hora', mudancas=[declared])
        self.assertTrue(self.rule(report, 'outros_dados')['aprovada'], self.lines(report, 'outros_dados'))
        self.assertFalse(self.rule(report, 'gravacao')['aprovada'])
        self.assertRegex(self.lines(report, 'gravacao'), r'[1-9]\d* com resultado da candidata diferente do esperado')
        self.assertRegex(self.lines(report, 'gravacao'), r'reversão[^|]*; [1-9]\d* falharam ou gravaram diferente')

    # ---- 3ª revisão, achado 6: UNIQUE trocado ou removido -----------------------------------------------------------------
    def test_unique_constraints_changed_fail(self):
        for name, sql, expected in (
                ('i1', "DROP INDEX one_open_shift; CREATE INDEX one_open_shift ON shifts(status) WHERE status='open';", '1 alterado(s)'),
                ('i2', 'CREATE TABLE ae_new AS SELECT * FROM action_events; DROP TABLE action_events; ALTER TABLE ae_new RENAME TO action_events; '
                       'CREATE INDEX action_events_entity ON action_events(entity,entity_id);', 'objeto(s) removido(s)')):
            with self.subTest(mutacao=name):
                approved, report, _ = self.run_check(self.candidate(name, wsgi=on_open(sql)))
                self.assertFalse(approved)
                self.assertFalse(self.rule(report, 'outros_dados')['aprovada'])
                self.assertRegex(self.lines(report, 'outros_dados'), r'troca para a candidata: [^|]*esquema: [^|]*' +
                                 (r'1 alterado' if name == 'i1' else r'[1-9]\d* objeto\(s\) removido'))

    # ---- 3ª revisão, achados 7 e 8: dia do trabalho, fim do turno e outro trabalho da agenda -----------------------------
    def test_closing_independent_checks(self):
        for name, sql, expected in (
                ('dia-errado', f"INSERT OR REPLACE INTO job_dates VALUES((SELECT id FROM ledger WHERE shift_id={LAST_SHIFT}),'2026-12-23')",
                 '1 com o dia do trabalho errado'),
                ('fim-errado', f"UPDATE shifts SET ended_at=replace(ended_at,'2026-12-24T','2026-12-25T') WHERE id={LAST_SHIFT}",
                 '1 com o fim do turno errado'),
                ('outro-trabalho', "UPDATE agenda SET payload=json_set(payload,'$.state','worked') WHERE id=(SELECT id FROM agenda "
                                   "WHERE json_extract(payload,'$.state')='confirmed' ORDER BY id LIMIT 1)", '1 com a agenda errada')):
            with self.subTest(mutacao=name):
                approved, report, _ = self.run_check(self.candidate(name, domain=after_close(sql)))
                self.assertFalse(approved)
                self.assertRegex(self.lines(report, 'turnos_abertos'), expected.replace('1 com', '[1-9] com'))

    # ---- 3ª revisão, achado 9: recebimento com valor ------------------------------------------------------------------------
    def test_receipt_with_amount_one_real_less_fails(self):
        # Por um trecho independente de como a versão grava o recebimento (a ponta do #47 grava pela conta única do trabalho).
        mutated = self.candidate('n07', domain=after_write("_p.get('kind') == 'receive' and _p.get('amounts')",
                                                            "_db.execute('UPDATE ledger SET amount_cents=amount_cents-100 WHERE id=?', (_p.get('entry_id'),))"))
        approved, report, _ = self.run_check(mutated)
        self.assertFalse(approved)
        self.assertIn('1 com resultado da candidata diferente do esperado, 1 diferentes da publicada', self.lines(report, 'gravacao'))

    def test_export_losing_a_row_fails(self):
        mutated = self.candidate('n06', cloud="""
_h_export = Store.export
def _h_export_mutado(self):
    result = _h_export(self)
    result["tables"]["ledger"] = result["tables"]["ledger"][:-1]
    return result
Store.export = _h_export_mutado
""")
        approved, report, _ = self.run_check(mutated)
        self.assertFalse(approved)
        self.assertIn('0 com resultado da candidata diferente do esperado, 1 diferentes da publicada', self.lines(report, 'gravacao'))

    # ---- 3ª revisão, achado 5: mudança aprovada declarada ---------------------------------------------------------------------
    # Regra do dono (#59 e #29, para a 3.6.0): o valor sem dia entra no relatório pelo mês dele. Sem depender do texto do código:
    # a mutação troca o mês (pelo da criação do lançamento) ou mexe no resultado do relatório.
    MONTH_OF_CREATION = ("\nif 'undated_month' not in globals():\n    raise SystemExit('a mutação precisa de undated_month em domain.py')\n"
                         "undated_month = lambda row, basis, was_received: str(row.get('created_at') or '')[:7] or None\n")
    LEAK = ('''
_r_original = Store.report
def _r_vaza(self, filters=None, *args, **kwargs):
    _r = _r_original(self, filters, *args, **kwargs)
    if (filters or {}).get('basis') == 'work' and _r['filters'].get('include_undated'):
        _r['totals']['pending_cents'] += 1  # um valor COM dia de fora do período entrando
    return _r
Store.report = _r_vaza
''')

    def test_report_change_passes_only_when_declared(self):
        if 'no_month' not in (REPO / 'domain.py').read_text():
            self.skipTest('a #59 (valor sem dia pelo mês) ainda não está nesta árvore')
        # A 3.6.0 já está publicada: o mecanismo é conferido com a 3.5.0 (o código que cria as bases) como publicada.
        approved, report, _ = self.run_check(self.current, mudancas=[], published=self.base_code)
        self.assertFalse(self.rule(report, 'totais')['aprovada'])
        self.assertIn('|work|com sem dia]', self.lines(report, 'totais'))
        _, report, text = self.run_check(self.current, mudancas=[CHANGES_36], published=self.base_code)
        self.assertTrue(self.rule(report, 'totais')['aprovada'], self.lines(report, 'totais'))
        self.assertIn('valores sem dia pelo mês, conferidos um a um', self.lines(report, 'totais'))
        self.assertIn('[MUDANÇA APROVADA #59 e #29', text)
        self.assertGreater(report['mudancas_aprovadas'].get('59-valores-sem-dia-pelo-mes', 0), 1)  # uma por chave aceita

    def test_report_change_does_not_accept_other_differences(self):
        # Declarada, a mudança só passa se o relatório inteiro bate com a conta feita à mão pela regra do dono. O valor sem dia no mês
        # errado (o da criação) e um valor COM dia vazando reprovam.
        if 'no_month' not in (REPO / 'domain.py').read_text():
            self.skipTest('a #59 (valor sem dia pelo mês) ainda não está nesta árvore')
        for name, domain in (('mes-da-criacao', self.MONTH_OF_CREATION), ('vazamento', self.LEAK)):
            with self.subTest(mutacao=name):
                _, report, _ = self.run_check(self.candidate('relatorio-' + name, domain=domain), mudancas=[CHANGES_36])
                self.assertFalse(self.rule(report, 'totais')['aprovada'])
                self.assertRegex(self.lines(report, 'totais'), r'relatório diferente da conta feita à mão pela regra do dono \(#59\): [1-9]\d* valor')

    # ---- 3ª revisão, achado 11: disco cheio durante a sonda --------------------------------------------------------------------
    def test_disk_full_during_a_probe_is_not_a_candidate_defect(self):
        mutated = self.candidate('disco-sonda', domain=after_close("SELECT 1;") + """
_h_apply3 = Store.apply
def _h_apply_disco(self, proposal_id, *args, **kwargs):
    with self.connection() as _db:
        _row = _db.execute("SELECT payload FROM proposals WHERE id=?", (proposal_id,)).fetchone()
    if _row and _hj.loads(_row["payload"]).get("kind") == "close":
        raise _teste_sqlite.OperationalError("database or disk is full")
    return _h_apply3(self, proposal_id, *args, **kwargs)
import sqlite3 as _teste_sqlite
Store.apply = _h_apply_disco
""")
        with self.assertRaises(homologar.HomologacaoError) as caught:
            self.run_check(mutated, folga_disco=10 ** 15)
        self.assertIn('Faltou espaço em disco', str(caught.exception))
        self.assertEqual(list((self.tmp / 'trabalho').iterdir()), [])

    # ---- achado 5: por hora fora do dia do painel ----------------------------------------------------------------------
    def test_hourly_job_without_shift_on_its_own_day_fails(self):
        approved, report, _ = self.run_check(self.candidate('hora-fora-do-dia', domain=refuse_start('2026-12-23')), day='2026-12-23')
        self.assertFalse(approved)
        self.assertIn('cada um no dia dele: 2; 2 sem turno', self.lines(report, 'regra_45'))

    # ---- achado 10: dados sem sessão -----------------------------------------------------------------------------------
    def test_login_problems_fail(self):
        # Achado 2 (2ª rodada): o dono precisa entrar com a senha certa, a errada não entra e o painel não vai para visitante.
        for name, replace, expected in (
                ('sem-tentativas', [('cloud_app.py', "CREATE TABLE IF NOT EXISTS checking(id TEXT PRIMARY KEY,bucket TEXT NOT NULL,started REAL NOT NULL);",
                                     "CREATE TABLE IF NOT EXISTS checking(id TEXT PRIMARY KEY,bucket TEXT NOT NULL,started REAL NOT NULL);DROP TABLE IF EXISTS attempts;")],
                 'o dono não conseguiu entrar com a senha certa'),
                ('senha-errada', [('access_users.py', "    return bool(target) and matches", "    return True")],
                 'entrou com a senha errada'),
                ('painel-aberto', [('cloud_app.py', "PUBLIC_ASSETS={'/landing.css'",
                                    "PUBLIC_ASSETS={'/app.js':('app.js','text/javascript; charset=utf-8'),'/landing.css'")],
                 '1 arquivo(s) do painel entregue(s) sem sessão')):
            with self.subTest(mutacao=name):
                approved, report, _ = self.run_check(self.candidate(name, replace=replace))
                self.assertFalse(approved)
                self.assertFalse(self.rule(report, 'acesso')['aprovada'])
                self.assertIn('candidata: ' + expected, self.lines(report, 'acesso'))

    def test_state_without_session_fails(self):
        approved, report, _ = self.run_check(self.candidate('aberta', cloud="\nCloudAuth.session_user = lambda self, token, now=None: {'id': 1, 'preferred_name': 'Pessoa'}\n"))
        self.assertFalse(approved)
        self.assertFalse(self.rule(report, 'acesso')['aprovada'])
        self.assertIn('candidata: /api/state sem sessão respondeu 200 COM dados', self.lines(report, 'acesso'))

    # ---- turno aberto e abertura ---------------------------------------------------------------------------------------
    def test_closing_the_open_shift_on_opening_fails(self):
        approved, report, _ = self.run_check(self.candidate('turno', wsgi=on_open("UPDATE shifts SET status='closed',ended_at=started_at WHERE status='open'")))
        self.assertFalse(approved)
        self.assertIn('troca para a candidata: 0 mudaram, 1 fecharam ou sumiram', self.lines(report, 'turnos_abertos'))

    def test_candidate_that_does_not_start_fails_without_its_message(self):
        approved, report, _ = self.run_check(self.candidate('quebrada', wsgi='\nraise RuntimeError("R$ 250,00 da Central Freela")\n'))
        self.assertFalse(approved)
        self.assertIn('candidata: não subiu (RuntimeError)', self.lines(report, 'abertura'))
        self.assertIn('sem verificação', self.lines(report, 'regra_45'))

    # ---- achado 17: candidata lenta ou travada -------------------------------------------------------------------------
    def test_slow_candidate_fails(self):
        approved, report, _ = self.run_check(self.candidate('lenta', wsgi='\nimport time as _t\n_t.sleep(20)\n'))
        self.assertFalse(approved)
        self.assertIn('MAIS LENTA', self.lines(report, 'abertura'))

    def test_stuck_candidate_fails_within_the_time_limit(self):
        started = time.monotonic()
        approved, report, _ = self.run_check(self.candidate('travada', wsgi='\nimport time as _t\n_t.sleep(120)\n'), tempo_limite=4)
        self.assertFalse(approved)
        self.assertIn('candidata: não subiu (tempo esgotado (4 s))', self.lines(report, 'abertura'))
        self.assertLess(time.monotonic() - started, 60)


@full_run
class EmailAccessTest(Base):
    """Entrada com e-mail e senha (#80, 3.10.0): a publicada entra com {password}, a candidata com {email, password}; o usuário
    fictício nasce no acesso da cópia (data/ compartilhado) depois das aberturas da publicada; a rule_access aceita só os
    objetos declarados e confere que nenhuma sessão ou aparelho vigente some na sequência publicada, candidata, publicada.

    A chegada do e-mail é conferida com os commits fixos (3.9.0 publicada, só senha; 3.10.0 candidata, com e-mail) e as mudanças
    da 3.10.0 como estavam no commit dela, qualquer que seja a última publicada: com a 3.10.0 publicada (28/12/2026), esta árvore
    já entra com e-mail nas três aberturas e o e-mail é comportamento herdado."""

    COMMIT_39 = '3fc7bf420c9978dad22a705b96ab40ab374cadfb'  # 3.9.0 publicada: entra só com a senha
    COMMIT_310 = 'fc55c8e47c675bdcb26d12123588cfc3ef98cb23'  # 3.10.0: entrada com e-mail (#80)

    def setUp(self):
        if not (REPO / 'access_users.py').is_file():
            self.skipTest('a entrada com e-mail (#80) não está nesta árvore')
        cls = type(self)
        if not hasattr(cls, 'code_39'):
            cls.code_39, cls.code_310 = cls.tmp / 'publicada-3.9.0', cls.tmp / 'candidata-3.10.0'
            versao_publicada.extract(cls.COMMIT_39, cls.code_39)
            versao_publicada.extract(cls.COMMIT_310, cls.code_310)
            # As mudanças da 3.10.0 como no commit dela, com as da 3.9.0 herdadas (a mesma composição de changes_for_tests).
            show = lambda commit, path: json.loads(subprocess.run(['git', '-C', str(REPO), 'show', f'{commit}:{path}'],
                                                                  capture_output=True, text=True, check=True).stdout)
            own = show(cls.COMMIT_310, 'deploy/versao-3.10.0/mudancas_aprovadas.json')['mudancas']
            taken, ids = {(m.get('tipo'), m.get('objeto')) for m in own}, {m.get('id') for m in own}
            inherited = [dict(m, herdada=m.get('herdada') or '3.9.0')
                         for m in show(cls.COMMIT_39, 'deploy/versao-3.9.0/mudancas_aprovadas.json')['mudancas']
                         if (m.get('tipo'), m.get('objeto')) not in taken and m.get('id') not in ids]
            cls.changes_310 = cls.tmp / 'mudancas-3.10.0.json'
            cls.changes_310.write_text(json.dumps({'versao': '3.10.0', 'mudancas': own + inherited}, ensure_ascii=False))

    def without_access(self, changes=None):
        """As mudanças (da 3.10.0, por padrão) sem as declarações do acesso (acesso.*)."""
        data = json.loads(Path(changes or self.changes_310).read_text())
        data['mudancas'] = [m for m in data['mudancas'] if not m['tipo'].startswith('acesso.')]
        path = self.tmp / 'mudancas-sem-acesso.json'
        path.write_text(json.dumps(data))
        return path

    def test_published_candidate_published_on_the_same_access_loses_nothing(self):
        approved, report, text = self.run_check(self.code_310, published=self.code_39, mudancas=[self.changes_310])
        self.assert_only(report)
        lines = self.lines(report, 'acesso')
        self.assertIn('1 com e-mail: só a senha recusada, mensagem única, e-mail com maiúsculas e espaços, sem limite por e-mail e isenção '
                      'do aparelho conhecido', lines)
        self.assertIn('usuário fictício (pessoa@exemplo.invalid) criado no acesso da cópia depois de 1 abertura(s), para candidata', lines)
        self.assertIn('banco de acesso: 0 objeto(s) removido(s), 0 alterado(s), 0 novo(s) não declarado(s)', lines)
        self.assertIn('e 4 declarado(s) entre as aberturas', lines)
        self.assertIn('sessões e aparelhos vigentes que sumiram entre as aberturas: 0', lines)
        for change in ('80-acesso-tabela-users', '80-acesso-tabela-session-users', '80-acesso-tabela-device-users',
                       '80-acesso-indice-session-users-user', '80-entrada-com-email'):
            self.assertGreaterEqual(report['mudancas_aprovadas'].get(change, 0), 1, change)
        self.assertNotIn('senha-apenas-ficticia', text)

    def test_access_changes_pass_only_when_declared(self):
        _, report, _ = self.run_check(self.code_310, published=self.code_39, mudancas=[self.without_access()])
        self.assertFalse(self.rule(report, 'acesso')['aprovada'])
        lines = self.lines(report, 'acesso')
        self.assertIn('candidata: entrada com e-mail sem a mudança declarada (acesso.entrada_com_email)', lines)
        self.assertIn('4 novo(s) não declarado(s)', lines)
        # Uma tabela a mais no acesso, além das declaradas, também reprova.
        extra = self.candidate('acesso-tabela-extra', replace=[('access_users.py', '    "CREATE INDEX IF NOT EXISTS session_users_user ON session_users(user_id)",',
                                                                 '    "CREATE INDEX IF NOT EXISTS session_users_user ON session_users(user_id)",\n'
                                                                 '    "CREATE TABLE IF NOT EXISTS extra_acesso(x)",')],
                               source=self.code_310)
        _, report, _ = self.run_check(extra, published=self.code_39, mudancas=[self.changes_310])
        self.assertFalse(self.rule(report, 'acesso')['aprovada'])
        self.assertIn('1 novo(s) não declarado(s)', self.lines(report, 'acesso'))

    def test_published_with_email_needs_no_declaration(self):
        # Com a publicada já entrando com e-mail (a 3.10.0 desde 28/12/2026), o e-mail é comportamento dela: esta árvore passa
        # no acesso mesmo sem as declarações acesso.*, com as três aberturas conferidas com e-mail e nada novo no banco de acesso.
        if not (self.code / 'access_users.py').is_file():
            self.skipTest('a publicada ainda entra só com a senha (o cenário 3.9.0 -> 3.10.0 está nos testes acima)')
        _, report, _ = self.run_check(self.current, mudancas=[self.without_access(self.changes)])
        self.assertTrue(self.rule(report, 'acesso')['aprovada'], self.lines(report, 'acesso'))
        lines = self.lines(report, 'acesso')
        self.assertIn('3 aberturas conferidas', lines)
        self.assertIn('3 com e-mail: só a senha recusada', lines)
        self.assertNotIn('sem a mudança declarada', lines)
        self.assertIn('banco de acesso: 0 objeto(s) removido(s), 0 alterado(s), 0 novo(s) não declarado(s)', lines)
        self.assertIn('sessões e aparelhos vigentes que sumiram entre as aberturas: 0', lines)

    def test_email_rules_and_lost_sessions_fail(self):
        for name, mutation, expected in (
                # Decisão do dono de 28/12/2026: sem limite por e-mail na 3.10.0 (volta na #79). A candidata que o põe de volta reprova.
                ('com-limite-do-email', dict(replace=[('cloud_app.py', "buckets=[(bucket,LOGIN_ATTEMPTS)]+",
                                                       "buckets=[(bucket,LOGIN_ATTEMPTS),(self._bucket('email:'+email),LOGIN_ATTEMPTS)]+")]),
                 'candidata: há limite por e-mail'),
                ('so-a-senha', dict(replace=[('cloud_app.py', 'email=access_users.normalize_email(email)',
                                              "email=access_users.normalize_email(email) or 'pessoa@exemplo.invalid'")]),
                 'candidata: entrou só com a senha, sem o e-mail'),
                ('apaga-sessao', dict(wsgi='\nimport sqlite3 as _ts\n_a = _ts.connect(str(DATA / "access.sqlite3"))\n'
                                           '_a.execute("DELETE FROM sessions")\n_a.commit()\n_a.close()\n'),
                 'sessões e aparelhos vigentes que sumiram entre as aberturas: ')):
            with self.subTest(mutacao=name):
                approved, report, _ = self.run_check(self.candidate('acesso-' + name, **mutation))
                self.assertFalse(approved)
                self.assertFalse(self.rule(report, 'acesso')['aprovada'])
                self.assertIn(expected, self.lines(report, 'acesso'))
                if name == 'apaga-sessao':
                    self.assertNotIn('sumiram entre as aberturas: 0', self.lines(report, 'acesso'))


@full_run
class FormAndGoalProbeTest(Base):
    """Antes da 4ª revisão: as mutações m02 (o formulário ignora o lançamento do turno, a duplicidade da #58 na ordem inversa) e
    m10 (meta mensal sem backup) aprovavam. As sondas do formulário e da meta mensal precisam reprovar as duas."""

    FORM_ANCHOR = 'self._same_day_entries(db, source, work_on, category=category)'

    def with_question(self):
        """Código com a pergunta do formulário (#58): esta árvore, se já tem a #58; senão, a ponta do PR #47, se estiver no clone."""
        if HAS_58:
            return REPO
        try:
            subprocess.run(['git', '-C', str(REPO), 'rev-parse', '--verify', 'origin/fix/turno-valor-fixo^{commit}'], check=True, capture_output=True)
        except subprocess.CalledProcessError:
            return None
        folder = self.tmp / 'candidata-47-formulario'
        if not folder.exists():
            versao_publicada.extract('origin/fix/turno-valor-fixo', folder)
        return folder if self.FORM_ANCHOR in (folder / 'domain.py').read_text() else None

    def mutate(self, source, name, replace):
        folder = self.tmp / ('candidata-' + name)
        if not folder.exists():
            copy_code(source, folder)
            for file, old, new in replace:
                text = (folder / file).read_text()
                self.assertEqual(text.count(old), 1, f'mutação {name} sem o trecho em {file}')
                (folder / file).write_text(text.replace(old, new))
        return folder

    def failed(self, report):
        return sorted(name for name, rule in report['regras'].items() if not rule['aprovada'])

    def test_form_after_the_shift_requires_the_question(self):
        # Com as mudanças da 3.6.0, que exigem a pergunta: sem a #58 (a main), o formulário lança de novo o trabalho do turno
        # encerrado, sem perguntar; o verificador reprova a gravação. Com a #58, aprova.
        for turno in ('fixo', 'hora-pago-parcial'):
            with self.subTest(turno=turno):
                _, report, text = self.run_check(self.current, turno=turno, mudancas=[self.changes])
                lines = self.lines(report, 'gravacao')
                self.assertIn('formulário e cartão do chat (mesmo cliente e dia; 1 turno(s) aberto(s) encerrado(s) antes, 1 já encerrado(s) e '
                              '2 trabalho(s) feito(s) sobre programado', lines)
                self.assertIn('14 sonda(s)', lines)
                self.assertRegex(lines, r'reversão[^|]*; 0 falharam')
                if HAS_58:
                    self.assert_only(report)
                    self.assertIn('0 sem a pergunta "É o mesmo trabalho?"', lines)
                else:
                    self.assert_only(report, 'gravacao', *(('turnos_abertos',) if turno == 'hora-pago-parcial' else ()))
                    self.assertRegex(lines, r'[1-9]\d* sem a pergunta "É o mesmo trabalho\?"')
                    self.assertRegex(lines, r'[1-9]\d* com resultado da candidata diferente do esperado')
                    self.assertRegex(lines, r'0 diferentes da publicada, [1-9]\d* sem comparação declarada')

    def test_m02_form_ignoring_the_shift_entry_fails(self):
        source = self.with_question()
        if source is None:
            self.skipTest('nem esta árvore nem a ponta do PR #47 (neste clone) têm a pergunta do formulário')
        mutated = self.mutate(source, 'm02', [('domain.py', self.FORM_ANCHOR,
                                               f"[r for r in {self.FORM_ANCHOR} if not r['shift_id']]")])
        for turno in ('fixo', 'hora', 'hora-pago-parcial'):
            with self.subTest(turno=turno):
                approved, report, _ = self.run_check(mutated, turno=turno, mudancas=[self.changes])
                self.assertFalse(approved)
                self.assertIn('gravacao', self.failed(report))
                self.assertEqual([r for r in self.failed(report) if r not in ('gravacao', 'regra_45')], [])
                lines = self.lines(report, 'gravacao')
                self.assertRegex(lines, r'[1-9] sem a pergunta "É o mesmo trabalho\?"|[1-9] sem o lançamento do turno entre os candidatos')
                # Sem a mutação, a mesma árvore erra menos (com o #47 pronto, nada: o teste da ponta do #47 confere a aprovação).
                _, reference, _ = self.run_check(source if source != REPO else self.current, turno=turno, mudancas=[self.changes])
                wrong = lambda found: int(re.search(r'(\d+) com resultado da candidata diferente do esperado', self.lines(found, 'gravacao')).group(1))
                self.assertGreater(wrong(report), wrong(reference))

    def test_m10_goal_without_backup_fails(self):
        # Sem depender do texto do código (a #59 mudou monthly_goals.py): a mutação entra em volta de Store.manage_monthly_goal.
        unblock = "_trava = _pasta.is_dir() and not _go.access(str(_pasta), _go.W_OK)\nif _trava:\n    _pasta.chmod(0o700)"
        relock = "if _trava:\n    _pasta.chmod(0o500)"
        for name, domain, expected in (
                # Meta sem backup: o backup feito some (também com a pasta sem escrita, a meta é aceita).
                ('m10', goal_wrapper(before=unblock, cleanup="for _f in (set(_pasta.glob('*')) if _pasta.is_dir() else set()) - _antes:\n    _f.unlink()\n" + relock),
                 ('1 sem exatamente um backup novo', '1 aceita(s) sem poder fazer backup', '1 com a meta ou os dados mudando sem backup')),
                # Backup vazio: o arquivo novo vira um banco sem os lançamentos.
                ('m10-backup-vazio', goal_wrapper(after="for _f in _novos:\n    _f.unlink()\n    _c = _gs.connect(str(_f))\n    _c.execute('CREATE TABLE vazio(x)')\n    _c.commit()\n    _c.close()"),
                 ('1 com backup sem integrity_check ok ou incompleto',)),
                # Falha de backup ignorada: com a pasta sem escrita, a meta é gravada assim mesmo.
                ('m10-ignora-falha', goal_wrapper(before=unblock, cleanup=relock),
                 ('1 aceita(s) sem poder fazer backup', '1 com a meta ou os dados mudando sem backup'))):
            with self.subTest(mutacao=name):
                approved, report, _ = self.run_check(self.candidate(name, domain=domain))
                self.assertFalse(approved)
                self.assert_only(report, 'gravacao')
                for line in expected:
                    self.assertIn(line, self.lines(report, 'gravacao'))
        _, report, _ = self.run_check(self.current)
        self.assertIn('meta mensal pela tela: 2 sonda(s); 0 sem o mês que a publicada oferece; 0 recusada(s)', self.lines(report, 'gravacao'))


@full_run
class OtherJobSameDayTest(Base):
    """Hospedagem, 26/12/2026: o verificador reprovou a 3.8.0 e a própria 3.7.0 publicada no cenário C (dois trabalhos do mesmo
    cliente e dia, o do turno recebido e outro programado lançado com "Não"), porque somava os dois na sonda do formulário. Pela
    decisão 3 da #58, o "Sim" vale só para o trabalho escolhido; o outro não pode mudar."""

    ANCHOR = "            chosen=next((row for row in candidates if row['id']==a.get('same_job_entry')),None)\n"
    # Mutante da aplicação: o "Sim" sobre o lançamento já recebido paga o programado do outro trabalho.
    MUTANT = ANCHOR + ("            if chosen and chosen['status']=='received': "
                       "chosen=next((row for row in candidates if row['status'] in ('pending','scheduled')),chosen)\n")

    def check(self, candidate):
        return self.run_check(candidate, day='2026-12-26', hora='16:55', turno='C')

    def test_scenario_c_is_approved_for_the_candidate_and_the_published(self):
        for name, candidate in (('candidata', self.current), ('publicada', self.code)):
            with self.subTest(candidata=name):
                approved, report, _ = self.check(candidate)
                self.assert_only(report)
                self.assertTrue(approved)
                lines = self.lines(report, 'gravacao')
                self.assertIn('1 já encerrado(s)', lines)
                for problem in ('com a soma mudando no "Sim"', 'com o lançamento escolhido no "Sim" diferente do esperado',
                                'com outro lançamento mudando'):
                    self.assertIn(' 0 ' + problem, lines)

    def test_yes_paying_the_other_job_fails(self):
        mutated = self.candidate('outro-trabalho', replace=(('operations.py', self.ANCHOR, self.MUTANT),))
        approved, report, _ = self.check(mutated)
        self.assertFalse(approved)
        self.assert_only(report, 'gravacao')
        self.assertRegex(self.lines(report, 'gravacao'), r'formulário e cartão do chat[^|]*; [1-9]\d* com outro lançamento mudando')


@full_run
class DecisionMutationTest(Base):
    """4ª revisão: as decisões do dono de 25/12 (#58) erradas por um centavo, ou com um campo trocado, aprovavam. Cada mutação entra
    por um trecho independente de como a versão grava (after_write) e precisa aumentar o problema que ela causa, na base em que o
    caso existe. A referência é a mesma árvore sem a mutação (com a #58: esta árvore, se já tem; senão, a ponta do PR #47)."""

    SIM = "_p.get('kind') == 'payment' and _k.get('same_job') is True"
    NAO = "_p.get('kind') == 'payment' and _k.get('same_job') is False"
    CASES = (
        # (nome, quando, código, base, regra, contador que tem de subir)
        ('mutA-sim-nao-recebe', SIM, "_db.execute(\"UPDATE ledger SET status='pending', received_on=NULL WHERE id=?\", (_k.get('same_job_entry'),))",
         'fixo', 'gravacao', r'(\d+) com o lançamento escolhido no "Sim" diferente do esperado'),
        ('d3-sim-recebido-em-outro-mes', SIM, "_db.execute(\"UPDATE ledger SET received_on=date(received_on,'-40 days') WHERE id=?\", (_k.get('same_job_entry'),))",
         'fixo', 'gravacao', r'(\d+) com o lançamento escolhido no "Sim" diferente do esperado'),
        ('mutB-nao-recebido-no-dia-do-trabalho', NAO, "_db.executemany(\"UPDATE ledger SET received_on=(SELECT work_on FROM job_dates WHERE entry_id=ledger.id) WHERE id=?\", [(i,) for i in _novos])",
         'fixo', 'gravacao', r'(\d+) sem exatamente um lançamento novo certo no "Não"'),
        ('d3c-nao-como-salario', NAO, "_db.executemany(\"UPDATE meta SET value='salary' WHERE key=?\", [('income_category:' + i,) for i in _novos])",
         'fixo', 'gravacao', r'(\d+) sem exatamente um lançamento novo certo no "Não"'),
        ('d1b-restante-um-centavo-a-menos', SIM, "_db.executemany(\"UPDATE ledger SET amount_cents=amount_cents-1 WHERE id=? AND status='pending'\", [(i,) for i in _novos])",
         'hora', 'gravacao', r'(\d+) com a soma mudando no "Sim"'),
        ('d2b-programado-a-receber-um-centavo-a-menos', "_p.get('kind') == 'pending' and _k.get('same_job') is True",
         "_db.execute('UPDATE ledger SET amount_cents=amount_cents-1 WHERE id=?', (_k.get('same_job_entry'),))",
         'hora', 'gravacao', r'(\d+) com o lançamento escolhido no "Sim" diferente do esperado'),
        ('d4-valor-maior-um-centavo-a-menos', SIM + " and _antes.get(_k.get('same_job_entry'), (0,))[0] < _db.execute('SELECT amount_cents FROM ledger WHERE id=?', (_k.get('same_job_entry'),)).fetchone()[0]",
         "_db.execute('UPDATE ledger SET amount_cents=amount_cents-1 WHERE id=?', (_k.get('same_job_entry'),))",
         'hora', 'gravacao', r'(\d+) com o lançamento escolhido no "Sim" diferente do esperado'),
        ('d1d-diferenca-prevista-30-dias-depois', "_p.get('kind') == 'close' and _k.get('same_job') is True",
         "_db.executemany(\"UPDATE ledger SET due_on=date(due_on,'+30 days') WHERE id=?\", [(i,) for i in _novos])",
         'hora-pago-parcial', 'turnos_abertos', r'(\d+) com data prevista, tipo, forma ou recebimento do lançamento novo diferentes'),
        ('d5-lancado-antes-diferenca-um-centavo-a-menos', "_p.get('kind') == 'close'",
         "_db.executemany(\"UPDATE ledger SET amount_cents=amount_cents-1 WHERE id=? AND status='pending'\", [(i,) for i in _novos])",
         'hora-lancado-antes', 'turnos_abertos', r'(\d+) com valor, horas ou comissão diferentes do calculado'),
        ('d6a-comanda-tardia-um-centavo-a-menos', "_p.get('kind') == 'tickets' and _p.get('shift_id')",
         "_db.executemany('UPDATE ledger SET amount_cents=amount_cents-1 WHERE id=?', [(i,) for i, v in _db.execute('SELECT id,amount_cents FROM ledger').fetchall() if i in _novos or (i in _antes and _antes[i][0] != v)])",
         'hora', 'gravacao', r'(\d+) com a soma do trabalho diferente do total do turno'),
        ('d6b-comanda-tardia-sem-vinculo', "_p.get('kind') == 'tickets' and _p.get('shift_id')",
         "_db.executemany('DELETE FROM job_dates WHERE entry_id=?', [(i,) for i in _novos])",
         'hora', 'gravacao', r'(\d+) com a soma do trabalho diferente do total do turno'),
        ('d7-recebi-outro-valor-restante-um-centavo-a-menos', "_p.get('kind') == 'acao:receive' and _p.get('amount') is not None",
         "_db.executemany('UPDATE ledger SET amount_cents=amount_cents-1 WHERE id=?', [(i,) for i in _novos])",
         'hora', 'gravacao', r'(\d+) com o recebimento de outro valor errado'),
        # Decisão 8: o parcial pelo chat igual à tela; o restante 1 centavo menor.
        ('d8-parcial-pelo-chat-um-centavo-a-menos', "_p.get('kind') == 'receive' and _p.get('amounts')",
         "_db.executemany('UPDATE ledger SET amount_cents=amount_cents-1 WHERE id=?', [(i,) for i in _novos])",
         'fixo', 'gravacao', r'(\d+) com resultado da candidata diferente do esperado'),
        # Decisão 9: cancelada a base depois do encerramento, nada é recriado; aqui, 1 centavo volta para o a receber do turno.
        ('d9-base-cancelada-volta-um-centavo', "_p.get('kind') == 'acao:cancel'",
         "_db.execute(\"UPDATE ledger SET amount_cents=amount_cents+1 WHERE status='pending' AND shift_id IS NOT NULL\")",
         'hora-lancado-antes', 'gravacao', r'(\d+) com a soma do trabalho diferente do total do turno'),
        # Regra 1 do coordenador do #47 (decisões 1, 4 e 5): o restante nasce na linha em que o pagamento para, com a previsão dela;
        # aqui, com um dia a mais.
        ('restante-com-outra-previsao', "_p.get('kind') == 'acao:receive' and _p.get('amount') is not None",
         "_db.executemany(\"UPDATE ledger SET due_on=date(due_on,'+1 day') WHERE id=?\", [(i,) for i in _novos])",
         'hora', 'gravacao', r'(\d+) com o recebimento de outro valor errado'),
        # Regra 2: a conta única baixa o a receber quando a soma passa do turno; aqui, cancelada a comanda, 1 centavo fica a mais.
        ('conta-unica-nao-baixa-um-centavo', "_p.get('kind') == 'ticket_delete'",
         "_db.execute(\"UPDATE ledger SET amount_cents=amount_cents+1 WHERE id=(SELECT l.id FROM ledger l LEFT JOIN entry_versions v ON v.entry_id=l.id \"\n"
         "            \"WHERE l.status='pending' AND v.status_override IS NULL AND l.source=(SELECT s.source FROM shifts s JOIN tickets t ON t.shift_id=s.id \"\n"
         "            \"WHERE t.id=?) ORDER BY l.created_at DESC LIMIT 1)\", (_p.get('ticket_id'),))",
         'hora', 'gravacao', r'(\d+) com a soma do trabalho diferente do total do turno'),
        # Decisão 11: o recebido cancelado volta a receber; aqui, 1 centavo a menos.
        ('d11-recebido-cancelado-volta-um-centavo-a-menos', "_p.get('kind') == 'acao:cancel' and _antes.get(_p.get('id'), (0, ''))[1] == 'received'",
         "_db.executemany('UPDATE ledger SET amount_cents=amount_cents-1 WHERE id=?', [(i,) for i, v in _db.execute(\"SELECT id,amount_cents FROM ledger WHERE status='pending'\").fetchall() if i in _novos or (i in _antes and _antes[i][0] < v)])",
         'hora', 'gravacao', r'(\d+) com a soma do trabalho diferente do total do turno'),
        # Datas: o que volta a receber fica com a previsão do lançamento cancelado; aqui, um dia depois.
        ('volta-com-outra-previsao', "_p.get('kind') == 'acao:cancel' and _antes.get(_p.get('id'), (0, ''))[1] == 'received'",
         "_db.executemany(\"UPDATE ledger SET due_on=date(due_on,'+1 day') WHERE id=?\", [(i,) for i, v in _db.execute(\"SELECT id,amount_cents FROM ledger WHERE status='pending'\").fetchall() if i in _novos or (i in _antes and _antes[i][0] < v)])",
         'hora', 'gravacao', r'(\d+) com a previsão errada no que volta a receber'),
        # Datas, nível 2: o recebido sem previsão, cancelado, volta com a previsão de outro lançamento do trabalho; aqui, com hoje.
        ('volta-nivel-2-trocado-por-hoje', "_p.get('kind') == 'acao:cancel' and _antes.get(_p.get('id'), (0, ''))[1] == 'received' "
                                           "and _db.execute('SELECT due_on FROM ledger WHERE id=?', (_p.get('id'),)).fetchone()[0] is None",
         "_db.executemany('UPDATE ledger SET due_on=? WHERE id=?', [(_hoje, i) for i, v in _db.execute(\"SELECT id,amount_cents FROM ledger WHERE status='pending'\").fetchall() if i in _novos or (i in _antes and _antes[i][0] < v)])",
         'hora-pago-parcial', 'gravacao', r'(\d+) com a previsão errada no que volta a receber'),
        # Decisões 10 e 11 sem refazer a conta: o recebido cancelado não volta a receber (o resto da conta fica como estava).
        ('d10-recebido-cancelado-nao-volta', "_p.get('kind') == 'acao:cancel' and _antes.get(_p.get('id'), (0, ''))[1] == 'received'",
         "for _i, _v in _db.execute('SELECT id,amount_cents FROM ledger').fetchall():\n"
         "    if _i in _novos:\n"
         "        _db.execute(\"INSERT INTO entry_versions VALUES(?,1,1,'cancelled') ON CONFLICT(entry_id) DO UPDATE SET status_override='cancelled'\", (_i,))\n"
         "    elif _i in _antes and _antes[_i][0] != _v and _i != _p.get('id'):\n"
         "        _db.execute('UPDATE ledger SET amount_cents=? WHERE id=?', (_antes[_i][0], _i))\n"
         "for _i, _o in _db.execute('SELECT entry_id,status_override FROM entry_versions').fetchall():\n"
         "    if _o == 'cancelled' and _i in _antes and _antes[_i][1] != 'cancelled' and _i != _p.get('id'):\n"
         "        _db.execute('UPDATE entry_versions SET status_override=NULL WHERE entry_id=?', (_i,))",
         'hora', 'gravacao', r'(\d+) com a soma do trabalho diferente do total do turno'),
        # Valor corrigido sem refazer a conta: os outros lançamentos do trabalho ficam como estavam.
        ('editar-nao-refaz-a-conta', "_p.get('kind') == 'acao:edit'",
         "for _i, _v in _db.execute('SELECT id,amount_cents FROM ledger').fetchall():\n"
         "    if _i in _novos:\n"
         "        _db.execute(\"INSERT INTO entry_versions VALUES(?,1,1,'cancelled') ON CONFLICT(entry_id) DO UPDATE SET status_override='cancelled'\", (_i,))\n"
         "    elif _i in _antes and _antes[_i][0] != _v and _i != _p.get('id'):\n"
         "        _db.execute('UPDATE ledger SET amount_cents=? WHERE id=?', (_antes[_i][0], _i))\n"
         "for _i, _o in _db.execute('SELECT entry_id,status_override FROM entry_versions').fetchall():\n"
         "    if _o == 'cancelled' and _i in _antes and _antes[_i][1] != 'cancelled' and _i != _p.get('id'):\n"
         "        _db.execute('UPDATE entry_versions SET status_override=NULL WHERE entry_id=?', (_i,))",
         'hora-pago-parcial', 'gravacao', r'(\d+) com a soma do trabalho diferente do total do turno'),
        # Corrigido o recebido de uma base paga em parte, o trabalho passa do turno (1 centavo a mais no a receber).
        ('corrigir-recebido-passa-do-turno', "_p.get('kind') == 'acao:edit'",
         "_db.execute(\"UPDATE ledger SET amount_cents=amount_cents+1 WHERE status='pending' AND shift_id IS NOT NULL\")",
         'hora-lancado-antes', 'gravacao', r'(\d+) com a soma do trabalho diferente do total do turno'),
        # Turno antigo (ou qualquer turno): o que o dono cancelou sem estar recebido volta pela comanda seguinte.
        ('cancelado-volta-pela-comanda', "_p.get('kind') == 'tickets' and _p.get('shift_id')",
         "_db.execute(\"UPDATE ledger SET amount_cents=amount_cents+(SELECT COALESCE(SUM(l.amount_cents),0) FROM ledger l JOIN entry_versions v ON v.entry_id=l.id \"\n"
         "            \"WHERE v.status_override='cancelled' AND l.received_on IS NULL AND l.source=(SELECT source FROM shifts WHERE id=?)) \"\n"
         "            \"WHERE id=(SELECT l.id FROM ledger l LEFT JOIN entry_versions v ON v.entry_id=l.id WHERE l.status='pending' AND v.status_override IS NULL \"\n"
         "            \"AND l.source=(SELECT source FROM shifts WHERE id=?) ORDER BY l.created_at DESC LIMIT 1)\", (_p['shift_id'], _p['shift_id']))",
         'fixo', 'gravacao', r'(\d+) com a soma do trabalho diferente do total do turno'),
        # Projeto nunca vira freelance: o restante do parcial de uma linha de projeto gravado como freelance.
        ('projeto-vira-freelance', "_p.get('kind') == 'acao:receive' and _p.get('amount') is not None",
         "_db.executemany(\"UPDATE meta SET value='freelance' WHERE key=?\", [('income_category:' + i,) for i in _novos])",
         'fixo', 'gravacao', r'(\d+) com resultado da candidata diferente do esperado'),
        # Contador de projeto (defeito alto da 5ª bateria do #47): o recebido cancelado volta a receber como freelance.
        ('volta-como-freelance', "_p.get('kind') == 'acao:cancel' and _antes.get(_p.get('id'), (0, ''))[1] == 'received'",
         "_db.executemany(\"INSERT INTO meta VALUES(?, 'freelance') ON CONFLICT(key) DO UPDATE SET value='freelance'\", [('income_category:' + i,) for i, v in _db.execute(\"SELECT id,amount_cents FROM ledger WHERE status='pending'\").fetchall() if i in _novos or (i in _antes and _antes[i][0] < v)])",
         'projeto-aberto', 'gravacao', r'(\d+) com tipo de renda errado'),
        # A correção explícita do dono para cima num a receber que não é a base é mantida; aqui, a conta a desfaz.
        ('conta-desfaz-correcao-do-dono', "_p.get('kind') == 'acao:edit' and _p.get('id') in _antes and _antes[_p['id']][1] in ('pending', 'scheduled')",
         "_db.execute('UPDATE ledger SET amount_cents=? WHERE id=? AND amount_cents>?', (_antes[_p['id']][0], _p['id'], _antes[_p['id']][0]))",
         'projeto-aberto', 'gravacao', r'(\d+) com a soma do trabalho diferente do total do turno'),
        ('desfazer-ressuscita', "_p.get('kind') == 'acao:undo'",
         "_db.executemany('UPDATE entry_versions SET status_override=NULL WHERE entry_id=?', [(i,) for i, v in _db.execute(\"SELECT entry_id,status_override FROM entry_versions\").fetchall() if i in _antes and _antes[i][1] != 'cancelled' and v == 'cancelled'])",
         'hora', 'gravacao', r'(\d+) com o Desfazer sem voltar ao estado de antes'),
    )

    def source(self):
        if HAS_58:
            return REPO
        try:
            subprocess.run(['git', '-C', str(REPO), 'rev-parse', '--verify', 'origin/fix/turno-valor-fixo^{commit}'], check=True, capture_output=True)
        except subprocess.CalledProcessError:
            self.skipTest('nem esta árvore nem o clone têm a #58 (a ponta do PR #47)')
        folder = self.tmp / 'candidata-47-decisoes'
        if not folder.exists():
            versao_publicada.extract('origin/fix/turno-valor-fixo', folder)
        if 'SameJobQuestion' not in (folder / 'domain.py').read_text():
            self.skipTest('a ponta do PR #47 ainda não tem a #58')
        return folder

    def count(self, report, rule, pattern):
        found = re.search(pattern, self.lines(report, rule))
        self.assertIsNotNone(found, f'{rule}: linha não encontrada ({pattern})')
        return int(found.group(1))

    def test_each_decision_off_by_one_cent_fails(self):
        source = self.source()
        reference = {}
        for name, when, code, turno, rule, pattern in self.CASES:
            with self.subTest(mutacao=name):
                if turno not in reference:
                    reference[turno] = self.run_check(source, turno=turno, mudancas=[CHANGES_36])[1]
                folder = self.tmp / ('candidata-' + name)
                if not folder.exists():
                    copy_code(source, folder)
                    with (folder / 'domain.py').open('a') as domain:
                        domain.write(after_write(when, code))
                approved, report, _ = self.run_check(folder, turno=turno, mudancas=[CHANGES_36])
                self.assertFalse(approved)
                self.assertFalse(self.rule(report, rule)['aprovada'])
                before, after = self.count(reference[turno], rule, pattern), self.count(report, rule, pattern)
                if before:
                    # A referência já erra aqui (a ponta do #47 ainda sem a decisão): a mutação não pode esconder o erro. Com o #47
                    # pronto, a referência fica em 0 e a mutação tem de fazer o contador subir.
                    self.assertGreaterEqual(after, before, self.lines(report, rule))
                else:
                    self.assertGreater(after, before, self.lines(report, rule))

    def test_goal_backup_made_after_the_goal_fails(self):
        # 4ª revisão: o backup "antes da meta" refeito depois de gravá-la (já com a meta nova) aprovava. Sem depender do código.
        folder = self.candidate('mutC', domain=goal_wrapper(after="for _f in _novos:\n    with _gs.connect(self.db_path) as _o, _gs.connect(str(_f)) as _d:\n        _o.backup(_d)"))
        approved, report, _ = self.run_check(folder)
        self.assertFalse(approved)
        self.assertIn('1 com o backup feito depois (já com a meta nova)', self.lines(report, 'gravacao'))

    def test_no_month_for_the_goal_is_not_a_candidate_defect(self):
        # 4ª revisão: com a meta geral vencida, a tela não oferece mês para a meta mensal, nem na publicada; isso não reprova (antes,
        # bloqueava qualquer deploy), mas a saída diz que essa sonda ficou sem verificação.
        _, report, _ = self.run_check(self.current, day='2027-01-05')
        self.assertIn('SEM VERIFICAÇÃO em 2', self.lines(report, 'gravacao'))
        self.assertNotIn('2 sem o mês que a publicada oferece', self.lines(report, 'gravacao'))


@full_run
class CommandLineTest(Base):
    def cli(self, *extra, cwd=None, candidate=None):
        # As mudanças da 3.6.0, como na hospedagem (a candidata com a #58 pergunta no formulário, e isso só passa declarado).
        changes = [] if '--mudancas-aprovadas' in extra else ['--mudancas-aprovadas', str(self.changes), '--versao',
                                                              json.loads(Path(self.changes).read_text())['versao']]
        args = ['--dados', str(self.base()), '--publicada', str(self.code), '--candidata', str(candidate or self.current),
                '--dia', base_dono.HOJE, '--hora', '12:00', *changes, *extra]
        output = io.StringIO()
        previous = os.getcwd()
        try:
            if cwd:
                os.chdir(cwd)
            with redirect_stdout(output):
                code = homologar.main(args)
        finally:
            os.chdir(previous)
        return code, output.getvalue()

    def test_exit_codes(self):
        work = self.tmp / 'trabalho-cli'
        work.mkdir()
        self.assertEqual(self.cli('--trabalho', str(work))[0], 0 if HAS_45 else 1)
        broken = self.candidate('valor-cli', wsgi=on_open(f'UPDATE ledger SET amount_cents=amount_cents+1 WHERE id={FIRST_SCHEDULED}'))
        self.assertEqual(self.cli('--trabalho', str(work), candidate=broken)[0], 1)
        code, text = self.cli('--trabalho', str(work), candidate=self.tmp / 'nao-existe')
        self.assertEqual(code, 1)
        self.assertIn('Nenhuma cópia do banco tinha sido feita.', text)
        self.assertEqual(list(work.iterdir()), [])

    def test_relative_work_folder(self):
        # Achado 20: --trabalho relativo (Python antes de 3.12 não resolvia o caminho do filho).
        (self.tmp / 'relativo').mkdir()
        code, text = self.cli('--trabalho', 'relativo', cwd=self.tmp)
        self.assertEqual(code, 0 if HAS_45 else 1, text)
        self.assertNotIn('não subiu', text)
        self.assertEqual(list((self.tmp / 'relativo').iterdir()), [])

    def test_not_enough_disk_space_is_not_a_candidate_defect(self):
        # Achado 23: falta de espaço tem mensagem própria e nada é testado.
        work = self.tmp / 'trabalho-disco'
        work.mkdir()
        usage = namedtuple('usage', 'total used free')
        with patch.object(homologar.shutil, 'disk_usage', return_value=usage(10 ** 9, 10 ** 9 - 1024, 1024)):
            code, text = self.cli('--trabalho', str(work))
        self.assertEqual(code, 1)
        self.assertIn('Espaço livre insuficiente', text)
        self.assertIn('Nada foi testado', text)
        self.assertEqual(list(work.iterdir()), [])

    def test_disk_full_while_copying_has_its_own_message(self):
        # Achado 8 (2ª rodada): disco cheio na própria cópia do banco.
        work = self.tmp / 'trabalho-disco-cheio'
        work.mkdir()
        self.base()

        def full(source, target):
            raise sqlite3.OperationalError('database or disk is full')

        with patch.object(homologar, 'backup_database', side_effect=full):
            code, text = self.cli('--trabalho', str(work))
        self.assertEqual(code, 1)
        self.assertIn('Faltou espaço em disco', text)
        self.assertIn('não é um defeito da candidata', text)
        self.assertNotIn('OperationalError', text)
        self.assertEqual(list(work.iterdir()), [])

    def test_child_arguments_go_through_a_private_file(self):
        # Achado 22: nada das sondas na linha de comando do filho; o arquivo é 0600.
        seen = []
        real = subprocess.Popen

        def spy(command, *args, **kwargs):
            if homologar.CHILD in command:
                path = Path(command[-1])
                seen.append((list(command), oct(path.stat().st_mode & 0o777), len(path.read_text())))
            return real(command, *args, **kwargs)

        work = self.tmp / 'trabalho-args'
        work.mkdir()
        self.base()  # criada antes: só os filhos do verificador passam pelo espião
        with patch.object(homologar.subprocess, 'Popen', side_effect=spy):
            self.cli('--trabalho', str(work))
        self.assertTrue(seen)
        for command, mode, size in seen:
            self.assertEqual(mode, '0o600')
            self.assertLess(len(command[-1]), 400)
            self.assertNotIn('sondas', ' '.join(command[5:]))
        self.assertTrue(any(size > 1000 for _, _, size in seen), 'as sondas foram pelo arquivo')


@full_run
class ProcessTest(Base):
    """O verificador como processo: sinais, filho órfão e cópias antigas (achados 11 e 21)."""

    def start(self, work, candidate):
        args = [sys.executable, str(REPO / 'scripts' / 'homologar.py'), '--dados', str(self.base()), '--publicada', str(self.code),
                '--candidata', str(candidate), '--dia', base_dono.HOJE, '--hora', '12:00', '--trabalho', str(work)]
        return subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)

    def wait_for_child(self, work, limit=60):
        end = time.monotonic() + limit
        while time.monotonic() < end:
            if self.children(work):
                return True
            time.sleep(0.1)
        return False

    def children(self, work):
        found = subprocess.run(['pgrep', '-f', str(work) + '/' + homologar.PREFIX], capture_output=True, text=True).stdout.split()
        return [pid for pid in found if pid.isdigit()]

    def test_second_signal_during_cleanup_still_removes_the_copy(self):
        work = self.tmp / 'trabalho-sinal'
        work.mkdir()
        slow = self.candidate('sinal', wsgi='\nimport time as _t\n_t.sleep(30)\n')
        # Segundo sinal logo depois do primeiro (sem espera) e repetido; várias vezes cada par (achado 7 da 2ª rodada).
        pairs = ((signal.SIGINT, signal.SIGINT), (signal.SIGTERM, signal.SIGHUP), (signal.SIGHUP, signal.SIGINT), (signal.SIGTERM, signal.SIGTERM))
        for first, second in pairs:
            for attempt in range(3):
                with self.subTest(sinais=(first.name, second.name), vez=attempt):
                    process = self.start(work, slow)
                    self.assertTrue(self.wait_for_child(work), 'o filho não começou')
                    os.kill(process.pid, first)
                    for _ in range(20):
                        try:
                            os.kill(process.pid, second)
                        except ProcessLookupError:
                            break
                        time.sleep(0.002)
                    out, err = process.communicate(timeout=60)
                    self.assertEqual(process.returncode, 1)
                    # 3ª revisão, achado 12: nada de "Signal ... ignored due to race condition" no console.
                    self.assertNotIn('Traceback', err)
                    self.assertEqual(list(work.iterdir()), [], 'a cópia ficou no disco')
                    self.assertIn('A cópia temporária foi apagada.', out)
                    # Achado 10: o verificador espera o filho morrer antes de sair.
                    self.assertEqual(self.children(work), [], 'ficou um filho vivo depois do fim do verificador')

    def test_dead_verifier_leaves_no_orphan_and_the_next_run_removes_its_copy(self):
        work = self.tmp / 'trabalho-morto'
        work.mkdir()
        process = self.start(work, self.candidate('morto', wsgi='\nimport time as _t\n_t.sleep(30)\n'))
        self.assertTrue(self.wait_for_child(work))
        process.kill()
        process.wait()
        end = time.monotonic() + 10
        while self.children(work) and time.monotonic() < end:
            time.sleep(0.2)
        self.assertEqual(self.children(work), [], 'o filho continuou vivo depois do verificador')
        left = [p.name for p in work.iterdir()]
        self.assertEqual(len(left), 1, 'a execução morta deixa a cópia (SIGKILL não deixa apagar)')
        output = io.StringIO()
        with redirect_stdout(output):
            homologar.homologar(self.base(), self.code, self.current, dia=base_dono.HOJE, hora='12:00', trabalho=work)
        self.assertIn('Aviso: 1 cópia(s) deixada(s) por uma homologação interrompida foram apagadas', output.getvalue())
        self.assertEqual(list(work.iterdir()), [])


class FixtureTest(unittest.TestCase):
    """Achado 19: a base nasce com qualquer "hoje" e uma falha não deixa banco parcial."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix='teste-base-dono-'))
        cls.addClassCleanup(shutil.rmtree, cls.tmp, True)
        cls.code = cls.tmp / 'codigo'
        versao_publicada.extract(versao_publicada.BASE_COMMIT, cls.code)

    def test_any_today(self):
        for day in ('2026-11-30', '2026-12-01', '2026-12-14', '2027-01-02', '2027-03-01'):
            with self.subTest(hoje=day):
                self.assertEqual(base_dono.criar(self.code, self.tmp / ('dados-' + day), hoje=day)['lancamentos'], 16)

    def test_failure_leaves_nothing(self):
        broken = self.tmp / 'codigo-quebrado'
        shutil.copytree(self.code, broken)
        with (broken / 'domain.py').open('a') as code:
            code.write('\nStore.add_workplace = lambda self, a: (_ for _ in ()).throw(ValueError("quebrado"))\n')
        target = self.tmp / 'dados-quebrados'
        with self.assertRaises(SystemExit):
            base_dono.criar(broken, target)
        self.assertFalse(target.exists())
        self.assertEqual([p.name for p in self.tmp.iterdir() if p.name.startswith('.base-parcial-')], [])


class ProbeRuleTest(unittest.TestCase):
    """Conferências próprias das sondas do formulário, da meta mensal e dos cenários do turno, com respostas montadas à mão."""

    DAY = '2026-12-24'
    ASKED = ({'candidatos': 1, 'sim': True, 'refeita': False},)

    def row(self, valor, situacao, turno=None, trabalho='2026-12-24', **extra):
        return {'valor': valor, 'prevista': '2026-12-31', 'tipo': 'freelance', 'forma': ['fixed', 25000, None], 'situacao': situacao,
                'recebido_em': None, 'trabalho': trabalho, 'turno': turno, **extra}

    def form(self, resposta, depois, perguntas=ASKED, variante='igual', valor=5000, antes=None):
        antes = antes or {'t': self.row(5000, 'pending', 's1'), 'o': self.row(1000, 'received', recebido_em='2026-12-20')}
        probe = {'tipo': 'formulario', 'resposta': resposta, 'variante': variante, 'turno': 's1', 'dia': self.DAY, 'aberto': True,
                 'modo_cliente': 'fixed', 'origem': 'Cliente'}
        facts = lambda rows: {'lancamentos': rows, 'agenda': {}, 'turnos': {}, 'origens': {i: 'Cliente' for i in rows}}
        answer = {'aceito': True, 'status': 200, 'perguntas': list(perguntas), 'antes': facts(antes),
                  'depois': facts(depois), 'encerrou': 200, 'titular': True, 'aplicavel': True,
                  'valor': valor, 'data': self.DAY, 'alvo': 't'}
        return probe, answer

    def approved(self):
        return homologar.Approved([{'id': 'x', 'tipo': 'formulario.pergunta_mesmo_trabalho'}])

    def received(self, valor=5000, day=DAY, **extra):
        return dict(self.row(valor, 'received', 's1'), recebido_em=day, **extra)

    def test_form_yes_receives_the_shift_entry_on_the_informed_day(self):
        other = self.row(1000, 'received', recebido_em='2026-12-20')
        approved = self.approved()
        probe, answer = self.form('sim', {'t': self.received(), 'o': other})
        self.assertFalse(any(homologar.form_problems(probe, answer, approved).values()))
        self.assertEqual(approved.count, {'x': 1})
        problems = homologar.form_problems(*self.form('sim', {'t': self.received(), 'o': other, 'n': self.row(5000, 'received')}), approved)
        self.assertEqual((problems['duplicado'], problems['soma_mudou']), (1, 1))
        self.assertEqual(homologar.form_problems(*self.form('sim', {'t': self.received(), 'o': other}, ()), approved)['sem_pergunta'], 1)
        # 4ª revisão: "Sim" que não recebe (mutA), recebido em outro dia (d3) ou com o tipo trocado.
        for name, later in (('nao-recebe', self.row(5000, 'pending', 's1')), ('outro-dia', self.received(day='2026-11-14')),
                            ('tipo', self.received(tipo='salary'))):
            with self.subTest(caso=name):
                self.assertEqual(homologar.form_problems(*self.form('sim', {'t': later, 'o': other}), approved)['sim_errado'], 1)
        # Sem a mudança declarada, a pergunta não é exigida (a comparação com a publicada decide) e, se aparece, não está aprovada.
        self.assertEqual(homologar.form_problems(*self.form('sim', {'t': self.received(), 'o': other}), homologar.Approved())['pergunta_nao_declarada'], 1)

    def test_form_no_creates_exactly_one_received_entry_with_its_fields(self):
        approved = self.approved()
        before = {'t': self.row(5000, 'pending', 's1'), 'o': self.row(1000, 'received', recebido_em='2026-12-20')}
        no = ({'candidatos': 1, 'sim': False, 'refeita': False},)
        good = dict(self.row(5000, 'received'), recebido_em=self.DAY, prevista=None)
        self.assertFalse(any(homologar.form_problems(*self.form('nao', dict(before, n=good), no), approved).values()))
        for name, new in (('valor', dict(good, valor=4900)), ('dia-do-recebimento', dict(good, recebido_em='2026-12-23')),
                          ('tipo', dict(good, tipo='salary')), ('prevista', dict(good, prevista='2026-12-31')), ('forma', dict(good, forma=['hourly', 2200, None]))):
            with self.subTest(campo=name):
                self.assertEqual(homologar.form_problems(*self.form('nao', dict(before, n=new), no), approved)['novo_errado'], 1)
        changed = dict(before, t=self.row(5000, 'cancelled', 's1'), n=good)
        self.assertEqual(homologar.form_problems(*self.form('nao', changed, no), approved)['outro_mudou'], 1)

    def test_form_partial_greater_and_work_done_follow_the_decisions(self):
        approved = self.approved()
        other = self.row(1000, 'received', recebido_em='2026-12-20')
        rest = dict(self.row(1000, 'pending'), forma=None)
        # Decisão 1: R$ 40 de R$ 50 recebidos; R$ 10 continuam a receber, com a mesma data prevista e o mesmo dia.
        probe, answer = self.form('sim', {'t': self.received(4000), 'o': other, 'r': rest}, variante='menor', valor=4000)
        self.assertFalse(any(homologar.form_problems(probe, answer, approved).values()))
        for name, wrong, key in (('um-centavo', dict(rest, valor=999), 'soma_mudou'), ('prevista', dict(rest, prevista='2027-01-30'), 'restante_errado'),
                                 ('dia', dict(rest, trabalho=None), 'soma_mudou')):
            with self.subTest(restante=name):
                problems = homologar.form_problems(*self.form('sim', {'t': self.received(4000), 'o': other, 'r': wrong}, variante='menor', valor=4000), approved)
                self.assertEqual(problems[key], 1)
        # Decisão 4: R$ 60 sobre R$ 50: recebido com o que entrou, nada novo.
        probe, answer = self.form('sim', {'t': self.received(6000), 'o': other}, variante='maior', valor=6000)
        self.assertFalse(any(homologar.form_problems(probe, answer, approved).values()))
        self.assertEqual(homologar.form_problems(*self.form('sim', {'t': self.received(5999), 'o': other}, variante='maior', valor=6000), approved)['sim_errado'], 1)
        # Decisão 2: trabalho feito sobre o programado: a receber, mesmo valor e mesma data prevista.
        scheduled = {'t': self.row(5000, 'scheduled'), 'o': other}
        probe, answer = self.form('sim', {'t': self.row(5000, 'pending'), 'o': other}, variante='programado', antes=scheduled)
        self.assertFalse(any(homologar.form_problems(probe, answer, approved).values()))
        probe, answer = self.form('sim', {'t': self.row(4999, 'pending'), 'o': other}, variante='programado', antes=scheduled)
        self.assertEqual(homologar.form_problems(probe, answer, approved)['sim_errado'], 1)

    def test_form_yes_counts_only_the_chosen_job(self):
        """Hospedagem, 26/12/2026 (cenário C): o turno fixo encerrado com "Sim" e recebido inteiro (R$ 250) e, pelo chat, outro
        trabalho programado do mesmo cliente e dia (R$ 200) lançado com "Não". O "Sim" sobre o lançamento do turno não paga o
        programado (decisão 3: o dono escolhe qual é o mesmo trabalho); o verificador somava os dois e reprovava a aplicação certa."""
        approved = self.approved()
        shift = self.received(25000, day='2026-12-26')
        other_job = self.row(20000, 'scheduled', prevista='2027-01-05')
        before = {'t': shift, 'p': other_job}
        probe, answer = self.form('sim', dict(before), valor=25000, antes=dict(before))
        self.assertFalse(any(homologar.form_problems(probe, answer, approved).values()))
        # Mutante da aplicação: o "Sim" no recebido paga o programado do outro trabalho.
        for name, paid in (('valor-informado', dict(other_job, valor=25000, situacao='received', recebido_em=self.DAY, prevista=None)),
                           ('valor-do-programado', dict(other_job, situacao='received', recebido_em=self.DAY))):
            with self.subTest(mutante=name):
                problems = homologar.form_problems(*self.form('sim', {'t': shift, 'p': paid}, valor=25000, antes=dict(before)), approved)
                self.assertEqual(problems['outro_mudou'], 1)
        # O restante ligado pelo vínculo gravado (partial_of:) continua no trabalho escolhido: o "Sim" paga o restante.
        part = self.received(15000, day='2026-12-20')
        rest = dict(self.row(10000, 'pending'), forma=None)
        linked = {'t': part, 'r': rest, 'p': other_job}
        probe, answer = self.form('sim', {'t': part, 'r': dict(rest, situacao='received', recebido_em=self.DAY), 'p': other_job},
                                  valor=10000, antes=dict(linked))
        answer['antes']['vinculos'] = [['l', 'r', 'l', 't']]
        self.assertFalse(any(homologar.form_problems(probe, answer, approved).values()))
        self.assertEqual(homologar._job_of(answer['antes'], 't'), {'t', 'r'})
        # Sem o vínculo, o restante (fora do turno) é outro trabalho e não pode mudar.
        answer['antes']['vinculos'] = []
        self.assertEqual(homologar.form_problems(probe, answer, approved)['outro_mudou'], 1)

    def meta(self, variante, aceito, **meta):
        facts = {'lancamentos': {}, 'agenda': {}, 'turnos': {}}
        return {'tipo': 'meta', 'variante': variante}, {'aceito': aceito, 'status': 200 if aceito else 400, 'perguntas': [],
                                                        'antes': facts, 'depois': facts, 'meta': meta}

    def test_goal_needs_one_valid_backup_made_before_and_is_refused_without_one(self):
        good = dict(acao='update', bloqueada=None, novos_backups=1, integros=1, antes_da_meta=1, mudou=True, valor_pedido=True)
        self.assertFalse(any(homologar.meta_problems(*self.meta('normal', True, **good)).values()))
        self.assertEqual(homologar.meta_problems(*self.meta('normal', True, **dict(good, novos_backups=0, integros=0, antes_da_meta=0)))['sem_backup'], 1)
        self.assertEqual(homologar.meta_problems(*self.meta('normal', True, **dict(good, integros=0)))['backup_invalido'], 1)
        # 4ª revisão: backup feito depois de gravar a meta (já com a meta nova) reprova.
        self.assertEqual(homologar.meta_problems(*self.meta('normal', True, **dict(good, antes_da_meta=0)))['backup_depois'], 1)
        refused = dict(acao='update', bloqueada=True, novos_backups=0, integros=0, antes_da_meta=0, mudou=False, valor_pedido=False)
        self.assertFalse(any(homologar.meta_problems(*self.meta('bloqueada', False, **refused)).values()))
        problems = homologar.meta_problems(*self.meta('bloqueada', True, **dict(refused, mudou=True)))
        self.assertEqual((problems['aceita_sem_backup'], problems['mudou_sem_backup']), (1, 1))
        # Pasta de backups que continua gravável (por exemplo, rodando como root): sem verificação, reprova.
        self.assertEqual(homologar.meta_problems(*self.meta('bloqueada', False, **dict(refused, bloqueada=False)))['sem_bloqueio'], 1)
        # Sem mês na tela: só reprova se a publicada oferece mês na mesma cópia.
        probe, answer = self.meta('normal', False, sem_mes=True)
        self.assertEqual(homologar.meta_problems(probe, answer, {'meta': {'acao': 'create'}})['sem_mes'], 1)
        self.assertEqual(homologar.meta_problems(probe, answer, {'meta': {'sem_mes': True}})['sem_mes'], 0)

    def facts(self, ledger, tickets=(), end='2026-12-24T19:00:00-03:00'):
        return {'lancamentos': {i: dict(self.row(v, st, t), tipo='freelance', prevista='2026-12-24', recebido_em=r) for i, (v, st, t, r) in ledger.items()},
                'origens': {i: 'RT166' for i in ledger}, 'agenda': {},
                'turnos': {'s1': {'inicio': '2026-12-24T18:00:00-03:00', 'fim': end, 'situacao': 'closed' if end else 'open', 'fixo': 0, 'hora': 2200}},
                'comandas': {f'c{i}': ['s1', v, False] for i, v in enumerate(tickets)}, 'consolidados': {}, 'divisores': {'s1': 33}}

    def test_scenario_sum_never_above_the_shift_and_undo_restores(self):
        probe = {'tipo': 'cenario', 'turno': 's1', 'origem': 'RT166', 'dia': self.DAY, 'relogio': self.DAY + 'T21:00:00'}
        # 1 h × R$ 22 + 3.300/33 = R$ 22 + R$ 100 = R$ 122.
        before = self.facts({'a': (12200, 'pending', 's1', None)}, tickets=[330000])
        after = self.facts({'a': (12200, 'pending', 's1', None), 'b': (1000, 'pending', None, None)}, tickets=[330000, 33000])
        self.assertEqual(homologar.shift_total(after, 's1'), 13200)
        step = {'acao': 'comanda', 'status': 200, 'evento': True, 'antes': before, 'depois': after, 'desfazer': 200, 'desfeito': before,
                'refazer': 200, 'refeito': after}
        self.assertFalse(any(homologar.scenario_problems(probe, {'passos': [step]}).values()))
        over = self.facts({'a': (12200, 'pending', 's1', None), 'b': (1001, 'pending', None, None)}, tickets=[330000, 33000])
        self.assertEqual(homologar.scenario_problems(probe, {'passos': [dict(step, depois=over, refeito=over)]})['soma_errada'], 2)
        undone = self.facts({'a': (12200, 'pending', 's1', None), 'b': (1000, 'pending', None, None)}, tickets=[330000])
        self.assertEqual(homologar.scenario_problems(probe, {'passos': [dict(step, desfeito=undone)]})['desfazer_errado'], 1)
        self.assertEqual(homologar.scenario_problems(probe, {'passos': [dict(step, evento=False)]})['sem_desfazer'], 1)
        # Decisão 7: "Recebi outro valor" menor deixa o restante a receber; o recebido não muda depois.
        partial = self.facts({'a': (11200, 'received', 's1', self.DAY), 'r': (1000, 'pending', None, None)}, tickets=[330000])
        receive = {'acao': 'receber_valor', 'status': 200, 'evento': True, 'antes': before, 'depois': partial, 'desfazer': 200, 'desfeito': before,
                   'refazer': 200, 'refeito': partial, 'alvo': 'a', 'valor_recebido': 11200}
        self.assertFalse(any(homologar.scenario_problems(probe, {'passos': [receive]}).values()))
        lost = self.facts({'a': (11200, 'received', 's1', self.DAY)}, tickets=[330000])
        self.assertEqual(homologar.scenario_problems(probe, {'passos': [dict(receive, depois=lost, refeito=lost)]})['parcial_errado'], 2)

    def test_receipt_on_a_line_settles_the_line_first(self):
        # Regra do coordenador (nova): R$ 80 (base, mais antiga) + R$ 30 (diferença) a receber, recebimento NA LINHA da diferença.
        before = {'b': dict(self.row(8000, 'pending'), criado='1', prevista='2026-12-26'), 'd': dict(self.row(3000, 'pending', 's1'), criado='2')}
        received = lambda row, value: dict(row, valor=value, situacao='received', recebido_em=self.DAY)
        cases = (
            # R$ 30: quita a diferença; 80 a receber.
            (3000, {'b': before['b'], 'd': received(before['d'], 3000)}),
            # R$ 20: parcial da diferença; 80 + 20 recebidos + 10 de restante na diferença (com a previsão dela).
            (2000, {'b': before['b'], 'd': received(before['d'], 2000), 'r': dict(before['d'], valor=1000, turno=None)}),
            # R$ 50: quita a diferença (30) e o excesso (20) vai para a base: 30 + 20 recebidos + 60 de restante na base.
            (5000, {'b': received(before['b'], 2000), 'd': received(before['d'], 3000), 'r': dict(before['b'], valor=6000)}),
        )
        for sent, after in cases:
            with self.subTest(valor=sent):
                self.assertFalse(homologar._settlement_problem(before, after, sent, self.DAY, 'd'))
        # Como a regra anterior (do mais antigo, sem olhar a linha): R$ 20 na diferença indo para a base reprova.
        oldest = {'b': received(before['b'], 2000), 'd': before['d'], 'r': dict(before['b'], valor=6000)}
        self.assertTrue(homologar._settlement_problem(before, oldest, 2000, self.DAY, 'd'))
        # Restante com outra previsão reprova.
        moved = {'b': before['b'], 'd': received(before['d'], 2000), 'r': dict(before['d'], valor=1000, prevista='2027-01-15')}
        self.assertTrue(homologar._settlement_problem(before, moved, 2000, self.DAY, 'd'))
        # Sem linha (o chat "recebi 50 da RT166"): do mais antigo ao mais novo, 50 na base e 30 + 30 a receber.
        self.assertFalse(homologar._settlement_problem(before, {'b': received(before['b'], 5000), 'd': before['d'], 'r': dict(before['b'], valor=3000)}, 5000, self.DAY))
        # Mais que o total em aberto: vale o que entrou.
        paid = {'b': received(before['b'], 8000), 'd': received(before['d'], 5000)}
        self.assertFalse(homologar._settlement_problem(before, paid, 13000, self.DAY, 'd'))

    def test_scenario_account_follows_rules_2_to_5(self):
        probe = {'tipo': 'cenario', 'turno': 's1', 'origem': 'RT166', 'dia': self.DAY, 'relogio': self.DAY + 'T21:00:00'}
        step = lambda acao, antes, depois, **extra: {'acao': acao, 'status': 200, 'evento': True, 'antes': antes, 'depois': depois, 'desfazer': 200,
                                                     'desfeito': antes, 'refazer': 200, 'refeito': depois, **extra}
        # Turno de R$ 122 (1 h × 22 + 3.300/33). Decisão 10: 60 recebidos + 62 a receber; o dono cancela os 60 (não são a base): 122 a receber.
        paid = self.facts({'d': (6000, 'received', 's1', self.DAY), 'r': (6200, 'pending', None, None)}, tickets=[330000])
        back = self.facts({'d': (6000, 'cancelled', 's1', self.DAY), 'r': (12200, 'pending', None, None)}, tickets=[330000])
        self.assertFalse(any(homologar.scenario_problems(probe, {'passos': [step('cancelar', paid, back, cancelado='d', qual='recebido')]}).values()))
        lost = self.facts({'d': (6000, 'cancelled', 's1', self.DAY), 'r': (6200, 'pending', None, None)}, tickets=[330000])
        self.assertEqual(homologar.scenario_problems(probe, {'passos': [step('cancelar', paid, lost, cancelado='d', qual='recebido')]})['soma_errada'], 2)
        # Regra 4: base de R$ 80 recebida, corrigida para R$ 100: a diferença passa de 42 a 22 (122).
        base = self.facts({'b': (8000, 'received', None, self.DAY), 'd': (4200, 'pending', 's1', None)}, tickets=[330000])
        fixed = self.facts({'b': (10000, 'received', None, self.DAY), 'd': (2200, 'pending', 's1', None)}, tickets=[330000])
        self.assertFalse(any(homologar.scenario_problems(probe, {'passos': [step('editar', base, fixed, editado='b')]}).values()))
        stale = self.facts({'b': (10000, 'received', None, self.DAY), 'd': (4200, 'pending', 's1', None)}, tickets=[330000])
        self.assertEqual(homologar.scenario_problems(probe, {'passos': [step('editar', base, stale, editado='b')]})['soma_errada'], 2)
        # Regra 2: base de R$ 150 a receber, maior que o turno: a conta fica em 150 (max(turno, base, recebido)).
        big = self.facts({'b': (15000, 'pending', None, None), 'd': (0, 'cancelled', 's1', None)}, tickets=[330000])
        self.assertFalse(homologar.scenario_problems(probe, {'passos': [step('comanda', big, big)]})['soma_errada'])

    def test_scenario_cancelled_base_leaves_the_account(self):
        # Decisão 9 (base a receber ou programada): R$ 20 programados antes (a base) e diferença de R$ 102 (turno de R$ 122). O dono
        # cancela a base: o valor dela sai da conta e nada é recriado; a comanda depois (R$ 10 de comissão) soma só ela: 102 + 10.
        probe = {'tipo': 'cenario', 'turno': 's1', 'origem': 'RT166', 'dia': self.DAY, 'relogio': self.DAY + 'T21:00:00'}
        closed = self.facts({'b': (2000, 'scheduled', None, None), 'd': (10200, 'pending', 's1', None)}, tickets=[330000])
        cancelled = self.facts({'b': (2000, 'cancelled', None, None), 'd': (10200, 'pending', 's1', None)}, tickets=[330000])
        cancel = {'acao': 'cancelar', 'status': 200, 'evento': True, 'antes': closed, 'depois': cancelled, 'desfazer': 200, 'desfeito': closed,
                  'refazer': 200, 'refeito': cancelled, 'cancelado': 'b', 'qual': 'base'}
        ticket = self.facts({'b': (2000, 'cancelled', None, None), 'd': (11200, 'pending', 's1', None)}, tickets=[330000, 33000])
        late = {'acao': 'comanda', 'status': 200, 'evento': True, 'antes': cancelled, 'depois': ticket, 'desfazer': 200, 'desfeito': cancelled,
                'refazer': 200, 'refeito': ticket}
        self.assertFalse(any(homologar.scenario_problems(probe, {'passos': [cancel, late]}).values()))
        # A base volta para a conta pela comanda (o a receber cobre o total do turno): reprova.
        back = self.facts({'b': (2000, 'cancelled', None, None), 'd': (13200, 'pending', 's1', None)}, tickets=[330000, 33000])
        problems = homologar.scenario_problems(probe, {'passos': [cancel, dict(late, depois=back, refeito=back)]})
        self.assertEqual(problems['soma_errada'], 2)
        # Recriada logo no cancelamento: lançamento novo a receber.
        recreated = self.facts({'b': (2000, 'cancelled', None, None), 'd': (10200, 'pending', 's1', None), 'n': (2000, 'pending', 's1', None)},
                               tickets=[330000])
        self.assertEqual(homologar.scenario_problems(probe, {'passos': [dict(cancel, depois=recreated, refeito=recreated)]})['recriado'], 2)

    def test_correcting_the_received_part_of_a_base_paid_in_part_keeps_the_shift(self):
        # Base de R$ 250 programada, paga em parte antes do turno (200 + 50), turno fixo de 250; o dono corrige os 200 para 210: o a
        # receber cai para 40 e o trabalho continua em 250 (nada passa do turno). Ficar em 260 reprova.
        probe = {'tipo': 'cenario', 'turno': 's1', 'origem': 'RT166', 'dia': self.DAY, 'relogio': self.DAY + 'T21:00:00'}
        start = self.facts({'b': (25000, 'scheduled', None, None)}, tickets=[])
        start['turnos']['s1'].update(fim=None, situacao='open', fixo=25000, hora=0)
        paid = self.facts({'b': (20000, 'received', None, self.DAY), 'r': (5000, 'pending', None, None)}, tickets=[])
        paid['turnos']['s1'].update(fim=None, situacao='open', fixo=25000, hora=0)
        closed = self.facts({'b': (20000, 'received', 's1', self.DAY), 'r': (5000, 'pending', None, None)}, tickets=[])
        closed['turnos']['s1'].update(fim='2026-12-24T19:00:00-03:00', fixo=25000, hora=0)
        step = lambda acao, antes, depois, **extra: {'acao': acao, 'status': 200, 'evento': True, 'antes': antes, 'depois': depois, 'desfazer': 200,
                                                     'desfeito': antes, 'refazer': 200, 'refeito': depois, **extra}
        for rest, wrong in ((4000, 0), (5000, 2)):
            with self.subTest(restante=rest):
                fixed = self.facts({'b': (21000, 'received', 's1', self.DAY), 'r': (rest, 'pending', None, None)}, tickets=[])
                fixed['turnos']['s1'].update(fim='2026-12-24T19:00:00-03:00', fixo=25000, hora=0)
                steps = [step('receber_valor', start, paid, alvo='b', valor_recebido=20000), step('encerrar', paid, closed),
                         step('editar', closed, fixed, editado='b')]
                self.assertEqual(homologar.scenario_problems(probe, {'passos': steps})['soma_errada'], wrong)

    def test_scenario_cancelled_received_comes_back_with_its_due_date(self):
        # Decisão 11: base de R$ 80 RECEBIDA + diferença de R$ 30 (turno de R$ 110: 1 h × 22 + 2.904/33 = 22 + 88). O dono cancela os 80:
        # voltam a receber na hora, com a previsão do próprio lançamento cancelado: 110 a receber.
        probe = {'tipo': 'cenario', 'turno': 's1', 'origem': 'RT166', 'dia': self.DAY, 'relogio': self.DAY + 'T21:00:00'}
        closed = self.facts({'b': (8000, 'received', None, self.DAY), 'd': (3000, 'pending', 's1', None)}, tickets=[290400])
        closed['lancamentos']['b']['prevista'] = '2026-12-28'
        back = self.facts({'b': (8000, 'cancelled', None, self.DAY), 'd': (3000, 'pending', 's1', None), 'v': (8000, 'pending', None, None)},
                          tickets=[290400])
        back['lancamentos']['b']['prevista'] = back['lancamentos']['v']['prevista'] = '2026-12-28'
        cancel = {'acao': 'cancelar', 'status': 200, 'evento': True, 'antes': closed, 'depois': back, 'desfazer': 200, 'desfeito': closed,
                  'refazer': 200, 'refeito': back, 'cancelado': 'b', 'qual': 'base'}
        self.assertEqual(homologar.shift_total(closed, 's1'), 11000)
        self.assertFalse(any(homologar.scenario_problems(probe, {'passos': [cancel]}).values()))
        # Como a decisão 9 antiga (sai da conta): reprova.
        gone = self.facts({'b': (8000, 'cancelled', None, self.DAY), 'd': (3000, 'pending', 's1', None)}, tickets=[290400])
        self.assertEqual(homologar.scenario_problems(probe, {'passos': [dict(cancel, depois=gone, refeito=gone)]})['soma_errada'], 2)
        # Volta com outra previsão: reprova.
        other = self.facts({'b': (8000, 'cancelled', None, self.DAY), 'd': (3000, 'pending', 's1', None), 'v': (8000, 'pending', None, None)},
                           tickets=[290400])
        self.assertEqual(homologar.scenario_problems(probe, {'passos': [dict(cancel, depois=other, refeito=other)]})['previsao_errada'], 2)


class DueDateRuleTest(unittest.TestCase):
    """Previsões (decisão do responsável técnico do #47, "data combinada mantida"): o que volta a receber (decisões 10 e 11) e a
    diferença criada no encerramento com "Sim"."""

    DAY = '2026-12-25'

    def row(self, valor, situacao, prevista, turno=None):
        return {'valor': valor, 'prevista': prevista, 'tipo': 'freelance', 'forma': None, 'situacao': situacao, 'recebido_em': None,
                'trabalho': '2026-12-24', 'turno': turno, 'criado': '1'}

    def facts(self, rows):
        return {'lancamentos': rows, 'origens': {i: 'RT166' for i in rows}, 'agenda': {},
                'turnos': {'s1': {'inicio': '2026-12-24T18:00:00-03:00', 'fim': '2026-12-24T19:00:00-03:00', 'situacao': 'closed', 'fixo': 0, 'hora': 2200}},
                'comandas': {}, 'consolidados': {}, 'divisores': {'s1': 33}}

    def test_returning_due_has_three_levels(self):
        work = {'c': self.row(2000, 'received', '2026-12-28'), 'o': self.row(200, 'pending', '2026-12-26', 's1')}
        # 1) a previsão do próprio lançamento cancelado;
        self.assertEqual(homologar.returning_due(work['c'], work, 'c', self.DAY), '2026-12-28')
        # 2) sem ela, a de outro lançamento do mesmo trabalho (a data combinada);
        work['c']['prevista'] = None
        self.assertEqual(homologar.returning_due(work['c'], work, 'c', self.DAY), '2026-12-26')
        # 2b) sem ativo com previsão, a de um cancelado do mesmo trabalho (a data combinada continua a mesma);
        work['o']['prevista'] = None
        self.assertEqual(homologar.returning_due(work['c'], work, 'c', self.DAY, {'x': self.row(200, 'cancelled', '2026-12-24', 's1')}), '2026-12-24')
        # 3) sem nenhuma, hoje.
        self.assertEqual(homologar.returning_due(work['c'], work, 'c', self.DAY), self.DAY)

    def test_scenario_checks_the_returning_due(self):
        # Turno de R$ 22; R$ 20 recebidos durante o turno (sem previsão) + diferença de R$ 2 prevista para 24/12. O dono cancela os 20:
        # voltam a receber na previsão da diferença (nível 2), não em "hoje" (25/12).
        probe = {'tipo': 'cenario', 'turno': 's1', 'origem': 'RT166', 'dia': '2026-12-24', 'relogio': self.DAY + 'T09:00:00'}
        closed = self.facts({'b': self.row(2000, 'received', None), 'd': self.row(200, 'pending', '2026-12-24', 's1')})
        for due, wrong in (('2026-12-24', 0), (self.DAY, 2)):
            with self.subTest(previsao=due):
                back = self.facts({'b': self.row(2000, 'cancelled', None), 'd': self.row(200, 'pending', '2026-12-24', 's1'),
                                   'v': self.row(2000, 'pending', due)})
                step = {'acao': 'cancelar', 'status': 200, 'evento': True, 'antes': closed, 'depois': back, 'desfazer': 200, 'desfeito': closed,
                        'refazer': 200, 'refeito': back, 'cancelado': 'b', 'qual': 'base'}
                self.assertEqual(homologar.scenario_problems(probe, {'passos': [step]})['previsao_errada'], wrong)

    def test_closing_difference_uses_the_existing_due_or_the_dialog(self):
        # Encerramento com "Sim": a diferença fica com a previsão do lançamento existente (1); sem ela, a do diálogo (2: o dia do fim).
        probe = {'tipo': 'cenario', 'turno': 's1', 'origem': 'RT166', 'dia': '2026-12-24', 'relogio': self.DAY + 'T09:00:00',
                 'passos': [{'acao': 'encerrar', 'pedido': {'kind': 'close', 'date': '2026-12-24'}}]}
        for base_due, rest_due, wrong in (('2026-12-28', '2026-12-28', 0), ('2026-12-28', '2026-12-24', 2), (None, '2026-12-24', 0), (None, '2026-12-28', 2)):
            with self.subTest(base=base_due, diferenca=rest_due):
                before = self.facts({'b': self.row(2000, 'scheduled', base_due)})
                before['turnos']['s1'].update(fim=None, situacao='open')
                after = self.facts({'b': self.row(2000, 'pending', base_due), 'd': self.row(200, 'pending', rest_due, 's1')})
                step = {'acao': 'encerrar', 'status': 200, 'evento': True, 'antes': before, 'depois': after, 'desfazer': 200, 'desfeito': before,
                        'refazer': 200, 'refeito': after}
                self.assertEqual(homologar.scenario_problems(probe, {'passos': [step]})['previsao_errada'], wrong)


class ProjectCounterRuleTest(unittest.TestCase):
    """Contador de projeto por hora (defeito alto da 5ª bateria do #47): o tipo de renda continua projeto, a meta do mês (só
    freelance) não muda e nada vira "Restante do turno"."""

    def facts(self, rows):
        return {'lancamentos': {i: {'valor': v, 'prevista': '2026-12-24', 'tipo': t, 'forma': None, 'situacao': st, 'recebido_em': None,
                                    'trabalho': '2026-12-24', 'turno': None, 'criado': '1', 'rotulo': label} for i, (v, st, t, label) in rows.items()},
                'origens': {i: 'Projeto Exemplo' for i in rows}, 'agenda': {},
                'turnos': {'p1': {'inicio': '2026-12-24T13:00:00-03:00', 'fim': '2026-12-24T14:00:00-03:00', 'situacao': 'closed', 'fixo': 0, 'hora': 8000}},
                'comandas': {}, 'consolidados': {}, 'divisores': {'p1': None}}

    def test_cancelled_receipt_of_a_project_comes_back_as_project(self):
        probe = {'tipo': 'cenario', 'turno': 'p1', 'origem': 'Projeto Exemplo', 'dia': '2026-12-24', 'relogio': '2026-12-25T09:00:00',
                 'tipo_renda': 'project'}
        received = self.facts({'h': (8000, 'received', 'project', 'Horas de 24/12')})
        monthly = {'monthly_received_cents': 72000, 'monthly_pending_cents': 101267}
        def step(after, month=monthly):
            return {'acao': 'cancelar', 'status': 200, 'evento': True, 'antes': received, 'depois': after, 'desfazer': 200, 'desfeito': received,
                    'refazer': 200, 'refeito': after, 'cancelado': 'h', 'qual': 'recebido', 'mensal_antes': monthly, 'mensal_depois': month,
                    'mensal_refeito': month}
        good = self.facts({'h': (8000, 'cancelled', 'project', 'Horas de 24/12'), 'v': (8000, 'pending', 'project', 'Horas de 24/12 — a receber')})
        self.assertFalse(any(homologar.scenario_problems(probe, {'passos': [step(good)]}).values()))
        # Como na ponta c49d06c: volta como freelance, com o nome "Restante do turno", e entra na meta do mês.
        bad = self.facts({'h': (8000, 'cancelled', 'project', 'Horas de 24/12'), 'v': (8000, 'pending', 'freelance', 'Restante do turno de 24/12')})
        problems = homologar.scenario_problems(probe, {'passos': [step(bad, dict(monthly, monthly_pending_cents=109267))]})
        self.assertEqual((problems['tipo_errado'], problems['meta_mensal_mudou']), (2, 2))
        # Decisão do responsável técnico: a correção do dono num a receber que não é a base vale nos dois sentidos. Contador de R$ 80,
        # 70 recebidos + 10 a receber; o dono corrige os 10 para 20: o trabalho vale 90. A conta que volta a 80 reprova.
        partial = self.facts({'r': (7000, 'received', 'project', 'Horas de 24/12'), 'a': (1000, 'pending', 'project', 'Restante de Horas')})
        # O cenário começa com o contador aberto (sem lançamento do trabalho): nenhum dos dois é a base.
        opened = self.facts({})
        opened['turnos']['p1'] = dict(opened['turnos']['p1'], fim=None, situacao='open')
        close = {'acao': 'encerrar', 'status': 200, 'evento': False, 'antes': opened, 'depois': partial}
        def edit(after, value=2000):
            return [close, {'acao': 'editar', 'status': 200, 'evento': True, 'antes': partial, 'depois': after, 'desfazer': 200, 'desfeito': partial,
                            'refazer': 200, 'refeito': after, 'editado': 'a', 'valor_editado': value}]
        kept = self.facts({'r': (7000, 'received', 'project', 'Horas de 24/12'), 'a': (2000, 'pending', 'project', 'Restante de Horas')})
        self.assertEqual(homologar.scenario_problems(probe, {'passos': edit(kept)})['soma_errada'], 0)
        undone = self.facts({'r': (7000, 'received', 'project', 'Horas de 24/12'), 'a': (1000, 'pending', 'project', 'Restante de Horas')})
        self.assertEqual(homologar.scenario_problems(probe, {'passos': edit(undone)})['soma_errada'], 2)
        # Para baixo também vale: 10 corrigidos para 5 deixam o trabalho em 75.
        lower = self.facts({'r': (7000, 'received', 'project', 'Horas de 24/12'), 'a': (500, 'pending', 'project', 'Restante de Horas')})
        self.assertEqual(homologar.scenario_problems(probe, {'passos': edit(lower, 500)})['soma_errada'], 0)
        # Projeto com o nome "Restante do turno", mesmo com o tipo certo, também reprova.
        named = self.facts({'h': (8000, 'cancelled', 'project', 'Horas de 24/12'), 'v': (8000, 'pending', 'project', 'Restante do turno de 24/12')})
        self.assertEqual(homologar.scenario_problems(probe, {'passos': [step(named)]})['tipo_errado'], 2)


class RuleTest(unittest.TestCase):
    """As regras, com respostas montadas à mão (independem do código presente)."""

    def facts(self):
        return {'agenda': {'fixo': {'state': 'confirmed', 'workplace_id': 'c1', 'date': '2026-12-24', 'entry_id': 'e1', 'place': 'Cliente 1'},
                           'hora': {'state': 'confirmed', 'workplace_id': 'c2', 'date': '2026-12-26', 'place': 'Cliente 2'},
                           'sem-valor': {'state': 'confirmed', 'workplace_id': 'c3', 'date': '2026-12-25', 'place': 'Cliente 3'},
                           'feito': {'state': 'worked', 'workplace_id': 'c2', 'date': '2026-12-20', 'place': 'Cliente 2'}},
                'lancamentos': {'e1': {'valor': 25000, 'prevista': '2026-12-31', 'forma': None, 'tipo': None, 'situacao': 'scheduled',
                                       'recebido_em': None, 'trabalho': '2026-12-24', 'turno': None, 'criado': '2026-12-20T10:00:00-03:00',
                                       'origem': 'Cliente 1'}},
                'clientes': {'c1': {'id': 'c1', 'mode': 'fixed', 'amount_cents': 25000, 'category': 'freelance'},
                             'c2': {'id': 'c2', 'mode': 'hourly', 'amount_cents': 2200, 'category': 'freelance'},
                             'c3': {'id': 'c3', 'mode': 'fixed', 'amount_cents': 0, 'category': 'freelance'}},
                'turnos_abertos': {}, 'mudancas_de_forma': {}}

    def evaluate(self, fixed_accepted, hourly_accepted, modes=None):
        facts = self.facts()
        modes = {'fixo': 'fixed', 'hora': 'hourly', 'sem-valor': 'fixed', 'feito': 'hourly', **(modes or {})}
        summary = {'agenda': {ident: {'forma': mode, 'pago_antes': False} for ident, mode in modes.items()}}
        probes, classes = homologar.plan_probes(facts, summary)
        self.assertEqual(sorted((p['trabalho'], p['tipo']) for p in probes), [('fixo', 'recusa'), ('hora', 'aceite'), ('sem-valor', 'recusa')])
        answers = [{'aceito': fixed_accepted if p['tipo'] == 'recusa' else hourly_accepted} for p in probes]
        return homologar.rule_45(facts, summary, probes, classes, answers), probes

    def test_rule_45(self):
        self.assertTrue(self.evaluate(False, True)[0][0])
        (ok, lines), _ = self.evaluate(True, True)
        self.assertFalse(ok)
        self.assertIn('2 aceitaram turno pela agenda', lines[0])
        # Achado 5: o por hora é sondado no dia dele, não só no dia do painel.
        (ok, lines), probes = self.evaluate(False, False)
        self.assertFalse(ok)
        self.assertIn('1 sem turno', lines[1])
        self.assertEqual(next(p for p in probes if p['trabalho'] == 'hora')['relogio'], '2026-12-26T20:00:00')
        # pay_mode conferido em todos os trabalhos, também nos concluídos.
        (ok, lines), _ = self.evaluate(False, True, {'feito': 'fixed'})
        self.assertFalse(ok)
        self.assertIn('4 trabalhos, 3 certas, 1 erradas', lines[2])

    def test_fixed_probe_always_sends_an_amount(self):
        # Achado 6: sem valor, a recusa "Informe o valor combinado" passaria por recusa certa.
        _, probes = self.evaluate(False, True)
        fixed = {p['trabalho']: p['pedido']['fixed_amount'] for p in probes if p['tipo'] == 'recusa'}
        self.assertEqual(fixed, {'fixo': '250.00', 'sem-valor': homologar.FICTITIOUS_AGREED})

    def test_expected_mode_comes_from_the_recorded_job(self):
        facts = self.facts()
        job = facts['agenda']['fixo']
        self.assertEqual(homologar.expected_mode(facts, job), 'fixed')
        facts['clientes']['c1']['mode'] = 'hourly'
        facts['mudancas_de_forma']['c1'] = [('2026-12-21T09:00:00-03:00', '{"mode": "fixed", "amount_cents": 25000}')]
        self.assertEqual(homologar.expected_mode(facts, job), 'fixed')
        facts['lancamentos']['e1']['forma'] = ['hourly', 2200, None, 'c1']
        self.assertEqual(homologar.expected_mode(facts, job), 'hourly')

    def test_table_comparison_counts_only_existing_columns_and_data(self):
        before = {'colunas': ['id', 'mode'], 'linhas': [{'id': 'a', 'mode': 'fixed'}]}
        self.assertFalse(homologar.table_changed(before, {'colunas': ['id', 'mode', 'notes'], 'linhas': [{'id': 'a', 'mode': 'fixed', 'notes': ''}]}))
        self.assertTrue(homologar.table_changed(before, {'colunas': ['id', 'mode'], 'linhas': [{'id': 'a', 'mode': 'hourly'}]}))
        self.assertTrue(homologar.table_changed(before, {'colunas': ['id'], 'linhas': [{'id': 'a'}]}))
        # Tabela financeira que não existia (a 3.5.0 criou entry_terms): só pode nascer vazia.
        self.assertFalse(homologar.table_changed(None, {'colunas': ['entry_id'], 'linhas': []}))
        self.assertTrue(homologar.table_changed(None, {'colunas': ['entry_id'], 'linhas': [{'entry_id': 'x'}]}))
        meta = lambda **values: {'colunas': ['key', 'value'], 'linhas': [{'key': k, 'value': v} for k, v in values.items()]}
        self.assertEqual(homologar.meta_changes(meta(seeded='1'), meta(seeded='1', schema_trabalhos='1')), (0, 0, 0, 1))
        self.assertEqual(homologar.meta_changes(meta(seeded='1'), meta(seeded='0', outra='1')), (1, 0, 1, 0))

    def test_declared_changes_are_validated(self):
        folder = Path(tempfile.mkdtemp(prefix='teste-mudancas-'))
        self.addCleanup(shutil.rmtree, folder, True)
        good = {'id': 'x', 'tipo': 'relatorio.trabalho_valores_sem_dia', 'regra': 'totais', 'decisao': 'issue #29', 'o_que_muda': 'Texto.'}
        cases = [('tipo', {**good, 'tipo': 'qualquer'}), ('regra', {**good, 'regra': 'lancamentos'}),
                 ('issue', {**good, 'decisao': 'sem issue'}), ('campo', {k: v for k, v in good.items() if k != 'o_que_muda'}),
                 ('objeto', {**good, 'tipo': 'esquema.gatilho', 'regra': 'outros_dados'}),
                 # 4ª revisão: "#" sozinho ou "C#" não são issue; o mesmo tipo em duas entradas também não passa.
                 ('so-cerquilha', {**good, 'decisao': 'decidido #'}), ('csharp', {**good, 'decisao': 'feito em C#, sem issue'})]
        for name, entry in cases:
            with self.subTest(erro=name):
                path = folder / (name + '.json')
                path.write_text(json.dumps({'versao': '3.7.0', 'mudancas': [entry]}))
                with self.assertRaises(homologar.HomologacaoError):
                    homologar.load_changes([path], '3.7.0')
        # Arquivo malformado: mensagem própria, que aponta o arquivo (antes, TypeError genérico ou nenhuma mudança em silêncio).
        for name, text in (('sem-chave', '{"versao": "3.7.0", "mudanca": []}'), ('nula', '{"versao": "3.7.0", "mudancas": null}'),
                           ('lista-no-topo', json.dumps([good])), ('sem-versao', json.dumps({'mudancas': [good]})),
                           ('chave-repetida', '{"versao": "3.7.0", "mudancas": [{"id": "x", "tipo": "a", "tipo": "relatorio.trabalho_valores_sem_dia", '
                                              '"regra": "totais", "decisao": "#29", "o_que_muda": "Texto."}]}'),
                           ('mesmo-tipo', json.dumps({'versao': '3.7.0', 'mudancas': [good, {**good, 'id': 'y'}]})),
                           ('invalido', '{"versao": ')):
            with self.subTest(arquivo=name):
                path = folder / (name + '.json')
                path.write_text(text)
                with self.assertRaises(homologar.HomologacaoError) as caught:
                    homologar.load_changes([path], '3.7.0')
                self.assertIn(path.name if name != 'invalido' else 'JSON', str(caught.exception))
        # Versão: o arquivo vale só para a versão dele; arquivos de duas versões, ou sem a versão da candidata, interrompem.
        for paths, version in (([CHANGES_36], '3.7.0'), ([CHANGES_37], '3.6.0'), ([CHANGES_36, CHANGES_37], '3.6.0'), ([CHANGES_36], None)):
            with self.subTest(versao=version, arquivos=len(paths)):
                with self.assertRaises(homologar.HomologacaoError):
                    homologar.load_changes(paths, version)
        self.assertEqual(homologar.load_changes([], None).entries, [])
        package = folder / 'pacote'
        (package / 'payload').mkdir(parents=True)
        (package / 'manifest.json').write_text(json.dumps({'versao': '3.7.0'}))
        self.assertEqual(homologar.candidate_version(package), '3.7.0')
        with self.assertRaises(homologar.HomologacaoError):
            homologar.candidate_version(package, '3.6.0')
        approved = homologar.load_changes([CHANGES_37], '3.7.0')
        self.assertFalse(approved.allows('esquema.gatilho', 'qualquer'))
        self.assertFalse(approved.allows('esquema.tabela_nova', 'outra_tabela'))
        self.assertTrue(approved.allows('esquema.tabela_nova', 'entry_details'))
        self.assertIn('Ocorreu 1 vez(es)', ' '.join(approved.lines()))
        # O comportamento da 3.6.0 publicada vem marcado como herdado: liga a conferência exata, sem contar como mudança.
        self.assertIn('[COMPORTAMENTO DA PUBLICADA 3.6.0', ' '.join(approved.lines()))
        herdada = folder / 'herdada.json'
        herdada.write_text(json.dumps({'versao': '3.7.0', 'mudancas': [{**good, 'herdada': '3.6'}]}))
        with self.assertRaises(homologar.HomologacaoError):
            homologar.load_changes([herdada], '3.7.0')
        self.assertEqual(len(homologar.load_changes([CHANGES_36], '3.6.0').entries), len(json.loads(CHANGES_36.read_text())['mudancas']))

    def test_schema_changes_see_unique_and_triggers(self):
        def definition(sql):
            db = sqlite3.connect(':memory:')
            db.executescript(sql)
            return homologar.schema_definition(db)
        base = "CREATE TABLE shifts(id TEXT PRIMARY KEY, status TEXT); CREATE UNIQUE INDEX one_open_shift ON shifts(status) WHERE status='open';"
        before = definition(base)
        self.assertEqual(homologar.schema_changes(before, definition(base + 'ALTER TABLE shifts ADD COLUMN x TEXT;'))['acrescimos'], 1)
        self.assertEqual(homologar.schema_changes(before, definition(base.replace('UNIQUE INDEX', 'INDEX')))['alterados'], 1)
        self.assertEqual(homologar.schema_changes(before, definition(base.replace(' PRIMARY KEY', '')))['removidos'], 1)
        changed = homologar.schema_changes(before, definition(base + 'CREATE TRIGGER t AFTER INSERT ON shifts BEGIN SELECT 1; END;'))
        self.assertEqual(changed['nao_declarados'], 1)
        changed = homologar.schema_changes(before, definition(base + 'CREATE INDEX shifts_x ON shifts(id);'), homologar.Approved(), ('shifts',))
        self.assertEqual(changed['nao_declarados'], 1)

    def test_inherited_migration_and_screen_are_the_published_state(self):
        # Entre versões (#67): a migração e a tela herdadas são da publicada. Na troca para a candidata nada delas pode aparecer de
        # novo, as tabelas dela não podem ganhar linhas e a tela tem de ficar como a da publicada; as mesmas entradas sem "herdada"
        # continuam exigindo a mudança.
        def approved(inherited):
            tag = {'herdada': '3.7.0'} if inherited else {}
            return homologar.Approved([
                {'id': 't', 'tipo': 'esquema.tabela_nova', 'objeto': 'entry_details', **tag},
                {'id': 'm', 'tipo': 'esquema.marca', 'objeto': 'schema_trabalhos=1', **tag},
                {'id': 'b', 'tipo': 'esquema.backup', 'objeto': 'antes-trabalhos-', **tag},
                {'id': 's', 'tipo': 'tela.registros_sem_totais_por_empresa', **tag}])

        def definition(sql):
            db = sqlite3.connect(':memory:')
            db.executescript(sql)
            return homologar.schema_definition(db)
        old, new = definition('CREATE TABLE ledger(id TEXT);'), definition('CREATE TABLE ledger(id TEXT); CREATE TABLE entry_details(id TEXT);')
        self.assertEqual(homologar.schema_changes(old, new, approved(False), strict=True)['declarados'], 1)
        self.assertEqual(homologar.schema_changes(old, new, approved(True), strict=True)['nao_declarados'], 1)
        meta = lambda *keys: {'colunas': ['key', 'value'], 'linhas': [{'key': k, 'value': '1'} for k in keys]}
        self.assertEqual(homologar.meta_changes(meta(), meta('schema_trabalhos', 'auto_backup:x'), approved(False), True)[2], 0)
        self.assertEqual(homologar.meta_changes(meta(), meta('schema_trabalhos', 'auto_backup:x'), approved(True), True)[2], 2)

        def facts(rows=(('a', 120),), mark=True):
            table = {'colunas': ['entry_id', 'minutes'], 'linhas': [{'entry_id': i, 'minutes': m} for i, m in rows]}
            return {'outros': {'meta': meta('schema_trabalhos') if mark else meta()}, 'definicao': new,
                    'contagens': {'ledger': 0, 'entry_details': len(rows)}, 'outras_tabelas': {'entry_details': table}}
        labels = ['abertura pela publicada', 'troca para a candidata', 'reversão para a publicada']
        backup = [{'nome': 'antes-trabalhos-1.sqlite3', 'integro': True, 'de_antes': True}]
        same = [facts(), facts(), facts(), facts()]
        inherited = approved(True)
        self.assertTrue(homologar.rule_other_data(same, labels, inherited, [])[0])
        self.assertEqual((inherited.count.get('t'), inherited.count.get('m')), (1, 1))
        # Revisão do PR #67: a tabela herdada é conferida pelo conteúdo, não só pela contagem.
        for name, after, backups in (('backup-de-novo', facts(), backup), ('linha-nova', facts((('a', 120), ('b', 5))), []),
                                     ('linha-mudada', facts((('a', 999),)), []), ('apagada-e-outra-inserida', facts((('b', 120),)), []),
                                     ('marca-sumiu', facts(mark=False), [])):
            with self.subTest(herdada=name):
                inherited = approved(True)
                self.assertFalse(homologar.rule_other_data([facts(), facts(), after, after], labels, inherited, backups)[0])
                if name != 'backup-de-novo':  # "Ocorreu" não conta a herdada que reprovou
                    self.assertEqual(inherited.count.get('t' if name != 'marca-sumiu' else 'm'), None)
        self.assertFalse(homologar.rule_other_data(same, labels, approved(False), [])[0])  # a candidata não fez o backup declarado

        def screens(*with_totals):
            return [{'totais': {}, 'esperando': [], 'tela': {'registros_totais': t, 'ganhos_por_cliente': not t}, 'ganhos': {'existe': True}}
                    for t in with_totals]
        self.assertTrue(homologar.rule_totals(*screens(True, False, True), approved(False))[0])
        self.assertFalse(homologar.rule_totals(*screens(False, False, False), approved(False))[0])
        self.assertTrue(homologar.rule_totals(*screens(False, False, False), approved(True))[0])
        for case in ((True, False, True), (False, True, False), (False, False, True)):
            with self.subTest(tela=case):
                self.assertFalse(homologar.rule_totals(*screens(*case), approved(True))[0])

    def test_next_version_keeps_every_change_of_the_published(self):
        # Proposta aprovada pelo responsável técnico (26/12/2026): na hospedagem vai só o arquivo da próxima versão, então cada
        # (tipo, objeto) da última publicada tem de estar nele, herdado (com a versão que o trouxe) ou redeclarado.
        self.assertEqual(versao_publicada.next_keeps_published(REPO), [])
        folder = Path(tempfile.mkdtemp(prefix='teste-proxima-'))
        self.addCleanup(shutil.rmtree, folder, True)
        entry = lambda i, tipo, **extra: {'id': i, 'tipo': tipo, 'regra': 'outros_dados', 'decisao': '#29', 'o_que_muda': 'x', **extra}
        old = [entry('a', 'esquema.tabela_nova', objeto='t1'), entry('b', 'esquema.tabela_nova', objeto='t2'),
               entry('c', 'turno.conta_unica', herdada='3.6.0')]

        def layout(new, with_installer=True):
            shutil.rmtree(folder / 'deploy', ignore_errors=True)
            (folder / 'deploy' / 'versao-3.7.0').mkdir(parents=True)
            (folder / 'deploy' / 'versao-3.7.0' / 'publicacao.json').write_text('{}')
            (folder / 'deploy' / 'versao-3.7.0' / 'mudancas_aprovadas.json').write_text(json.dumps({'versao': '3.7.0', 'mudancas': old}))
            (folder / 'deploy' / 'versao-3.8.0').mkdir()
            if with_installer:
                (folder / 'deploy' / 'versao-3.8.0' / 'instalar.py').write_text('')
            if new is not None:
                (folder / 'deploy' / 'versao-3.8.0' / 'mudancas_aprovadas.json').write_text(json.dumps({'versao': '3.8.0', 'mudancas': new}))
            return versao_publicada.next_keeps_published(folder)

        complete = [dict(e, herdada=e.get('herdada') or '3.7.0') for e in old]
        self.assertEqual(layout(complete), [])
        self.assertEqual(layout([entry('a2', 'esquema.tabela_nova', objeto='t1')] + complete[1:]), [])  # redeclarada
        self.assertEqual(layout(None), [])                          # próxima sem arquivo: o CI soma as herdadas
        self.assertEqual(layout(complete[:2], with_installer=False), [])  # sem instalar.py não é a próxima versão
        missing = layout(complete[:1] + complete[2:])               # falta a tabela t2 (mesmo tipo, outro objeto)
        self.assertEqual(len(missing), 1)
        self.assertIn('esquema.tabela_nova (t2)', missing[0])
        self.assertIn('turno.conta_unica', ' '.join(layout(complete[:2])))
        wrong = layout(complete[:2] + [dict(complete[2], herdada='3.7.0')])  # quem trouxe foi a 3.6.0
        self.assertEqual(len(wrong), 1)
        self.assertIn('herdada como 3.7.0', wrong[0])

    def test_ledger_changes_count_each_field(self):
        before = {'a': {'valor': 1, 'prevista': '2026-12-01', 'forma': None, 'tipo': 'freelance', 'situacao': 'pending', 'recebido_em': None, 'trabalho': None}}
        after = {'a': {**before['a'], 'valor': 2, 'tipo': 'salary'}, 'b': dict(before['a'])}
        counts, new, gone = homologar.ledger_changes(before, after)
        self.assertEqual((counts['valor'], counts['tipo'], counts['prevista'], new, gone), (1, 1, 0, 1, 0))


class WorkflowTest(unittest.TestCase):
    """Achados 12 a 15, 24 a 26: o que o workflow e os testes de navegador fazem com o rótulo e no push."""


    def test_declared_decisions_cite_existing_issues(self):
        # 4ª revisão, achado 8: a decisão de cada mudança aprovada cita uma issue que existe (no CI, com o token só de leitura).
        if not os.environ.get('GH_TOKEN') or not shutil.which('gh'):
            self.skipTest('sem GH_TOKEN e gh (no CI de homologação, o token do workflow)')
        repo = os.environ.get('GITHUB_REPOSITORY')
        if not repo:
            url = subprocess.run(['git', '-C', str(REPO), 'remote', 'get-url', 'origin'], capture_output=True, text=True).stdout.strip()
            repo = re.sub(r'^.*github\.com[:/]|\.git$', '', url)
        cited = set()
        for path in sorted((REPO / 'deploy').glob('versao-*/mudancas_aprovadas.json')):
            for entry in json.loads(path.read_text())['mudancas']:
                cited |= {int(n) for n in re.findall(r'(?<![\w#])#([1-9]\d*)\b', entry['decisao'])}
        self.assertTrue(cited)
        for number in sorted(cited):
            with self.subTest(issue=number):
                found = subprocess.run(['gh', 'api', f'repos/{repo}/issues/{number}', '--jq', '.number'], capture_output=True, text=True)
                self.assertEqual(found.stdout.strip(), str(number), f'#{number} não existe em {repo}')
    def setUp(self):
        self.workflow = (REPO / '.github' / 'workflows' / 'homologacao.yml').read_text()

    def test_label_events_and_bases(self):
        # A homologação em si não roda em evento de rótulo; o workflow de rótulos a dispara só para muda-computador e deploy.
        self.assertRegex(self.workflow, r'types:\s*\[opened, synchronize, reopened, ready_for_review\]')
        self.assertIn('workflow_dispatch:', self.workflow)
        labels = (REPO / '.github' / 'workflows' / 'homologacao-rotulos.yml').read_text()
        self.assertRegex(labels, r'types:\s*\[labeled, unlabeled\]')
        self.assertIn("if: github.event.label.name == 'muda-computador' || github.event.label.name == 'deploy'", labels)
        self.assertIn('gh workflow run homologacao.yml', labels)
        self.assertIn('MOBILE_BASE_REF=HEAD', self.workflow)          # rótulo: ainda confere a ida e volta celular/computador
        self.assertIn('MOBILE_BASE_REF="$GITHUB_SHA"', self.workflow)  # push na main
        self.assertIn('GITHUB_STEP_SUMMARY', self.workflow)
        self.assertNotRegex(self.workflow, r'muda-computador[^\n]*\n[^\n]*exit 0')

    def test_mobile_layout_runs_on_macos_only_when_needed(self):
        # Custo (2ª rodada, achado 3): macOS só no push para a main, no disparo manual e em PR com o rótulo deploy.
        self.assertIn('macos-latest', self.workflow)
        self.assertRegex(self.workflow, r'macos[\s\S]*tests/browser/mobile-layout\.cjs')
        self.assertIn("if: needs.contexto.outputs.macos == 'true'", self.workflow)
        self.assertIn('*,deploy,*) deploy=true', self.workflow)
        self.assertRegex(self.workflow, r'navegador-macos:[\s\S]*?timeout-minutes: 10')

    def test_heavy_jobs_skip_drafts_and_markdown_only(self):
        # Custo (26/12/2026): navegador e ensaio só em PR pronto que muda algo além de .md; com o rótulo deploy, sempre.
        # O job final aprova a rodada leve com o motivo no resumo; o macOS deixou de rodar no push para a main.
        self.assertEqual(self.workflow.count("if: needs.contexto.outputs.pesado == 'true'"), 2)
        self.assertRegex(self.workflow, r"navegador:\n    name: Navegador[^\n]*\n    needs: contexto\n    if: needs\.contexto\.outputs\.pesado == 'true'")
        self.assertRegex(self.workflow, r"ensaio:\n    name: Regras[^\n]*\n    needs: contexto\n    if: needs\.contexto\.outputs\.pesado == 'true'")
        self.assertIn('--json isDraft', self.workflow)
        self.assertIn("grep -qv '\\.md$'", self.workflow)
        self.assertRegex(self.workflow, r'if \[ "\$deploy" = true \]; then\n\s*pesado=true\n\s*elif \[ "\$rascunho" = true \]')
        self.assertIn('[ "$CONTEXTO" = success ] || {', self.workflow)
        self.assertNotRegex(self.workflow, r'= push \][^\n]*then macos=true')
        self.assertIn('then macos=true', self.workflow)

    def test_mobile_layout_baseline_variable_and_zero_checks(self):
        source = (REPO / 'tests' / 'browser' / 'mobile-layout.cjs').read_text()
        self.assertNotIn('baselineRef=process.env.MOBILE_BASE_REF', source)
        self.assertIn('const baselineRef=process.env.MOBILE_LAYOUT_BASELINE_REF;', source)
        self.assertRegex(source, r'0 conferências|no checks ran')


if __name__ == '__main__':
    unittest.main()
