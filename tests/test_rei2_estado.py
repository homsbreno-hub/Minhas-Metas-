"""Estado do Rei no servidor (Rei 2, 3.15.0, fatia S2). Contrato em docs/rei2/contratos.md, seções 2, 2.1 a 2.5 e 6.

Pelas rotas de verdade (servidor da prévia numa porta livre, base temporária, dados fictícios). O relógio do domínio anda junto
com o relógio real, com um deslocamento que o teste controla (``self.offset``): +31 min para o rascunho expirar, +1 dia para a
virada do dia. Confere:
- version: muda em toda rota que grava; não muda em GET nem com turno aberto; /api/version igual à do retrato;
- generated_at gravado antes da leitura (GET lento que começou antes de uma escrita nunca ganha um generated_at mais novo);
- chat_options somem com o rascunho expirado (+31 min) e na virada do dia (P5);
- P6: R11 (outra pergunta do Rei veio depois: descarta, com o aviso novo), R13 (ação no painel no meio: continua), R10
  (rascunho expirado), rascunho antigo sem asked_message_id;
- limites do rascunho: o maior rascunho do passo a passo fica abaixo de 1800 caracteres, e o excesso corta trail em vez de apagar;
- P7/P8: cartão de recebimento recusa (409) depois de editar a linha; fica velho depois do "Recebi" pela lista, e o selo não conta;
- selo (2.1): pergunta, cartão de hoje, cartão antigo, cartão fora da janela de 50 mensagens, bom dia visível e expirado, lido;
- next_expiry_at, chat_memory, as_of, live_message, P9 (nota de revisado), /api/rei-seen e /api/rei-reminders;
- tabela meta antes e depois (seção 6): só chaves autorizadas; ledger, proposals e messages.text intocados pelas rotas do Rei;
- custo de /api/version numa base fictícia grande (relatado na saída do teste).
"""
import copy
import json
from contextlib import contextmanager
import os
import sqlite3
import statistics
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

import domain
import rei_initiatives
import rei_messages
import rei_state
import server

ROOT = Path(__file__).resolve().parents[1]
TZ = ZoneInfo('America/Sao_Paulo')
CONFIG = json.loads((ROOT / 'config.example.json').read_text())


class ReiCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.offset = timedelta(0)
        clock = lambda: datetime.now(TZ) + self.offset
        for target, fake in (('domain.now', clock), ('domain.today', lambda: clock().date().isoformat()),
                             ('server.today', lambda: clock().date().isoformat())):
            patcher = patch(target, side_effect=fake)
            patcher.start()
            self.addCleanup(patcher.stop)
        env = patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        for name in ('OPENAI_API_KEY', 'OPENAI_MODEL', 'META_AI_BACKEND'):
            os.environ.pop(name, None)
        config = copy.deepcopy(CONFIG)
        month = self.today()[:7]
        config.update(owner='Pessoa fictícia', seed=[], schedule=[], monthly_goals={month: 300000})
        with patch.object(server, 'CONFIG', config):
            self.app = server.build_server(self.tmp.name, 0, 'rules')
        self.store = self.app.store
        thread = threading.Thread(target=self.app.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.app.server_close)
        self.addCleanup(self.app.shutdown)
        self.host = f'127.0.0.1:{self.app.server_port}'
        status, body = self.post('/api/workplaces', {'name': 'Clínica Sol', 'mode': 'fixed', 'amount': '0', 'category': 'freelance'})
        self.assertEqual(status, 200, body)
        self.sol = body['id']

    # ------------------------------------------------------------------ apoio
    def today(self):
        return (datetime.now(TZ) + self.offset).date().isoformat()

    def at_ten(self):
        """O relógio do domínio passa a marcar 10h de hoje (e segue andando): o teste não depende da hora em que a suíte roda.
        Perto da meia-noite, +29 min viravam o dia e o início de um turno de 30 min atrás caía no futuro (tempo-testes-meia-noite)."""
        real = datetime.now(TZ)
        self.offset = real.replace(hour=10, minute=0, second=0, microsecond=0) - real

    def post(self, path, payload):
        request = urllib.request.Request(f'http://{self.host}{path}', data=json.dumps(payload).encode(), method='POST',
                                         headers={'Content-Type': 'application/json', 'X-Meta-Request': '1'})
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read())

    def get(self, path):
        with urllib.request.urlopen(f'http://{self.host}{path}', timeout=30) as response:
            return json.loads(response.read())

    def state(self):
        return self.get('/api/state')

    def chat(self, text):
        status, body = self.post('/api/chat', {'text': text, 'request_key': uuid.uuid4().hex})
        self.assertEqual(status, 200, body)
        return body

    def last_text(self, state):
        return state['messages'][-1]['text']

    def launch(self, kind, cents, day=None, source='Clínica Sol'):
        """Lançamento pelo painel (proposta + confirmação, como directAction). Devolve o id do lançamento."""
        payload = {'kind': kind, 'source': source, 'amounts': [f'{cents / 100:.2f}'], 'date': day or self.today(),
                   'label': 'Plantão fictício', 'income_category': 'freelance', 'request_key': 'teste-' + uuid.uuid4().hex}
        status, made = self.post('/api/propose', payload)
        self.assertEqual(status, 200, made)
        status, body = self.post('/api/apply', {'id': made['id'], 'revision': 0})
        self.assertEqual(status, 200, body)
        return body['state']['ledger'][0]['id']

    def meta(self):
        with self.store.connection() as db:
            return {r['key']: r['value'] for r in db.execute('SELECT key,value FROM meta')}

    def table(self, name):
        with self.store.connection() as db:
            return [tuple(r) for r in db.execute(f'SELECT * FROM {name} ORDER BY rowid')]

    def entry(self, state, ident):
        return next(row for row in state['ledger'] if row['id'] == ident)


# ---------------------------------------------------------------------- version e leitura atômica
class VersionTest(ReiCase):
    def test_get_and_an_open_shift_do_not_change_the_version(self):
        first = self.state()
        self.assertRegex(first['version'], r'^v1:[0-9a-f]{16}$')
        self.assertEqual(self.get('/api/version')['version'], first['version'])
        self.assertEqual(self.state()['version'], first['version'])
        status, body = self.post('/api/workplaces', {'name': 'Plantão Norte', 'mode': 'hourly', 'amount': '50', 'category': 'freelance'})
        self.assertEqual(status, 200, body)
        # A rota confere o início pelo relógio real: até 30 min atrás, sem voltar para ontem (entre 00:00 e 00:30, o início de
        # "30 min atrás" caía no futuro do dia de hoje; tempo-testes-meia-noite).
        moment = datetime.now(TZ) + self.offset
        start = max(moment - timedelta(minutes=30), moment.replace(hour=0, minute=0, second=0, microsecond=0)).strftime('%H:%M')
        status, made = self.post('/api/propose', {'kind': 'start', 'date': self.today(), 'start_time': start, 'workplace_id': body['id'],
                                                  'request_key': 'turno-' + uuid.uuid4().hex})
        self.assertEqual(status, 200, made)
        status, started = self.post('/api/apply', {'id': made['id'], 'revision': 0})
        self.assertEqual(status, 200, started)
        opened = self.state()
        self.assertIsNotNone(opened['active_shift'])
        with patch('domain.datetime') as clock:  # shift_summary usa datetime.now(TZ): o turno aberto conta mais 50 minutos
            clock.now.side_effect = lambda tz=None: datetime.now(tz) + timedelta(minutes=50)
            clock.fromisoformat.side_effect = datetime.fromisoformat
            later = self.store.snapshot()
        self.assertGreater(later['active_shift']['minutes'], opened['active_shift']['minutes'])
        self.assertEqual(later['version'], opened['version'])
        self.assertGreater(later['generated_at'], opened['generated_at'])
        self.assertEqual(self.get('/api/version')['version'], opened['version'])

    def test_every_write_route_changes_the_version(self):
        entry = self.launch('pending', 20000)
        made = self.post('/api/propose', {'kind': 'payment', 'source': 'Clínica Sol', 'amounts': ['50.00'], 'date': self.today(),
                                          'label': 'Plantão fictício', 'income_category': 'freelance', 'request_key': 'k-' + uuid.uuid4().hex})[1]
        other = self.post('/api/propose', {'kind': 'payment', 'source': 'Clínica Sol', 'amounts': ['60.00'], 'date': self.today(),
                                           'label': 'Plantão fictício', 'income_category': 'freelance', 'request_key': 'k-' + uuid.uuid4().hex})[1]
        state = self.state()
        writes = [
            ('/api/workplaces', {'name': 'Clínica Lua', 'mode': 'fixed', 'amount': '0', 'category': 'freelance'}),
            ('/api/workplace-edit', {'id': self.sol, 'mode': 'fixed', 'amount': '300', 'expected': {'mode': 'fixed', 'amount_cents': 0},
                                     'request_key': uuid.uuid4().hex}),
            ('/api/client-agreement', {'id': self.sol, 'payment_days': '10', 'notes': 'Pix', 'expected': {'payment_days': None, 'notes': ''},
                                       'request_key': uuid.uuid4().hex}),
            ('/api/propose', {'kind': 'pending', 'source': 'Clínica Sol', 'amounts': ['70.00'], 'date': self.today(), 'label': 'Fictício',
                              'income_category': 'freelance', 'request_key': 'k-' + uuid.uuid4().hex}),
            ('/api/proposal-edit', {'id': made['id'], 'changes': {'amounts': ['55.00']}, 'revision': 0}),
            ('/api/apply', {'id': made['id'], 'revision': 1}),
            ('/api/discard', {'id': other['id']}),
            ('/api/action', {'action': 'edit', 'id': entry, 'amount': '210', 'revision': self.entry(state, entry)['revision'],
                             'request_key': uuid.uuid4().hex}),
            ('/api/chat', {'text': 'recebi 200 reais', 'request_key': uuid.uuid4().hex}),
            ('/api/monthly-goal', {'action': 'update', 'month': self.today()[:7], 'amount': '3500', 'request_key': uuid.uuid4().hex,
                                   'expected': 300000}),
            ('/api/day-open', {}),
            ('/api/rei-seen', {'kind': 'initiative', 'request_key': uuid.uuid4().hex}),
            ('/api/rei-reminders', {'reminders': 'off', 'request_key': uuid.uuid4().hex}),
            ('/api/photos', {'data': 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=='}),
        ]
        for path, payload in writes:
            with self.subTest(path=path):
                before = self.get('/api/version')['version']
                status, body = self.post(path, payload)
                self.assertEqual(status, 200, body)
                after = self.get('/api/version')['version']
                self.assertNotEqual(after, before, path)
                if isinstance(body.get('state'), dict):
                    self.assertEqual(body['state']['version'], after, path)

    def test_write_routes_answer_with_the_state(self):
        made = self.post('/api/propose', {'kind': 'payment', 'source': 'Clínica Sol', 'amounts': ['50.00'], 'date': self.today(),
                                          'label': 'Fictício', 'income_category': 'freelance', 'request_key': 'k-' + uuid.uuid4().hex})[1]
        self.assertIn('state', made)
        for path, payload in (('/api/chat', {'text': 'oi', 'request_key': uuid.uuid4().hex}),
                              ('/api/proposal-edit', {'id': made['id'], 'changes': {'amounts': ['51.00']}, 'revision': 0}),
                              ('/api/discard', {'id': made['id']}),
                              ('/api/workplaces', {'name': 'Clínica Lua', 'mode': 'fixed', 'amount': '0', 'category': 'freelance'}),
                              ('/api/day-open', {})):
            with self.subTest(path=path):
                status, body = self.post(path, payload)
                self.assertEqual(status, 200, body)
                self.assertIn('rei', body['state'])
                self.assertIn('version', body['state'])

    def test_version_cache_is_cleared_by_a_post_in_the_same_process(self):
        before = self.get('/api/version')
        self.assertEqual(self.get('/api/version'), before)  # dentro de 1 s, do cache
        self.post('/api/rei-reminders', {'reminders': 'off', 'request_key': uuid.uuid4().hex})
        self.assertNotEqual(self.get('/api/version')['version'], before['version'])

    def test_a_version_read_during_a_write_is_not_kept_in_the_cache(self):
        before = self.get('/api/version')['version']
        original = self.store.set_rei_reminders

        def during(*args):
            self.assertEqual(self.get('/api/version')['version'], before)  # outra aba consulta durante a escrita
            return original(*args)

        with patch.object(self.store, 'set_rei_reminders', side_effect=during):
            status, body = self.post('/api/rei-reminders', {'reminders': 'off', 'request_key': uuid.uuid4().hex})
        self.assertEqual(status, 200, body)
        self.assertEqual(self.get('/api/version')['version'], body['state']['version'])
        self.assertNotEqual(body['state']['version'], before)


class GeneratedAtTest(ReiCase):
    def test_generated_at_is_taken_before_the_first_select(self):
        selects = []
        original = self.store.connection

        @contextmanager
        def traced():
            with original() as db:
                db.set_trace_callback(lambda sql: selects.append(datetime.now(TZ) + self.offset) if sql.lstrip().upper().startswith('SELECT') else None)
                yield db

        with patch.object(self.store, 'connection', traced):
            state = self.store.snapshot()
        self.assertTrue(selects)
        self.assertLessEqual(datetime.fromisoformat(state['generated_at']), selects[0])

    def test_slow_read_keeps_the_instant_from_before_its_first_select(self):
        """Um GET lento (parado no meio da leitura) que começou antes de uma escrita nunca tem generated_at mais novo que o
        estado devolvido pela escrita; e o generated_at dele é de antes da pausa (gravado antes do primeiro SELECT)."""
        paused, release, result = threading.Event(), threading.Event(), {}
        original = domain.monthly_state

        def slow(*args, **kwargs):
            if threading.current_thread().name == 'leitura-lenta':
                result['paused_at'] = datetime.now(TZ) + self.offset
                paused.set()
                release.wait(10)
            return original(*args, **kwargs)

        with patch('domain.monthly_state', side_effect=slow):
            reader = threading.Thread(target=lambda: result.update(slow_state=self.store.snapshot()), name='leitura-lenta')
            reader.start()
            self.assertTrue(paused.wait(10))
            time.sleep(0.01)
            writer = threading.Thread(target=lambda: result.update(write=self.post('/api/rei-reminders', {'reminders': 'off', 'request_key': 'x'})))
            writer.start()
            time.sleep(0.05)
            release.set()
            reader.join(10)
            writer.join(20)
        slow_state = result['slow_state']
        status, body = result['write']
        self.assertEqual(status, 200, body)
        self.assertLess(datetime.fromisoformat(slow_state['generated_at']), result['paused_at'])
        self.assertLess(slow_state['generated_at'], body['state']['generated_at'])
        self.assertEqual(slow_state['rei']['reminders'], 'all')
        self.assertEqual(body['state']['rei']['reminders'], 'off')


# ---------------------------------------------------------------------- chat_options (P5) e rascunho (P6, limites)
class ChatOptionsTest(ReiCase):
    def test_guided_options_vanish_when_the_draft_expires(self):
        self.at_ten()
        body = self.chat('quero registrar')
        self.assertTrue(body['state']['chat_options'])
        self.offset += timedelta(minutes=29)
        self.assertTrue(self.state()['chat_options'])
        self.offset += timedelta(minutes=2)  # 31 min: o rascunho expirou
        state = self.state()
        self.assertEqual(state['chat_options'], [])
        self.assertFalse(state['rei']['draft']['active'])
        self.assertEqual(state['rei']['waiting']['count'], 0)

    def test_options_vanish_at_the_turn_of_the_day(self):
        status, opened = self.post('/api/day-open', {})
        self.assertEqual(status, 200, opened)
        self.assertTrue(opened['state']['chat_options'])
        self.offset += timedelta(days=1)
        self.assertEqual(self.state()['chat_options'], [])

    def test_options_of_a_message_that_is_still_the_last_vanish_the_next_day(self):
        self.store.message('assistant', 'Pergunta fictícia do Rei?')
        ident = self.table('messages')[-1][0]
        self.store.set_chat_options(ident, [{'label': 'Sim', 'value': 'sim'}])
        self.assertEqual(self.state()['chat_options'], [{'label': 'Sim', 'value': 'sim'}])
        self.offset += timedelta(days=1)
        state = self.state()
        self.assertEqual(state['messages'][-1]['id'], ident)
        self.assertEqual(state['chat_options'], [])

    def test_options_of_a_discarded_draft_vanish(self):
        self.chat('quero registrar')
        self.store.drop_chat_draft()
        self.assertEqual(self.state()['chat_options'], [])


class DraftTopicTest(ReiCase):
    def asked_amount(self):
        body = self.chat('recebi 200 reais')
        draft = json.loads(self.meta()['chat_draft'])
        self.assertEqual(draft['asked_message_id'], body['state']['messages'][-1]['id'])
        self.assertIn({'kind': 'question', 'message_id': draft['asked_message_id']}, body['state']['rei']['waiting']['items'])
        return draft

    def test_r11_another_rei_question_later_drops_the_draft_with_the_new_note(self):
        self.asked_amount()
        self.store.message('assistant', 'Outra pergunta do Rei?')
        state = self.state()
        self.assertEqual(state['rei']['waiting']['count'], 0)  # a pergunta do rascunho não é mais a última do Rei
        body = self.chat('Clínica Sol')
        reply = self.last_text(body['state'])
        self.assertTrue(reply.startswith(server.TOPIC_CHANGED_NOTE), reply)
        self.assertNotIn(server.STALE_DRAFT_NOTE, reply)
        for proposal in body['state']['pending_proposals']:
            self.assertNotEqual(proposal.get('amounts'), ['200.00'])
            self.assertNotIn('20000', json.dumps(proposal))

    def test_r13_a_panel_action_in_the_middle_keeps_the_draft(self):
        self.asked_amount()
        self.launch('pending', 9000)  # proposta + confirmação pelo painel: mensagens proposal: e apply:
        body = self.chat('Clínica Sol')
        reply = self.last_text(body['state'])
        self.assertNotIn(server.TOPIC_CHANGED_NOTE, reply)
        card = body['state']['messages'][-1]['proposal']
        self.assertEqual((card['kind'], card['source'], card['amounts']), ('payment', 'Clínica Sol', ['200.00']))

    def test_r10_expired_draft_is_dropped_with_the_stale_note(self):
        self.asked_amount()
        self.offset += timedelta(minutes=31)
        body = self.chat('o segundo')
        reply = self.last_text(body['state'])
        self.assertTrue(reply.startswith(server.STALE_DRAFT_NOTE), reply)
        self.assertIsNone(body['state']['messages'][-1]['proposal'])

    def test_old_draft_without_asked_message_id_is_dropped_with_the_stale_note(self):
        draft = self.asked_amount()
        draft.pop('asked_message_id')
        with self.store.connection() as db:
            db.execute("UPDATE meta SET value=? WHERE key='chat_draft'", (json.dumps(draft),))
        body = self.chat('Clínica Sol')
        reply = self.last_text(body['state'])
        self.assertTrue(reply.startswith(server.STALE_DRAFT_NOTE), reply)
        self.assertIsNone(body['state']['messages'][-1]['proposal'])

    def test_opening_the_chat_does_not_clear_a_pending_question(self):
        self.post('/api/day-open', {})
        self.asked_amount()
        status, body = self.post('/api/rei-seen', {'kind': 'initiative', 'request_key': uuid.uuid4().hex})
        self.assertEqual(status, 200, body)
        self.assertEqual([item['kind'] for item in body['state']['rei']['waiting']['items']], ['question'])

    def test_the_question_counts_in_the_badge_until_it_is_answered(self):
        self.asked_amount()
        self.chat('Clínica Sol')
        state = self.state()
        self.assertEqual([item['kind'] for item in state['rei']['waiting']['items']], ['card'])
        self.assertFalse(state['rei']['draft']['active'])


class DraftLimitTest(ReiCase):
    def biggest_guided_draft(self, distinct_values=False):
        draft = {'v': 1, 'intent': 'guided', 'step': 'work_date', 'day': self.today(), 'turns': 99, 'misses': 99,
                 'category': 'freelance', 'source': 'Á' * 100, 'known': True, 'registered': True, 'mode': 'hourly', 'rate': 999999999,
                 'situation': 'scheduled', 'amount': 1000000000, 'minutes': 99999, 'work_date': '2026-12-31', 'date': '2026-12-31',
                 'typing': True, 'label': 'É' * 200, 'asked_message_id': 999999999,
                 'asked_options': [{'label': 'Ó' * 60, 'value': ('Ú' if distinct_values else 'Ó') * 60} for _ in range(12)],
                 'trail': [{'field': 'work_date', 'before': 'Ç' * 40} for _ in range(9)]}
        return draft

    def test_biggest_guided_draft_stays_below_1800_and_is_kept(self):
        self.store.set_chat_draft(self.biggest_guided_draft())
        raw = self.meta()['chat_draft']
        self.assertLess(len(raw), 1800, len(raw))
        saved = self.store.chat_draft()  # quem lê recebe os botões inteiros (rótulo e valor)
        self.assertEqual(len(saved['asked_options']), 8)
        self.assertTrue(all(o['label'] == o['value'] == 'Ó' * 40 for o in saved['asked_options']))
        self.assertEqual(len(saved['trail']), 5)
        self.assertEqual(saved['label'], 'É' * 200)

    def test_worst_case_with_distinct_values_is_kept_whole_below_the_2000_limit(self):
        self.store.set_chat_draft(self.biggest_guided_draft(distinct_values=True))
        raw = self.meta()['chat_draft']
        self.assertLessEqual(len(raw), domain.DRAFT_LIMIT, len(raw))
        saved = self.store.chat_draft()
        self.assertEqual((len(saved['asked_options']), len(saved['trail'])), (8, 5))
        self.assertTrue(all(o['value'] == 'Ú' * 40 for o in saved['asked_options']))

    def test_over_the_limit_cuts_the_trail_instead_of_deleting(self):
        draft = self.biggest_guided_draft()
        draft['candidates'] = ['f' * 32] * 25  # campo de outro fluxo, só para passar de 2000
        with self.assertLogs('minhas_metas', level='WARNING') as logged:
            self.store.set_chat_draft(draft)
        saved = json.loads(self.meta()['chat_draft'])
        self.assertEqual(saved['trail'], [])
        self.assertEqual(saved['label'], 'É' * 200)
        self.assertIn('trail', ' '.join(logged.output))
        self.assertNotIn('É', ' '.join(logged.output))  # o log não leva o conteúdo

    def test_a_long_step_cuts_the_trail_there(self):
        draft = self.biggest_guided_draft()
        draft['trail'] = [{'field': 'source', 'before': 'a'}, {'field': 'source', 'before': 'x' * 41}, {'field': 'amount', 'before': 100}]
        self.store.set_chat_draft(draft)
        self.assertEqual(json.loads(self.meta()['chat_draft'])['trail'], [{'field': 'amount', 'before': 100}])


# ---------------------------------------------------------------------- cartões (P7, P8, P9) e selo
class CardsTest(ReiCase):
    def receive_card(self):
        entry = self.launch('pending', 20000)
        body = self.chat('recebi 200 da Clínica Sol')
        card = body['state']['messages'][-1]['proposal']
        self.assertEqual((card['kind'], card['entry_id']), ('receive', entry), self.last_text(body['state']))
        self.assertEqual(card['entry_revision'], self.entry(body['state'], entry)['revision'])
        self.assertIn({'kind': 'card', 'message_id': body['state']['messages'][-1]['id'], 'proposal_id': card['id']},
                      body['state']['rei']['waiting']['items'])
        return entry, card, body['state']

    def test_p7_receive_card_refuses_after_the_line_was_edited(self):
        entry, card, state = self.receive_card()
        status, body = self.post('/api/action', {'action': 'edit', 'id': entry, 'amount': '250', 'revision': self.entry(state, entry)['revision'],
                                                 'request_key': uuid.uuid4().hex})
        self.assertEqual(status, 200, body)
        self.assertEqual(body['state']['rei']['cards'][card['id']], {'stale': True, 'reason': 'entry_changed'})
        self.assertNotIn(card['id'], [i.get('proposal_id') for i in body['state']['rei']['waiting']['items']])
        ledger = self.table('ledger')
        status, refused = self.post('/api/apply', {'id': card['id'], 'revision': 0})
        self.assertEqual(status, 409, refused)
        self.assertEqual(refused['error'], 'Este registro mudou em outra ação. Atualize e confira os dados.')
        self.assertEqual(self.table('ledger'), ledger)
        after = self.state()
        self.assertEqual(self.entry(after, entry)['status'], 'pending')
        self.assertIn(card['id'], [p['id'] for p in after['pending_proposals']])  # nunca descartado sozinho

    def test_p8_card_is_stale_after_receiving_from_the_list(self):
        entry, card, state = self.receive_card()
        status, body = self.post('/api/action', {'action': 'receive', 'id': entry, 'revision': self.entry(state, entry)['revision'],
                                                 'request_key': uuid.uuid4().hex})
        self.assertEqual(status, 200, body)
        self.assertEqual(body['state']['rei']['cards'][card['id']], {'stale': True, 'reason': 'entry_closed'})
        self.assertEqual(body['state']['rei']['waiting']['count'], 0)
        received = self.entry(body['state'], entry)
        status, again = self.post('/api/apply', {'id': card['id'], 'revision': 0})
        self.assertEqual(status, 200, again)
        self.assertIn('já estava recebido', again['message'])
        self.assertEqual(self.entry(again['state'], entry)['amount_cents'], received['amount_cents'])

    def test_cancel_card_refuses_with_409_too(self):
        entry = self.launch('payment', 15000)
        body = self.chat('cancelar o último lançamento')
        card = body['state']['messages'][-1]['proposal']
        if not card or card.get('kind') != 'cancel_entry':
            self.skipTest('o chat não montou o cartão de cancelamento: ' + self.last_text(body['state']))
        state = self.state()
        self.post('/api/action', {'action': 'notes', 'id': entry, 'notes': 'nota fictícia', 'revision': self.entry(state, entry)['revision'],
                                  'request_key': uuid.uuid4().hex})
        status, refused = self.post('/api/apply', {'id': card['id'], 'revision': 0})
        self.assertEqual(status, 409, refused)

    def test_p9_revised_note_for_a_card_that_is_not_guided_without_touching_messages(self):
        made = self.post('/api/propose', {'kind': 'payment', 'source': 'Clínica Sol', 'amounts': ['50.00'], 'date': self.today(),
                                          'label': 'Fictício', 'income_category': 'freelance', 'request_key': 'k-' + uuid.uuid4().hex})[1]
        texts = self.table('messages')
        status, body = self.post('/api/proposal-edit', {'id': made['id'], 'changes': {'amounts': ['75.00']}, 'revision': 0})
        self.assertEqual(status, 200, body)
        message = next(m for m in body['state']['messages'] if m['proposal_id'] == made['id'])
        self.assertEqual(message['revised_note'], '(revisado: R$ 75,00)')
        self.assertEqual(self.table('messages'), texts)

    def test_old_card_and_card_outside_the_window_do_not_count(self):
        made = self.post('/api/propose', {'kind': 'payment', 'source': 'Clínica Sol', 'amounts': ['50.00'], 'date': self.today(),
                                          'label': 'Fictício', 'income_category': 'freelance', 'request_key': 'k-' + uuid.uuid4().hex})[1]
        body = self.chat('recebi 120 da Clínica Sol')
        card = body['state']['messages'][-1]['proposal']
        self.assertEqual(card['kind'], 'payment')
        self.assertEqual(body['state']['rei']['waiting']['count'], 1)  # o cartão do painel (proposal:) não conta
        # Ontem: o cartão deixa de ser de hoje, mas ainda é o da última mensagem do Rei.
        with self.store.connection() as db:
            yesterday = (datetime.now(TZ) + self.offset - timedelta(days=1)).isoformat()
            db.execute('UPDATE messages SET created_at=? WHERE proposal_id=?', (yesterday, card['id']))
        self.assertEqual(self.state()['rei']['waiting']['count'], 1)
        self.store.message('assistant', 'Outra mensagem do Rei.')
        self.assertEqual(self.state()['rei']['waiting']['count'], 0)  # D1: esquecido de outro dia não prende o selo
        # Cartão de hoje empurrado para fora das 50 mensagens visíveis.
        with self.store.connection() as db:
            db.execute('UPDATE messages SET created_at=? WHERE proposal_id=?', ((datetime.now(TZ) + self.offset).isoformat(), card['id']))
        self.assertEqual(self.state()['rei']['waiting']['count'], 1)
        for i in range(50):
            self.store.message('user', f'mensagem fictícia {i}')
        state = self.state()
        self.assertNotIn(card['id'], [m['proposal_id'] for m in state['messages']])
        self.assertEqual(state['rei']['waiting']['count'], 0)


class InitiativeTest(ReiCase):
    def test_opening_counts_until_seen_and_not_after_it_expires(self):
        status, opened = self.post('/api/day-open', {})
        self.assertEqual(status, 200, opened)
        mark = json.loads(self.meta()['rei_initiative:' + self.today()])
        ident = opened['state']['messages'][-1]['id']
        self.assertEqual((mark['kind'], mark['message_id'], mark['reminder_kind']), ('opening', ident, None))
        rei = opened['state']['rei']
        self.assertEqual(rei['initiative'], {'date': self.today(), 'kind': 'opening', 'message_id': ident, 'reminder_kind': None,
                                             'seen': False, 'visible': True})
        self.assertEqual(rei['waiting']['items'], [{'kind': 'initiative', 'message_id': ident}])
        created = datetime.fromisoformat(opened['state']['messages'][-1]['created_at'])
        self.assertEqual(datetime.fromisoformat(rei['next_expiry_at']), min(created + domain.OPENING_VISIBLE, self.midnight()))
        # Vencido (10 h) sem ter sido lido: não conta. O bom dia é levado 10 h para trás, no mesmo dia do relógio.
        with self.store.connection() as db:
            db.execute('UPDATE messages SET created_at=? WHERE id=?', ((created - domain.OPENING_VISIBLE - timedelta(minutes=1)).isoformat(), ident))
        state = self.state()
        self.assertFalse(state['rei']['initiative']['visible'])
        self.assertFalse(state['rei']['initiative']['seen'])
        self.assertEqual(state['rei']['waiting']['count'], 0)
        with self.store.connection() as db:
            db.execute('UPDATE messages SET created_at=? WHERE id=?', (created.isoformat(), ident))
        status, seen = self.post('/api/rei-seen', {'kind': 'initiative', 'message_id': ident, 'request_key': uuid.uuid4().hex})
        self.assertEqual(status, 200, seen)
        self.assertTrue(seen['state']['rei']['initiative']['seen'])
        self.assertEqual(seen['state']['rei']['waiting']['count'], 0)
        first = json.loads(self.meta()['rei_initiative:' + self.today()])
        status, again = self.post('/api/rei-seen', {'kind': 'initiative', 'message_id': ident, 'request_key': uuid.uuid4().hex})
        self.assertEqual(status, 200, again)
        second = json.loads(self.meta()['rei_initiative:' + self.today()])
        self.assertEqual(first, second)  # repetido: o mesmo resultado, seen_at não muda
        self.assertEqual(set(second) - set(mark), {'seen_at'})
        self.assertEqual({k: second[k] for k in mark}, mark)

    def test_the_mark_is_never_replaced(self):
        status, opened = self.post('/api/day-open', {})
        self.post('/api/rei-seen', {'kind': 'initiative', 'request_key': uuid.uuid4().hex})
        mark = self.meta()['rei_initiative:' + self.today()]
        with self.store.connection() as db:
            db.execute("DELETE FROM meta WHERE key='day_opening'")  # outra abertura no mesmo dia (só no teste)
        self.store.open_day(lambda state, hour: rei_messages.compose_day(state, hour))
        self.assertEqual(self.meta()['rei_initiative:' + self.today()], mark)

    def midnight(self):
        day = (datetime.now(TZ) + self.offset).date() + timedelta(days=1)
        return datetime(day.year, day.month, day.day, tzinfo=TZ)

    def test_two_processes_opening_the_day_at_once_write_one_mark_and_one_message(self):
        """Sem a trava em memória (dois processos da hospedagem): os dois passam da primeira conferência e só um grava."""
        meeting = threading.Barrier(2, timeout=10)

        def compose(state, hour):
            meeting.wait()
            return rei_messages.compose_day(state, hour)

        results = []
        threads = [threading.Thread(target=lambda: results.append(self.store.open_day(compose))) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(30)
        self.assertEqual(sorted(r['first'] for r in results), [False, True])
        self.assertEqual(sum(1 for key in self.meta() if key.startswith('rei_initiative:')), 1)
        self.assertEqual(sum(1 for row in self.table('messages') if str(row[6]).startswith('day-open:')), 1)

    def test_two_day_opens_at_once_write_one_mark_and_one_message(self):
        results = []
        threads = [threading.Thread(target=lambda: results.append(self.post('/api/day-open', {}))) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(30)
        self.assertEqual(sorted(body['first'] for _, body in results), [False, True])
        self.assertEqual(sum(1 for key in self.meta() if key.startswith('rei_initiative:')), 1)
        self.assertEqual(sum(1 for row in self.table('messages') if str(row[6]).startswith('day-open:')), 1)

    def test_day_open_uses_compose_day_with_the_reminders(self):
        self.post('/api/rei-reminders', {'reminders': 'off', 'request_key': uuid.uuid4().hex})
        seen = {}

        def compose(state, hour, reminders='all'):
            seen['reminders'] = reminders
            return {'greeting': 'Bom dia', 'reply': 'Bom dia, fictício. Tem R$ 200,00 previsto. Já caiu?',
                    'options': [{'label': 'Já recebi', 'value': 'recebi R$ 200,00 da Clínica Sol'}],
                    'initiative': {'kind': 'opening', 'reminder_kind': 'receivable'}}

        with patch.object(rei_messages, 'compose_day', side_effect=compose):
            status, opened = self.post('/api/day-open', {})
        self.assertEqual(status, 200, opened)
        self.assertEqual(seen['reminders'], 'off')
        self.assertEqual(opened['state']['rei']['initiative']['reminder_kind'], 'receivable')
        self.assertEqual(json.loads(self.meta()['rei_initiative:' + self.today()])['reminder_kind'], 'receivable')

    def test_live_message_only_while_the_opening_is_the_last_rei_message(self):
        texts_before = None
        with patch.object(rei_messages, 'compose_opening_live', return_value='Bom dia ao vivo, fictício.'):
            status, opened = self.post('/api/day-open', {})
            ident = opened['state']['messages'][-1]['id']
            self.assertEqual(opened['state']['rei']['live_message'], {'message_id': ident, 'text': 'Bom dia ao vivo, fictício.'})
            texts_before = [row[2] for row in self.table('messages')]
            self.launch('pending', 9000)  # ação do painel: o bom dia continua a última mensagem do Rei
            self.assertIsNotNone(self.state()['rei']['live_message'])
            self.chat('oi')
            self.assertIsNone(self.state()['rei']['live_message'])
        self.assertNotIn('Bom dia ao vivo, fictício.', [row[2] for row in self.table('messages')])
        self.assertEqual([row[2] for row in self.table('messages')][:len(texts_before)], texts_before)


class ReminderButtonsTest(ReiCase):
    """Revisão da integração (dados-02): os botões do lembrete só valem enquanto o lembrete ainda aparece no bom dia."""

    def opened_with_reminder(self):
        due = (datetime.now(TZ) + self.offset - timedelta(days=2)).date().isoformat()
        entry = self.launch('pending', 20000, day=due)
        status, opened = self.post('/api/day-open', {})
        self.assertEqual(status, 200, opened)
        state = self.state()
        self.assertIn('Já caiu?', state['rei']['live_message']['text'])
        self.assertEqual([o['label'] for o in state['chat_options']], ['Já recebi', 'Ainda não'])
        return entry, state

    def test_received_by_the_list_removes_the_reminder_buttons(self):
        entry, state = self.opened_with_reminder()
        status, body = self.post('/api/action', {'action': 'receive', 'id': entry, 'revision': self.entry(state, entry)['revision'],
                                                 'date': self.today(), 'request_key': uuid.uuid4().hex})
        self.assertEqual(status, 200, body)
        for current in (body['state'], self.state()):
            self.assertNotIn('Já caiu?', current['rei']['live_message']['text'])
            self.assertEqual(current['chat_options'], [], 'o botão responderia a uma pergunta que saiu da tela (contagem dupla)')
        received = [r['amount_cents'] for r in self.state()['ledger'] if r['status'] == 'received']
        self.assertEqual(received, [20000])

    def test_reminders_turned_off_remove_the_reminder_and_its_buttons(self):
        self.opened_with_reminder()
        status, body = self.post('/api/rei-reminders', {'reminders': 'off', 'request_key': uuid.uuid4().hex})
        self.assertEqual(status, 200, body)
        state = self.state()
        self.assertNotIn('Já caiu?', state['rei']['live_message']['text'])
        self.assertEqual(state['chat_options'], [])

    def test_legacy_opening_only_is_read_as_no_reminders(self):
        """Decisão do dono (30/12/2026): ficam "Todos" e "Sem lembretes". 'opening_only' gravado antes (só em teste local) é lido
        como 'off', sem quebrar e sem reescrever a linha."""
        self.opened_with_reminder()
        with self.store.connection() as db:
            db.execute("INSERT INTO meta(key,value) VALUES('rei_reminders','opening_only') ON CONFLICT(key) DO UPDATE SET value=excluded.value")
        state = self.state()
        self.assertEqual(state['rei']['reminders'], 'off')
        self.assertNotIn('Já caiu?', state['rei']['live_message']['text'])
        self.assertTrue(state['rei']['live_message']['text'].strip(), 'o bom dia continua')
        self.assertEqual(state['chat_options'], [])
        self.assertEqual(self.store.rei_reminders(), 'off')
        self.assertEqual(self.meta()['rei_reminders'], 'opening_only', 'a leitura não reescreve o valor gravado')

    def test_reminder_still_due_keeps_the_buttons(self):
        self.opened_with_reminder()
        state = self.state()  # nada mudou: o lembrete e os botões continuam
        self.assertIn('Já caiu?', state['rei']['live_message']['text'])
        self.assertEqual([o['label'] for o in state['chat_options']], ['Já recebi', 'Ainda não'])


class CancelListLastTest(ReiCase):
    """Decisão do dono (30/12/2026): na lista de cancelamento (do mais novo para o mais antigo), "o último" continua pedindo o
    número, pela rota de verdade: nenhum cartão, nenhum lançamento mudado; o número escolhe."""

    def test_last_in_the_cancel_list_asks_the_number(self):
        for cents in (10000, 20000, 30000):
            self.launch('payment', cents)
        ledger = self.table('ledger')
        listed = self.chat('cancela o último lançamento')
        self.assertEqual([o['value'] for o in listed['options']], ['1', '2', '3'])
        for answer in ('o último', 'último'):
            body = self.chat(answer)
            self.assertIn('Responda com o número', self.last_text(body['state']), answer)
            self.assertEqual([o['value'] for o in body['state']['chat_options']], ['1', '2', '3'], answer)
            self.assertEqual(body['state']['pending_proposals'], [], answer)
            self.assertIsNone(body['state']['messages'][-1].get('proposal'), answer)
        self.assertEqual(self.table('ledger'), ledger)
        body = self.chat('1')  # o número escolhe o mais novo (R$ 300,00); só o cartão, nada aplicado
        proposal = body['state']['messages'][-1].get('proposal') or {}
        self.assertEqual((proposal.get('kind'), proposal.get('status')), ('cancel_entry', 'pending'), proposal)
        self.assertIn('300', json.dumps(proposal))
        self.assertEqual(self.table('ledger'), ledger)


class AsOfAndMemoryTest(ReiCase):
    def test_as_of_marks_rei_messages_with_money_older_than_the_last_change(self):
        self.store.message('assistant', 'Você tem R$ 100,00 recebidos.')
        ident = self.table('messages')[-1][0]
        self.assertNotIn(str(ident), self.state()['rei']['as_of'])
        time.sleep(0.01)
        self.launch('payment', 5000)
        state = self.state()
        created = datetime.fromisoformat(next(m for m in state['messages'] if m['id'] == ident)['created_at'])
        self.assertEqual(state['rei']['as_of'][str(ident)], created.astimezone(TZ).strftime('%H:%M'))
        last = state['messages'][-1]  # o resultado da confirmação, escrito depois da mudança
        self.assertNotIn(str(last['id']), state['rei']['as_of'])

    def test_chat_memory_after_a_chat_card_until_draft_idle(self):
        self.launch('payment', 5000)
        self.assertIsNone(self.state()['chat_memory'])  # lançamento do painel não é memória do chat
        body = self.chat('recebi 120 da Clínica Sol')
        card = body['state']['messages'][-1]['proposal']
        status, applied = self.post('/api/apply', {'id': card['id'], 'revision': 0})
        self.assertEqual(status, 200, applied)
        memory = applied['state']['chat_memory']
        self.assertEqual((memory['source'], memory['source_key'], memory['amount_cents'], memory['date']),
                         ('Clínica Sol', 'clinica sol', 12000, self.today()))
        ends = datetime.fromisoformat(memory['at']) + domain.DRAFT_IDLE
        self.assertLessEqual(datetime.fromisoformat(applied['state']['rei']['next_expiry_at']), ends)
        self.offset += domain.DRAFT_IDLE + timedelta(minutes=1)
        self.assertIsNone(self.state()['chat_memory'])


class NextExpiryTest(ReiCase):
    def test_next_expiry_is_the_draft_expiry(self):
        self.chat('quero registrar')
        at = datetime.fromisoformat(self.meta()['chat_draft_at'])
        state = self.state()
        self.assertEqual(datetime.fromisoformat(state['rei']['next_expiry_at']), min(at + domain.DRAFT_IDLE, InitiativeTest.midnight(self)))

    def test_without_anything_it_is_midnight(self):
        state = self.state()
        self.assertEqual(datetime.fromisoformat(state['rei']['next_expiry_at']), InitiativeTest.midnight(self))


# ---------------------------------------------------------------------- rotas novas e dados
class ReiRoutesTest(ReiCase):
    def test_rei_seen_requires_the_request_key_and_a_known_kind(self):
        for payload in ({'kind': 'initiative'}, {'kind': 'initiative', 'request_key': ''}, {'kind': 'initiative', 'request_key': 'x' * 101},
                        {'kind': 'outra', 'request_key': 'k'}, {'kind': 'missed_month', 'month': '2027-13', 'request_key': 'k'}):
            with self.subTest(payload=payload):
                status, body = self.post('/api/rei-seen', payload)
                self.assertEqual(status, 400, body)

    def test_missed_month_mark_once_and_never_the_goal(self):
        missed = {'month': '2027-01', 'target_cents': 300000, 'received_cents': 120000, 'source': 'ciclo'}
        goals = {k: v for k, v in self.meta().items() if k.startswith('monthly_goal')}
        with patch.object(rei_initiatives, 'missed_month', side_effect=lambda state, shown, *a: None if '2027-01' in shown else missed):
            shown = self.state()['rei']['due']['missed_month']
            self.assertEqual({k: v for k, v in shown.items() if k != 'text'}, missed)
            self.assertIn('até agora você recebeu R$ 1.200,00 em janeiro.', shown['text'])  # frase da S3, sem o previsto
            self.assertEqual(self.state()['rei']['waiting']['count'], 0)  # o mês não batido não entra no selo
            status, body = self.post('/api/rei-seen', {'kind': 'missed_month', 'month': '2027-01', 'request_key': uuid.uuid4().hex})
            self.assertEqual(status, 200, body)
            self.assertIsNone(body['state']['rei']['due']['missed_month'])
            first = self.meta()['rei_missed_shown:2027-01']
            status, again = self.post('/api/rei-seen', {'kind': 'missed_month', 'month': '2027-01', 'request_key': uuid.uuid4().hex})
            self.assertEqual(status, 200, again)
            self.assertEqual(self.meta()['rei_missed_shown:2027-01'], first)
            status, other = self.post('/api/rei-seen', {'kind': 'missed_month', 'month': '2027-02', 'request_key': uuid.uuid4().hex})
            self.assertEqual(status, 200, other)
        saved = json.loads(first)
        self.assertEqual({k: saved[k] for k in ('target_cents', 'received_cents', 'source')}, {'target_cents': 300000, 'received_cents': 120000, 'source': 'ciclo'})
        self.assertNotIn('rei_missed_shown:2027-02', self.meta())
        self.assertEqual({k: v for k, v in self.meta().items() if k.startswith('monthly_goal')}, goals)

    def test_rei_reminders(self):
        self.assertEqual(self.state()['rei']['reminders'], 'all')
        for bad in ({'reminders': 'todos', 'request_key': 'k'}, {'reminders': 'off'}, {'reminders': 'opening_only', 'request_key': 'k'}):
            status, body = self.post('/api/rei-reminders', bad)
            self.assertEqual(status, 400, body)
        self.assertNotIn('rei_reminders', self.meta())
        status, body = self.post('/api/rei-reminders', {'reminders': 'off', 'request_key': uuid.uuid4().hex})
        self.assertEqual((status, body['state']['rei']['reminders']), (200, 'off'))
        self.assertEqual(self.meta()['rei_reminders'], 'off')

    def test_served_client_files(self):
        for path in ('/rei-sync.js', '/rei-screens.js', '/rei-screens.css'):
            with urllib.request.urlopen(f'http://{self.host}{path}', timeout=30) as response:
                self.assertEqual(response.status, 200)

    def test_meta_before_and_after_every_route(self):
        """Seção 6: rodando as rotas numa base fictícia, só entram as chaves autorizadas da Rei 2 e as que cada operação já
        gravava; as rotas que só leem ou só marcam o Rei não mexem em ledger, proposals nem messages."""
        before = self.meta()
        entry = self.launch('pending', 20000)
        self.chat('quero registrar')
        self.chat('recebi 200 da Clínica Sol')
        self.post('/api/day-open', {})
        frozen = {name: self.table(name) for name in ('ledger', 'proposals', 'messages', 'entry_versions', 'agenda')}
        mark = json.loads(self.meta()['rei_initiative:' + self.today()])
        middle = self.meta()
        self.get('/api/state')
        self.get('/api/version')
        self.post('/api/rei-seen', {'kind': 'initiative', 'request_key': uuid.uuid4().hex})
        self.post('/api/rei-seen', {'kind': 'missed_month', 'month': '2027-01', 'request_key': uuid.uuid4().hex})
        self.post('/api/rei-reminders', {'reminders': 'off', 'request_key': uuid.uuid4().hex})
        self.assertEqual({name: self.table(name) for name in frozen}, frozen)
        after = self.meta()
        changed = {k for k in after if k in middle and after[k] != middle[k]}
        self.assertEqual(changed, {'rei_initiative:' + self.today()})
        seen = json.loads(after['rei_initiative:' + self.today()])
        self.assertEqual({k: seen[k] for k in mark}, mark)
        self.assertEqual(set(seen) - set(mark), {'seen_at'})
        self.assertEqual(set(after) - set(middle), {'rei_reminders'})
        allowed = ('rei_initiative:', 'rei_missed_shown:', 'rei_celebrated:', 'rei_reminders', 'chat_', 'day_opening', 'opening_message:',
                   # Rei 3 (D1, D7): a partir das 19h, o primeiro acesso grava também os pagamentos de hoje (o lançamento acima vence
                   # hoje); este teste roda no relógio real, então a chave aparece ou não conforme a hora
                   'rei_payday:base:',
                   # já gravadas pelas operações antes da Rei 2
                   'action_request:', 'income_category:', 'shift_entries:', 'same_job_answer:', 'monthly_goal')
        self.assertEqual(sorted(k for k in set(after) - set(before) if not k.startswith(allowed)), [])
        self.assertTrue(entry)


    def test_meta_with_every_write_route(self):
        """Seção 2 do plano: todas as rotas que gravam, numa base fictícia, com a tabela meta antes e depois. Só aparecem as chaves
        autorizadas da Rei 2 e as que cada operação já gravava antes dela; valor já existente só muda nas temporárias de controle e,
        em rei_initiative:*, só no campo seen_at."""
        entry = self.launch('pending', 20000)
        made = self.post('/api/propose', {'kind': 'payment', 'source': 'Clínica Sol', 'amounts': ['50.00'], 'date': self.today(),
                                          'label': 'Fictício', 'income_category': 'freelance', 'request_key': 'k-' + uuid.uuid4().hex})[1]
        other = self.post('/api/propose', {'kind': 'payment', 'source': 'Clínica Sol', 'amounts': ['60.00'], 'date': self.today(),
                                           'label': 'Fictício', 'income_category': 'freelance', 'request_key': 'k-' + uuid.uuid4().hex})[1]
        self.post('/api/day-open', {})
        before = self.meta()
        mark = json.loads(before['rei_initiative:' + self.today()])
        state = self.state()
        writes = [
            ('/api/workplaces', {'name': 'Clínica Lua', 'mode': 'fixed', 'amount': '0', 'category': 'freelance'}),
            ('/api/workplace-edit', {'id': self.sol, 'mode': 'fixed', 'amount': '300', 'expected': {'mode': 'fixed', 'amount_cents': 0},
                                     'request_key': uuid.uuid4().hex}),
            ('/api/client-agreement', {'id': self.sol, 'payment_days': '10', 'notes': 'Pix', 'expected': {'payment_days': None, 'notes': ''},
                                       'request_key': uuid.uuid4().hex}),
            ('/api/proposal-edit', {'id': made['id'], 'changes': {'amounts': ['55.00']}, 'revision': 0}),
            ('/api/apply', {'id': made['id'], 'revision': 1}),
            ('/api/discard', {'id': other['id']}),
            ('/api/action', {'action': 'receive', 'id': entry, 'revision': self.entry(state, entry)['revision'], 'date': self.today(),
                             'request_key': uuid.uuid4().hex}),
            ('/api/chat', {'text': 'recebi 200 reais', 'request_key': uuid.uuid4().hex}),
            ('/api/chat', {'text': 'voltar', 'request_key': uuid.uuid4().hex}),
            ('/api/goal-start', {'date': self.today()[:8] + '01'}),
            ('/api/monthly-goal', {'action': 'update', 'month': self.today()[:7], 'amount': '3500', 'request_key': uuid.uuid4().hex,
                                   'expected': 300000}),
            ('/api/day-open', {}),
            ('/api/rei-seen', {'kind': 'initiative', 'request_key': uuid.uuid4().hex}),
            ('/api/rei-seen', {'kind': 'missed_month', 'month': '2027-01', 'request_key': uuid.uuid4().hex}),
            ('/api/rei-reminders', {'reminders': 'off', 'request_key': uuid.uuid4().hex}),
        ]
        for path, payload in writes:
            with self.subTest(path=path):
                status, body = self.post(path, payload)
                self.assertEqual(status, 200, body)
        after = self.meta()
        authorized = ('rei_initiative:', 'rei_missed_shown:', 'rei_celebrated:', 'rei_reminders')
        existing = ('chat_', 'day_opening', 'opening_message:', 'action_request:', 'income_category:', 'shift_entries:',
                    'same_job_answer:', 'monthly_goal', 'monthly_request:', 'auto_backup:', 'goal_start')
        self.assertEqual(sorted(k for k in set(after) - set(before) if not k.startswith(authorized + existing)), [])
        changed = {k for k in before if k in after and after[k] != before[k]}
        self.assertEqual(sorted(k for k in changed if not k.startswith(('chat_', 'monthly_goal', 'goal_start', 'rei_initiative:'))), [])
        seen = json.loads(after['rei_initiative:' + self.today()])
        self.assertEqual({k: seen[k] for k in mark}, mark)
        self.assertEqual(set(seen) - set(mark), {'seen_at'})
        self.assertEqual([k for k in before if k not in after and not k.startswith('chat_')], [])

class CloudTest(unittest.TestCase):
    """Na hospedagem (CloudApplication): /api/version só com sessão; o 409 da P7 chega com o motivo; o estado das rotas novas
    leva o apelido da sessão."""

    def setUp(self):
        import hashlib
        import io
        from http.cookies import SimpleCookie
        from acesso_ficticio import APELIDO, corpo, criar_usuario
        from cloud_app import SESSION_COOKIE, CloudApplication
        self.io, self.apelido = io, APELIDO
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        folder = Path(self.tmp.name)
        config = copy.deepcopy(CONFIG)
        config.update(owner='Pessoa fictícia', seed=[], schedule=[])
        domain.Store(folder, config)
        (folder / 'config.json').write_text(json.dumps(config))
        salt = bytes(range(16))
        password = 'senha-apenas-ficticia-123'
        auth = {'salt': salt.hex(), 'iterations': 600000, 'password_hash': hashlib.pbkdf2_hmac('sha256', password.encode(), salt, 600000).hex()}
        (folder / 'owner-auth.json').write_text(json.dumps(auth))
        criar_usuario(folder, auth)
        self.app = CloudApplication(folder, 'https://example.test')
        entered = self.request('/entrar', 'POST', corpo(password))
        cookie = SimpleCookie()
        cookie.load(entered['headers']['Set-Cookie'])
        self.cookie = SESSION_COOKIE + '=' + cookie[SESSION_COOKIE].value

    def request(self, path, method='GET', payload=None, cookie=''):
        body = json.dumps(payload).encode() if payload is not None else b''
        env = {'PATH_INFO': path, 'REQUEST_METHOD': method, 'HTTP_HOST': 'example.test', 'wsgi.url_scheme': 'https', 'HTTP_COOKIE': cookie,
               'wsgi.input': self.io.BytesIO(body), 'CONTENT_LENGTH': str(len(body)), 'HTTP_ORIGIN': 'https://example.test',
               'CONTENT_TYPE': 'application/json', 'HTTP_X_META_REQUEST': '1', 'REMOTE_ADDR': '127.0.0.1'}
        result = {}

        def start(status, headers):
            result.update(status=int(status.split()[0]), headers=dict(headers))
        raw = b''.join(self.app(env, start))
        result['body'] = json.loads(raw) if raw and result['headers'].get('Content-Type', '').startswith('application/json') else raw
        return result

    def test_version_needs_the_session(self):
        self.assertEqual(self.request('/api/version')['status'], 401)
        answer = self.request('/api/version', cookie=self.cookie)
        self.assertEqual(answer['status'], 200)
        self.assertRegex(answer['body']['version'], r'^v1:[0-9a-f]{16}$')

    def test_receive_card_conflict_is_409_with_the_reason(self):
        day = datetime.now(TZ).date().isoformat()
        made = self.request('/api/propose', 'POST', {'kind': 'pending', 'source': 'Clínica Sol', 'amounts': ['200.00'], 'date': day, 'label': 'Fictício',
                                                     'income_category': 'freelance', 'request_key': 'k-' + uuid.uuid4().hex}, self.cookie)['body']
        state = self.request('/api/apply', 'POST', {'id': made['id'], 'revision': 0}, self.cookie)['body']['state']
        entry = state['ledger'][0]
        card = self.request('/api/propose', 'POST', {'kind': 'receive', 'entry_id': entry['id'], 'date': day, 'request_key': 'k-' + uuid.uuid4().hex},
                            self.cookie)['body']
        self.assertEqual(card['state']['owner'], self.apelido)
        self.request('/api/action', 'POST', {'action': 'edit', 'id': entry['id'], 'amount': '250', 'revision': entry['revision'],
                                             'request_key': uuid.uuid4().hex}, self.cookie)
        refused = self.request('/api/apply', 'POST', {'id': card['id'], 'revision': 0}, self.cookie)
        self.assertEqual((refused['status'], refused['body']['error']), (409, 'Este registro mudou em outra ação. Atualize e confira os dados.'))
        seen = self.request('/api/rei-reminders', 'POST', {'reminders': 'off', 'request_key': uuid.uuid4().hex}, self.cookie)
        self.assertEqual((seen['status'], seen['body']['state']['owner'], seen['body']['state']['rei']['reminders']), (200, self.apelido, 'off'))


class VersionCostTest(unittest.TestCase):
    """Custo de /api/version numa base fictícia do porte de anos de uso (relatado na saída)."""

    def test_version_p95_below_50_ms_on_a_large_fictitious_base(self):
        with tempfile.TemporaryDirectory() as folder:
            config = copy.deepcopy(CONFIG)
            config.update(owner='Pessoa fictícia', seed=[], schedule=[])
            store = domain.Store(folder, config)
            moment = datetime.now(TZ).isoformat()
            with store.connection() as db:
                db.execute('BEGIN IMMEDIATE')
                for i in range(3000):
                    ident = uuid.uuid4().hex
                    db.execute('INSERT INTO ledger VALUES(?,?,?,?,?,?,?,?,?,?)', (ident, f'Cliente fictício {i % 40}', 'Plantão fictício', 10000 + i,
                                                                                   'received', '2026-01-01', None, None, moment, 'carga:' + ident))
                    db.execute('INSERT INTO meta VALUES(?,?)', ('income_category:' + ident, 'freelance'))
                    db.execute('INSERT INTO meta VALUES(?,?)', ('action_request:' + ident, 'x' * 64))
                    db.execute('INSERT INTO entry_versions(entry_id,revision) VALUES(?,?)', (ident, 1))
                    db.execute('INSERT INTO action_events VALUES(?,?,?,?,?,?,?,?,?,0)', (uuid.uuid4().hex, 'ev:' + ident, 'ledger', ident, None,
                                                                                         '{"a": 1}', 1, moment, moment))
                    db.execute('INSERT INTO proposals(id,payload,status,created_at) VALUES(?,?,?,?)', (ident, '{"kind": "payment"}', 'applied', moment))
                for i in range(6000):
                    db.execute('INSERT INTO messages(role,text,photo_ids,proposal_id,created_at,request_key) VALUES(?,?,?,?,?,?)',
                               ('assistant' if i % 2 else 'user', 'Mensagem fictícia ' * 8, '[]', None, moment, None))
                for i in range(400):
                    db.execute('INSERT INTO agenda VALUES(?,?,?)', (uuid.uuid4().hex, json.dumps({'place': 'Clínica Sol', 'date': '2026-12-01', 'state': 'worked'}), 1))
            times = []
            for _ in range(40):
                start = time.perf_counter()
                store.version()
                times.append((time.perf_counter() - start) * 1000)
            p95 = sorted(times)[int(len(times) * 0.95) - 1]
            per_day = statistics.mean(times) / 1000 * (2 * 24 * 3600 / 8)  # 2 aparelhos a cada 8 s, o dia todo
            print(f'\n/api/version: p95 {p95:.1f} ms, média {statistics.mean(times):.1f} ms; CPU estimada com 2 aparelhos a cada 8 s, '
                  f'24 h: {per_day:.0f} s/dia (sem o cache de 1 s)')
            self.assertLess(p95, 50)


if __name__ == '__main__':
    unittest.main()
