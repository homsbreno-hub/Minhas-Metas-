"""Rei 3 (3.16.0), fatia S3: hábitos sem gravar nada (D10, A6, A10). Contrato em docs/rei3/contratos.md, seção 6.4.

Dados fictícios. ``rei_habits`` é puro; um caso passa pelo retrato oficial (``Store.snapshot``, base temporária) para provar
que o formato real do retrato serve. A paridade com ``static/insights.js`` está em ``tests/test_rei3_paridade_prazo.cjs``.
"""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import chat_rules  # noqa: E402
import operations  # noqa: E402
import rei_habits  # noqa: E402
from domain import Store  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
TODAY = '2027-01-20'
N = [0]


def row(source, cents, status='received', work_on='2027-01-05', received_on=None, due_on=None, category='freelance', label='Exemplo',
        exact=True, shift_id=None, created=None):
    N[0] += 1
    if status == 'received' and received_on is None:
        received_on = work_on
    return {'id': f'e{N[0]}', 'source': source, 'label': label, 'amount_cents': cents, 'status': status, 'received_on': received_on,
            'due_on': due_on, 'shift_id': shift_id, 'created_at': created or f'2027-01-01T10:{N[0] % 60:02d}:00-03:00',
            'income_category': category, 'work_on': work_on, 'received_date_exact': exact}


def state(ledger, workplaces=None, **extra):
    base = {'date': TODAY, 'month': '2027-01', 'ledger': ledger, 'workplaces': workplaces or [], 'gap_cents': 100000}
    base.update(extra)
    return base


def place(name, mode='fixed', payment_days=None, commission_divisor=None, category='freelance'):
    return {'id': name.lower().replace(' ', '-'), 'name': name, 'mode': mode, 'amount_cents': 0, 'commission_divisor': commission_divisor,
            'category': category, 'payment_days': payment_days, 'agreement_notes': ''}


def bar_state():
    """"Bar Fictício": 5 trabalhos de R$ 200,00 e 1 de R$ 350,00 (plano, S3)."""
    days = ['2027-01-02', '2027-01-04', '2027-01-06', '2027-01-08', '2027-01-10']
    ledger = [row('Bar Fictício', 20000, work_on=d) for d in days] + [row('Bar Fictício', 35000, work_on='2027-01-12')]
    return state(ledger)


class AmountTest(unittest.TestCase):
    def test_most_frequent_amount_wins(self):
        out = rei_habits.compute(bar_state(), 'Bar Fictício')
        self.assertEqual(out['amount_cents'], 20000)
        self.assertEqual(out['amount_samples'], 5)

    def test_source_is_compared_by_place_key(self):
        self.assertEqual(rei_habits.compute(bar_state(), '  bar   FICTICIO ')['amount_cents'], 20000)

    def test_one_sample_gives_no_button(self):
        out = rei_habits.compute(state([row('Café Fictício', 30000)]), 'Café Fictício')
        self.assertIsNone(out['amount_cents'])
        self.assertEqual(out['amount_samples'], 1)

    def test_two_samples_are_enough(self):
        out = rei_habits.compute(state([row('Café Fictício', 30000), row('Café Fictício', 30000, work_on='2027-01-09')]), 'Café Fictício')
        self.assertEqual(out['amount_cents'], 30000)

    def test_only_jobs_count_not_any_row(self):
        """Contar linha em vez de trabalho (mutação): cancelado, agendado, lote, salário, projeto, futuro e sem data de trabalho
        não são trabalhos de freela; com eles, R$ 350,00 venceria."""
        ledger = bar_state()['ledger'][:2] + [
            row('Bar Fictício', 35000, status='cancelled'), row('Bar Fictício', 35000, status='cancelled'),
            row('Bar Fictício', 35000, status='scheduled', due_on='2027-01-30', received_on=None),
            row('Bar Fictício', 35000, label='Primeiro lote de dezembro'), row('Bar Fictício', 35000, label='PAGAMENTO CONJUNTO'),
            row('Bar Fictício', 35000, label='Sábado + domingo'),
            row('Bar Fictício', 35000, category='salary'), row('Bar Fictício', 35000, category='project'),
            row('Bar Fictício', 35000, status='pending', work_on='2027-01-25', due_on='2027-02-01'),
            row('Bar Fictício', 35000, work_on=None, received_on='2027-01-03'),
        ]
        out = rei_habits.compute(state(ledger), 'Bar Fictício')
        self.assertEqual((out['amount_cents'], out['amount_samples']), (20000, 2))

    def test_batch_row_from_a_shift_is_a_job(self):
        ledger = [row('Bar Fictício', 30000, label='Primeiro lote', shift_id='t1'), row('Bar Fictício', 30000, label='Primeiro lote', shift_id='t2')]
        self.assertEqual(rei_habits.compute(state(ledger), 'Bar Fictício')['amount_cents'], 30000)

    def test_pending_jobs_count(self):
        ledger = [row('Bar Fictício', 30000, status='pending', due_on='2027-01-30'), row('Bar Fictício', 30000, status='pending', due_on='2027-01-31')]
        self.assertEqual(rei_habits.compute(state(ledger), 'Bar Fictício')['amount_cents'], 30000)

    def test_tie_goes_to_the_most_recent(self):
        ledger = [row('Bar Fictício', 20000, work_on='2027-01-02'), row('Bar Fictício', 20000, work_on='2027-01-03'),
                  row('Bar Fictício', 25000, work_on='2027-01-04'), row('Bar Fictício', 25000, work_on='2027-01-11')]
        self.assertEqual(rei_habits.compute(state(ledger), 'Bar Fictício')['amount_cents'], 25000)
        self.assertEqual(rei_habits.compute(state(list(reversed(ledger))), 'Bar Fictício')['amount_cents'], 25000)

    def test_hourly_or_commission_place_has_no_amount(self):
        ledger = bar_state()['ledger']
        for wp in (place('Bar Fictício', mode='hourly'), place('Bar Fictício', commission_divisor=11)):
            out = rei_habits.compute(state(ledger, [wp]), 'Bar Fictício')
            self.assertIsNone(out['amount_cents'])
            self.assertEqual(out['term_days'], 0)  # o prazo continua (trabalho e recebimento no mesmo dia)

    def test_unknown_or_empty_source(self):
        empty = {'amount_cents': None, 'amount_samples': 0, 'term_days': None, 'term_from': None}
        self.assertEqual(rei_habits.compute(bar_state(), 'Outro Lugar'), empty)
        self.assertEqual(rei_habits.compute(bar_state(), ''), empty)
        self.assertEqual(rei_habits.compute({}, 'Bar'), empty)
        self.assertEqual(rei_habits.compute({'ledger': [{'source': 'Bar', 'status': 'received', 'work_on': 'x', 'amount_cents': 1}],
                                             'date': TODAY}, 'Bar')['amount_cents'], None)


class TermTest(unittest.TestCase):
    def test_agreement_beats_history(self):
        ledger = [row('Agência Teste', 30000, work_on='2027-01-02', received_on='2027-01-05')]
        out = rei_habits.compute(state(ledger, [place('Agência Teste', payment_days=10)]), 'Agência Teste')
        self.assertEqual((out['term_days'], out['term_from']), (10, 'acordo'))

    def test_agreement_of_zero_days_counts(self):
        ledger = [row('Agência Teste', 30000, work_on='2027-01-02', received_on='2027-01-05')]
        out = rei_habits.compute(state(ledger, [place('Agência Teste', payment_days=0)]), 'Agência Teste')
        self.assertEqual((out['term_days'], out['term_from']), (0, 'acordo'))

    def test_history_mean_rounds_up(self):
        """Média sem ceil (mutação): 7 e 8 dias dão 7,5, e o painel mostra 8."""
        ledger = [row('Agência Teste', 30000, work_on='2027-01-01', received_on='2027-01-08'),
                  row('Agência Teste', 30000, work_on='2027-01-02', received_on='2027-01-10')]
        out = rei_habits.compute(state(ledger), 'Agência Teste')
        self.assertEqual((out['term_days'], out['term_from']), (8, 'historico'))

    def test_inexact_date_and_receipt_before_work_are_out(self):
        """Incluir data inexata (mutação): o recebimento sem data exata não diz o prazo."""
        ledger = [row('Agência Teste', 30000, work_on='2027-01-01', received_on='2027-01-04'),
                  row('Agência Teste', 30000, work_on='2027-01-01', received_on='2027-01-19', exact=False),
                  row('Agência Teste', 30000, work_on='2027-01-10', received_on='2027-01-09'),
                  row('Agência Teste', 30000, status='pending', work_on='2027-01-01', due_on='2027-01-30')]
        self.assertEqual(rei_habits.compute(state(ledger), 'Agência Teste')['term_days'], 3)

    def test_no_history_no_term(self):
        ledger = [row('Agência Teste', 30000, status='pending', due_on='2027-01-30')]
        out = rei_habits.compute(state(ledger), 'Agência Teste')
        self.assertEqual((out['term_days'], out['term_from']), (None, None))

    def test_invalid_agreement_falls_back_to_history(self):
        ledger = [row('Agência Teste', 30000, work_on='2027-01-01', received_on='2027-01-04')]
        for bad in (None, True, 366, -1, '5'):
            out = rei_habits.compute(state(ledger, [place('Agência Teste', payment_days=bad)]), 'Agência Teste')
            self.assertEqual((out['term_days'], out['term_from']), (3, 'historico'), bad)

    def test_term_option(self):
        self.assertEqual(rei_habits.term_option('2027-01-18', 8, TODAY), {'label': '26/01 (prazo de costume)', 'value': '26/01'})
        self.assertEqual(rei_habits.term_option('2027-01-18', 8, TODAY, 'acordo'), {'label': '26/01 (prazo do acordo)', 'value': '26/01'})
        self.assertEqual(rei_habits.term_option('2026-12-28', 10, '2026-12-30')['value'], '07/01/2027')
        self.assertIsNone(rei_habits.term_option('2027-01-02', 3, TODAY))  # já passou: não serve para um "a receber"
        self.assertEqual(rei_habits.term_option('2027-01-18', 2, TODAY)['value'], '20/01')
        self.assertIsNone(rei_habits.term_option(None, 3, TODAY))
        self.assertLessEqual(len(rei_habits.term_option('2027-12-28', 365, '2027-12-30')['label']), rei_habits.LABEL_LIMIT)

    def test_term_note(self):
        self.assertEqual(rei_habits.term_note('Agência Teste', 8, 'historico'),
                         'Usei o prazo de costume de Agência Teste: em média 8 dias depois do trabalho.')
        self.assertEqual(rei_habits.term_note('Agência Teste', 1, 'acordo'), 'Usei o prazo do acordo com Agência Teste: 1 dia depois do trabalho.')
        self.assertIn('no mesmo dia do trabalho', rei_habits.term_note('Agência Teste', 0, 'acordo'))


class TicketTest(unittest.TestCase):
    def test_ticket_rounds_like_math_round(self):
        """Python arredonda 100,5 para 100; o painel (Math.round) dá 101."""
        ledger = [row('Bar Fictício', 100), row('Bar Fictício', 101)]
        self.assertEqual(rei_habits.ticket(state(ledger)), 101)

    def test_ticket_uses_only_jobs(self):
        ledger = [row('Bar Fictício', 18000), row('Clínica Exemplo', 20000, status='pending', due_on='2027-01-30'),
                  row('Bar Fictício', 99999, status='cancelled'), row('Empresa Beta', 500000, category='salary'),
                  row('Bar Fictício', 99999, label='primeiro lote')]
        self.assertEqual(rei_habits.ticket(state(ledger)), 19000)
        self.assertIsNone(rei_habits.ticket(state([])))

    def test_turns_remaining_is_the_ceiling(self):
        ledger = [row('Bar Fictício', 18000)]
        self.assertEqual(rei_habits.turns_remaining(state(ledger, gap_cents=54000)), 3)
        self.assertEqual(rei_habits.turns_remaining(state(ledger, gap_cents=54001)), 4)
        self.assertEqual(rei_habits.turns_remaining(state(ledger, gap_cents=0)), 0)
        self.assertEqual(rei_habits.turns_remaining(state(ledger), gap_cents=1), 1)
        self.assertIsNone(rei_habits.turns_remaining(state([], gap_cents=54000)))
        self.assertIsNone(rei_habits.turns_remaining(state(ledger, gap_cents=None)))


class LikeTest(unittest.TestCase):
    def ledger(self):
        return [row('Bar Fictício', 20000, work_on='2027-01-15'),
                row('Agência Sigma', 80000, work_on='2027-01-15', category='project', status='pending', due_on='2027-02-01'),
                row('Bar Fictício', 30000, work_on='2027-01-15', status='cancelled'),
                row('Empresa Beta', 500000, work_on='2027-01-15', category='salary'),
                row('Bar Fictício', 20000, work_on='2027-01-15', label='Pagamento conjunto'),
                row('Bar Fictício', 0, work_on='2027-01-15'),
                row('Bar Fictício', 22000, work_on='2027-01-14')]

    def test_like_entries(self):
        found = rei_habits.like_entries(state(self.ledger()), '2027-01-15')
        self.assertEqual([(r['source'], r['amount_cents']) for r in found], [('Bar Fictício', 20000), ('Agência Sigma', 80000)])
        self.assertEqual(len(rei_habits.like_entries(state(self.ledger()), '2027-01-15', 'agencia sigma')), 1)
        self.assertEqual(len(rei_habits.like_entries(state(self.ledger()), '2027-01-15', 'Agência  Sigma')), 1)
        self.assertEqual(rei_habits.like_entries(state(self.ledger()), '2027-01-13'), [])

    def test_like_copy_copies_only_source_and_amount(self):
        copied = rei_habits.like_copy(self.ledger()[0], state(self.ledger()))
        self.assertEqual(copied, {'source': 'Bar Fictício', 'category': 'freelance', 'amount_cents': 20000, 'ask': None,
                                  'work_on': '2027-01-15', 'note': 'Copiei de Bar Fictício · 15/01.'})
        self.assertNotIn('status', copied)
        self.assertNotIn('received_on', copied)

    def test_like_copy_hourly_and_counter_do_not_copy_the_amount(self):
        entry = self.ledger()[0]
        hourly = rei_habits.like_copy(entry, state(self.ledger(), [place('Bar Fictício', mode='hourly')]))
        counter = rei_habits.like_copy(entry, state(self.ledger(), [place('Bar Fictício', mode='hourly', commission_divisor=11)]))
        shift = rei_habits.like_copy(dict(entry, shift_id='t1'), state(self.ledger()))
        self.assertEqual((hourly['ask'], hourly['amount_cents']), ('hours', None))
        self.assertEqual((counter['ask'], counter['amount_cents']), ('counter', None))
        self.assertEqual((shift['ask'], shift['amount_cents']), ('hours', None))

    def test_texts(self):
        self.assertEqual(rei_habits.not_found_text('2027-01-15', TODAY), 'Não achei trabalho em 15/01.')
        self.assertEqual(rei_habits.not_found_text('2026-12-25', '2027-01-01'), 'Não achei trabalho em 25/12/2026.')
        long = rei_habits.like_copy(row('X' * 80, 1000, work_on='2027-01-15'), state([]))['note']
        self.assertLessEqual(len(long), 80)

    def test_last_weekday(self):
        self.assertEqual(rei_habits.last_weekday('2027-01-20', rei_habits.WEEKDAYS['sexta']), '2027-01-15')
        self.assertEqual(rei_habits.last_weekday('2027-01-15', rei_habits.WEEKDAYS['sexta']), '2027-01-08')
        self.assertEqual(rei_habits.last_weekday('2027-01-01', rei_habits.WEEKDAYS['domingo']), '2026-12-27')


class OptionsTest(unittest.TestCase):
    def test_amount_option(self):
        self.assertEqual(rei_habits.amount_option(30000), {'label': 'R$ 300,00 (de costume)', 'value': 'R$ 300,00'})
        self.assertLessEqual(len(rei_habits.amount_option(99999999)['label']), rei_habits.LABEL_LIMIT)

    def test_habit_first_keeps_the_others_in_order(self):
        """Hábito reordenar [Já recebi] (mutação): o hábito entra em primeiro e os outros ficam na ordem que vieram."""
        options = [{'label': 'Já recebi', 'value': 'já recebi'}, {'label': 'Hoje', 'value': 'hoje'}, {'label': 'Amanhã', 'value': 'amanhã'},
                   {'label': 'Outra data', 'value': 'outra data'}]
        habit = {'label': '26/01 (prazo de costume)', 'value': '26/01'}
        self.assertEqual(rei_habits.habit_first(options, habit), [habit] + options)
        self.assertEqual(rei_habits.habit_first(options, None), options)

    def test_habit_first_no_repeat_and_limit(self):
        habit = rei_habits.amount_option(30000)
        options = [{'label': 'R$ 300,00', 'value': 'r$ 300,00'}] + [{'label': f'R$ {n},00', 'value': f'R$ {n},00'} for n in range(1, 9)] + \
                  [{'label': 'Outro valor', 'value': 'outro valor'}]
        out = rei_habits.habit_first(options, habit)
        self.assertEqual(len(out), 8)
        self.assertEqual(out[0], habit)
        self.assertEqual(out[-1]['label'], 'Outro valor')
        self.assertEqual(len({o['value'].casefold() for o in out}), 8)


class ParityAndPurityTest(unittest.TestCase):
    def test_place_key_and_brl_parity(self):
        for name in ('Bar  Fictício', 'CLÍNICA sol ', 'Agência\tTeste', 'ação', '', None, 'İstanbul'):
            self.assertEqual(rei_habits.place_key(name), operations.place_key(name))
        for cents in (0, 5, 100, 20000, 123456789, -150):
            self.assertEqual(rei_habits.brl(cents), chat_rules._brl(cents))

    def test_functions_do_not_change_the_state(self):
        st = bar_state()
        st['workplaces'] = [place('Bar Fictício', payment_days=3)]
        before = json.loads(json.dumps(st))
        rei_habits.compute(st, 'Bar Fictício')
        rei_habits.ticket(st)
        rei_habits.turns_remaining(st)
        rei_habits.like_entries(st, '2027-01-02')
        rei_habits.like_copy(st['ledger'][0], st)
        self.assertEqual(st, before)

    def test_module_does_not_use_the_clock_or_the_database(self):
        source = (ROOT / 'rei_habits.py').read_text(encoding='utf-8')
        for word in ('date.today', 'datetime.now', 'time.time', 'sqlite3', 'import domain', 'import chat_rules', 'import operations'):
            self.assertNotIn(word, source)


class SnapshotTest(unittest.TestCase):
    def test_real_snapshot(self):
        config = json.loads((ROOT / 'config.example.json').read_text())
        config.update(owner='Pessoa fictícia', seed=[], schedule=[], goal_deadline='2027-06-30', monthly_goals={'2027-01': 300000})
        with tempfile.TemporaryDirectory() as folder, patch('domain.today', return_value=TODAY):
            store = Store(folder, copy.deepcopy(config))
            for day, work in (('2027-01-10', '2027-01-05'), ('2027-01-12', '2027-01-06')):
                store.apply(store.proposal({'kind': 'payment', 'source': 'Bar Fictício', 'label': 'Exemplo', 'date': day, 'work_date': work,
                                            'amounts': ['200']}))
            store.apply(store.proposal({'kind': 'pending', 'source': 'Bar Fictício', 'label': 'Exemplo', 'date': '2027-01-25',
                                        'work_date': '2027-01-15', 'amounts': ['350']}))
            snap = store.snapshot()
            version = snap.get('version')
            out = rei_habits.compute(snap, 'Bar Fictício')
            self.assertEqual(out, {'amount_cents': 20000, 'amount_samples': 2, 'term_days': 6, 'term_from': 'historico'})
            self.assertEqual(rei_habits.ticket(snap), 25000)
            self.assertEqual(store.snapshot().get('version'), version)  # nada foi gravado


if __name__ == '__main__':
    unittest.main()
