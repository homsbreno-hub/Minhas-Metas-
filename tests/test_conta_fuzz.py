"""Teste de propriedade da conta do trabalho (PR #47, bateria 5), com um MODELO de referência simples e independente do código.

O modelo segue as decisões do dono (1 a 11, issue #58) e as regras do responsável técnico. Para cada trabalho ele guarda só números:
o que o trabalho vale (W: o turno calculado aqui, das horas e das comandas; o valor da base no turno de valor fixo antigo; o valor da
linha no parcial sem turno), o valor da base (bv), o recebido (rec) e o que o dono tirou (removed: a receber cancelado, desconto numa
diferença ou restante, recebido a menos gravado pela 3.5.0). A regra é uma só:

    soma dos lançamentos ativos do trabalho = max(max(W, bv) − removed, rec)

É a fórmula combinada com a homologação (max(turno, base, recebido) + ajustes explícitos do dono, nos dois sentidos, − cancelados), com
o recebido fora da soma dos ajustes: um acréscimo do dono que já foi recebido não conta duas vezes (o recebido já o inclui).

Depois de cada passo de uma sequência aleatória de 10 a 20, o teste compara com o banco: a soma, o recebido, o tipo de renda de cada
lançamento (projeto nunca vira freelance), a previsão de cada a receber (só datas combinadas do trabalho; o que volta a receber, em níveis: a do cancelado, a de outro
lançamento do trabalho, hoje), a regra da linha
("Recebi"/"Outro valor") e o "Desfazer" (o imediato volta exatamente ao estado de antes; o antigo, depois de outra mudança, é
recusado e nada muda). Pontos de partida: turno por hora com e sem base, base recebida, base paga em parte, turno de valor fixo de
versão anterior, contador de projeto, parcial sem turno, turnos criados como a 3.5.0 grava (com e sem desconto e recebido a menos) e
o turno da meia-noite e da virada do mês.

Bateria 6 (revisão final de e527e12) ampliou o gerador: parcial depois de uma correção do dono ("parcial_corrigido_antes"), diferença das
horas ligada sem turno (com e sem parcial na base, e "Outro valor" maior espalhado por várias linhas), parcial desfeito antes dos passos,
trabalho com agenda (programado, pago antes), recebimento pelo cartão com "Sim", remarcar a previsão, cancelar o último lançamento
ativo e, em todo ponto de partida, outro trabalho do mesmo cliente e dia ("Não"), que nunca muda. Em cada passo o teste confere também o
dia do trabalho (work_on) de cada lançamento ativo e a agenda: o recebido cancelado que volta a receber não cancela o trabalho da agenda
(ela fica ligada a um lançamento ativo do trabalho).

No CI roda com sementes fixas (FUZZ_SEQUENCES, padrão 60). Localmente: FUZZ_SEQUENCES=2000 python3 -m unittest tests.test_conta_fuzz.
Dados fictícios. Uma divergência mostra a semente, o ponto de partida e os passos, para reproduzir com FUZZ_SEED=<semente>.
"""
import copy
import json
import os
import re
import random
import unittest
import uuid
from decimal import ROUND_HALF_UP, Decimal
from datetime import datetime

import earnings
import test_conta_do_trabalho
from domain import SameJobQuestion
from operations import ActionValidationError
from same_job_answer import answer, legacy_fixed_shift
from test_conta_do_trabalho import BOOK, DUE, PAID, WORK, Base

SEQUENCES = int(os.environ.get('FUZZ_SEQUENCES', '60'))
FIRST_SEED = int(os.environ.get('FUZZ_SEED', '4700'))
STARTS = ('hora_sem_base', 'hora_base_nao', 'hora_base_a_receber', 'hora_base_recebida', 'base_paga_em_parte', 'valor_fixo_antigo', 'projeto', 'projeto_com_base',
          'parcial_sem_turno', 'legado_350', 'legado_350_desconto', 'legado_350_recebido_a_menos', 'meia_noite',
          'parcial_corrigido_antes', 'horas_sem_turno', 'horas_parcial_na_base', 'parcial_desfeito', 'agenda_fixa', 'agenda_parcial', 'horas_com_turno',
          'bar_hora_linha', 'bar_hora_parcial', 'duas_medidas_turno', 'marca_360')
AGENDA_DAY, AGENDA_DUE = '2026-12-26', '2026-12-30'
NEW_DUES = ('2026-12-28', '2027-01-05')
# Recebidos importados só com o mês (sem dia exato), fora do trabalho do modelo: o relatório "Meus trabalhos e ganhos" (#29) e
# Registros os contam pela mesma regra do valor sem dia (#59). Dados fictícios.
IMPORTED = [{'source': 'Importada', 'label': 'Lote dezembro', 'amount_cents': 50000, 'status': 'received', 'received_on': '2026-12-01', 'due_on': None},
            {'source': 'Importada', 'label': 'Lote novembro', 'amount_cents': 30000, 'status': 'received', 'received_on': '2026-11-01', 'due_on': None}]
PERIODS = (('2026-11-01', '2026-11-30'), ('2026-12-01', '2026-12-31'), ('2027-01-01', '2027-01-31'))


def half_up(value):
    return int(Decimal(value).quantize(Decimal('1'), rounding=ROUND_HALF_UP))


class Fuzz(Base):
    def setUp(self):
        # Base com os recebidos importados só com o mês (IMPORTED).
        saved = test_conta_do_trabalho.CONFIG['seed']
        test_conta_do_trabalho.CONFIG['seed'] = IMPORTED
        try:
            super().setUp()
        finally:
            test_conta_do_trabalho.CONFIG['seed'] = saved

    def job_time(self, m, rows=None):
        """Tempo do trabalho, uma vez só: o do turno e o das horas registradas vêm do modelo; sem nenhum dos dois, a duração
        informada gravada num lançamento do trabalho (a mais nova, lida da tabela entry_details)."""
        if m.get('shift_time'):
            return m['shift_time']
        if m.get('hours_time'):
            return m['hours_time']
        rows = rows if rows is not None else self.job_rows(m)
        with self.store.connection() as db:
            told = db.execute('SELECT minutes FROM entry_details WHERE minutes IS NOT NULL AND entry_id IN (%s) ORDER BY created_at DESC LIMIT 1'
                              % ','.join('?' * len(rows)), tuple(rows)).fetchone() if rows else None
        return told['minutes'] if told else None

    def hourly_matches(self, m, where, rows):
        """Média por hora do relatório para este trabalho = dinheiro do trabalho ÷ tempo do trabalho, à mão pelo modelo (#29, por
        trabalho): o projetado (todas as linhas ativas) e o do recebido (só com algo recebido)."""
        report = earnings.build_report(self.store.snapshot(PAID), {'period': 'all'})
        mine = earnings.summarize([r for r in report['rows'] if r['id'] in rows])
        active = [r for r in rows.values() if r['status'] != 'cancelled']
        money, received, time = sum(r['amount_cents'] for r in active), sum(r['amount_cents'] for r in active if r['status'] == 'received'), self.job_time(m, rows)
        expected = (earnings.rate(money, time) if active and time else None, earnings.rate(received, time) if received and time else None,
                    (time or 0) if active else 0, 1 if active else 0)
        self.assertEqual((mine['projected_hourly_cents'], mine['hourly_cents'], mine['minutes'], mine['count']), expected,
                         f'{where}: média por hora do trabalho (dinheiro {money}, recebido {received}, tempo {time})')

    def report_matches(self, where):
        """Meus trabalhos e ganhos (#29) soma igual aos Registros e à lista, pela mesma regra do valor sem dia (#59): todo o histórico
        e cada mês, pela data de recebimento ou previsão e pela data do trabalho, com os valores sem dia incluídos."""
        state = self.store.snapshot(PAID)
        active = [r for r in state['ledger'] if r['status'] != 'cancelled']
        cents = lambda rows, *statuses: sum(r['amount_cents'] for r in rows if r['status'] in statuses)
        whole = earnings.build_report(state, {'period': 'all'})['totals']
        self.assertEqual((whole['received_cents'], whole['to_receive_cents'], whole['total_cents']),
                         (cents(active, 'received'), cents(active, 'pending', 'scheduled'), cents(active, 'received', 'pending', 'scheduled')),
                         f'{where}: Meus trabalhos e ganhos (todo o histórico) x lançamentos')
        for basis in ('payment', 'work'):
            for start, end in PERIODS:
                mine = earnings.build_report(state, {'period': 'range', 'from': start, 'to': end, 'basis': basis, 'include_undated': True})['totals']
                theirs = self.store.report({'from': start, 'to': end, 'basis': basis, 'include_undated': True}, PAID)['totals']
                self.assertEqual((mine['received_cents'], mine['to_receive_cents'], mine['total_cents']),
                                 (theirs['received_cents'], theirs['pending_cents'] + theirs['scheduled_cents'], theirs['mapped_cents']),
                                 f'{where}: Meus trabalhos e ganhos x Registros ({start} a {end}, {basis})')

    # ------------------------------------------------------------------ banco (só leitura para conferir; as ações vão pela API)
    def own_rows(self):
        """Lançamentos do retrato sem os importados (IMPORTED), na ordem do retrato."""
        return [r for r in self.store.snapshot()['ledger'] if not r['request_key'].startswith('seed:')]

    def rows(self):
        return {r['id']: r for r in self.store.snapshot(PAID)['ledger']}

    def job_rows(self, m):
        """Lançamentos do trabalho do modelo: os que ele conhece e os que o painel ligou a eles (o mesmo ``job`` no retrato)."""
        rows = {i: r for i, r in self.rows().items() if not r['request_key'].startswith('seed:')}  # os importados não são do trabalho
        m['ids'] = {i for i in m['ids'] if i in rows or not i.startswith('seed:')}
        jobs = {rows[i]['job'] for i in m['ids'] if i in rows}
        found = {i: r for i, r in rows.items() if r['job'] in jobs}
        m['ids'] |= set(found)
        return found

    def view(self, m):
        rows = sorted((i, r['status'], r['amount_cents'], r['due_on']) for i, r in self.job_rows(m).items())
        if m.get('agenda'):
            job = next(j for j in self.store.snapshot(PAID)['schedule'] if j['id'] == m['agenda'])
            rows.append(('agenda', job['state'], job['entry_id'], job.get('due_on')))
        return rows

    # ------------------------------------------------------------------ modelo
    def worth(self, m):
        if m['kind'] == 'fixo':
            return m['bv']
        if m['kind'] in ('parcial', 'linha'):
            return m['V']
        hourly = half_up(Decimal(m['minutes']) * m['rate'] / 60)
        commission = half_up(Decimal(m['sales']) / m['divisor']) if m['divisor'] else 0
        # Decisão 13: as horas registradas no formulário valem como o turno (entram em W, não no valor da base).
        return max(hourly + commission, m.get('hours', 0))

    def expected(self, m, rows):
        short = sum(before - rows[i]['amount_cents'] for i, before in m['short'].items() if rows.get(i, {}).get('status') == 'received')
        return max(max(self.worth(m), m['bv']) - m['removed'] - short, m['rec'])

    def check(self, m, where):
        rows = self.job_rows(m)
        active = [r for r in rows.values() if r['status'] != 'cancelled']
        total = sum(r['amount_cents'] for r in active)
        received = sum(r['amount_cents'] for r in active if r['status'] == 'received')
        self.assertEqual(received, m['rec'], f'{where}: recebido')
        self.assertEqual(total, self.expected(m, rows), f'{where}: soma do trabalho (W={self.worth(m)}, bv={m["bv"]}, rec={m["rec"]}, removed={m["removed"]})')
        for r in active:
            self.assertEqual(r['income_category'], m['cat'], f'{where}: tipo de renda de “{r["label"]}”')
            if r['status'] in ('pending', 'scheduled'):
                self.assertIn(r['due_on'], m['dues'], f'{where}: previsão de “{r["label"]}”')
            self.assertEqual(r['work_on'], m['work'], f'{where}: dia do trabalho de “{r["label"]}”')
        if m.get('bystander'):
            ident, seen = m['bystander']
            other = self.rows()[ident]
            self.assertEqual((other['status'], other['amount_cents'], other['due_on'], other['work_on'], other['job'] in {r['job'] for r in active}),
                             seen + (False,), f'{where}: o outro trabalho do mesmo dia não muda')
        if m.get('agenda'):
            job = next(j for j in self.store.snapshot(PAID)['schedule'] if j['id'] == m['agenda'])
            if job['state'] != 'cancelled':
                # A agenda acompanha o trabalho: ligada a um lançamento dele (ativo, enquanto o trabalho tiver algum ativo).
                self.assertIn(job['entry_id'], rows, f'{where}: a agenda aponta para um lançamento do trabalho')
                if active:
                    self.assertIn(job['entry_id'], {r['id'] for r in active}, f'{where}: a agenda aponta para um lançamento ativo')
                    # Concluída pelo pagamento antecipado enquanto aponta para um recebido; com o valor de volta a receber, volta a
                    # confirmada (aguardando o recebimento), aprovado pelo dono.
                    linked = rows[job['entry_id']]['status']
                    self.assertEqual(job['state'], 'worked' if linked == 'received' else 'confirmed', f'{where}: situação da agenda')
            else:
                self.assertFalse(active, f'{where}: agenda cancelada com o trabalho ainda ativo')
        self.report_matches(where)
        self.hourly_matches(m, where, rows)

    # ------------------------------------------------------------------ pontos de partida
    def project_place(self):
        ident = uuid.uuid4().hex
        with self.store.connection() as db:
            db.execute("INSERT INTO workplaces(id,name,mode,amount_cents,commission_divisor,category) VALUES(?,?,'hourly',5000,NULL,'project')", (ident, 'Projeto Atlas'))
        return ident

    def shift_model(self, shift, kind='hora', cat='freelance', rate=2200, divisor=33, minutes=300, sales=0):
        return {'kind': kind, 'cat': cat, 'shift': shift, 'rate': rate, 'divisor': divisor, 'minutes': minutes, 'sales': sales, 'bv': 0, 'rec': 0,
                'removed': 0, 'short': {}, 'ids': set(), 'tickets': [], 'base': None, 'dues': {DUE}, 'work': WORK, 'source': 'RT166', 'agenda': None,
                'partial': set(), 'shift_time': minutes, 'hours_time': None}

    def line_model(self, kind, V, ident, source, rec=0, work=WORK, dues=(DUE,), agenda=None):
        """Trabalho sem turno: ``linha`` (um lançamento só, sem parcial) ou ``parcial`` (com recebimento parcial ou com a diferença das
        horas ligada): vale V; o dono tira (removed) o que cancela ou corrige a receber; o recebido não muda V."""
        return {'kind': kind, 'cat': 'freelance', 'V': V, 'bv': 0, 'rec': rec, 'removed': 0, 'short': {}, 'ids': {ident}, 'tickets': [], 'base': None, 'root': ident,
                'shift': None, 'divisor': None, 'dues': set(dues), 'work': work, 'source': source, 'agenda': agenda, 'partial': set(),
                'shift_time': None, 'hours_time': None}

    def hours_job(self):
        """Bar Hora: R$ 80 a receber e "Registrar freelance" com 5h (R$ 150), "Sim": 80 + 70 (diferença das horas, ligada, sem turno)."""
        self.store.apply(self.card('pending', '80', source='Bar Hora'))
        card = self.store.proposal({'kind': 'pending', 'source': 'Bar Hora', 'workplace_id': self.hourly, 'hours': '5', 'amounts': ['150'], 'date': DUE,
                                    'work_date': WORK, 'label': 'Horas', 'income_category': 'freelance'})
        answer(self.store, card, same_job=True)
        return next(r for r in self.store.snapshot()['ledger'] if r['amount_cents'] == 8000)

    def agenda_job(self):
        """Central Fixa (valor fixo) agendada para 26/12, R$ 200 previstos para 30/12: um programado ligado à agenda."""
        self.store.command({'entity': 'agenda', 'action': 'create', 'request_key': self.key('agendar'), 'state': 'confirmed', 'workplace_id': self.fixed,
                            'date': AGENDA_DAY, 'start_time': '19:00', 'amount': '200', 'payment_date': AGENDA_DUE})
        job = self.store.snapshot()['schedule'][0]
        return job['id'], self.own_rows()[0]

    def legacy_350(self, discount=False, short=False):
        """Turno RT166 encerrado pela 3.5.0: o turno e o lançamento gravados direto (a 3.5.0 cria o lançamento sem evento), 5h × 22 =
        R$ 110 a receber. Com ``discount``, o dono corrige para R$ 100 ainda na 3.5.0; com ``short``, usa "Recebi outro valor" R$ 90 na
        3.5.0 (recebido a menos, sem restante)."""
        shift, entry = uuid.uuid4().hex, uuid.uuid4().hex
        with self.store.connection() as db:
            db.execute("INSERT INTO shifts VALUES(?,?,?,'closed','rt166','RT166',2200,0,33,NULL)", (shift, WORK + 'T10:00:00-03:00', WORK + 'T15:00:00-03:00'))
            db.execute("INSERT INTO ledger VALUES(?,?,?,?,?,?,?,?,?,?)", (entry, 'RT166', 'Turno de 10/12 — 5h00', 11000, 'pending', None, DUE, shift, WORK + 'T15:00:00-03:00', 'proposta-350'))
            raw = db.execute('SELECT * FROM ledger WHERE id=?', (entry,)).fetchone()
            if discount:
                self.store._ledger_change(db, raw, {'amount_cents': 10000}, 'desconto-350')
                raw = db.execute('SELECT * FROM ledger WHERE id=?', (entry,)).fetchone()
            if short:
                self.store._ledger_change(db, raw, {'status': 'received', 'received_on': WORK, 'amount_cents': 9000}, 'outro-valor-350')
        m = self.shift_model(shift)
        m['ids'] = {entry}
        m['removed'] = 1000 if discount else 0
        if short:
            m['short'][entry] = 10000 if discount else 11000
            m['rec'] = 9000
        return m

    def start_point(self, name, rng):
        self.clock.return_value = BOOK
        if name in ('parcial_sem_turno', 'parcial_corrigido_antes', 'parcial_desfeito'):
            self.store.apply(self.card('pending', '200', source='A+ Gastronomia'))
            row = self.own_rows()[0]
            value = 20000
            if name == 'parcial_corrigido_antes':
                # O dono corrige o valor (para menos ou para mais) ANTES do recebimento parcial: o trabalho vale o valor corrigido.
                value = rng.choice((18000, 16000, 22000, 25000))
                self.store.command({'action': 'edit', 'id': row['id'], 'revision': row['revision'], 'amount': f'{value / 100:.2f}', 'request_key': self.key('antes')})
                row = self.own_rows()[0]
            self.clock.return_value = PAID
            key = self.key('inicio')
            self.store.command({'action': 'receive', 'id': row['id'], 'revision': row['revision'], 'amount': '150', 'date': PAID, 'request_key': key})
            if name == 'parcial_desfeito':
                # "Desfazer" do parcial: o trabalho volta a ser um lançamento só, sem parcial.
                self.undo(('proposta', key))
                return self.line_model('linha', value, row['id'], 'A+ Gastronomia')
            return self.line_model('parcial', value, row['id'], 'A+ Gastronomia', rec=15000)
        if name in ('horas_sem_turno', 'horas_parcial_na_base'):
            base = self.hours_job()
            m = self.line_model('parcial', 15000, base['id'], 'Bar Hora')
            # 5h registradas com "Sim" (decisão 13): as horas definem o valor (W = 150) e a base é o lançado antes delas (80, a raiz).
            m.update(hours_time=300, base=base['id'], bv=8000)
            if name == 'horas_parcial_na_base':
                self.clock.return_value = PAID
                self.store.command({'action': 'receive', 'id': base['id'], 'revision': base['revision'], 'amount': '60', 'date': PAID, 'request_key': self.key('inicio')})
                m['rec'] = 6000
                m['partial'].add(base['id'])
            return m
        if name == 'duas_medidas_turno':
            # Bar Hora 80 + 5h "Sim" (80 + 70) + 4h "Sim" (continua 150), com os 80 recebidos ou não; turno de 1h (30), "Sim": a base da
            # medida mais recente é o lançado nela (150), igual com e sem turno (decisão 13); o turno não muda nada.
            base = self.hours_job()
            answer(self.store, self.store.proposal({'kind': 'pending', 'source': 'Bar Hora', 'workplace_id': self.hourly, 'hours': '4', 'amounts': ['120'],
                                                    'date': DUE, 'work_date': WORK, 'label': 'Horas', 'income_category': 'freelance'}), same_job=True)
            rec = 0
            if rng.random() < 0.5:
                self.clock.return_value = PAID
                row = next(r for r in self.own_rows() if r['id'] == base['id'])
                self.store.command({'action': 'receive', 'id': row['id'], 'revision': row['revision'], 'date': PAID, 'request_key': self.key('inicio')})
                rec = 8000
            shift = self.start(self.hourly)
            self.close(end='11:00', entry=base['id'])
            m = self.shift_model(shift, rate=3000, divisor=None, minutes=60)
            m.update(bv=15000, base=base['id'], rec=rec, hours=12000, source='Bar Hora', ids={r['id'] for r in self.own_rows()})
            return m
        if name == 'marca_360':
            # Trabalho gravado pela 3.6.0: 80 + 70 (5h "Sim"), só com a marca da diferença (sem hours_measure, sem minutos): a mesma conta
            # das horas (W = 150, base = 80), sem tempo no relatório.
            base = self.hours_job()
            with self.store.connection() as db:
                db.execute("DELETE FROM meta WHERE key LIKE 'hours_measure:%' OR key LIKE 'hours_diff:%'")
                for r in db.execute("SELECT key,value FROM meta WHERE key LIKE 'partial_value:%'").fetchall():
                    info = json.loads(r['value'])
                    info.pop('minutes', None)
                    db.execute('UPDATE meta SET value=? WHERE key=?', (json.dumps(info), r['key']))
            m = self.line_model('parcial', 15000, base['id'], 'Bar Hora')
            m.update(base=base['id'], bv=8000)
            return m
        if name in ('bar_hora_linha', 'bar_hora_parcial'):
            # Bar Hora: R$ 80 a receber (com "Outro valor" 50 no parcial); as horas entram no meio da sequência (passo horas_sim).
            self.store.apply(self.card('pending', '80', source='Bar Hora'))
            base = self.own_rows()[0]
            if name == 'bar_hora_linha':
                return self.line_model('linha', 8000, base['id'], 'Bar Hora')
            self.clock.return_value = PAID
            self.store.command({'action': 'receive', 'id': base['id'], 'revision': base['revision'], 'amount': '50', 'date': PAID, 'request_key': self.key('inicio')})
            m = self.line_model('parcial', 8000, base['id'], 'Bar Hora', rec=5000)
            m['partial'].add(base['id'])
            return m
        if name == 'horas_com_turno':
            # Bar Hora 80 + 70 (5h × 30 = 150 pelo formulário, "Sim"), com os 80 recebidos ou não; turno de 3h (90) ou 7h (210), "Sim".
            base = self.hours_job()
            if rng.random() < 0.5:
                self.clock.return_value = PAID
                self.store.command({'action': 'receive', 'id': base['id'], 'revision': base['revision'], 'date': PAID, 'request_key': self.key('inicio')})
                rec = 8000
            else:
                rec = 0
            minutes = rng.choice((180, 420))
            shift = self.start(self.hourly)
            self.close(end=f'{10 + minutes // 60}:00', entry=base['id'])
            m = self.shift_model(shift, rate=3000, divisor=None, minutes=minutes)
            m.update(bv=8000, base=base['id'], rec=rec, hours=15000, source='Bar Hora', ids={r['id'] for r in self.store.snapshot()['ledger']})
            return m
        if name in ('agenda_fixa', 'agenda_parcial'):
            agenda, line = self.agenda_job()
            m = self.line_model('linha', 20000, line['id'], 'Central Fixa', work=AGENDA_DAY, dues=(AGENDA_DUE,), agenda=agenda)
            if name == 'agenda_parcial':
                # Pago em parte antes do trabalho: 150 + 50 (a agenda fica concluída pelo pagamento antecipado).
                self.clock.return_value = PAID
                self.store.command({'action': 'receive', 'id': line['id'], 'revision': line['revision'], 'amount': '150', 'date': PAID, 'request_key': self.key('inicio')})
                m.update(kind='parcial', rec=15000)
            return m
        if name.startswith('legado_350'):
            return self.legacy_350(discount='desconto' in name, short='a_menos' in name)
        if name == 'valor_fixo_antigo':
            self.store.apply(self.card('pending', '100', source='Central Fixa'))
            base = self.own_rows()[0]
            shift = legacy_fixed_shift(self.store, self.fixed, WORK, '10:00', 15000)
            self.clock.return_value = WORK
            self.close()
            m = self.shift_model(shift, kind='fixo', divisor=None)
            m.update(bv=10000, base=base['id'], ids={base['id']}, source='Central Fixa')
            return m
        if name.startswith('projeto'):
            place = self.project_place()
            base = None
            if name == 'projeto_com_base':
                self.store.apply(self.store.proposal({'kind': 'pending', 'source': 'Projeto Atlas', 'amounts': ['100'], 'date': DUE, 'work_date': WORK,
                                                      'label': 'Etapa', 'income_category': 'project'}))
                base = self.own_rows()[0]
            shift = self.start(place)
            self.close()
            m = self.shift_model(shift, cat='project', rate=5000, divisor=None)
            m['source'] = 'Projeto Atlas'
            m['ids'] = {r['id'] for r in self.store.snapshot()['ledger']}
            if base:
                m.update(bv=10000, base=base['id'])
            return m
        if name == 'meia_noite':
            self.clock.return_value = '2026-11-30'
            self.store.apply(self.card('pending', '80', work='2026-12-01', date=DUE))
            base = self.own_rows()[0]
            self.store.apply(self.store.proposal({'kind': 'start', 'date': '2026-11-30', 'start_time': '22:00', 'workplace_id': 'rt166'}))
            shift = self.store.snapshot()['active_shift']['id']
            self.clock.return_value = '2026-12-01'
            answer(self.store, self.store.proposal({'kind': 'close', 'date': '2026-12-01', 'end_time': '02:00', 'payment_date': DUE}), same_job=True)
            m = self.shift_model(shift, minutes=240)
            m.update(bv=8000, base=base['id'], ids={r['id'] for r in self.store.snapshot()['ledger']}, work='2026-12-01')
            return m
        base = None
        if name == 'hora_base_nao':
            # R$ 80 de outro trabalho do mesmo dia; o encerramento responde "Não": o turno é um trabalho à parte, sem base.
            self.store.apply(self.card('pending', '80'))
            other = self.own_rows()[0]['id']
            shift = self.start()
            self.close(same_job=False)
            m = self.shift_model(shift)
            m['ids'] = {r['id'] for r in self.store.snapshot()['ledger'] if r['id'] != other}
            return m
        if name == 'hora_base_a_receber':
            self.store.apply(self.card('pending', '80'))
        elif name == 'hora_base_recebida':
            self.store.apply(self.card('payment', '80', date=BOOK))
        elif name == 'base_paga_em_parte':
            self.store.apply(self.card('pending', '80'))
            row = self.own_rows()[0]
            self.store.command({'action': 'receive', 'id': row['id'], 'revision': row['revision'], 'amount': '60', 'date': BOOK, 'request_key': self.key('parte')})
        rows = self.own_rows()
        if rows:
            base = next(r for r in rows if r['label'] == 'Lançado antes')
        shift = self.start()
        self.close()
        m = self.shift_model(shift)
        m['ids'] = {r['id'] for r in self.store.snapshot()['ledger']}
        if base:
            m.update(bv=8000, base=base['id'], rec=6000 if name == 'base_paga_em_parte' else (8000 if name == 'hora_base_recebida' else 0))
            if name == 'base_paga_em_parte':
                m['partial'].add(base['id'])
        return m

    # ------------------------------------------------------------------ passos
    def run_step(self, m, kind, rng, rows):
        """Executa um passo; atualiza o modelo; devolve (descrição, evento para o Desfazer ou None, conferência extra ou None)."""
        open_rows = [r for r in rows.values() if r['status'] in ('pending', 'scheduled')]
        received = [r for r in rows.values() if r['status'] == 'received']
        active = open_rows + received
        key = self.key(kind)
        command = lambda payload: self.store.command({**payload, 'request_key': key})
        if kind in ('recebi', 'menor', 'maior') and open_rows:
            row = rng.choice(open_rows)
            amount = row['amount_cents']
            value = amount if kind == 'recebi' else (rng.randint(1, amount - 1) if kind == 'menor' and amount > 1 else amount + rng.randint(1, 5000))
            if kind == 'menor' and amount <= 1:
                return None
            others = [r for r in open_rows if r['id'] != row['id']]
            result = command({'action': 'receive', 'id': row['id'], 'revision': row['revision'], 'date': PAID, 'amount': f'{value / 100:.2f}'})
            self.received(m, value, row, others)
            if value < amount:
                m['partial'].add(row['id'])
            elif others:
                self.paid_in_part(m, others, value - amount)
            def line(after, row=row, value=value, others=others):
                # Regra da linha: a linha tocada fica recebida; menor é parcial dela (o restante, com a previsão dela); maior quita a linha.
                got = after[row['id']]
                self.assertEqual(got['status'], 'received', 'a linha tocada fica recebida')
                if value < row['amount_cents']:
                    self.assertEqual(got['amount_cents'], value)
                    rest = [r for i, r in after.items() if i not in rows and r['status'] == 'pending']
                    self.assertEqual([(r['amount_cents'], r['due_on']) for r in rest][:1], [(row['amount_cents'] - value, row['due_on'])], 'restante da linha')
                else:
                    self.assertEqual(got['amount_cents'], row['amount_cents'] if others else value)
            return f'{kind} {value} em “{row["label"]}”', result.get('event_id'), line
        if kind == 'cartao_sim' and open_rows and m['cat'] == 'freelance':
            # "Já recebi" pelo cartão (chat ou formulário), com "Sim, desse trabalho": vale sobre o que está a receber do trabalho, do mais
            # antigo ao mais novo; menor é parcial, maior vale o que entrou.
            open_total = sum(r['amount_cents'] for r in open_rows)
            value = rng.choice((rng.randint(1, max(1, open_total - 1)), open_total, open_total + rng.randint(1, 5000)))
            card = self.card('payment', f'{value / 100:.2f}', source=m['source'], work=m['work'], date=PAID)
            if rng.random() < 0.5:
                # Serviço e duração editados no cartão (#29): não mudam nenhum valor; ficam no lançamento escolhido.
                self.store.edit_proposal(card, {'service': 'Copa', 'duration': str(rng.randint(1, 8))}, 0)
            try:
                self.store.apply(card)
                raise AssertionError('o cartão não perguntou "É o mesmo trabalho?" com o trabalho no mesmo dia')
            except SameJobQuestion as asked:
                chosen = next((c['entry_id'] for c in asked.question['candidates'] if c['entry_id'] in rows), None)
                self.assertIsNotNone(chosen, 'o trabalho está entre as opções da pergunta')
                self.store.apply(card, same_job=True, same_job_entry=chosen, same_job_token=asked.question['token'])
            if m['kind'] == 'linha' and len(open_rows) == 1:
                self.received(m, value, open_rows[0], [])
            else:
                m['rec'] += value
            self.paid_in_part(m, open_rows, value)
            return f'cartão "Já recebi" {value} com Sim', ('proposta', card), None
        if kind == 'horas_sim' and m['source'] == 'Bar Hora' and m['kind'] in ('linha', 'parcial') and active:
            # "Registrar freelance" com horas, "Sim, desse trabalho" (decisões 5 e 13): horas a mais que o lançado entram a receber, ligadas,
            # e passam a definir o valor do trabalho (a medida mais recente); horas a menos não mudam nada.
            hours = rng.randint(1, 10)
            card = self.store.proposal({'kind': 'pending', 'source': 'Bar Hora', 'workplace_id': self.hourly, 'hours': str(hours), 'amounts': [str(hours * 30)],
                                        'date': DUE, 'work_date': m['work'], 'label': 'Horas', 'income_category': 'freelance'})
            try:
                self.store.apply(card)
                raise AssertionError('o formulário não perguntou "É o mesmo trabalho?" com o trabalho no mesmo dia')
            except SameJobQuestion as asked:
                chosen = next((c['entry_id'] for c in asked.question['candidates'] if c['entry_id'] in rows), None)
                self.assertIsNotNone(chosen, 'o trabalho está entre as opções da pergunta')
                self.store.apply(card, same_job=True, same_job_entry=chosen, same_job_token=asked.question['token'])
            # Horas com "Sim" são sempre a medida mais recente do tempo e do valor do trabalho (decisão 13), também sem diferença a lançar:
            # o trabalho passa a valer max(horas, base) + ajustes − cancelados, com a base = o lançado antes delas (a raiz corrige a base).
            self.hours_mark(m, hours, active)
            return f'{hours}h com Sim', ('proposta', card), None
        if kind == 'acordo':
            # Acordo do cliente salvo (#29): prazo habitual e observações; vale só para o que for lançado depois, nada muda no trabalho.
            place = next((p for p in self.store.snapshot(PAID)['workplaces'] if p['name'] == m['source']), None)
            if not place:
                return None
            before = self.view(m)
            self.store.edit_agreement({'request_key': key, 'id': place['id'], 'expected': {'payment_days': place.get('payment_days'), 'notes': place.get('agreement_notes') or ''},
                                       'payment_days': rng.choice((None, 0, 7, 15, 30)), 'notes': rng.choice(('', 'Paga por Pix'))})
            self.assertEqual(self.view(m), before, 'salvar o acordo não muda nenhum lançamento')
            m.setdefault('agreements', 0)
            m['agreements'] += 1
            return 'acordo salvo', None, None
        if kind == 'agenda_sim' and m['source'] == 'Bar Hora' and m['kind'] in ('linha', 'parcial') and active:
            # "Registrar ganhos" de um trabalho da agenda (#29, "Como foi o turno?"), com a previsão sugerida pelo acordo e serviço e
            # duração; o trabalho já existe ("Sim"): as horas a mais que o lançado entram a receber e definem o valor (decisões 5 e 13).
            place = next(p for p in self.store.snapshot(PAID)['workplaces'] if p['id'] == self.hourly)
            known = {j['id'] for j in self.store.snapshot(PAID)['schedule']}
            self.store.command({'entity': 'agenda', 'action': 'create', 'request_key': key + ':agenda', 'state': 'confirmed', 'workplace_id': self.hourly,
                                'date': m['work'], 'start_time': '10:00'})
            job = next(j for j in self.store.snapshot(PAID)['schedule'] if j['id'] not in known)
            hours = rng.randint(1, 10)
            due = earnings.date.fromisoformat(m['work']).toordinal() + (place.get('payment_days') or 0)
            payload = {'entity': 'agenda', 'action': 'complete', 'request_key': key, 'id': job['id'], 'revision': job['revision'], 'workplace_id': self.hourly,
                       'start_time': '10:00', 'end_time': f'{10 + hours:02}:00', 'date': earnings.date.fromordinal(due).isoformat(),
                       'service': 'Garçom', 'duration': '9'}
            try:
                self.store.command(payload)
                raise AssertionError('"Registrar ganhos" não perguntou "É o mesmo trabalho?" com o trabalho no mesmo dia')
            except SameJobQuestion as asked:
                chosen = next((c['entry_id'] for c in asked.question['candidates'] if c['entry_id'] in rows), None)
                self.assertIsNotNone(chosen, 'o trabalho está entre as opções da pergunta')
                try:
                    result = self.store.command({**payload, 'same_job': True, 'same_job_entry': chosen, 'same_job_token': asked.question['token']})
                except ActionValidationError as refused:
                    if 'já está ligado a outro trabalho da agenda' in str(refused):
                        return None  # o lançamento já é de outra agenda: recusado, nada muda
                    raise
            self.hours_mark(m, hours, active)  # a chegada até a saída é a medida de horas mais recente, com ou sem diferença
            def details(after, chosen=chosen, m=m):
                # O serviço é do trabalho (todas as linhas); o tempo é o do trabalho, uma vez só (conferido em hourly_matches).
                self.assertEqual((after[chosen]['service'], after[chosen]['duration_minutes']), ('Garçom', self.job_time(m)), 'serviço e tempo do trabalho')
            return f'Registrar ganhos {hours}h com Sim', result.get('event_id'), details
        if kind == 'remarcar' and open_rows:
            row = rng.choice(open_rows)
            day = rng.choice([d for d in NEW_DUES if d != row['due_on']])
            result = command({'action': 'reschedule', 'id': row['id'], 'revision': row['revision'], 'date': day})
            m['dues'].add(day)
            return f'remarcar “{row["label"]}” para {day}', result.get('event_id'), None
        if kind == 'cancelar_ultimo' and len(active) == 1 and open_rows:
            # O último lançamento ativo do trabalho, a receber: o dono cancela (o cliente não vai pagar); o trabalho fica sem nada ativo.
            row = open_rows[0]
            result = command({'action': 'cancel', 'id': row['id'], 'revision': row['revision']})
            m['removed'] += row['amount_cents']
            return f'cancelar o último ativo {row["amount_cents"]} “{row["label"]}”', result.get('event_id'), None
        if kind == 'cancelar_recebido' and received:
            # Decisões 10, 11 (turno) e 12 (parcial sem turno): o recebido cancelado volta a receber na hora. Previsão em níveis: a do
            # próprio cancelado; sem ela, a de outro lançamento do trabalho; sem nenhuma, hoje. Um lançamento só, sem parcial: ele sai.
            row = rng.choice(received)
            result = command({'action': 'cancel', 'id': row['id'], 'revision': row['revision']})
            m['rec'] -= row['amount_cents']
            m['short'].pop(row['id'], None)
            if m['kind'] == 'linha':
                m['removed'] = m['V']
            others = {r['due_on'] for r in rows.values() if r['id'] != row['id'] and r.get('due_on')}
            def levels(after, row=row, others=others):
                grown = [r for i, r in after.items() if r['status'] in ('pending', 'scheduled')
                         and (i not in rows or r['amount_cents'] > rows[i]['amount_cents'] or rows[i]['status'] not in ('pending', 'scheduled'))]
                allowed = {row['due_on']} if row.get('due_on') else (others or {PAID})
                for r in grown:
                    self.assertIn(r['due_on'], allowed, f'previsão do que voltou a receber (“{r["label"]}”)')
            return f'cancelar recebido {row["amount_cents"]} “{row["label"]}”', result.get('event_id'), levels
        if kind == 'cancelar_a_receber' and open_rows and len(active) > 1:
            row = rng.choice(open_rows)
            result = command({'action': 'cancel', 'id': row['id'], 'revision': row['revision']})
            m['removed'] += row['amount_cents']
            return f'cancelar a receber {row["amount_cents"]} “{row["label"]}”', result.get('event_id'), None
        if kind == 'corrigir' and active:
            row = rng.choice(active)
            old = row['amount_cents']
            new = max(100, old + rng.choice((-1, 1)) * rng.randint(100, 3000))
            if new == old:
                return None
            result = command({'action': 'edit', 'id': row['id'], 'revision': row['revision'], 'amount': f'{new / 100:.2f}'})
            # A base paga em parte tem o restante dela ("Restante de <a base>"): aí o recebido corrigido não muda o valor da base.
            # (a linha que teve recebimento parcial, ou o restante de um parcial; o parcial desfeito não conta).
            made = row.get('request_key') or ''
            in_family = row['id'] in m['partial'] or made.startswith('partial:') or bool(re.match(r'balance:.+:[pv]\d+$', made))
            if m['kind'] == 'linha':
                m['V'] += new - old               # um lançamento só: a correção é o valor dele
                if row['status'] == 'received':
                    m['rec'] += new - old
            elif row['status'] in ('pending', 'scheduled'):
                if row['id'] == m['base']:
                    m['bv'] += new - old          # a base corrigida corrige o que ela vale
                else:
                    m['removed'] += old - new     # desconto (ou acréscimo) numa diferença ou restante
            else:
                m['rec'] += new - old
                if row['id'] == m['base'] and not in_family:
                    m['bv'] += new - old          # recebido da base (sem restante): corrige o valor da base
            return f'corrigir {old}→{new} “{row["label"]}” ({row["status"]})', result.get('event_id'), None
        if kind in ('comanda', 'cancelar_comanda') and m['divisor'] and m['kind'] == 'hora':
            if not active:
                return None
            if kind == 'comanda':
                card = self.store.proposal({'kind': 'tickets', 'shift_id': m['shift'], 'amounts': ['330'], 'ticket_times': ['14:00']})
                self.store.apply(card)
                with self.store.connection() as db:
                    m['tickets'].append(db.execute('SELECT id FROM tickets WHERE shift_id=? ORDER BY rowid DESC LIMIT 1', (m['shift'],)).fetchone()['id'])
                m['sales'] += 33000
                return 'comanda 330', ('proposta', card), None
            if not m['tickets']:
                return None
            ticket = m['tickets'].pop()
            card = self.store.proposal({'kind': 'ticket_delete', 'ticket_id': ticket})
            self.store.apply(card)
            m['sales'] -= 33000
            return 'cancelar comanda 330', ('proposta', card), None
        return None

    @staticmethod
    def hours_mark(m, hours, active):
        """Medida de horas com "Sim" no modelo do trabalho sem turno: W = as horas, base = o lançado antes delas, ajustes do zero."""
        m.update(kind='parcial', V=hours * 3000, removed=0, bv=sum(r['amount_cents'] for r in active), base=m['root'], hours_time=hours * 60)

    @staticmethod
    def paid_in_part(m, open_rows, value):
        """Quitação do mais antigo ao mais novo (o último fica com o que sobrar): a linha paga só em parte teve recebimento parcial."""
        ordered = sorted(open_rows, key=lambda r: r['created_at'])
        for index, row in enumerate(ordered):
            if value <= 0:
                break
            pay = value if index == len(ordered) - 1 or value < row['amount_cents'] else row['amount_cents']
            if pay < row['amount_cents']:
                m['partial'].add(row['id'])
            value -= pay

    @staticmethod
    def received(m, value, row, others):
        """Recebimento no modelo: soma ao recebido. Um lançamento só: menor vira parcial (o trabalho vale o que a linha valia), maior
        vale o que entrou."""
        m['rec'] += value
        if m['kind'] == 'linha' and not others:
            if value < row['amount_cents']:
                m['kind'] = 'parcial'
            elif value > row['amount_cents']:
                m['V'] = value

    def undo(self, event):
        if isinstance(event, tuple):
            with self.store.connection() as db:
                event = db.execute('SELECT id FROM action_events WHERE request_key=? AND undone=0', (event[1],)).fetchone()['id']
        self.store.command({'action': 'undo', 'event_id': event, 'request_key': self.key('desfazer')})

    def sequence(self, seed):
        rng = random.Random(seed)
        self.setUp()
        start = STARTS[seed % len(STARTS)]
        m = self.start_point(start, rng)
        self.clock.return_value = PAID
        # Outro trabalho do mesmo cliente e dia ("Não, é outro trabalho"): nada do que acontece neste trabalho pode mudá-lo.
        known = set(self.rows())
        answer(self.store, self.card('pending', '45', source=m['source'], work=m['work'], date=DUE), same_job=False)
        other = next(r for i, r in self.rows().items() if i not in known)
        m['bystander'] = (other['id'], (other['status'], other['amount_cents'], other['due_on'], other['work_on']))
        trail = [f'semente {seed}, início {start}']
        self.job_rows(m)
        for r in self.job_rows(m).values():
            if r.get('due_on'):
                m['dues'].add(r['due_on'])
        where = lambda: ' · '.join(trail)
        self.check(m, where())
        history = []
        for _ in range(rng.randint(10, 20)):
            rows = self.job_rows(m)
            kind = rng.choice(('recebi', 'menor', 'maior', 'cancelar_recebido', 'cancelar_a_receber', 'corrigir', 'corrigir', 'comanda', 'cancelar_comanda',
                               'desfazer', 'desfazer_antigo', 'cartao_sim', 'remarcar', 'cancelar_ultimo', 'horas_sim', 'acordo', 'agenda_sim'))
            if kind == 'desfazer' and history and history[-1][1]:
                before_view, before_model, event = history[-1][1], history[-1][2], history[-1][3]
                self.undo(event)
                trail.append('desfazer')
                # O que a ação criou fica no histórico, cancelado; o resto volta exatamente ao que era.
                known = {row[0] for row in before_view}
                after = [row for row in self.view(m) if row[0] in known or row[1] != 'cancelled']
                self.maxDiff = None
                self.assertEqual(after, before_view, where() + ': o Desfazer volta exatamente ao estado de antes')
                ids = m['ids']
                m.clear(); m.update(copy.deepcopy(before_model)); m['ids'] |= ids
                history.append(('desfazer', None, None, None))
                self.check(m, where())
                continue
            if kind == 'desfazer_antigo' and len(history) >= 2 and history[-2][3] and history[-1][0] not in ('desfazer', 'recusado'):
                before = self.view(m)
                trail.append('desfazer antigo')
                with self.assertRaisesRegex(ValueError, 'mudou depois desta ação|recebeu outra alteração|mudou depois do encerramento', msg=where()):
                    self.undo(history[-2][3])
                self.assertEqual(self.view(m), before, where() + ': Desfazer recusado não muda nada')
                history.append(('recusado', None, None, None))
                continue
            if kind.startswith('desfazer'):
                continue
            before_view, before_model = self.view(m), copy.deepcopy(m)
            all_cancelled = rows and all(r['status'] == 'cancelled' for r in rows.values())
            if kind in ('comanda', 'cancelar_comanda') and all_cancelled:
                continue
            try:
                done = self.run_step(m, kind, rng, rows)
            except ValueError as refused:
                self.fail(f'{where()} · {kind}: recusado ({refused})')
            if not done:
                continue
            text, event, extra = done
            trail.append(text)
            if extra:
                try:
                    extra(self.job_rows(m))
                except AssertionError as error:
                    raise AssertionError(f'{where()}: {error}') from None
            self.check(m, where())
            if event is not None:  # sem Desfazer (acordo salvo): não muda o trabalho, e o Desfazer seguinte é o da ação de antes
                history.append((kind, before_view, before_model, event))

    def test_random_sequences_follow_the_model(self):
        for seed in range(FIRST_SEED, FIRST_SEED + SEQUENCES):
            with self.subTest(seed=seed):
                self.sequence(seed)


if __name__ == '__main__':
    unittest.main()
