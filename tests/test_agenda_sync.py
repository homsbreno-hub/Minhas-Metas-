import copy
import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from domain import Store, TZ

CONFIG = json.loads((Path(__file__).parents[1] / 'config.example.json').read_text())
CONFIG.update(owner='Pessoa fictícia', seed=[], schedule=[], monthly_goals={})


class AgendaFollowsEntryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(self.tmp.name, copy.deepcopy(CONFIG))
        today = datetime.now(TZ).date()
        self.today = today.isoformat()
        self.work = (today + timedelta(days=3)).isoformat()
        self.due = (today + timedelta(days=8)).isoformat()
        self.store.command({'entity': 'agenda', 'action': 'create', 'request_key': 'new-job', 'state': 'confirmed',
                            'workplace_id': 'aplus', 'date': self.work, 'amount': '200', 'payment_date': self.due})

    def job(self):
        return self.store.snapshot()['schedule'][0]

    def entry(self):
        return next(r for r in self.store.snapshot()['ledger'] if r['id'] == self.job()['entry_id'])

    def ledger(self, action, key, **extra):
        entry = self.entry()
        return self.store.command({'entity': 'ledger', 'action': action, 'id': entry['id'], 'revision': entry['revision'],
                                   'request_key': key, **extra})

    def test_fixture_is_a_confirmed_job_with_scheduled_entry(self):
        self.assertEqual(self.job()['state'], 'confirmed')
        self.assertEqual((self.entry()['status'], self.entry()['amount_cents']), ('scheduled', 20000))

    def test_cancelling_the_entry_cancels_the_job_and_removes_it_from_totals(self):
        self.ledger('cancel', 'cancel-entry')
        self.assertEqual(self.job()['state'], 'cancelled')
        self.assertEqual(self.entry()['status'], 'cancelled')
        state = self.store.snapshot()
        self.assertEqual(sum(r['amount_cents'] for r in state['ledger'] if r['status'] != 'cancelled'), 0)

    def test_early_payment_completes_the_job_and_counts_once(self):
        self.ledger('receive', 'early-payment', date=self.today)
        job = self.job()
        self.assertEqual(job['state'], 'worked')
        self.assertEqual(self.entry()['status'], 'received')
        rows = [r for r in self.store.snapshot()['ledger'] if r['status'] != 'cancelled']
        self.assertEqual([(r['status'], r['amount_cents']) for r in rows], [('received', 20000)])

    def test_payment_confirmed_through_a_proposal_also_completes_the_job(self):
        proposal = self.store.proposal({'kind': 'receive', 'entry_id': self.entry()['id'], 'date': self.today})
        self.store.apply(proposal)
        self.assertEqual(self.job()['state'], 'worked')
        self.assertEqual(self.entry()['status'], 'received')

    def test_undo_restores_both_entry_and_job(self):
        for action, key, extra in (('cancel', 'undo-cancel', {}), ('receive', 'undo-receive', {'date': self.today})):
            event = self.ledger(action, key, **extra)
            self.assertNotEqual(self.job()['state'], 'confirmed')
            self.store.command({'action': 'undo', 'event_id': event['event_id'], 'request_key': 'undo-of-' + key})
            self.assertEqual(self.job()['state'], 'confirmed')
            self.assertEqual(self.entry()['status'], 'scheduled')

    def test_jobs_without_link_or_already_finished_are_left_alone(self):
        self.store.command({'entity': 'agenda', 'action': 'create', 'request_key': 'idea', 'state': 'possible', 'date': self.work})
        self.ledger('cancel', 'cancel-linked')
        states = sorted(job['state'] for job in self.store.snapshot()['schedule'])
        self.assertEqual(states, ['cancelled', 'possible'])

    def test_stuck_jobs_are_reconciled_when_the_store_opens(self):
        entry = self.entry()
        with self.store.connection() as db:
            db.execute("INSERT INTO entry_versions VALUES(?,1,NULL,'cancelled')", (entry['id'],))
        self.assertEqual(self.job()['state'], 'confirmed')
        reopened = Store(self.tmp.name, copy.deepcopy(CONFIG))
        self.assertEqual(reopened.snapshot()['schedule'][0]['state'], 'cancelled')
        with reopened.connection() as db:
            events = db.execute("SELECT COUNT(*) FROM action_events WHERE request_key LIKE 'reconcile:%'").fetchone()[0]
        self.assertEqual(events, 1)
        again = Store(self.tmp.name, copy.deepcopy(CONFIG))
        with again.connection() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM action_events WHERE request_key LIKE 'reconcile:%'").fetchone()[0], 1)

    def test_stuck_paid_job_becomes_finished_when_the_store_opens(self):
        entry = self.entry()
        with self.store.connection() as db:
            db.execute("UPDATE ledger SET status='received', received_on=? WHERE id=?", (self.today, entry['id']))
        reopened = Store(self.tmp.name, copy.deepcopy(CONFIG))
        self.assertEqual(reopened.snapshot()['schedule'][0]['state'], 'worked')
        self.assertEqual(reopened.snapshot()['schedule'][0]['entry_id'], entry['id'])


if __name__ == '__main__':
    unittest.main()
