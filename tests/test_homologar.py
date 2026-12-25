"""Verificador de homologação (scripts/homologar.py) sobre a base fictícia do dono (tests/homologacao/base_dono.py).

A base é criada pelo código da versão publicada (commit do ``deploy/versao-x/publicacao.json`` mais recente, lido do Git), como
na produção: com ele, o turno de valor fixo aberto pela agenda existe. A "publicada" é esse código e a "candidata" é uma cópia
do código desta árvore. Cada mudança proposital entra só na candidata, por um trecho acrescentado à wsgi.py dela, que mexe
na cópia do banco ao subir (como uma versão com migração errada faria). O verificador
precisa reprovar exatamente a regra quebrada e nunca mostrar valores, nomes ou textos de lançamentos.

Regra da #45: enquanto o PR #47 não estiver nesta árvore, o código daqui oferece turno para trabalho de valor fixo (é o erro
que está na produção), e o verificador reprova a regra_45 mesmo sem nenhuma mudança. Quando o #47 entrar (``_job_pay_mode``
em operations.py), a mesma comparação passa a aprovar tudo. Os testes conferem os dois lados, conforme o código presente.
"""
import hashlib
import io
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / 'scripts'))
sys.path.insert(0, str(REPO / 'tests' / 'homologacao'))
import base_dono  # noqa: E402
import homologar  # noqa: E402
import versao_publicada  # noqa: E402

HAS_45 = '_job_pay_mode' in (REPO / 'operations.py').read_text()
OTHER_RULES = ('integridade', 'totais', 'lancamentos', 'agenda', 'turnos_abertos')
# Nada disso pode aparecer na saída: nomes de clientes, textos de lançamentos e valores da base fictícia.
SECRETS = ('Central Freela', 'A+ Gastronomia', 'Esfiharia', 'RT166', 'Projeto Exemplo', 'Empresa Exemplo', 'Pessoa fictícia',
           'Rodízio', 'Jantar', 'Evento', 'Salário', 'Importado', 'R$', '250,00', '25000', '8.500', '850000', '2.035', '203500',
           '180,00', '18000', '220,00', '22000', '1.200', '120000', '98000', '132000')


def copy_code(target):
    target.mkdir(parents=True)
    for path in REPO.glob('*.py'):
        shutil.copy2(path, target / path.name)
    shutil.copytree(REPO / 'static', target / 'static')
    return target


def on_open(sql):
    """Trecho da wsgi.py da candidata que muda a cópia do banco ao subir."""
    return ('\nimport sqlite3 as _teste\n_base = _teste.connect(str(DATA / "metas.sqlite3"))\n'
            f'_base.executescript({sql!r})\n_base.commit()\n_base.close()\n')


FIRST_SCHEDULED = "(SELECT id FROM ledger WHERE status='scheduled' ORDER BY id LIMIT 1)"
# Programado dentro da meta geral e do mês de dezembro: a mudança de valor aparece também nos totais.
SCHEDULED_IN_GOAL = "(SELECT id FROM ledger WHERE status='scheduled' AND due_on BETWEEN '2026-12-01' AND '2026-12-31' ORDER BY id LIMIT 1)"


class HomologarTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix='teste-homologar-'))
        cls.addClassCleanup(shutil.rmtree, cls.tmp, True)  # também quando a criação da base falha
        cls.code = cls.tmp / 'publicada'
        versao_publicada.extract(versao_publicada.published()[1], cls.code)
        cls.current = copy_code(cls.tmp / 'candidata')
        cls.data = cls.tmp / 'dados'
        base_dono.criar(cls.code, cls.data)
        cls.digest = hashlib.sha256((cls.data / 'metas.sqlite3').read_bytes()).hexdigest()
        cls.runs = {}

    def candidate(self, name, wsgi_suffix='', operations_suffix=''):
        folder = self.tmp / ('candidata-' + name)
        if not folder.exists():
            copy_code(folder)
            with (folder / 'wsgi.py').open('a') as code:
                code.write(wsgi_suffix)
            with (folder / 'operations.py').open('a') as code:
                code.write(operations_suffix)
        return folder

    def run_check(self, candidate, day=base_dono.HOJE):
        work = self.tmp / 'trabalho'
        work.mkdir(exist_ok=True)
        output = io.StringIO()
        with redirect_stdout(output):
            approved, report = homologar.homologar(self.data, self.code, candidate, dia=day, hora='12:00', trabalho=work)
        text = output.getvalue()
        self.assertEqual(list(work.iterdir()), [], 'a cópia de trabalho precisa ser apagada')
        self.assertTrue(report['copia_apagada'])
        self.assertEqual(hashlib.sha256((self.data / 'metas.sqlite3').read_bytes()).hexdigest(), self.digest,
                         'o banco de origem não pode mudar')
        for secret in SECRETS:
            self.assertNotIn(secret, text, 'a saída mostrou um nome, texto ou valor')
        return approved, report, text

    def rule(self, report, name):
        return report['regras'][name]

    def line(self, report, name, start):
        return next(line for line in self.rule(report, name)['linhas'] if line.startswith(start))

    # ---- nada muda ---------------------------------------------------------------------------------------------------
    def test_nothing_changes_every_rule_approves_and_rule_45_follows_the_code(self):
        for day in ('2026-12-23', base_dono.HOJE, '2026-12-25'):
            with self.subTest(dia=day):
                approved, report, text = self.run_check(self.current, day)
                for name in OTHER_RULES:
                    self.assertTrue(self.rule(report, name)['aprovada'], name + ': ' + ' | '.join(self.rule(report, name)['linhas']))
                self.assertEqual(self.rule(report, 'regra_45')['aprovada'], HAS_45, ' | '.join(self.rule(report, 'regra_45')['linhas']))
                self.assertEqual(approved, HAS_45)
                self.assertIn('RESULTADO: ' + ('APROVADO' if HAS_45 else 'REPROVADO (1 regra(s): regra_45)'), text)
                # A base tem o turno de valor fixo aberto, ligado à agenda de hoje, e a candidata o encerra sem mudar o lançamento.
                self.assertIn('1 turno(s) aberto(s) na cópia', self.rule(report, 'turnos_abertos')['linhas'])
                self.assertIn('1 tentado(s), 0 recusado(s); 0 lançamento(s) mudaram', self.line(report, 'turnos_abertos', 'encerramento'))
                self.assertIn('15 lançamentos na cópia', self.rule(report, 'lancamentos')['linhas'])

    def test_main_without_pr_47_offers_shift_for_fixed_jobs(self):
        if HAS_45:
            self.skipTest('o PR #47 (regra da #45) já está nesta árvore')
        _, report, _ = self.run_check(self.current)
        lines = ' | '.join(self.rule(report, 'regra_45')['linhas'])
        self.assertIn('trabalhos de valor fixo (confirmados ou pagos antes): 4, 3 com lançamento programado ou a receber', lines)
        self.assertIn('4 aceitaram turno pela agenda', lines)
        self.assertIn('trabalhos por hora no dia do painel: 1; 0 sem turno', lines)
        self.assertIn('(das quais 5 ausentes)', lines)

    # ---- lançamento muda ---------------------------------------------------------------------------------------------
    def assert_ledger_change(self, name, sql, field):
        approved, report, text = self.run_check(self.candidate(name, on_open(sql)))
        self.assertFalse(approved)
        self.assertFalse(self.rule(report, 'lancamentos')['aprovada'])
        self.assertIn(f'1 mudaram de {field}', self.line(report, 'lancamentos', 'troca para a candidata'))
        self.assertIn('lancamentos', text.split('RESULTADO: REPROVADO', 1)[1])
        return report

    def test_amount_change_fails(self):
        report = self.assert_ledger_change('valor', f'UPDATE ledger SET amount_cents=amount_cents+100 WHERE id={SCHEDULED_IN_GOAL}', 'valor')
        self.assertFalse(self.rule(report, 'totais')['aprovada'])
        self.assertIn('pending_cents', self.line(report, 'totais', '  - diferentes:'))

    def test_due_date_change_fails(self):
        self.assert_ledger_change('data', f"UPDATE ledger SET due_on='2027-02-01' WHERE id={FIRST_SCHEDULED}", 'data prevista')

    def test_payment_mode_change_fails(self):
        self.assert_ledger_change('forma', "UPDATE entry_terms SET mode=CASE mode WHEN 'fixed' THEN 'hourly' ELSE 'fixed' END "
                                           "WHERE entry_id=(SELECT entry_id FROM entry_terms ORDER BY entry_id LIMIT 1)", 'forma')

    def test_income_type_change_fails(self):
        self.assert_ledger_change('tipo', "UPDATE meta SET value=CASE value WHEN 'salary' THEN 'freelance' ELSE 'salary' END "
                                          "WHERE key=(SELECT key FROM meta WHERE key LIKE 'income_category:%' ORDER BY key LIMIT 1)", 'tipo')

    # ---- turno e abertura ----------------------------------------------------------------------------------------------
    def test_closing_the_open_shift_on_opening_fails(self):
        approved, report, _ = self.run_check(self.candidate('turno', on_open("UPDATE shifts SET status='closed',ended_at=started_at WHERE status='open'")))
        self.assertFalse(approved)
        self.assertFalse(self.rule(report, 'turnos_abertos')['aprovada'])
        self.assertIn('1 fecharam ou sumiram', self.line(report, 'turnos_abertos', 'troca para a candidata'))

    def test_candidate_that_does_not_start_fails_without_its_message(self):
        approved, report, text = self.run_check(self.candidate('quebrada', '\nraise RuntimeError("R$ 250,00 da Central Freela")\n'))
        self.assertFalse(approved)
        self.assertFalse(self.rule(report, 'integridade')['aprovada'])
        self.assertIn('candidata: não subiu (RuntimeError)', ' | '.join(self.rule(report, 'integridade')['linhas']))
        self.assertIn('sem verificação', ' | '.join(self.rule(report, 'regra_45')['linhas']))

    def test_command_line_exit_codes(self):
        work = self.tmp / 'trabalho-cli'
        work.mkdir()
        args = ['--dados', str(self.data), '--publicada', str(self.code), '--dia', base_dono.HOJE, '--hora', '12:00', '--trabalho', str(work)]
        with redirect_stdout(io.StringIO()):
            self.assertEqual(homologar.main(args + ['--candidata', str(self.current)]), 0 if HAS_45 else 1)
            broken = self.candidate('valor-cli', on_open(f'UPDATE ledger SET amount_cents=amount_cents+1 WHERE id={FIRST_SCHEDULED}'))
            self.assertEqual(homologar.main(args + ['--candidata', str(broken)]), 1)
            self.assertEqual(homologar.main(args + ['--candidata', str(self.tmp / 'nao-existe')]), 1)
        self.assertEqual(list(work.iterdir()), [])


class RuleTest(unittest.TestCase):
    """As regras, com respostas montadas à mão (independem do código presente)."""

    def facts(self):
        return {'agenda': {'fixo': {'state': 'confirmed', 'workplace_id': 'c1', 'date': '2026-12-24', 'entry_id': 'e1'},
                           'hora': {'state': 'confirmed', 'workplace_id': 'c2', 'date': '2026-12-24'}},
                'lancamentos': {'e1': {'valor': 25000, 'prevista': '2026-12-31', 'forma': None, 'tipo': None, 'situacao': 'scheduled',
                                       'recebido_em': None, 'trabalho': '2026-12-24', 'turno': None, 'criado': '2026-12-20T10:00:00-03:00'}},
                'clientes': {'c1': {'id': 'c1', 'mode': 'fixed', 'amount_cents': 25000, 'category': 'freelance'},
                             'c2': {'id': 'c2', 'mode': 'hourly', 'amount_cents': 2200, 'category': 'freelance'}},
                'turnos_abertos': {}, 'mudancas_de_forma': {}}

    def evaluate(self, fixed_accepted, hourly_accepted, modes=('fixed', 'hourly')):
        facts = self.facts()
        summary = {'agenda': {'fixo': {'forma': modes[0], 'pago_antes': False}, 'hora': {'forma': modes[1], 'pago_antes': False}}}
        probes, classes = homologar.plan_probes(facts, summary, '2026-12-24')
        self.assertEqual([p['tipo'] for p in probes], ['recusa', 'aceite'])
        answers = [{'aceito': fixed_accepted}, {'aceito': hourly_accepted}]
        return homologar.rule_45(facts, summary, probes, classes, answers)

    def test_rule_45(self):
        self.assertTrue(self.evaluate(False, True)[0])
        ok, lines = self.evaluate(True, True)
        self.assertFalse(ok)
        self.assertIn('1 aceitaram turno pela agenda', lines[0])
        ok, lines = self.evaluate(False, False)
        self.assertFalse(ok)
        self.assertIn('1 sem turno', lines[1])
        ok, lines = self.evaluate(False, True, ('ausente', 'hourly'))
        self.assertFalse(ok)
        self.assertIn('1 erradas (das quais 1 ausentes)', lines[2])

    def test_expected_mode_comes_from_the_recorded_job(self):
        facts = self.facts()
        job = facts['agenda']['fixo']
        self.assertEqual(homologar.expected_mode(facts, job), 'fixed')
        # Cliente trocou para por hora depois do lançamento: vale a forma de antes da troca.
        facts['clientes']['c1']['mode'] = 'hourly'
        facts['mudancas_de_forma']['c1'] = [('2026-12-21T09:00:00-03:00', '{"mode": "fixed", "amount_cents": 25000}')]
        self.assertEqual(homologar.expected_mode(facts, job), 'fixed')
        # Condições gravadas no lançamento valem mais que o cadastro.
        facts['lancamentos']['e1']['forma'] = ['hourly', 2200, None, 'c1']
        self.assertEqual(homologar.expected_mode(facts, job), 'hourly')

    def test_ledger_changes_count_each_field(self):
        before = {'a': {'valor': 1, 'prevista': '2026-12-01', 'forma': None, 'tipo': 'freelance', 'situacao': 'pending', 'recebido_em': None, 'trabalho': None}}
        after = {'a': {**before['a'], 'valor': 2, 'tipo': 'salary'}, 'b': dict(before['a'])}
        counts, new, gone = homologar.ledger_changes(before, after)
        self.assertEqual((counts['valor'], counts['tipo'], counts['prevista'], new, gone), (1, 1, 0, 1, 0))


if __name__ == '__main__':
    unittest.main()
