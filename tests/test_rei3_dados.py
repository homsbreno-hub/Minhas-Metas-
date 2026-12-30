"""Rei 3 (3.16.0, fatia S4): gravações e estado do servidor. Contrato em docs/rei3/contratos.md, seções 5, 7 e 10.

Pelas rotas de verdade (servidor da prévia numa porta livre, base temporária, só dados fictícios), com o relógio do domínio
fixado pelo teste (``self.clock``). Confere:
- cartão kind 'workplace' (pedido 5, D2, D3): conferências do formulário, Confirmar, Desfazer de 10 s (C5: entidades
  ``workplace_new``/``salary_new``, marca ``created_workplace_card:base:``), cadastro em uso, descartado e Corrigir;
- apelidos (D9): gravação só no Confirmar, ativo nunca sobrescrito, [Remover], reativação com ``history``, Desfazer do lançamento,
  Corrigir que troca a origem, duas gravações ao mesmo tempo;
- salário guardado (D3): [Editar] e [Remover] em Empresas e ajustes, recadastro;
- prazo do cliente novo no lançamento (D2);
- Visão atual (D4, C7, C9), rascunho pela metade (C3) e a frase extra ``rei_extra``.

As funções das outras fatias que ainda são stubs nesta branch (S1, S2 e S5) são trocadas, só nos testes, por versões de
referência escritas a partir do contrato (``Rei3Case.reference``). O que se testa aqui é o servidor: rotas, gravações e estado.
"""
import copy
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import uuid
from datetime import date, datetime, time, timedelta
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import chat_rules  # noqa: E402
import domain  # noqa: E402
import rei_events  # noqa: E402
import rei_initiatives  # noqa: E402
import rei_messages  # noqa: E402
import rei_names  # noqa: E402
import rei_state  # noqa: E402
import server  # noqa: E402
from operations import place_key  # noqa: E402

TZ = ZoneInfo('America/Sao_Paulo')
CONFIG = json.loads((ROOT / 'config.example.json').read_text())
DAY = '2027-01-12'  # terça-feira fictícia


# ------------------------------------------------------------------ versões de referência das outras fatias (só nos testes)
def ref_alias_ok(term):
    """rei_names.alias_ok (S2, seção 6.2): 3 letras ou mais, sem dígito, fora das reservadas."""
    clean = place_key(term)
    return len([c for c in clean if c.isalpha()]) >= 3 and not any(c.isdigit() for c in clean) and clean not in rei_names.RESERVED


def ref_asks_progress(text):
    """chat_rules.asks_progress (S1, seção 6.1), só para os testes."""
    clean = place_key(text)
    return 'quanto falta' in clean or ('meta' in clean and ('como' in clean or 'batida' in clean))


def ref_half_draft_text(draft, state):
    return 'Aquele lançamento ficou pela metade. Quer terminar?' if draft.get('amount') or draft.get('source') else None


def ref_resume_draft(draft, state):
    result = chat_rules._result('Qual a origem do pagamento?', draft={**draft, 'turns': draft.get('turns', 0) + 1}, intent='resume_draft')
    result['proposal'] = None
    return result


def ref_payday_items(state):
    """rei_initiatives.payday_items (S5, seção 4.1)."""
    return [row for row in state.get('ledger') or [] if row.get('status') == 'pending' and row.get('due_on') == state['date']
            and row.get('amount_cents', 0) > 0 and not row.get('checked_today')]


def _slot_at(day, slot):
    return datetime.combine(date.fromisoformat(day), time(int(slot)), tzinfo=TZ)


def ref_payday_schedule(day, opening_at, now, done_slots, has_items, reminders):
    """rei_initiatives.payday_schedule (S5, seção 4.2) em função pura."""
    slots = [(slot, _slot_at(day, slot)) for slot in rei_initiatives.PAYDAY_SLOTS]
    passed = [(slot, at) for slot, at in slots if now is not None and at <= now]
    slot, at = passed[-1] if passed else (None, None)
    live = reminders == 'all' and has_items and opening_at is not None
    due = bool(live and slot and at > opening_at and slot not in done_slots)
    upcoming = next(((s, t) for s, t in slots if now is not None and t > now and opening_at is not None and t > opening_at), (None, None)) if live else (None, None)
    return {'slot': slot, 'due': due, 'next_slot': upcoming[0], 'next_at': upcoming[1],
            'after_last': opening_at is not None and opening_at >= slots[-1][1]}


def ref_compose_payday(state, slot, carry=None):
    """rei_messages.compose_payday (S5, seção 4.4), simplificada: um botão por item, [Ainda não] e os de ``carry`` sem repetir."""
    items = ref_payday_items(state)
    if not items:
        return None
    lines = ' e '.join(f"{domain.brl(r['amount_cents'])} de {r['source']}" for r in items)
    options = [{'label': f"Recebi {domain.brl(r['amount_cents'])} · {r['source']}"[:40],
                'value': rei_messages.received_value(r, state['date'])} for r in items]
    options.append({'label': 'Ainda não', 'value': rei_messages.NOT_YET_VALUE})
    for option in carry or []:
        if option['value'] not in {o['value'] for o in options}:
            options.append(option)
    return {'reply': f'Hoje tem {len(items)} para receber: {lines}. Já caiu?', 'options': options[:8], 'entry_ids': [r['id'] for r in items]}


def ref_payday_buttons_valid(state, reminders):
    return list(state.get('chat_options') or []) if reminders == 'all' and ref_payday_items(state) else []


def ref_overview_receivables(state, month):
    return [{'entry_id': r['id'], 'label': 'Caiu!', 'value': 'recebi', 'aria': r['source']} for r in state.get('ledger') or []
            if r.get('status') == 'pending' and str(r.get('due_on') or '')[:7] == month][:5]


def ref_summary(payload):
    return f"Cadastro novo · {payload['name']}. Nenhum valor é lançado."


class Rei3Case(unittest.TestCase):
    """Base dos testes da S4 (sem testes próprios): servidor numa porta livre, relógio fixo e as referências das outras fatias."""

    reference = {
        (rei_names, 'alias_ok'): ref_alias_ok,
        (chat_rules, 'asks_progress'): ref_asks_progress,
        (chat_rules, 'half_draft_text'): ref_half_draft_text,
        (chat_rules, 'resume_draft'): ref_resume_draft,
        (rei_initiatives, 'payday_items'): ref_payday_items,
        (rei_initiatives, 'payday_schedule'): ref_payday_schedule,
        (rei_messages, 'compose_payday'): ref_compose_payday,
        (rei_messages, 'payday_buttons_valid'): ref_payday_buttons_valid,
        (rei_messages, 'overview_receivables'): ref_overview_receivables,
    }

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.clock = datetime.combine(date.fromisoformat(DAY), time(10, 0), tzinfo=TZ)
        for target, fake in (('domain.now', lambda: self.clock), ('domain.today', lambda: self.clock.date().isoformat()),
                             ('server.today', lambda: self.clock.date().isoformat())):
            patcher = patch(target, side_effect=fake)
            patcher.start()
            self.addCleanup(patcher.stop)
        for (module, name), fake in self.reference.items():
            patcher = patch.object(module, name, fake)
            patcher.start()
            self.addCleanup(patcher.stop)
        env = patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        for name in ('OPENAI_API_KEY', 'OPENAI_MODEL', 'META_AI_BACKEND'):
            os.environ.pop(name, None)
        config = copy.deepcopy(CONFIG)
        config.update(owner='Pessoa fictícia', seed=[], schedule=[], monthly_goals={DAY[:7]: 300000})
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
    def at(self, hour, minute=0, day=None):
        self.clock = datetime.combine(date.fromisoformat(day or self.clock.date().isoformat()), time(hour, minute), tzinfo=TZ)
        return self.clock

    def today(self):
        return self.clock.date().isoformat()

    def post(self, path, payload):
        request = urllib.request.Request(f'http://{self.host}{path}', data=json.dumps(payload).encode(), method='POST',
                                         headers={'Content-Type': 'application/json', 'X-Meta-Request': '1'})
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read())

    def ok(self, path, payload):
        status, body = self.post(path, payload)
        self.assertEqual(status, 200, body)
        return body

    def get(self, path):
        with urllib.request.urlopen(f'http://{self.host}{path}', timeout=60) as response:
            return json.loads(response.read())

    def state(self):
        return self.get('/api/state')

    def meta(self):
        with self.store.connection() as db:
            return {r['key']: r['value'] for r in db.execute('SELECT key,value FROM meta')}

    def meta_json(self, key):
        value = self.meta().get(key)
        return json.loads(value) if value is not None else None

    def table(self, name):
        with self.store.connection() as db:
            return [tuple(r) for r in db.execute(f'SELECT * FROM {name} ORDER BY rowid')]

    def propose(self, payload):
        return self.ok('/api/propose', {**payload, 'request_key': 'k-' + uuid.uuid4().hex})['id']

    def apply(self, ident, revision=0):
        return self.ok('/api/apply', {'id': ident, 'revision': revision})

    def launch(self, kind, cents, day=None, source='Clínica Sol', **extra):
        """Lançamento pelo painel (proposta + confirmação). Devolve o id do lançamento criado."""
        before = {r[0] for r in self.table('ledger')}
        self.apply(self.propose({'kind': kind, 'source': source, 'amounts': [f'{cents / 100:.2f}'], 'date': day or self.today(),
                                 'label': 'Plantão fictício', 'income_category': 'freelance', **extra}))
        return next(r[0] for r in self.table('ledger') if r[0] not in before)

    def chat_card(self, payload):
        """Cartão do Rei na conversa (mensagem do assistente sem chave de painel), como o chat grava: devolve o id da proposta."""
        ident = self.store.proposal(payload)
        self.store.message('user', 'mensagem fictícia')
        self.store.message('assistant', 'Confira o lançamento.', proposal_id=ident)
        return ident

    def undo(self, event_id):
        return self.post('/api/action', {'action': 'undo', 'event_id': event_id, 'request_key': 'undo-' + uuid.uuid4().hex})

    def workplace_names(self):
        return sorted(r['name'] for r in self.state()['workplaces'])


# ---------------------------------------------------------------------- cadastro pelo Rei (pedido 5)
class WorkplaceCardTest(Rei3Case):
    def card(self, **fields):
        return self.propose({'kind': 'workplace', 'category': 'freelance', 'name': 'Bar Exemplo Centro', 'mode': 'hourly', 'amount': '80',
                             'payment_days': 15, **fields})

    def test_confirm_creates_place_agreement_mark_and_event_and_no_entry(self):
        ledger = self.table('ledger')
        ident = self.card()
        self.assertEqual(self.workplace_names(), ['A+ Gastronomia', 'Clínica Sol', 'RT166'])  # nada antes do Confirmar
        body = self.apply(ident)
        self.assertIn('Bar Exemplo Centro entrou no cadastro de locais. Nenhum valor foi lançado.', body['message'])
        self.assertTrue(body['event_id'] and body['undo_until'])
        place = next(p for p in body['state']['workplaces'] if p['name'] == 'Bar Exemplo Centro')
        self.assertEqual((place['mode'], place['amount_cents'], place['category']), ('hourly', 8000, 'freelance'))
        self.assertEqual(self.table('ledger'), ledger)
        with self.store.connection() as db:
            agreement = db.execute('SELECT payment_days,notes FROM client_agreements WHERE workplace_id=?', (place['id'],)).fetchone()
            event = db.execute('SELECT entity,entity_id,request_key FROM action_events WHERE id=?', (body['event_id'],)).fetchone()
        self.assertEqual(tuple(agreement), (15, ''))
        self.assertEqual(tuple(event), ('workplace_new', place['id'], ident))
        mark = self.meta_json(rei_state.CREATED_CARD_PREFIX + ident)
        self.assertEqual({k: mark[k] for k in ('workplace_id', 'category', 'user')}, {'workplace_id': place['id'], 'category': 'freelance', 'user': None})
        # Confirmar de novo não cria outro cadastro.
        self.assertIn('já foi registrado', self.apply(ident)['message'])
        self.assertEqual(self.workplace_names().count('Bar Exemplo Centro'), 1)

    def test_project_fixed_varies_and_skipped_term(self):
        body = self.apply(self.card(category='project', name='Agência Teste', mode='fixed', amount='0', payment_days=None))
        self.assertIn('entrou no cadastro de clientes', body['message'])
        place = next(p for p in body['state']['workplaces'] if p['name'] == 'Agência Teste')
        self.assertEqual((place['mode'], place['amount_cents'], place['category']), ('fixed', 0, 'project'))
        with self.store.connection() as db:
            self.assertIsNone(db.execute('SELECT 1 FROM client_agreements WHERE workplace_id=?', (place['id'],)).fetchone())

    def test_form_checks(self):
        cases = [({'mode': 'hourly', 'amount': '0'}, 'Informe o valor da hora'),
                 ({'name': 'x' * 101}, 'até 100 caracteres'),
                 ({'name': '   '}, 'Informe o nome'),
                 ({'payment_days': 366}, 'de 0 a 365'),
                 ({'payment_days': True}, 'de 0 a 365'),
                 ({'mode': 'turno'}, 'por hora ou valor fixo'),
                 ({'category': 'outro'}, 'Freelance, Projeto ou Salário'),
                 ({'pay_day': 5}, 'só vale para salário'),
                 ({'commission': 11}, 'Confira os dados do cadastro'),
                 ({'name': 'clinica  SOL'}, 'Já existe um cadastro chamado “Clínica Sol”. Cada nome tem um tipo só; use outro nome.')]
        for fields, message in cases:
            with self.subTest(fields=fields):
                status, body = self.post('/api/propose', {'kind': 'workplace', 'category': 'freelance', 'name': 'Bar Exemplo Centro',
                                                          'mode': 'hourly', 'amount': '80', **fields, 'request_key': uuid.uuid4().hex})
                self.assertEqual(status, 400, body)
                self.assertIn(message, body['error'])
        self.assertEqual(self.table('proposals'), [])

    def test_name_taken_between_card_and_confirm_is_refused_and_nothing_is_written(self):
        ident = self.card()
        self.ok('/api/workplaces', {'name': 'BAR exemplo centro', 'mode': 'fixed', 'amount': '0', 'category': 'freelance'})
        before = {name: self.table(name) for name in ('workplaces', 'client_agreements', 'action_events')}
        status, body = self.post('/api/apply', {'id': ident, 'revision': 0})
        self.assertEqual(status, 400, body)
        self.assertIn('Cada nome tem um tipo só', body['error'])
        self.assertEqual({name: self.table(name) for name in before}, before)
        self.assertNotIn(rei_state.CREATED_CARD_PREFIX + ident, self.meta())

    def test_agreement_is_in_the_same_transaction(self):
        """Mutação "acordo fora da transação": uma falha depois do acordo (o evento do Desfazer) não deixa cadastro nem acordo."""
        ident = self.card()
        with self.store.connection() as db:  # a chave do evento já usada: a última gravação do Confirmar falha
            db.execute("INSERT INTO action_events VALUES('x',?,'details','y',NULL,'{}',0,'2027-01-01T00:00:00-03:00','2027-01-01T00:00:00-03:00',1)", (ident,))
        before = {name: self.table(name) for name in ('workplaces', 'client_agreements')}
        status, body = self.post('/api/apply', {'id': ident, 'revision': 0})
        self.assertEqual(status, 409, body)
        self.assertEqual({name: self.table(name) for name in before}, before)
        self.assertNotIn(rei_state.CREATED_CARD_PREFIX + ident, self.meta())

    def test_discarded_or_never_confirmed_card_writes_nothing(self):
        frozen = {name: self.table(name) for name in ('workplaces', 'client_agreements', 'action_events', 'ledger')}
        first, second = self.card(), self.card(name='Outro Bar Exemplo')
        self.ok('/api/discard', {'id': first})
        self.assertEqual({name: self.table(name) for name in frozen}, frozen)
        self.assertFalse(any(k.startswith(rei_state.CREATED_CARD_PREFIX) for k in self.meta()))
        status, body = self.post('/api/apply', {'id': first, 'revision': 0})
        self.assertEqual(status, 400, body)
        self.assertIn(second, {p['id'] for p in self.state()['pending_proposals']})

    def test_undo_removes_the_place_and_agreement_and_keeps_the_mark(self):
        ident = self.card()
        body = self.apply(ident)
        place = next(p['id'] for p in body['state']['workplaces'] if p['name'] == 'Bar Exemplo Centro')
        status, undone = self.undo(body['event_id'])
        self.assertEqual(status, 200, undone)
        self.assertEqual(undone.get('removed_workplace'), 'Bar Exemplo Centro')
        self.assertNotIn('Bar Exemplo Centro', self.workplace_names())
        with self.store.connection() as db:
            self.assertIsNone(db.execute('SELECT 1 FROM client_agreements WHERE workplace_id=?', (place,)).fetchone())
            self.assertEqual(db.execute('SELECT undone FROM action_events WHERE id=?', (body['event_id'],)).fetchone()[0], 1)
        self.assertIn(rei_state.CREATED_CARD_PREFIX + ident, self.meta())  # registro: fica
        status, again = self.undo(body['event_id'])
        self.assertEqual(status, 200, again)

    def test_undo_refuses_a_place_already_in_use(self):
        """Mutação "Desfazer remove cadastro em uso"."""
        uses = {
            'lançamento': lambda place: self.launch('payment', 5000, source='bar exemplo centro'),
            'agenda': lambda place: self.ok('/api/action', {'action': 'create', 'entity': 'agenda', 'date': '2027-01-20', 'state': 'possible',
                                                             'workplace_id': place, 'request_key': uuid.uuid4().hex}),
            'acordo': lambda place: self.ok('/api/client-agreement', {'id': place, 'payment_days': '3', 'notes': '', 'request_key': uuid.uuid4().hex,
                                                                      'expected': {'payment_days': 15, 'notes': ''}}),
        }
        for index, (name, use) in enumerate(uses.items()):
            with self.subTest(uso=name):
                label = f'Bar Exemplo {index}'
                body = self.apply(self.card(name=label))
                place = next(p['id'] for p in body['state']['workplaces'] if p['name'] == label)
                if name == 'lançamento':
                    self.launch('payment', 5000, source=label.lower())
                else:
                    use(place)
                frozen = {t: self.table(t) for t in ('workplaces', 'client_agreements')}
                status, refused = self.undo(body['event_id'])
                self.assertEqual(status, 400, refused)
                self.assertEqual(refused['error'], 'Esse cadastro já está em uso. Ajuste em Empresas e ajustes.')
                self.assertEqual({t: self.table(t) for t in frozen}, frozen)

    def test_undo_after_ten_seconds_is_refused(self):
        body = self.apply(self.card())
        with self.store.connection() as db:
            db.execute("UPDATE action_events SET undo_until='2000-01-01T00:00:00-03:00' WHERE id=?", (body['event_id'],))
        status, refused = self.undo(body['event_id'])
        self.assertEqual(status, 400, refused)
        self.assertIn('10 segundos', refused['error'])
        self.assertIn('Bar Exemplo Centro', self.workplace_names())

    def test_undo_uses_its_own_entity_never_workplace(self):
        """Mutação "Desfazer do cadastro usa a entidade 'workplace'": a troca da forma (entidade 'workplace') não tem desfazer."""
        body = self.apply(self.card())
        with self.store.connection() as db:
            self.assertEqual(db.execute('SELECT entity FROM action_events WHERE id=?', (body['event_id'],)).fetchone()[0], 'workplace_new')
            self.assertEqual(db.execute("SELECT COUNT(*) FROM action_events WHERE entity='workplace'").fetchone()[0], 0)

    def test_correct_the_card(self):
        ident = self.card()
        self.ok('/api/proposal-edit', {'id': ident, 'changes': {'amount': '90', 'payment_days': None, 'name': 'Bar Exemplo Sul'}, 'revision': 0})
        pending = next(p for p in self.state()['pending_proposals'] if p['id'] == ident)
        self.assertEqual((pending['name'], pending['amount'], pending['payment_days'], pending['revision']), ('Bar Exemplo Sul', '90.00', None, 1))
        self.ok('/api/proposal-edit', {'id': ident, 'changes': {'category': 'salary', 'amount': '3000', 'pay_day': 5}, 'revision': 1})
        pending = next(p for p in self.state()['pending_proposals'] if p['id'] == ident)
        self.assertEqual((pending['category'], pending['mode'], pending['pay_day'], pending['amount']), ('salary', None, 5, '3000.00'))
        for changes, message in (({'amounts': ['10']}, 'Campos de revisão inválidos'), ({'category': 'freelance'}, 'por hora ou valor fixo'),
                                 ({'name': 'Clínica Sol'}, 'Cada nome tem um tipo só')):
            with self.subTest(changes=changes):
                status, body = self.post('/api/proposal-edit', {'id': ident, 'changes': changes, 'revision': 2})
                self.assertEqual(status, 400, body)
                self.assertIn(message, body['error'])
        self.assertIn('Salário de Bar Exemplo Sul guardado: R$ 3.000,00 por mês, costuma cair no dia 5.', self.apply(ident, 2)['message'])

    def test_guided_card_message_follows_the_correction(self):
        with patch('rei_cadastro.summary', ref_summary):
            ident = self.store.proposal({'kind': 'workplace', 'category': 'freelance', 'name': 'Bar Exemplo', 'mode': 'fixed', 'amount': '0', 'guided': True})
            self.store.message('assistant', 'Cadastro novo · Bar Exemplo.', proposal_id=ident)
            self.store.edit_proposal(ident, {'name': 'Bar Exemplo Norte'}, 0)
        card = next(m for m in self.state()['messages'] if m.get('proposal_id') == ident)
        self.assertEqual(card['text'], 'Cadastro novo · Bar Exemplo Norte. Nenhum valor é lançado.')


# ---------------------------------------------------------------------- salário guardado (D3)
class SalarySourceTest(Rei3Case):
    def salary(self, name='Empresa Exemplo', amount='3000', pay_day=5):
        return self.apply(self.propose({'kind': 'workplace', 'category': 'salary', 'name': name, 'amount': amount, 'pay_day': pay_day}))

    def test_confirm_edit_remove_and_register_again(self):
        ledger, places = self.table('ledger'), self.table('workplaces')
        body = self.salary()
        self.assertEqual(self.table('ledger'), ledger)
        self.assertEqual(self.table('workplaces'), places)  # salário não vira cliente
        key = place_key('Empresa Exemplo')
        self.assertEqual(body['state']['salary_sources'], [{'key': key, 'name': 'Empresa Exemplo', 'amount_cents': 300000, 'pay_day': 5,
                                                            'created_at': self.meta_json(rei_state.SALARY_PREFIX + key)['created_at']}])
        status, refused = self.post('/api/propose', {'kind': 'workplace', 'category': 'salary', 'name': 'EMPRESA exemplo', 'amount': '1',
                                                     'request_key': uuid.uuid4().hex})
        self.assertEqual(status, 400, refused)
        self.assertIn('já está guardado', refused['error'])
        status, refused = self.post('/api/propose', {'kind': 'workplace', 'category': 'freelance', 'name': 'Empresa Exemplo', 'mode': 'fixed',
                                                     'amount': '0', 'request_key': uuid.uuid4().hex})
        self.assertEqual(status, 400, refused)
        self.assertIn('Cada nome tem um tipo só', refused['error'])
        edited = self.ok('/api/salary-source', {'action': 'edit', 'key': key, 'amount': '3200', 'pay_day': '10', 'request_key': uuid.uuid4().hex})
        self.assertEqual(edited['state']['salary_sources'][0]['amount_cents'], 320000)
        value = self.meta_json(rei_state.SALARY_PREFIX + key)
        self.assertEqual((value['pay_day'], [h['amount_cents'] for h in value['history']]), (10, [300000]))
        same = self.ok('/api/salary-source', {'action': 'edit', 'key': key, 'amount': '3200', 'pay_day': 10, 'request_key': uuid.uuid4().hex})
        self.assertFalse(same['changed'])
        self.assertEqual(len(self.meta_json(rei_state.SALARY_PREFIX + key)['history']), 1)
        removed = self.ok('/api/salary-source', {'action': 'remove', 'key': key, 'request_key': uuid.uuid4().hex})
        self.assertEqual(removed['state']['salary_sources'], [])
        self.assertTrue(self.meta_json(rei_state.SALARY_PREFIX + key)['removed_at'])
        status, refused = self.post('/api/salary-source', {'action': 'edit', 'key': key, 'amount': '1', 'request_key': uuid.uuid4().hex})
        self.assertEqual(status, 400, refused)
        again = self.salary(amount='0', pay_day=None)
        self.assertIn('valor que varia', again['message'])
        value = self.meta_json(rei_state.SALARY_PREFIX + key)
        self.assertEqual((value['amount_cents'], value['pay_day'], value['removed_at']), (None, None, None))
        self.assertEqual(len(value['history']), 2)
        self.assertTrue(value['history'][-1]['removed_at'])

    def test_checks_and_undo(self):
        for fields, message in (({'pay_day': 32}, 'de 1 a 31'), ({'pay_day': 0}, 'de 1 a 31'), ({'mode': 'hourly'}, 'só o valor do mês'),
                                ({'payment_days': 5}, 'só o valor do mês')):
            with self.subTest(fields=fields):
                status, body = self.post('/api/propose', {'kind': 'workplace', 'category': 'salary', 'name': 'Empresa Exemplo', 'amount': '3000',
                                                          **fields, 'request_key': uuid.uuid4().hex})
                self.assertEqual(status, 400, body)
                self.assertIn(message, body['error'])
        body = self.salary()
        key = rei_state.SALARY_PREFIX + place_key('Empresa Exemplo')
        status, undone = self.undo(body['event_id'])
        self.assertEqual(status, 200, undone)
        self.assertTrue(self.meta_json(key)['removed_at'])  # nunca DELETE
        self.assertEqual(self.state()['salary_sources'], [])
        for payload in ({'action': 'apagar', 'key': 'x'}, {'action': 'remove', 'key': ''}, {'action': 'remove', 'key': 'x', 'request_key': ''}):
            with self.subTest(payload=payload):
                status, body = self.post('/api/salary-source', {'request_key': uuid.uuid4().hex, **payload})
                self.assertEqual(status, 400, body)


# ---------------------------------------------------------------------- apelidos (D9)
class AliasTest(Rei3Case):
    def teach(self, term='clinica sl', target='Clínica Sol', amount='50.00', **extra):
        return self.propose({'kind': 'payment', 'source': target, 'workplace_id': self.sol, 'amounts': [amount], 'date': self.today(),
                             'label': 'Plantão fictício', 'income_category': 'freelance',
                             'alias': {'term': term, 'target': target, 'target_key': 'ignorado', 'workplace_id': self.sol}, **extra})

    def test_written_only_on_confirm_and_never_overwritten(self):
        ident = self.teach()
        self.assertEqual(self.state()['aliases'], [])
        state = self.apply(ident)['state']
        key = place_key('clinica sl')
        self.assertEqual([(a['key'], a['alias'], a['target'], a['target_key'], a['workplace_id']) for a in state['aliases']],
                         [(key, 'clinica sl', 'Clínica Sol', place_key('Clínica Sol'), self.sol)])
        value = self.meta_json(rei_state.ALIAS_PREFIX + key)
        self.assertEqual((value['proposal_id'], value['user'], value['removed_at'], value['history']), (ident, None, None, []))
        # Mutação "INSERT OR REPLACE no apelido": ensinar de novo um ativo não sobrescreve.
        self.ok('/api/workplaces', {'name': 'Clínica Sul', 'mode': 'fixed', 'amount': '0', 'category': 'freelance'})
        other = self.propose({'kind': 'payment', 'source': 'Clínica Sul', 'amounts': ['10.00'], 'date': self.today(), 'label': 'x',
                              'income_category': 'freelance', 'alias': {'term': 'Clinica SL', 'target': 'Clínica Sul'}})
        self.apply(other)
        self.assertEqual(self.meta_json(rei_state.ALIAS_PREFIX + key), value)

    def test_remove_route_and_teach_again(self):
        self.apply(self.teach())
        key = place_key('clinica sl')
        removed = self.ok('/api/rei-alias', {'key': key, 'request_key': uuid.uuid4().hex})
        self.assertEqual(removed['state']['aliases'], [])
        first = self.meta_json(rei_state.ALIAS_PREFIX + key)
        self.assertTrue(first['removed_at'])
        self.ok('/api/rei-alias', {'key': key, 'request_key': uuid.uuid4().hex})  # de novo: nada muda
        self.assertEqual(self.meta_json(rei_state.ALIAS_PREFIX + key), first)
        self.ok('/api/rei-alias', {'key': 'nao-existe', 'request_key': uuid.uuid4().hex})
        self.assertNotIn(rei_state.ALIAS_PREFIX + 'nao-existe', self.meta())
        self.apply(self.teach(amount='60.00'))
        value = self.meta_json(rei_state.ALIAS_PREFIX + key)
        self.assertIsNone(value['removed_at'])
        self.assertEqual([h['removed_at'] for h in value['history']], [first['removed_at']])
        self.assertEqual(len(self.state()['aliases']), 1)
        status, body = self.post('/api/rei-alias', {'key': key})
        self.assertEqual(status, 400, body)

    def test_undo_of_the_entry_removes_the_alias(self):
        body = self.apply(self.teach())
        status, undone = self.undo(body['event_id'])
        self.assertEqual(status, 200, undone)
        self.assertTrue(self.meta_json(rei_state.ALIAS_PREFIX + place_key('clinica sl'))['removed_at'])
        self.assertEqual(self.state()['aliases'], [])

    def test_correcting_the_source_drops_the_alias(self):
        """Mutação "Editar mantém o apelido"."""
        self.ok('/api/workplaces', {'name': 'Clínica Lua', 'mode': 'fixed', 'amount': '0', 'category': 'freelance'})
        ident = self.teach()
        self.ok('/api/proposal-edit', {'id': ident, 'changes': {'source': 'Clínica Lua'}, 'revision': 0})
        self.assertNotIn('alias', next(p for p in self.state()['pending_proposals'] if p['id'] == ident))
        self.apply(ident, 1)
        self.assertFalse(any(k.startswith(rei_state.ALIAS_PREFIX) for k in self.meta()))
        kept = self.teach(amount='70.00')
        self.ok('/api/proposal-edit', {'id': kept, 'changes': {'amounts': ['75.00']}, 'revision': 0})
        self.assertIn('alias', next(p for p in self.state()['pending_proposals'] if p['id'] == kept))

    def test_refused_terms_and_exact_names(self):
        for term in ('cs', 'sol2', 'hoje', 'Clínica Sol'):
            with self.subTest(term=term):
                status, body = self.post('/api/propose', {'kind': 'payment', 'source': 'Clínica Sol', 'amounts': ['5'], 'date': self.today(),
                                                          'label': 'x', 'income_category': 'freelance', 'request_key': uuid.uuid4().hex,
                                                          'alias': {'term': term, 'target': 'Clínica Sol'}})
                self.assertEqual(status, 400, body)
        status, body = self.post('/api/propose', {'kind': 'start', 'date': self.today(), 'start_time': '08:00', 'workplace_id': self.sol,
                                                  'request_key': uuid.uuid4().hex, 'alias': {'term': 'clinica sl', 'target': 'Clínica Sol'}})
        self.assertEqual(status, 400, body)
        # O termo que vira nome de um cadastro antes do Confirmar não vira apelido (o nome exato vence).
        ident = self.teach(term='Clínica Sol Norte')
        self.ok('/api/workplaces', {'name': 'clinica sol norte', 'mode': 'fixed', 'amount': '0', 'category': 'freelance'})
        self.apply(ident)
        self.assertEqual(self.state()['aliases'], [])

    def test_two_confirmations_at_the_same_time_write_one_alias(self):
        idents = [self.teach(amount=f'{10 + i}.00') for i in range(2)]
        results = []
        threads = [threading.Thread(target=lambda i=i: results.append(self.post('/api/apply', {'id': i, 'revision': 0}))) for i in idents]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(sorted(status for status, _ in results), [200, 200])
        rows = [k for k in self.meta() if k.startswith(rei_state.ALIAS_PREFIX)]
        self.assertEqual(rows, [rei_state.ALIAS_PREFIX + place_key('clinica sl')])
        self.assertIn(self.meta_json(rows[0])['proposal_id'], idents)

    def test_receive_card_teaches_too(self):
        entry = self.launch('pending', 20000)
        self.apply(self.propose({'kind': 'receive', 'entry_id': entry, 'date': self.today(), 'alias': {'term': 'clinica sl', 'target': 'Clínica Sol'}}))
        self.assertEqual([a['alias'] for a in self.state()['aliases']], ['clinica sl'])


# ---------------------------------------------------------------------- prazo do cliente novo no lançamento (D2)
class NewPlaceTermTest(Rei3Case):
    def test_term_goes_to_the_agreement_and_leaves_with_the_undo(self):
        ident = self.propose({'kind': 'pending', 'source': 'Padaria Nova Exemplo', 'amounts': ['40'], 'date': '2027-01-20', 'label': 'Freela',
                              'income_category': 'freelance', 'new_workplace': {'mode': 'fixed', 'amount': '0', 'payment_days': '8'}})
        body = self.apply(ident)
        place = next(p['id'] for p in body['state']['workplaces'] if p['name'] == 'Padaria Nova Exemplo')
        with self.store.connection() as db:
            self.assertEqual(db.execute('SELECT payment_days FROM client_agreements WHERE workplace_id=?', (place,)).fetchone()[0], 8)
        status, undone = self.undo(body['event_id'])
        self.assertEqual(status, 200, undone)
        with self.store.connection() as db:
            self.assertIsNone(db.execute('SELECT 1 FROM client_agreements WHERE workplace_id=?', (place,)).fetchone())
        self.assertNotIn('Padaria Nova Exemplo', self.workplace_names())
        status, body = self.post('/api/propose', {'kind': 'pending', 'source': 'Padaria Nova Exemplo', 'amounts': ['40'], 'date': '2027-01-20',
                                                  'label': 'x', 'income_category': 'freelance', 'request_key': uuid.uuid4().hex,
                                                  'new_workplace': {'mode': 'fixed', 'amount': '0', 'payment_days': 400}})
        self.assertEqual(status, 400, body)


# ---------------------------------------------------------------------- Visão atual (D4, C7, C9)
class OverviewTest(Rei3Case):
    def test_value_kinds_include_ticket_delete(self):
        """Mutação "ticket_delete fora da lista"."""
        self.assertEqual(rei_state.VALUE_KINDS, ('payment', 'pending', 'scheduled', 'receive', 'cancel_entry', 'tickets', 'ticket_delete', 'close'))

    def test_after_a_confirmed_card_with_the_month_of_the_entry(self):
        ident = self.chat_card({'kind': 'payment', 'source': 'Clínica Sol', 'amounts': ['200'], 'date': '2026-12-31', 'label': 'Freela',
                                'income_category': 'freelance'})
        self.assertIsNone(self.state()['rei']['overview'])  # cartão ainda esperando: sem Visão atual
        body = self.apply(ident)
        overview = body['state']['rei']['overview']
        card = next(m for m in body['state']['messages'] if m.get('proposal_id') == ident and not m.get('request_key'))
        self.assertEqual((overview['message_id'], overview['month'], overview['reason']), (card['id'], '2026-12', 'confirmed'))
        self.assertEqual(overview['receivables'], [])
        status, undone = self.undo(body['event_id'])
        self.assertEqual(status, 200, undone)
        self.assertIsNone(self.state()['rei']['overview'])  # desfeito: nada a mostrar

    def test_receivables_come_from_the_month(self):
        self.launch('pending', 15000, day='2027-01-25')
        ident = self.chat_card({'kind': 'pending', 'source': 'Clínica Sol', 'amounts': ['200'], 'date': '2027-01-20', 'label': 'Freela',
                                'income_category': 'freelance'})
        overview = self.apply(ident)['state']['rei']['overview']
        self.assertEqual(overview['month'], '2027-01')
        self.assertEqual(len(overview['receivables']), 2)

    def test_ticket_delete_card_shows_the_overview(self):
        """C9: o cancelamento de uma comanda mexe em valores (RT166, turno encerrado com comanda)."""
        with self.store.connection() as db:
            db.execute("INSERT INTO shifts VALUES('t1','2027-01-11T18:00:00-03:00','2027-01-11T23:00:00-03:00','closed','rt166','RT166',2200,0,11,NULL)")
            db.execute("INSERT INTO tickets VALUES('c1','t1',11000,NULL,'[]','2027-01-11T19:00:00-03:00')")
        ident = self.chat_card({'kind': 'ticket_delete', 'ticket_id': 'c1'})
        self.store.apply(ident)
        overview = self.state()['rei']['overview']
        self.assertIsNotNone(overview)
        self.assertEqual((overview['month'], overview['reason']), ('2027-01', 'confirmed'))

    def test_question_and_never_during_the_launch_questions(self):
        """Mutação "overview_message_id numa pergunta"."""
        self.store.message('user', 'quanto falta?')
        answer = self.store.message('assistant', 'Faltam R$ 3.000,00 para a meta de janeiro.')
        overview = self.state()['rei']['overview']
        self.assertEqual((overview['message_id'], overview['month'], overview['reason']), (answer, '2027-01', 'question'))
        self.store.message('user', 'lança 200 da clínica sol hoje')
        self.store.message('assistant', 'Recebido ou a receber?')
        self.assertIsNone(self.state()['rei']['overview'])
        # Pergunta de meta com o passo a passo em andamento: o lançamento vem primeiro, sem Visão atual.
        self.store.message('user', 'como estou na meta?')
        asked = self.store.message('assistant', 'Você está em 0% da meta.')
        self.store.set_chat_draft({'v': chat_rules.DRAFT_VERSION, 'day': self.today(), 'turns': 1, 'amount': 20000, 'asked_message_id': asked})
        self.assertTrue(self.state()['rei']['draft']['active'])
        self.assertIsNone(self.state()['rei']['overview'])

    def test_discarded_card_and_workplace_card_do_not_show(self):
        ident = self.chat_card({'kind': 'payment', 'source': 'Clínica Sol', 'amounts': ['200'], 'date': self.today(), 'label': 'Freela',
                                'income_category': 'freelance'})
        self.ok('/api/discard', {'id': ident})
        self.assertIsNone(self.state()['rei']['overview'])
        place = self.chat_card({'kind': 'workplace', 'category': 'freelance', 'name': 'Bar Exemplo', 'mode': 'fixed', 'amount': '0'})
        self.apply(place)
        self.assertIsNone(self.state()['rei']['overview'])


# ---------------------------------------------------------------------- rascunho pela metade (C3)
class HalfDraftTest(Rei3Case):
    def park(self, minutes=31, day=None):
        """Rascunho do passo a passo gravado ``minutes`` antes do relógio, com valor."""
        draft = {'v': chat_rules.DRAFT_VERSION, 'day': day or self.today(), 'turns': 1, 'intent': 'launch', 'amount': 20000, 'asked_message_id': 1}
        with self.store.connection() as db:
            for key, value in (('chat_draft', json.dumps(draft)), ('chat_draft_at', (self.clock - timedelta(minutes=minutes)).isoformat())):
                db.execute('INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value', (key, value))
        return draft

    def chat(self, text):
        return self.ok('/api/chat', {'text': text, 'request_key': uuid.uuid4().hex})

    def test_shown_only_when_parked_today(self):
        self.park(minutes=10)
        self.assertIsNone(self.state()['rei']['half_draft'])  # ainda vivo: é o passo a passo, não o aviso
        self.park(minutes=31)
        half = self.state()['rei']['half_draft']
        self.assertEqual(half['text'], 'Aquele lançamento ficou pela metade. Quer terminar?')
        self.assertEqual(half['since'], (self.clock - timedelta(minutes=31)).isoformat())
        frozen = (self.meta(), self.table('messages'))
        self.state()
        self.assertEqual((self.meta(), self.table('messages')), frozen)  # nada é gravado pelo aviso
        self.at(0, 10, '2027-01-13')
        self.assertIsNone(self.state()['rei']['half_draft'])  # some à meia-noite

    def test_resume_drop_and_nothing_to_resume(self):
        self.park()
        body = self.chat(chat_rules.RESUME_VALUE)
        self.assertEqual(body['state']['messages'][-1]['text'], 'Qual a origem do pagamento?')
        self.assertTrue(body['state']['rei']['draft']['active'])
        self.assertEqual(self.meta()['chat_draft_at'], self.clock.isoformat())
        self.assertIsNone(body['state']['rei']['half_draft'])
        self.park()
        body = self.chat(chat_rules.DROP_HALF_VALUE)
        self.assertEqual(body['state']['messages'][-1]['text'], server.HALF_DRAFT_DROPPED)
        self.assertNotIn('chat_draft', self.meta())
        body = self.chat(chat_rules.DROP_HALF_VALUE)
        self.assertEqual(body['state']['messages'][-1]['text'], server.NO_HALF_DRAFT)
        body = self.chat(chat_rules.RESUME_VALUE)
        self.assertEqual(body['state']['messages'][-1]['text'], server.NO_HALF_DRAFT)


# ---------------------------------------------------------------------- local sem trabalho recente (A7): marcas recentes
class IdlePlaceMarkTest(Rei3Case):
    def test_place_key_in_the_opening_mark_and_recent_keys(self):
        seen = []

        def compose_day(state, hour, reminders='all', recent_place_keys=()):
            seen.append(tuple(recent_place_keys))
            return {'greeting': 'Bom dia', 'reply': 'Bom dia, Pessoa fictícia!', 'options': [],
                    'initiative': {'kind': 'opening', 'reminder_kind': 'idle_place', 'place_key': 'Clínica  Sol'}}

        with patch.object(rei_messages, 'compose_day', compose_day), patch.object(rei_state, 'REMINDER_KINDS', ('receivable', 'missing_shift', 'idle_place')):
            self.ok('/api/day-open', {})
            mark = self.meta_json(rei_state.INITIATIVE_PREFIX + DAY)
            self.assertEqual((mark['reminder_kind'], mark['place_key']), ('idle_place', 'clinica sol'))
            self.at(8, 0, '2027-01-13')
            self.ok('/api/day-open', {})
            self.at(8, 0, '2027-01-20')
            self.ok('/api/day-open', {})
        self.assertEqual(seen, [(), ('clinica sol',), ('clinica sol',)])
        self.assertEqual(self.store.recent_place_keys('2027-01-21'), ('clinica sol',))
        self.assertEqual(self.store.recent_place_keys('2027-01-28'), ())

    def test_compose_day_without_the_new_parameter_still_works(self):
        calls = []
        with patch.object(rei_messages, 'compose_day', lambda state, hour, reminders='all': calls.append(reminders) or
                          {'greeting': 'Bom dia', 'reply': 'Bom dia!', 'options': [], 'initiative': {'kind': 'opening', 'reminder_kind': None}}):
            self.assertTrue(self.ok('/api/day-open', {})['first'])
        self.assertEqual(calls, ['all'])
        self.assertNotIn('place_key', self.meta_json(rei_state.INITIATIVE_PREFIX + DAY))


# ---------------------------------------------------------------------- frase extra (seção 7.3)
class ExtraTest(Rei3Case):
    def test_rei_extra_goes_next_to_celebrate(self):
        original = rei_events.RouteWatch.settle

        def settle(watch, store, state, request=None, moment=None):
            found = original(watch, store, state, request, moment)
            watch.extra = {'kind': 'first_place', 'text': 'Primeiro trabalho na Clínica Sol registrado.'}
            return found

        with patch.object(rei_events.RouteWatch, 'settle', settle):
            body = self.apply(self.propose({'kind': 'payment', 'source': 'Clínica Sol', 'amounts': ['20'], 'date': self.today(),
                                            'label': 'x', 'income_category': 'freelance'}))
        self.assertEqual(body['rei_extra'], {'kind': 'first_place', 'text': 'Primeiro trabalho na Clínica Sol registrado.'})
        self.assertNotIn('celebrate', body)
        body = self.apply(self.propose({'kind': 'payment', 'source': 'Clínica Sol', 'amounts': ['21'], 'date': self.today(),
                                        'label': 'x', 'income_category': 'freelance'}))
        self.assertNotIn('rei_extra', body)

    def test_corrigir_text(self):
        self.ok('/api/workplaces', {'name': 'Plantão Norte', 'mode': 'hourly', 'amount': '50', 'category': 'freelance'})
        ident = self.propose({'kind': 'payment', 'source': 'Plantão Norte', 'hours': '2', 'amounts': ['100'], 'date': self.today(),
                              'label': 'x', 'income_category': 'freelance'})
        status, body = self.post('/api/apply', {'id': ident, 'revision': 0, 'amounts': ['90']})
        self.assertEqual(status, 400, body)
        self.assertIn('toque em Corrigir no cartão', body['error'])
        self.assertNotIn('Editar', body['error'])


if __name__ == '__main__':
    unittest.main()
