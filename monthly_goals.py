"""Ciclo mensal acionado pelo proprietário; não modifica lançamentos financeiros."""
import calendar
import json
import re
import sqlite3
import uuid
from datetime import date, datetime

from calculations import goal_totals
from general_goals import goal_list, current_goal, months_range, prune_backups, register_backup


class MonthlyGoalError(ValueError):
    """Validação que pode ser apresentada na interface."""


def month_end(month):
    try:
        if not isinstance(month, str) or not re.fullmatch(r'[0-9]{4}-[0-9]{2}', month):
            raise ValueError()
        first = date.fromisoformat(month + '-01')
        return f'{month}-{calendar.monthrange(first.year, first.month)[1]:02}'
    except ValueError:
        raise MonthlyGoalError('Escolha um mês válido.') from None


def next_month(month):
    first = date.fromisoformat(month + '-01')
    return f'{first.year + (first.month == 12):04}-{first.month % 12 + 1:02}'


def monthly_state(db, config, goals, ledger, day):
    current = day[:7]
    lower, upper = months_range(goal_list(db, config))
    choices = [current]
    if day == month_end(current):
        choices.append(next_month(current))
    choices = [m for m in choices if lower <= m <= upper]
    closed = {r['key'].split(':', 1)[1]: json.loads(r['value']) for r in db.execute("SELECT key,value FROM meta WHERE key LIKE 'monthly_closed:%'")}
    cycles = []
    for month, target in sorted(goals.items()):
        if not lower <= month <= upper:
            continue
        end = month_end(month)
        totals = goal_totals([r for r in ledger if r['status'] != 'received' or r['received_on'] <= day], end, config['goal_start'], config['goal_deadline'], config['goal_cents'], target)
        cycles.append({'month': month, 'end': end, 'target_cents': target,
                       'received_cents': totals['monthly_received_cents'],
                       'pending_cents': totals['monthly_pending_cents'],
                       'can_close': day >= end and month not in closed,
                       'closed': closed.get(month)})
    return {'monthly_cycles': cycles, 'monthly_available_months': choices}


class MonthlyGoals:
    def manage_monthly_goal(self, action, month, amount=None, request_key=None, expected=None):
        from domain import TZ, today, money
        end = month_end(month)
        day = today()
        if action not in ('create', 'update', 'close'):
            raise MonthlyGoalError('Ação da meta não reconhecida.')
        if not isinstance(request_key, str) or not re.fullmatch(r'[a-zA-Z0-9-]{1,100}', request_key):
            raise MonthlyGoalError('Atualize a página antes de confirmar a meta.')
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            # O período das metas gerais é lido já com o bloqueio de escrita: se o prazo fosse
            # conferido antes, um ajuste da meta geral poderia encurtá-lo entre a conferência e
            # a gravação, deixando esta meta mensal fora de todo período.
            goals = goal_list(db, self.config)
            lower, upper = months_range(goals)
            if not lower <= month <= upper:
                raise MonthlyGoalError('Escolha um mês dentro do prazo da meta geral. O prazo geral não será alterado.')
            value = None
            if action != 'close':
                try:
                    value = money(amount)
                except ValueError as error:
                    raise MonthlyGoalError(str(error)) from None
            key = 'monthly_request:' + request_key
            signature = {'action': action, 'month': month, 'amount_cents': value}
            prior = db.execute('SELECT value FROM meta WHERE key=?', (key,)).fetchone()
            if prior:
                if json.loads(prior['value']) != signature:
                    raise MonthlyGoalError('Esta confirmação já foi utilizada. Atualize a página.')
                return {'repeated': True}
            saved = db.execute('SELECT value FROM meta WHERE key=?', ('monthly_goal:' + month,)).fetchone()
            target = int(saved['value']) if saved else self.config['monthly_goals'].get(month)
            if db.execute('SELECT 1 FROM meta WHERE key=?', ('monthly_closed:' + month,)).fetchone():
                raise MonthlyGoalError('Esta meta já foi encerrada. Ela permanece no histórico.')
            current = day[:7]
            choices = [current] + ([next_month(current)] if day == month_end(current) else [])
            if action == 'create':
                if target is not None:
                    raise MonthlyGoalError('Este mês já tem uma meta. Ela foi preservada.')
                if month not in choices:
                    raise MonthlyGoalError('Crie a meta do mês vigente ou, no último dia, a do mês seguinte.')
            else:
                if target is None:
                    raise MonthlyGoalError('Este mês ainda não tem uma meta cadastrada.')
                if action == 'update' and month not in choices:
                    raise MonthlyGoalError('Metas de meses anteriores permanecem no histórico.')
                if action == 'update' and expected != target:
                    raise MonthlyGoalError('O valor da meta mudou. Atualize e confira antes de confirmar.')
            if action == 'close' and day < end:
                raise MonthlyGoalError('Você poderá encerrar esta meta a partir do último dia do mês.')
            if action == 'close':
                ledger = [self._effective_entry(db, r) for r in db.execute('SELECT * FROM ledger')]
                totals = goal_totals(ledger, end, self.config['goal_start'], self.config['goal_deadline'], self.config['goal_cents'], target)
                closing = {'month': month, 'target_cents': target,
                           'received_cents': totals['monthly_received_cents'],
                           'pending_cents': totals['monthly_pending_cents'],
                           'outcome': 'reached' if totals['monthly_received_cents'] >= target else 'not_reached',
                           'closed_at': datetime.now(TZ).isoformat(), 'goal_deadline': current_goal(goals, end)['deadline']}
                if expected != {k: closing[k] for k in ('target_cents', 'received_cents', 'pending_cents')}:
                    raise MonthlyGoalError('Os valores mudaram. Atualize e confira o resumo antes de encerrar.')
            else:
                closing = None
            # A writer lock prevents intervening writes while a second connection
            # takes a consistent SQLite backup. Never copy a live SQLite file.
            backups = self.folder / 'backups'
            backup_path = backups / ('antes-meta-' + uuid.uuid4().hex + '.sqlite3')
            try:
                backups.mkdir(mode=0o700, exist_ok=True)
                with sqlite3.connect(self.db_path) as source, sqlite3.connect(backup_path) as dest:
                    source.backup(dest)
                    if dest.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                        raise MonthlyGoalError('O backup precisa de revisão. Nenhuma meta foi alterada.')
                backup_path.chmod(0o600)
            except (sqlite3.Error, OSError):
                raise MonthlyGoalError('Não foi possível fazer o backup. Nenhuma meta foi alterada.') from None
            register_backup(db, backup_path)
            if action == 'close':
                db.execute('INSERT INTO meta VALUES(?,?)', ('monthly_closed:' + month, json.dumps(closing)))
            else:
                db.execute('INSERT INTO meta VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value', ('monthly_goal:' + month, str(value)))
            db.execute('INSERT INTO meta VALUES(?,?)', (key, json.dumps(signature)))
            # Por último: só remove backups antigos depois que tudo desta operação já foi gravado.
            prune_backups(db, backups, backup_path)
        return {'repeated': False}
