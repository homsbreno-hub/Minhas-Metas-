"""#91, fatia A (3.11.0): projetos contam na meta do mês a partir do mês avaliado 2027-01. Dados fictícios.

Decisões do dono: o corte é o MÊS AVALIADO (o da meta), nunca a data de hoje; salário nunca conta na mensal; meses anteriores
ao corte ficam idênticos (dez/2026 só com freelance, também aberto ou encerrado em janeiro); retratos ``monthly_closed:`` não são
recalculados; o mês de cada valor segue o critério de sempre (recebido pelo received_on, programado pelo due_on).
"""
import copy
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import chat_rules
from calculations import PROJETOS_NA_META_DO_MES_DESDE, counts_in_monthly, goal_totals, projects_in_monthly
from domain import Store

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which('node')
CONFIG = json.loads((ROOT / 'config.example.json').read_text())
CONFIG.update(owner='Pessoa fictícia', seed=[], schedule=[], goal_start='2026-11-01', goal_deadline='2027-02-28',
              monthly_goals={'2026-12': 300000, '2027-01': 300000})


def row(id, category, status, amount, received_on=None, due_on=None, work_on=None):
    return {'id': id, 'source': 'Fonte ' + id, 'label': 'Exemplo', 'amount_cents': amount, 'status': status, 'received_on': received_on,
            'due_on': due_on, 'work_on': work_on, 'income_category': category, 'received_date_exact': True, 'created_at': '2026-11-01T00:00:00'}


# Linhas fictícias das bordas. Projeto trabalhado em dez e recebido em jan; programado de dez remarcado para jan; salário em jan.
LEDGER = [
    row('f-dez', 'freelance', 'received', 10000, received_on='2026-12-31', work_on='2026-12-30'),
    row('p-dez', 'project', 'received', 20000, received_on='2026-12-31'),                         # dez: fica fora em qualquer dia
    row('p-dez-a-receber', 'project', 'pending', 40000, due_on='2026-12-20'),                      # vencido em dez: fora de dez
    row('p-jan', 'project', 'received', 30000, received_on='2027-01-01', work_on='2026-12-28'),   # trabalho de dez, recebido em jan
    row('p-remarcado', 'project', 'scheduled', 50000, due_on='2027-01-10'),                        # due_on de dez remarcado para jan
    row('f-jan', 'freelance', 'scheduled', 7000, due_on='2027-01-15', work_on='2027-01-14'),
    row('s-jan', 'salary', 'received', 800000, received_on='2027-01-01'),                          # salário: nunca na mensal
    row('s-jan-prog', 'salary', 'scheduled', 800000, due_on='2027-01-05'),
]


class CountsInMonthlyTest(unittest.TestCase):
    def test_borders(self):  # 31/12 e 01/01, também como dia completo
        self.assertEqual(PROJETOS_NA_META_DO_MES_DESDE, '2027-01')
        for month, project in (('2026-12', False), ('2026-12-31', False), ('2027-01', True), ('2027-01-01', True), ('2027-12', True),
                               ('2026-01', False), ('', False), (None, False)):
            with self.subTest(month=month):
                self.assertTrue(counts_in_monthly('freelance', month))
                self.assertEqual(counts_in_monthly('project', month), project)
                self.assertFalse(counts_in_monthly('salary', month))
                self.assertEqual(projects_in_monthly(month), project)


class GoalTotalsTest(unittest.TestCase):
    def totals(self, day):
        return goal_totals(LEDGER, day, '2026-11-01', '2027-02-28', 3000000, 300000)

    def test_december_never_counts_projects(self):
        # 31/12 (o painel às 23:59 é o mesmo dia): só o freelance de dez; o projeto recebido em 31/12 e o vencido ficam fora.
        dez = self.totals('2026-12-31')
        self.assertEqual((dez['monthly_received_cents'], dez['monthly_pending_cents']), (10000, 0))
        self.assertEqual(dez['monthly_gap_cents'], 290000)

    def test_january_counts_projects_by_the_month_of_each_value(self):
        # 01/01: o projeto trabalhado em dez e recebido em jan conta; o programado de dez remarcado para jan conta pelo due_on.
        jan = self.totals('2027-01-01')
        self.assertEqual(jan['monthly_received_cents'], 30000)
        self.assertEqual(jan['monthly_pending_cents'], 50000 + 7000)
        self.assertEqual(jan['monthly_gap_cents'], 300000 - 30000 - 57000)

    def test_general_goal_is_unchanged(self):
        for day in ('2026-12-31', '2027-01-01'):
            with self.subTest(day=day):
                totals = self.totals(day)
                received = sum(r['amount_cents'] for r in LEDGER if r['status'] == 'received' and r['received_on'] <= day)
                self.assertEqual(totals['received_cents'], received)


class StoreTest(unittest.TestCase):
    """Painel, ciclos e encerramento pelo Store, com o dia fixo."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(self.tmp.name, copy.deepcopy(CONFIG))
        self.day = patch('domain.today', return_value='2026-12-31')
        self.clock = self.day.start()
        self.addCleanup(self.day.stop)
        with self.store.connection() as db:
            for r in LEDGER:
                db.execute('INSERT INTO ledger(id,source,label,amount_cents,status,received_on,due_on,shift_id,created_at,request_key) '
                           'VALUES(?,?,?,?,?,?,?,NULL,?,?)', (r['id'], r['source'], r['label'], r['amount_cents'], r['status'],
                                                             r['received_on'], r['due_on'], r['created_at'], 'fixture-' + r['id']))
                db.execute('INSERT INTO meta VALUES(?,?)', ('income_category:' + r['id'], r['income_category']))
                if r['work_on']:
                    db.execute('INSERT INTO job_dates VALUES(?,?)', (r['id'], r['work_on']))

    def cycles(self, day):
        return {c['month']: c for c in self.store.snapshot(day)['monthly_cycles']}

    def test_panel_on_both_sides_of_the_cut(self):
        dez = self.store.snapshot('2026-12-31')
        self.assertEqual((dez['monthly_received_cents'], dez['monthly_pending_cents']), (10000, 0))
        jan = self.store.snapshot('2027-01-01')
        self.assertEqual((jan['monthly_received_cents'], jan['monthly_pending_cents']), (30000, 57000))
        self.assertEqual(jan['monthly_gap_cents'], 300000 - 87000)

    def test_december_cycle_is_the_same_on_every_day(self):
        # Em 28/12 o recebido de 31/12 ainda não entrou; de 31/12 em diante, só o freelance, também em janeiro.
        for day, received in (('2026-12-28', 0), ('2026-12-31', 10000), ('2027-01-01', 10000), ('2027-01-02', 10000)):
            with self.subTest(day=day):
                dez = self.cycles(day)['2026-12']
                self.assertEqual((dez['received_cents'], dez['pending_cents']), (received, 0))
        jan = self.cycles('2027-01-02')['2027-01']
        self.assertEqual((jan['received_cents'], jan['pending_cents']), (30000, 57000))

    def test_december_closed_in_january_keeps_only_freelance_and_is_never_recalculated(self):
        self.clock.return_value = '2027-01-02'
        dez = self.cycles('2027-01-02')['2026-12']
        self.assertTrue(dez['can_close'])
        expected = {k: dez[k] for k in ('target_cents', 'received_cents', 'pending_cents')}
        self.store.manage_monthly_goal('close', '2026-12', request_key='fecha-dez', expected=expected)
        closed = self.cycles('2027-01-02')['2026-12']['closed']
        self.assertEqual((closed['received_cents'], closed['pending_cents'], closed['outcome']), (10000, 0, 'not_reached'))
        # Retrato imutável: um valor novo de dezembro depois do encerramento não muda o que foi gravado.
        with self.store.connection() as db:
            raw = db.execute("SELECT value FROM meta WHERE key='monthly_closed:2026-12'").fetchone()['value']
            db.execute("INSERT INTO ledger(id,source,label,amount_cents,status,received_on,due_on,shift_id,created_at,request_key) "
                       "VALUES('f-dez-2','Fonte','Exemplo',5000,'received','2026-12-30',NULL,NULL,'2027-01-02T10:00:00','fixture-f-dez-2')")
        self.assertEqual(json.loads(raw), self.cycles('2027-01-02')['2026-12']['closed'])

    def test_close_of_january_uses_the_same_rule_as_the_screen(self):
        self.clock.return_value = '2027-01-31'
        jan = self.cycles('2027-01-31')['2027-01']
        expected = {k: jan[k] for k in ('target_cents', 'received_cents', 'pending_cents')}
        self.assertEqual(expected['received_cents'], 30000)
        self.store.manage_monthly_goal('close', '2027-01', request_key='fecha-jan', expected=expected)
        self.assertEqual(self.cycles('2027-01-31')['2027-01']['closed']['received_cents'], 30000)

    @unittest.skipUnless(NODE, 'precisa do Node')
    def test_browser_recalculate_matches_the_server(self):
        """Paridade: MetaPresentation.recalculate (navegador) dá o mesmo monthly_* do servidor nos quatro dias."""
        states = {day: self.store.snapshot(day) for day in ('2026-12-28', '2026-12-31', '2027-01-01', '2027-01-02')}
        script = ("const p=require(process.argv[1]);const states=JSON.parse(require('fs').readFileSync(0,'utf8'));const out={};"
                  "for(const [d,s] of Object.entries(states)){const r=p.recalculate(s);out[d]=[r.monthly_received_cents,r.monthly_pending_cents,r.monthly_gap_cents];}"
                  "process.stdout.write(JSON.stringify(out));")
        done = subprocess.run([NODE, '-e', script, str(ROOT / 'static' / 'presentation.js')], input=json.dumps(states),
                              capture_output=True, text=True, check=True)
        browser = json.loads(done.stdout)
        for day, state in states.items():
            with self.subTest(day=day):
                self.assertEqual(browser[day], [state['monthly_received_cents'], state['monthly_pending_cents'], state['monthly_gap_cents']])


@unittest.skipUnless(NODE, 'precisa do Node')
class ParityTest(unittest.TestCase):
    def test_constant_and_rule_are_the_same_in_the_browser(self):
        source = (ROOT / 'static' / 'presentation.js').read_text()
        self.assertEqual(re.findall(r"PROJETOS_NA_META_DO_MES_DESDE='([^']*)'", source), [PROJETOS_NA_META_DO_MES_DESDE])
        cases = [(c, m) for c in ('salary', 'project', 'freelance', None) for m in ('2026-11', '2026-12', '2026-12-31', '2027-01', '2027-01-01', '2028-06', '')]
        script = ("const p=require(process.argv[1]);const cases=JSON.parse(require('fs').readFileSync(0,'utf8'));"
                  "process.stdout.write(JSON.stringify(cases.map(([c,m])=>[p.countsInMonthly(c,m),p.projectsInMonthly(m)])));")
        done = subprocess.run([NODE, '-e', script, str(ROOT / 'static' / 'presentation.js')], input=json.dumps(cases),
                              capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(done.stdout), [[counts_in_monthly(c, m), projects_in_monthly(m)] for c, m in cases])


class ChatTest(StoreTest):
    """O chat diz a mesma regra e o mesmo número do painel, datado pelo mês do painel."""

    def reply(self, day, text):
        return chat_rules.interpret(text, self.store.snapshot(day))['reply']

    def test_month_gap_label_and_number_are_the_panel_ones(self):
        dez = self.reply('2026-12-31', 'quanto falta?')
        self.assertIn('Meta de dezembro (só freelances): R$ 3.000,00.', dez)
        self.assertIn('Recebido R$ 100,00 · programado R$ 0,00.', dez)
        self.assertNotIn('projetos', dez)
        jan = self.reply('2027-01-02', 'quanto falta?')
        self.assertIn('Meta do mês (projetos e freelances) de janeiro: R$ 3.000,00.', jan)
        self.assertIn('Recebido R$ 300,00 · programado R$ 570,00.', jan)

    def test_project_simulation_reduces_the_month_only_from_january(self):
        dez = self.reply('2026-12-31', 'e se eu receber 500 de projeto?')
        self.assertIn('A meta do mês só conta freelance e continuaria com R$ 2.900,00 faltando.', dez)
        jan = self.reply('2027-01-02', 'e se eu receber 500 de projeto?')
        self.assertIn('faltariam R$ 2.200,00 no mês só com o recebido (R$ 1.630,00 contando o programado)', jan)  # D12 (Rei 3)
        salario = self.reply('2027-01-02', 'e se eu receber 500 de salario?')
        self.assertIn('A meta do mês não conta salário e continuaria com R$ 2.700,00 faltando só com o recebido (R$ 2.130,00 contando o programado).', salario)


class DocsTest(unittest.TestCase):
    """Textos de operação acompanham o corte: nada promete só freelances a partir de jan/2027."""
    base = Path(__file__).resolve().parents[1]

    def test_hosting_describes_the_dated_received(self):
        text = (self.base / 'HOSPEDAGEM.md').read_text(encoding='utf-8')
        self.assertNotIn('alvo, recebido em freelances,', text)
        self.assertIn('até dez/2026 só freelances; a partir de jan/2027 projetos e freelances', text)

    def test_roteiro_check_after_install_is_dated(self):
        text = (self.base / 'deploy' / 'versao-3.11.0' / 'ROTEIRO.md').read_text(encoding='utf-8')
        passo = text.split('## 4. Instalar', 1)[1].split('## 5.', 1)[0]
        for piece in ('Em dezembro', 'Em janeiro', 'Meta do mês (projetos e freelances)', 'Meta de freelance · dezembro'):
            self.assertIn(piece, passo)


if __name__ == '__main__':
    unittest.main()
