"""Chat por regras (issue #24) ligado ao banco e às rotas: nada é gravado sem confirmação no cartão.

Banco temporário, dados fictícios e nenhuma chamada de rede.
"""
import copy
import hashlib
import io
import json
import os
import tempfile
import unittest
import urllib.error
from http.cookies import SimpleCookie
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import chat_rules
import server
from cloud_app import CloudAgent, CloudApplication, SESSION_COOKIE
from domain import Store

CONFIG = json.loads((Path(__file__).parents[1] / 'config.example.json').read_text())
CONFIG.update(owner='Pessoa fictícia', seed=[], schedule=[], monthly_goals={'2026-12': 300000})
TODAY = '2026-12-23'
FINANCIAL_TABLES = ('ledger', 'entry_versions', 'action_events', 'agenda', 'job_dates', 'payment_checks')


class StoreCase(unittest.TestCase):
    """Banco temporário com o dia fixo, para as datas relativas não dependerem do relógio."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        clock = patch('domain.today', return_value=TODAY)
        clock.start()
        self.addCleanup(clock.stop)
        env = patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        for name in ('OPENAI_API_KEY', 'OPENAI_MODEL', 'META_AI_BACKEND'):
            os.environ.pop(name, None)
        self.store = Store(self.tmp.name, copy.deepcopy(CONFIG))
        self.store.add_workplace({'name': 'Bar Exemplo', 'mode': 'fixed', 'amount': '100'})

    def add(self, kind, source, amount, day, category='freelance', work=None):
        payload = {'kind': kind, 'source': source, 'amounts': [amount], 'date': day, 'label': 'Registro fictício', 'income_category': category}
        if work:
            payload['work_date'] = work
        self.store.apply(self.store.proposal(payload))
        return self.store.snapshot()['ledger'][0]

    def entry(self, ident):
        return next(r for r in self.store.snapshot()['ledger'] if r['id'] == ident)

    def tables(self, names=FINANCIAL_TABLES):
        exported = self.store.export()['tables']
        return {name: exported[name] for name in names}

    def cancel_proposal(self, row, **extra):
        return self.store.proposal({'kind': 'cancel_entry', 'entry_id': row['id'], 'entry_revision': row['revision'], 'source': row['source'],
                                    'amount_cents': row['amount_cents'], 'entry_date': row['received_on'] or row['due_on'], **extra})

    def event_of(self, proposal_id):
        with self.store.connection() as db:
            return db.execute('SELECT * FROM action_events WHERE request_key=?', (proposal_id,)).fetchone()


class CancelEntryProposalTest(StoreCase):
    def test_confirming_cancels_softly_keeps_history_and_can_be_undone(self):
        row = self.add('payment', 'Bar Exemplo', '180', '2026-12-22')
        stored_before = self.tables(('ledger',))
        ident = self.cancel_proposal(row)
        self.assertEqual(self.tables(('ledger', 'entry_versions')), {**stored_before, 'entry_versions': []})  # a proposta sozinha não muda nada
        message = self.store.apply(ident)
        self.assertEqual(message, 'Cancelado: R$ 180,00 · Bar Exemplo. O registro continua no histórico.')
        state = self.store.snapshot()
        self.assertEqual(self.entry(row['id'])['status'], 'cancelled')
        self.assertEqual((state['received_cents'], state['monthly_received_cents']), (0, 0))
        with self.store.connection() as db:
            raw = [dict(r) for r in db.execute('SELECT * FROM ledger')]
            version = dict(db.execute('SELECT * FROM entry_versions WHERE entry_id=?', (row['id'],)).fetchone())
        self.assertEqual(raw, [{k: row[k] for k in raw[0]}])  # a linha original fica idêntica: o cancelamento mora em entry_versions
        self.assertEqual((version['status_override'], version['revision']), ('cancelled', 1))
        event = self.event_of(ident)
        self.assertIsNotNone(event)
        self.assertEqual((event['entity'], event['entity_id'], event['undone']), ('ledger', row['id'], 0))
        self.store.command({'action': 'undo', 'event_id': event['id'], 'request_key': 'desfazer-cancelamento'})
        self.assertEqual(self.entry(row['id'])['status'], 'received')
        self.assertEqual(self.store.snapshot()['received_cents'], 18000)

    def test_linked_agenda_follows_the_cancellation_and_the_undo(self):
        self.store.command({'entity': 'agenda', 'action': 'create', 'request_key': 'trabalho-ficticio', 'state': 'confirmed',
                            'workplace_id': 'aplus', 'date': '2026-12-26', 'amount': '200', 'payment_date': '2026-12-31'})
        job = self.store.snapshot()['schedule'][0]
        row = self.entry(job['entry_id'])
        ident = self.cancel_proposal(row)
        self.store.apply(ident)
        self.assertEqual(self.store.snapshot()['schedule'][0]['state'], 'cancelled')
        self.assertEqual(self.entry(row['id'])['status'], 'cancelled')
        self.assertIsNotNone(self.event_of('ledger-agenda:' + ident))
        self.store.command({'action': 'undo', 'event_id': self.event_of(ident)['id'], 'request_key': 'desfazer-agenda'})
        self.assertEqual(self.store.snapshot()['schedule'][0]['state'], 'confirmed')
        self.assertEqual(self.entry(row['id'])['status'], 'scheduled')

    def test_refusals_change_nothing(self):
        row = self.add('pending', 'Bar Exemplo', '250', '2026-12-30', work='2026-12-20')
        stale = self.cancel_proposal(row)
        self.store.command({'entity': 'ledger', 'action': 'reschedule', 'id': row['id'], 'revision': 0, 'date': '2026-12-31', 'request_key': 'remarcar'})
        before = self.tables()
        with self.assertRaisesRegex(ValueError, 'Este registro mudou em outra ação'):
            self.store.apply(stale)
        self.assertEqual(self.tables(), before)
        with self.assertRaisesRegex(ValueError, 'Lançamento não encontrado'):
            self.store.proposal({'kind': 'cancel_entry', 'entry_id': 'inexistente', 'entry_revision': 0})
        for bad in ({'entry_id': '', 'entry_revision': 0}, {'entry_id': row['id']}, {'entry_id': row['id'], 'entry_revision': '1'},
                    {'entry_id': row['id'], 'entry_revision': True}, {'entry_id': 7, 'entry_revision': 0}):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, 'Tipo de lançamento não reconhecido'):
                self.store.proposal({'kind': 'cancel_entry', **bad})
        self.assertEqual(self.tables(), before)
        fresh = self.entry(row['id'])
        first, second = self.cancel_proposal(fresh), self.cancel_proposal(fresh)
        self.store.apply(first)
        after_cancel = self.tables()
        with self.assertRaisesRegex(ValueError, 'Este lançamento está cancelado'):
            self.store.apply(second)
        with self.assertRaisesRegex(ValueError, 'Este lançamento está cancelado'):
            self.cancel_proposal(self.entry(row['id']))
        self.assertEqual(self.tables(), after_cancel)

    def test_entry_removed_after_the_card_is_reported(self):
        row = self.add('pending', 'Bar Exemplo', '250', '2026-12-30')
        ident = self.cancel_proposal(row)
        with self.store.connection() as db:
            db.execute('UPDATE proposals SET payload=? WHERE id=?', (json.dumps({'kind': 'cancel_entry', 'entry_id': 'sumiu', 'entry_revision': 0}), ident))
        before = self.tables()
        with self.assertRaisesRegex(ValueError, 'Lançamento não encontrado'):
            self.store.apply(ident)
        self.assertEqual(self.tables(), before)

    def test_applying_twice_does_not_duplicate_anything(self):
        row = self.add('payment', 'Bar Exemplo', '180', '2026-12-22')
        ident = self.cancel_proposal(row)
        self.store.apply(ident)
        once = self.tables()
        self.assertEqual(self.store.apply(ident), 'Esse lançamento já foi registrado. Nenhum valor foi duplicado.')
        self.assertEqual(self.tables(), once)
        self.assertEqual(len([e for e in once['action_events'] if e['request_key'] == ident]), 1)

    def test_cancel_card_never_creates_a_ledger_row_or_a_payment_check(self):
        row = self.add('payment', 'Bar Exemplo', '180', '2026-12-22')
        self.store.apply(self.cancel_proposal(row), ['999,00'])  # valores enviados junto são ignorados
        tables = self.tables()
        self.assertEqual(len(tables['ledger']), 1)
        self.assertEqual(tables['ledger'][0]['amount_cents'], 18000)
        self.assertEqual(tables['payment_checks'], [])

    def test_cancel_card_cannot_be_edited_and_carries_only_identification(self):
        row = self.add('payment', 'Bar Exemplo', '180', '2026-12-22')
        ident = self.cancel_proposal(row, amounts=['1'], date='2026-12-01', label='texto livre', income_category='salary')
        with self.store.connection() as db:
            payload = json.loads(db.execute('SELECT payload FROM proposals WHERE id=?', (ident,)).fetchone()['payload'])
        self.assertEqual(set(payload), {'kind', 'entry_id', 'entry_revision', 'source', 'amount_cents', 'entry_date'})
        for changes in ({'amounts': ['50']}, {'date': '2026-12-01'}, {'source': 'Outra origem'}):
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, 'O cancelamento não pode ser editado'):
                self.store.edit_proposal(ident, changes, 0)
        self.assertEqual(self.entry(row['id'])['status'], 'received')

    def test_discarded_cancel_card_keeps_the_entry(self):
        row = self.add('payment', 'Bar Exemplo', '180', '2026-12-22')
        ident = self.cancel_proposal(row)
        self.store.discard(ident)
        with self.assertRaisesRegex(ValueError, 'descartado'):
            self.store.apply(ident)
        self.assertEqual(self.entry(row['id'])['status'], 'received')


class ChatDraftStorageTest(StoreCase):
    def test_roundtrip_delete_and_size_limit(self):
        self.assertIsNone(self.store.chat_draft())
        draft = {'v': 1, 'intent': 'received', 'amount': '180.00', 'source': 'Padaria Fictícia'}
        self.store.set_chat_draft(draft)
        self.assertEqual(self.store.chat_draft(), draft)
        self.store.set_chat_draft({**draft, 'amount': '190.00'})
        self.assertEqual(self.store.chat_draft()['amount'], '190.00')
        self.store.set_chat_draft(None)
        self.assertIsNone(self.store.chat_draft())
        self.store.set_chat_draft(draft)
        self.store.set_chat_draft({'v': 1, 'source': 'x' * 3000})
        self.assertIsNone(self.store.chat_draft())
        for junk in ('texto', ['lista'], 7):
            self.store.set_chat_draft(draft)
            self.store.set_chat_draft(junk)
            self.assertIsNone(self.store.chat_draft())

    def test_corrupted_value_is_ignored_and_draft_stays_out_of_the_snapshot(self):
        with self.store.connection() as db:
            db.execute("INSERT INTO meta VALUES('chat_draft','{isso não é json')")
        self.assertIsNone(self.store.chat_draft())
        with self.store.connection() as db:
            db.execute("UPDATE meta SET value='[1,2]' WHERE key='chat_draft'")
        self.assertIsNone(self.store.chat_draft())
        self.store.set_chat_draft({'v': 1, 'source': 'Marca do rascunho'})
        self.assertNotIn('Marca do rascunho', json.dumps(self.store.snapshot(), ensure_ascii=False))
        self.assertNotIn('chat_draft', self.store.snapshot())
        self.assertEqual(self.store.snapshot()['monthly_goals'], {**CONFIG['monthly_goals']})


class AskModelTest(StoreCase):
    """Regras primeiro: a IA só é chamada quando as regras não entendem e existe IA configurada."""

    def setUp(self):
        super().setUp()
        self.rules_agent = SimpleNamespace(available=False, mode='rules', last_success=None, failed=False)
        self.cloud_agent = SimpleNamespace(available=False, mode='cloud', last_success=None, failed=False)
        self.calls = []

    def network(self, error=urllib.error.URLError('sem rede no teste')):
        def fake(request, timeout=None):
            self.calls.append(request.full_url)
            raise error
        return patch('server.urllib.request.urlopen', fake)

    def ask(self, text, agent=None, draft=None, photos=()):
        return server.ask_model(text, self.store.snapshot(), list(photos), self.store, agent or self.rules_agent, draft)

    def test_without_ai_everything_is_answered_by_rules(self):
        with self.network():
            reply, proposal, mode, draft = self.ask('recebi 180 do bar exemplo ontem')
            self.assertEqual((mode, draft), ('rules', None))
            self.assertEqual(proposal, {'kind': 'payment', 'source': 'Bar Exemplo', 'amounts': ['180.00'], 'income_category': 'freelance',
                                        'date': '2026-12-22', 'label': 'Recebimento informado no chat'})
            reply, proposal, mode, draft = self.ask('qual a capital da França?')
            self.assertEqual((proposal, mode, draft), (None, 'rules', None))
            self.assertIn('Nada é gravado sem você confirmar no cartão.', reply)
            # Mesmo com chave configurada, o modo "rules" do agente local nunca usa a rede.
            os.environ.update(OPENAI_API_KEY='chave-ficticia', OPENAI_MODEL='modelo-ficticio')
            self.assertEqual(self.ask('qual a capital da França?')[2], 'rules')
        self.assertEqual(self.calls, [])
        self.assertEqual(self.store.snapshot()['ledger'], [])

    def test_with_ai_configured_understood_messages_never_reach_the_network(self):
        os.environ.update(OPENAI_API_KEY='chave-ficticia', OPENAI_MODEL='modelo-ficticio')
        with self.network(AssertionError('a rede não pode ser chamada')):
            for text in ('recebi 180 do bar exemplo ontem', 'recebi 180 ontem', 'quanto falta?', 'cancela o último lançamento', 'ajuda', 'oi', 'entrei 18h10'):
                with self.subTest(text=text):
                    self.assertEqual(self.ask(text, self.cloud_agent)[2], 'rules')
        self.assertEqual(self.calls, [])

    def test_with_ai_configured_only_what_rules_do_not_understand_is_sent_and_failures_fall_back_to_help(self):
        os.environ.update(OPENAI_API_KEY='chave-ficticia', OPENAI_MODEL='modelo-ficticio')
        with self.network():
            reply, proposal, mode, draft = self.ask('qual a capital da França?', self.cloud_agent)
        self.assertEqual(self.calls, ['https://api.openai.com/v1/responses'])
        self.assertEqual((proposal, mode, draft), (None, 'rules', None))
        self.assertIn('Ainda não sei responder isso.', reply)

    def test_ai_answer_is_used_when_rules_do_not_understand(self):
        os.environ.update(OPENAI_API_KEY='chave-ficticia', OPENAI_MODEL='modelo-ficticio')
        answer = ('Resposta fictícia da IA.', None, 'openai')
        with patch('server.consult_ai', return_value=answer) as consult:
            self.assertEqual(self.ask('qual a capital da França?', self.cloud_agent), ('Resposta fictícia da IA.', None, 'openai', None))
            self.assertEqual(consult.call_count, 1)
            self.assertEqual(self.ask('quanto falta?', self.cloud_agent)[2], 'rules')
            self.assertEqual(consult.call_count, 1)

    def test_open_draft_is_answered_by_rules_even_with_ai_configured(self):
        os.environ.update(OPENAI_API_KEY='chave-ficticia', OPENAI_MODEL='modelo-ficticio')
        with self.network(AssertionError('a rede não pode ser chamada')):
            _, proposal, _, draft = self.ask('recebi 180 ontem', self.cloud_agent)
            self.assertIsNone(proposal)
            reply, proposal, mode, draft = self.ask('bar exemplo', self.cloud_agent, draft)
        self.assertEqual((proposal['kind'], proposal['source'], mode, draft), ('payment', 'Bar Exemplo', 'rules', None))

    def test_ai_failure_is_said_in_the_reply_and_shown_in_the_agent_status(self):
        os.environ.update(OPENAI_API_KEY='chave-ficticia', OPENAI_MODEL='modelo-ficticio')
        agent = CloudAgent()
        self.assertEqual(agent.status()['ai_status'], 'ready')
        with self.network(urllib.error.HTTPError('https://api.openai.com/v1/responses', 401, 'Unauthorized', None, None)):
            reply, proposal, mode, draft = self.ask('qual foi meu melhor mês?', agent)
        self.assertEqual((proposal, mode, draft), (None, 'rules', None))
        self.assertTrue(reply.startswith('A IA não respondeu agora; respondi só com as regras.\nAinda não sei responder isso.'), reply)
        self.assertLessEqual(len(reply), 400)
        self.assertTrue(agent.failed)
        self.assertEqual((agent.status()['ai_status'], agent.status()['ai_connected']), ('error', False))
        # Mensagem entendida pelas regras não consulta a IA e não muda o estado; a próxima resposta da IA limpa a falha.
        with self.network(AssertionError('a rede não pode ser chamada')):
            self.assertNotIn('A IA não respondeu', self.ask('quanto falta?', agent)[0])
        self.assertTrue(agent.failed)

    def test_what_rules_only_hint_at_still_reaches_the_ai(self):
        os.environ.update(OPENAI_API_KEY='chave-ficticia', OPENAI_MODEL='modelo-ficticio')
        answer = ('Resposta fictícia da IA.', None, 'openai')
        with patch('server.consult_ai', return_value=answer) as consult:
            for text in ('250', 'me ajuda a planejar janeiro', 'recebi uma proposta de 3000 da Firma Beta, vale a pena?'):
                with self.subTest(text=text):
                    self.assertEqual(self.ask(text, self.cloud_agent)[:3], answer)
            self.assertEqual(consult.call_count, 3)
            self.assertEqual(self.ask('ajuda', self.cloud_agent)[2], 'rules')
            self.assertEqual(consult.call_count, 3)
        # Sem IA, o número solto continua com a dica das regras.
        os.environ.pop('OPENAI_API_KEY')
        self.assertIn('Recebi só um número', self.ask('250')[0])

    def test_photos_keep_the_previous_flow_and_leave_the_draft_alone(self):
        photo = 'a' * 32
        folder = Path(self.tmp.name) / 'photos'
        folder.mkdir()
        (folder / (photo + '.png')).write_bytes(b'\x89PNG\r\n\x1a\n' + b'0' * 30)
        with self.store.connection() as db:
            db.execute('INSERT INTO photos VALUES(?,?,?,?,?)', (photo, 'hash-ficticio', photo + '.png', 'image/png', '2026-12-23T10:00:00-03:00'))
        draft = {'v': 1, 'intent': 'received', 'day': TODAY, 'turns': 0}
        with patch('server.chat_rules.interpret', side_effect=AssertionError('fotos não passam pelas regras')):
            reply, proposal, mode, kept = self.ask('', draft=draft, photos=[photo])
        self.assertEqual((proposal, mode, kept), (None, 'rules', draft))
        self.assertIn('Guardei a foto', reply)
        os.environ.update(OPENAI_API_KEY='chave-ficticia', OPENAI_MODEL='modelo-ficticio')
        with self.network(), self.assertRaisesRegex(ValueError, 'Não consegui interpretar a resposta da IA'):
            self.ask('', self.cloud_agent, draft, [photo])
        with self.assertRaisesRegex(ValueError, 'Foto'):
            self.ask('recebi 180 do bar exemplo ontem', photos=['b' * 32])


class RouteCase(unittest.TestCase):
    """Hospedagem de mentira com dia fixo, sem IA e sem rede: as mensagens entram pela rota /api/chat."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        clock = patch('domain.today', return_value=TODAY)
        clock.start()
        self.addCleanup(clock.stop)
        env = patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        for name in ('OPENAI_API_KEY', 'OPENAI_MODEL', 'META_AI_BACKEND'):
            os.environ.pop(name, None)
        network = patch('server.urllib.request.urlopen', side_effect=AssertionError('a rede não pode ser chamada'))
        network.start()
        self.addCleanup(network.stop)
        folder = Path(self.tmp.name)
        Store(folder, copy.deepcopy(CONFIG)).add_workplace({'name': 'Bar Exemplo', 'mode': 'fixed', 'amount': '100'})
        (folder / 'config.json').write_text(json.dumps(CONFIG))
        self.password = 'senha-apenas-ficticia-123'
        salt = bytes(range(16))
        (folder / 'owner-auth.json').write_text(json.dumps({'salt': salt.hex(), 'iterations': 600000,
                                                            'password_hash': hashlib.pbkdf2_hmac('sha256', self.password.encode(), salt, 600000).hex()}))
        self.app = CloudApplication(folder, 'https://example.test')
        self.store = self.app.server.store
        login = self.request('/entrar', {'password': self.password}, cookie='')
        cookie = SimpleCookie()
        cookie.load(login['headers']['Set-Cookie'])
        self.cookie = SESSION_COOKIE + '=' + cookie[SESSION_COOKIE].value
        self.keys = 0

    def request(self, path, payload=None, cookie=None):
        body = json.dumps(payload).encode() if payload is not None else b''
        result = {}
        env = {'PATH_INFO': path, 'REQUEST_METHOD': 'POST' if payload is not None else 'GET', 'HTTP_HOST': 'example.test', 'wsgi.url_scheme': 'https',
               'HTTP_COOKIE': self.cookie if cookie is None else cookie, 'wsgi.input': io.BytesIO(body), 'CONTENT_LENGTH': str(len(body)),
               'HTTP_ORIGIN': 'https://example.test', 'CONTENT_TYPE': 'application/json', 'HTTP_X_META_REQUEST': '1', 'REMOTE_ADDR': '127.0.0.1'}

        def start(status, headers):
            result.update(status=int(status.split()[0]), headers=dict(headers))
        result['body'] = json.loads(b''.join(self.app(env, start)) or b'{}')
        return result

    def say(self, text, key=None):
        self.keys += 1
        return self.request('/api/chat', {'text': text, 'photo_ids': [], 'request_key': key or f'mensagem-{self.keys}'})

    def state(self):
        return self.request('/api/state')['body']

    def last_card(self):
        return self.state()['messages'][-1]['proposal']

    def last_reply(self):
        return self.state()['messages'][-1]['text']

    def confirm(self, card=None):
        card = card or self.last_card()
        return self.request('/api/apply', {'id': card['id'], 'revision': card.get('revision', 0)})

    def place(self):
        return next(p['id'] for p in self.state()['workplaces'] if p['name'] == 'Bar Exemplo')


class AgendaLinkTest(StoreCase):
    """Vínculo entre lançamento e agenda: nunca troca um lançamento ativo e religa depois de um cancelamento."""

    def job(self, **extra):
        place = next(p['id'] for p in self.store.snapshot()['workplaces'] if p['name'] == 'Bar Exemplo')
        self.store.command({'entity': 'agenda', 'action': 'create', 'request_key': 'trabalho-ficticio', 'state': 'confirmed', 'workplace_id': place,
                            'date': '2026-12-20', **extra})
        return self.store.snapshot()['schedule'][0]

    def test_proposal_for_a_job_already_scheduled_on_the_agenda_is_refused_and_nothing_changes(self):
        job = self.job(amount='200', payment_date='2026-12-30')
        before = self.tables()
        for kind, day in (('pending', '2026-12-30'), ('payment', '2026-12-22')):
            with self.subTest(kind=kind):
                ident = self.store.proposal({'kind': kind, 'source': 'Bar Exemplo', 'amounts': ['200'], 'date': day, 'work_date': '2026-12-20',
                                             'label': 'Registro fictício', 'income_category': 'freelance'})
                with self.assertRaisesRegex(ValueError, 'Este trabalho já está agendado nesta data'):
                    self.store.apply(ident)
                self.assertEqual(self.tables(), before)
        state = self.store.snapshot()
        self.assertEqual((state['schedule'][0]['state'], state['schedule'][0]['entry_id']), ('confirmed', job['entry_id']))
        self.assertEqual((len(state['ledger']), state['pending_cents']), (1, 20000))

    def test_job_without_value_is_linked_and_relinked_after_cancel_and_relaunch(self):
        self.job()
        first = self.add('pending', 'Bar Exemplo', '520', '2027-01-05', work='2026-12-20')
        job = self.store.snapshot()['schedule'][0]
        self.assertEqual((job['state'], job['entry_id']), ('worked', first['id']))
        self.store.apply(self.cancel_proposal(first))
        second = self.add('pending', 'Bar Exemplo', '250', '2027-01-05', work='2026-12-20')
        job = self.store.snapshot()['schedule'][0]
        self.assertEqual((job['state'], job['entry_id']), ('worked', second['id']))  # a agenda acompanha o lançamento válido
        self.assertEqual({r['id']: r['status'] for r in self.store.snapshot()['ledger']}, {first['id']: 'cancelled', second['id']: 'pending'})
        # Outro lançamento no mesmo dia (segundo turno, pelo formulário) não rouba o vínculo do lançamento ativo.
        self.add('pending', 'Bar Exemplo', '99', '2027-01-05', work='2026-12-20')
        self.assertEqual(self.store.snapshot()['schedule'][0]['entry_id'], second['id'])

    def test_snapshot_tells_the_last_action_of_each_entry(self):
        old = self.add('pending', 'Bar Exemplo', '250', '2027-01-05', work='2026-12-20')
        new = self.add('scheduled', 'Empresa Fictícia', '300', '2027-01-10', 'project')
        rows = {r['id']: r for r in self.store.snapshot()['ledger']}
        self.assertTrue(all(r['changed_at'] >= r['created_at'] for r in rows.values()))
        self.assertLess(rows[old['id']]['changed_at'], rows[new['id']]['changed_at'])
        self.store.apply(self.store.proposal({'kind': 'receive', 'entry_id': old['id'], 'date': TODAY}))
        rows = {r['id']: r for r in self.store.snapshot()['ledger']}
        self.assertGreater(rows[old['id']]['changed_at'], rows[new['id']]['changed_at'])
        self.assertEqual(self.store.snapshot()['ledger'][0]['id'], new['id'])  # a ordem do retrato continua sendo a de criação


class ChatRouteTest(RouteCase):
    """Fluxo completo pela rota /api/chat da hospedagem: mensagem, cartão, confirmação e cancelamento."""

    def test_message_then_card_then_confirmation_then_cancel_and_undo(self):
        first = self.say('recebi 180 ontem')
        self.assertEqual((first['status'], first['body']), (200, {'ok': True, 'mode': 'rules'}))
        state = self.state()
        self.assertEqual((state['ledger'], state['pending_proposals']), ([], []))
        self.assertIn('De qual empresa?', state['messages'][-1]['text'])
        self.assertEqual(self.store.chat_draft()['amount'], '180.00')
        self.assertNotIn('chat_draft', state)

        second = self.say('bar exemplo')
        self.assertEqual(second['status'], 200)
        state = self.state()
        self.assertEqual(state['ledger'], [])  # o cartão ainda não foi confirmado
        self.assertIsNone(self.store.chat_draft())
        self.assertEqual(len(state['pending_proposals']), 1)
        card = state['messages'][-1]['proposal']
        self.assertEqual({k: card[k] for k in ('kind', 'source', 'amounts', 'date', 'income_category', 'status')},
                         {'kind': 'payment', 'source': 'Bar Exemplo', 'amounts': ['180.00'], 'date': '2026-12-22', 'income_category': 'freelance', 'status': 'pending'})

        applied = self.request('/api/apply', {'id': card['id'], 'revision': 0})
        self.assertEqual(applied['status'], 200)
        ledger = applied['body']['state']['ledger']
        self.assertEqual([(r['source'], r['amount_cents'], r['status'], r['received_on'], r['income_category']) for r in ledger],
                         [('Bar Exemplo', 18000, 'received', '2026-12-22', 'freelance')])
        self.assertEqual(applied['body']['state']['monthly_received_cents'], 18000)

        asked = self.say('gostaria de cancelar a última ação lançada no trabalho Bar Exemplo')
        self.assertEqual(asked['status'], 200)
        state = self.state()
        self.assertEqual(state['ledger'][0]['status'], 'received')  # pedir o cancelamento não cancela
        cancel_card = state['messages'][-1]['proposal']
        self.assertEqual((cancel_card['kind'], cancel_card['entry_id'], cancel_card['status']), ('cancel_entry', ledger[0]['id'], 'pending'))
        self.assertIn('Para cancelar, confirme no cartão', state['messages'][-1]['text'])
        self.assertEqual(self.request('/api/proposal-edit', {'id': cancel_card['id'], 'revision': 0, 'changes': {'amounts': ['1']}})['status'], 400)

        again = self.say('cancela o último lançamento')
        self.assertEqual(again['status'], 200)
        self.assertIsNone(self.last_card())
        self.assertIn('Já existe um cartão de cancelamento aberto', self.state()['messages'][-1]['text'])

        cancelled = self.request('/api/apply', {'id': cancel_card['id'], 'revision': 0})
        self.assertEqual(cancelled['status'], 200)
        self.assertEqual(cancelled['body']['message'], 'Cancelado: R$ 180,00 · Bar Exemplo. O registro continua no histórico.')
        self.assertEqual(cancelled['body']['state']['ledger'][0]['status'], 'cancelled')
        self.assertEqual(cancelled['body']['state']['received_cents'], 0)
        self.assertTrue(cancelled['body']['event_id'])
        self.assertTrue(cancelled['body']['undo_until'])

        undone = self.request('/api/action', {'action': 'undo', 'event_id': cancelled['body']['event_id'], 'request_key': 'desfazer-pelo-chat'})
        self.assertEqual(undone['status'], 200)
        self.assertEqual(undone['body']['state']['ledger'][0]['status'], 'received')
        self.assertEqual(undone['body']['state']['received_cents'], 18000)
        self.assertEqual(len(self.store.export()['tables']['ledger']), 1)

    def test_scheduled_job_with_payment_date_and_income_type_question(self):
        self.say('fiz um freela de 250 na Padaria Fictícia dia 20/12, pagam dia 05/01')
        card = self.last_card()
        self.assertEqual({k: card[k] for k in ('kind', 'source', 'amounts', 'date', 'work_date', 'income_category')},
                         {'kind': 'pending', 'source': 'Padaria Fictícia', 'amounts': ['250.00'], 'date': '2027-01-05', 'work_date': '2026-12-20',
                          'income_category': 'freelance'})
        self.say('agendar 300 da Empresa Fictícia para 10/01')
        self.assertIsNone(self.last_card())
        self.assertIn('Salário, Projeto ou Freelance', self.state()['messages'][-1]['text'])
        self.say('projeto')
        card = self.last_card()
        self.assertEqual((card['kind'], card['source'], card['date'], card['income_category']), ('scheduled', 'Empresa Fictícia', '2027-01-10', 'project'))
        self.assertEqual(self.request('/api/apply', {'id': card['id'], 'revision': 0})['status'], 200)
        rows = self.state()['ledger']
        self.assertEqual([(r['source'], r['status'], r['due_on'], r['income_category']) for r in rows], [('Empresa Fictícia', 'scheduled', '2027-01-10', 'project')])
        # A empresa agora tem histórico: o tipo de renda não é perguntado de novo.
        self.say('agendar 400 da Empresa Fictícia para 20/01')
        self.assertEqual(self.last_card()['income_category'], 'project')

    def test_repeated_request_key_changes_nothing(self):
        self.say('recebi 180 ontem', key='mesma-chave')
        draft, messages = self.store.chat_draft(), len(self.state()['messages'])
        repeated = self.say('bar exemplo', key='mesma-chave')
        self.assertEqual((repeated['status'], repeated['body']), (200, {'ok': True, 'repeated': True}))
        self.assertEqual(self.store.chat_draft(), draft)
        self.assertEqual(len(self.state()['messages']), messages)
        self.assertEqual(self.state()['pending_proposals'], [])

    def test_refused_proposal_writes_no_message_and_keeps_the_previous_draft(self):
        self.say('recebi 180 ontem')
        draft, before = self.store.chat_draft(), self.store.export()['tables']
        with patch('server.ask_model', return_value=('Resposta fictícia', {'kind': 'tipo-invalido'}, 'rules', {'v': 1, 'intent': 'outro'})):
            refused = self.say('qualquer coisa')
        self.assertEqual(refused['status'], 400)
        self.assertEqual(self.store.export()['tables'], before)
        self.assertEqual(self.store.chat_draft(), draft)

    def test_giving_up_and_queries_never_write_financial_data(self):
        before = {name: self.store.export()['tables'][name] for name in FINANCIAL_TABLES}
        for text in ('recebi 180 ontem', 'quanto falta?', 'deixa pra lá', 'o que tenho a receber?', 'últimos lançamentos', 'como to indo?',
                     'cancela o último lançamento', 'se eu receber 500 bato a meta?', 'recebi 180 do bar exemplo amanhã', 'cancela'):
            with self.subTest(text=text):
                self.assertEqual(self.say(text)['status'], 200)
        self.assertEqual({name: self.store.export()['tables'][name] for name in FINANCIAL_TABLES}, before)
        self.assertEqual(self.state()['pending_proposals'], [])
        self.assertIsNone(self.store.chat_draft())
        texts = [m['text'] for m in self.state()['messages'] if m['role'] == 'assistant']
        self.assertIn('Não encontrei lançamentos para cancelar.', texts)
        self.assertTrue(all(len(text) <= 400 for text in texts))

    def test_visitor_cannot_use_the_chat(self):
        denied = self.request('/api/chat', {'text': 'recebi 180 do bar exemplo ontem', 'photo_ids': [], 'request_key': 'visitante'}, cookie='')
        self.assertEqual(denied['status'], 401)
        self.assertEqual(self.state()['messages'], [])
        self.assertIsNone(self.store.chat_draft())

    def test_invalid_body_is_still_refused(self):
        for payload in ({'text': '', 'photo_ids': [], 'request_key': 'vazio'}, {'text': 'oi', 'photo_ids': []}, {'text': 'oi', 'photo_ids': 'x', 'request_key': 'k'}):
            with self.subTest(payload=payload):
                self.assertEqual(self.request('/api/chat', payload)['status'], 400)
        self.assertEqual(self.state()['messages'], [])


class ReviewRouteTest(RouteCase):
    """Achados da revisão, do texto ao banco: o que a pessoa lê no chat é o que fica gravado."""

    def test_receipt_with_a_day_still_to_come_is_refused_instead_of_going_to_last_year(self):
        self.say('recebi 180 do bar exemplo dia 30/12')
        self.assertIsNone(self.last_card())
        self.assertIn('Recebimento não pode ter data futura (30/12)', self.last_reply())
        self.say('ontem')
        card = self.last_card()
        self.assertEqual((card['kind'], card['date']), ('payment', '2026-12-22'))
        state = self.confirm(card)['body']['state']
        self.assertEqual((state['received_cents'], state['monthly_received_cents']), (18000, 18000))

    def test_overdue_payment_date_stays_in_this_year_and_shows_up_as_waiting(self):
        self.say('trabalhei no bar exemplo dia 10/12 por 250, pagam dia 15/12')
        card = self.last_card()
        self.assertEqual((card['kind'], card['date'], card['work_date']), ('pending', '2026-12-15', '2026-12-10'))
        self.assertIn('já passou', self.last_reply())
        state = self.confirm(card)['body']['state']
        self.assertEqual((state['pending_cents'], state['monthly_pending_cents']), (25000, 25000))
        self.assertEqual([(r['source'], r['due_on']) for r in state['due']], [('Bar Exemplo', '2026-12-15')])

    def test_scheduling_in_the_middle_of_a_receipt_draft_does_not_become_a_receipt(self):
        for text in ('recebi 180 ontem', 'agendar 300 para 10/01', 'Empresa Fictícia', 'projeto'):
            self.assertEqual(self.say(text)['status'], 200)
        card = self.last_card()
        self.assertEqual((card['kind'], card['source'], card['amounts'], card['date'], card['income_category']),
                         ('scheduled', 'Empresa Fictícia', ['300.00'], '2027-01-10', 'project'))
        self.assertIn('Confira o ano: pagamento em 10/01/2027.', self.last_reply())
        state = self.confirm(card)['body']['state']
        self.assertEqual([(r['status'], r['received_on'], r['due_on']) for r in state['ledger']], [('scheduled', None, '2027-01-10')])
        self.assertEqual(state['received_cents'], 0)

    def test_job_confirmed_on_the_agenda_is_not_launched_a_second_time(self):
        self.store.command({'entity': 'agenda', 'action': 'create', 'request_key': 'trabalho-ficticio', 'state': 'confirmed', 'workplace_id': self.place(),
                            'date': '2026-12-20', 'amount': '200', 'payment_date': '2026-12-30'})
        before = self.state()
        self.assertEqual((before['pending_cents'], len(before['ledger'])), (20000, 1))
        self.say('trabalhei no Bar Exemplo dia 20/12 por 200, pagam dia 30/12')
        self.assertIsNone(self.last_card())
        self.assertIn('Esse trabalho já está agendado: Bar Exemplo · R$ 200,00 · trabalho em 20/12 · pagamento em 30/12. Não criei outro', self.last_reply())
        after = self.state()
        self.assertEqual((after['pending_cents'], len(after['ledger']), after['pending_proposals']), (20000, 1, []))
        self.assertEqual((after['schedule'][0]['state'], after['schedule'][0]['entry_id']), ('confirmed', before['schedule'][0]['entry_id']))

    def test_job_scheduled_by_chat_is_not_duplicated_when_it_is_reported_as_done(self):
        self.say('agendar freela de 300 no bar exemplo dia 26/12, pagam dia 30/12')
        self.assertEqual(self.confirm()['status'], 200)
        with patch('domain.today', return_value='2026-12-27'):
            self.say('fiz o freela de 300 no bar exemplo ontem, pagam dia 30/12')
            self.assertIsNone(self.last_card())
            self.assertIn('Esse trabalho já está agendado', self.last_reply())
            state = self.state()
        self.assertEqual((len(state['ledger']), state['pending_cents']), (1, 30000))

    def test_cancel_and_relaunch_asks_the_income_type_again(self):
        self.say('recebi 2500 da Empresa Fictícia hoje')
        self.say('salário')
        self.assertEqual(self.confirm()['status'], 200)
        self.say('cancela o último lançamento')
        self.assertEqual(self.confirm()['body']['state']['received_cents'], 0)
        self.say('recebi 2600 da Empresa Fictícia hoje')
        self.assertIsNone(self.last_card())  # sem lançamento ativo, o tipo não é presumido como freelance
        self.assertEqual(self.last_reply(), 'Não tenho lançamento ativo de “Empresa Fictícia” para saber o tipo de renda. O último, cancelado, era salário. '
                                            'Esse valor é Salário, Projeto ou Freelance?')
        self.say('salário')
        card = self.last_card()
        self.assertEqual((card['amounts'], card['income_category']), (['2600.00'], 'salary'))
        state = self.confirm(card)['body']['state']
        self.assertEqual((state['received_cents'], state['monthly_received_cents']), (260000, 0))  # salário não entra na meta do mês

    def test_cancel_latest_points_to_the_last_action_not_to_the_last_created_entry(self):
        old = self.store.apply(self.store.proposal({'kind': 'pending', 'source': 'Bar Exemplo', 'amounts': ['250'], 'date': '2027-01-05',
                                                    'work_date': '2026-12-20', 'label': 'Registro fictício', 'income_category': 'freelance'}))
        self.store.apply(self.store.proposal({'kind': 'scheduled', 'source': 'Empresa Fictícia', 'amounts': ['300'], 'date': '2027-01-10',
                                              'label': 'Registro fictício', 'income_category': 'project'}))
        self.assertTrue(old)
        self.say('recebi 250 do bar exemplo hoje')
        self.assertEqual(self.last_card()['kind'], 'receive')
        self.assertEqual(self.confirm()['status'], 200)
        rows = {r['source']: r for r in self.state()['ledger']}
        self.say('cancela o último lançamento')
        self.assertIsNone(self.last_card())  # a última ação (o recebimento) e o último criado são lançamentos diferentes: o chat pergunta
        reply = self.last_reply()
        self.assertIn('Sua última ação foi em um lançamento antigo, e o último criado é outro:', reply)
        self.assertLess(reply.index('1) 23/12 · Bar Exemplo · R$ 250,00 · recebido'), reply.index('2) 10/01 · Empresa Fictícia · R$ 300,00 · agendado'))
        self.say('1')
        card = self.last_card()
        self.assertEqual((card['kind'], card['entry_id'], card['entry_revision']), ('cancel_entry', rows['Bar Exemplo']['id'], 1))
        state = self.confirm(card)['body']['state']
        self.assertEqual({r['source']: r['status'] for r in state['ledger']}, {'Bar Exemplo': 'cancelled', 'Empresa Fictícia': 'scheduled'})

    def test_receipt_with_another_value_settles_the_scheduled_job_instead_of_adding_a_second_entry(self):
        self.store.command({'entity': 'agenda', 'action': 'create', 'request_key': 'trabalho-ficticio', 'state': 'confirmed', 'workplace_id': self.place(),
                            'date': '2026-12-20', 'amount': '200', 'payment_date': '2026-12-30'})
        self.say('recebi 180 do bar exemplo hoje pelo freela do dia 20/12')
        card = self.last_card()
        self.assertEqual((card['kind'], card['amounts'], card['date']), ('receive', ['180.00'], TODAY))
        state = self.confirm(card)['body']['state']
        self.assertEqual([(r['amount_cents'], r['status'], r['received_on']) for r in state['ledger']], [(18000, 'received', TODAY)])
        self.assertEqual((state['received_cents'], state['pending_cents'], state['schedule'][0]['state']), (18000, 0, 'worked'))

    def test_same_message_sent_twice_keeps_a_single_card(self):
        self.say('recebi 180 do bar exemplo ontem')
        first = self.last_card()
        self.say('recebi 180 do bar exemplo ontem')
        self.assertIsNone(self.last_card())
        self.assertIn('Já existe um cartão aberto para esse recebimento', self.last_reply())
        self.assertEqual([p['id'] for p in self.state()['pending_proposals']], [first['id']])
        state = self.confirm(first)['body']['state']
        self.assertEqual((len(state['ledger']), state['received_cents']), (1, 18000))
        # Depois de confirmado, repetir a frase monta outro cartão, com o aviso de que já existe um recebimento igual.
        self.say('recebi 180 do bar exemplo ontem')
        self.assertEqual(self.last_card()['kind'], 'payment')
        self.assertIn('Atenção: já existe um recebimento igual em 22/12', self.last_reply())

    def test_cancel_through_chat_and_relaunch_keeps_agenda_and_ledger_together(self):
        self.store.command({'entity': 'agenda', 'action': 'create', 'request_key': 'trabalho-ficticio', 'state': 'confirmed', 'workplace_id': self.place(),
                            'date': '2026-12-20'})
        self.say('trabalhei no Bar Exemplo dia 20/12 por 520, pagam dia 05/01')
        wrong = self.confirm()['body']['state']['ledger'][0]
        self.say('cancela o último lançamento')
        self.assertEqual(self.confirm()['status'], 200)
        self.say('trabalhei no Bar Exemplo dia 20/12 por 250, pagam dia 05/01')
        card = self.last_card()
        self.assertEqual((card['kind'], card['amounts']), ('pending', ['250.00']))
        state = self.confirm(card)['body']['state']
        right = next(r for r in state['ledger'] if r['status'] == 'pending')
        self.assertEqual((state['schedule'][0]['state'], state['schedule'][0]['entry_id']), ('worked', right['id']))
        self.assertEqual(next(r for r in state['ledger'] if r['id'] == wrong['id'])['status'], 'cancelled')
        self.assertEqual(state['pending_cents'], 0)  # previsto para 05/01/2027, depois do prazo da meta; nada em dobro

    def test_stale_cancel_card_is_replaced_by_a_fresh_one(self):
        self.say('fiz um freela de 250 no bar exemplo dia 20/12, pagam dia 30/12')
        row = self.confirm()['body']['state']['ledger'][0]
        self.say('cancela o último lançamento')
        stale = self.last_card()
        self.store.command({'entity': 'ledger', 'action': 'reschedule', 'id': row['id'], 'revision': 0, 'date': '2026-12-31', 'request_key': 'remarcar'})
        self.say('cancela o último lançamento')
        fresh = self.last_card()
        self.assertEqual((fresh['kind'], fresh['entry_id'], fresh['entry_revision']), ('cancel_entry', row['id'], 1))
        self.assertNotEqual(fresh['id'], stale['id'])
        self.assertIn('O cartão antigo desse lançamento ficou desatualizado: descarte-o.', self.last_reply())
        self.assertEqual(self.confirm(stale)['status'], 400)
        self.assertEqual(self.confirm(fresh)['body']['state']['ledger'][0]['status'], 'cancelled')

    def test_income_type_can_be_fixed_on_the_card_before_confirming(self):
        self.say('recebi 300 do bar exemplo ontem')
        card = self.last_card()
        self.assertEqual(card['income_category'], 'freelance')
        edited = self.request('/api/proposal-edit', {'id': card['id'], 'revision': 0, 'changes': {'income_category': 'project'}})
        self.assertEqual(edited['status'], 200)
        state = self.request('/api/apply', {'id': card['id'], 'revision': 1})['body']['state']
        self.assertEqual((state['ledger'][0]['income_category'], state['monthly_received_cents'], state['received_cents']), ('project', 0, 30000))

    def test_ticket_totals_without_a_shift_get_the_right_instruction(self):
        self.say('152,00\n98,50\n210')
        self.assertIsNone(self.last_card())
        self.assertIn('Registre a chegada primeiro', self.last_reply())


class RulesAgainstRealSnapshotTest(StoreCase):
    """O interpretador lê o retrato real do banco: empresas vêm do cadastro e dos lançamentos."""

    def test_history_gives_the_income_type_and_queries_read_the_ledger(self):
        self.add('payment', 'Empresa Fictícia', '2500', '2026-12-05', 'salary')
        self.add('pending', 'Bar Exemplo', '250', '2027-01-05', work='2026-12-20')
        state = self.store.snapshot()
        before = copy.deepcopy(state)
        salary = chat_rules.interpret('recebi 2.600,00 da empresa fictícia hoje', state)
        self.assertEqual((salary['proposal']['income_category'], salary['proposal']['amounts']), ('salary', ['2600.00']))
        matched = chat_rules.interpret('recebi 250 do bar exemplo hoje', state)
        self.assertEqual(matched['proposal'], {'kind': 'receive', 'entry_id': state['ledger'][0]['id'], 'date': TODAY})
        self.assertIn('A receber: R$ 250,00 em 1 lançamento.', chat_rules.interpret('o que tenho a receber?', state)['reply'])
        self.assertIn('Você recebeu R$ 2.500,00 em dezembro (1 lançamento).', chat_rules.interpret('quanto recebi esse mês?', state)['reply'])
        self.assertIn('Meta de dezembro (só freelances): R$ 3.000,00.', chat_rules.interpret('quanto falta?', state)['reply'])
        self.assertEqual(state, before)
        self.store.apply(self.store.proposal(matched['proposal']))
        self.assertEqual(self.store.snapshot()['ledger'][0]['status'], 'received')


if __name__ == '__main__':
    unittest.main()
