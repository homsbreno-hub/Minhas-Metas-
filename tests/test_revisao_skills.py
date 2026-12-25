"""Achados das skills sobre a 3.4.0: IA que recusa uma resposta, chat reenviado, chave de ação antiga, banco de sessões
ocupado e recebimento adiantado pelo chat.

Banco temporário, dados fictícios e nenhuma chamada de rede.
"""
import io
import json
import os
import sqlite3
import threading
import time
import unittest
import urllib.error
from types import SimpleNamespace
from unittest.mock import patch

import server
from ai_agent import PROPERTIES, AnswerRefused
from cloud_app import AUTH_BUSY, CloudAuth
from operations import REUSED_KEY, ActionValidationError
import domain
import test_chat_flow as flow  # o módulo, não as classes: classes de teste importadas rodariam de novo aqui

TODAY = flow.TODAY


def ai_answer(**fields):
    """Resposta da IA no formato do esquema: todos os campos presentes, nulos quando não vêm."""
    answer = {key: None for key in PROPERTIES}
    answer.update(amounts=[], ticket_refs=[], reply='Resposta fictícia da IA.', kind='none')
    answer.update(fields)
    return answer


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def openai_reply(answer):
    body = {'output': [{'type': 'message', 'content': [{'type': 'output_text', 'text': json.dumps(answer)}]}]}
    return lambda request, timeout=None: FakeResponse(json.dumps(body).encode())


# Mensagem que as regras não entendem e que por isso vai à IA.
UNKNOWN = 'me ajuda com aquele pix do evento da firma'
# A IA entende um valor a receber, mas não diz a data: a conferência recusa e pede a data.
MISSING_DATE = ai_answer(kind='pending', source='Bar Exemplo', amounts=['180'], income_category='freelance', reply='Vou registrar.')


class AIRefusedAnswerTest(flow.StoreCase):
    """Achado 2 e pendência 5: resposta da IA recusada na conferência não é falha da IA."""

    def setUp(self):
        super().setUp()
        os.environ.update(OPENAI_API_KEY='chave-ficticia', OPENAI_MODEL='modelo-ficticio')

    def ask(self, agent, photos=()):
        return server.ask_model(UNKNOWN, self.store.snapshot(), list(photos), self.store, agent, None)

    def test_openai_question_reaches_the_person_and_the_ai_is_not_marked_as_failed(self):
        agent = SimpleNamespace(available=False, mode='cloud', last_success=None, failed=True)  # falha anterior: a resposta limpa
        with patch('server.urllib.request.urlopen', openai_reply(MISSING_DATE)):
            reply, proposal, mode, draft = self.ask(agent)
        self.assertEqual((reply, proposal, mode, draft), ('Falta a data do lançamento. Informe a data de recebimento ou do turno.', None, 'openai', None))
        self.assertNotIn(server.AI_FAILED_NOTE, reply)
        self.assertFalse(agent.failed)
        self.assertIsNotNone(agent.last_success)

    def test_local_agent_question_reaches_the_person_and_the_ai_is_not_marked_as_failed(self):
        agent = SimpleNamespace(available=True, mode='auto', last_success='2026-12-23T10:00:00-03:00', failed=False,
                                ask=lambda prompt, paths, store: ai_answer(kind='payment', amounts=['180'], date=TODAY, income_category='freelance'))
        reply, proposal, mode, _ = self.ask(agent)
        self.assertEqual((reply, proposal, mode), ('Informe a origem desse valor.', None, 'codex'))
        self.assertFalse(agent.failed)

    def test_transport_failure_still_falls_back_to_the_rules_and_marks_the_failure(self):
        agent = SimpleNamespace(available=False, mode='cloud', last_success=None, failed=False)
        with patch('server.urllib.request.urlopen', side_effect=urllib.error.URLError('sem rede no teste')):
            reply, proposal, mode, _ = self.ask(agent)
        self.assertTrue(reply.startswith(server.AI_FAILED_NOTE), reply)
        self.assertEqual((proposal, mode), (None, 'rules'))
        self.assertTrue(agent.failed)

    def test_with_photos_the_refusal_still_reaches_the_screen_as_a_plain_error(self):
        agent = SimpleNamespace(available=False, mode='cloud', last_success=None, failed=False)
        photo = 'c' * 32
        (self.store.folder / 'photos').mkdir(exist_ok=True)
        (self.store.folder / 'photos' / (photo + '.png')).write_bytes(b'\x89PNG\r\n\x1a\n' + b'0' * 30)
        with self.store.connection() as db:
            db.execute('INSERT INTO photos VALUES(?,?,?,?,?)', (photo, 'hash-ficticio-2', photo + '.png', 'image/png', TODAY + 'T10:00:00-03:00'))
        with patch('server.urllib.request.urlopen', openai_reply(MISSING_DATE)):
            with self.assertRaises(ValueError) as caught:
                self.ask(agent, [photo])
        # ValueError comum (não a subclasse): a hospedagem só mostra na tela o texto de um ValueError comum.
        self.assertIs(type(caught.exception), ValueError)
        self.assertEqual(str(caught.exception), 'Falta a data do lançamento. Informe a data de recebimento ou do turno.')
        self.assertFalse(agent.failed)
        self.assertTrue(issubclass(AnswerRefused, ValueError))


class AIRefusedAnswerRouteTest(flow.RouteCase):
    """Pela rota da hospedagem: a pergunta da IA entra na conversa e o estado da IA continua conectado."""

    def test_question_is_saved_in_the_conversation_and_the_status_is_not_error(self):
        os.environ.update(OPENAI_API_KEY='chave-ficticia', OPENAI_MODEL='modelo-ficticio')
        with patch('server.urllib.request.urlopen', openai_reply(MISSING_DATE)):
            sent = self.say(UNKNOWN)
        self.assertEqual((sent['status'], sent['body']['mode']), (200, 'openai'))
        state = self.state()
        self.assertEqual(state['messages'][-1]['text'], 'Falta a data do lançamento. Informe a data de recebimento ou do turno.')
        self.assertEqual((state['ai_status'], state['ai_connected']), ('connected', True))
        self.assertEqual(state['pending_proposals'], [])


class ChatResendWithoutWaitingTest(flow.RouteCase):
    """Achado 3: o reenvio de uma mensagem ainda em processamento responde na hora, sem prender o chat do processo."""

    def reserve_elsewhere(self, key):
        with self.store.connection() as db:  # reserva recente de "outro processo", que ainda não respondeu
            db.execute('INSERT INTO meta VALUES(?,?)', ('chat_request:' + key, domain.now().isoformat()))

    def test_busy_resend_answers_at_once_and_other_messages_are_not_held(self):
        self.reserve_elsewhere('em-andamento')
        started = time.monotonic()
        busy = self.say('recebi 150 do Bar Exemplo hoje', key='em-andamento')
        self.assertLess(time.monotonic() - started, 2)
        self.assertEqual((busy['status'], busy['body']), (409, {'error': server.CHAT_BUSY}))
        started = time.monotonic()
        other = self.say('quanto falta?', key='outra-mensagem')
        self.assertLess(time.monotonic() - started, 2)
        self.assertEqual(other['status'], 200)
        self.assertEqual([m['text'] for m in self.state()['messages'] if m['role'] == 'user'], ['quanto falta?'])
        with self.store.connection() as db:  # a reserva do outro processo continua dele
            self.assertIsNotNone(db.execute("SELECT 1 FROM meta WHERE key='chat_request:em-andamento'").fetchone())

    def test_resend_in_the_same_process_does_not_wait_for_the_lock(self):
        original, entered, release, results = server.ask_model, threading.Event(), threading.Event(), []

        def slow(*args, **kwargs):
            entered.set()
            release.wait(5)  # a primeira resposta segura a trava do chat deste processo
            return original(*args, **kwargs)

        payload = {'text': 'recebi 150 do Bar Exemplo hoje', 'photo_ids': [], 'request_key': 'mesmo-processo'}
        with patch('server.ask_model', side_effect=slow):
            first = threading.Thread(target=lambda: results.append(self.request('/api/chat', payload)))
            first.start()
            self.assertTrue(entered.wait(5))
            started = time.monotonic()
            busy = self.request('/api/chat', payload)
            waited = time.monotonic() - started
            release.set()
            first.join(5)
        self.assertLess(waited, 1)
        self.assertEqual((busy['status'], busy['body']), (409, {'error': server.CHAT_BUSY}))
        self.assertEqual(results[0]['status'], 200)
        self.assertEqual(self.request('/api/chat', payload)['body'], {'ok': True, 'repeated': True})
        self.assertEqual(len(self.state()['pending_proposals']), 1)

    def test_resend_after_the_answer_is_a_repetition(self):
        self.assertEqual(self.say('recebi 150 do Bar Exemplo hoje', key='mesma')['status'], 200)
        self.assertEqual(self.say('recebi 150 do Bar Exemplo hoje', key='mesma')['body'], {'ok': True, 'repeated': True})
        self.assertEqual(len(self.state()['pending_proposals']), 1)


class LegacyActionKeyTest(flow.StoreCase):
    """Achado 4: ação aplicada pela versão anterior (sem a impressão do pedido) e reenviada pela aba aberta no deploy."""

    def setUp(self):
        super().setUp()
        self.add('pending', 'Bar Exemplo', '200', '2026-12-28')
        self.row = self.store.snapshot()['ledger'][0]

    def receive(self, key='3f2b8c1e-0000-4000-8000-00000000abcd', **extra):
        return self.store.command({'action': 'receive', 'id': self.row['id'], 'revision': self.row['revision'], 'request_key': key, **extra})

    def forget_fingerprint(self, key):
        with self.store.connection() as db:  # como um evento gravado antes da 3.4.0
            db.execute('DELETE FROM meta WHERE key=?', ('action_request:' + key,))

    def test_resend_of_an_action_applied_before_the_deploy_is_a_repetition(self):
        first = self.receive()
        self.forget_fingerprint('3f2b8c1e-0000-4000-8000-00000000abcd')
        again = self.receive()
        self.assertEqual((again['repeated'], again['event_id']), (True, first['event_id']))
        ledger = self.store.snapshot()['ledger']
        self.assertEqual([(r['status'], r['amount_cents']) for r in ledger], [('received', 20000)])

    def test_old_key_for_another_entry_or_a_system_key_is_still_refused(self):
        self.receive()
        self.forget_fingerprint('3f2b8c1e-0000-4000-8000-00000000abcd')
        self.add('pending', 'Bar Exemplo', '90', '2026-12-29')
        other = next(r for r in self.store.snapshot()['ledger'] if r['amount_cents'] == 9000)
        with self.assertRaisesRegex(ActionValidationError, REUSED_KEY):
            self.store.command({'action': 'receive', 'id': other['id'], 'revision': other['revision'], 'request_key': '3f2b8c1e-0000-4000-8000-00000000abcd'})
        with self.store.connection() as db:
            proposal_key = db.execute("SELECT request_key FROM action_events WHERE request_key NOT LIKE '%-%'").fetchone()[0]
        with self.assertRaisesRegex(ActionValidationError, REUSED_KEY):
            self.store.command({'action': 'notes', 'id': self.row['id'], 'revision': 1, 'notes': 'x', 'request_key': proposal_key})


class SessionDatabaseBusyTest(flow.RouteCase):
    """Achado 6: banco de sessões travado não manda o dono para a tela de senha nem recusa o envio por falta de login."""

    def test_data_and_changes_answer_try_again_while_pages_stay_available(self):
        with patch.object(CloudAuth, 'valid', side_effect=sqlite3.OperationalError('database is locked')):
            state = self.request('/api/state')
            edit = self.request('/api/proposal-edit', {'id': 'qualquer', 'changes': {}})
            chat = self.say('quanto falta?')
            page = self.request('/')
            health = self.request('/health')
        for result in (state, edit, chat):
            self.assertEqual((result['status'], result['body']), (503, {'error': AUTH_BUSY}))
        self.assertEqual(page['status'], 200)
        self.assertEqual(health['status'], 200)
        self.assertEqual(self.state()['messages'], [])  # nada foi gravado
        self.assertEqual(self.request('/api/state')['status'], 200)  # banco livre de novo: tudo volta ao normal

    def request(self, path, payload=None, cookie=None):
        if path == '/':  # a página é HTML, não JSON
            body, result = b'', {}
            env = {'PATH_INFO': '/', 'REQUEST_METHOD': 'GET', 'HTTP_HOST': 'example.test', 'wsgi.url_scheme': 'https',
                   'HTTP_COOKIE': self.cookie, 'wsgi.input': io.BytesIO(body), 'REMOTE_ADDR': '127.0.0.1'}
            b''.join(self.app(env, lambda status, headers: result.update(status=int(status.split()[0]))))
            return result
        return super().request(path, payload, cookie)


class EarlyPaymentThroughChatTest(flow.ChatAndAgendaReviewRouteTest):
    """Pendência 3: recebimento adiantado pelo chat para trabalho futuro ou com o dia dito errado."""

    def test_payment_for_a_future_job_on_the_agenda_links_it_as_paid_before(self):
        job = self.book(date='2026-12-28')  # agenda confirmada, ainda sem valor lançado
        self.say('recebi 120 do Bar Exemplo hoje pelo freela do dia 28/12')
        card = self.last_card()
        self.assertEqual((card['kind'], card.get('work_date')), ('payment', '2026-12-28'), card)
        self.assertIn('Fica ligado ao trabalho de 28/12 da agenda, como pago antes.', self.last_reply())
        state = self.confirm(card)['body']['state']
        entry = state['ledger'][0]
        self.assertEqual((entry['status'], entry['amount_cents'], entry['work_on']), ('received', 12000, '2026-12-28'))
        self.assertEqual(self.jobs(state), [('worked', entry['id'], True)])  # pago antes: o turno do dia 28 ainda é esperado
        # Repetir o recebimento desse trabalho já pago antes: o cartão avisa e a confirmação pergunta "É o mesmo trabalho?" (issue
        # #58); "Sim" não cria outro valor (R$ 120 recebidos, uma vez).
        self.say('recebi 120 do Bar Exemplo hoje pelo freela do dia 28/12')
        self.assertIn('Já existe R$ 120,00 de Bar Exemplo (recebido) para o trabalho de 28/12.', self.last_reply())
        done, _ = self.answered(self.last_card(), True)
        self.assertEqual(done['status'], 200, done['body'])
        self.assertEqual([(r['status'], r['amount_cents']) for r in self.state()['ledger']], [('received', 12000)])

    def test_payment_for_a_future_day_without_agenda_keeps_the_work_day(self):
        # Variante 1 da #58 (revisão do PR #47): sem agenda, o pagamento antecipado leva o dia do trabalho, para o turno desse dia
        # perguntar se é o mesmo trabalho em vez de contar o valor de novo.
        self.say('recebi 120 do Bar Exemplo hoje pelo freela do dia 28/12')
        card = self.last_card()
        self.assertEqual((card['kind'], card['work_date']), ('payment', '2026-12-28'))
        self.assertNotIn('Fica ligado', self.last_reply())

    def test_day_said_wrong_near_the_scheduled_job_warns_how_to_settle_it(self):
        job = self.book(amount='100', payment_date='2026-12-30', date='2026-12-28')
        self.say('recebi 120 do Bar Exemplo hoje pelo freela do dia 27/12')
        self.assertEqual(self.last_card()['kind'], 'payment')
        self.assertIn('Atenção: há R$ 100,00 agendado de Bar Exemplo com trabalho em 28/12, não em 27/12. Se este recebimento for desse trabalho, '
                      'descarte este cartão e escreva “recebi R$ 120,00 de Bar Exemplo pelo freela do dia 28/12”.', self.last_reply())
        self.request('/api/discard', {'id': self.last_card()['id']})
        self.say('recebi R$ 120,00 de Bar Exemplo pelo freela do dia 28/12')
        self.assertEqual((self.last_card()['kind'], self.last_card()['work_date']), ('payment', '2026-12-28'))
        self.assertEqual(self.confirm()['body']['question']['entry_id'], job['entry_id'])  # a confirmação pergunta sobre esse trabalho

    def test_open_job_far_from_the_day_said_gets_no_warning(self):
        self.book(amount='100', payment_date='2026-12-30', date='2026-12-28')
        self.say('recebi 120 do Bar Exemplo hoje pelo freela do dia 20/12')
        self.assertNotIn('Atenção', self.last_reply())


for name in [n for n in vars(flow.ChatAndAgendaReviewRouteTest) if n.startswith('test_')]:
    setattr(EarlyPaymentThroughChatTest, name, None)  # só os testes desta classe; os herdados já rodam no módulo original


if __name__ == '__main__':
    unittest.main()
