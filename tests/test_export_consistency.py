"""Somas da tela, da planilha (XLSX), da exportação JSON e do relatório de Registros batem entre si (auditoria, issue #59).

Cenários com dados fictícios: lançamento cancelado, desfeito, duplicado e depois cancelado, valores sem data exata com e
sem a opção marcada, filtros por cliente e por tipo de renda, e as duas datas (recebimento e trabalho). Os valores esperados
são somados à mão nos comentários. O PDF é a impressão do navegador da mesma tela: tests/browser/work-earnings.cjs confere
que a folha impressa traz os mesmos totais e lançamentos.
"""
import copy
import io
import json
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree

from calculations import income_category
from domain import Store
from same_job_answer import answer

ROOT = Path(__file__).resolve().parents[1]
CONFIG = json.loads((ROOT / 'config.example.json').read_text())
CONFIG.update(owner='Pessoa fictícia', schedule=[], goal_start='2026-10-01', goal_deadline='2027-03-31')
DAY = '2026-12-20'
MAIN = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
SEED = [
    # Importados só com o mês (recebido sem dia exato): dezembro e novembro.
    {'source': 'Importada', 'label': 'Lote dezembro', 'amount_cents': 50000, 'status': 'received', 'received_on': '2026-12-01', 'due_on': None},
    {'source': 'Importada', 'label': 'Lote novembro', 'amount_cents': 30000, 'status': 'received', 'received_on': '2026-11-01', 'due_on': None},
]


def read_xlsx(data):
    book = zipfile.ZipFile(io.BytesIO(data))
    names = [s.get('name') for s in ElementTree.fromstring(book.read('xl/workbook.xml')).iter(MAIN + 'sheet')]
    sheets = {}
    for number, name in enumerate(names, start=1):
        rows = []
        for row in ElementTree.fromstring(book.read(f'xl/worksheets/sheet{number}.xml')).iter(MAIN + 'row'):
            values = {}
            for cell in row.iter(MAIN + 'c'):
                column = ''.join(ch for ch in cell.get('r') if ch.isalpha())
                index = 0
                for ch in column:
                    index = index * 26 + ord(ch) - 64
                values[index - 1] = ''.join(t.text or '' for t in cell.iter(MAIN + 't')) if cell.get('t') == 'inlineStr' else float(cell.find(MAIN + 'v').text)
            rows.append([values.get(i) for i in range(max(values) + 1)] if values else [])
        sheets[name] = rows
    return sheets


def cents(value):
    return round(value * 100)


class ExportConsistencyTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        clock = patch('domain.today', return_value=DAY)
        clock.start()
        self.addCleanup(clock.stop)
        self.store = Store(tmp.name, {**copy.deepcopy(CONFIG), 'seed': copy.deepcopy(SEED)})
        buffet = self.store.add_workplace({'name': 'Buffet Exemplo', 'category': 'freelance', 'mode': 'fixed', 'amount': '250'})
        bar = self.store.add_workplace({'name': 'Bar Exemplo', 'category': 'freelance', 'mode': 'hourly', 'amount': '30'})
        launch = lambda **payload: self.apply(payload)
        # Mantidos: A (Buffet, 250,00 recebido em 05/12), B (projeto, 400,00 a receber em 20/12, sem dia do trabalho),
        # F (salário, 3.000,00 recebido em 05/12).
        launch(kind='payment', income_category='freelance', workplace_id=buffet, source='Buffet Exemplo', label='Evento A', amounts=['250'],
               date='2026-12-05', work_date='2026-12-05')
        launch(kind='pending', income_category='project', source='Projeto Exemplo', label='Entrega B', amounts=['400'], date='2026-12-20')
        launch(kind='payment', income_category='salary', source='Empresa Exemplo', label='Salário F', amounts=['3000'], date='2026-12-05')
        # C: Bar, 90,00, cancelado.
        c = launch(kind='payment', income_category='freelance', workplace_id=bar, source='Bar Exemplo', label='Turno C', hours='3', amounts=['90'],
                   date='2026-12-07', work_date='2026-12-07')
        self.cancel(c, 'cancela-c')
        # D: Buffet, 120,00, desfeito logo depois.
        d_key = self.store.proposal({'kind': 'payment', 'income_category': 'freelance', 'workplace_id': buffet, 'source': 'Buffet Exemplo',
                                     'label': 'Extra D', 'amounts': ['120'], 'date': '2026-12-08', 'work_date': '2026-12-08'})
        self.store.apply(d_key)
        with self.store.connection() as db:
            event = db.execute('SELECT id FROM action_events WHERE request_key=?', (d_key,)).fetchone()['id']
        self.store.command({'action': 'undo', 'event_id': event, 'request_key': 'desfaz-d'})
        # E: o mesmo evento A lançado de novo (duplicado) e depois cancelado.
        e = launch(kind='payment', income_category='freelance', workplace_id=buffet, source='Buffet Exemplo', label='Evento A', amounts=['250'],
                   date='2026-12-05', work_date='2026-12-05')
        self.cancel(e, 'cancela-e')

    def apply(self, payload):
        # Com lançamento do mesmo cliente e dia, a 3.6.0 pergunta "É o mesmo trabalho?" (#58): aqui cada lançamento é outro
        # trabalho ("Não"), como a base fictícia foi montada (o duplicado E é cancelado depois).
        key = self.store.proposal(payload)
        answer(self.store, key, same_job=False)
        with self.store.connection() as db:
            return db.execute('SELECT entity_id FROM action_events WHERE request_key=?', (key,)).fetchone()['entity_id']

    def cancel(self, ident, key):
        row = next(r for r in self.store.snapshot(DAY)['ledger'] if r['id'] == ident)
        self.store.command({'action': 'cancel', 'id': row['id'], 'revision': row['revision'], 'request_key': key})

    def check(self, filters, received, to_receive, cancelled):
        """Tela, planilha e lista batem com a soma feita à mão."""
        report = self.store.earnings_report(filters, DAY)
        t = report['totals']
        self.assertEqual((t['received_cents'], t['to_receive_cents'], t['total_cents']), (received, to_receive, received + to_receive), 'tela')
        self.assertEqual((t['cancelled_count'], t['cancelled_cents']), cancelled, 'cancelados fora dos totais')
        self.assertEqual(sum(r['amount_cents'] for r in report['rows'] if r['status'] != 'cancelled'), received + to_receive, 'lista da tela')
        _, data, _ = self.store.earnings_spreadsheet(filters, DAY)
        book = read_xlsx(data)
        summary = {row[0]: row[1:] for row in book['Resumo'] if row}
        self.assertEqual(cents(summary['Recebido'][0]), received, 'planilha: recebido')
        self.assertEqual(cents(summary['A receber'][0]) + cents(summary['Agendado'][0]), to_receive, 'planilha: a receber')
        self.assertEqual(cents(summary['Total (recebido + a receber + agendado)'][0]), received + to_receive, 'planilha: total')
        self.assertEqual((int(summary['Cancelados (fora dos totais)'][1]), cents(summary['Cancelados (fora dos totais)'][0])), cancelled, 'planilha: cancelados')
        entries = book['Lançamentos'][1:]
        self.assertEqual(sum(cents(row[6]) for row in entries if row[5] != 'Cancelado'), received + to_receive, 'planilha: lançamentos')
        self.assertEqual(len(entries), len(report['rows']))
        by_client = sum(cents(row[4]) for row in book['Por cliente'][1:])
        self.assertEqual(by_client, received + to_receive, 'planilha: por cliente')
        return report

    def json_total(self, source=None, category=None):
        """Soma da exportação JSON (backup), lançamentos não cancelados, com os mesmos filtros."""
        tables = self.store.export()['tables']
        categories = {r['key'].split(':', 1)[1]: r['value'] for r in tables['meta'] if r['key'].startswith('income_category:')}
        total = 0
        for row in tables['ledger']:
            if row['status'] == 'cancelled':
                continue
            kind = income_category({**row, **({'income_category': categories[row['id']]} if row['id'] in categories else {})})
            if source and row['source'] != source or category and kind != category:
                continue
            total += row['amount_cents']
        return total

    def test_whole_history_matches_spreadsheet_json_and_hand_sum(self):
        # À mão, todo o histórico: recebido 500 + 300 (importados) + 250 (A) + 3.000 (F) = 4.050,00; a receber 400,00 (B).
        # Cancelados: C 90,00 + D 120,00 (desfeito) + E 250,00 (duplicado) = 460,00 em 3 lançamentos.
        self.check({'period': 'all'}, 405000, 40000, (3, 46000))
        self.assertEqual(self.json_total(), 445000, 'exportação JSON: mesma soma da tela')

    def test_month_with_and_without_values_without_exact_day(self):
        # Dezembro com a opção marcada: 500 (importado de dezembro) + 250 + 3.000 = 3.750,00 recebidos; 400,00 a receber.
        self.check({}, 375000, 40000, (3, 46000))
        # Sem a opção: o importado de dezembro sai do total. 3.250,00 recebidos.
        self.check({'include_undated': False}, 325000, 40000, (3, 46000))
        # Novembro: só o importado de novembro (300,00), e só com a opção.
        self.check({'period': 'previous'}, 30000, 0, (0, 0))
        self.check({'period': 'previous', 'include_undated': False}, 0, 0, (0, 0))

    def test_filters_by_client_and_income_type(self):
        # Buffet: A 250,00; D (desfeito) e E (duplicado) cancelados, 120,00 + 250,00.
        self.check({'period': 'all', 'source': 'Buffet Exemplo'}, 25000, 0, (2, 37000))
        self.assertEqual(self.json_total(source='Buffet Exemplo'), 25000)
        # Projeto: B 400,00 a receber. Salário: F 3.000,00.
        self.check({'period': 'all', 'income_category': 'project'}, 0, 40000, (0, 0))
        self.assertEqual(self.json_total(category='project'), 40000)
        self.check({'period': 'all', 'income_category': 'salary'}, 300000, 0, (0, 0))
        self.assertEqual(self.json_total(category='salary'), 300000)
        # Freelance: importados 800,00 (nome "Importada" sem cadastro conta como freelance) + A 250,00.
        self.check({'period': 'all', 'income_category': 'freelance'}, 105000, 0, (3, 46000))
        self.assertEqual(self.json_total(category='freelance'), 105000)

    def test_work_date_counts_values_without_work_day_by_their_month(self):
        # Pela data do trabalho, em dezembro: A (05/12) com dia; B (projeto sem dia do trabalho) pelo mês da previsão, 12/2026;
        # F (salário sem dia do trabalho) e o importado de dezembro pelo mês do recebimento. Importado de novembro: fora.
        # Recebido: 250 + 3.000 + 500 = 3.750,00; a receber: 400,00.
        self.check({'basis': 'work'}, 375000, 40000, (3, 46000))
        # Sem a opção: só A, com dia trabalhado.
        self.check({'basis': 'work', 'include_undated': False}, 25000, 0, (3, 46000))
        # Novembro: só o importado de novembro, pelo mês dele.
        self.check({'basis': 'work', 'period': 'previous'}, 30000, 0, (0, 0))

    def test_records_report_and_the_screen_agree(self):
        """Registros (servidor e tela) usa a mesma regra: sem dia exato, entra pelo mês dele (auditoria, issue #59)."""
        state = self.store.snapshot(DAY)
        for basis in ('payment', 'work'):
            for include in (True, False):
                for start, end in (('2026-12-01', '2026-12-31'), ('2026-11-01', '2026-11-30'), ('2026-10-01', '2026-10-31')):
                    with self.subTest(basis=basis, include=include, start=start):
                        records = self.store.report({'from': start, 'to': end, 'basis': basis, 'include_undated': include})
                        period = 'month' if start == '2026-12-01' else 'previous' if start == '2026-11-01' else 'range'
                        filters = {'period': period, 'basis': basis, 'include_undated': include}
                        if period == 'range':
                            filters.update({'from': start, 'to': end})
                        screen = self.store.earnings_report(filters, DAY)['totals']
                        self.assertEqual((records['totals']['received_cents'], records['totals']['pending_cents'] + records['totals']['scheduled_cents']),
                                         (screen['received_cents'], screen['to_receive_cents']))
        # Outubro não tem nada: nenhum valor de outro mês entra (antes, pela data do trabalho, entravam todos os sem dia).
        october = self.store.report({'from': '2026-10-01', 'to': '2026-10-31', 'basis': 'work', 'include_undated': True})
        self.assertEqual((october['totals']['mapped_cents'], october['undated']['count']), (0, 0))
        # A tela de Registros (presentation.js) dá o mesmo que o servidor.
        script = ("const P=require('./static/presentation.js');const s=JSON.parse(require('fs').readFileSync(0,'utf8'));const out=[];"
                  "for(const basis of ['payment','work'])for(const include of [true,false])for(const [from,to] of [['2026-12-01','2026-12-31'],['2026-11-01','2026-11-30'],['2026-10-01','2026-10-31']]){"
                  "const r=P.report(s,{from,to,basis,include_undated:include});out.push([basis,include,from,r.totals.received_cents,r.totals.pending_cents+r.totals.scheduled_cents,r.undated.count])}"
                  "console.log(JSON.stringify(out))")
        done = subprocess.run(['node', '-e', script], input=json.dumps(state), cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        for basis, include, start, received, to_receive, undated in json.loads(done.stdout):
            end = {'2026-12-01': '2026-12-31', '2026-11-01': '2026-11-30', '2026-10-01': '2026-10-31'}[start]
            server = self.store.report({'from': start, 'to': end, 'basis': basis, 'include_undated': include})
            self.assertEqual((received, to_receive, undated), (server['totals']['received_cents'], server['totals']['pending_cents'] + server['totals']['scheduled_cents'],
                                                               server['undated']['count']), (basis, include, start))


class ValueWithoutAnyMonthTest(unittest.TestCase):
    def test_value_without_any_date_never_enters_a_period(self):
        # Previsto importado sem data nenhuma (75,00): não tem mês, então não entra em período nenhum, só em "Todo o histórico",
        # e é avisado. Antes, pela data do trabalho ou com a opção marcada em Registros, entrava em qualquer período.
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        seed = [{'source': 'Importada', 'label': 'Sem data', 'amount_cents': 7500, 'status': 'pending', 'received_on': None, 'due_on': None}]
        with patch('domain.today', return_value=DAY):
            store = Store(tmp.name, {**copy.deepcopy(CONFIG), 'seed': seed})
            for basis in ('payment', 'work'):
                with self.subTest(basis=basis):
                    records = store.report({'from': '2026-12-01', 'to': '2026-12-31', 'basis': basis, 'include_undated': True})
                    self.assertEqual((records['totals']['mapped_cents'], records['undated']['count'], records['no_month']['mapped_cents']), (0, 0, 7500))
                    screen = store.earnings_report({'basis': basis}, DAY)
                    self.assertEqual((screen['totals']['total_cents'], screen['outside']), (0, {'count': 1, 'cents': 7500}))
            self.assertEqual(store.earnings_report({'period': 'all'}, DAY)['totals']['to_receive_cents'], 7500)


if __name__ == '__main__':
    unittest.main()
