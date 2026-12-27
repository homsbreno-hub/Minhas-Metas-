"""Análises: o recebido separado em salário, projeto e freelance soma o mesmo total recebido do servidor (item 19 da #16).

Antes, "Freelances recebidos" era ``state.received_cents`` menos o recebido da origem "Felhen" (static/analysis.js), e
contava também os projetos e o salário de outra empresa. Agora a tela soma por tipo com a classificação que o servidor já
grava em cada linha (``calculations.income_category``, a mesma de ``goal_totals``), sobre as linhas do mesmo período de
``received_cents``. Nenhum valor do banco muda. Dados fictícios; os esperados estão somados à mão.
"""
import copy
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from calculations import goal_totals, income_category
from domain import Store
from same_job_answer import answer

ROOT = Path(__file__).resolve().parents[1]
CONFIG = json.loads((ROOT / 'config.example.json').read_text())
CONFIG.update(owner='Pessoa fictícia', schedule=[], goal_start='2026-10-01', goal_deadline='2026-12-31')
DAY = '2026-12-20'
# Registros antigos, sem tipo gravado: valem pela regra fixa (Felhen salário, NetEasy projeto, os demais freelance).
SEED = [
    {'source': 'Felhen', 'label': 'Salário antigo', 'amount_cents': 300000, 'status': 'received', 'received_on': '2026-12-05', 'due_on': None},
    {'source': 'NetEasy', 'label': 'Projeto antigo', 'amount_cents': 150000, 'status': 'received', 'received_on': '2026-11-10', 'due_on': None},
    {'source': 'Bar Exemplo', 'label': 'Turno antigo', 'amount_cents': 12000, 'status': 'received', 'received_on': '2026-10-15', 'due_on': None},
    {'source': 'Bar Exemplo', 'label': 'Antes do período', 'amount_cents': 99999, 'status': 'received', 'received_on': '2026-09-30', 'due_on': None},
    {'source': 'Felhen', 'label': 'Salário programado', 'amount_cents': 300000, 'status': 'scheduled', 'received_on': None, 'due_on': '2026-12-30'},
]


def screen_split(state):
    """Roda static/insights.js no Node com o estado do servidor e devolve o recebido por tipo e por origem."""
    script = ("global.MetaPresentation=require('./static/presentation.js');const I=require('./static/insights.js');"
              "const s=JSON.parse(require('fs').readFileSync(0,'utf8'));const a=I.analyze(s);"
              "console.log(JSON.stringify({byType:a.received_by_category,sources:a.sources}))")
    done = subprocess.run(['node', '-e', script], input=json.dumps(state), cwd=ROOT, capture_output=True, text=True, timeout=60)
    if done.returncode:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout)


class AnalisesPorTipoTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        clock = patch('domain.today', return_value=DAY)
        clock.start()
        self.addCleanup(clock.stop)
        self.store = Store(tmp.name, {**copy.deepcopy(CONFIG), 'seed': copy.deepcopy(SEED)})
        self.apply(kind='payment', income_category='project', source='Projeto Exemplo', label='Entrega', amounts=['800'], date='2026-12-10')
        self.apply(kind='payment', income_category='salary', source='Empresa Exemplo', label='Salário', amounts=['2000'], date='2026-11-05')
        self.apply(kind='payment', income_category='freelance', source='Buffet Exemplo', label='Evento', amounts=['250'], date='2026-12-12')
        self.apply(kind='pending', income_category='project', source='Projeto Exemplo', label='A receber', amounts=['400'], date='2026-12-28')
        cancelled = self.apply(kind='payment', income_category='freelance', source='Buffet Exemplo', label='Cancelado', amounts=['50'],
                               date='2026-12-01')
        row = next(r for r in self.store.snapshot()['ledger'] if r['id'] == cancelled)
        self.store.command({'action': 'cancel', 'id': row['id'], 'revision': row['revision'], 'request_key': 'cancela'})

    def apply(self, **payload):
        key = self.store.proposal(payload)
        answer(self.store, key)
        with self.store.connection() as db:
            return db.execute('SELECT entity_id FROM action_events WHERE request_key=?', (key,)).fetchone()['entity_id']

    def test_soma_por_tipo_igual_ao_recebido(self):
        state = self.store.snapshot()
        # Recebido no período: 3.000 + 1.500 + 120 (antigos) + 800 + 2.000 + 250 = 7.670,00.
        self.assertEqual(state['received_cents'], 767000)
        split = screen_split(state)['byType']
        # Salário 3.000 (Felhen antigo) + 2.000 (Empresa Exemplo); projeto 1.500 (NetEasy antigo) + 800; freelance 120 + 250.
        self.assertEqual(split, {'salary': 500000, 'project': 230000, 'freelance': 37000})
        self.assertEqual(sum(split.values()), state['received_cents'])

    def test_mesma_classificacao_e_periodo_do_servidor(self):
        state = self.store.snapshot()
        expected = {}
        for category in ('salary', 'project', 'freelance'):
            rows = [r for r in state['ledger'] if income_category(r) == category]
            expected[category] = goal_totals(rows, DAY, state['goal_start'], state['deadline'], state['goal_cents'], None)['received_cents']
        self.assertEqual(screen_split(state)['byType'], expected)

    def test_conta_antiga_somava_projeto_e_salario(self):
        state = self.store.snapshot()
        split = screen_split(state)
        felhen = next(s['received_cents'] for s in split['sources'] if s['source'] == 'Felhen')
        # Conta antiga: 7.670 − 3.000 = 4.670,00 em "Freelances recebidos", com 2.300 de projetos e 2.000 de salário dentro.
        self.assertEqual(state['received_cents'] - felhen, 467000)
        self.assertEqual(split['byType']['freelance'], 37000)

    def test_a_receber_nao_muda(self):
        state = self.store.snapshot()
        # Cartão "Salário a receber" (app.js): mesma conta de antes, origem Felhen programada ou a receber = 3.000,00.
        felhen_due = sum(r['amount_cents'] for r in state['ledger'] if r['source'].strip().casefold() == 'felhen'
                         and r['status'] in ('pending', 'scheduled'))
        self.assertEqual(felhen_due, 300000)
        self.assertEqual(state['pending_cents'], 300000 + 40000)


if __name__ == '__main__':
    unittest.main()
