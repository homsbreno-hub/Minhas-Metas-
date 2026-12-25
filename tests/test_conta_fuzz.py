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

No CI roda com sementes fixas (FUZZ_SEQUENCES, padrão 60). Localmente: FUZZ_SEQUENCES=2000 python3 -m unittest tests.test_conta_fuzz.
Dados fictícios. Uma divergência mostra a semente, o ponto de partida e os passos, para reproduzir com FUZZ_SEED=<semente>.
"""
import copy
import os
import random
import unittest
import uuid
from decimal import ROUND_HALF_UP, Decimal
from datetime import datetime

from same_job_answer import answer, legacy_fixed_shift
from test_conta_do_trabalho import BOOK, DUE, PAID, WORK, Base

SEQUENCES = int(os.environ.get('FUZZ_SEQUENCES', '60'))
FIRST_SEED = int(os.environ.get('FUZZ_SEED', '4700'))
STARTS = ('hora_sem_base', 'hora_base_nao', 'hora_base_a_receber', 'hora_base_recebida', 'base_paga_em_parte', 'valor_fixo_antigo', 'projeto', 'projeto_com_base',
          'parcial_sem_turno', 'legado_350', 'legado_350_desconto', 'legado_350_recebido_a_menos', 'meia_noite')


def half_up(value):
    return int(Decimal(value).quantize(Decimal('1'), rounding=ROUND_HALF_UP))


class Fuzz(Base):
    # ------------------------------------------------------------------ banco (só leitura para conferir; as ações vão pela API)
    def rows(self):
        return {r['id']: r for r in self.store.snapshot(PAID)['ledger']}

    def job_rows(self, m):
        """Lançamentos do trabalho do modelo: os que ele conhece e os que o painel ligou a eles (o mesmo ``job`` no retrato)."""
        rows = self.rows()
        jobs = {rows[i]['job'] for i in m['ids'] if i in rows}
        found = {i: r for i, r in rows.items() if r['job'] in jobs}
        m['ids'] |= set(found)
        return found

    def view(self, m):
        return sorted((i, r['status'], r['amount_cents'], r['due_on']) for i, r in self.job_rows(m).items())

    # ------------------------------------------------------------------ modelo
    def worth(self, m):
        if m['kind'] == 'fixo':
            return m['bv']
        if m['kind'] == 'parcial':
            return m['V']
        hourly = half_up(Decimal(m['minutes']) * m['rate'] / 60)
        commission = half_up(Decimal(m['sales']) / m['divisor']) if m['divisor'] else 0
        return hourly + commission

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

    # ------------------------------------------------------------------ pontos de partida
    def project_place(self):
        ident = uuid.uuid4().hex
        with self.store.connection() as db:
            db.execute("INSERT INTO workplaces(id,name,mode,amount_cents,commission_divisor,category) VALUES(?,?,'hourly',5000,NULL,'project')", (ident, 'Projeto Atlas'))
        return ident

    def shift_model(self, shift, kind='hora', cat='freelance', rate=2200, divisor=33, minutes=300, sales=0):
        return {'kind': kind, 'cat': cat, 'shift': shift, 'rate': rate, 'divisor': divisor, 'minutes': minutes, 'sales': sales, 'bv': 0, 'rec': 0,
                'removed': 0, 'short': {}, 'ids': set(), 'tickets': [], 'base': None, 'dues': {DUE}}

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

    def start_point(self, name):
        self.clock.return_value = BOOK
        if name == 'parcial_sem_turno':
            self.store.apply(self.card('pending', '200', source='A+ Gastronomia'))
            row = self.store.snapshot()['ledger'][0]
            self.clock.return_value = PAID
            self.store.command({'action': 'receive', 'id': row['id'], 'revision': row['revision'], 'amount': '150', 'date': PAID, 'request_key': self.key('inicio')})
            return {'kind': 'parcial', 'cat': 'freelance', 'V': 20000, 'bv': 0, 'rec': 15000, 'removed': 0, 'short': {}, 'ids': {row['id']}, 'tickets': [],
                    'base': None, 'shift': None, 'divisor': None, 'dues': {DUE}}
        if name.startswith('legado_350'):
            return self.legacy_350(discount='desconto' in name, short='a_menos' in name)
        if name == 'valor_fixo_antigo':
            self.store.apply(self.card('pending', '100', source='Central Fixa'))
            base = self.store.snapshot()['ledger'][0]
            shift = legacy_fixed_shift(self.store, self.fixed, WORK, '10:00', 15000)
            self.clock.return_value = WORK
            self.close()
            m = self.shift_model(shift, kind='fixo', divisor=None)
            m.update(bv=10000, base=base['id'], ids={base['id']})
            return m
        if name.startswith('projeto'):
            place = self.project_place()
            base = None
            if name == 'projeto_com_base':
                self.store.apply(self.store.proposal({'kind': 'pending', 'source': 'Projeto Atlas', 'amounts': ['100'], 'date': DUE, 'work_date': WORK,
                                                      'label': 'Etapa', 'income_category': 'project'}))
                base = self.store.snapshot()['ledger'][0]
            shift = self.start(place)
            self.close()
            m = self.shift_model(shift, cat='project', rate=5000, divisor=None)
            m['ids'] = {r['id'] for r in self.store.snapshot()['ledger']}
            if base:
                m.update(bv=10000, base=base['id'])
            return m
        if name == 'meia_noite':
            self.clock.return_value = '2026-11-30'
            self.store.apply(self.card('pending', '80', work='2026-12-01', date=DUE))
            base = self.store.snapshot()['ledger'][0]
            self.store.apply(self.store.proposal({'kind': 'start', 'date': '2026-11-30', 'start_time': '22:00', 'workplace_id': 'rt166'}))
            shift = self.store.snapshot()['active_shift']['id']
            self.clock.return_value = '2026-12-01'
            answer(self.store, self.store.proposal({'kind': 'close', 'date': '2026-12-01', 'end_time': '02:00', 'payment_date': DUE}), same_job=True)
            m = self.shift_model(shift, minutes=240)
            m.update(bv=8000, base=base['id'], ids={r['id'] for r in self.store.snapshot()['ledger']})
            return m
        base = None
        if name == 'hora_base_nao':
            # R$ 80 de outro trabalho do mesmo dia; o encerramento responde "Não": o turno é um trabalho à parte, sem base.
            self.store.apply(self.card('pending', '80'))
            other = self.store.snapshot()['ledger'][0]['id']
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
            row = self.store.snapshot()['ledger'][0]
            self.store.command({'action': 'receive', 'id': row['id'], 'revision': row['revision'], 'amount': '60', 'date': BOOK, 'request_key': self.key('parte')})
        rows = self.store.snapshot()['ledger']
        if rows:
            base = next(r for r in rows if r['label'] == 'Lançado antes')
        shift = self.start()
        self.close()
        m = self.shift_model(shift)
        m['ids'] = {r['id'] for r in self.store.snapshot()['ledger']}
        if base:
            m.update(bv=8000, base=base['id'], rec=6000 if name == 'base_paga_em_parte' else (8000 if name == 'hora_base_recebida' else 0))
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
            m['rec'] += value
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
        if kind == 'cancelar_recebido' and received:
            # Decisões 10, 11 (turno) e 12 (parcial sem turno): o recebido cancelado volta a receber na hora. Previsão em níveis: a do
            # próprio cancelado; sem ela, a de outro lançamento do trabalho; sem nenhuma, hoje.
            row = rng.choice(received)
            result = command({'action': 'cancel', 'id': row['id'], 'revision': row['revision']})
            m['rec'] -= row['amount_cents']
            m['short'].pop(row['id'], None)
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
            in_family = any(r['id'] != row['id'] and r['label'] == 'Restante de ' + row['label'] for r in rows.values())
            if row['status'] in ('pending', 'scheduled'):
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

    def undo(self, event):
        if isinstance(event, tuple):
            with self.store.connection() as db:
                event = db.execute('SELECT id FROM action_events WHERE request_key=? AND undone=0', (event[1],)).fetchone()['id']
        self.store.command({'action': 'undo', 'event_id': event, 'request_key': self.key('desfazer')})

    def sequence(self, seed):
        rng = random.Random(seed)
        self.setUp()
        start = STARTS[seed % len(STARTS)]
        m = self.start_point(start)
        self.clock.return_value = PAID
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
                               'desfazer', 'desfazer_antigo'))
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
                    extra(self.rows())
                except AssertionError as error:
                    raise AssertionError(f'{where()}: {error}') from None
            self.check(m, where())
            history.append((kind, before_view, before_model, event))

    def test_random_sequences_follow_the_model(self):
        for seed in range(FIRST_SEED, FIRST_SEED + SEQUENCES):
            with self.subTest(seed=seed):
                self.sequence(seed)


if __name__ == '__main__':
    unittest.main()
