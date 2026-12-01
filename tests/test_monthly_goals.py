import copy
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from domain import Store, TZ
from monthly_goals import MonthlyGoalError

CONFIG = json.loads((Path(__file__).parents[1] / 'config.example.json').read_text())
CONFIG.update(owner='Pessoa fictícia', seed=[], schedule=[], monthly_goals={'2026-11': 40000})


class MonthlyGoalsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(self.tmp.name, copy.deepcopy(CONFIG))
        self.day = patch('domain.today', return_value='2026-11-30')
        self.clock = self.day.start()
        self.addCleanup(self.day.stop)

    def add(self, status, amount, day, source='Freela fictício'):
        proposal = self.store.proposal({'kind':status, 'source':source, 'label':'Exemplo', 'date':day, 'amounts':[amount]})
        self.store.apply(proposal)

    def financial_rows(self):
        return {k:v for k,v in self.store.export()['tables'].items() if k != 'meta'}

    def cycle(self):
        return self.store.snapshot()['monthly_cycles'][0]

    def close(self, key='close-fixture'):
        c = self.cycle()
        return self.store.manage_monthly_goal('close', c['month'], request_key=key,
            expected={k:c[k] for k in ('target_cents','received_cents','pending_cents')})

    def test_close_below_goal_preserves_every_financial_row_and_general_goal(self):
        self.add('payment','100','2026-11-30')
        self.add('payment','900','2026-11-30',' FELHEN ')
        self.add('pending','300','2026-11-30')
        before = self.financial_rows()
        totals = self.store.snapshot()
        self.close()
        self.assertEqual(self.financial_rows(), before)
        closed = self.cycle()['closed']
        self.assertEqual(closed['outcome'], 'not_reached')
        self.assertEqual(closed['received_cents'], 10000)
        self.assertEqual(closed['pending_cents'], 30000)
        self.assertEqual(closed['goal_deadline'], '2026-12-31')
        after = self.store.snapshot()
        for key in ('received_cents','pending_cents','mapped_cents','goal_cents','deadline'):
            self.assertEqual(after[key], totals[key])
        backups = list((Path(self.tmp.name)/'backups').glob('*.sqlite3'))
        self.assertEqual(len(backups),1)
        with sqlite3.connect(backups[0]) as db:
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0],'ok')
            self.assertIsNone(db.execute("SELECT value FROM meta WHERE key='monthly_closed:2026-11'").fetchone())
        self.assertEqual(closed,Store(self.tmp.name,copy.deepcopy(CONFIG)).snapshot()['monthly_cycles'][0]['closed'])

    def test_reached_and_empty_months_have_real_outcome(self):
        self.close()
        self.assertEqual(self.cycle()['closed']['outcome'],'not_reached')
        with tempfile.TemporaryDirectory() as folder:
            other=Store(folder,copy.deepcopy(CONFIG))
            with other.connection() as db:
                db.execute("INSERT INTO ledger VALUES('fixture','Freela','Exemplo',40000,'received','2026-11-30',NULL,NULL,'2026-11-30','fixture')")
            other.manage_monthly_goal('close','2026-11',request_key='close-reached',expected={'target_cents':40000,'received_cents':40000,'pending_cents':0})
            self.assertEqual(other.snapshot()['monthly_cycles'][0]['closed']['outcome'],'reached')

    def test_close_is_manual_available_last_day_and_survives_rollover(self):
        self.clock.return_value='2026-11-29'
        self.assertFalse(self.cycle()['can_close'])
        with self.assertRaisesRegex(MonthlyGoalError,'último dia'):self.close()
        self.assertFalse((Path(self.tmp.name)/'backups').exists())
        self.clock.return_value='2026-11-30'
        self.assertTrue(self.cycle()['can_close'])
        self.assertIsNone(self.cycle()['closed'])
        self.clock.return_value='2026-12-01'
        self.assertTrue(self.cycle()['can_close'])
        self.close()
        self.assertIsNotNone(self.cycle()['closed'])
        self.assertEqual(TZ.key,'America/Sao_Paulo')

    def test_create_december_last_day_without_closing_november_or_counting_target_as_income(self):
        self.add('scheduled','120','2026-12-04')
        before=self.financial_rows();totals=self.store.snapshot()
        self.store.manage_monthly_goal('create','2026-12','500',request_key='create-dec')
        self.assertEqual(self.financial_rows(),before)
        self.assertIsNone(self.cycle()['closed'])
        self.assertEqual(self.store.snapshot()['monthly_goals']['2026-11'],40000)
        self.clock.return_value='2026-12-01'
        state=self.store.snapshot()
        self.assertEqual(state['monthly_target_cents'],50000)
        self.assertEqual(state['monthly_pending_cents'],12000)
        self.assertEqual(state['mapped_cents'],totals['mapped_cents'])
        self.assertEqual(state['deadline'],'2026-12-31')

    def test_current_month_creation_and_no_overwrite_or_deadline_extension(self):
        self.clock.return_value='2026-11-29'
        with self.assertRaisesRegex(MonthlyGoalError,'último dia'):
            self.store.manage_monthly_goal('create','2026-12','500',request_key='too-early')
        self.clock.return_value='2026-12-01'
        self.store.manage_monthly_goal('create','2026-12','500',request_key='new-dec')
        self.assertTrue(self.store.manage_monthly_goal('create','2026-12','500',request_key='new-dec')['repeated'])
        with self.assertRaisesRegex(MonthlyGoalError,'já tem'):
            self.store.manage_monthly_goal('create','2026-12','600',request_key='duplicate')
        with self.assertRaisesRegex(MonthlyGoalError,'prazo'):
            self.store.manage_monthly_goal('create','2027-01','600',request_key='outside')
        self.clock.return_value='2026-12-31'
        self.assertNotIn('2027-01',self.store.snapshot()['monthly_available_months'])

    def test_close_idempotency_and_stale_review_guard(self):
        self.close()
        before=self.store.export()['tables']
        self.close()
        self.assertEqual(self.store.export()['tables'],before)
        with self.assertRaisesRegex(MonthlyGoalError,'encerrada'):self.close('second-close')

    def test_changed_totals_cannot_be_closed_from_old_dialog(self):
        expected={k:self.cycle()[k] for k in ('target_cents','received_cents','pending_cents')}
        self.add('payment','100','2026-11-30')
        before=self.store.export()['tables']
        with self.assertRaisesRegex(MonthlyGoalError,'valores mudaram'):
            self.store.manage_monthly_goal('close','2026-11',request_key='stale',expected=expected)
        self.assertEqual(self.store.export()['tables'],before)

    def test_backup_failure_prevents_meta_change(self):
        before=self.store.export()['tables']
        (Path(self.tmp.name)/'backups').write_text('synthetic obstruction')
        with self.assertRaisesRegex(MonthlyGoalError,'backup'):self.close()
        self.assertEqual(self.store.export()['tables'],before)

class MonthlyHttpTest(unittest.TestCase):
    def test_authenticated_workflow_and_assets(self):
        import hashlib
        import io
        from http.cookies import SimpleCookie
        from cloud_app import CloudApplication, SESSION_COOKIE
        with tempfile.TemporaryDirectory() as folder, patch('domain.today',return_value='2026-12-01'):
            root=Path(folder);Store(folder,copy.deepcopy(CONFIG))
            (root/'config.json').write_text(json.dumps(CONFIG))
            password='synthetic-monthly-test-only';salt=bytes(range(16))
            (root/'owner-auth.json').write_text(json.dumps({'salt':salt.hex(),'iterations':600000,'password_hash':hashlib.pbkdf2_hmac('sha256',password.encode(),salt,600000).hex()}))
            app=CloudApplication(folder,'https://example.test')
            def request(path,payload=None,cookie=''):
                body=json.dumps(payload).encode() if payload is not None else b'';result={}
                env={'PATH_INFO':path,'REQUEST_METHOD':'POST' if payload is not None else 'GET','HTTP_HOST':'example.test','wsgi.url_scheme':'https','HTTP_COOKIE':cookie,'wsgi.input':io.BytesIO(body),'CONTENT_LENGTH':str(len(body)),'HTTP_ORIGIN':'https://example.test','CONTENT_TYPE':'application/json','HTTP_X_META_REQUEST':'1','REMOTE_ADDR':'127.0.0.1'}
                def start(status,headers):result.update(status=int(status.split()[0]),headers=dict(headers))
                result['body']=b''.join(app(env,start));return result
            self.assertEqual(request('/api/monthly-goal',{'action':'close'})['status'],401)
            login=request('/entrar',{'password':password});cookie=SimpleCookie();cookie.load(login['headers']['Set-Cookie']);header=SESSION_COOKIE+'='+cookie[SESSION_COOKIE].value
            asset=request('/monthly.js',cookie=header);self.assertEqual(asset['status'],200);self.assertIn(b'function openMonthlyClose',asset['body'])
            result=request('/api/monthly-goal',{'action':'create','month':'2026-12','amount':'500','request_key':'http-new-dec'},header)
            self.assertEqual(result['status'],200);state=json.loads(result['body'])['state'];self.assertEqual(state['monthly_target_cents'],50000)
            c=state['monthly_cycles'][0]
            result=request('/api/monthly-goal',{'action':'close','month':'2026-11','request_key':'http-close-nov','expected':{k:c[k] for k in ('target_cents','received_cents','pending_cents')}},header)
            self.assertEqual(result['status'],200)
            closed=json.loads(result['body'])['state']['monthly_cycles'][0]['closed'];self.assertEqual(closed['outcome'],'not_reached')
            error=request('/api/monthly-goal',{'action':'create','month':'2027-01','amount':'500','request_key':'http-outside'},header)
            self.assertEqual(error['status'],400);self.assertIn('prazo',json.loads(error['body'])['error'])
