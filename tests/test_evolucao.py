import copy
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from http.cookies import SimpleCookie
from calculations import commission_divisor, shift_amounts, goal_totals
from domain import Store
from cloud_app import CloudApplication, SESSION_COOKIE
from acesso_ficticio import criar_usuario, corpo

CONFIG=json.loads((Path(__file__).parents[1]/'config.example.json').read_text())
CONFIG.update(owner='Pessoa fictícia',seed=[],schedule=[])

class FinanceTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.store=Store(self.tmp.name,copy.deepcopy(CONFIG))
    def action(self,payload):
        ident=self.store.proposal(payload);return self.store.apply(ident)
    def start(self,day='2026-11-13',place='rt166',**kw):
        self.action(dict(kind='start',date=day,start_time='10:00',workplace_id=place,**kw))
    def test_rule_boundary(self):
        self.assertEqual(commission_divisor('rt166','2026-11-12',11),11)
        self.assertEqual(commission_divisor('rt166','2026-11-13',11),33)
        self.assertIsNone(commission_divisor('aplus','2026-11-13',None))
    def test_hourly_unchanged(self):
        old=shift_amounts(300,2200,0,11000,11);new=shift_amounts(300,2200,0,11000,33)
        self.assertEqual((old['total_cents'],new['total_cents']),(12000,11333))
        self.assertEqual(old['hourly_cents'],new['hourly_cents'])
        self.assertEqual(shift_amounts(1,2200,0,0,33)['hourly_cents'],37)
    def test_new_turn(self):
        self.start();self.assertEqual(self.store.snapshot()['active_shift']['commission_divisor'],33)
    def test_old_turn(self):
        self.start('2026-11-12');self.assertEqual(self.store.snapshot()['active_shift']['commission_divisor'],11)
    def test_total_consolidated_wins(self):
        self.start();self.action(dict(kind='tickets',amounts=['110']))
        self.action(dict(kind='close',date='2026-11-13',end_time='15:00',payment_date='2026-11-14',closed_total='330'))
        row=self.store.snapshot()['ledger'][0]
        self.assertEqual(row['amount_cents'],12000)
        self.assertEqual(row['shift_detail']['sales_cents'],33000)
        with self.store.connection() as db:self.assertEqual(db.execute('select count(*) from tickets').fetchone()[0],1)
    def test_fixed_detail(self):
        # Turno de valor fixo aberto numa versão anterior (hoje o início é recusado: turno só por hora).
        from same_job_answer import legacy_fixed_shift
        legacy_fixed_shift(self.store,'aplus','2026-11-13','10:00',18000)
        self.action(dict(kind='close',date='2026-11-13',end_time='15:00',payment_date='2026-11-14'))
        d=self.store.snapshot()['ledger'][0]['shift_detail']
        self.assertEqual(d['fixed_cents'],18000);self.assertEqual(d['total_cents'],18000)
    def test_cancellation_preserves_row(self):
        self.start();self.action(dict(kind='tickets',amounts=['110']))
        ticket=self.store.snapshot()['active_shift']['tickets'][0]
        self.action(dict(kind='ticket_delete',ticket_id=ticket['id']))
        self.assertEqual(self.store.snapshot()['active_shift']['sales_cents'],0)
        with self.store.connection() as db:
            self.assertEqual(db.execute('select count(*) from tickets').fetchone()[0],1)
            self.assertEqual(db.execute('select count(*) from ticket_cancellations').fetchone()[0],1)
        self.assertIn('ticket_cancellations',self.store.export()['tables'])
    def test_consolidated_cancellation_guard(self):
        self.start();self.action(dict(kind='tickets',amounts=['110']))
        ticket=self.store.snapshot()['active_shift']['tickets'][0]
        self.action(dict(kind='close',date='2026-11-13',end_time='15:00',payment_date='2026-11-14',closed_total='330'))
        with self.assertRaisesRegex(ValueError,'consolidado'):self.action(dict(kind='ticket_delete',ticket_id=ticket['id']))
        with self.store.connection() as db:self.assertEqual(db.execute('select count(*) from ticket_cancellations').fetchone()[0],0)
    def test_manual_idempotency(self):
        p=dict(kind='payment',source='Freela fictício',label='Exemplo',date='2026-11-14',amounts=['100'],request_key='exemplo')
        a=self.store.proposal(p);self.store.apply(a);b=self.store.proposal(p);self.store.apply(b)
        self.assertEqual(a,b);self.assertEqual(len(self.store.snapshot()['ledger']),1)
    def test_received_idempotency(self):
        self.action(dict(kind='pending',source='Freela fictício',label='Exemplo',date='2026-11-14',amounts=['100']))
        entry=self.store.snapshot()['ledger'][0]['id']
        for i in range(2):self.action(dict(kind='receive',entry_id=entry,date='2026-11-14'))
        self.assertEqual(len(self.store.snapshot()['ledger']),1)
    def test_month_rollover(self):
        rows=[dict(source='Freela',status='received',received_on='2026-11-30',due_on=None,amount_cents=10000),dict(source=' FELHEN ',status='received',received_on='2026-11-30',due_on=None,amount_cents=50000),dict(source='Freela',status='received',received_on='2026-12-01',due_on=None,amount_cents=20000)]
        nov=goal_totals(rows,'2026-11-30','2026-10-08','2026-12-31',3000000,30000)
        dec=goal_totals(rows,'2026-12-01','2026-10-08','2026-12-31',3000000,30000)
        self.assertEqual(nov['monthly_received_cents'],10000);self.assertEqual(dec['monthly_received_cents'],20000)
        self.assertEqual(dec['received_cents'],80000)

class PrivacyTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);folder=Path(self.tmp.name)
        Store(folder,copy.deepcopy(CONFIG));(folder/'config.json').write_text(json.dumps(CONFIG))
        salt=bytes(range(16));self.password='senha-apenas-ficticia-123'
        auth={'salt':salt.hex(),'iterations':600000,'password_hash':hashlib.pbkdf2_hmac('sha256',self.password.encode(),salt,600000).hex()}
        (folder/'owner-auth.json').write_text(json.dumps(auth));criar_usuario(folder, auth);self.app=CloudApplication(folder,'https://example.test')
    def request(self,path,method='GET',payload=None,cookie=''):
        body=json.dumps(payload).encode() if payload is not None else b'';result={}
        env={'PATH_INFO':path,'REQUEST_METHOD':method,'HTTP_HOST':'example.test','wsgi.url_scheme':'https','HTTP_COOKIE':cookie,'wsgi.input':io.BytesIO(body),'CONTENT_LENGTH':str(len(body)),'HTTP_ORIGIN':'https://example.test','CONTENT_TYPE':'application/json','HTTP_X_META_REQUEST':'1','REMOTE_ADDR':'127.0.0.1'}
        def start(status,headers):result.update(status=int(status.split()[0]),headers=dict(headers))
        result['body']=b''.join(self.app(env,start));return result
    def test_landing_private(self):
        r=self.request('/');self.assertEqual(r['status'],200)
        self.assertIn('Assinar o plano mensal'.encode(),r['body']);self.assertNotIn('Pessoa fictícia'.encode(),r['body'])
        self.assertNotIn(b'/api/state',r['body']);self.assertIn('no-store',r['headers']['Cache-Control'])
    def test_data_endpoints_locked(self):
        for path in ['/api/state','/api/history','/api/export','/api/context','/api/report']:
            with self.subTest(path=path):self.assertEqual(self.request(path)['status'],401)
        self.assertEqual(self.request('/data/metas.sqlite3')['status'],303)
        self.assertEqual(self.request('/photo/inventada')['status'],303)
    def test_writes_locked(self):
        self.assertEqual(self.request('/api/propose','POST',{'kind':'payment'})['status'],401)
    def test_password_login_logout(self):
        self.assertNotIn(b'type="email"',self.request('/')['body'])
        self.assertEqual(self.request('/entrar','POST',corpo('senha-ficticia-errada'))['status'],400)
        r=self.request('/entrar','POST',corpo(self.password));self.assertEqual(r['status'],200)
        cookie=SimpleCookie();cookie.load(r['headers']['Set-Cookie']);header=SESSION_COOKIE+'='+cookie[SESSION_COOKIE].value
        data=self.request('/api/state',cookie=header);self.assertEqual(data['status'],200)
        self.assertEqual(json.loads(data['body'])['owner'],'Pessoa fictícia')
        self.assertEqual(self.request('/sair','POST',{},header)['status'],200)
        self.assertEqual(self.request('/api/state',cookie=header)['status'],401)
    def test_invalid_session(self):
        self.assertEqual(self.request('/api/state',cookie=SESSION_COOKIE+'=inexistente')['status'],401)
    def test_landing_assets(self):
        for path in ['/landing.css','/login.js','/lion-mark.webp']:
            with self.subTest(path=path):self.assertEqual(self.request(path)['status'],200)
    def test_visitor_cannot_read_panel_assets_and_landing_is_clean(self):
        for path in ['/tokens.css','/style.css','/cloud.css','/cloud.js','/app.js']:
            with self.subTest(path=path):
                blocked=self.request(path)
                self.assertEqual(blocked['status'],303)
                self.assertEqual(blocked['headers']['Location'],'/entrar')
        for path in ['/','/entrar']:
            page=self.request(path)['body'].decode()
            self.assertIn('landing.css',page)
            self.assertNotIn('cloud.css',page)
            self.assertNotIn('cloud.js',page)
            self.assertNotIn('comiss',page.lower())
        r=self.request('/entrar','POST',corpo(self.password))
        cookie=SimpleCookie();cookie.load(r['headers']['Set-Cookie']);header=SESSION_COOKIE+'='+cookie[SESSION_COOKIE].value
        for path in ['/tokens.css','/style.css','/cloud.css','/cloud.js']:
            with self.subTest(owner=path):self.assertEqual(self.request(path,cookie=header)['status'],200)
        panel=self.request('/',cookie=header)['body'].decode()
        self.assertIn('/cloud.css',panel)
        self.assertIn('/cloud.js',panel)

if __name__=='__main__':unittest.main()
