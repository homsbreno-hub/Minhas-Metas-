import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from calculations import income_category
from domain import Store
from ai_agent import PROPERTIES, validate_answer
import test_evolucao as fixtures
from acesso_ficticio import corpo

CONFIG=copy.deepcopy(fixtures.CONFIG)
CONFIG['monthly_goals']={'2026-12':50000}


class IncomeCategoriesTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.store=Store(self.tmp.name,copy.deepcopy(CONFIG))
        self.clock=patch('domain.today',return_value='2026-12-05');self.clock.start();self.addCleanup(self.clock.stop)

    def add(self,source,amount,category=None,status='pending',key=None,day='2026-12-04'):
        p={'kind':status,'source':source,'amounts':[amount],'date':day,'label':'Exemplo fictício'}
        if category is not None:p['income_category']=category
        if key:p['request_key']=key
        ident=self.store.proposal(p);self.store.apply(ident);return ident

    def test_legacy_neteasy_is_project_without_rewriting_any_record(self):
        with self.store.connection() as db:
            for i,day in enumerate(['2026-12-04','2026-12-31']):
                db.execute("INSERT INTO ledger VALUES(?, 'NetEasy','Parcela fictícia',15000,'pending',NULL,?,NULL,'fixture',?)",('legacy-'+str(i),day,'fixture-'+str(i)))
        before=self.store.export()['tables']
        s=self.store.snapshot('2026-12-05')
        self.assertEqual(s['monthly_pending_cents'],0)
        self.assertEqual(s['pending_cents'],30000)
        self.assertEqual({r['income_category'] for r in s['ledger']},{'project'})
        self.assertEqual(self.store.export()['tables'],before)

    def test_three_categories_monthly_only_freelance_general_contains_all_once(self):
        self.add('Empresa fictícia','100','salary')
        self.add('Cliente fictício','200','project')
        self.add('Restaurante fictício','80','freelance')
        s=self.store.snapshot()
        self.assertEqual(s['pending_cents'],38000)
        self.assertEqual(s['monthly_pending_cents'],8000)
        self.assertEqual(s['monthly_gap_cents'],42000)
        reopened=Store(self.tmp.name,copy.deepcopy(CONFIG)).snapshot()
        self.assertEqual({r['source']:r['income_category'] for r in reopened['ledger']},{'Empresa fictícia':'salary','Cliente fictício':'project','Restaurante fictício':'freelance'})
        self.assertEqual(reopened['mapped_cents'],s['mapped_cents'])
        for category,total in [('salary',10000),('project',20000),('freelance',8000)]:
            report=self.store.report({'income_category':category})
            self.assertEqual(report['totals']['mapped_cents'],total)

    def test_receipt_reschedule_cancel_and_undo_preserve_project_category(self):
        self.add('Cliente fictício','200','project')
        def job():return self.store.snapshot()['ledger'][0]
        row=job()
        self.store.command({'action':'reschedule','id':row['id'],'revision':row['revision'],'date':'2026-12-06','request_key':'reschedule-category'})
        self.assertEqual(job()['income_category'],'project')
        row=job();self.store.command({'action':'receive','id':row['id'],'revision':row['revision'],'date':'2026-12-05','request_key':'receive-category'})
        self.assertEqual(self.store.snapshot()['monthly_received_cents'],0)
        self.assertEqual(self.store.snapshot()['received_cents'],20000)
        row=job();r=self.store.command({'action':'cancel','id':row['id'],'revision':row['revision'],'request_key':'cancel-category'})
        self.assertEqual(job()['income_category'],'project')
        self.store.command({'action':'undo','event_id':r['event_id'],'request_key':'undo-category'})
        self.assertEqual(job()['status'],'received');self.assertEqual(job()['income_category'],'project')

    def test_idempotency_validation_and_month_closing_use_same_category(self):
        ident=self.add('Cliente fictício','1000','project',key='same-project')
        self.store.apply(ident)
        self.assertEqual(len(self.store.snapshot()['ledger']),1)
        before=self.store.export()['tables']
        with self.assertRaisesRegex(ValueError,'Salário'):
            self.add('Outra origem','100','invalid-category')
        self.assertEqual(self.store.export()['tables'],before)
        with patch('domain.today',return_value='2026-12-31'):
            c=self.store.snapshot()['monthly_cycles'][0]
            self.assertEqual(c['pending_cents'],0)
            self.store.manage_monthly_goal('close','2026-12',request_key='close-fixture',expected={k:c[k] for k in ('target_cents','received_cents','pending_cents')})
            self.assertEqual(self.store.snapshot()['monthly_cycles'][0]['closed']['outcome'],'not_reached')

    def test_explicit_category_and_confirmed_source_rules(self):
        self.assertEqual(income_category({'source':' FELHEN '}),'salary')
        self.assertEqual(income_category({'source':'Net Easy'}),'project')
        self.assertEqual(income_category({'source':'Freela legado'}),'freelance')
        self.assertEqual(income_category({'source':'Cliente genérico','income_category':'project'}),'project')
        self.assertEqual(income_category({'source':'Empresa genérica','income_category':'salary'}),'salary')

    def test_ai_requires_category_for_unknown_new_origin(self):
        a={key:None for key in PROPERTIES};a.update(reply='Exemplo',kind='scheduled',source='Cliente fictício',date='2026-12-10',amounts=['100'],ticket_refs=[])
        reply,p=validate_answer(a,self.store.snapshot(),[])
        self.assertIsNone(p);self.assertIn('Salário, Projeto ou Freelance',reply)
        a['income_category']='project'
        _,p=validate_answer(a,self.store.snapshot(),[])
        self.assertEqual(p['income_category'],'project')
        self.assertNotIn('work_date',p)


class IncomeCategoriesHttpTest(unittest.TestCase):
    def test_authenticated_form_and_project_without_work_date(self):
        from http.cookies import SimpleCookie
        from cloud_app import SESSION_COOKIE
        f=fixtures.PrivacyTest('test_writes_locked');f.setUp();self.addCleanup(f.doCleanups)
        login=f.request('/entrar','POST',corpo(f.password));cookie=SimpleCookie();cookie.load(login['headers']['Set-Cookie']);header=SESSION_COOKIE+'='+cookie[SESSION_COOKIE].value
        page=f.request('/',cookie=header)
        self.assertIn(b'id="job-category"',page['body'])
        for kind in ('salary','project','freelance'):
            self.assertIn(('value="'+kind+'"').encode(),page['body'])
        response=f.request('/api/propose','POST',{'kind':'pending','source':'Cliente fictício','amounts':['100'],'date':'2026-12-10','income_category':'project','request_key':'http-project'},header)
        self.assertEqual(response['status'],200);ident=json.loads(response['body'])['id']
        result=f.request('/api/apply','POST',{'id':ident,'revision':0},header)
        self.assertEqual(result['status'],200)
        entry=json.loads(result['body'])['state']['ledger'][0]
        self.assertEqual(entry['income_category'],'project')
        self.assertIsNone(entry['work_on'])
        self.assertEqual(f.request('/api/state')['status'],401)
