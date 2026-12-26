"""Área "Meus trabalhos e ganhos" (#29) sobre a 3.6.0 publicada: onde o serviço, a duração e o acordo do cliente cruzam com
"É o mesmo trabalho?" (#58), a conta do trabalho e o Desfazer. Soma à mão em cada teste. Dados fictícios."""
import unittest

from domain import SameJobQuestion
from same_job_answer import answer
from test_bateria4_pr47 import LineHelpers
from test_conta_do_trabalho import DUE, PAID, WORK


class SameJobDetailsTest(LineHelpers):
    def details(self, ident):
        row = self.row(ident)
        return row['service'], row['duration_minutes']

    def test_sim_in_the_form_keeps_service_and_duration_on_the_chosen_entry(self):
        # Central Fixa: R$ 200 a receber do trabalho de 10/12. "Já recebi 200" com serviço "Copa" e duração 4h, "Sim": nada novo é
        # lançado; os 200 ficam recebidos e o serviço e a duração vão para o lançamento escolhido. O Desfazer tira os dois.
        self.store.apply(self.card('pending', '200', source='Central Fixa'))
        line = self.pending()[0]
        self.clock.return_value = PAID
        card = self.card('payment', '200', source='Central Fixa', date=PAID, service='Copa', duration='4')
        answer(self.store, card, same_job=True)
        self.assertEqual(self.totals(), (20000, 0))
        self.assertEqual(self.details(line['id']), ('Copa', 240))
        self.undo(card)
        self.assertEqual(self.totals(), (0, 20000))
        self.assertEqual(self.details(line['id']), (None, None))

    def agenda(self, place):
        known = {j['id'] for j in self.store.snapshot(PAID)['schedule']}
        self.store.command({'entity': 'agenda', 'action': 'create', 'request_key': self.key('agendar'), 'state': 'confirmed', 'workplace_id': place,
                            'date': WORK, 'start_time': '10:00'})
        return next(j for j in self.store.snapshot(PAID)['schedule'] if j['id'] not in known)

    def complete(self, job, end, entry, key=None):
        payload = {'entity': 'agenda', 'action': 'complete', 'request_key': key or self.key('ganhos'), 'id': job['id'], 'revision': job['revision'],
                   'workplace_id': self.hourly, 'start_time': '10:00', 'end_time': end, 'date': DUE, 'service': 'Garçom', 'duration': '9'}
        try:
            self.store.command(payload)
        except SameJobQuestion as asked:
            return self.store.command({**payload, 'same_job': True, 'same_job_entry': entry, 'same_job_token': asked.question['token']})
        raise AssertionError('"Registrar ganhos" não perguntou "É o mesmo trabalho?"')

    def test_agenda_completion_with_sim_records_the_worked_time_on_the_chosen_entry(self):
        # Bar Hora (R$ 30/h): R$ 80 a receber de 10/12; "Registrar ganhos" da agenda das 10h às 15h (5h = 150), "Sim": 80 + 70 da diferença
        # das horas (decisão 5). Serviço "Garçom" e duração = chegada até a saída (5h, não as 9h digitadas) no lançamento escolhido.
        self.store.apply(self.card('pending', '80', source='Bar Hora'))
        line = self.pending()[0]
        self.clock.return_value = PAID
        self.complete(self.agenda(self.hourly), '15:00', line['id'])
        self.assertEqual(self.totals(), (0, 15000))
        self.assertEqual(self.details(line['id']), ('Garçom', 300))

    def test_agenda_completion_on_a_closed_shift_keeps_the_shift_time(self):
        # Bar Hora: R$ 80 a receber de 10/12 e turno das 10h às 13h (3h = 90), "Sim": 80 + 10. Depois, "Registrar ganhos" da agenda do
        # mesmo dia das 10h às 15h, "Sim": as horas já estão no turno (nada muda no valor) e a duração continua a do turno (3h).
        self.store.apply(self.card('pending', '80', source='Bar Hora'))
        line = self.pending()[0]
        self.start(self.hourly)
        self.close(end='13:00', entry=line['id'])
        self.assertEqual(self.totals(), (0, 9000))
        self.clock.return_value = PAID
        self.complete(self.agenda(self.hourly), '15:00', line['id'])
        self.assertEqual(self.totals(), (0, 9000))
        self.assertEqual(self.details(line['id']), ('Garçom', 180))

    def test_undo_of_the_completion_is_refused_after_the_job_changed(self):
        # Bar Hora: R$ 80 a receber; "Registrar ganhos" das 10h às 15h, "Sim": 80 + 70. Depois "Outro valor" 50 nos 80 (50 + 30 + 70).
        # Desfazer o "Registrar ganhos" agora deixaria a conta do trabalho errada: é recusado e nada muda (3d9606c: aceitava).
        self.store.apply(self.card('pending', '80', source='Bar Hora'))
        line = self.pending()[0]
        self.clock.return_value = PAID
        key = self.key('ganhos')
        self.complete(self.agenda(self.hourly), '15:00', line['id'], key=key)
        self.receive(self.row(line['id']), '50')
        self.assertEqual(self.totals(), (5000, 10000))
        with self.assertRaisesRegex(ValueError, 'mudou depois desta ação'):
            self.undo(key)
        self.assertEqual(self.totals(), (5000, 10000))

    def test_agreement_does_not_change_launched_entries(self):
        # Acordo salvo (prazo de 15 dias) depois do lançamento: o valor e a previsão do que já existe ficam iguais.
        self.store.apply(self.card('pending', '80', source='Bar Hora'))
        before = self.pending()[0]
        self.store.edit_agreement({'request_key': 'acordo-1', 'id': self.hourly, 'expected': {'payment_days': None, 'notes': ''}, 'payment_days': 15, 'notes': ''})
        after = self.row(before['id'])
        self.assertEqual((after['amount_cents'], after['due_on'], after['status']), (before['amount_cents'], before['due_on'], before['status']))


class ReportByJobTest(LineHelpers):
    """Decisão do responsável técnico (26/12): "Meus trabalhos e ganhos" conta por TRABALHO. O tempo conta uma vez (o do turno, a
    medida de horas mais recente ou a duração informada); o dinheiro soma todas as linhas ativas do trabalho."""

    def totals(self):
        return self.store.earnings_report({'period': 'all'}, PAID)['totals']

    def money(self):
        return LineHelpers.totals(self)

    def test_shift_over_a_base_counts_the_time_once(self):
        # Bar Hora R$ 80 a receber + turno das 10h às 15h (5h = 150), "Sim": 80 + 70. Recebidos os dois: 1 trabalho, 300 min,
        # R$ 150,00 ÷ 5h = R$ 30,00/h (antes: 600 min e R$ 15,00/h).
        self.store.apply(self.card('pending', '80', source='Bar Hora'))
        base = self.pending()[0]
        self.start(self.hourly)
        self.close(end='15:00', entry=base['id'])
        for row in self.pending():
            self.receive(row)
        t = self.totals()
        self.assertEqual((t['count'], t['minutes'], t['received_cents'], t['hourly_cents'], t['untimed_count']), (1, 300, 15000, 3000, 0))
        # A base não recebe a duração (opção b): o tempo fica só no turno.
        with self.store.connection() as db:
            self.assertIsNone(db.execute('SELECT minutes FROM entry_details WHERE entry_id=?', (base['id'],)).fetchone())

    def test_rest_of_a_partial_inherits_the_job_time(self):
        # 3h informadas num lançamento de R$ 200; "Outro valor" 150 → 150 + 50. O restante herda as 3h e o serviço: 1 trabalho, nada
        # "sem tempo"; projeção R$ 200,00 ÷ 3h = R$ 66,67/h; recebido R$ 150,00 ÷ 3h = R$ 50,00/h.
        self.store.apply(self.card('pending', '200', source='A+ Gastronomia', service='Copa', duration='3'))
        line = self.pending()[0]
        self.receive(line, '150')
        rest = self.pending()[0]
        self.assertEqual((rest['duration_minutes'], rest['service']), (180, 'Copa'))
        t = self.totals()
        self.assertEqual((t['count'], t['timed_count'], t['untimed_count'], t['minutes'], t['projected_hourly_cents'], t['hourly_cents']),
                         (1, 1, 0, 180, 6667, 5000))
        self.assertEqual([(g['name'], g['count']) for g in self.store.earnings_report({'period': 'all'}, PAID)['by_service']], [('Copa', 1)])

    def test_latest_hours_measure_wins(self):
        # Bar Hora 80 + 5h "Sim" (150) e depois 6h "Sim" (180): o tempo do trabalho é a medida mais recente, 6h (decisão 13).
        self.store.apply(self.card('pending', '80', source='Bar Hora'))
        for hours, amount in (('5', '150'), ('6', '180')):
            answer(self.store, self.store.proposal({'kind': 'pending', 'source': 'Bar Hora', 'workplace_id': self.hourly, 'hours': hours, 'amounts': [amount],
                                                    'date': DUE, 'work_date': WORK, 'label': 'Horas', 'income_category': 'freelance'}), same_job=True)
        t = self.totals()
        self.assertEqual((t['count'], t['minutes'], t['projected_hourly_cents']), (1, 360, 3000))

    def test_job_without_time_stays_out_of_the_average(self):
        # Guarda: trabalho sem tempo nenhum continua fora da média.
        self.clock.return_value = PAID
        self.store.apply(self.card('payment', '200', source='A+ Gastronomia', date=PAID))
        t = self.totals()
        self.assertEqual((t['count'], t['timed_count'], t['untimed_count'], t['hourly_cents']), (1, 0, 1, None))


class HoursMeasureTest(LineHelpers):
    """Revisão enxuta de de9dd5a: horas com "Sim" são sempre a medida mais recente do tempo do trabalho (decisão 13), também quando
    valem até o já lançado (sem diferença), no formulário, no chat e no "Registrar ganhos"; o valor do trabalho não muda."""

    def report(self):
        t = self.store.earnings_report({'period': 'all'}, PAID)['totals']
        return t['count'], t['minutes'], t['projected_hourly_cents']

    def hours_card(self, hours, amount):
        return self.store.proposal({'kind': 'pending', 'source': 'Bar Hora', 'workplace_id': self.hourly, 'hours': hours, 'amounts': [amount],
                                    'date': DUE, 'work_date': WORK, 'label': 'Horas', 'income_category': 'freelance'})

    def agenda_hours(self, end, entry):
        self.clock.return_value = PAID
        known = {j['id'] for j in self.store.snapshot(PAID)['schedule']}
        self.store.command({'entity': 'agenda', 'action': 'create', 'request_key': self.key('agendar'), 'state': 'confirmed', 'workplace_id': self.hourly,
                            'date': WORK, 'start_time': '10:00'})
        job = next(j for j in self.store.snapshot(PAID)['schedule'] if j['id'] not in known)
        payload = {'entity': 'agenda', 'action': 'complete', 'request_key': self.key('ganhos'), 'id': job['id'], 'revision': job['revision'],
                   'workplace_id': self.hourly, 'start_time': '10:00', 'end_time': end, 'date': DUE}
        try:
            self.store.command(payload)
        except SameJobQuestion as asked:
            return self.store.command({**payload, 'same_job': True, 'same_job_entry': entry, 'same_job_token': asked.question['token']})
        raise AssertionError('sem pergunta')

    def test_hours_below_the_launched_value_by_the_form(self):
        # Bar Hora (R$ 30/h): R$ 200 lançados em valor; formulário com 5h (= R$ 150), "Sim": nada novo (200 > 150), e as 5h são o tempo:
        # 1 trabalho, 300 min, 200 ÷ 5h = R$ 40,00/h (de9dd5a: 0 min). O aviso diz o que foi gravado, e o Desfazer tira.
        self.store.apply(self.card('pending', '200', source='Bar Hora'))
        card = self.hours_card('5', '150')
        message = answer(self.store, card, same_job=True)
        self.assertEqual(self.totals(), (0, 20000))
        self.assertEqual(self.report(), (1, 300, 4000))
        self.assertIn('Duração gravada no lançamento de R$ 200,00.', message)
        self.undo(card)
        self.assertEqual(self.report(), (1, 0, None))
        self.assertEqual(self.totals(), (0, 20000))

    def test_hours_below_the_launched_value_by_the_agenda(self):
        # O mesmo pelo "Registrar ganhos" da agenda das 10h às 15h, "Sim": 300 min, R$ 40,00/h, como pelo formulário.
        self.store.apply(self.card('pending', '200', source='Bar Hora'))
        self.agenda_hours('15:00', self.pending()[0]['id'])
        self.assertEqual(self.totals(), (0, 20000))
        self.assertEqual(self.report(), (1, 300, 4000))

    def test_a_smaller_later_measure_wins_by_the_form(self):
        # 5h lançadas por horas (R$ 150) e depois 4h com "Sim": a medida mais recente é 4h → 240 min, 150 ÷ 4h = R$ 37,50/h (de9dd5a: 300).
        answer(self.store, self.hours_card('5', '150'), same_job=False)
        answer(self.store, self.hours_card('4', '120'), same_job=True)
        self.assertEqual(self.totals(), (0, 15000))
        self.assertEqual(self.report(), (1, 240, 3750))

    def test_a_smaller_later_measure_wins_by_the_agenda(self):
        # 5h lançadas por horas e depois "Registrar ganhos" das 10h às 14h (4h), "Sim": 240 min, R$ 37,50/h.
        answer(self.store, self.hours_card('5', '150'), same_job=False)
        self.agenda_hours('14:00', self.pending()[0]['id'])
        self.assertEqual(self.report(), (1, 240, 3750))


class SimDetailsUndoTest(LineHelpers):
    def test_sim_without_change_records_details_with_undo_and_says_so(self):
        # Central Fixa: R$ 200 a receber. Formulário a receber de R$ 200 com serviço "Copa" e duração 14h (engano), "Sim": nada novo; o
        # aviso diz "Serviço e duração gravados no lançamento de R$ 200,00", e o Desfazer volta a (sem serviço, sem tempo) (de9dd5a: sem Desfazer).
        self.store.apply(self.card('pending', '200', source='Central Fixa'))
        line = self.pending()[0]
        card = self.card('pending', '200', source='Central Fixa', service='Copa', duration='14')
        message = answer(self.store, card, same_job=True)
        self.assertIn('Serviço e duração gravados no lançamento de R$ 200,00.', message)
        self.assertEqual((self.row(line['id'])['service'], self.row(line['id'])['duration_minutes']), ('Copa', 840))
        self.undo(card)
        self.assertEqual((self.row(line['id'])['service'], self.row(line['id'])['duration_minutes']), (None, None))
        self.assertEqual(self.totals(), (0, 20000))

    def test_old_undo_of_the_details_is_refused_after_a_receipt(self):
        # Achado do fuzz: Bar Hora R$ 80 a receber; 2h com "Sim" (só o tempo muda); "Recebi" nos 80; o Desfazer das 2h, agora antigo,
        # é recusado como o de qualquer ação do trabalho, mesmo com um lançamento só.
        self.store.apply(self.card('pending', '80', source='Bar Hora'))
        line = self.pending()[0]
        card = self.store.proposal({'kind': 'pending', 'source': 'Bar Hora', 'workplace_id': self.hourly, 'hours': '2', 'amounts': ['60'], 'date': DUE,
                                    'work_date': WORK, 'label': 'Horas', 'income_category': 'freelance'})
        answer(self.store, card, same_job=True)
        self.receive(self.row(line['id']))
        with self.assertRaisesRegex(ValueError, 'mudou depois desta ação'):
            self.undo(card)
        self.assertEqual(self.row(line['id'])['duration_minutes'], 120)


class AreaTextsTest(LineHelpers):
    def test_fixed_client_is_paid_by_job_not_by_shift(self):
        # Valor fixo não tem turno (#45): a área nova diz "Valor fixo por trabalho" (de9dd5a: "por turno").
        clients = self.store.earnings_report({'period': 'all'}, PAID)['clients']
        self.assertEqual(next(c['pay_label'] for c in clients if c['name'] == 'Central Fixa'), 'Valor fixo por trabalho: R$ 200,00')

    def test_agreement_text_promises_only_the_due_date_in_the_agenda(self):
        # O acordo sugere valor e previsão no lançamento manual; no "Registrar ganhos" da agenda, só a previsão (de9dd5a: prometia o valor).
        from pathlib import Path
        root = Path(__file__).resolve().parents[1]
        page, readme = (root / 'static' / 'index.html').read_text(), (root / 'README.md').read_text()
        self.assertNotIn('ao registrar os ganhos de um trabalho da agenda, o valor e a data prevista vêm sugeridos', page)
        self.assertIn('ao registrar os ganhos de um trabalho da agenda, o acordo sugere só a data prevista', page)
        self.assertIn('o acordo sugere só a data prevista (o valor vem do trabalho)', readme)
        self.assertIn('O encerramento do turno não grava duração na base', readme)


class SpreadsheetByJobTest(LineHelpers):
    """Decisão do coordenador (26/12): na planilha, o tempo aparece só na primeira linha de cada trabalho e a coluna "Trabalho" (T1,
    T2…) agrupa as linhas: a soma da coluna "Duração (horas)" é igual às horas do Resumo."""

    def book(self):
        from test_export_consistency import read_xlsx
        _, data, report = self.store.earnings_spreadsheet({'period': 'all'}, PAID)
        return read_xlsx(data), report

    def check(self, hours, jobs):
        book, report = self.book()
        head, rows = book['Lançamentos'][0], book['Lançamentos'][1:]
        column, job = head.index('Duração (horas)'), head.index('Trabalho')
        summary = {row[0]: row[1:] for row in book['Resumo'] if row}
        total = sum(row[column] or 0 for row in rows if len(row) > column)
        self.assertAlmostEqual(total, summary['Horas informadas'][0])
        self.assertAlmostEqual(total, hours)
        self.assertEqual(report['totals']['minutes'], round(hours * 60))
        self.assertEqual(sorted({row[job] for row in rows}), jobs)
        return rows, column, job

    def test_base_and_shift_difference(self):
        # Bar Hora 80 + turno de 5h "Sim" (80 + 70): 2 linhas do trabalho T1, 5 horas na coluna (antes: 10), como no Resumo.
        self.store.apply(self.card('pending', '80', source='Bar Hora'))
        base = self.pending()[0]
        self.start(self.hourly)
        self.close(end='15:00', entry=base['id'])
        rows, column, job = self.check(5, ['T1'])
        self.assertEqual(len(rows), 2)
        self.assertEqual(sum(1 for row in rows if row[column]), 1)

    def test_partial(self):
        # A+ 200 com 3h informadas, "Outro valor" 150: 150 + 50, um trabalho, 3 horas (antes: 6).
        self.store.apply(self.card('pending', '200', source='A+ Gastronomia', duration='3'))
        self.receive(self.pending()[0], '150')
        self.check(3, ['T1'])

    def test_hours_twice(self):
        # Bar Hora 80 + 5h "Sim" + 6h "Sim" (80 + 70 + 30): 3 linhas, um trabalho, 6 horas (a medida mais recente; antes: 18).
        self.store.apply(self.card('pending', '80', source='Bar Hora'))
        for hours, amount in (('5', '150'), ('6', '180')):
            answer(self.store, self.store.proposal({'kind': 'pending', 'source': 'Bar Hora', 'workplace_id': self.hourly, 'hours': hours, 'amounts': [amount],
                                                    'date': DUE, 'work_date': WORK, 'label': 'Horas', 'income_category': 'freelance'}), same_job=True)
        rows, _, _ = self.check(6, ['T1'])
        self.assertEqual(len(rows), 3)


class HoursHelpers(LineHelpers):
    def hours(self, hours, amount):
        return answer(self.store, self.store.proposal({'kind': 'pending', 'source': 'Bar Hora', 'workplace_id': self.hourly, 'hours': hours,
                                                       'amounts': [amount], 'date': DUE, 'work_date': WORK, 'label': 'Horas', 'income_category': 'freelance'}),
                      same_job=True)

    def job(self, base='200'):
        self.store.apply(self.card('pending', base, source='Bar Hora'))
        return self.pending()[0]


class HoursValueTest(HoursHelpers):
    """Decisão 13 (defeito da 3.6.0, corrigido na 3.7.0): horas registradas com "Sim" sempre definem o valor do trabalho, como o turno,
    também sem diferença: o trabalho vale max(horas, base) + ajustes − cancelados; a base é o lançado no momento das horas, corrigido
    pela raiz (a primeira linha lançada)."""

    def test_corrected_base_below_the_hours(self):
        # Bar Hora: R$ 200 lançados em valor; 5h "Sim" (150): continua 200. Base corrigida para 100: 100 + 50 = 150 (3.6.0: 100).
        # O Desfazer da correção volta a 200.
        base = self.job()
        self.hours('5', '150')
        self.assertEqual(self.totals(), (0, 20000))
        key, result = self.edit(self.row(base['id']), '100')
        self.assertEqual(self.totals(), (0, 15000))
        self.assertIn('A conta do trabalho foi refeita pelas horas registradas', result['message'])
        self.undo(key)
        self.assertEqual(self.totals(), (0, 20000))

    def test_cancelled_base_follows_decision_9(self):
        # 200 + 5h "Sim" (150): cancelar a base a receber dá max(150, 200) − 200 = 0; nada é recriado.
        base = self.job()
        self.hours('5', '150')
        self.cancel(self.row(base['id']))
        self.assertEqual(self.totals(), (0, 0))

    def test_latest_measure_sets_the_value(self):
        # 200 + 5h e depois 4h "Sim": continua 200. Base corrigida para 100: max(120, 100) = 120 → 100 + 20.
        base = self.job()
        self.hours('5', '150')
        self.hours('4', '120')
        self.edit(self.row(base['id']), '100')
        self.assertEqual(self.totals(), (0, 12000))

    def test_corrected_base_with_the_hours_difference(self):
        # 80 + 70 (5h = 150, "Sim"). Base corrigida de 80 para 60: 60 + 90 = 150 (3.6.0: 60 + 70 = 130).
        base = self.job('80')
        self.hours('5', '150')
        self.assertEqual(self.totals(), (0, 15000))
        self.edit(self.row(base['id']), '60')
        self.assertEqual(self.totals(), (0, 15000))
        self.assertEqual(sorted(r['amount_cents'] for r in self.pending()), [6000, 9000])

    def test_correcting_the_difference_is_still_a_discount(self):
        # Guarda: corrigir a diferença das horas (70 → 50) continua desconto do dono: 80 + 50 = 130.
        self.job('80')
        self.hours('5', '150')
        diff = next(r for r in self.pending() if r['amount_cents'] == 7000)
        self.edit(diff, '50')
        self.assertEqual(self.totals(), (0, 13000))

    def test_base_raised_after_a_discount_follows_the_shift_rule(self):
        # Como no turno (_settle): 80 + 70 (5h); o dono cancela a diferença (−70): 80. Base corrigida para 107: max(150, 107) − 70 = 80,
        # e a base a receber baixa para 80 (o que já está fixo passa da conta).
        base = self.job('80')
        self.hours('5', '150')
        self.cancel(next(r for r in self.pending() if r['amount_cents'] == 7000))
        self.edit(self.row(base['id']), '107')
        self.assertEqual(self.totals(), (0, 8000))

    def test_old_undo_is_refused_after_the_hours(self):
        # Achado do fuzz: um lançamento só, "Outro valor" maior (103,33) e depois 2h "Sim" (sem diferença, mas as horas entram na conta):
        # o Desfazer do recebimento, agora antigo, é recusado.
        base = self.job('80')
        key = self.key('maior')
        self.receive(base, '103.33', key=key)
        self.hours('2', '60')
        with self.assertRaisesRegex(ValueError, 'mudou depois desta ação'):
            self.undo(key)

    def test_with_a_shift_the_hours_also_count(self):
        # 200 + 5h "Sim" (150); turno 10h–13h (90), "Sim": max(90, 150, 200) = 200. Base corrigida para 100: max(90, 150, 100) = 150.
        base = self.job()
        self.hours('5', '150')
        self.start(self.hourly)
        self.close(end='13:00', entry=base['id'])
        self.assertEqual(self.totals(), (0, 20000))
        self.edit(self.row(base['id']), '100')
        self.assertEqual(self.totals(), (0, 15000))


class TwoMeasuresTest(HoursHelpers):
    """Segunda confirmação de 59eb0cf: a base de uma medida de horas é o lançado no momento dela, igual com e sem turno (decisão 13),
    e um "Recebi" nunca muda o valor do trabalho. Bar Hora 80, 5h "Sim" (80 + 70), 4h "Sim" (continua 150); turno de 1h (30)."""

    def prepare(self, shift):
        base = self.job('80')
        self.hours('5', '150')
        self.hours('4', '120')
        self.assertEqual(self.totals(), (0, 15000))
        if shift:
            self.start(self.hourly)
            self.close(end='11:00', entry=base['id'])
            self.assertEqual(self.totals(), (0, 15000))
        return base

    def test_root_corrected(self):
        # (a) raiz 80 → 60: max(120, 150 − 20) = 130, com e sem turno (59eb0cf: 120 com turno).
        for shift in (False, True):
            with self.subTest(shift=shift):
                self.setUp()
                base = self.prepare(shift)
                self.edit(self.row(base['id']), '60')
                self.assertEqual(sum(self.totals()), 13000)

    def test_received_corrected(self):
        # (b) "Recebi" nos 80 e o recebido corrigido para 70: max(120, 150 − 10) = 140 → 70 + 70, com e sem turno.
        for shift in (False, True):
            with self.subTest(shift=shift):
                self.setUp()
                base = self.prepare(shift)
                self.receive(self.row(base['id']))
                self.assertEqual(self.totals(), (8000, 7000))
                self.edit(self.row(base['id']), '70')
                self.assertEqual(self.totals(), (7000, 7000))

    def test_recebi_never_changes_the_job(self):
        # (c) Com turno: "Recebi" nos 80 → 80 recebidos + 70 (59eb0cf: a diferença caía para 40).
        base = self.prepare(True)
        self.receive(self.row(base['id']))
        self.assertEqual(self.totals(), (8000, 7000))


class Recorded360Test(HoursHelpers):
    """Dados gravados pela 3.6.0 (marca da diferença das horas, sem hours_measure): a mesma conta. 80 + 70 (5h), raiz 80 → 60: 60 + 90."""

    def recorded(self):
        base = self.job('80')
        self.hours('5', '150')
        with self.store.connection() as db:
            db.execute("DELETE FROM meta WHERE key LIKE 'hours_measure:%'")  # a 3.6.0 não grava a medida
        return base

    def test_without_shift(self):
        base = self.recorded()
        self.edit(self.row(base['id']), '60')
        self.assertEqual(self.totals(), (0, 15000))

    def test_with_shift(self):
        base = self.recorded()
        self.start(self.hourly)
        self.close(end='11:00', entry=base['id'])
        self.edit(self.row(base['id']), '60')
        self.assertEqual(self.totals(), (0, 15000))


class CancelCardHoursTest(HoursHelpers):
    def test_card_says_it_comes_back(self):
        # Bar Hora 200 + 5h "Sim" (sem diferença), "Recebi" nos 200: o cartão do chat diz que o valor volta a receber, como o servidor faz.
        import chat_rules
        base = self.job('200')
        self.hours('5', '150')
        self.receive(self.row(base['id']))
        reply = chat_rules.interpret('cancela o lançamento de 200 do Bar Hora', self.store.snapshot(PAID))['reply']
        self.assertIn('volta a receber deste trabalho', reply)
        self.cancel(self.row(base['id']))
        self.assertEqual(self.totals(), (0, 20000))


if __name__ == '__main__':
    unittest.main()
