import copy
import json
import sqlite3
import tempfile
import threading
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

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

    def duplicate_job(self):
        job = self.job()
        with self.store.connection() as db:
            payload = db.execute('SELECT payload FROM agenda WHERE id=?', (job['id'],)).fetchone()[0]
            db.execute("INSERT INTO agenda VALUES('agenda-duplicada',?,0)", (payload,))

    def states(self, store=None):
        return sorted(job['state'] for job in (store or self.store).snapshot()['schedule'])

    def test_every_job_linked_to_the_entry_follows_and_undo_restores_all(self):
        self.duplicate_job()
        event = self.ledger('receive', 'receive-duplicated', date=self.today)
        self.assertEqual(self.states(), ['worked', 'worked'])
        reopened = Store(self.tmp.name, copy.deepcopy(CONFIG))
        self.assertEqual(self.states(reopened), ['worked', 'worked'])
        reopened.command({'action': 'undo', 'event_id': event['event_id'], 'request_key': 'undo-duplicated'})
        self.assertEqual(self.states(reopened), ['confirmed', 'confirmed'])
        self.assertEqual(self.entry()['status'], 'scheduled')
        again = Store(self.tmp.name, copy.deepcopy(CONFIG))
        self.assertEqual(self.states(again), ['confirmed', 'confirmed'])

    def test_cancelling_reaches_duplicated_jobs_too(self):
        self.duplicate_job()
        self.ledger('cancel', 'cancel-duplicated')
        self.assertEqual(self.states(), ['cancelled', 'cancelled'])

    def test_job_with_a_link_to_a_missing_entry_gets_a_real_entry_when_edited(self):
        job = self.job()
        with self.store.connection() as db:
            db.execute('PRAGMA foreign_keys=OFF')
            for table in ('job_dates', 'entry_versions', 'entry_notes', 'payment_checks'):
                db.execute(f'DELETE FROM {table} WHERE entry_id=?', (job['entry_id'],))
            db.execute('DELETE FROM ledger WHERE id=?', (job['entry_id'],))
        self.assertEqual(self.store.snapshot()['ledger'], [])
        job = self.job()
        event = self.store.command({'entity': 'agenda', 'action': 'edit', 'id': job['id'], 'revision': job['revision'],
                                    'request_key': 'edit-orphan', 'amount': '350'})
        edited = self.job()
        rows = self.store.snapshot()['ledger']
        self.assertEqual([(r['id'], r['status'], r['amount_cents']) for r in rows], [(edited['entry_id'], 'scheduled', 35000)])
        self.assertNotEqual(edited['entry_id'], job['entry_id'])
        self.store.command({'action': 'undo', 'event_id': event['event_id'], 'request_key': 'undo-edit-orphan'})
        after_undo = self.store.snapshot()
        self.assertEqual([r['status'] for r in after_undo['ledger']], ['cancelled'])
        self.assertEqual(after_undo['pending_cents'], 0)
        self.assertEqual(self.job()['entry_id'], job['entry_id'])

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

    def stuck_jobs(self, count=8):
        """Agendas ainda abertas com o lançamento já cancelado, como as deixadas pela versão anterior."""
        with self.store.connection() as db:
            payload = json.loads(db.execute('SELECT payload FROM agenda').fetchone()[0])
            db.execute("INSERT INTO entry_versions VALUES(?,1,NULL,'cancelled')", (payload['entry_id'],))
            for index in range(count - 1):
                db.execute('INSERT INTO agenda VALUES(?,?,0)', (f'agenda-presa-{index}', json.dumps(payload)))

    def test_reconciliation_reads_and_writes_inside_one_write_transaction(self):
        """Sem isso, dois processos subindo juntos leem a mesma agenda como aberta e o segundo falha ao gravar o mesmo evento."""
        self.stuck_jobs()
        seen = []
        original = Store._reconcile_agenda

        def watched(store, db):
            other = sqlite3.connect(store.db_path, timeout=0)
            try:
                other.execute('BEGIN IMMEDIATE')
                other.rollback()
                seen.append('outro processo poderia gravar')
            except sqlite3.OperationalError:
                seen.append('escrita reservada')
            finally:
                other.close()
            return original(store, db)

        for config in (CONFIG, {**CONFIG, 'schedule': [{'place': 'Local fictício', 'date': self.work, 'status': 'Confirmado', 'time_note': 'A confirmar'}]}):
            with patch.object(Store, '_reconcile_agenda', watched):
                Store(self.tmp.name, copy.deepcopy(config))
        self.assertEqual(seen, ['escrita reservada'] * 2)

    def test_stores_opening_together_reconcile_once_and_none_fails(self):
        for round_ in range(5):
            with tempfile.TemporaryDirectory() as folder:
                self.tmp.name, previous = folder, self.tmp.name
                try:
                    self.store = Store(folder, copy.deepcopy(CONFIG))
                    self.store.command({'entity': 'agenda', 'action': 'create', 'request_key': 'new-job', 'state': 'confirmed',
                                        'workplace_id': 'aplus', 'date': self.work, 'amount': '200', 'payment_date': self.due})
                    self.stuck_jobs()
                    ready, errors = threading.Barrier(4), []

                    def open_store():
                        try:
                            ready.wait(timeout=5)
                            Store(folder, copy.deepcopy(CONFIG))
                        except Exception as error:  # qualquer falha de abertura reprova
                            errors.append(repr(error))

                    workers = [threading.Thread(target=open_store) for _ in range(4)]
                    for worker in workers:
                        worker.start()
                    for worker in workers:
                        worker.join()
                    self.assertEqual(errors, [], f'rodada {round_}')
                    with self.store.connection() as db:
                        self.assertEqual(db.execute("SELECT COUNT(*) FROM action_events WHERE request_key LIKE 'reconcile:%'").fetchone()[0], 8)
                        self.assertEqual({json.loads(r[0])['state'] for r in db.execute('SELECT payload FROM agenda')}, {'cancelled'})
                finally:
                    self.tmp.name = previous

    def test_stuck_paid_job_becomes_finished_when_the_store_opens(self):
        entry = self.entry()
        with self.store.connection() as db:
            db.execute("UPDATE ledger SET status='received', received_on=? WHERE id=?", (self.today, entry['id']))
        reopened = Store(self.tmp.name, copy.deepcopy(CONFIG))
        self.assertEqual(reopened.snapshot()['schedule'][0]['state'], 'worked')
        self.assertEqual(reopened.snapshot()['schedule'][0]['entry_id'], entry['id'])


if __name__ == '__main__':
    unittest.main()
