"""Rei 3 (3.16.0), fatia S5: frase extra da escrita (A8, D10, C8; docs/rei3/contratos.md, seções 5.1 e 6.8).

Pelo retrato oficial (``Store`` numa base temporária, dia fixo, dados fictícios) e pelo mesmo gancho das rotas
(``rei_events.watch_route`` + ``RouteWatch.settle``): recorde do mês (com a marca ``rei_record:base:<AAAA-MM>``), primeiro
trabalho num local e volta depois de um tempo parado. No máximo uma frase por escrita; a tela da meta continua e vem primeiro.
"""
import copy
import json
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

import rei_events
import rei_voice
import rei_state
from domain import Store

ROOT = Path(__file__).resolve().parents[1]
CONFIG = json.loads((ROOT / 'config.example.json').read_text())
CONFIG.update(owner='Pessoa fictícia', seed=[], schedule=[], goal_start='2026-08-01', goal_deadline='2027-06-30',
              monthly_goals={'2027-01': 100000})
TODAY = '2027-01-20'
MOMENT = '2027-01-20T15:00:00-03:00'
RECORD_KEY = 'rei_record:base:2027-01'


class ExtraCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(self.tmp.name, copy.deepcopy(CONFIG))
        clock = patch('domain.today', return_value=TODAY)
        clock.start()
        self.addCleanup(clock.stop)

    def propose(self, kind, cents, day, source, category='freelance', work=None):
        payload = {'kind': kind, 'source': source, 'label': 'Trabalho fictício', 'date': day, 'amounts': [f'{cents / 100:.2f}'],
                   'income_category': category, 'request_key': 'teste-' + uuid.uuid4().hex}
        if work:
            payload['work_date'] = work
        return self.store.proposal(payload)

    def add(self, kind, cents, day, source='Clínica Sol', category='freelance', work=None):
        """Escrita sem observar (histórico)."""
        self.store.apply(self.propose(kind, cents, day, source, category, work))

    def watched(self, kind, cents, day, source='Clínica Sol', category='freelance', work=None, ident=None):
        """Escrita pelo gancho da rota /api/apply: devolve (RouteWatch, id da proposta)."""
        ident = ident or self.propose(kind, cents, day, source, category, work)
        with rei_events.watch_route(self.store, '/api/apply', {'id': ident}, TODAY) as watching:
            self.store.apply(ident)
            watching.settle(self.store, self.store.snapshot(), moment=MOMENT)
        return watching, ident

    def repeat(self, ident):
        """Repetição idempotente do mesmo pedido (resposta perdida): nada muda no banco; o gancho roda de novo."""
        with rei_events.watch_route(self.store, '/api/apply', {'id': ident}, TODAY) as watching:
            watching.settle(self.store, self.store.snapshot(), moment=MOMENT)
        return watching

    def history(self, months=('2026-09', '2026-10', '2026-11', '2026-12'), cents=(50000, 60000, 70000, 80000)):
        for month, value in zip(months, cents):
            self.add('payment', value, month + '-10', work=month + '-08')

    def meta(self):
        with self.store.connection() as db:
            return {r['key']: r['value'] for r in db.execute('SELECT key,value FROM meta')}

    def undo(self, ident):
        with self.store.connection() as db:
            event = db.execute("SELECT id FROM action_events WHERE request_key=?", (ident,)).fetchone()
        self.store.command({'action': 'undo', 'event_id': event['id'], 'request_key': 'desfazer-' + uuid.uuid4().hex})


class RecordTest(ExtraCase):
    def test_write_that_passes_the_best_month_says_it_once_and_keeps_the_mark(self):
        self.history()
        self.add('payment', 50000, '2027-01-05', work='2027-01-04')
        keys = set(self.meta())
        watching, ident = self.watched('payment', 40000, TODAY, work='2027-01-19')
        text = 'Recorde: R$ 900,00 recebidos em freela este mês, o maior até hoje.'
        self.assertEqual(watching.extra, {'kind': 'record', 'text': text})
        self.assertIsNone(watching.result, 'a meta do mês (R$ 1.000,00) ainda não foi batida')
        mark = json.loads(self.meta()[RECORD_KEY])
        entry = self.store.snapshot()['ledger'][0]
        self.assertEqual(mark, {'request_key': 'apply:' + ident, 'text': text, 'entry_id': entry['id'], 'at': MOMENT, 'user': None})
        new = {k for k in set(self.meta()) - keys}
        self.assertEqual({k for k in new if not k.startswith(('created_workplace:', 'income_category:'))}, {RECORD_KEY})
        # Outro recebimento no mesmo mês, maior ainda: uma vez por mês.
        again, _ = self.watched('payment', 10000, TODAY, work='2027-01-18')
        self.assertIsNone(again.extra)
        self.assertEqual(json.loads(self.meta()[RECORD_KEY])['request_key'], 'apply:' + ident)

    def test_repeated_request_gets_the_same_phrase_and_undo_stops_it(self):
        """C8: a resposta perdida não perde a frase; depois de desfazer, ela não volta."""
        self.history()
        watching, ident = self.watched('payment', 90000, TODAY, work='2027-01-19')
        self.assertEqual(watching.extra['kind'], 'record')
        self.assertEqual(self.repeat(ident).extra, watching.extra)
        other = self.propose('payment', 1000, TODAY, 'Clínica Sol', work='2027-01-17')
        self.store.apply(other)
        with rei_events.watch_route(self.store, '/api/apply', {'id': other}, TODAY) as w:
            w.settle(self.store, self.store.snapshot(), moment=MOMENT)
        self.assertIsNone(w.extra, 'outro pedido não recebe a frase guardada')
        self.undo(ident)
        self.assertIsNone(self.repeat(ident).extra)
        # Outro recebimento leva o mês de novo acima do maior: a repetição do pedido desfeito continua sem frase.
        self.add('payment', 95000, TODAY, work='2027-01-15')
        self.assertIsNone(self.repeat(ident).extra)
        # Refeito depois de desfazer (outro pedido), o mês já teve recorde: não repete.
        redo, _ = self.watched('payment', 90000, TODAY, work='2027-01-16')
        self.assertNotEqual((redo.extra or {}).get('kind'), 'record')

    def test_forecast_never_counts(self):
        self.history()
        # Com data prevista hoje: se o previsto contasse, ele já entraria no mês.
        for kind, work in (('pending', '2027-01-19'), ('scheduled', '2027-01-18')):
            watching, _ = self.watched(kind, 500000, TODAY, work=work)
            self.assertNotEqual((watching.extra or {}).get('kind'), 'record', kind)
        self.assertNotIn(RECORD_KEY, self.meta())

    def test_needs_three_previous_months(self):
        self.history(('2026-11', '2026-12'), (70000, 80000))
        watching, _ = self.watched('payment', 90000, TODAY, work='2027-01-19')
        self.assertIsNone(watching.extra)
        self.assertNotIn(RECORD_KEY, self.meta())

    def test_project_and_salary_do_not_count(self):
        self.history()
        for category in ('project', 'salary'):
            watching, _ = self.watched('payment', 500000, TODAY, 'Agencia Sigma' if category == 'project' else 'Empresa Beta', category,
                                       work='2027-01-19' if category == 'project' else None)
            self.assertNotEqual((watching.extra or {}).get('kind'), 'record', category)
        self.assertNotIn(RECORD_KEY, self.meta())

    def test_month_already_above_before_the_write_is_not_a_new_record(self):
        """Sem a marca (por exemplo, recorde feito antes do deploy): a escrita só soma num mês que já passava; não comemora."""
        self.history()
        self.add('payment', 85000, '2027-01-05', work='2027-01-04')
        watching, _ = self.watched('payment', 10000, TODAY, work='2027-01-19')
        self.assertIsNone(watching.extra)
        self.assertNotIn(RECORD_KEY, self.meta())

    def test_goal_and_record_in_the_same_write_give_one_screen_and_one_phrase(self):
        self.history()
        self.add('payment', 50000, '2027-01-05', work='2027-01-04')
        watching, _ = self.watched('payment', 60000, TODAY, 'Pousada Exemplo', work='2027-01-19')
        self.assertEqual(watching.result['kind'], 'month', 'a tela da meta continua')
        self.assertEqual(watching.extra, {'kind': 'record', 'text': 'Recorde: R$ 1.100,00 recebidos em freela este mês, o maior até hoje.'},
                         'uma frase só: o recorde vence o primeiro trabalho no local')

    def test_catalog_phrase_is_used_and_saved(self):
        self.history()
        with patch('rei_voice.pick', return_value='Mês recorde! 🏆'):
            watching, ident = self.watched('payment', 90000, TODAY, work='2027-01-19')
        self.assertEqual(watching.extra, {'kind': 'record', 'text': 'Mês recorde! 🏆'})
        self.assertEqual(self.repeat(ident).extra['text'], 'Mês recorde! 🏆', 'a repetição devolve o texto guardado')

    def test_prefix_is_the_one_authorized(self):
        self.assertEqual(rei_events.RECORD_PREFIX, rei_state.RECORD_PREFIX)
        self.assertEqual(rei_events.record_key('2027-01'), RECORD_KEY)


class FirstPlaceTest(ExtraCase):
    def test_first_work_in_a_place(self):
        self.add('payment', 20000, '2027-01-05', work='2027-01-04')
        keys = set(self.meta())
        watching, _ = self.watched('pending', 30000, '2027-01-28', 'Pousada Exemplo', work='2027-01-19')
        self.assertEqual(watching.extra, {'kind': 'first_place', 'text': 'Primeiro trabalho em Pousada Exemplo registrado.'})
        self.assertFalse({k for k in set(self.meta()) - keys if k.startswith('rei_')}, 'sem marca')
        second, _ = self.watched('payment', 30000, TODAY, 'pousada  exemplo', work='2027-01-20')
        self.assertIsNone(second.extra)

    def test_salary_or_cancelled_history_do_not_count_as_a_previous_work(self):
        self.add('payment', 250000, '2027-01-05', 'Empresa Beta', 'salary')
        watching, _ = self.watched('payment', 30000, TODAY, 'Empresa Beta', work='2027-01-19')
        self.assertEqual(watching.extra['kind'], 'first_place')
        salary, _ = self.watched('payment', 250000, TODAY, 'Empresa Nova Salario', 'salary')
        self.assertIsNone(salary.extra, 'salário não é trabalho de freela ou projeto')

    def test_write_that_creates_nothing_has_no_phrase(self):
        ident = self.propose('pending', 30000, '2027-01-28', 'Pousada Exemplo', work='2027-01-19')
        self.store.apply(ident)
        self.assertIsNone(self.repeat(ident).extra, 'sem marca: a repetição não repete a frase do primeiro local')


class ComebackTest(ExtraCase):
    def base(self, last='2026-12-26'):
        for day in ('2026-12-01', '2026-12-10', last):
            self.add('payment', 20000, day, work=day)

    def test_back_after_21_days(self):
        self.base('2026-12-30')  # 21 dias antes de 20/01
        watching, _ = self.watched('payment', 20000, TODAY, work=TODAY)
        self.assertEqual(watching.extra['kind'], 'comeback')
        # Desde a integração da S3, a frase vem do catálogo (rei_voice.pick, sorteio estável pelo dia); sem ele, a padrão.
        self.assertEqual(watching.extra['text'], rei_voice.pick('comeback', TODAY, {'place': 'Clínica Sol'}))
        self.assertNotRegex(watching.extra['text'], r'dias|parad|sumi|tempo')

    def test_back_after_21_days_without_catalog_uses_the_default(self):
        self.base('2026-12-30')
        with patch('rei_voice.pick', return_value=''):
            watching, _ = self.watched('payment', 20000, TODAY, work=TODAY)
        self.assertEqual(watching.extra, {'kind': 'comeback', 'text': 'Que bom ver trabalho novo por aqui. Bora seguir!'})

    def test_less_than_21_days_or_short_history_or_future_work(self):
        self.base('2026-12-31')  # 20 dias
        self.assertIsNone(self.watched('payment', 20000, TODAY, work=TODAY)[0].extra)
        fresh = ExtraCase('setUp')
        fresh.setUp()
        try:
            fresh.add('payment', 20000, '2026-12-01', work='2026-12-01')
            fresh.add('payment', 20000, '2026-12-10', work='2026-12-10')
            self.assertIsNone(fresh.watched('payment', 20000, TODAY, work=TODAY)[0].extra, 'só 2 trabalhos no histórico')
        finally:
            fresh.doCleanups()

    def test_scheduled_or_future_work_is_not_a_comeback(self):
        self.base('2026-12-20')
        self.assertIsNone(self.watched('scheduled', 20000, '2027-01-30', work='2027-01-25')[0].extra)
        self.assertIsNone(self.watched('pending', 20000, '2027-01-30', work='2027-01-26')[0].extra)
        self.assertEqual(self.watched('pending', 20000, '2027-01-30', work=TODAY)[0].extra['kind'], 'comeback')


class HookTest(ExtraCase):
    def test_routes_that_do_not_observe_have_no_phrase(self):
        self.assertIsNone(rei_events.extras(self.store, None, self.store.snapshot()))
        with rei_events.watch_route(self.store, '/api/action', {'action': 'cancel'}, TODAY) as watching:
            watching.settle(self.store, self.store.snapshot(), moment=MOMENT)
        self.assertIsNone(watching.extra)

    def test_a_failure_in_the_phrase_never_breaks_the_write(self):
        self.history()
        with patch('rei_events.record_extra', side_effect=__import__('sqlite3').OperationalError('database is locked')):
            watching, _ = self.watched('payment', 90000, TODAY, work='2027-01-19')
        self.assertIsNone(watching.extra)
        self.assertEqual(self.store.snapshot()['ledger'][0]['amount_cents'], 90000)


if __name__ == '__main__':
    unittest.main()
