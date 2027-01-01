"""Forma de pagamento por cliente (issue #34): contador, cadastro e lançamento manual.

Banco temporário e dados fictícios ("Cliente Exemplo", "Bar Teste", R$ 80/h). Nenhuma rede.
"""
import copy
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import uuid
from pathlib import Path

import ai_agent
import chat_rules
import server
from domain import Store
from same_job_answer import answer, legacy_fixed_shift, question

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

    def act(self, same_job=None, entry=None, **payload):
        # Resposta de "É o mesmo trabalho?" (issue #58) com a prova da pergunta, como a tela.
        return answer(self.store, self.store.proposal(payload), same_job=same_job, same_job_entry=entry)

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
        self.assertIn('Contador de Cliente Exemplo iniciado às 10:00', message)
        active = self.store.snapshot(DAY)['active_shift']
        self.assertEqual((active['category'], active['rate_cents'], active['fixed_cents'], active['commission_divisor']), ('project', 8000, 0, None))
        closed = self.act(kind='close', date=DAY, end_time='13:30', payment_date='2026-12-15')
        self.assertEqual(closed, 'Contador encerrado: 3h30 × R$ 80,00/h = R$ 280,00 a receber do projeto. Marque como recebido quando o pagamento entrar.')
        state = self.store.snapshot(DAY)
        entry = state['ledger'][0]
        self.assertEqual((entry['source'], entry['label'], entry['amount_cents'], entry['status'], entry['due_on'], entry['income_category']),
                         ('Cliente Exemplo', 'Horas de 10/12 — 3h30', 28000, 'pending', '2026-12-15', 'project'))
        terms = self.terms(entry['id'])
        self.assertEqual((terms['workplace_id'], terms['mode'], terms['rate_cents'], terms['minutes']), (project, 'hourly', 8000, 210))
        # Fora da meta mensal de freelance; dentro da meta geral.
        self.assertEqual((state['monthly_pending_cents'], state['pending_cents']), (0, 28000))
        self.assertEqual(json.loads(self.store.export()['tables']['agenda'][0]['payload'])['state'], 'confirmed', 'a agenda não foi tocada')

    def test_project_counter_reuses_the_entry_already_launched_for_the_same_day(self):
        # Revisão: o encerramento sempre criava outro lançamento, e o mesmo trabalho contava duas vezes na meta geral.
        project = self.client('Cliente Exemplo', 'project', 'hourly', 8000)
        self.act(kind='scheduled', income_category='project', workplace_id=project, source='Cliente Exemplo', hours='3:30', date='2026-12-20', work_date=DAY, label='Etapa 1')
        booked = self.ledger()[0]
        self.act(kind='start', date=DAY, start_time='08:00', workplace_id=project)
        # Issue #58: o mesmo cliente e dia já tem um lançamento (3h30 × R$ 80 = R$ 280). Sem resposta, nada muda; "Sim" liga o contador a
        # ele e mantém valor, previsão e descrição; o programado passa a "a receber".
        before = self.financial()
        with self.assertRaisesRegex(ValueError, r'^Já existe R\$ 280,00 da Cliente Exemplo para 10/12\. É o mesmo trabalho\?$'):
            self.act(kind='close', date=DAY, end_time='12:00')
        self.assertEqual(self.financial(), before)
        closed = answer(self.store, next(p['id'] for p in self.store.snapshot(DAY)['pending_proposals'] if p['kind'] == 'close'), same_job=True)
        # Decisão do dono (25/12, item 5): o contador de 4h × R$ 80 = R$ 320 sobre os R$ 280 já lançados deixa R$ 40 a receber, ligados
        # ao contador. Total R$ 320, o valor do contador; os R$ 280 ficam como estão (o programado passa a a receber).
        self.assertEqual(closed, 'Contador encerrado: R$ 320,00 no total. Os R$ 280,00 já lançados são do mesmo trabalho e passaram de programado para a receber; '
                                 'a diferença de R$ 40,00 entra a receber, prevista para 20/12, como o lançamento existente.')
        state = self.store.snapshot(DAY)
        # Bateria 4 (data combinada mantida, #29): a diferença fica com a previsão do lançamento existente (20/12), não a do diálogo.
        self.assertEqual(sorted((r['label'], r['status'], r['amount_cents'], r['due_on'], r['income_category'], bool(r['shift_id'])) for r in state['ledger']),
                         [('Etapa 1', 'pending', 28000, '2026-12-20', 'project', False), ('Horas de 10/12 — 4h00 — diferença', 'pending', 4000, '2026-12-20', 'project', True)])
        self.assertEqual(state['pending_cents'], 32000, 'o trabalho conta uma vez só na meta geral: 280 + 40 = 320')
        # Outro dia, dois lançamentos: "Sim" precisa dizer qual; sem isso, a pergunta volta e nada é gravado.
        for value in ('100', '150'):
            self.act(kind='pending', income_category='project', workplace_id=project, source='Cliente Exemplo', amounts=[value], date='2026-12-20', work_date='2026-12-11', label='x', same_job=False)
        self.act(kind='start', date='2026-12-11', start_time='08:00', workplace_id=project)
        before = self.financial()
        card = self.store.proposal({'kind': 'close', 'date': '2026-12-11', 'end_time': '09:00'})
        asked = question(lambda: self.store.apply(card))
        self.assertEqual(len(asked['candidates']), 2)
        with self.assertRaisesRegex(ValueError, 'mesmo trabalho'):
            self.store.apply(card, same_job=True, same_job_token=asked['token'])  # "Sim" sem dizer qual
        self.assertEqual(self.financial(), before)
        # Só lançamentos do mesmo tipo são candidatos a "mesmo trabalho".
        with self.store.connection() as db:
            self.assertEqual(self.store._same_day_entries(db, 'Cliente Exemplo', '2026-12-11', category='freelance'), [])
            self.assertEqual(len(self.store._same_day_entries(db, 'Cliente Exemplo', '2026-12-11', category='project')), 2)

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
        # Freelance de valor fixo não tem turno (regra do dono); o turno de valor fixo aberto numa versão anterior encerra como antes.
        with self.assertRaisesRegex(ValueError, 'valor fixo'):
            self.act(kind='start', date=DAY, start_time='23:00', workplace_id='aplus', fixed_amount='180')
        legacy_fixed_shift(self.store, 'aplus', DAY, '23:00', 18000)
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


class ClientRegistrationTest(ClientCase):
    def test_new_client_of_each_type_with_each_way_of_paying(self):
        made = {name: self.store.add_workplace(payload) for name, payload in (
            ('hora-freela', {'name': 'Bar Teste', 'category': 'freelance', 'mode': 'hourly', 'amount': '30,00'}),
            ('fixo-freela', {'name': 'Buffet Teste', 'category': 'freelance', 'mode': 'fixed', 'amount': '180'}),
            ('hora-projeto', {'name': 'Cliente Exemplo', 'category': 'project', 'mode': 'hourly', 'amount': '80'}),
            ('fixo-projeto', {'name': 'Estudio Fixo', 'category': 'project', 'mode': 'fixed', 'amount': '0'}))}
        places = {p['id']: p for p in self.store.snapshot(DAY)['workplaces']}
        self.assertEqual({name: (places[i]['category'], places[i]['mode'], places[i]['amount_cents']) for name, i in made.items()},
                         {'hora-freela': ('freelance', 'hourly', 3000), 'fixo-freela': ('freelance', 'fixed', 18000),
                          'hora-projeto': ('project', 'hourly', 8000), 'fixo-projeto': ('project', 'fixed', 0)})
        # Sem tipo informado (chamadas antigas), o cliente é freelance, como antes.
        legacy = self.store.add_workplace({'name': 'Local Antigo', 'mode': 'fixed', 'amount': '100'})
        self.assertEqual(next(p for p in self.store.snapshot(DAY)['workplaces'] if p['id'] == legacy)['category'], 'freelance')

    def test_invalid_registrations_are_refused(self):
        self.store.add_workplace({'name': 'Cliente Exemplo', 'category': 'project', 'mode': 'hourly', 'amount': '80'})
        for payload, message in (({'name': 'cliente exemplo', 'category': 'freelance', 'mode': 'fixed', 'amount': '100'}, 'Já existe um cadastro chamado “Cliente Exemplo”'),
                                 ({'name': 'CLIENTE EXEMPLO', 'category': 'project', 'mode': 'fixed', 'amount': '100'}, 'Cada nome tem um tipo só'),
                                 ({'name': 'Outro', 'category': 'salary', 'mode': 'hourly', 'amount': '10'}, 'Freelance ou Projeto'),
                                 ({'name': 'Outro', 'category': 'project', 'amount': '10'}, 'por hora ou valor fixo'),
                                 ({'name': 'Outro', 'category': 'project', 'mode': 'hourly', 'amount': ''}, 'valor da hora'),
                                 ({'name': 'Outro', 'category': 'project', 'mode': 'hourly', 'amount': '0'}, 'valor positivo'),
                                 ({'name': '', 'category': 'project', 'mode': 'fixed', 'amount': '10'}, 'Informe o nome')):
            with self.subTest(payload=payload):
                with self.assertRaisesRegex(ValueError, message):
                    self.store.add_workplace(payload)
        self.assertEqual(len(self.store.snapshot(DAY)['workplaces']), 3)

    def test_changing_the_way_of_paying_only_affects_what_comes_next(self):
        project = self.store.add_workplace({'name': 'Cliente Exemplo', 'category': 'project', 'mode': 'hourly', 'amount': '80'})
        self.act(kind='start', date=DAY, start_time='08:00', workplace_id=project)
        self.act(kind='close', date=DAY, end_time='10:00', payment_date=DAY)
        self.act(kind='start', date=DAY, start_time='11:00', workplace_id=project)  # contador aberto antes da mudança (outro trabalho do dia)
        before = self.financial()
        changed = self.store.edit_workplace({'id': project, 'mode': 'hourly', 'amount': '100', 'expected': {'mode': 'hourly', 'amount_cents': 8000}, 'request_key': 'muda-1'})
        self.assertEqual(changed, {'changed': True})
        self.assertEqual(self.financial(), before, 'lançamentos, condições e contador aberto ficam com o valor da época')
        self.assertEqual(self.store.snapshot(DAY)['active_shift']['rate_cents'], 8000)
        self.act(kind='close', date=DAY, end_time='12:00', payment_date=DAY, same_job=False)
        self.assertEqual(self.ledger()[0]['amount_cents'], 8000, 'o contador aberto antes da mudança fecha com R$ 80/h')
        self.act(kind='start', date=DAY, start_time='13:00', workplace_id=project)
        self.act(kind='close', date=DAY, end_time='14:00', payment_date=DAY, same_job=False)
        self.assertEqual(self.ledger()[0]['amount_cents'], 10000, 'o contador novo usa R$ 100/h')
        # Repetir o mesmo pedido não muda nada; a mesma chave com outros dados é recusada; dado desatualizado é recusado.
        self.assertEqual(self.store.edit_workplace({'id': project, 'mode': 'hourly', 'amount': '100', 'expected': {'mode': 'hourly', 'amount_cents': 8000}, 'request_key': 'muda-1'}),
                         {'changed': False, 'repeated': True})
        with self.assertRaisesRegex(ValueError, 'outros dados'):
            self.store.edit_workplace({'id': project, 'mode': 'fixed', 'amount': '500', 'expected': {'mode': 'hourly', 'amount_cents': 10000}, 'request_key': 'muda-1'})
        with self.assertRaisesRegex(ValueError, 'mudou em outra ação'):
            self.store.edit_workplace({'id': project, 'mode': 'fixed', 'amount': '500', 'expected': {'mode': 'hourly', 'amount_cents': 8000}, 'request_key': 'muda-2'})
        self.store.edit_workplace({'id': project, 'mode': 'fixed', 'amount': '0', 'expected': {'mode': 'hourly', 'amount_cents': 10000}, 'request_key': 'muda-3'})
        place = next(p for p in self.store.snapshot(DAY)['workplaces'] if p['id'] == project)
        self.assertEqual((place['mode'], place['amount_cents'], place['category']), ('fixed', 0, 'project'))
        with self.store.connection() as db:
            events = [dict(r) for r in db.execute("SELECT * FROM action_events WHERE entity='workplace' ORDER BY revision")]
        self.assertEqual([(json.loads(e['before_json']), json.loads(e['after_json'])) for e in events],
                         [({'mode': 'hourly', 'amount_cents': 8000}, {'mode': 'hourly', 'amount_cents': 10000}),
                          ({'mode': 'hourly', 'amount_cents': 10000}, {'mode': 'fixed', 'amount_cents': 0})])
        with self.assertRaisesRegex(ValueError, 'não pode ser desfeita'):
            self.store.command({'action': 'undo', 'event_id': events[0]['id'], 'request_key': 'desfaz-cadastro'})

    def test_http_routes_register_and_edit_a_client(self):
        app = server.build_server(self.tmp.name + '/http', 0, 'rules')
        thread = threading.Thread(target=app.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(app.server_close)
        self.addCleanup(app.shutdown)
        host = f'127.0.0.1:{app.server_port}'

        def post(path, payload):
            request = urllib.request.Request(f'http://{host}{path}', data=json.dumps(payload).encode(), method='POST',
                                             headers={'Content-Type': 'application/json', 'X-Meta-Request': '1', 'Host': host})
            try:
                with urllib.request.urlopen(request, timeout=10) as response:
                    return response.status, json.loads(response.read())
            except urllib.error.HTTPError as error:
                return error.code, json.loads(error.read())

        status, created = post('/api/workplaces', {'name': 'Cliente Exemplo', 'category': 'project', 'mode': 'hourly', 'amount': '80'})
        self.assertEqual(status, 200)
        status, edited = post('/api/workplace-edit', {'id': created['id'], 'mode': 'fixed', 'amount': '1500', 'expected': {'mode': 'hourly', 'amount_cents': 8000}, 'request_key': 'http-1'})
        self.assertEqual((status, edited['changed']), (200, True))
        self.assertEqual([(p['name'], p['category'], p['mode'], p['amount_cents']) for p in edited['state']['workplaces'] if p['id'] == created['id']],
                         [('Cliente Exemplo', 'project', 'fixed', 150000)])
        status, error = post('/api/workplace-edit', {'id': created['id'], 'mode': 'fixed', 'amount': '10', 'expected': {'mode': 'hourly', 'amount_cents': 8000}, 'request_key': 'http-2'})
        self.assertEqual((status, error['error'][:42]), (400, 'A forma de pagamento deste cliente mudou e'))
        # Revisão: id ou forma esperada fora do formato davam erro 500 (InterfaceError do sqlite3); agora é 400 com a mensagem.
        for bad in ({'id': ['x']}, {'id': {'a': 1}}, {'id': None}, {'expected': 'hourly'}, {'expected': ['hourly', 8000]}):
            with self.subTest(bad=bad):
                payload = {'id': created['id'], 'mode': 'hourly', 'amount': '90', 'expected': {'mode': 'fixed', 'amount_cents': 150000},
                           'request_key': 'http-' + uuid.uuid4().hex, **bad}
                status, error = post('/api/workplace-edit', payload)
                self.assertEqual((status, error['error']), (400, 'Cliente não encontrado. Atualize a página.'))
        # Nada foi gravado: a forma de pagamento continua a de antes (a edição com ela como esperada passa).
        status, edited = post('/api/workplace-edit', {'id': created['id'], 'mode': 'hourly', 'amount': '90', 'expected': {'mode': 'fixed', 'amount_cents': 150000}, 'request_key': 'http-3'})
        self.assertEqual((status, edited['changed']), (200, True))


class ManualLaunchTest(ClientCase):
    def launch(self, **payload):
        base = {'kind': 'pending', 'date': '2026-12-15', 'label': 'Entrega fictícia'}
        ident = self.store.proposal({**base, **payload})
        message = self.store.apply(ident)
        return ident, message, self.ledger()[0]

    def test_hours_times_the_hourly_rate_in_every_written_form(self):
        project = self.store.add_workplace({'name': 'Cliente Exemplo', 'category': 'project', 'mode': 'hourly', 'amount': '80'})
        for hours in ('3:30', '3h30', '3,5', '3.5'):
            with self.subTest(hours=hours):
                _, message, entry = self.launch(income_category='project', workplace_id=project, hours=hours, amounts=['1,00'])
                self.assertEqual((entry['source'], entry['amount_cents'], entry['income_category']), ('Cliente Exemplo', 28000, 'project'))
                self.assertEqual(message, 'R$ 280,00 da Cliente Exemplo: a receber registrado.')
                terms = self.terms(entry['id'])
                self.assertEqual((terms['workplace_id'], terms['mode'], terms['rate_cents'], terms['minutes']), (project, 'hourly', 8000, 210))
        # Freelance por hora também aceita horas.
        bar = self.store.add_workplace({'name': 'Bar Teste', 'category': 'freelance', 'mode': 'hourly', 'amount': '30'})
        _, _, entry = self.launch(income_category='freelance', workplace_id=bar, hours='2', work_date=DAY)
        self.assertEqual((entry['amount_cents'], self.terms(entry['id'])['minutes']), (6000, 120))

    def test_invalid_hours_are_refused_and_nothing_is_written(self):
        project = self.store.add_workplace({'name': 'Cliente Exemplo', 'category': 'project', 'mode': 'hourly', 'amount': '80'})
        fixed = self.store.add_workplace({'name': 'Estudio Fixo', 'category': 'project', 'mode': 'fixed', 'amount': '1500'})
        before = self.financial()
        for hours in ('0', '0:00', '25', '24:01', 'abc', '3:75'):
            with self.subTest(hours=hours):
                with self.assertRaises(ValueError):
                    self.store.proposal({'kind': 'pending', 'date': DAY, 'income_category': 'project', 'workplace_id': project, 'hours': hours})
        with self.assertRaisesRegex(ValueError, 'Horas só valem para cliente'):
            self.launch(income_category='project', workplace_id=fixed, hours='2', amounts=['100'])
        with self.assertRaisesRegex(ValueError, 'Horas só valem'):
            self.launch(income_category='salary', source='Empresa Exemplo', hours='2', amounts=['100'])
        ident = self.store.proposal({'kind': 'pending', 'date': DAY, 'income_category': 'project', 'workplace_id': project, 'hours': '2', 'label': 'x'})
        with self.assertRaisesRegex(ValueError, 'Este lançamento é por horas'):
            self.store.apply(ident, ['999'])
        self.assertEqual(self.financial(), before)
        self.assertEqual(self.store.apply(ident, ['160']), 'R$ 160,00 da Cliente Exemplo: a receber registrado.')

    def test_fixed_value_project_is_one_entry_per_delivery(self):
        fixed = self.store.add_workplace({'name': 'Estudio Fixo', 'category': 'project', 'mode': 'fixed', 'amount': '1500'})
        _, _, first = self.launch(income_category='project', workplace_id=fixed, amounts=['1500'], label='Etapa 1')
        _, _, second = self.launch(income_category='project', workplace_id=fixed, amounts=['1.800,00'], label='Etapa 2')
        rows = [(r['label'], r['amount_cents'], r['income_category']) for r in self.ledger()]
        self.assertEqual(rows, [('Etapa 2', 180000, 'project'), ('Etapa 1', 150000, 'project')])
        self.assertEqual([(self.terms(r['id'])['mode'], self.terms(r['id'])['rate_cents'], self.terms(r['id'])['minutes']) for r in (first, second)],
                         [('fixed', 150000, None), ('fixed', 150000, None)])
        state = self.store.snapshot(DAY)
        self.assertEqual((state['monthly_pending_cents'], state['pending_cents']), (0, 330000))

    def test_new_client_is_registered_with_the_launch_and_leaves_with_its_undo(self):
        ident, message, entry = self.launch(income_category='project', source='Cliente Novo', hours='1:30', new_workplace={'mode': 'hourly', 'amount': '90'})
        self.assertEqual(message, 'R$ 135,00 da Cliente Novo: a receber registrado, e Cliente Novo entrou no cadastro de clientes.')
        place = next(p for p in self.store.snapshot(DAY)['workplaces'] if p['name'] == 'Cliente Novo')
        self.assertEqual((place['category'], place['mode'], place['amount_cents']), ('project', 'hourly', 9000))
        self.assertEqual((self.terms(entry['id'])['workplace_id'], self.terms(entry['id'])['minutes']), (place['id'], 90))
        with self.store.connection() as db:
            event = db.execute('SELECT id FROM action_events WHERE request_key=?', (ident,)).fetchone()['id']
        undone = self.store.command({'action': 'undo', 'event_id': event, 'request_key': 'desfaz-cliente-novo'})
        self.assertEqual(undone['removed_workplace'], 'Cliente Novo')
        self.assertIsNone(self.terms(entry['id']))
        self.assertNotIn('Cliente Novo', [p['name'] for p in self.store.snapshot(DAY)['workplaces']])
        # Freelance novo de valor fixo que varia, pelo formulário.
        _, message, entry = self.launch(income_category='freelance', source='Buffet Novo', amounts=['220'], work_date=DAY, new_workplace={'mode': 'fixed', 'amount': '0'})
        self.assertTrue(message.endswith('e Buffet Novo entrou no cadastro de locais.'))
        self.assertEqual({k: self.terms(entry['id'])[k] for k in ('mode', 'rate_cents', 'minutes')}, {'mode': 'fixed', 'rate_cents': 0, 'minutes': None})

    def undo(self, ident, key):
        with self.store.connection() as db:
            event = db.execute('SELECT id FROM action_events WHERE request_key=?', (ident,)).fetchone()['id']
        return self.store.command({'action': 'undo', 'event_id': event, 'request_key': key})

    def test_undo_removes_the_client_even_with_older_entries_of_the_same_name(self):
        # Revisão: os lançamentos antigos do mesmo nome (projeto sem cadastro) sempre impediam a remoção, e o cadastro
        # criado junto ficava preso, sem aviso, embora o README prometesse que o desfazer o tira.
        with self.store.connection() as db:
            db.execute("INSERT INTO ledger VALUES('antigo','Projeto Alfa','Parcela antiga',90000,'received','2026-12-01',NULL,NULL,'2026-12-01T10:00:00-03:00','k-antigo')")
            db.execute("INSERT INTO meta VALUES('income_category:antigo','project')")
            db.execute("INSERT INTO ledger VALUES('importado','projeto alfa','Lote importado',10000,'received','2026-11-01',NULL,NULL,'fixture','seed:9')")
        before = [r for r in self.financial()['ledger'] if r['id'] in ('antigo', 'importado')]
        ident, _, entry = self.launch(income_category='project', source='Projeto Alfa', hours='2', new_workplace={'mode': 'hourly', 'amount': '100'})
        undone = self.undo(ident, 'desfaz-alfa')
        self.assertEqual((undone['undone'], undone.get('removed_workplace'), 'kept_workplace' in undone), (True, 'Projeto Alfa', False))
        self.assertNotIn('Projeto Alfa', [p['name'] for p in self.store.snapshot(DAY)['workplaces']])
        self.assertIsNone(self.terms(entry['id']))
        self.assertEqual([r for r in self.financial()['ledger'] if r['id'] in ('antigo', 'importado')], before, 'os antigos não mudam')
        # Usado depois de criado (outro lançamento ativo feito depois): fica, e a resposta diz que ficou.
        ident, _, _ = self.launch(income_category='project', source='Projeto Alfa', hours='2', new_workplace={'mode': 'hourly', 'amount': '100'})
        self.launch(income_category='project', source='Projeto Alfa', amounts=['50'])
        kept = self.undo(ident, 'desfaz-alfa-2')
        self.assertEqual((kept.get('kept_workplace'), 'removed_workplace' in kept), ('Projeto Alfa', False))
        self.assertIn('Projeto Alfa', [p['name'] for p in self.store.snapshot(DAY)['workplaces']])

    def test_one_type_per_name(self):
        bar = self.store.add_workplace({'name': 'Bar Teste', 'category': 'freelance', 'mode': 'hourly', 'amount': '30'})
        for payload in ({'source': 'bar teste', 'new_workplace': {'mode': 'fixed', 'amount': '100'}}, {'workplace_id': bar}, {'source': 'Bar Teste', 'hours': '2'}):
            with self.subTest(payload=payload):
                with self.assertRaisesRegex(ValueError, 'já está cadastrado como freelance'):
                    self.launch(income_category='project', amounts=['100'], **payload)
        # Sem cliente escolhido, horas nem cadastro novo, o lançamento segue como sempre, sem condições gravadas.
        _, _, entry = self.launch(income_category='project', source='Bar Teste', amounts=['100'])
        self.assertEqual((entry['income_category'], self.terms(entry['id'])), ('project', None))
        self.assertEqual([p['category'] for p in self.store.snapshot(DAY)['workplaces'] if p['name'] == 'Bar Teste'], ['freelance'])

    def test_source_corrected_on_the_card_wins_over_a_leftover_workplace_id(self):
        # Revisão: um cartão de pagamento com workplace_id (a IA preenche o campo em todo tipo) ignorava a origem corrigida no
        # Editar, e um workplace_id inexistente recusava um cartão que a main aceitava.
        base = {'kind': 'payment', 'income_category': 'freelance', 'amounts': ['150'], 'date': DAY, 'label': 'x'}
        ident = self.store.proposal({**base, 'source': 'RT166', 'workplace_id': 'rt166'})
        self.store.edit_proposal(ident, {'source': 'A+ Gastronomia', 'amounts': ['150'], 'label': 'x', 'income_category': 'freelance', 'date': DAY}, 0)
        self.assertNotIn('workplace_id', self.store.snapshot(DAY)['pending_proposals'][0])
        self.assertEqual(self.store.apply(ident), 'R$ 150,00 da A+ Gastronomia: recebido registrado.')
        # Cartão antigo, gravado antes da correção, com origem e workplace_id divergentes: vale a origem.
        self.assertEqual(self.act(**base, source='A+ Gastronomia', workplace_id='rt166'), 'R$ 150,00 da A+ Gastronomia: recebido registrado.')
        # workplace_id que não existe, com origem: segue pela origem, como antes.
        self.assertEqual(self.act(**{**base, 'amounts': ['90']}, source='Bar Novo', workplace_id='bar-novo'), 'R$ 90,00 da Bar Novo: recebido registrado.')
        # Sem origem, o cliente sumido é recusado.
        with self.assertRaisesRegex(ValueError, 'Cliente não encontrado'):
            self.act(**base, workplace_id='bar-novo')
        self.assertEqual([r['source'] for r in self.ledger()], ['Bar Novo', 'A+ Gastronomia', 'A+ Gastronomia'])
        with self.store.connection() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM entry_terms et JOIN workplaces w ON w.id=et.workplace_id WHERE w.id='rt166'").fetchone()[0], 0)
        # A IA só manda o cadastro no início do contador.
        answer = {key: None for key in ai_agent.PROPERTIES}
        answer.update(reply='Recebido.', kind='payment', date=DAY, source='A+ Gastronomia', workplace_id='rt166', income_category='freelance', amounts=['150'], ticket_refs=[])
        self.assertNotIn('workplace_id', ai_agent.validate_answer(answer, self.store.snapshot(DAY), [])[1])

    def test_new_client_with_a_registered_name_does_not_silently_use_other_terms(self):
        # Revisão: "+ Cliente novo" com o nome de um cadastro gravava pela forma de pagamento do cadastro (R$ 160,00),
        # diferente da conta que a tela mostrou (R$ 200,00), sem aviso.
        self.store.add_workplace({'name': 'Cliente Exemplo', 'category': 'project', 'mode': 'hourly', 'amount': '80'})
        before = self.financial()
        for new in ({'mode': 'hourly', 'amount': '100'}, {'mode': 'fixed', 'amount': '80'}):
            with self.subTest(new=new):
                with self.assertRaisesRegex(ValueError, r'“Cliente Exemplo” já está cadastrado \(Por hora: R\$ 80,00/h\)\. Escolha-o na lista'):
                    self.launch(income_category='project', source='cliente exemplo', hours='2', amounts=['200.00'], new_workplace=new)
        self.assertEqual(self.financial(), before)
        # A mesma forma de pagamento do cadastro segue com ele, sem cadastrar de novo.
        _, message, entry = self.launch(income_category='project', source='cliente exemplo', hours='2', amounts=['160.00'], new_workplace={'mode': 'hourly', 'amount': '80'})
        self.assertEqual((message, entry['source']), ('R$ 160,00 da Cliente Exemplo: a receber registrado.', 'Cliente Exemplo'))
        self.assertEqual(len([p for p in self.store.snapshot(DAY)['workplaces'] if p['name'] == 'Cliente Exemplo']), 1)
        # Sem horas, o valor gravado é o mostrado: segue com o cadastro, como o cartão do chat com a origem corrigida (test_chat_flow).
        _, message, entry = self.launch(income_category='project', source='Cliente Exemplo', amounts=['50'], new_workplace={'mode': 'fixed', 'amount': '50'})
        self.assertEqual((message, self.terms(entry['id'])['rate_cents']), ('R$ 50,00 da Cliente Exemplo: a receber registrado.', 8000))

    def test_card_edit_recalculates_hours_and_typed_value_drops_them(self):
        project = self.store.add_workplace({'name': 'Cliente Exemplo', 'category': 'project', 'mode': 'hourly', 'amount': '80'})
        ident = self.store.proposal({'kind': 'pending', 'date': DAY, 'income_category': 'project', 'workplace_id': project, 'hours': '1', 'amounts': ['80.00'], 'label': 'x'})
        self.store.edit_proposal(ident, {'hours': '2:15'}, 0)
        self.assertEqual(self.store.snapshot(DAY)['pending_proposals'][0]['amounts'], ['180.00'])
        self.store.edit_proposal(ident, {'amounts': ['200']}, 1)
        card = self.store.snapshot(DAY)['pending_proposals'][0]
        self.assertEqual(('hours' in card, card['amounts']), (False, ['200']))
        self.store.apply(ident, expected_revision=2)
        entry = self.ledger()[0]
        self.assertEqual((entry['amount_cents'], self.terms(entry['id'])['minutes']), (20000, None))

    def test_editing_only_the_description_keeps_the_hours(self):
        # Revisão: o editor do cartão sempre manda o valor; com ele igual, as horas eram apagadas e entry_terms ficava sem minutos.
        project = self.store.add_workplace({'name': 'Cliente Exemplo', 'category': 'project', 'mode': 'hourly', 'amount': '80'})
        ident = self.store.proposal({'kind': 'pending', 'date': DAY, 'income_category': 'project', 'source': 'Cliente Exemplo', 'hours': '3:30',
                                     'amounts': ['280.00'], 'label': 'Projeto a receber', 'guided': True})
        self.store.edit_proposal(ident, {'amounts': ['280,00'], 'source': 'Cliente Exemplo', 'label': 'Etapa 1', 'income_category': 'project', 'date': DAY}, 0)
        card = self.store.snapshot(DAY)['pending_proposals'][0]
        self.assertEqual((card['hours'], card['amounts'], card['label']), ('3:30', ['280.00'], 'Etapa 1'))
        self.assertEqual(self.store.apply(ident, expected_revision=1), 'R$ 280,00 da Cliente Exemplo: a receber registrado.')
        entry = self.ledger()[0]
        self.assertEqual({k: self.terms(entry['id'])[k] for k in ('workplace_id', 'rate_cents', 'minutes')}, {'workplace_id': project, 'rate_cents': 8000, 'minutes': 210})
        # A recusa de um valor diferente diz como corrigir: pelo Corrigir do cartão (Rei 3, "Editar" virou "Corrigir"), que tem o campo de horas.
        other = self.store.proposal({'kind': 'pending', 'date': DAY, 'income_category': 'project', 'workplace_id': project, 'hours': '1', 'amounts': ['80.00'], 'label': 'x'})
        with self.assertRaisesRegex(ValueError, 'toque em Corrigir no cartão e corrija as horas ou o valor'):
            self.store.apply(other, ['90'])

    def test_existing_records_never_gain_terms(self):
        with self.store.connection() as db:
            db.execute("INSERT INTO ledger VALUES('antigo','NetEasy','Parcela antiga',90000,'pending',NULL,'2026-12-20',NULL,'fixture','k-antigo')")
        before = self.financial()
        project = self.store.add_workplace({'name': 'NetEasy Novo', 'category': 'project', 'mode': 'fixed', 'amount': '900'})
        self.launch(income_category='project', workplace_id=project, amounts=['900'])
        after = self.financial()
        self.assertEqual([r for r in after['ledger'] if r['id'] == 'antigo'], before['ledger'])
        self.assertEqual([t['entry_id'] for t in after['entry_terms']], [r['id'] for r in after['ledger'] if r['id'] != 'antigo'])


class GuidedChatProjectTest(ClientCase):
    def talk(self, *messages):
        draft, result = None, None
        for text in messages:
            result = chat_rules.interpret(text, self.store.snapshot(DAY), draft)
            draft = result['draft']
        return result

    def confirm(self, proposal):
        message = self.store.apply(self.store.proposal(proposal))
        return message, self.ledger()[0]

    def test_new_project_by_the_hour_from_the_chat_registers_the_client_and_the_hours(self):
        done = self.talk('fazer um registro', 'Projeto', 'Outra empresa', 'Cliente Exemplo', 'Por hora', '80', 'Trabalho feito, vão me pagar', '3h30', 'Hoje', 'Sem descrição')
        message, entry = self.confirm(done['proposal'])
        self.assertEqual(message, 'R$ 280,00 da Cliente Exemplo: a receber registrado, e Cliente Exemplo entrou no cadastro de clientes.')
        place = next(p for p in self.store.snapshot(DAY)['workplaces'] if p['name'] == 'Cliente Exemplo')
        self.assertEqual((place['category'], place['mode'], place['amount_cents']), ('project', 'hourly', 8000))
        self.assertEqual((entry['income_category'], entry['amount_cents']), ('project', 28000))
        self.assertEqual({k: self.terms(entry['id'])[k] for k in ('workplace_id', 'mode', 'rate_cents', 'minutes')},
                         {'workplace_id': place['id'], 'mode': 'hourly', 'rate_cents': 8000, 'minutes': 210})
        # Na próxima vez, o cliente já é conhecido: nada de perguntar como paga; as horas usam o cadastro.
        again = self.talk('fazer um registro', 'Projeto', 'Cliente Exemplo', 'Por hora', 'R$ 80,00', 'Trabalho feito, vão me pagar')
        self.assertEqual(again['reply'], 'Quantas horas, a R$ 80,00 por hora? Como 3:30 ou 3,5, ou o valor com R$.')

    def test_hours_with_two_decimal_places_ask_whether_it_is_money(self):
        # Revisão: "20,00" para um cliente a R$ 30/h virava 20 horas (R$ 600,00) sem pergunta; parece dinheiro.
        self.client('Cliente B', 'project', 'hourly', 3000)
        steps = ('fazer um registro', 'Projeto', 'Cliente B', 'Por hora', 'R$ 30,00', 'Trabalho feito, vão me pagar', '20,00')
        asked = self.talk(*steps)
        self.assertEqual(asked['reply'], '“20,00” são 20h00 trabalhadas ou R$ 20,00?')
        self.assertEqual([(o['label'], o['value']) for o in asked['options']], [('20h00 trabalhadas', '20h00'), ('R$ 20,00', 'R$ 20,00')])
        money = self.talk(*steps, 'R$ 20,00', 'Hoje', 'Sem descrição')['proposal']
        self.assertEqual((money['amounts'], 'hours' in money), (['20.00'], False))
        hours = self.talk(*steps, '20h00', 'Hoje', 'Sem descrição')['proposal']
        self.assertEqual((hours['amounts'], hours['hours']), (['600.00'], '20:00'))
        # Uma casa decimal ou hora com dois-pontos continua sendo hora, sem pergunta.
        for answer, total in (('3,5', 'Anotei 3h30 × R$ 30,00 = R$ 105,00.'), ('3:30', 'Anotei 3h30 × R$ 30,00 = R$ 105,00.')):
            self.assertTrue(self.talk(*steps[:-1], answer)['reply'].startswith(total), answer)

    def test_old_project_without_registry_asks_once_and_keeps_old_records(self):
        with self.store.connection() as db:
            db.execute("INSERT INTO ledger VALUES('antigo','NetEasy','Parcela antiga',90000,'received','2026-12-01',NULL,NULL,'2026-12-01T10:00:00-03:00','k-antigo')")
        before = [r for r in self.financial()['ledger'] if r['id'] == 'antigo']
        done = self.talk('fazer um registro', 'Projeto', 'NetEasy', 'Valor fixo por entrega', '1.500', 'Trabalho feito, vão me pagar', 'R$ 1.500', 'Hoje', 'Etapa 2')
        self.assertIn('“NetEasy” ainda sem forma de pagamento', self.talk('fazer um registro', 'Projeto', 'NetEasy')['reply'])
        message, entry = self.confirm(done['proposal'])
        self.assertTrue(message.endswith('e NetEasy entrou no cadastro de clientes.'))
        self.assertEqual((entry['label'], entry['amount_cents'], self.terms(entry['id'])['mode']), ('Etapa 2', 150000, 'fixed'))
        self.assertEqual([r for r in self.financial()['ledger'] if r['id'] == 'antigo'], before)
        self.assertIsNone(self.terms('antigo'))


if __name__ == '__main__':
    unittest.main()
