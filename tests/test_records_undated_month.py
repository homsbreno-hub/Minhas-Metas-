"""Registros (servidor e tela): valor sem dia exato entra no período pelo mês dele, também pela data do trabalho (#59).

Regra do dono (comentário de 24/12/2026 na issue #59): pela data do trabalho, com "Incluir valores sem data exata" marcado,
um lançamento sem dia de trabalho entra no mês do recebimento; se ainda não foi recebido, no mês da data prevista. Mês de
outro período não conta. Sem mês nenhum, não entra em período nenhum e a tela avisa à parte (``no_month``). Com a opção
desmarcada, fica fora. Pela data de recebimento continua valendo o mês do recebido importado.

Antes, pela data do trabalho, todo lançamento sem dia trabalhado entrava em qualquer período. Os cenários são os mesmos do
PR #53 (tests/test_export_consistency.py), com dados fictícios e os valores esperados somados à mão nos comentários.
"""
import copy
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from calculations import month_overlaps, undated_month
from domain import Store
from same_job_answer import answer

ROOT = Path(__file__).resolve().parents[1]
CONFIG = json.loads((ROOT / 'config.example.json').read_text())
CONFIG.update(owner='Pessoa fictícia', schedule=[], goal_start='2026-10-01', goal_deadline='2027-03-31')
DAY = '2026-12-20'
SEED = [
    # Importados só com o mês (recebido sem dia exato): dezembro e novembro.
    {'source': 'Importada', 'label': 'Lote dezembro', 'amount_cents': 50000, 'status': 'received', 'received_on': '2026-12-01', 'due_on': None},
    {'source': 'Importada', 'label': 'Lote novembro', 'amount_cents': 30000, 'status': 'received', 'received_on': '2026-11-01', 'due_on': None},
]
MONTHS = {'dezembro': ('2026-12-01', '2026-12-31'), 'novembro': ('2026-11-01', '2026-11-30'), 'outubro': ('2026-10-01', '2026-10-31')}
# À mão, (recebido, a receber + agendado, quantos sem dia entram pelo mês) por data, opção e mês:
#  - recebimento, dezembro: importado de dezembro 500 + A 250 + F 3.000 = 3.750,00; B 400,00 a receber (previsto 20/12);
#    sem a opção, o importado sai: 3.250,00. Novembro: só o importado de novembro (300,00), e só com a opção.
#  - trabalho, dezembro: A 250 (dia 05/12); sem dia trabalhado, pelo mês: F 3.000 e o importado de dezembro 500 pelo mês do
#    recebimento, B 400 pelo da previsão. Recebido 3.750,00; a receber 400,00. Sem a opção, só A. Novembro: o importado
#    de novembro, pelo mês dele. Outubro: nada (antes entravam todos os sem dia, 4.200,00).
EXPECTED = {
    ('payment', True, 'dezembro'): (375000, 40000, 1), ('payment', False, 'dezembro'): (325000, 40000, 1),
    ('payment', True, 'novembro'): (30000, 0, 1), ('payment', False, 'novembro'): (0, 0, 1),
    ('payment', True, 'outubro'): (0, 0, 0), ('payment', False, 'outubro'): (0, 0, 0),
    ('work', True, 'dezembro'): (375000, 40000, 3), ('work', False, 'dezembro'): (25000, 0, 3),
    ('work', True, 'novembro'): (30000, 0, 1), ('work', False, 'novembro'): (0, 0, 1),
    ('work', True, 'outubro'): (0, 0, 0), ('work', False, 'outubro'): (0, 0, 0),
}


def screen_reports(state, cases):
    """Roda o relatório da tela de Registros (static/presentation.js) no Node, com o mesmo estado do servidor."""
    script = ("const P=require('./static/presentation.js');const input=JSON.parse(require('fs').readFileSync(0,'utf8'));"
              "console.log(JSON.stringify(input.cases.map(f=>P.report(input.state,f))))")
    done = subprocess.run(['node', '-e', script], input=json.dumps({'state': state, 'cases': cases}), cwd=ROOT,
                          capture_output=True, text=True, timeout=60)
    if done.returncode:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout)


class UndatedMonthRuleTest(unittest.TestCase):
    def test_known_month_by_basis(self):
        received = {'received_on': '2026-12-01', 'due_on': '2026-11-10'}
        scheduled = {'received_on': None, 'due_on': '2027-01-05'}
        self.assertEqual(undated_month(received, 'payment', True), '2026-12')
        self.assertEqual(undated_month(received, 'work', True), '2026-12')
        self.assertEqual(undated_month(scheduled, 'work', False), '2027-01')
        self.assertIsNone(undated_month(scheduled, 'payment', False))  # pelo recebimento, a previsão já é a data do critério
        self.assertIsNone(undated_month({'received_on': None, 'due_on': None}, 'work', False))
        self.assertIsNone(undated_month({'received_on': '2026-13-01'}, 'work', True))
        self.assertTrue(month_overlaps('2026-12', '2026-12-31', '2027-01-15'))
        self.assertFalse(month_overlaps('2026-11', '2026-12-01', '2026-12-31'))


class RecordsByMonthTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        clock = patch('domain.today', return_value=DAY)
        clock.start()
        self.addCleanup(clock.stop)
        self.store = Store(tmp.name, {**copy.deepcopy(CONFIG), 'seed': copy.deepcopy(SEED)})
        buffet = self.store.add_workplace({'name': 'Buffet Exemplo', 'category': 'freelance', 'mode': 'fixed', 'amount': '250'})
        bar = self.store.add_workplace({'name': 'Bar Exemplo', 'category': 'freelance', 'mode': 'hourly', 'amount': '30'})
        # A (Buffet, 250,00 recebido e trabalhado em 05/12), B (projeto, 400,00 a receber em 20/12, sem dia do trabalho),
        # F (salário, 3.000,00 recebido em 05/12, sem dia do trabalho).
        self.apply(kind='payment', income_category='freelance', workplace_id=buffet, source='Buffet Exemplo', label='Evento A', amounts=['250'],
                   date='2026-12-05', work_date='2026-12-05')
        self.apply(kind='pending', income_category='project', source='Projeto Exemplo', label='Entrega B', amounts=['400'], date='2026-12-20')
        self.apply(kind='payment', income_category='salary', source='Empresa Exemplo', label='Salário F', amounts=['3000'], date='2026-12-05')
        # C: Bar, 90,00, cancelado; E: o evento A lançado de novo (duplicado) e cancelado. Cancelados ficam fora dos totais.
        # Com a pergunta "É o mesmo trabalho?" (#58), E é lançado com "Não", que grava o lançamento separado do cenário.
        self.cancel(self.apply(kind='payment', income_category='freelance', workplace_id=bar, source='Bar Exemplo', label='Turno C', amounts=['90'],
                               date='2026-12-07', work_date='2026-12-07'), 'cancela-c')
        self.cancel(self.apply(kind='payment', income_category='freelance', workplace_id=buffet, source='Buffet Exemplo', label='Evento A',
                               amounts=['250'], date='2026-12-05', work_date='2026-12-05', same_job=False), 'cancela-e')

    def apply(self, same_job=None, **payload):
        key = self.store.proposal(payload)
        answer(self.store, key, same_job=same_job)
        with self.store.connection() as db:
            return db.execute('SELECT entity_id FROM action_events WHERE request_key=?', (key,)).fetchone()['entity_id']

    def cancel(self, ident, key):
        row = next(r for r in self.store.snapshot(DAY)['ledger'] if r['id'] == ident)
        self.store.command({'action': 'cancel', 'id': row['id'], 'revision': row['revision'], 'request_key': key})

    def cases(self):
        for (basis, include, month), expected in EXPECTED.items():
            start, end = MONTHS[month]
            yield {'from': start, 'to': end, 'basis': basis, 'include_undated': include}, (basis, include, month), expected

    @staticmethod
    def summary(report):
        t = report['totals']
        return t['received_cents'], t['pending_cents'] + t['scheduled_cents'], report['undated']['count']

    def test_server_counts_values_without_a_day_by_their_month(self):
        for filters, name, expected in self.cases():
            with self.subTest(case=name):
                report = self.store.report(filters)
                self.assertEqual(self.summary(report), expected)
                self.assertEqual(report['totals']['mapped_cents'], expected[0] + expected[1])
                self.assertEqual(sum(r['amount_cents'] for r in report['rows'] if r['status'] != 'cancelled'), expected[0] + expected[1])
                self.assertEqual(report['no_month']['count'], 0)
                # Nenhum lançamento de outro mês: todo sem dia na lista é do mês consultado.
                for row in report['rows']:
                    if row['report_date'] is None:
                        self.assertEqual(undated_month(row, filters['basis'], row['status'] == 'received'), filters['from'][:7])

    def test_screen_gives_the_same_result_as_the_server(self):
        cases = list(self.cases())
        screen = screen_reports(self.store.snapshot(DAY), [filters for filters, _, _ in cases])
        for (filters, name, expected), shown in zip(cases, screen):
            with self.subTest(case=name):
                server = self.store.report(filters)
                self.assertEqual(self.summary(shown), expected)
                self.assertEqual(self.summary(shown), self.summary(server))
                self.assertEqual(shown['no_month'], server['no_month'])
                self.assertEqual(sorted(r['id'] for r in shown['rows']), sorted(r['id'] for r in server['rows']))


class ValueWithoutAnyMonthTest(unittest.TestCase):
    def test_value_without_any_date_never_enters_a_period(self):
        # Previsto importado sem data nenhuma (75,00): não tem mês, então não entra em período nenhum e é avisado à parte.
        # Antes, pela data do trabalho ou com a opção marcada em Registros, entrava em qualquer período.
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        seed = [{'source': 'Importada', 'label': 'Sem data', 'amount_cents': 7500, 'status': 'pending', 'received_on': None, 'due_on': None}]
        with patch('domain.today', return_value=DAY):
            store = Store(tmp.name, {**copy.deepcopy(CONFIG), 'seed': seed})
            cases = [{'from': start, 'to': end, 'basis': basis, 'include_undated': include}
                     for basis in ('payment', 'work') for include in (True, False) for start, end in MONTHS.values()]
            screen = screen_reports(store.snapshot(DAY), cases)
            for filters, shown in zip(cases, screen):
                with self.subTest(filters=filters):
                    records = store.report(filters)
                    for report in (records, shown):
                        self.assertEqual((report['totals']['mapped_cents'], report['undated']['count'], report['rows']), (0, 0, []))
                        self.assertEqual((report['no_month']['count'], report['no_month']['mapped_cents']), (1, 7500))


class NoticeCountsOnlyActiveEntriesTest(unittest.TestCase):
    """#59: o aviso de Registros contava lançamentos cancelados ("R$ 0,00 em 1 lançamento(s)…")."""

    def test_cancelled_entries_stay_out_of_the_notice(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        seed = [
            # Sem data nenhuma: 75,00 previsto e 25,00 previsto que será cancelado.
            {'source': 'Importada', 'label': 'Sem data A', 'amount_cents': 7500, 'status': 'pending', 'received_on': None, 'due_on': None},
            {'source': 'Importada', 'label': 'Sem data B', 'amount_cents': 2500, 'status': 'pending', 'received_on': None, 'due_on': None},
            # Recebido importado só com o mês (dezembro), também cancelado: nenhum sem dia ativo em dezembro.
            {'source': 'Importada', 'label': 'Lote dezembro', 'amount_cents': 50000, 'status': 'received', 'received_on': '2026-12-01', 'due_on': None},
        ]
        with patch('domain.today', return_value=DAY):
            store = Store(tmp.name, {**copy.deepcopy(CONFIG), 'seed': seed})
            for label in ('Sem data B', 'Lote dezembro'):
                row = next(r for r in store.snapshot(DAY)['ledger'] if r['label'] == label)
                store.command({'action': 'cancel', 'id': row['id'], 'revision': row['revision'], 'request_key': 'cancela-' + row['id']})
            state = store.snapshot(DAY)
            filters = {'from': '2026-12-01', 'to': '2026-12-31', 'basis': 'payment', 'include_undated': True}
            server = store.report(filters)
        # À mão: sem data nenhuma, 2 lançamentos, 1 ativo de 75,00; sem dia em dezembro, 1 lançamento, 0 ativo.
        self.assertEqual((server['no_month']['count'], server['no_month']['active_count'], server['no_month']['mapped_cents']), (2, 1, 7500))
        self.assertEqual((server['undated']['count'], server['undated']['active_count'], server['undated']['mapped_cents']), (1, 0, 0))
        script = ("const P=require('./static/presentation.js');const input=JSON.parse(require('fs').readFileSync(0,'utf8'));"
                  "const cash=c=>'R$ '+(c/100).toFixed(2).replace('.',',');const shown=P.report(input.state,input.filters);"
                  "console.log(JSON.stringify({no_month:shown.no_month,undated:shown.undated,notes:P.reportNotes(shown,cash),server:P.reportNotes(input.server,cash)}))")
        done = subprocess.run(['node', '-e', script], input=json.dumps({'state': state, 'filters': filters, 'server': server}), cwd=ROOT,
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        result = json.loads(done.stdout)
        self.assertEqual((result['no_month'], result['undated']), (server['no_month'], server['undated']))
        expected = ['R$ 75,00 em 1 lançamento(s) sem data nenhuma ficam fora de qualquer período.']
        self.assertEqual(result['notes'], expected)  # nenhuma frase sobre o lote de dezembro cancelado
        self.assertEqual(result['server'], expected)


if __name__ == '__main__':
    unittest.main()
