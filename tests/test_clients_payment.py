"""Forma de pagamento por cliente (issue #34): contador, cadastro e lançamento manual.

Banco temporário e dados fictícios ("Cliente Exemplo", "Bar Teste", R$ 80/h). Nenhuma rede.
"""
import copy
import json
import tempfile
import unittest
import uuid
from pathlib import Path

import ai_agent
import server
from domain import Store

ROOT = Path(__file__).resolve().parents[1]
CONFIG = json.loads((ROOT / 'config.example.json').read_text())
CONFIG.update(owner='Pessoa fictícia', seed=[], schedule=[], monthly_goals={'2026-12': 300000})
DAY = '2026-12-10'


class ClientCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(self.tmp.name, copy.deepcopy(CONFIG))

    def client(self, name, category, mode, cents):
        """Cadastro direto na tabela: a tela e a rota de cadastro têm testes próprios."""
        ident = uuid.uuid4().hex
        with self.store.connection() as db:
            db.execute('INSERT INTO workplaces(id,name,mode,amount_cents,commission_divisor,category) VALUES(?,?,?,?,NULL,?)', (ident, name, mode, cents, category))
        return ident

    def act(self, **payload):
        return self.store.apply(self.store.proposal(payload))

    def ledger(self, day=DAY):
        return self.store.snapshot(day)['ledger']

    def terms(self, entry_id):
        with self.store.connection() as db:
            row = db.execute('SELECT * FROM entry_terms WHERE entry_id=?', (entry_id,)).fetchone()
        return dict(row) if row else None

    def financial(self):
        exported = self.store.export()['tables']
        return {name: exported[name] for name in ('ledger', 'entry_terms', 'shifts', 'agenda', 'job_dates')}


class CounterByClientTest(ClientCase):
    def test_start_without_a_job_is_refused_instead_of_assuming_rt166(self):
        with self.assertRaisesRegex(ValueError, 'Escolha em qual trabalho'):
            self.act(kind='start', date=DAY, start_time='10:00')
        self.assertIsNone(self.store.snapshot(DAY)['active_shift'])

    def test_project_by_the_hour_uses_the_counter_and_becomes_a_project_entry(self):
        project = self.client('Cliente Exemplo', 'project', 'hourly', 8000)
        # Uma agenda de freelance com o mesmo nome e dia não é destino das horas de projeto: a agenda é só de freelance.
        with self.store.connection() as db:
            db.execute('INSERT INTO agenda VALUES(?,?,0)', ('agenda-x', json.dumps({'date': DAY, 'place': 'Cliente Exemplo', 'workplace_id': None, 'state': 'confirmed',
                                                                                     'status': 'Confirmado por você', 'time_note': ''})))
        message = self.act(kind='start', date=DAY, start_time='10:00', workplace_id=project)
        self.assertIn('Contador do projeto Cliente Exemplo iniciado às 10:00', message)
        active = self.store.snapshot(DAY)['active_shift']
        self.assertEqual((active['category'], active['rate_cents'], active['fixed_cents'], active['commission_divisor']), ('project', 8000, 0, None))
        closed = self.act(kind='close', date=DAY, end_time='13:30', payment_date='2026-12-15')
        self.assertEqual(closed, 'Contador encerrado: 3h30 × R$ 80,00/h = R$ 280,00 a receber do projeto. Quando o pagamento entrar, marque como recebido.')
        state = self.store.snapshot(DAY)
        entry = state['ledger'][0]
        self.assertEqual((entry['source'], entry['label'], entry['amount_cents'], entry['status'], entry['due_on'], entry['income_category']),
                         ('Cliente Exemplo', 'Horas de 10/12 — 3h30', 28000, 'pending', '2026-12-15', 'project'))
        terms = self.terms(entry['id'])
        self.assertEqual((terms['workplace_id'], terms['mode'], terms['rate_cents'], terms['minutes']), (project, 'hourly', 8000, 210))
        # Fora da meta mensal de freelance; dentro da meta geral.
        self.assertEqual((state['monthly_pending_cents'], state['pending_cents']), (0, 28000))
        self.assertEqual(json.loads(self.store.export()['tables']['agenda'][0]['payload'])['state'], 'confirmed', 'a agenda não foi tocada')

    def test_project_with_a_fixed_value_is_launched_per_delivery_without_counter(self):
        fixed = self.client('Estudio Fixo', 'project', 'fixed', 50000)
        with self.assertRaisesRegex(ValueError, 'Projeto de valor fixo é lançado por entrega'):
            self.act(kind='start', date=DAY, start_time='10:00', workplace_id=fixed)
        self.assertIsNone(self.store.snapshot(DAY)['active_shift'])

    def test_freelance_counter_records_category_and_terms_of_the_shift(self):
        bar = self.client('Bar Teste', 'freelance', 'hourly', 3000)
        self.act(kind='start', date=DAY, start_time='18:00', workplace_id=bar)
        self.act(kind='close', date=DAY, end_time='22:00', payment_date=DAY)
        entry = self.ledger()[0]
        self.assertEqual((entry['amount_cents'], entry['income_category'], entry['label']), (12000, 'freelance', 'Turno de 10/12 — 4h00'))
        self.assertEqual({k: self.terms(entry['id'])[k] for k in ('mode', 'rate_cents', 'minutes')}, {'mode': 'hourly', 'rate_cents': 3000, 'minutes': 240})
        self.assertEqual(self.store.snapshot(DAY)['monthly_pending_cents'], 12000)
        # Freelance de valor fixo por turno continua como antes.
        self.act(kind='start', date=DAY, start_time='23:00', workplace_id='aplus', fixed_amount='180')
        self.act(kind='close', date='2026-12-11', end_time='02:00', payment_date='2026-12-11')
        fixed = self.ledger('2026-12-11')[0]
        self.assertEqual((fixed['amount_cents'], fixed['income_category']), (18000, 'freelance'))
        self.assertEqual({k: self.terms(fixed['id'])[k] for k in ('mode', 'rate_cents', 'minutes')}, {'mode': 'fixed', 'rate_cents': 18000, 'minutes': 180})

    def test_same_guards_for_every_counter(self):
        project = self.client('Cliente Exemplo', 'project', 'hourly', 8000)
        with self.assertRaisesRegex(ValueError, 'no futuro'):
            self.act(kind='start', date='2099-01-01', start_time='10:00', workplace_id=project)
        self.act(kind='start', date=DAY, start_time='10:00', workplace_id=project)
        # Um contador aberto por vez, seja de projeto ou de freelance.
        for place in ('rt166', project):
            with self.assertRaisesRegex(ValueError, 'Já existe um turno em andamento'):
                self.act(kind='start', date=DAY, start_time='11:00', workplace_id=place)
        with self.assertRaisesRegex(ValueError, 'Confira as datas'):
            self.act(kind='close', date='2026-12-12', end_time='10:01')  # mais de 36 horas
        with self.assertRaisesRegex(ValueError, 'exclusivas da RT166'):
            self.act(kind='close', date=DAY, end_time='12:00', closed_total='100')
        self.assertEqual(self.store.snapshot(DAY)['active_shift']['workplace_id'], project)

    def test_offline_rules_and_ai_answers_do_not_assume_a_place(self):
        # O modo sem IA trata "exemplo" como simulação: aqui o cliente fictício tem outro nome.
        project = self.client('Cliente Alfa', 'project', 'hourly', 8000)
        fixed = self.client('Estudio Fixo', 'project', 'fixed', 50000)
        state = self.store.snapshot(DAY)
        reply, proposal = server.offline('entrei 18h10', state, ['foto'])
        self.assertEqual((reply[:16], proposal), ('Em qual trabalho', None))
        reply, proposal = server.offline('entrei 18h10 no cliente alfa', state, ['foto'])
        self.assertEqual(proposal['workplace_id'], project)
        self.assertIsNone(server.offline('entrei 18h10 no estudio fixo', state, ['foto'])[1])
        answer = {key: None for key in ai_agent.PROPERTIES}
        answer.update(reply='Iniciar.', kind='start', date=DAY, start_time='10:00', amounts=[], ticket_refs=[])
        for place, expected in ((None, 'Em qual trabalho'), ('rt-inexistente', 'Em qual trabalho'), (fixed, 'Projeto de valor fixo')):
            reply, proposal = ai_agent.validate_answer({**answer, 'workplace_id': place}, state, [])
            self.assertEqual((reply.startswith(expected), proposal), (True, None))
        self.assertEqual(ai_agent.validate_answer({**answer, 'workplace_id': project}, state, [])[1]['workplace_id'], project)


if __name__ == '__main__':
    unittest.main()
