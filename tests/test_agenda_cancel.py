import copy
import hashlib
import io
import json
import tempfile
import unittest
from http.cookies import SimpleCookie
from pathlib import Path

from cloud_app import CloudApplication, SESSION_COOKIE
from domain import Store
from acesso_ficticio import criar_usuario, corpo

CONFIG = json.loads((Path(__file__).parents[1] / 'config.example.json').read_text())
CONFIG.update(owner='Pessoa ficticia', seed=[], schedule=[{'place':'Local ficticio','date':'2026-11-01','status':'Confirmado','time_note':'A confirmar'}])


class AgendaCancellationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(self.tmp.name, copy.deepcopy(CONFIG))

    def job(self):
        return self.store.snapshot()['schedule'][0]

    def cancel(self, key='cancel-fixture'):
        job = self.job()
        return self.store.command({'entity':'agenda','action':'cancel','id':job['id'],'revision':job['revision'],'request_key':key})

    def payload(self, changes):
        job = self.job()
        with self.store.connection() as db:
            old = json.loads(db.execute('SELECT payload FROM agenda WHERE id=?',(job['id'],)).fetchone()[0])
            db.execute('UPDATE agenda SET payload=? WHERE id=?',(json.dumps({**old, **changes}),job['id']))
        return job['id']

    def rows(self, table):
        with self.store.connection() as db:
            return [tuple(r) for r in db.execute('SELECT * FROM '+table)]

    def linked_entry(self, received=False):
        ident = self.store.proposal({'kind':'payment' if received else 'scheduled','source':'Freela ficticio','label':'Preservar','date':'2026-11-01','amounts':['100'],'request_key':'entry-fixture'})
        self.store.apply(ident)
        entry = self.store.snapshot()['ledger'][0]
        self.payload({'entry_id':entry['id']})
        return entry

    def test_unlinked_cancel_is_audited_idempotent_and_survives_restart(self):
        ledger = self.rows('ledger')
        event = self.cancel()
        self.assertEqual(self.job()['state'],'cancelled')
        self.assertEqual(self.rows('ledger'),ledger)
        events = self.rows('action_events')
        self.assertEqual(len(events),1)
        repeated = self.cancel()
        self.assertTrue(repeated['repeated'])
        self.assertEqual(repeated['event_id'],event['event_id'])
        self.assertEqual(self.rows('action_events'),events)
        reopened = Store(self.tmp.name,copy.deepcopy(CONFIG))
        self.assertEqual(reopened.snapshot()['schedule'][0]['state'],'cancelled')

    def test_cancel_missing_link_preserves_payload_and_unrelated_finances(self):
        self.linked_entry()
        self.payload({'entry_id':'historical-missing-entry'})
        before = self.job()
        ledger = self.rows('ledger')
        result = self.cancel()
        self.assertEqual(self.job()['state'],'cancelled')
        self.assertEqual(self.job()['entry_id'],'historical-missing-entry')
        self.assertEqual(self.rows('ledger'),ledger)
        self.store.command({'action':'undo','event_id':result['event_id'],'request_key':'undo-orphan'})
        after = self.job()
        self.assertEqual(after['state'],before['state'])
        self.assertEqual(after['entry_id'],before['entry_id'])
        self.assertEqual(self.rows('ledger'),ledger)

    def test_linked_cancel_preserves_original_ledger_and_can_be_undone(self):
        self.linked_entry()
        ledger = self.rows('ledger')
        result = self.cancel()
        self.assertEqual(self.rows('ledger'),ledger)
        self.assertEqual(self.store.snapshot()['ledger'][0]['status'],'cancelled')
        self.store.command({'action':'undo','event_id':result['event_id'],'request_key':'undo-linked'})
        self.assertEqual(self.job()['state'],'confirmed')
        self.assertEqual(self.store.snapshot()['ledger'][0]['status'],'scheduled')
        self.assertEqual(self.rows('ledger'),ledger)

    def test_received_link_blocks_cancel_without_mutating_any_table(self):
        self.linked_entry(received=True)
        before = self.store.export()['tables']
        with self.assertRaisesRegex(ValueError,'já foi pago'):
            self.cancel()
        self.assertEqual(self.store.export()['tables'],before)

    def test_snapshot_uses_database_identity_and_revision(self):
        ident = self.payload({'id':'legacy-payload-id','revision':99})
        job = self.job()
        self.assertEqual(job['id'],ident)
        self.assertEqual(job['revision'],0)
        self.cancel()
        self.assertEqual(self.job()['state'],'cancelled')
        self.assertEqual(self.job()['revision'],1)


class AgendaCancellationHttpTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        folder = Path(self.tmp.name)
        Store(folder,copy.deepcopy(CONFIG))
        (folder/'config.json').write_text(json.dumps(CONFIG))
        self.password = 'senha-ficticia-apenas-teste'
        salt = bytes(range(16))
        auth = {'salt':salt.hex(),'iterations':600000,'password_hash':hashlib.pbkdf2_hmac('sha256',self.password.encode(),salt,600000).hex()}
        (folder/'owner-auth.json').write_text(json.dumps(auth));criar_usuario(folder, auth, senha=self.password)
        self.app = CloudApplication(folder,'https://example.test')
        login = self.request('/entrar',corpo(self.password))
        cookie = SimpleCookie();cookie.load(login['headers']['Set-Cookie'])
        self.cookie = SESSION_COOKIE+'='+cookie[SESSION_COOKIE].value

    def request(self,path,payload=None,raw=None):
        body = raw if raw is not None else json.dumps(payload).encode()
        result = {}
        env = {'PATH_INFO':path,'REQUEST_METHOD':'POST','HTTP_HOST':'example.test','wsgi.url_scheme':'https','HTTP_COOKIE':getattr(self,'cookie',''),'wsgi.input':io.BytesIO(body),'CONTENT_LENGTH':str(len(body)),'HTTP_ORIGIN':'https://example.test','CONTENT_TYPE':'application/json','HTTP_X_META_REQUEST':'1','REMOTE_ADDR':'127.0.0.1'}
        def start(status,headers): result.update(status=int(status.split()[0]),headers=dict(headers))
        result['body'] = json.loads(b''.join(self.app(env,start)))
        return result

    def test_http_reports_received_guard_and_preserves_data(self):
        store = self.app.server.store
        ident = store.proposal({'kind':'payment','source':'Freela ficticio','date':'2026-11-01','amounts':['100'],'request_key':'paid-fixture'})
        store.apply(ident)
        job = store.snapshot()['schedule'][0]
        with store.connection() as db:
            payload = json.loads(db.execute('SELECT payload FROM agenda WHERE id=?',(job['id'],)).fetchone()[0])
            payload['entry_id'] = store.snapshot()['ledger'][0]['id']
            db.execute('UPDATE agenda SET payload=? WHERE id=?',(json.dumps(payload),job['id']))
        before = store.export()['tables']
        response = self.request('/api/action',{'entity':'agenda','action':'cancel','id':job['id'],'revision':job['revision'],'request_key':'http-cancel'})
        self.assertEqual(response['status'],400)
        self.assertEqual(response['body']['error'],'Este trabalho já foi pago. Confira o recebimento antes de cancelar.')
        self.assertEqual(store.export()['tables'],before)

    def test_malformed_json_keeps_generic_error(self):
        response = self.request('/api/action',raw=b'{"private":"SYNTHETIC-SECRET",')
        self.assertEqual(response['status'],400)
        self.assertNotIn('SYNTHETIC-SECRET',json.dumps(response))
        self.assertNotIn('Traceback',json.dumps(response))


if __name__ == '__main__': unittest.main()
