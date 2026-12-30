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
from datetime import datetime, timedelta, timezone
from http.cookies import SimpleCookie
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import chat_rules
import domain
import server
from cloud_app import CloudAgent, CloudApplication, SESSION_COOKIE
from domain import Store
from same_job_answer import answer
from acesso_ficticio import criar_acesso, corpo

CONFIG = json.loads((Path(__file__).parents[1] / 'config.example.json').read_text())
CONFIG.update(owner='Pessoa fictícia', seed=[], schedule=[], monthly_goals={'2026-12': 300000})
TODAY = '2026-12-23'
FINANCIAL_TABLES = ('ledger', 'entry_versions', 'action_events', 'agenda', 'job_dates', 'payment_checks')



def sem_estado(body):
    """Rei 2: as rotas do chat e da abertura do dia passam a devolver também o estado (``state``); aqui confere-se o resto."""
    if isinstance(body.get('state'), dict):
        assert 'rei' in body['state'] and 'version' in body['state']
    return {k: v for k, v in body.items() if k != 'state'}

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

    def add(self, kind, source, amount, day, category='freelance', work=None, same_job=None):
        payload = {'kind': kind, 'source': source, 'amounts': [amount], 'date': day, 'label': 'Registro fictício', 'income_category': category}
        if work:
            payload['work_date'] = work
        answer(self.store, self.store.proposal(payload), same_job=same_job)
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
        # Mesma chave da central: um evento por agenda ligada ao lançamento ('ledger-agenda:<chave>:<id da agenda>').
        self.assertIsNotNone(self.event_of('ledger-agenda:' + ident + ':' + job['id']))
        self.assertIsNone(self.event_of('ledger-agenda:' + ident))
        self.store.command({'action': 'undo', 'event_id': self.event_of(ident)['id'], 'request_key': 'desfazer-agenda'})
        self.assertEqual(self.store.snapshot()['schedule'][0]['state'], 'confirmed')
        self.assertEqual(self.entry(row['id'])['status'], 'scheduled')

    def test_chat_cancellation_matches_the_central_one_for_every_linked_job_and_for_the_undo(self):
        """Base antiga com duas agendas no mesmo lançamento: o cartão do chat deixa tudo como o cancelamento da central deixa."""
        def scenario(cancel):
            folder = tempfile.TemporaryDirectory()
            self.addCleanup(folder.cleanup)
            store = Store(folder.name, copy.deepcopy(CONFIG))
            store.command({'entity': 'agenda', 'action': 'create', 'request_key': 'trabalho-ficticio', 'state': 'confirmed',
                           'workplace_id': 'aplus', 'date': '2026-12-26', 'amount': '200', 'payment_date': '2026-12-31'})
            job = store.snapshot()['schedule'][0]
            with store.connection() as db:
                payload = db.execute('SELECT payload FROM agenda WHERE id=?', (job['id'],)).fetchone()[0]
                db.execute("INSERT INTO agenda VALUES('agenda-duplicada',?,0)", (payload,))
            row = next(r for r in store.snapshot()['ledger'] if r['id'] == job['entry_id'])
            key = cancel(store, row)
            with store.connection() as db:
                event = db.execute('SELECT * FROM action_events WHERE request_key=?', (key,)).fetchone()
                synced = sorted(r['request_key'] for r in db.execute("SELECT request_key FROM action_events WHERE request_key LIKE 'ledger-agenda:%'"))
            self.assertEqual(synced, sorted('ledger-agenda:' + key + ':' + ident for ident in (job['id'], 'agenda-duplicada')))

            def picture():
                state = store.snapshot()
                entry = next(r for r in state['ledger'] if r['id'] == row['id'])
                return (sorted((j['id'] == 'agenda-duplicada', j['state'], j['revision']) for j in state['schedule']),
                        entry['status'], entry['revision'], state['pending_cents'])
            cancelled = picture()
            store.command({'action': 'undo', 'event_id': event['id'], 'request_key': 'desfazer'})
            with store.connection() as db:
                left = db.execute("SELECT COUNT(*) FROM action_events WHERE request_key LIKE 'ledger-agenda:%' AND undone=0").fetchone()[0]
            return cancelled, picture(), synced, left

        def by_chat(store, row):
            ident = store.proposal({'kind': 'cancel_entry', 'entry_id': row['id'], 'entry_revision': row['revision'], 'source': row['source'],
                                    'amount_cents': row['amount_cents'], 'entry_date': row['due_on']})
            store.apply(ident)
            return ident

        def by_central(store, row):
            store.command({'entity': 'ledger', 'action': 'cancel', 'id': row['id'], 'revision': row['revision'], 'request_key': 'cancelar-na-central'})
            return 'cancelar-na-central'

        chat, central = scenario(by_chat), scenario(by_central)
        self.assertEqual(chat[0], ([(False, 'cancelled', 1), (True, 'cancelled', 1)], 'cancelled', 1, 0))
        self.assertEqual(chat[1], ([(False, 'confirmed', 2), (True, 'confirmed', 2)], 'scheduled', 2, 20000))
        self.assertEqual((chat[0], chat[1], chat[3]), (central[0], central[1], central[3]))
        self.assertEqual(len(chat[2]), 2)
        self.assertEqual(chat[3], 0)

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

    def test_draft_left_idle_for_more_than_thirty_minutes_is_no_longer_returned(self):
        start = datetime(2026, 12, 23, 9, 0, tzinfo=domain.TZ)
        draft = {'v': 1, 'intent': 'guided', 'step': 'amount'}
        with patch('domain.now', return_value=start):
            self.store.set_chat_draft(draft)
        for minutes, expected in ((0, draft), (29, draft), (31, None), (600, None)):
            with self.subTest(minutes=minutes), patch('domain.now', return_value=start + timedelta(minutes=minutes)):
                self.assertEqual(self.store.chat_draft(), expected)
        with patch('domain.now', return_value=start + timedelta(minutes=29)):
            self.assertIs(self.store.drop_stale_chat_draft(), False)  # ainda vale: nada é apagado
        with patch('domain.now', return_value=start + timedelta(minutes=31)):
            self.assertIs(self.store.drop_stale_chat_draft(), True)
            self.assertIs(self.store.drop_stale_chat_draft(), False)  # o aviso sai uma única vez
            self.assertIsNone(self.store.chat_draft())
            self.store.set_chat_draft(draft)  # gravar de novo renova o prazo
            self.assertEqual(self.store.chat_draft(), draft)
        # Rascunho gravado antes de existir o horário (ou com o horário estragado) continua valendo.
        with self.store.connection() as db:
            db.execute("DELETE FROM meta WHERE key='chat_draft_at'")
        self.assertEqual(self.store.chat_draft(), draft)
        with self.store.connection() as db:
            db.execute("INSERT INTO meta VALUES('chat_draft_at','ontem')")
        self.assertEqual((self.store.chat_draft(), self.store.drop_stale_chat_draft()), (draft, False))
        self.store.set_chat_draft(None)
        with self.store.connection() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM meta WHERE key LIKE 'chat_draft%'").fetchone()[0], 0)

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
            reply, proposal, mode, draft = self.ask('qual a previsão do tempo amanhã?', agent)  # "melhor mês" virou consulta na Rei 3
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
        criar_acesso(folder, senha=self.password)
        self.app = CloudApplication(folder, 'https://example.test')
        self.store = self.app.server.store
        login = self.request('/entrar', corpo(self.password), cookie='')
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

    def answered(self, card, same_job, entry=None):
        """Confirma o cartão; o painel pergunta "É o mesmo trabalho?" (issue #58) e a resposta volta com a prova da pergunta."""
        asked = self.confirm(card)
        self.assertEqual(asked['status'], 400, asked['body'])
        question = asked['body']['question']
        chosen = (entry or question['entry_id']) if same_job else None
        done = self.request('/api/apply', {'id': card['id'], 'revision': card.get('revision', 0), 'same_job': same_job, 'same_job_entry': chosen,
                                           'same_job_token': question['token']})
        return done, asked['body']

    def place(self):
        return next(p['id'] for p in self.state()['workplaces'] if p['name'] == 'Bar Exemplo')


class AgendaLinkTest(StoreCase):
    """Vínculo entre lançamento e agenda: nunca troca um lançamento ativo e religa depois de um cancelamento."""

    def job(self, **extra):
        place = next(p['id'] for p in self.store.snapshot()['workplaces'] if p['name'] == 'Bar Exemplo')
        self.store.command({'entity': 'agenda', 'action': 'create', 'request_key': 'trabalho-ficticio', 'state': 'confirmed', 'workplace_id': place,
                            'date': '2026-12-20', **extra})
        return self.store.snapshot()['schedule'][0]

    def test_proposal_for_a_job_already_scheduled_on_the_agenda_asks_and_nothing_changes(self):
        job = self.job(amount='200', payment_date='2026-12-30')
        before = self.tables()
        for kind, day in (('pending', '2026-12-30'), ('payment', '2026-12-22')):
            with self.subTest(kind=kind):
                ident = self.store.proposal({'kind': kind, 'source': 'Bar Exemplo', 'amounts': ['200'], 'date': day, 'work_date': '2026-12-20',
                                             'label': 'Registro fictício', 'income_category': 'freelance'})
                # Issue #58: o agendado da agenda é do mesmo cliente e dia: a pergunta volta e nada é gravado sem a resposta.
                with self.assertRaisesRegex(ValueError, r'^Já existe R\$ 200,00 da Bar Exemplo para 20/12\. É o mesmo trabalho\?$'):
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
        self.add('pending', 'Bar Exemplo', '99', '2027-01-05', work='2026-12-20', same_job=False)  # "Não": outro trabalho do dia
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
        # Rei 2: a pergunta da empresa vem com as empresas já usadas como botões; a resposta traz o estado (S2).
        self.assertEqual((first['status'], first['body']['ok'], first['body']['mode']), (200, True, 'rules'))
        self.assertEqual(set(sem_estado(first['body'])), {'ok', 'mode', 'options'})
        self.assertIn({'label': 'Bar Exemplo', 'value': 'Bar Exemplo'}, first['body']['options'])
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
        for answer in ('valor fixo', 'varia', 'pular'):  # Rei 3 (D2): empresa nova passa pela forma, pelo valor e pelo prazo
            self.assertIsNone(self.last_card())
            self.say(answer)
        card = self.last_card()
        self.assertEqual({k: card[k] for k in ('kind', 'source', 'amounts', 'date', 'work_date', 'income_category')},
                         {'kind': 'pending', 'source': 'Padaria Fictícia', 'amounts': ['250.00'], 'date': '2027-01-05', 'work_date': '2026-12-20',
                          'income_category': 'freelance'})
        self.say('agendar 300 da Empresa Fictícia para 10/01')
        self.assertIsNone(self.last_card())
        self.assertIn('Salário, Projeto ou Freelance', self.state()['messages'][-1]['text'])
        for answer in ('projeto', 'valor fixo', 'varia', 'pular'):  # Rei 3 (D2): cliente novo passa pela forma, pelo valor e pelo prazo
            self.say(answer)
        card = self.last_card()
        self.assertEqual((card['kind'], card['source'], card['date'], card['income_category']), ('scheduled', 'Empresa Fictícia', '2027-01-10', 'project'))
        self.assertEqual(card['new_workplace'], {'mode': 'fixed', 'amount': '0.00'})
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
        self.assertEqual((repeated['status'], sem_estado(repeated['body'])), (200, {'ok': True, 'repeated': True}))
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

    def failing(self, method, when=lambda *args, **kwargs: True):
        """Faz um método do Store falhar uma vez no meio da resposta do chat (disco cheio, banco travado)."""
        real = getattr(Store, method)
        calls = []

        def broken(store, *args, **kwargs):
            if not calls and when(*args, **kwargs):
                calls.append(method)
                raise OSError('falha simulada no meio da resposta')
            return real(store, *args, **kwargs)
        return patch.object(Store, method, broken), calls

    def assert_card_in_the_conversation(self):
        state = self.state()
        self.assertEqual(len(state['pending_proposals']), 1)
        card = state['messages'][-1]['proposal']
        self.assertEqual((card['id'], card['source'], card['amounts']), (state['pending_proposals'][0]['id'], 'Bar Exemplo', ['180.00']))
        self.assertNotIn('já está na conversa', state['messages'][-1]['text'])
        self.assertEqual([m['text'] for m in state['messages'] if m['role'] == 'user'].count(state['messages'][-2]['text']), 1)
        return card

    def test_failure_in_the_middle_of_the_reply_saves_nothing_and_the_retry_brings_the_card(self):
        """#59: o cartão era gravado e a resposta não; a repetição dizia que ele "já está na conversa", e não estava."""
        user, assistant, always = (lambda role, *a, **k: role == 'user'), (lambda role, *a, **k: role == 'assistant'), (lambda *a, **k: True)
        whole = ([], 'recebi 180 do bar exemplo ontem')
        # O rascunho só é gravado quando muda: a mensagem que completa o registro guiado apaga o rascunho anterior.
        guided = (['recebi 180 ontem'], 'bar exemplo')
        for method, when, (before_texts, text) in (('message', user, whole), ('message', assistant, whole), ('set_chat_options', always, whole),
                                                   ('message', assistant, guided), ('set_chat_draft', always, guided)):
            with self.subTest(method=method, text=text):
                self.fresh_base()
                for earlier in before_texts:
                    self.assertEqual(self.say(earlier)['status'], 200)
                before, draft = self.store.export()['tables'], self.store.chat_draft()
                broken, calls = self.failing(method, when)
                with broken:
                    failed = self.say(text, key='resposta-interrompida')
                self.assertEqual(calls, [method])
                self.assertEqual(failed['status'], 500)
                self.assertEqual(self.store.export()['tables'], before, 'nada da resposta interrompida pode ficar gravado')
                self.assertEqual(self.store.chat_draft(), draft)
                self.assertEqual(self.state()['pending_proposals'], [])
                retried = self.say(text, key='resposta-interrompida')
                self.assertEqual((retried['status'], sem_estado(retried['body'])), (200, {'ok': True, 'mode': 'rules'}))
                card = self.assert_card_in_the_conversation()
                self.assertIsNone(self.store.chat_draft())
                self.assertEqual(self.confirm(card)['status'], 200)
                self.assertEqual([(r['amount_cents'], r['status']) for r in self.state()['ledger']], [(18000, 'received')])

    def test_message_answered_elsewhere_while_this_reply_ran_writes_nothing_more(self):
        """#59: a reserva da mensagem venceu (resposta lenta) e outro processo respondeu a mesma mensagem enquanto esta era
        preparada. Antes, as duas respostas gravavam um cartão cada: dois cartões para o mesmo recebimento."""
        real = server.ask_model

        def answered_elsewhere(*args, **kwargs):
            answer = real(*args, **kwargs)
            # O outro processo termina primeiro: grava a mensagem da pessoa (e a resposta dele, com o cartão dele).
            other = self.store.proposal({'kind': 'payment', 'source': 'Bar Exemplo', 'label': 'Recebimento', 'date': '2026-12-22',
                                         'amounts': ['180'], 'income_category': 'freelance'})
            self.store.message('user', 'recebi 180 do bar exemplo ontem', request_key='mesma-mensagem')
            self.store.message('assistant', 'Confira os dados do lançamento.', proposal_id=other)
            return answer
        with patch('server.ask_model', side_effect=answered_elsewhere):
            late = self.say('recebi 180 do bar exemplo ontem', key='mesma-mensagem')
        self.assertEqual((late['status'], sem_estado(late['body'])), (200, {'ok': True, 'repeated': True}))
        state = self.state()
        self.assertEqual(len(state['pending_proposals']), 1, 'um único cartão para a mesma mensagem')
        self.assertEqual([m['role'] for m in state['messages']], ['user', 'assistant'])
        self.assertEqual(state['messages'][-1]['proposal']['id'], state['pending_proposals'][0]['id'])

    def fresh_base(self):
        """Cada caso começa de uma base nova, com o mesmo cliente fictício."""
        self.tmp.cleanup()
        self.setUp()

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
        for text in ('recebi 180 ontem', 'agendar 300 para 10/01', 'Empresa Fictícia', 'projeto', 'valor fixo', 'varia', 'pular'):  # Rei 3 (D2)
            self.assertEqual(self.say(text)['status'], 200)
        card = self.last_card()
        self.assertEqual((card['kind'], card['source'], card['amounts'], card['date'], card['income_category']),
                         ('scheduled', 'Empresa Fictícia', ['300.00'], '2027-01-10', 'project'))
        self.assertIn('Confira o ano: pagamento em 10/01/2027.', self.last_reply())
        state = self.confirm(card)['body']['state']
        self.assertEqual([(r['status'], r['received_on'], r['due_on']) for r in state['ledger']], [('scheduled', None, '2027-01-10')])
        self.assertEqual(state['received_cents'], 0)

    def test_job_confirmed_on_the_agenda_asks_before_a_second_launch(self):
        # Issue #58 (decisão de 25/12): o chat não decide sozinho. O cartão avisa o que já existe e a confirmação pergunta.
        self.store.command({'entity': 'agenda', 'action': 'create', 'request_key': 'trabalho-ficticio', 'state': 'confirmed', 'workplace_id': self.place(),
                            'date': '2026-12-20', 'amount': '200', 'payment_date': '2026-12-30'})
        before = self.state()
        self.assertEqual((before['pending_cents'], len(before['ledger'])), (20000, 1))
        self.say('trabalhei no Bar Exemplo dia 20/12 por 200, pagam dia 30/12')
        card = self.last_card()
        self.assertIn('Já existe R$ 200,00 de Bar Exemplo (programado) no trabalho de 20/12.', self.last_reply())
        # Sem resposta: nada muda. "Sim": o programado passa a a receber (trabalho feito), com o mesmo valor e a mesma previsão.
        done, asked = self.answered(card, True)
        self.assertEqual(asked['question']['candidates'][0]['effect'], 'Sim: o programado passa a a receber, com o mesmo valor e a mesma data prevista. Nada novo é lançado.')
        self.assertEqual(done['status'], 200, done['body'])
        self.assertEqual(done['body']['message'], 'É o mesmo trabalho: R$ 200,00 da Bar Exemplo passou de programado para a receber, previsto para 30/12. '
                                                  'Valor e data prevista ficaram iguais; nada novo foi lançado.')
        after = done['body']['state']
        self.assertEqual([(r['status'], r['amount_cents'], r['due_on']) for r in after['ledger']], [('pending', 20000, '2026-12-30')])
        self.assertEqual((after['pending_cents'], after['received_cents']), (20000, 0))  # um trabalho de R$ 200, contado uma vez
        self.assertEqual((after['schedule'][0]['state'], after['schedule'][0]['entry_id']), ('worked', before['schedule'][0]['entry_id']))
        self.assertIn('event_id', done['body'])  # Desfazer

    def test_job_confirmed_on_the_agenda_and_another_job_of_the_day(self):
        # "Não": é outro trabalho do mesmo dia. R$ 200 programados + R$ 250 a receber = R$ 450 nas metas.
        self.store.command({'entity': 'agenda', 'action': 'create', 'request_key': 'trabalho-ficticio', 'state': 'confirmed', 'workplace_id': self.place(),
                            'date': '2026-12-20', 'amount': '200', 'payment_date': '2026-12-30'})
        self.say('trabalhei no Bar Exemplo dia 20/12 por 250, pagam dia 30/12')
        done, _ = self.answered(self.last_card(), False)
        state = done['body']['state']
        self.assertEqual(sorted((r['status'], r['amount_cents']) for r in state['ledger']), [('pending', 25000), ('scheduled', 20000)])
        self.assertEqual(state['pending_cents'], 45000)

    def test_job_scheduled_by_chat_is_not_duplicated_when_it_is_reported_as_done(self):
        self.say('agendar freela de 300 no bar exemplo dia 26/12, pagam dia 30/12')
        self.assertEqual(self.confirm()['status'], 200)
        with patch('domain.today', return_value='2026-12-27'):
            self.say('fiz o freela de 300 no bar exemplo ontem, pagam dia 30/12')
            self.assertIn('Já existe R$ 300,00 de Bar Exemplo (programado) no trabalho de 26/12.', self.last_reply())
            done, _ = self.answered(self.last_card(), True)  # "Sim": o programado passa a a receber; nada novo
            state = self.state()
        self.assertEqual([(r['status'], r['amount_cents'], r['due_on']) for r in state['ledger']], [('pending', 30000, '2026-12-30')])
        self.assertEqual(state['pending_cents'], 30000)

    def test_cancel_and_relaunch_asks_the_income_type_again(self):
        self.say('recebi 2500 da Empresa Fictícia hoje')
        self.say('salário')
        self.assertEqual(self.confirm()['status'], 200)
        self.say('cancela o último lançamento')
        self.assertEqual(self.confirm()['body']['state']['received_cents'], 0)
        self.say('recebi 2600 da Empresa Fictícia hoje')
        self.assertIsNone(self.last_card())  # sem lançamento ativo, o tipo não é presumido como freelance
        self.assertEqual(self.last_reply(), 'Sem lançamento ativo de “Empresa Fictícia” para saber o tipo de renda. O último, cancelado, era salário. '
                                            'É Salário, Projeto ou Freelance?')
        self.say('salário')
        card = self.last_card()
        self.assertEqual((card['amounts'], card['income_category']), (['2600.00'], 'salary'))
        state = self.confirm(card)['body']['state']
        self.assertEqual((state['received_cents'], state['monthly_received_cents']), (260000, 0))  # salário não entra na meta do mês

    def test_cancel_latest_lists_by_order_of_creation_and_the_person_picks(self):
        self.store.apply(self.store.proposal({'kind': 'pending', 'source': 'Bar Exemplo', 'amounts': ['250'], 'date': '2027-01-05',
                                              'work_date': '2026-12-20', 'label': 'Registro fictício', 'income_category': 'freelance'}))
        self.store.apply(self.store.proposal({'kind': 'scheduled', 'source': 'Empresa Fictícia', 'amounts': ['300'], 'date': '2027-01-10',
                                              'label': 'Registro fictício', 'income_category': 'project'}))
        self.say('recebi 250 do bar exemplo hoje')
        self.assertEqual(self.last_card()['kind'], 'receive')
        self.assertEqual(self.confirm()['status'], 200)
        rows = {r['source']: r for r in self.state()['ledger']}
        asked = self.say('cancela o último lançamento')
        self.assertIsNone(self.last_card())  # a última ação (o recebimento) foi no lançamento mais antigo: a lista segue a ordem de criação e a pessoa escolhe
        self.assertEqual(self.last_reply(), 'Os 2 últimos lançamentos:\n1) 10/01 · Empresa Fictícia · R$ 300,00 · agendado\n2) 23/12 · Bar Exemplo · R$ 250,00 · recebido\n'
                                            'Qual deles? Responda com o número.')
        self.assertEqual(asked['body']['options'], [{'label': '1) 10/01 · Empresa Fictícia · R$ 300,00', 'value': '1'},
                                                    {'label': '2) 23/12 · Bar Exemplo · R$ 250,00', 'value': '2'}])
        self.assertEqual(self.state()['chat_options'], asked['body']['options'])
        self.say('2')
        card = self.last_card()
        self.assertEqual((card['kind'], card['entry_id'], card['entry_revision']), ('cancel_entry', rows['Bar Exemplo']['id'], 1))
        self.assertEqual(self.state()['chat_options'], [])
        state = self.confirm(card)['body']['state']
        self.assertEqual({r['source']: r['status'] for r in state['ledger']}, {'Bar Exemplo': 'cancelled', 'Empresa Fictícia': 'scheduled'})

    def test_receipt_with_another_value_settles_the_scheduled_job_instead_of_adding_a_second_entry(self):
        self.store.command({'entity': 'agenda', 'action': 'create', 'request_key': 'trabalho-ficticio', 'state': 'confirmed', 'workplace_id': self.place(),
                            'date': '2026-12-20', 'amount': '200', 'payment_date': '2026-12-30'})
        self.say('recebi 180 do bar exemplo hoje pelo freela do dia 20/12')
        card = self.last_card()
        self.assertEqual((card['kind'], card['amounts'], card['date'], card['work_date']), ('payment', ['180.00'], TODAY, '2026-12-20'))
        # Recebimento parcial (decisão do dono, 25/12): R$ 180 recebidos e R$ 20 continuam a receber, no mesmo trabalho.
        before = self.state()
        done, asked = self.answered(card, True)
        self.assertEqual(asked['question']['candidates'][0]['effect'], 'Sim: recebimento parcial. R$ 180,00 ficam recebidos em 23/12 e R$ 20,00 continuam a '
                                                                       'receber, previstos para 30/12, ligados ao mesmo trabalho.')
        state = done['body']['state']
        self.assertEqual(sorted((r['amount_cents'], r['status'], r['received_on'], r['due_on'], r['work_on']) for r in state['ledger']),
                         [(2000, 'pending', None, '2026-12-30', '2026-12-20'), (18000, 'received', TODAY, '2026-12-30', '2026-12-20')])
        self.assertEqual((state['received_cents'], state['pending_cents'], state['schedule'][0]['state']), (18000, 2000, 'worked'))  # 180 + 20 = 200
        # "Desfazer" volta exatamente ao estado anterior: R$ 200 programados e a agenda confirmada.
        undone = self.request('/api/action', {'action': 'undo', 'event_id': done['body']['event_id'], 'request_key': 'desfazer-parcial'})
        self.assertEqual(undone['status'], 200, undone['body'])
        after = self.state()
        self.assertEqual([(r['amount_cents'], r['status']) for r in after['ledger'] if r['status'] != 'cancelled'], [(20000, 'scheduled')])
        self.assertEqual((after['received_cents'], after['pending_cents'], after['schedule'][0]['state']), (before['received_cents'], 20000, 'confirmed'))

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
        self.assertIn('Atenção: já há um recebimento igual em 22/12', self.last_reply())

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
        self.assertEqual(self.confirm(stale)['status'], 409)  # Rei 2 (P7): revisão mudada responde 409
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
        self.assertIn('Registre a chegada antes', self.last_reply())


class ChatAndAgendaReviewRouteTest(RouteCase):
    """Chat por regras junto com as correções da agenda: pago antes, agendas duplicadas de bases antigas e desfazer."""

    def book(self, **extra):
        self.store.command({'entity': 'agenda', 'action': 'create', 'request_key': 'trabalho-ficticio', 'state': 'confirmed', 'workplace_id': self.place(),
                            'date': '2026-12-20', **extra})
        return self.state()['schedule'][0]

    def duplicate(self, ident):
        with self.store.connection() as db:
            payload = db.execute('SELECT payload FROM agenda WHERE id=?', (ident,)).fetchone()[0]
            db.execute("INSERT INTO agenda VALUES('agenda-duplicada',?,0)", (payload,))

    def jobs(self, state=None):
        return sorted((j['state'], j.get('entry_id'), j.get('awaiting_shift')) for j in (state or self.state())['schedule'])

    def undo(self, applied, key):
        return self.request('/api/action', {'action': 'undo', 'event_id': applied['body']['event_id'], 'request_key': key})

    def reopened(self):
        return Store(self.tmp.name, copy.deepcopy(CONFIG)).snapshot()

    def test_job_paid_before_asks_in_the_chat_and_the_guided_flow_ends_clean(self):
        job = self.book(amount='200', payment_date='2026-12-30', date=TODAY)  # pago no dia, antes do turno
        self.say('recebi 200 do bar exemplo hoje')
        self.confirm()
        self.assertEqual(self.jobs(), [('worked', job['entry_id'], True)])
        before = self.store.export()['tables']
        # Issue #58: o chat não decide sozinho. O cartão avisa o recebido do dia e a confirmação pergunta; sem resposta, nada muda.
        note = 'Já existe R$ 200,00 de Bar Exemplo (recebido) no trabalho de 23/12.'
        for text in ('trabalhei no Bar Exemplo dia 23/12 por 200, pagam dia 05/01', 'recebi 200 do bar exemplo hoje pelo freela do dia 23/12'):
            with self.subTest(text=text):
                self.say(text)
                card = self.last_card()
                self.assertIn(note, self.last_reply())
                self.assertNotIn('turno', self.last_reply())
                asked = self.confirm(card)
                self.assertEqual((asked['status'], asked['body']['error']), (400, 'Já existe R$ 200,00 da Bar Exemplo para 23/12. É o mesmo trabalho?'))
                self.request('/api/discard', {'id': card['id']})
        self.assertEqual({k: v for k, v in self.store.export()['tables'].items() if k not in ('messages', 'meta', 'proposals')},
                         {k: v for k, v in before.items() if k not in ('messages', 'meta', 'proposals')})
        # O passo a passo chega ao cartão com o mesmo aviso; "Sim" não lança nada (o recebido fica: R$ 200 recebidos, nada a receber).
        for text in ('fazer um registro', 'Freelance', 'Bar Exemplo', 'Valor fixo por trabalho', 'Trabalho feito, vão me pagar', '200', 'Outra data', '23/12', 'Outra data', '05/01'):
            self.assertEqual(self.say(text)['status'], 200, text)
        self.say('Sem descrição')
        card = self.last_card()
        self.assertIn(note, self.last_reply())
        done, _ = self.answered(card, True)
        state = done['body']['state']
        self.assertEqual([(r['status'], r['amount_cents']) for r in state['ledger']], [('received', 20000)])
        self.assertEqual((state['received_cents'], state['pending_cents'], state['chat_options'], self.store.chat_draft()), (20000, 0, [], None))
        # A próxima mensagem começa do zero.
        self.say('recebi 90 do bar exemplo hoje')
        self.assertEqual(self.last_card()['kind'], 'payment')

    def test_early_payment_with_another_amount_settles_the_future_job_instead_of_adding_a_second_value(self):
        job = self.book(amount='100', payment_date='2026-12-30', date='2026-12-28')
        self.say('recebi 120 do Bar Exemplo hoje pelo freela do dia 28/12')
        card = self.last_card()
        self.assertEqual((card['kind'], card.get('work_date'), card.get('amounts')), ('payment', '2026-12-28', ['120.00']), card)
        self.assertIn('Já existe R$ 100,00 de Bar Exemplo (programado) no trabalho de 28/12.', self.last_reply())
        # "Sim": o programado passa a recebido com os R$ 120 que entraram (eram R$ 100); nada novo.
        done, _ = self.answered(card, True)
        self.assertEqual(done['body']['message'], 'É o mesmo trabalho: a Bar Exemplo pagou R$ 120,00 (eram R$ 100,00 previstos), marcados como recebidos em 23/12. '
                                                  'Nada novo foi lançado.')
        state = done['body']['state']
        self.assertEqual([(r['id'], r['status'], r['amount_cents']) for r in state['ledger']], [(job['entry_id'], 'received', 12000)])
        self.assertEqual((state['received_cents'], state['pending_cents']), (12000, 0))
        self.assertEqual(self.jobs(state), [('worked', job['entry_id'], True)])  # pago antes: o turno do dia 28 ainda é esperado

    def test_payment_without_work_day_warns_about_an_open_job_of_the_same_place_with_another_amount(self):
        job = self.book(amount='100', payment_date='2026-12-30', date='2026-12-28')
        # Bateria 3 do PR #47: com a data do recebimento dita ("hoje") e um único trabalho em aberto do cliente, o chat pergunta se é dele.
        self.say('recebi 120 do Bar Exemplo hoje')
        self.assertIn('Esse recebimento de R$ 120,00 é do trabalho de 28/12 (R$ 100,00 programados de Bar Exemplo)?', self.last_reply())
        self.say('não')
        self.assertEqual(self.last_card()['kind'], 'payment')
        self.request('/api/discard', {'id': self.last_card()['id']})
        self.say('recebi R$ 120,00 de Bar Exemplo pelo freela do dia 28/12')
        # Com o dia do trabalho, a confirmação pergunta "É o mesmo trabalho?" e mostra o lançamento da agenda.
        self.assertEqual((self.last_card()['kind'], self.last_card()['work_date']), ('payment', '2026-12-28'))
        self.assertEqual(self.confirm()['body']['question']['entry_id'], job['entry_id'])

    def test_cancel_through_chat_cancels_jobs_paid_before_and_undo_restores_them(self):
        job = self.book(amount='200', payment_date='2026-12-30', date=TODAY)  # pago no dia, antes do turno
        self.duplicate(job['id'])
        self.say('recebi 200 do bar exemplo hoje')
        self.confirm()
        self.assertEqual(self.jobs(), [('worked', job['entry_id'], True)] * 2)
        self.say('cancela o último lançamento')
        cancelled = self.confirm()
        self.assertEqual(cancelled['status'], 200)
        # Na hora, e não só quando a base é reaberta: a agenda paga antes sai junto com o lançamento.
        self.assertEqual(self.jobs(), [('cancelled', job['entry_id'], False)] * 2)
        self.assertEqual(self.jobs(self.reopened()), [('cancelled', job['entry_id'], False)] * 2)
        self.assertEqual(self.undo(cancelled, 'desfazer-cancelamento')['status'], 200)
        self.assertEqual(self.jobs(), [('worked', job['entry_id'], True)] * 2)
        self.assertEqual([r['status'] for r in self.state()['ledger']], ['received'])

    def test_two_old_jobs_on_one_entry_follow_launch_cancel_and_relaunch_and_undo_restores_both(self):
        job = self.book(amount='200', payment_date='2026-12-30')
        self.duplicate(job['id'])
        old = job['entry_id']
        with self.store.connection() as db:  # base antiga: agendas sem valor, lançamento agendado cancelado e agendas ainda confirmadas
            for row in db.execute('SELECT id,payload FROM agenda').fetchall():
                payload = {k: v for k, v in json.loads(row['payload']).items() if k not in ('agreed_cents', 'due_on')}
                db.execute('UPDATE agenda SET payload=? WHERE id=?', (json.dumps(payload), row['id']))
        self.store.command({'action': 'cancel', 'id': old, 'revision': 0, 'request_key': 'limpar'})
        with self.store.connection() as db:
            for row in db.execute('SELECT id,payload FROM agenda').fetchall():
                db.execute('UPDATE agenda SET payload=? WHERE id=?', (json.dumps({**json.loads(row['payload']), 'state': 'confirmed'}), row['id']))
        launch = 'trabalhei no Bar Exemplo dia 20/12 por 520, pagam dia 05/01'
        self.say(launch)
        first = self.confirm()
        created = next(r['id'] for r in first['body']['state']['ledger'] if r['status'] == 'pending')
        self.assertEqual(self.jobs(), [('worked', created, False)] * 2)
        with self.store.connection() as db:
            keys = {r[0] for r in db.execute("SELECT request_key FROM action_events WHERE request_key LIKE 'linked:%'")}
        self.assertEqual(keys, {'linked:' + created, 'linked:' + created + ':agenda-duplicada'})
        self.assertEqual(self.undo(first, 'desfazer-lancamento')['status'], 200)
        self.assertEqual(self.jobs(), [('confirmed', old, False)] * 2)
        self.say(launch)
        first = next(r['id'] for r in self.confirm()['body']['state']['ledger'] if r['status'] == 'pending')
        self.say('recebi 520 do bar exemplo hoje')
        self.assertEqual(self.confirm()['status'], 200)
        self.assertEqual(self.jobs(), [('worked', first, False)] * 2)
        self.say('cancela o último lançamento')
        card = self.last_card()
        cancelled = self.confirm(card)
        self.assertEqual(self.jobs(), [('worked', first, False)] * 2)  # trabalho feito: espera o lançamento certo
        self.assertEqual(self.jobs(self.reopened()), self.jobs())
        self.assertEqual(self.undo(cancelled, 'desfazer-cancelamento')['status'], 200)
        card = next(m['proposal'] for m in self.state()['messages'] if m.get('proposal') and m['proposal']['id'] == card['id'])
        self.assertEqual((card['status'], next(r['status'] for r in self.state()['ledger'] if r['id'] == first)), ('applied', 'received'))
        self.say('cancela o último lançamento')
        self.assertEqual(self.confirm()['status'], 200)
        self.say('trabalhei no Bar Exemplo dia 20/12 por 500, pagam dia 05/01')
        again = self.confirm()
        second = next(r['id'] for r in again['body']['state']['ledger'] if r['status'] == 'pending')
        self.assertEqual(self.jobs(), [('worked', second, False)] * 2)
        self.assertEqual(again['body']['state']['pending_cents'], 0)  # previsto para 2027, fora do prazo da meta; nada em dobro
        self.assertEqual(self.undo(again, 'desfazer-relancamento')['status'], 200)
        self.assertEqual(self.jobs(), [('worked', first, False)] * 2)


def clock(stamp):
    """Fixa a data e a hora de São Paulo usadas pela abertura do dia e pelas mensagens ("2026-12-23T08:30")."""
    moment = datetime.fromisoformat(stamp).replace(tzinfo=domain.TZ)
    return patch.multiple('domain', now=lambda: moment, today=lambda: moment.date().isoformat())


OPENING_BUTTONS = [{'label': 'Fazer um registro', 'value': 'fazer um registro'}, {'label': 'Só vim conferir', 'value': 'só vim conferir'},
                   {'label': 'Quanto falta?', 'value': 'quanto falta?'}]
NEW_PLACE_STEPS = ['fazer um registro', 'Freelance', 'Outra empresa', 'Cantina Fictícia', 'Por hora', '25', 'Trabalho feito, vão me pagar', '250', 'Ontem',
                   'Outra data', '05/01', 'Sem descrição']


class GuidedStoreTest(StoreCase):
    """O que o cartão do passo a passo grava: só na confirmação, e o cadastro do local vai junto com o lançamento."""

    def guided(self, **extra):
        return {'kind': 'pending', 'source': 'Cantina Fictícia', 'amounts': ['250.00'], 'income_category': 'freelance', 'date': '2027-01-05',
                'work_date': '2026-12-22', 'label': 'Freelance a receber', 'guided': True, 'new_workplace': {'mode': 'hourly', 'amount': '25.00'}, **extra}

    def places(self):
        return {p['name']: (p['mode'], p['amount_cents']) for p in self.store.snapshot()['workplaces']}

    def test_new_place_is_registered_with_the_entry_and_never_before(self):
        before, places = self.tables(), self.places()
        ident = self.store.proposal(self.guided())
        self.assertEqual((self.tables(), self.places()), (before, places))
        message = self.store.apply(ident)
        self.assertEqual(message, 'R$ 250,00 da Cantina Fictícia: a receber registrado, e Cantina Fictícia entrou no cadastro de locais.')
        self.assertEqual(self.places(), {**places, 'Cantina Fictícia': ('hourly', 2500)})
        row = self.store.snapshot()['ledger'][0]
        self.assertEqual((row['source'], row['amount_cents'], row['status'], row['due_on'], row['work_on'], row['income_category'], row['label']),
                         ('Cantina Fictícia', 25000, 'pending', '2027-01-05', '2026-12-22', 'freelance', 'Freelance a receber'))
        self.assertEqual(self.store.apply(ident), 'Esse lançamento já foi registrado. Nenhum valor foi duplicado.')
        self.assertEqual(len(self.places()), len(places) + 1)

    def test_place_that_already_exists_or_another_income_type_registers_nothing(self):
        places = self.places()
        # Outra grafia de um local cadastrado: nada é cadastrado e o lançamento fica com o nome cadastrado do local.
        self.assertEqual(self.store.apply(self.store.proposal(self.guided(source='bar exemplo'))), 'R$ 250,00 da Bar Exemplo: a receber registrado.')
        self.assertEqual(self.store.snapshot()['ledger'][0]['source'], 'Bar Exemplo')
        self.assertEqual(self.places(), places)
        ident = self.store.proposal(self.guided(source='Firma Fictícia', work_date=None))
        self.store.edit_proposal(ident, {'income_category': 'salary'}, 0)  # corrigido no cartão antes de confirmar: salário não tem cadastro
        self.store.apply(ident, expected_revision=1)
        self.assertEqual(self.places(), places)
        project = self.store.proposal(self.guided(source='Firma Projeto', work_date=None))
        self.store.edit_proposal(project, {'income_category': 'project'}, 0)  # projeto também cadastra o cliente junto (issue #34)
        self.store.apply(project, expected_revision=1)
        self.assertEqual(self.places(), {**places, 'Firma Projeto': ('hourly', 2500)})
        places = self.places()
        fixed = self.store.proposal(self.guided(source='Salão Fictício', new_workplace={'mode': 'fixed', 'amount': '0'}))
        self.store.apply(fixed)
        self.assertEqual(self.places()['Salão Fictício'], ('fixed', 0))

    def test_place_typed_without_accent_is_the_registered_one_on_the_summary_and_on_confirm(self):
        self.store.add_workplace({'name': 'Café Central', 'mode': 'fixed', 'amount': '100'})
        places = self.places()
        ident = self.store.proposal(self.guided(source='Bar Novo'))
        self.store.message('assistant', 'Resumo fictício', proposal_id=ident)
        self.store.edit_proposal(ident, {'source': 'Cafe Central'}, 0)  # trocada no cartão, sem acento
        summary = self.store.snapshot()['messages'][-1]['text']
        self.assertIn('Cafe Central', summary)
        self.assertNotIn('local novo', summary)
        self.assertEqual(self.store.apply(ident, expected_revision=1), 'R$ 250,00 da Café Central: a receber registrado.')
        self.assertEqual(self.places(), places)
        self.assertEqual(self.store.snapshot()['ledger'][0]['source'], 'Café Central')

    def test_invalid_place_data_is_refused_before_anything_is_written(self):
        before = self.store.export()['tables']
        for bad in ({'mode': 'mensal', 'amount': '10'}, {'mode': 'hourly', 'amount': '0'}, {'mode': 'hourly'}, {'mode': 'fixed', 'amount': 'abc'}, 'texto', None):
            with self.subTest(place=bad), self.assertRaises(ValueError):
                self.store.proposal(self.guided(new_workplace=bad))
        with self.assertRaisesRegex(ValueError, 'Confira como esse local paga'):
            self.store.proposal({'kind': 'receive', 'entry_id': 'x', 'date': TODAY, 'new_workplace': {'mode': 'fixed', 'amount': '10'}})
        self.assertEqual(self.store.export()['tables'], before)

    def test_discarding_a_guided_card_says_so_once_and_other_cards_stay_silent(self):
        ident = self.store.proposal(self.guided())
        self.store.message('assistant', 'Resumo fictício', proposal_id=ident)
        before = self.tables()
        self.store.discard(ident)
        self.store.discard(ident)
        texts = [m['text'] for m in self.store.snapshot()['messages']]
        self.assertEqual(texts, ['Resumo fictício', 'Registro descartado. Nada foi gravado.'])
        self.assertEqual((self.tables(), 'Cantina Fictícia' in self.places()), (before, False))
        with self.assertRaisesRegex(ValueError, 'descartado'):
            self.store.apply(ident)
        plain = self.store.proposal({'kind': 'payment', 'source': 'Bar Exemplo', 'amounts': ['10'], 'date': TODAY, 'label': 'x', 'income_category': 'freelance'})
        self.store.discard(plain)
        self.assertEqual(len(self.store.snapshot()['messages']), 2)


class GuidedRouteTest(RouteCase):
    """Passo a passo pela rota /api/chat: botões em cada resposta, rascunho no servidor e nenhuma gravação antes do cartão."""

    def walk(self, steps):
        for text in steps:
            response = self.say(text)
            self.assertEqual(response['status'], 200, text)
        return response

    def financial(self):
        tables = self.store.export()['tables']
        return {name: tables[name] for name in FINANCIAL_TABLES + ('workplaces',)}

    def test_every_step_returns_buttons_and_nothing_is_written_until_the_card_is_confirmed(self):
        before = self.financial()
        first = self.say(NEW_PLACE_STEPS[0])
        self.assertEqual(sem_estado(first['body']), {'ok': True, 'mode': 'rules', 'options': [{'label': label, 'value': label} for label in ('Salário', 'Projeto', 'Freelance')]})
        self.assertEqual(self.state()['chat_options'], first['body']['options'])
        expected = {'Freelance': 'Outra empresa', 'Outra empresa': None, 'Cantina Fictícia': 'Por hora', 'Por hora': None, '25': 'Já recebi',
                    'Trabalho feito, vão me pagar': None, '250': 'Hoje', 'Ontem': 'Hoje', 'Outra data': None, '05/01': 'Sem descrição'}
        for text in NEW_PLACE_STEPS[1:-1]:
            with self.subTest(step=text):
                response = self.say(text)
                state = self.state()
                options = response['body'].get('options', [])
                self.assertEqual(state['chat_options'], options)  # os botões valem para a última mensagem do assistente
                self.assertEqual(expected[text] in [o['label'] for o in options], expected[text] is not None)
                self.assertEqual((state['pending_proposals'], state['ledger']), ([], []))
                self.assertEqual(self.store.chat_draft()['intent'], 'guided')
                self.assertNotIn('chat_draft', state)
        self.assertEqual(self.financial(), before)
        done = self.say(NEW_PLACE_STEPS[-1])
        self.assertEqual(sem_estado(done['body']), {'ok': True, 'mode': 'rules'})
        state, card = self.state(), self.last_card()
        self.assertEqual(self.last_reply(), 'Resumo: Freelance a receber · Cantina Fictícia · R$ 250,00 · trabalho em 22/12 · pagamento previsto para 05/01/2027 · '
                                            'local novo: R$ 25,00 por hora.')
        self.assertEqual({k: card.get(k) for k in ('kind', 'source', 'amounts', 'date', 'work_date', 'income_category', 'label', 'guided', 'new_workplace', 'status')},
                         {'kind': 'pending', 'source': 'Cantina Fictícia', 'amounts': ['250.00'], 'date': '2027-01-05', 'work_date': '2026-12-22',
                          'income_category': 'freelance', 'label': 'Freelance a receber', 'guided': True, 'new_workplace': {'mode': 'hourly', 'amount': '25.00'},
                          'status': 'pending'})
        self.assertEqual((state['chat_options'], self.store.chat_draft()), ([], None))
        self.assertEqual(self.financial(), before)  # o cartão sozinho não grava lançamento nem cadastro
        applied = self.confirm(card)
        self.assertEqual(applied['status'], 200)
        sentence = 'R$ 250,00 da Cantina Fictícia: a receber registrado, e Cantina Fictícia entrou no cadastro de locais.'
        self.assertEqual((applied['body']['message'], self.last_reply()), (sentence, sentence))
        self.assertTrue(applied['body']['event_id'] and applied['body']['undo_until'])
        state = applied['body']['state']
        self.assertEqual([(r['source'], r['amount_cents'], r['status'], r['due_on'], r['work_on'], r['income_category']) for r in state['ledger']],
                         [('Cantina Fictícia', 25000, 'pending', '2027-01-05', '2026-12-22', 'freelance')])
        self.assertEqual([(p['mode'], p['amount_cents']) for p in state['workplaces'] if p['name'] == 'Cantina Fictícia'], [('hourly', 2500)])
        # Da próxima vez a empresa já é conhecida: vira botão, e a forma do cadastro vem como primeira opção (issue #45).
        self.walk(['fazer um registro', 'Freelance'])
        self.assertIn('Cantina Fictícia', [o['label'] for o in self.state()['chat_options']])
        self.say('Cantina Fictícia')
        self.assertEqual(self.last_reply(), 'Valor fixo ou por hora? Cadastro de Cantina Fictícia: por hora. Trocar muda o cadastro daqui em diante.')
        self.assertEqual([o['label'] for o in self.state()['chat_options']], ['Por hora', 'Valor fixo por trabalho'])

    def test_undo_button_discards_the_card_and_the_chat_says_what_was_done(self):
        before = self.financial()
        self.walk(NEW_PLACE_STEPS)
        card = self.last_card()
        self.assertEqual(self.request('/api/discard', {'id': card['id']})['status'], 200)
        self.assertEqual(self.last_reply(), 'Registro descartado. Nada foi gravado.')
        messages = len(self.state()['messages'])
        self.assertEqual(self.request('/api/discard', {'id': card['id']})['status'], 200)
        self.assertEqual(len(self.state()['messages']), messages)
        self.assertEqual(self.financial(), before)
        self.assertEqual(self.confirm(card)['status'], 400)
        self.assertEqual(self.financial(), before)

    def test_edit_button_keeps_the_summary_line_in_step_with_the_card(self):
        self.walk(['fazer um registro', 'Freelance', 'Bar Exemplo', 'Valor fixo por trabalho', 'Já recebi', '180', 'Ontem', 'Sem descrição'])
        card = self.last_card()
        self.assertEqual(self.last_reply(), 'Resumo: Freelance recebido · Bar Exemplo · R$ 180,00 · em 22/12.')
        edited = self.request('/api/proposal-edit', {'id': card['id'], 'revision': 0, 'changes': {'amounts': ['300'], 'label': 'turno da noite', 'date': '2026-12-21'}})
        self.assertEqual((edited['status'], edited['body']['revision']), (200, 1))
        message = self.state()['messages'][-1]
        self.assertEqual((message['text'], message['proposal']['id'], message['proposal']['revision']),
                         ('Resumo: Freelance recebido · Bar Exemplo · R$ 300,00 · em 21/12 · “turno da noite”.', card['id'], 1))
        self.assertEqual(self.state()['ledger'], [])
        state = self.request('/api/apply', {'id': card['id'], 'revision': 1})['body']['state']
        self.assertEqual([(r['amount_cents'], r['received_on'], r['label']) for r in state['ledger']], [(30000, '2026-12-21', 'turno da noite')])
        self.assertEqual(self.last_reply(), 'R$ 300,00 da Bar Exemplo: recebido registrado.')
        # Cartões do texto livre continuam com a mensagem original.
        self.say('recebi 90 do bar exemplo hoje')
        plain, text = self.last_card(), self.last_reply()
        self.assertNotIn('guided', plain)
        self.request('/api/proposal-edit', {'id': plain['id'], 'revision': 0, 'changes': {'amounts': ['95']}})
        self.assertEqual(self.state()['messages'][-1]['text'], text)

    def test_repeated_request_key_does_not_advance_the_flow(self):
        self.walk(['fazer um registro'])
        self.say('Freelance', key='mesma-chave')
        draft, messages = self.store.chat_draft(), len(self.state()['messages'])
        repeated = self.say('Bar Exemplo', key='mesma-chave')
        self.assertEqual(sem_estado(repeated['body']), {'ok': True, 'repeated': True})
        self.assertEqual((self.store.chat_draft(), len(self.state()['messages'])), (draft, messages))
        self.assertEqual(draft['step'], 'source')

    def test_cancel_word_ends_the_flow_and_free_text_keeps_working(self):
        before = self.financial()
        self.walk(['fazer um registro', 'Freelance', 'Bar Exemplo', 'Valor fixo por trabalho'])
        ended = self.say('cancelar')
        self.assertEqual(sem_estado(ended['body']), {'ok': True, 'mode': 'rules'})
        self.assertEqual((self.last_reply(), self.store.chat_draft(), self.state()['chat_options']), ('Tudo bem. Nada foi lançado.', None, []))
        self.assertEqual(self.financial(), before)
        self.say('recebi 180 do bar exemplo ontem')
        card = self.last_card()
        self.assertEqual((card['kind'], card['amounts'], 'guided' in card), ('payment', ['180.00'], False))

    def test_salary_from_a_new_company_adds_no_workplace_and_future_receipt_is_refused(self):
        places = [p['name'] for p in self.state()['workplaces']]
        self.walk(['lançar', 'Salário', 'Firma Fictícia', 'Já recebi', '2.500', 'amanhã'])
        self.assertEqual(self.last_reply(), 'Recebimento não pode ter data futura (24/12). Em que dia o dinheiro entrou?')
        self.assertEqual([o['label'] for o in self.state()['chat_options']], ['Hoje', 'Ontem', 'Outra data'])
        self.walk(['Hoje', 'salário de dezembro'])
        card = self.last_card()
        self.assertNotIn('new_workplace', card)
        state = self.confirm(card)['body']['state']
        self.assertEqual([(r['source'], r['income_category'], r['received_on'], r['label']) for r in state['ledger']],
                         [('Firma Fictícia', 'salary', TODAY, 'salário de dezembro')])
        self.assertEqual(([p['name'] for p in state['workplaces']], state['monthly_received_cents'], state['received_cents']), (places, 0, 250000))
        self.walk(['lançar', 'Salário'])
        self.assertEqual([o['label'] for o in self.state()['chat_options']], ['Firma Fictícia', 'Outra empresa'])

    def test_cancelling_the_latest_shows_the_last_three_as_buttons_then_the_usual_card(self):
        # Quatro lançamentos, do mais antigo para o mais novo: recebido, a receber, agendado e recebido.
        for kind, source, amount, day, category in (('payment', 'Bar Exemplo', '100', '2026-12-20', 'freelance'), ('pending', 'Empresa Fictícia', '200', '2026-12-30', 'project'),
                                                    ('scheduled', 'Bar Exemplo', '300', '2026-12-29', 'freelance'), ('payment', 'Outra Fictícia', '400', '2026-12-22', 'freelance')):
            self.store.apply(self.store.proposal({'kind': kind, 'source': source, 'amounts': [amount], 'date': day, 'label': 'Registro fictício', 'income_category': category,
                                                  **({'work_date': '2026-12-28'} if kind == 'scheduled' else {})}))
        ids = {r['amount_cents']: r['id'] for r in self.state()['ledger']}
        asked = self.say('cancelar o último lançamento')
        self.assertEqual(self.last_reply(), 'Os 3 últimos lançamentos:\n1) 22/12 · Outra Fictícia · R$ 400,00 · recebido\n2) 29/12 · Bar Exemplo · R$ 300,00 · agendado\n'
                                            '3) 30/12 · Empresa Fictícia · R$ 200,00 · a receber\nQual deles? Responda com o número.')
        self.assertEqual(asked['body']['options'], [{'label': '1) 22/12 · Outra Fictícia · R$ 400,00', 'value': '1'}, {'label': '2) 29/12 · Bar Exemplo · R$ 300,00', 'value': '2'},
                                                    {'label': '3) 30/12 · Empresa Fictícia · R$ 200,00', 'value': '3'}])
        self.assertEqual(self.state()['chat_options'], asked['body']['options'])
        self.assertEqual((self.last_card(), self.state()['pending_proposals']), (None, []))
        company = self.say('cancela o último lançamento do bar exemplo')  # com a empresa: só os dela
        self.assertEqual([o['label'] for o in company['body']['options']], ['1) 29/12 · Bar Exemplo · R$ 300,00', '2) 20/12 · Bar Exemplo · R$ 100,00'])
        self.say('cancelar o último lançamento')
        picked = self.say('2')
        self.assertEqual(sem_estado(picked['body']), {'ok': True, 'mode': 'rules'})
        card = self.last_card()
        self.assertEqual((card['kind'], card['entry_id'], card['status']), ('cancel_entry', ids[30000], 'pending'))
        self.assertIn('Para cancelar, confirme no cartão', self.last_reply())
        self.assertTrue(all(r['status'] != 'cancelled' for r in self.state()['ledger']))  # escolher não cancela: falta confirmar no cartão
        cancelled = self.confirm(card)
        self.assertEqual({r['amount_cents']: r['status'] for r in cancelled['body']['state']['ledger']},
                         {10000: 'received', 20000: 'pending', 30000: 'cancelled', 40000: 'received'})
        self.assertTrue(cancelled['body']['event_id'] and cancelled['body']['undo_until'])
        undone = self.request('/api/action', {'action': 'undo', 'event_id': cancelled['body']['event_id'], 'request_key': 'desfazer-escolhido'})
        self.assertEqual({r['amount_cents']: r['status'] for r in undone['body']['state']['ledger']}[30000], 'scheduled')
        # Recebido e a receber também passam pelo mesmo cartão.
        for choice, amount in (('1', 40000), ('3', 20000)):
            with self.subTest(choice=choice):
                self.say('cancelar o último lançamento')
                self.say(choice)
                card = self.last_card()
                self.assertEqual((card['kind'], card['entry_id']), ('cancel_entry', ids[amount]))
                self.request('/api/discard', {'id': card['id']})
        self.assertTrue(all(r['status'] != 'cancelled' for r in self.state()['ledger']))


class GuidedReviewRouteTest(RouteCase):
    """Correções da revisão, pela rota: texto livre com o passo a passo aberto, cartão descartado por mensagem, edição e desfazer."""

    RECEIVED = ['fazer um registro', 'Freelance', 'Bar Exemplo', 'Valor fixo por trabalho', 'Já recebi', '180', 'Ontem', 'Sem descrição']

    def walk(self, steps):
        for text in steps:
            response = self.say(text)
            self.assertEqual(response['status'], 200, text)
        return response

    def financial(self):
        tables = self.store.export()['tables']
        return {name: tables[name] for name in FINANCIAL_TABLES + ('workplaces',)}

    def places(self):
        return {p['name']: (p['mode'], p['amount_cents']) for p in self.state()['workplaces']}

    def edit(self, card, revision, **changes):
        return self.request('/api/proposal-edit', {'id': card['id'], 'revision': revision, 'changes': changes})

    def test_free_text_shift_and_restart_work_with_an_abandoned_step_by_step(self):
        self.store.add_workplace({'name': 'Quiosque Hora', 'mode': 'hourly', 'amount': '30'})  # turno só para cliente por hora
        before = self.financial()
        self.walk(self.RECEIVED[:5])  # parou na pergunta do valor
        self.say('recebi 90 do Bar Exemplo ontem')
        card = self.last_card()
        self.assertEqual((card['kind'], card['source'], card['amounts'], card['date'], 'guided' in card), ('payment', 'Bar Exemplo', ['90.00'], '2026-12-22', False))
        self.assertEqual(self.last_reply(), 'Deixei de lado o registro anterior, incompleto.\nConfira o recebimento; as metas só mudam ao confirmar.')
        self.assertEqual((self.store.chat_draft(), self.state()['chat_options']), (None, []))
        self.request('/api/discard', {'id': card['id']})
        self.walk(self.RECEIVED[:7])  # parou na pergunta da descrição
        self.say('entrei 18h10 no Quiosque Hora')
        shift = self.last_card()
        self.assertEqual((shift['kind'], shift['start_time'], 'label' in shift), ('start', '18:10', False))
        self.assertEqual(self.last_reply(), 'Confira o início remunerado do turno.\nSeu registro continua. Quer uma descrição?')
        self.assertEqual((self.store.chat_draft()['step'], [o['label'] for o in self.state()['chat_options']]), ('label', ['Sem descrição']))
        again = self.say('fazer um registro')  # o atalho fixo do painel recomeça, em vez de virar a descrição
        self.assertEqual((self.last_reply(), self.last_card()), ('Recomecei o registro do início. Qual o tipo de renda?', None))
        self.assertEqual(([o['label'] for o in again['body']['options']], self.store.chat_draft()['step']), (['Salário', 'Projeto', 'Freelance'], 'category'))
        self.assertEqual(self.financial(), before)

    def test_step_by_step_left_idle_expires_and_the_next_message_is_read_from_scratch(self):
        start = datetime(2026, 12, 23, 9, 0, tzinfo=domain.TZ)
        before = self.financial()
        with patch('domain.now', return_value=start):
            self.walk(self.RECEIVED[:5])  # parou na pergunta do valor
        with patch('domain.now', return_value=start + timedelta(minutes=20)):
            self.say('quanto falta?')  # dentro do prazo: a pergunta é respondida e o registro continua
            self.assertTrue(self.last_reply().endswith('\nSeu registro continua. Qual o valor recebido?'))
            self.assertEqual(self.store.chat_draft()['step'], 'amount')
        # Horas depois, com um turno em andamento, um total de comanda não é mais engolido como "valor recebido".
        shift = {'id': 'turno-ficticio', 'workplace_id': 'local-ficticio', 'source': 'Bar Exemplo', 'commission_divisor': 33}
        real = self.store.snapshot
        with patch('domain.now', return_value=start + timedelta(hours=9)), patch.object(self.store, 'snapshot', side_effect=lambda *a: {**real(*a), 'active_shift': shift}):
            self.say('152,00')
            card = self.last_card()
            self.assertEqual((card['kind'], card['amounts']), ('tickets', ['152.00']))
            self.assertTrue(self.last_reply().startswith('Deixei de lado o registro incompleto parado há mais de 30 minutos.\nSeparei os totais das comandas fechadas.'))
            self.assertIsNone(self.store.chat_draft())
            self.request('/api/discard', {'id': card['id']})
            self.say('quanto falta?')
            self.assertNotIn('Deixei de lado', self.last_reply())  # o aviso sai uma única vez
        # O botão de uma etapa antiga, tocado depois do prazo, recebe o aviso e a ajuda, em vez de uma resposta sem contexto.
        with patch('domain.now', return_value=start + timedelta(hours=10)):
            self.walk(self.RECEIVED[:5])
        with patch('domain.now', return_value=start + timedelta(hours=11)):
            self.say('Hoje')
            reply = self.last_reply()
            self.assertTrue(reply.startswith('Deixei de lado o registro incompleto parado há mais de 30 minutos.\nAinda não sei responder isso.'))
            self.assertLessEqual(len(reply), 400)
            self.assertEqual((self.last_card(), self.store.chat_draft()), (None, None))
        self.assertEqual(self.financial(), before)

    def test_idle_step_notice_survives_a_failed_reply(self):
        """#59: o rascunho vencido era apagado antes da resposta; se ela falhasse, a repetição não avisava mais."""
        start = datetime(2026, 12, 23, 9, 0, tzinfo=domain.TZ)
        with patch('domain.now', return_value=start):
            self.walk(self.RECEIVED[:4])
        real = Store.message

        def broken(store, role, *args, **kwargs):
            if role == 'assistant':
                raise OSError('falha simulada no meio da resposta')
            return real(store, role, *args, **kwargs)
        with patch('domain.now', return_value=start + timedelta(hours=9)):
            with patch.object(Store, 'message', broken):
                self.assertEqual(self.say('quanto falta?', key='resposta-com-aviso')['status'], 500)
            with self.store.connection() as db:
                self.assertIsNotNone(db.execute("SELECT 1 FROM meta WHERE key='chat_draft'").fetchone(), 'o rascunho vencido só sai junto com a resposta')
            self.assertEqual(self.say('quanto falta?', key='resposta-com-aviso')['status'], 200)
            self.assertTrue(self.last_reply().startswith('Deixei de lado o registro incompleto parado há mais de 30 minutos.'))
            with self.store.connection() as db:
                self.assertIsNone(db.execute("SELECT 1 FROM meta WHERE key='chat_draft'").fetchone())

    def test_ticket_totals_in_lines_pass_ahead_of_an_open_step_during_a_shift(self):
        shift = {'id': 'turno-ficticio', 'workplace_id': 'local-ficticio', 'source': 'Bar Exemplo', 'commission_divisor': 33}
        self.walk(self.RECEIVED[:5])
        real = self.store.snapshot
        with patch.object(self.store, 'snapshot', side_effect=lambda *a: {**real(*a), 'active_shift': shift}):
            self.say('152,00\n88,50')
        card = self.last_card()
        self.assertEqual((card['kind'], card['amounts']), ('tickets', ['152.00', '88.50']))
        self.assertTrue(self.last_reply().endswith('\nSeu registro continua. Qual o valor recebido?'))
        self.assertEqual(self.store.chat_draft()['step'], 'amount')
        self.request('/api/discard', {'id': card['id']})
        self.say('152,00')  # um valor só, logo depois da pergunta, continua sendo a resposta dela
        self.assertEqual((self.store.chat_draft()['amount'], self.store.chat_draft()['step']), ('152.00', 'date'))

    def test_typed_cancel_discards_the_waiting_card_and_typed_confirm_never_writes(self):
        before = self.financial()
        self.walk(self.RECEIVED)
        card = self.last_card()
        self.assertEqual(sem_estado(self.say('confirmar')['body']), {'ok': True, 'mode': 'rules'})
        self.assertEqual(self.last_reply(), 'Para gravar, toque em “Confirmar lançamento” no cartão. Por mensagem não confirmo: você confere antes.')
        state = self.state()
        self.assertEqual((state['ledger'], [p['id'] for p in state['pending_proposals']]), ([], [card['id']]))
        self.say('editar')
        self.assertIn('toque em “Corrigir” no cartão', self.last_reply())
        self.assertEqual(sem_estado(self.say('cancelar')['body']), {'ok': True, 'mode': 'rules'})
        state = self.state()
        self.assertEqual(self.last_reply(), 'Descartei o registro de R$ 180,00 de Bar Exemplo que esperava confirmação. Nada foi gravado.')
        self.assertEqual((state['pending_proposals'], self.store.chat_draft()), ([], None))
        self.assertEqual([m['proposal']['status'] for m in state['messages'] if m['proposal']], ['discarded'])
        self.assertNotIn('Registro descartado. Nada foi gravado.', [m['text'] for m in state['messages']])  # uma frase só diz o que foi feito
        self.assertEqual(self.confirm(card)['status'], 400)
        self.assertEqual(self.financial(), before)
        # Sem cartão esperando, "cancelar" volta a perguntar pelo último lançamento, e nada é descartado.
        self.say('cancelar')
        self.assertEqual(self.last_reply(), 'Quer cancelar o último lançamento? Responda “sim” e eu mostro os mais recentes.')
        self.say('não')
        self.walk(self.RECEIVED)
        second = self.last_card()
        self.say('deixa pra lá')
        self.assertEqual([p['id'] for p in self.state()['pending_proposals']], [])
        self.assertEqual(self.confirm(second)['status'], 400)
        self.assertEqual(self.financial(), before)

    def test_discard_reports_whether_there_was_a_waiting_card_and_the_chat_says_when_there_was_not(self):
        self.walk(self.RECEIVED)
        card = self.last_card()
        messages = len(self.state()['messages'])
        self.assertIs(self.store.discard(card['id'], announce=False), True)
        self.assertEqual(len(self.state()['messages']), messages)
        self.assertIs(self.store.discard(card['id']), False)
        self.assertIs(self.store.discard('inexistente'), False)
        # O cartão foi confirmado em outra aba entre a leitura da conversa e o descarte pedido por mensagem.
        self.walk(self.RECEIVED)
        fresh = self.last_card()
        real = server.ask_model

        # A resposta e o descarte são gravados numa única transação (#59): a outra aba confirma antes dela começar.
        def confirmed_elsewhere(*args, **kwargs):
            answer = real(*args, **kwargs)
            self.store.apply(fresh['id'])
            return answer
        with patch('server.ask_model', side_effect=confirmed_elsewhere):
            self.say('cancelar')
        state = self.state()
        self.assertEqual(self.last_reply(), 'Esse registro já tinha sido confirmado ou descartado. Nada mudou.')
        self.assertEqual([(r['amount_cents'], r['status']) for r in state['ledger']], [(18000, 'received')])
        self.assertEqual(next(m['proposal']['status'] for m in state['messages'] if m['proposal'] and m['proposal']['id'] == fresh['id']), 'applied')

    def test_undoing_the_confirmation_also_removes_the_place_registered_with_it(self):
        places = self.places()
        self.walk(NEW_PLACE_STEPS)
        applied = self.confirm()
        self.assertEqual(self.places(), {**places, 'Cantina Fictícia': ('hourly', 2500)})
        undone = self.request('/api/action', {'action': 'undo', 'event_id': applied['body']['event_id'], 'request_key': 'desfazer-local-novo'})
        self.assertEqual((undone['status'], undone['body']['undone'], undone['body']['removed_workplace']), (200, True, 'Cantina Fictícia'))
        self.assertEqual(([r['status'] for r in undone['body']['state']['ledger']], self.places()), (['cancelled'], places))
        # Da próxima vez a empresa volta a ser nova: não é botão e o chat pergunta de novo como ela paga.
        self.walk(['fazer um registro', 'Freelance'])
        self.assertNotIn('Cantina Fictícia', [o['label'] for o in self.state()['chat_options']])
        self.walk(['Outra empresa', 'Cantina Fictícia'])
        self.assertEqual(self.last_reply(), '“Cantina Fictícia” é nova: cadastro o local ao confirmar o lançamento. Paga por hora ou valor fixo por trabalho?')
        self.walk(['Valor fixo por trabalho', '200', 'Já recebi', '200', 'Hoje', 'Sem descrição'])
        again = self.confirm()
        self.assertEqual(self.places()['Cantina Fictícia'], ('fixed', 20000))
        # Local que já está em uso por outro lançamento ativo fica no cadastro quando o primeiro lançamento é desfeito.
        self.store.apply(self.store.proposal({'kind': 'payment', 'source': 'Cantina Fictícia', 'amounts': ['50'], 'date': TODAY, 'label': 'Outro registro fictício',
                                              'income_category': 'freelance'}))
        kept = self.request('/api/action', {'action': 'undo', 'event_id': again['body']['event_id'], 'request_key': 'desfazer-local-em-uso'})
        self.assertEqual((kept['status'], 'removed_workplace' in kept['body'], 'Cantina Fictícia' in self.places()), (200, False, True))

    def test_undoing_an_entry_never_removes_a_place_that_was_not_created_with_it(self):
        places = self.places()
        self.walk(self.RECEIVED)  # Bar Exemplo já estava no cadastro
        applied = self.confirm()
        undone = self.request('/api/action', {'action': 'undo', 'event_id': applied['body']['event_id'], 'request_key': 'desfazer-local-antigo'})
        self.assertEqual((undone['status'], 'removed_workplace' in undone['body'], self.places()), (200, False, places))
        # Cancelar pelo cartão (e desfazer o cancelamento) também não mexe no cadastro criado junto com o lançamento.
        self.walk(NEW_PLACE_STEPS)
        self.confirm()
        row = self.state()['ledger'][0]
        cancel = self.store.proposal({'kind': 'cancel_entry', 'entry_id': row['id'], 'entry_revision': row['revision'], 'source': row['source'],
                                      'amount_cents': row['amount_cents'], 'entry_date': row['due_on']})
        cancelled = self.request('/api/apply', {'id': cancel, 'revision': 0})
        self.assertIn('Cantina Fictícia', self.places())
        back = self.request('/api/action', {'action': 'undo', 'event_id': cancelled['body']['event_id'], 'request_key': 'desfazer-cancelamento-local'})
        self.assertEqual((back['status'], 'removed_workplace' in back['body'], 'Cantina Fictícia' in self.places()), (200, False, True))

    def test_edited_guided_card_keeps_the_summary_equal_to_what_will_be_written(self):
        places = self.places()
        self.walk(NEW_PLACE_STEPS)
        card = self.last_card()
        self.assertTrue(self.last_reply().endswith(' · local novo: R$ 25,00 por hora.'))
        self.assertEqual(self.edit(card, 0, source='bar exemplo', label=card['label'])['status'], 200)  # origem que já tem cadastro
        self.assertEqual(self.last_reply(), 'Resumo: Freelance a receber · bar exemplo · R$ 250,00 · trabalho em 22/12 · pagamento previsto para 05/01/2027.')
        self.assertEqual(self.edit(card, 1, source='Cantina Fictícia Dois', label=card['label'])['status'], 200)  # de volta a um nome novo
        self.assertEqual(self.last_reply(), 'Resumo: Freelance a receber · Cantina Fictícia Dois · R$ 250,00 · trabalho em 22/12 · pagamento previsto para 05/01/2027 · '
                                            'local novo: R$ 25,00 por hora.')
        self.assertEqual(self.edit(card, 2, income_category='salary', label=card['label'])['status'], 200)  # salário não tem cadastro de cliente
        self.assertEqual(self.last_reply(), 'Resumo: Salário a receber · Cantina Fictícia Dois · R$ 250,00 · trabalho em 22/12 · pagamento previsto para 05/01/2027.')
        self.assertEqual(self.edit(card, 3, income_category='project', label=self.last_card()['label'])['status'], 200)  # projeto também cadastra o cliente (issue #34)
        self.assertEqual(self.last_reply(), 'Resumo: Projeto a receber · Cantina Fictícia Dois · R$ 250,00 · trabalho em 22/12 · pagamento previsto para 05/01/2027 · '
                                            'cliente novo: R$ 25,00 por hora.')
        self.assertEqual(self.last_card()['label'], 'Projeto a receber')
        state = self.request('/api/apply', {'id': card['id'], 'revision': 4})['body']['state']
        self.assertEqual([(r['source'], r['income_category'], r['label']) for r in state['ledger']], [('Cantina Fictícia Dois', 'project', 'Projeto a receber')])
        self.assertEqual((self.places(), self.last_reply()), ({**places, 'Cantina Fictícia Dois': ('hourly', 2500)},
                                                              'R$ 250,00 da Cantina Fictícia Dois: a receber registrado, e Cantina Fictícia Dois entrou no cadastro de clientes.'))
        self.assertEqual([p['category'] for p in state['workplaces'] if p['name'] == 'Cantina Fictícia Dois'], ['project'])
        # A descrição digitada pela pessoa não é trocada quando o tipo muda.
        self.walk(self.RECEIVED[:-1] + ['turno da noite'])
        typed = self.last_card()
        self.edit(typed, 0, income_category='salary', label=typed['label'])
        self.assertEqual((self.last_card()['label'], self.last_reply()), ('turno da noite', 'Resumo: Salário recebido · Bar Exemplo · R$ 180,00 · em 22/12 · “turno da noite”.'))

    def test_description_typed_for_an_expected_value_is_saved_as_a_note_and_undone_with_it(self):
        self.store.apply(self.store.proposal({'kind': 'pending', 'source': 'Bar Exemplo', 'amounts': ['250'], 'date': '2026-12-28', 'work_date': '2026-12-20',
                                              'label': 'Turno fictício antigo', 'income_category': 'freelance'}))
        entry = self.state()['ledger'][0]
        self.walk(['fazer um registro', 'Freelance', 'Bar Exemplo', 'Valor fixo por trabalho', 'Já recebi', '250', 'Hoje', 'pix do gerente'])
        card = self.last_card()
        self.assertEqual((card['kind'], card['entry_id'], card['notes'], card['guided']), ('receive', entry['id'], 'pix do gerente', True))
        self.assertEqual(self.last_reply(), 'Resumo: recebimento de R$ 250,00 de Bar Exemplo em 23/12, quitando o que já estava a receber. Observação: “pix do gerente”.')
        self.assertEqual(self.state()['ledger'][0]['notes'], '')
        applied = self.confirm(card)
        row = applied['body']['state']['ledger'][0]
        self.assertEqual((row['status'], row['received_on'], row['label'], row['notes']), ('received', TODAY, 'Turno fictício antigo', 'pix do gerente'))
        undone = self.request('/api/action', {'action': 'undo', 'event_id': applied['body']['event_id'], 'request_key': 'desfazer-observacao'})
        row = undone['body']['state']['ledger'][0]
        self.assertEqual((row['status'], row['label'], row['notes']), ('pending', 'Turno fictício antigo', ''))
        # Uma observação que já existia é mantida; a nova entra em outra linha.
        self.request('/api/action', {'action': 'notes', 'id': row['id'], 'revision': row['revision'], 'notes': 'combinado por mensagem', 'request_key': 'nota-antiga'})
        self.walk(['fazer um registro', 'Freelance', 'Bar Exemplo', 'Valor fixo por trabalho', 'Já recebi', '250', 'Hoje', 'pago em dinheiro'])
        self.assertEqual(self.confirm()['body']['state']['ledger'][0]['notes'], 'combinado por mensagem\npago em dinheiro')

    def test_future_work_chosen_for_today_is_written_as_scheduled(self):
        self.walk(['fazer um registro', 'Freelance', 'Bar Exemplo', 'Valor fixo por trabalho', 'Trabalho futuro combinado', '300', 'hoje', 'No dia do trabalho', 'Sem descrição'])
        self.assertEqual(self.last_reply(), 'Resumo: Freelance agendado · Bar Exemplo · R$ 300,00 · trabalho em 23/12 · pagamento previsto para 23/12.')
        state = self.confirm()['body']['state']
        self.assertEqual([(r['status'], r['work_on'], r['due_on'], r['label']) for r in state['ledger']], [('scheduled', TODAY, TODAY, 'Freelance agendado')])
        self.assertEqual(self.last_reply(), 'R$ 300,00 da Bar Exemplo: agendado registrado.')

    def test_another_company_with_a_similar_name_is_registered_as_new_only_when_the_person_says_so(self):
        places = self.places()
        self.walk(['fazer um registro', 'Freelance', 'Outra empresa', 'Bar Exemplo Centro'])
        self.assertEqual(self.last_reply(), 'Já existe “Bar Exemplo” no histórico. É ela ou uma empresa nova, “Bar Exemplo Centro”?')
        self.assertEqual([o['label'] for o in self.state()['chat_options']], ['Bar Exemplo', 'Empresa nova'])
        self.walk(['Empresa nova', 'Valor fixo por trabalho', 'Varia a cada trabalho', 'Já recebi', '120', 'Hoje', 'Sem descrição'])
        self.assertEqual(self.last_reply(), 'Resumo: Freelance recebido · Bar Exemplo Centro · R$ 120,00 · em 23/12 · local novo: valor a combinar.')
        self.assertEqual(self.places(), places)
        self.confirm()
        self.assertEqual(self.places(), {**places, 'Bar Exemplo Centro': ('fixed', 0)})
        self.assertEqual([r['source'] for r in self.state()['ledger']], ['Bar Exemplo Centro'])


class DayOpeningRouteTest(RouteCase):
    """Abertura do dia: uma vez por data (fuso de São Paulo) e por conta, com saudação pelo horário e sumiço depois de 10 horas."""

    def open_day(self, cookie=None):
        return self.request('/api/day-open', {}, cookie=cookie)

    def test_first_access_of_the_day_happens_once_per_account_even_from_a_second_device(self):
        before = {name: self.store.export()['tables'][name] for name in FINANCIAL_TABLES}
        with clock('2026-12-23T08:30'):
            first = self.open_day()
            self.assertEqual(first['status'], 200)
            body = first['body']
            self.assertEqual((body['ok'], body['first'], body['greeting'], body['options']), (True, True, 'Bom dia, Pessoa fictícia!', OPENING_BUTTONS))
            self.assertEqual(body['text'].split('\n')[0], 'Bom dia, Pessoa fictícia!')
            self.assertEqual(body['text'].split('\n')[-1], 'Vamos fazer algum registro hoje ou veio só conferir?')
            self.assertIn('R$ 3.000,00', body['text'])  # incentivo com os números reais da conta (meta do mês)
            state = self.state()
            self.assertEqual([(m['role'], m['text'], m.get('opening')) for m in state['messages']], [('assistant', body['text'], True)])
            self.assertEqual(state['chat_options'], OPENING_BUTTONS)
            # Segundo aparelho: outra sessão da mesma conta, no mesmo dia.
            login = self.request('/entrar', corpo(self.password), cookie='')
            other = SimpleCookie()
            other.load(login['headers']['Set-Cookie'])
            second = self.open_day(SESSION_COOKIE + '=' + other[SESSION_COOKIE].value)
            self.assertEqual(sem_estado(second['body']), {'ok': True, 'first': False})
            self.assertEqual(sem_estado(self.open_day()['body']), {'ok': True, 'first': False})
            self.assertEqual(len(self.state()['messages']), 1)
        with clock('2026-12-23T23:59'):
            self.assertEqual(sem_estado(self.open_day()['body']), {'ok': True, 'first': False})
        with self.store.connection() as db:
            saved = json.loads(db.execute("SELECT value FROM meta WHERE key='day_opening'").fetchone()['value'])
        self.assertEqual((saved['date'], saved['at']), ('2026-12-23', '2026-12-23T08:30:00-03:00'))
        with clock('2026-12-24T00:05'):  # virou o dia em São Paulo: nova abertura
            tomorrow = self.open_day()['body']
            self.assertEqual((tomorrow['first'], tomorrow['greeting']), (True, 'Bom dia, Pessoa fictícia!'))
            self.assertEqual(sem_estado(self.open_day()['body']), {'ok': True, 'first': False})
        self.assertEqual({name: self.store.export()['tables'][name] for name in FINANCIAL_TABLES}, before)
        self.assertEqual(len([m for m in self.store.export()['tables']['messages'] if str(m['request_key']).startswith('day-open:')]), 2)

    def test_each_account_has_its_own_first_access(self):
        with clock('2026-12-23T19:00'):
            self.assertTrue(self.open_day()['body']['first'])
            folder = tempfile.TemporaryDirectory()
            self.addCleanup(folder.cleanup)
            other = Store(folder.name, {**copy.deepcopy(CONFIG), 'owner': 'Outra conta'})
            opened = other.open_day(chat_rules.day_opening)
            self.assertEqual((opened['first'], opened['greeting']), (True, 'Boa noite, Outra conta!'))
            self.assertEqual(other.open_day(chat_rules.day_opening), {'first': False})
            self.assertEqual(sem_estado(self.open_day()['body']), {'ok': True, 'first': False})

    def test_visitor_cannot_open_the_day(self):
        with clock('2026-12-23T08:30'):
            self.assertEqual(self.open_day(cookie='')['status'], 401)
            self.assertEqual(self.state()['messages'], [])
            self.assertTrue(self.open_day()['body']['first'])  # a visita não consumiu a abertura da conta

    def test_the_three_buttons_register_browse_and_how_much_is_left(self):
        with clock('2026-12-23T14:00'):
            self.assertEqual(self.open_day()['body']['greeting'], 'Boa tarde, Pessoa fictícia!')
            gap = self.say('quanto falta?')
            self.assertEqual(sem_estado(gap['body']), {'ok': True, 'mode': 'rules'})  # responde e mantém o chat aberto
            self.assertIn('Meta de dezembro (só freelances): R$ 3.000,00.', self.last_reply())
            self.assertIn('Meta geral: faltam', self.last_reply())
            browse = self.say('só vim conferir')
            self.assertEqual(sem_estado(browse['body']), {'ok': True, 'mode': 'rules', 'close': True})  # agradece em uma frase e fecha
            self.assertEqual(self.last_reply(), 'Valeu por conferir, Pessoa fictícia! Para registrar algo, é só abrir o chat.')
            register = self.say('fazer um registro')
            self.assertEqual([o['label'] for o in register['body']['options']], ['Salário', 'Projeto', 'Freelance'])
            self.assertEqual(self.store.chat_draft()['step'], 'category')
        self.assertEqual((self.state()['ledger'], self.state()['pending_proposals']), ([], []))

    def test_opening_messages_show_for_ten_hours_and_the_rest_of_the_history_stays(self):
        with clock('2026-12-23T08:00'):
            self.open_day()
            self.say('recebi 180 do bar exemplo ontem')
            self.confirm()
            self.say('só vim conferir')
            self.say('quanto falta?')
            full = [m['text'] for m in self.state()['messages']]
            self.assertEqual(len(full), 8)
            self.assertEqual([bool(m.get('opening')) for m in self.state()['messages']], [True, False, False, False, True, True, False, False])
        with clock('2026-12-23T17:59'):
            self.assertEqual([m['text'] for m in self.state()['messages']], full)
        for stamp in ('2026-12-23T18:00', '2026-12-25T09:00'):
            with self.subTest(at=stamp), clock(stamp):
                state = self.state()
                self.assertEqual([m['text'] for m in state['messages']], [full[1], full[2], full[3], full[6], full[7]])
                self.assertEqual((full[1], full[6]), ('recebi 180 do bar exemplo ontem', 'quanto falta?'))  # lançamento e pergunta normal continuam
                self.assertEqual([(r['source'], r['amount_cents'], r['status']) for r in state['ledger']], [('Bar Exemplo', 18000, 'received')])
                self.assertEqual(state['messages'][1]['proposal']['status'], 'applied')
        self.assertEqual(len(self.store.export()['tables']['messages']), 8)  # nada é apagado do banco: só deixa de ser exibido

    def test_opening_buttons_stop_being_offered_when_the_opening_is_no_longer_the_last_message(self):
        with clock('2026-12-23T08:00'):
            self.open_day()
            self.assertEqual(self.state()['chat_options'], OPENING_BUTTONS)
        with clock('2026-12-23T18:30'):
            self.assertEqual((self.state()['messages'], self.state()['chat_options']), ([], []))  # a abertura expirou e os botões foram com ela
        with clock('2026-12-23T08:10'):
            self.say('oi')
            self.assertEqual([o['label'] for o in self.state()['chat_options']], ['Fazer um registro', 'Quanto falta?'])
            self.say('obrigado')
            self.assertEqual(self.state()['chat_options'], [])


class DayOpeningClockTest(StoreCase):
    def test_greeting_follows_the_three_bands_of_the_sao_paulo_clock(self):
        self.assertEqual(domain.now().tzinfo, domain.TZ)
        table = (('2026-12-01T00:00', 'Bom dia'), ('2026-12-02T11:59', 'Bom dia'), ('2026-12-03T12:00', 'Boa tarde'), ('2026-12-04T17:59', 'Boa tarde'),
                 ('2026-12-05T18:00', 'Boa noite'), ('2026-12-06T23:59', 'Boa noite'))
        for stamp, greeting in table:
            with self.subTest(at=stamp), clock(stamp):
                opened = self.store.open_day(chat_rules.day_opening)
                self.assertEqual((opened['first'], opened['greeting']), (True, greeting + ', Pessoa fictícia!'))
                self.assertEqual(self.store.snapshot()['messages'][-1]['text'], opened['text'])
                self.assertEqual(self.store.open_day(chat_rules.day_opening), {'first': False})

    def test_the_hour_comes_from_sao_paulo_not_from_the_server_clock(self):
        late_utc = datetime(2026, 12, 24, 1, 30, tzinfo=timezone.utc)  # 22h30 do dia 23 em São Paulo
        with patch.multiple('domain', now=lambda: late_utc.astimezone(domain.TZ), today=lambda: late_utc.astimezone(domain.TZ).date().isoformat()):
            opened = self.store.open_day(chat_rules.day_opening)
        self.assertEqual(opened['greeting'], 'Boa noite, Pessoa fictícia!')
        with self.store.connection() as db:
            self.assertEqual(json.loads(db.execute("SELECT value FROM meta WHERE key='day_opening'").fetchone()['value'])['date'], '2026-12-23')

    def test_corrupted_control_value_does_not_block_the_day(self):
        with self.store.connection() as db:
            db.execute("INSERT INTO meta VALUES('day_opening','{quebrado')")
            db.execute("INSERT INTO meta VALUES('chat_options','[1,2')")
        self.assertEqual(self.store.snapshot()['chat_options'], [])
        with clock('2026-12-23T09:00'):
            self.assertTrue(self.store.open_day(chat_rules.day_opening)['first'])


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


class GuidedTermsChangeRouteTest(RouteCase):
    """Issue #45, pela rota: a troca da forma escolhida no passo a passo é gravada na confirmação do cartão, numa transação só."""

    walk = GuidedReviewRouteTest.walk
    financial = GuidedReviewRouteTest.financial

    STEPS = ['fazer um registro', 'Freelance', 'Bar Exemplo', 'Por hora', '30', 'Trabalho feito, vão me pagar', '3', 'Ontem', 'Amanhã', 'Sem descrição']

    def bar(self):
        return [(p['mode'], p['amount_cents']) for p in self.store.snapshot()['workplaces'] if p['name'] == 'Bar Exemplo']

    def test_confirming_the_card_saves_the_entry_and_the_new_form_together(self):
        before = self.financial()
        self.walk(self.STEPS)
        card = self.last_card()
        self.assertEqual(card['workplace_change']['mode'], 'hourly')
        self.assertIn('muda a forma de pagamento de Bar Exemplo para por hora (R$ 30,00/h) daqui em diante', self.last_reply())
        self.assertEqual(self.financial(), before, 'nada muda antes da confirmação')
        self.assertEqual(self.confirm(card)['status'], 200)
        # 3h × R$ 30,00 = R$ 90,00, e o Bar Exemplo passa a cobrar por hora.
        self.assertEqual(self.bar(), [('hourly', 3000)])
        self.assertEqual([(r['source'], r['amount_cents'], r['status']) for r in self.store.snapshot()['ledger']], [('Bar Exemplo', 9000, 'pending')])
        self.assertEqual(self.confirm(card)['status'], 200)  # confirmar de novo não duplica nada
        self.assertEqual((len(self.store.snapshot()['ledger']), self.bar()), (1, [('hourly', 3000)]))

    def test_card_is_refused_whole_when_the_client_changed_in_another_tab(self):
        self.walk(self.STEPS)
        card = self.last_card()
        place = next(p for p in self.store.snapshot()['workplaces'] if p['name'] == 'Bar Exemplo')
        self.store.edit_workplace({'request_key': 'outra-aba', 'id': place['id'], 'mode': 'fixed', 'amount': '120', 'expected': {'mode': 'fixed', 'amount_cents': 10000}})
        refused = self.confirm(card)
        self.assertEqual(refused['status'], 400)
        self.assertEqual(refused['body']['error'], 'A forma de pagamento deste cliente mudou em outra ação. Atualize e confira antes de salvar.')
        self.assertEqual((self.bar(), self.store.snapshot()['ledger']), ([('fixed', 12000)], []))
