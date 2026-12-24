import copy
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from datetime import date, timedelta
from unittest.mock import patch

from domain import Store
from general_goals import GeneralGoalError, add_months
from monthly_goals import MonthlyGoalError

CONFIG = json.loads((Path(__file__).parents[1] / 'config.example.json').read_text())
CONFIG.update(owner='Pessoa fictícia', seed=[], schedule=[], monthly_goals={'2026-12': 50000})


class GeneralGoalsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(self.tmp.name, copy.deepcopy(CONFIG))
        self.day = patch('domain.today', return_value='2026-12-31')
        self.clock = self.day.start()
        self.addCleanup(self.day.stop)

    def add(self, status, amount, day, source='Freela fictício', category='freelance'):
        proposal = self.store.proposal({'kind': status, 'source': source, 'label': 'Exemplo', 'date': day,
                                        'amounts': [amount], 'income_category': category})
        self.store.apply(proposal)

    def financial_rows(self):
        return {k: v for k, v in self.store.export()['tables'].items() if k != 'meta'}

    def base(self):
        return self.store.snapshot()['general_goals'][0]

    def close(self, key='close-base', goal=None):
        goal = goal or self.base()
        return self.store.manage_general_goal('close', goal['id'], request_key=key,
            expected={k: goal[k] for k in ('goal_cents', 'goal_start', 'deadline', 'received_cents', 'pending_cents')})

    def create(self, key='create-2027', **fields):
        fields = {'amount': '60000', 'start': '2027-01-01', 'months': 12, **fields}
        return self.store.manage_general_goal('create', request_key=key, **fields)

    def test_add_months_gives_last_day_of_period(self):
        self.assertEqual(add_months('2027-01-01', 12), '2027-12-31')
        self.assertEqual(add_months('2027-01-01', 1), '2027-01-31')
        self.assertEqual(add_months('2027-01-01', 2), '2027-02-28')
        self.assertEqual(add_months('2027-01-15', 3), '2027-04-14')
        self.assertEqual(add_months('2027-01-31', 1), '2027-02-27')
        self.assertEqual(add_months('2027-11-01', 6), '2028-04-30')

    def test_without_new_goal_behaviour_is_unchanged(self):
        state = self.store.snapshot()
        self.assertEqual((state['goal_id'], state['goal_cents'], state['goal_start'], state['deadline']),
                         ('base', 3000000, '2026-10-08', '2026-12-31'))
        self.assertEqual(len(state['general_goals']), 1)
        self.assertTrue(state['general_can_create'])
        self.assertEqual(state['general_next_start'], '2027-01-01')
        self.clock.return_value = '2027-02-10'
        late = self.store.snapshot()
        self.assertEqual(late['goal_id'], 'base')
        self.assertEqual(late['goal_days_remaining'], 0)
        self.assertTrue(late['general_goals'][0]['can_close'])

    def test_close_is_manual_from_last_day_and_keeps_every_financial_row(self):
        self.add('payment', '1000', '2026-12-10')
        self.add('payment', '5000', '2026-12-20', 'Empresa fictícia', 'salary')
        self.add('pending', '300', '2026-12-30')
        self.clock.return_value = '2026-12-30'
        self.assertFalse(self.base()['can_close'])
        with self.assertRaisesRegex(GeneralGoalError, 'último dia'):
            self.close()
        self.assertFalse((Path(self.tmp.name) / 'backups').exists())
        self.clock.return_value = '2026-12-31'
        before = self.financial_rows()
        totals = self.store.snapshot()
        self.close()
        self.assertEqual(self.financial_rows(), before)
        closed = self.base()['closed']
        self.assertEqual(closed['outcome'], 'not_reached')
        self.assertEqual(closed['received_cents'], 600000)
        self.assertEqual(closed['pending_cents'], 30000)
        self.assertEqual((closed['goal_cents'], closed['goal_start'], closed['deadline']), (3000000, '2026-10-08', '2026-12-31'))
        after = self.store.snapshot()
        for key in ('received_cents', 'pending_cents', 'mapped_cents', 'goal_cents', 'deadline'):
            self.assertEqual(after[key], totals[key])
        self.assertTrue(after['general_can_create'])
        backups = list((Path(self.tmp.name) / 'backups').glob('antes-meta-geral-*.sqlite3'))
        self.assertEqual(len(backups), 1)
        with sqlite3.connect(backups[0]) as db:
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            self.assertIsNone(db.execute("SELECT value FROM meta WHERE key='general_closed:base'").fetchone())
        self.assertEqual(closed, Store(self.tmp.name, copy.deepcopy(CONFIG)).snapshot()['general_goals'][0]['closed'])

    def test_reached_outcome_counts_only_received_money(self):
        self.add('payment', '30000', '2026-12-15', 'Empresa fictícia', 'salary')
        self.close()
        self.assertEqual(self.base()['closed']['outcome'], 'reached')

    def test_next_goal_can_be_planned_before_closing_and_history_is_kept(self):
        self.clock.return_value = '2026-12-23'
        self.add('payment', '1000', '2026-12-10')
        before = self.financial_rows()
        self.create(monthly={'2027-01': '800'})
        self.assertEqual(self.financial_rows(), before)
        state = self.store.snapshot()
        self.assertEqual((state['goal_id'], state['deadline'], state['received_cents']), ('base', '2026-12-31', 100000))
        self.assertTrue(state['general_goals'][1]['upcoming'])
        self.assertFalse(state['general_can_create'])
        self.assertFalse(state['general_goals'][0]['can_close'])
        with self.assertRaisesRegex(GeneralGoalError, 'próxima meta planejada'):
            self.create(key='second-plan', start='2028-01-01')
        self.clock.return_value = '2027-01-05'
        state = self.store.snapshot()
        self.assertEqual((state['goal_cents'], state['goal_start'], state['monthly_target_cents']), (6000000, '2027-01-01', 80000))
        old = state['general_goals'][0]
        self.assertTrue(old['can_close'])
        self.assertIsNone(old['closed'])
        self.assertEqual(old['received_cents'], 100000)
        self.close(goal=old)
        closed = self.store.snapshot()['general_goals'][0]['closed']
        self.assertEqual((closed['received_cents'], closed['deadline'], closed['outcome']), (100000, '2026-12-31', 'not_reached'))
        self.assertEqual(self.store.snapshot()['goal_start'], '2027-01-01')
        self.assertEqual(self.financial_rows(), before)

    def test_create_rejects_overlap_and_invalid_periods(self):
        with self.assertRaisesRegex(GeneralGoalError, 'dia seguinte ao prazo'):
            self.create(key='overlap', start='2026-12-31')
        with self.assertRaisesRegex(GeneralGoalError, '01/01/2027'):
            self.create(key='gap', start='2027-02-01')
        with self.assertRaisesRegex(GeneralGoalError, 'duração'):
            self.create(key='zero', months=0)
        with self.assertRaisesRegex(GeneralGoalError, 'duração'):
            self.create(key='huge', months=61)
        with self.assertRaisesRegex(GeneralGoalError, 'duração'):
            self.create(key='text', months='12')
        with self.assertRaisesRegex(GeneralGoalError, 'posterior'):
            self.create(key='inverted', months=None, deadline='2027-01-01')
        with self.assertRaisesRegex(GeneralGoalError, 'dia seguinte ao prazo'):
            self.create(key='far', start='2029-01-01')
        with self.assertRaisesRegex(GeneralGoalError, 'valor'):
            self.create(key='no-amount', amount='abc')
        self.assertEqual(len(self.store.snapshot()['general_goals']), 1)

    def test_new_goal_starts_on_its_date_and_old_receipts_stay_in_old_goal(self):
        self.add('payment', '1000', '2026-12-10')
        self.add('scheduled', '700', '2027-01-20')
        self.close()
        before = self.financial_rows()
        self.assertFalse(self.create()['repeated'])
        self.assertTrue(self.create()['repeated'])
        self.assertEqual(self.financial_rows(), before)
        today = self.store.snapshot()
        self.assertEqual(today['goal_id'], 'base')
        self.assertEqual(today['received_cents'], 100000)
        upcoming = today['general_goals'][1]
        self.assertTrue(upcoming['upcoming'])
        self.assertEqual((upcoming['goal_cents'], upcoming['goal_start'], upcoming['deadline']), (6000000, '2027-01-01', '2027-12-31'))
        self.assertFalse(today['general_can_create'])
        self.assertIn('2027-01', today['monthly_available_months'])
        self.clock.return_value = '2027-01-05'
        self.add('payment', '250', '2027-01-05')
        state = self.store.snapshot()
        self.assertNotEqual(state['goal_id'], 'base')
        self.assertEqual((state['goal_cents'], state['goal_start'], state['deadline']), (6000000, '2027-01-01', '2027-12-31'))
        self.assertEqual(state['received_cents'], 25000)
        self.assertEqual(state['pending_cents'], 70000)
        self.assertEqual(state['gap_cents'], 6000000 - 95000)
        self.assertEqual(state['goal_days_remaining'], 360)
        old = state['general_goals'][0]
        self.assertEqual(old['closed']['received_cents'], 100000)
        self.assertEqual(old['received_cents'], 100000)
        report = self.store.report({})
        self.assertEqual(report['filters']['from'], '2027-01-01')
        self.assertEqual(report['totals']['received_cents'], 25000)

    def test_custom_months_and_explicit_deadline(self):
        self.close()
        self.create(months=5)
        self.assertEqual(self.store.snapshot()['general_goals'][1]['deadline'], '2027-05-31')
        goal = self.store.snapshot()['general_goals'][1]
        expected = {k: goal[k] for k in ('goal_cents', 'goal_start', 'deadline')}
        self.store.manage_general_goal('update', goal['id'], amount='45000', start='2027-01-01', deadline='2027-03-15',
                                       request_key='adjust', expected=expected)
        goal = self.store.snapshot()['general_goals'][1]
        self.assertEqual((goal['goal_cents'], goal['deadline']), (4500000, '2027-03-15'))
        with self.assertRaisesRegex(GeneralGoalError, 'mudou'):
            self.store.manage_general_goal('update', goal['id'], amount='1', start='2027-01-01', months=3,
                                           request_key='stale', expected=expected)
        with self.assertRaisesRegex(GeneralGoalError, 'mais recente'):
            self.store.manage_general_goal('update', 'base', amount='1', start='2026-10-08', months=3,
                                           request_key='base', expected={})

    def test_monthly_goals_follow_the_new_period(self):
        with self.assertRaisesRegex(MonthlyGoalError, 'prazo'):
            self.store.manage_monthly_goal('create', '2027-01', '800', request_key='too-soon')
        self.close()
        self.create(months=3)
        self.store.manage_monthly_goal('create', '2027-01', '800', request_key='january')
        self.clock.return_value = '2027-01-10'
        self.add('payment', '300', '2027-01-10')
        self.add('payment', '900', '2027-01-10', 'Empresa fictícia', 'salary')
        state = self.store.snapshot()
        self.assertEqual(state['monthly_target_cents'], 80000)
        self.assertEqual(state['monthly_received_cents'], 30000)
        self.assertEqual(state['received_cents'], 120000)
        self.clock.return_value = '2027-04-02'
        with self.assertRaisesRegex(MonthlyGoalError, 'prazo'):
            self.store.manage_monthly_goal('create', '2027-04', '800', request_key='after-end')

    def test_monthly_targets_can_be_planned_with_the_new_goal(self):
        self.close()
        before = self.financial_rows()
        with self.assertRaisesRegex(GeneralGoalError, 'dentro do período'):
            self.create(key='outside', months=3, monthly={'2027-04': '900'})
        with self.assertRaisesRegex(GeneralGoalError, 'dentro do período'):
            self.create(key='before-start', months=3, monthly={'2026-12': '900'})
        with self.store.connection() as db:
            db.execute("INSERT INTO meta VALUES('monthly_goal:2027-02','70000')")
        with self.assertRaisesRegex(GeneralGoalError, 'já tem meta'):
            self.create(key='existing', months=3, monthly={'2027-02': '900'})
        with self.store.connection() as db:
            db.execute("DELETE FROM meta WHERE key='monthly_goal:2027-02'")
        with self.assertRaisesRegex(GeneralGoalError, 'Meta mensal'):
            self.create(key='invalid', months=3, monthly={'2027-01': 'abc'})
        self.assertEqual(len(self.store.snapshot()['general_goals']), 1)
        self.create(months=3, monthly={'2027-01': '800', '2027-03': '1.200,50'})
        self.assertEqual(self.financial_rows(), before)
        state = self.store.snapshot()
        self.assertEqual(state['monthly_goals']['2027-01'], 80000)
        self.assertEqual(state['monthly_goals']['2027-03'], 120050)
        self.assertNotIn('2027-02', state['monthly_goals'])
        self.assertEqual(state['mapped_cents'], 0)
        self.clock.return_value = '2027-01-10'
        state = self.store.snapshot()
        self.assertEqual(state['monthly_target_cents'], 80000)
        with self.assertRaisesRegex(MonthlyGoalError, 'já tem'):
            self.store.manage_monthly_goal('create', '2027-01', '500', request_key='dup-january')
        self.store.manage_monthly_goal('update', '2027-01', '950', request_key='adjust-january', expected=80000)
        self.assertEqual(self.store.snapshot()['monthly_target_cents'], 95000)
        goal = self.store.snapshot()['general_goals'][1]
        with self.assertRaisesRegex(GeneralGoalError, 'ao criar'):
            self.store.manage_general_goal('update', goal['id'], amount='1', start='2027-01-01', months=3, request_key='plan-on-update',
                expected={k: goal[k] for k in ('goal_cents', 'goal_start', 'deadline')}, monthly={'2027-02': '10'})

    def test_next_step_saves_start_month_goal_with_short_durations(self):
        # Passo seguinte da tela (issue #26): durações de 1, 2 e 3 meses e a meta de freelance do primeiro mês
        # enviada no campo monthly da criação, inclusive quando a meta geral começa no mês seguinte.
        for months, deadline in ((1, '2027-01-31'), (2, '2027-02-28'), (3, '2027-03-31')):
            with self.subTest(months=months), tempfile.TemporaryDirectory() as folder:
                self.store = Store(folder, copy.deepcopy(CONFIG))
                self.clock.return_value = '2026-12-12'
                self.add('scheduled', '700', '2027-01-20')
                before = self.financial_rows()
                # Pela rota da meta mensal, janeiro só pode ser criado a partir de 31/12; o passo não contorna essa regra.
                with self.assertRaisesRegex(MonthlyGoalError, 'prazo|vigente'):
                    self.store.manage_monthly_goal('create', '2027-01', '800', request_key='early-%d' % months)
                self.create(key='short-%d' % months, months=months, monthly={'2027-01': '800'})
                state = self.store.snapshot()
                goal = state['general_goals'][-1]
                self.assertEqual((goal['goal_start'], goal['deadline']), ('2027-01-01', deadline))
                self.assertEqual(state['monthly_goals']['2027-01'], 80000)
                self.assertEqual(self.financial_rows(), before)
                self.assertEqual(state['received_cents'], 0)
                # A meta seguinte continua contígua: começa no dia seguinte ao prazo da nova.
                self.clock.return_value = '2027-01-02'
                self.assertEqual(self.store.snapshot()['general_next_start'], (date.fromisoformat(deadline) + timedelta(days=1)).isoformat())

    def test_skipping_the_next_step_leaves_month_open_for_the_monthly_panel(self):
        self.close()
        self.clock.return_value = '2027-01-03'
        self.create(months=1)
        state = self.store.snapshot()
        self.assertNotIn('2027-01', state['monthly_goals'])
        self.assertIn('2027-01', state['monthly_available_months'])
        self.store.manage_monthly_goal('create', '2027-01', '600', request_key='later-january')
        self.assertEqual(self.store.snapshot()['monthly_target_cents'], 60000)

    def test_no_gap_means_no_receipt_outside_every_goal(self):
        self.close()
        self.create(months=2)
        self.clock.return_value = '2027-01-15'
        self.add('payment', '100', '2027-01-15')
        state = self.store.snapshot()
        self.assertEqual(sum(g['received_cents'] for g in state['general_goals']), 10000)
        self.assertEqual(state['received_cents'], 10000)
        goal = state['general_goals'][1]
        with self.assertRaisesRegex(GeneralGoalError, 'dia seguinte ao prazo'):
            self.store.manage_general_goal('update', goal['id'], amount='60000', start='2027-02-01', months=2, request_key='open-gap',
                                           expected={k: goal[k] for k in ('goal_cents', 'goal_start', 'deadline')})

    def test_close_rejects_a_period_changed_after_the_summary_was_shown(self):
        self.clock.return_value = '2027-01-10'
        shown = {k: self.base()[k] for k in ('goal_cents', 'goal_start', 'deadline', 'received_cents', 'pending_cents')}
        self.store.update_goal_start('2026-10-09')
        before = self.store.export()['tables']
        with self.assertRaisesRegex(GeneralGoalError, 'período foi ajustado'):
            self.store.manage_general_goal('close', 'base', request_key='stale-period', expected=shown)
        self.assertEqual(self.store.export()['tables'], before)
        self.close('fresh-summary')
        self.assertEqual(self.base()['closed']['goal_start'], '2026-10-09')

    def test_request_key_only_repeats_the_identical_request(self):
        self.close()
        self.create(key='same-key')
        self.assertTrue(self.create(key='same-key')['repeated'])
        before = self.store.export()['tables']
        with self.assertRaisesRegex(GeneralGoalError, 'outros dados'):
            self.create(key='same-key', amount='90000')
        with self.assertRaisesRegex(GeneralGoalError, 'outros dados'):
            self.create(key='same-key', monthly={'2027-01': '500'})
        self.assertEqual(self.store.export()['tables'], before)
        self.assertEqual(self.store.snapshot()['general_goals'][1]['goal_cents'], 6000000)

    def test_snapshot_reads_period_and_goal_list_from_one_connection(self):
        self.close()
        original = self.store.goal_period
        def interleaved(day=None):
            raise AssertionError('snapshot não deve abrir outra leitura para o período')
        self.store.goal_period = interleaved
        try:
            state = self.store.snapshot()
        finally:
            self.store.goal_period = original
        self.assertIn(state['goal_id'], [g['id'] for g in state['general_goals']])

    def test_shortening_the_deadline_cannot_orphan_a_planned_month(self):
        self.close()
        self.create(months=3, monthly={'2027-03': '800'})
        goal = self.store.snapshot()['general_goals'][1]
        expected = {k: goal[k] for k in ('goal_cents', 'goal_start', 'deadline')}
        before = self.store.export()['tables']
        with self.assertRaisesRegex(GeneralGoalError, 'meta mensal planejada para 03/2027'):
            self.store.manage_general_goal('update', goal['id'], amount='60000', start='2027-01-01', months=1, request_key='shorten', expected=expected)
        self.assertEqual(self.store.export()['tables'], before)
        self.store.manage_general_goal('update', goal['id'], amount='70000', start='2027-01-01', months=4, request_key='extend', expected=expected)
        state = self.store.snapshot()
        self.assertEqual((state['general_goals'][1]['goal_cents'], state['general_goals'][1]['deadline']), (7000000, '2027-04-30'))
        self.assertEqual(state['monthly_goals']['2027-03'], 80000)

    def test_second_cycle_closes_and_third_can_be_created(self):
        self.close()
        self.create(months=3)
        self.clock.return_value = '2027-02-01'
        self.add('payment', '60000', '2027-02-01')
        goal = self.store.snapshot()['general_goals'][1]
        with self.assertRaisesRegex(GeneralGoalError, 'último dia'):
            self.close('early', goal)
        self.clock.return_value = '2027-03-31'
        goal = self.store.snapshot()['general_goals'][1]
        self.close('close-second', goal)
        self.assertEqual(self.store.snapshot()['general_goals'][1]['closed']['outcome'], 'reached')
        self.create(key='third', amount='1000', start='2027-04-01', months=1)
        goals = self.store.snapshot()['general_goals']
        self.assertEqual([g['deadline'] for g in goals], ['2026-12-31', '2027-03-31', '2027-04-30'])
        with self.assertRaisesRegex(GeneralGoalError, 'encerrada'):
            self.close('again', goals[1])

    def test_stale_summary_and_backup_failure_change_nothing(self):
        expected = {k: self.base()[k] for k in ('goal_cents', 'goal_start', 'deadline', 'received_cents', 'pending_cents')}
        self.add('payment', '100', '2026-12-31')
        before = self.store.export()['tables']
        with self.assertRaisesRegex(GeneralGoalError, 'valores mudaram'):
            self.store.manage_general_goal('close', 'base', request_key='stale', expected=expected)
        self.assertEqual(self.store.export()['tables'], before)
        (Path(self.tmp.name) / 'backups').write_text('synthetic obstruction')
        with self.assertRaisesRegex(GeneralGoalError, 'backup'):
            self.close()
        self.assertEqual(self.store.export()['tables'], before)

    def test_goal_start_adjustment_respects_previous_goal(self):
        self.close()
        self.create()
        self.clock.return_value = '2027-01-10'
        for value in ('2026-12-31', '2027-01-05'):
            with self.assertRaisesRegex(ValueError, 'não pode ser alterado'):
                self.store.update_goal_start(value)
        goals = self.store.snapshot()['general_goals']
        self.assertEqual([g['goal_start'] for g in goals], ['2026-10-08', '2027-01-01'])


class GeneralHttpTest(unittest.TestCase):
    def test_authenticated_workflow_and_asset(self):
        import hashlib
        import io
        from http.cookies import SimpleCookie
        from cloud_app import CloudApplication, SESSION_COOKIE
        with tempfile.TemporaryDirectory() as folder, patch('domain.today', return_value='2026-12-31'):
            root = Path(folder)
            Store(folder, copy.deepcopy(CONFIG))
            (root / 'config.json').write_text(json.dumps(CONFIG))
            password = 'synthetic-general-test-only'
            salt = bytes(range(16))
            (root / 'owner-auth.json').write_text(json.dumps({'salt': salt.hex(), 'iterations': 600000,
                'password_hash': hashlib.pbkdf2_hmac('sha256', password.encode(), salt, 600000).hex()}))
            app = CloudApplication(folder, 'https://example.test')

            def request(path, payload=None, cookie=''):
                body = json.dumps(payload).encode() if payload is not None else b''
                result = {}
                env = {'PATH_INFO': path, 'REQUEST_METHOD': 'POST' if payload is not None else 'GET', 'HTTP_HOST': 'example.test',
                       'wsgi.url_scheme': 'https', 'HTTP_COOKIE': cookie, 'wsgi.input': io.BytesIO(body), 'CONTENT_LENGTH': str(len(body)),
                       'HTTP_ORIGIN': 'https://example.test', 'CONTENT_TYPE': 'application/json', 'HTTP_X_META_REQUEST': '1', 'REMOTE_ADDR': '127.0.0.1'}

                def start(status, headers):
                    result.update(status=int(status.split()[0]), headers=dict(headers))
                result['body'] = b''.join(app(env, start))
                return result

            self.assertEqual(request('/api/general-goal', {'action': 'close'})['status'], 401)
            self.assertEqual(request('/general.js')['status'], 303)
            login = request('/entrar', {'password': password})
            cookie = SimpleCookie()
            cookie.load(login['headers']['Set-Cookie'])
            header = SESSION_COOKIE + '=' + cookie[SESSION_COOKIE].value
            asset = request('/general.js', cookie=header)
            self.assertEqual(asset['status'], 200)
            self.assertIn(b'function openGeneralClose', asset['body'])
            error = request('/api/general-goal', {'action': 'create', 'amount': '60000', 'start': '2026-12-31', 'months': 12, 'request_key': 'http-overlap'}, header)
            self.assertEqual(error['status'], 400)
            self.assertIn('dia seguinte ao prazo', json.loads(error['body'])['error'])
            goal = json.loads(request('/api/state', cookie=header)['body'])['general_goals'][0]
            result = request('/api/general-goal', {'action': 'close', 'id': 'base', 'request_key': 'http-close',
                'expected': {k: goal[k] for k in ('goal_cents', 'goal_start', 'deadline', 'received_cents', 'pending_cents')}}, header)
            self.assertEqual(result['status'], 200)
            self.assertTrue(json.loads(result['body'])['state']['general_can_create'])
            result = request('/api/general-goal', {'action': 'create', 'amount': '60000', 'start': '2027-01-01', 'months': 6, 'request_key': 'http-create'}, header)
            self.assertEqual(result['status'], 200)
            self.assertEqual(json.loads(result['body'])['state']['general_goals'][1]['deadline'], '2027-06-30')


if __name__ == '__main__':
    unittest.main()
