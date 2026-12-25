"""Meta mensal e ajuste da meta geral disputando o mesmo instante: uma das duas é recusada."""
import copy
import json
import tempfile
import threading
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import monthly_goals
from domain import Store
from general_goals import GeneralGoalError
from monthly_goals import MonthlyGoalError

CONFIG = json.loads((Path(__file__).parents[1] / 'config.example.json').read_text())
CONFIG.update(owner='Pessoa fictícia', seed=[], schedule=[], monthly_goals={'2026-12': 50000})


class _Hooked:
    """Conexão que executa uma ação alheia no instante em que o bloqueio de escrita é pedido."""

    def __init__(self, db, before_write_lock):
        self._db = db
        self._before_write_lock = before_write_lock

    def execute(self, sql, *args):
        if sql.strip().upper() == 'BEGIN IMMEDIATE':
            self._before_write_lock()
        return self._db.execute(sql, *args)

    def __getattr__(self, name):
        return getattr(self._db, name)


class MonthlyAndGeneralGoalRaceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(self.tmp.name, copy.deepcopy(CONFIG))
        self.day = patch('domain.today', return_value='2026-12-31')
        self.clock = self.day.start()
        self.addCleanup(self.day.stop)
        base = self.store.snapshot()['general_goals'][0]
        self.store.manage_general_goal('close', 'base', request_key='close-base',
            expected={k: base[k] for k in ('goal_cents', 'goal_start', 'deadline', 'received_cents', 'pending_cents')})
        self.store.manage_general_goal('create', amount='60000', start='2027-01-01', months=3, request_key='create-2027')
        # Último dia de fevereiro: a meta de março já pode ser criada e o prazo geral vai até 31/03.
        self.clock.return_value = '2027-02-28'

    def goal(self):
        return self.store.snapshot()['general_goals'][1]

    def shorten(self, key='shorten'):
        goal = self.goal()
        return self.store.manage_general_goal('update', goal['id'], amount='60000', start='2027-01-01', months=2, request_key=key,
            expected={k: goal[k] for k in ('goal_cents', 'goal_start', 'deadline')})

    def create_march(self, key='march'):
        return self.store.manage_monthly_goal('create', '2027-03', '800', request_key=key)

    def assert_no_monthly_goal_outside_every_period(self):
        state = self.store.snapshot()
        lower = state['general_goals'][0]['goal_start'][:7]
        upper = max(goal['deadline'] for goal in state['general_goals'])[:7]
        outside = sorted(month for month in state['monthly_goals'] if not lower <= month <= upper)
        self.assertEqual(outside, [], 'meta mensal gravada fora de todo período da meta geral')

    def test_sequential_orders_are_already_consistent(self):
        self.create_march()
        with self.assertRaisesRegex(GeneralGoalError, 'meta mensal planejada para 03/2027'):
            self.shorten()
        self.assert_no_monthly_goal_outside_every_period()

    def test_deadline_shortened_just_before_the_write_lock_refuses_the_monthly_goal(self):
        original = self.store.connection
        pending = [self.shorten]

        def interleave():
            if pending:
                pending.pop()()

        @contextmanager
        def hooked():
            with original() as db:
                yield _Hooked(db, interleave)

        self.store.connection = hooked
        try:
            with self.assertRaisesRegex(MonthlyGoalError, 'prazo da meta geral'):
                self.create_march()
        finally:
            self.store.connection = original
        self.assertEqual(pending, [], 'o encurtamento precisa ter ocorrido durante a criação da meta mensal')
        state = self.store.snapshot()
        self.assertEqual(state['general_goals'][1]['deadline'], '2027-02-28')
        self.assertNotIn('2027-03', state['monthly_goals'])
        self.assert_no_monthly_goal_outside_every_period()
        with self.store.connection() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM meta WHERE key='monthly_request:march'").fetchone())

    def test_shortening_waits_for_the_monthly_goal_being_saved_and_is_then_refused(self):
        validated, release = threading.Event(), threading.Event()
        original = monthly_goals.goal_list
        outcome = {}

        def paused(db, config):
            goals = original(db, config)
            if threading.current_thread().name == 'monthly-goal':
                validated.set()
                release.wait(10)
            return goals

        def run(name, call):
            try:
                outcome[name] = call()
            except Exception as error:
                outcome[name] = error

        with patch('monthly_goals.goal_list', paused):
            monthly = threading.Thread(name='monthly-goal', target=run, args=('monthly', self.create_march))
            general = threading.Thread(name='general-goal', target=run, args=('general', self.shorten))
            monthly.start()
            try:
                self.assertTrue(validated.wait(10), 'a criação da meta mensal não chegou à validação do período')
                general.start()
                general.join(0.5)
                waited = general.is_alive()
            finally:
                release.set()
                monthly.join(30)
                if general.ident:
                    general.join(30)
        self.assert_no_monthly_goal_outside_every_period()
        self.assertTrue(waited, 'o ajuste da meta geral não esperou a gravação da meta mensal')
        self.assertEqual(outcome['monthly'], {'repeated': False})
        self.assertIsInstance(outcome['general'], GeneralGoalError)
        self.assertIn('meta mensal planejada para 03/2027', str(outcome['general']))
        state = self.store.snapshot()
        self.assertEqual(state['monthly_goals']['2027-03'], 80000)
        self.assertEqual(state['general_goals'][1]['deadline'], '2027-03-31')


class GoalStartAndMonthlyGoalTest(unittest.TestCase):
    """Adiar o início da meta geral não pode esconder uma meta mensal cadastrada (#59)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        config = copy.deepcopy(CONFIG)
        config['monthly_goals'] = {}
        self.store = Store(self.tmp.name, config)
        self.day = patch('domain.today', return_value='2026-10-31')
        self.clock = self.day.start()
        self.addCleanup(self.day.stop)

    def create_october(self, key='october'):
        return self.store.manage_monthly_goal('create', '2026-10', '700', request_key=key)

    def close_october(self, key='close-october'):
        cycle = next(c for c in self.store.snapshot()['monthly_cycles'] if c['month'] == '2026-10')
        return self.store.manage_monthly_goal('close', '2026-10', request_key=key,
            expected={k: cycle[k] for k in ('target_cents', 'received_cents', 'pending_cents')})

    def assert_october_visible_and_closable(self):
        state = self.store.snapshot()
        self.assertEqual(state['goal_start'], '2026-10-08')
        self.assertIn('2026-10', [c['month'] for c in state['monthly_cycles']])
        self.assertEqual(self.close_october(), {'repeated': False})
        self.assertEqual(self.store.snapshot()['monthly_cycles'][0]['closed']['month'], '2026-10')

    def test_moving_the_start_past_a_monthly_goal_is_refused(self):
        self.create_october()
        self.clock.return_value = '2026-11-20'
        before = self.store.export()['tables']
        with self.assertRaisesRegex(ValueError, 'meta mensal cadastrada para 10/2026, antes do novo início'):
            self.store.update_goal_start('2026-11-05')
        self.assertEqual(self.store.export()['tables'], before)
        self.assert_october_visible_and_closable()

    def test_closed_monthly_goal_also_keeps_the_start(self):
        self.create_october()
        self.close_october()
        self.clock.return_value = '2026-11-20'
        with self.assertRaisesRegex(ValueError, '10/2026'):
            self.store.update_goal_start('2026-11-01')
        self.assertIn('2026-10', [c['month'] for c in self.store.snapshot()['monthly_cycles']])

    def test_moving_the_start_inside_the_same_month_or_earlier_is_allowed(self):
        self.create_october()
        self.clock.return_value = '2026-11-20'
        self.assertEqual(self.store.update_goal_start('2026-10-20')['goal_start'], '2026-10-20')
        self.assertEqual(self.store.update_goal_start('2026-09-15')['goal_start'], '2026-09-15')
        self.assertIn('2026-10', [c['month'] for c in self.store.snapshot()['monthly_cycles']])

    def test_without_monthly_goals_before_the_new_start_it_moves(self):
        self.clock.return_value = '2026-11-20'
        self.assertEqual(self.store.update_goal_start('2026-11-05')['goal_start'], '2026-11-05')

    def test_monthly_goal_saved_just_before_the_write_lock_refuses_the_start(self):
        """A meta mensal grava no instante entre a leitura da tela e o bloqueio: o ajuste a enxerga e é recusado."""
        original = self.store.connection
        pending = [self.create_october]
        threads_day = {'monthly': '2026-10-31', 'start': '2026-11-01'}
        current = ['start']

        def clock():
            return threads_day[current[0]]

        def interleave():
            if pending:
                current[0] = 'monthly'
                try:
                    pending.pop()()
                finally:
                    current[0] = 'start'

        @contextmanager
        def hooked():
            with original() as db:
                yield _Hooked(db, interleave)

        self.clock.side_effect = clock
        self.store.connection = hooked
        try:
            with self.assertRaisesRegex(ValueError, 'meta mensal cadastrada para 10/2026'):
                self.store.update_goal_start('2026-11-01')
        finally:
            self.store.connection = original
        self.assertEqual(pending, [], 'a meta mensal precisa ter sido gravada durante o ajuste do início')
        self.clock.side_effect = None
        self.clock.return_value = '2026-11-01'
        self.assert_october_visible_and_closable()

    def test_start_waits_for_the_monthly_goal_being_saved_and_is_then_refused(self):
        """Duas threads: a meta mensal segura o bloqueio; o ajuste do início espera e depois é recusado."""
        validated, release = threading.Event(), threading.Event()
        original = monthly_goals.goal_list
        outcome = {}

        def paused(db, config):
            goals = original(db, config)
            if threading.current_thread().name == 'monthly-goal':
                validated.set()
                release.wait(10)
            return goals

        def clock():
            return '2026-10-31' if threading.current_thread().name == 'monthly-goal' else '2026-11-01'

        def run(name, call):
            try:
                outcome[name] = call()
            except Exception as error:
                outcome[name] = error

        self.clock.side_effect = clock
        with patch('monthly_goals.goal_list', paused):
            monthly = threading.Thread(name='monthly-goal', target=run, args=('monthly', self.create_october))
            start = threading.Thread(name='goal-start', target=run, args=('start', lambda: self.store.update_goal_start('2026-11-01')))
            monthly.start()
            try:
                self.assertTrue(validated.wait(10), 'a criação da meta mensal não chegou à validação do período')
                start.start()
                start.join(0.5)
                waited = start.is_alive()
            finally:
                release.set()
                monthly.join(30)
                if start.ident:
                    start.join(30)
        self.assertTrue(waited, 'o ajuste do início não esperou a gravação da meta mensal')
        self.assertEqual(outcome['monthly'], {'repeated': False})
        self.assertIsInstance(outcome['start'], ValueError)
        self.assertIn('meta mensal cadastrada para 10/2026', str(outcome['start']))
        self.clock.side_effect = None
        self.clock.return_value = '2026-11-01'
        self.assert_october_visible_and_closable()


if __name__ == '__main__':
    unittest.main()
