"""Ciclos da meta geral: encerramento e criação pelo proprietário, sem alterar lançamentos.

A meta inicial vem de ``config.json`` (identificador ``base``). As seguintes ficam em
``meta`` sob ``general_goal:<id>``; o retrato de um encerramento, sob ``general_closed:<id>``.
Os períodos nunca se sobrepõem, então cada recebimento conta em uma única meta geral.
"""
import calendar
import hashlib
import json
import os
import re
import sqlite3
import uuid
from contextlib import closing
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from calculations import goal_totals

MAX_MONTHS = 60
KEEP_RECENT_BACKUPS = 20
# Só os arquivos que a própria aplicação cria: 'antes-meta-<32 hex>' e 'antes-meta-geral-<32 hex>'.
AUTOMATIC_BACKUP = re.compile(r'antes-meta-(geral-)?[0-9a-f]{32}\.sqlite3')
# Cada backup criado pela aplicação fica anotado em ``meta`` sob 'auto_backup:<nome do arquivo>'.
BACKUP_RECORD = 'auto_backup:'
BACKUP_TZ = ZoneInfo('America/Sao_Paulo')
# Nomes que a limpeza já removeu, um por linha, na própria pasta de backups. Fica fora do banco de
# propósito: restaurar um banco antigo traz de volta as anotações daquele momento, mas não este arquivo.
BACKUP_REMOVED_LOG = 'backups-removidos.txt'


class GeneralGoalError(ValueError):
    """Validação que pode ser apresentada na interface."""


def backup_identity(path):
    """Tamanho e sha256 do arquivo: o que distingue o backup gravado pela aplicação de outro com o mesmo nome."""
    digest, size = hashlib.sha256(), 0
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b''):
            digest.update(chunk)
            size += len(chunk)
    return {'size': size, 'sha256': digest.hexdigest()}


def backup_record(value):
    """Anotação válida (data, ordem de criação e identidade do arquivo) ou ``None``."""
    try:
        record = json.loads(value)
        created = datetime.fromisoformat(record['created'])
        if isinstance(record['order'], bool) or not isinstance(record['order'], int) or not isinstance(record['size'], int) or not isinstance(record['sha256'], str):
            return None
    except (TypeError, ValueError, KeyError):
        return None
    created = created.replace(tzinfo=BACKUP_TZ) if created.tzinfo is None else created.astimezone(BACKUP_TZ)
    return {'created': created, 'order': record['order'], 'size': record['size'], 'sha256': record['sha256']}


def register_backup(db, path):
    """Anota que este backup foi criado pela aplicação, na transação da operação que o criou.

    O nome do arquivo não prova a origem: uma cópia manual pode ter o nome de um backup automático.
    Por isso a limpeza só remove o que está anotado aqui e ainda confere com o tamanho e o sha256
    gravados agora. Se a operação for desfeita, a anotação some junto e o arquivo fica protegido
    como qualquer cópia manual. A ordem de criação é um contador, não a data: o relógio do
    servidor pode estar errado, e a data serve só para dizer a que mês o backup pertence.
    """
    try:
        identity = backup_identity(path)
    except OSError:
        return  # Sem identidade não há anotação: o arquivo fica, como qualquer outro não anotado.
    orders = [record['order'] for record in (backup_record(row[0]) for row in db.execute('SELECT value FROM meta WHERE key GLOB ?', (BACKUP_RECORD + '*',)).fetchall()) if record]
    value = {'created': datetime.now(BACKUP_TZ).isoformat(), 'order': max(orders, default=0) + 1, **identity}
    db.execute('INSERT INTO meta VALUES(?,?)', (BACKUP_RECORD + path.name, json.dumps(value)))


def prune_backups(db, folder, keep):
    """Limita os backups automáticos de metas: ficam os criados por último e o último de cada mês.

    Só considera arquivos anotados por ``register_backup`` que ainda existem em ``folder``; os
    demais (cópias manuais, backups automáticos anteriores à anotação, backup de operação
    desfeita) nunca são removidos. "Criados por último" segue o contador da anotação; o mês vem
    da data anotada, no fuso da aplicação, e não da data de modificação do arquivo.

    Antes de apagar, o arquivo precisa ser o mesmo que a aplicação gravou: nome que a limpeza já
    removeu uma vez (cópia recolocada, com a anotação de volta por uma restauração do banco) ou
    conteúdo diferente do anotado ficam na pasta, e só a anotação é descartada. Quem remove o
    arquivo remove a anotação; anotação de arquivo que não existe mais é descartada. ``keep`` (o
    backup da operação em curso) nunca é removido. Uma falha aqui não impede a operação.
    """
    try:
        known = []
        for key, value in db.execute('SELECT key,value FROM meta WHERE key GLOB ?', (BACKUP_RECORD + '*',)).fetchall():
            name = key[len(BACKUP_RECORD):]
            if not AUTOMATIC_BACKUP.fullmatch(name):
                continue  # Anotação que a aplicação não gravaria: não indica o que apagar.
            path = folder / name
            if path.is_symlink() or not path.is_file():
                db.execute('DELETE FROM meta WHERE key=?', (key,))
                continue
            record = backup_record(value)
            if record is None:
                continue  # Sem data, ordem e identidade confiáveis não há o que decidir: o arquivo fica.
            known.append((record, name, key, path))
        known.sort(key=lambda item: (item[0]['order'], item[0]['created'], item[1]), reverse=True)
        months, removed = set(), None
        for index, (record, name, key, path) in enumerate(known):
            month = record['created'].strftime('%Y-%m')
            newest_of_month = month not in months
            months.add(month)
            if index < KEEP_RECENT_BACKUPS or newest_of_month or path == keep:
                continue
            log = folder / BACKUP_REMOVED_LOG
            if removed is None:
                removed = set(log.read_text(encoding='utf-8').split()) if log.is_file() else set()
            try:
                same_file = name not in removed and backup_identity(path) == {'size': record['size'], 'sha256': record['sha256']}
            except OSError:
                continue  # Não deu para conferir agora: arquivo e anotação ficam para a próxima tentativa.
            if same_file:
                try:
                    with log.open('a', encoding='utf-8') as handle:  # aberto antes: sem registro do nome, nada é apagado
                        path.unlink()
                        handle.write(name + '\n')
                except FileNotFoundError:
                    pass
                except OSError:
                    continue  # O arquivo ficou: a anotação fica para a próxima tentativa.
            db.execute('DELETE FROM meta WHERE key=?', (key,))
    except Exception:
        # A limpeza é acessória: um erro dela (disco, banco, dado inesperado) não desfaz a operação.
        # Só não dá para seguir se o próprio banco tiver abandonado a transação: aí a operação
        # não seria gravada e confirmar sucesso seria falso.
        if not db.in_transaction:
            raise


def write_backup(db_path, backups, prefix, error):
    """Backup consistente do banco antes de uma alteração de meta; devolve o caminho do arquivo pronto.

    Quem chama mantém o bloqueio de escrita, e a cópia é feita por uma segunda conexão: nunca se copia o
    arquivo em uso. A cópia é gravada com um nome temporário, que a limpeza e quem procura backups não
    confundem com um backup automático, e só ganha o nome definitivo depois de passar no
    ``integrity_check``. Se algo falhar no meio (disco cheio, erro do banco), o arquivo parcial é apagado
    e ``error`` é levantado: quem chama não aplica a alteração que dependia do backup.
    """
    name = prefix + uuid.uuid4().hex + '.sqlite3'
    final, partial = backups / name, backups / ('.' + name + '.parcial')
    try:
        backups.mkdir(mode=0o700, exist_ok=True)
        # Cópia parcial de um processo morto no meio de um backup (reinício do servidor): quem chama tem o bloqueio de
        # escrita, então nenhum outro backup de meta está em curso e o que sobrou com este nome temporário pode sair.
        for leftover in backups.glob('.antes-meta-*.sqlite3.parcial*'):
            try:
                leftover.unlink()
            except OSError:
                pass
        os.close(os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))  # nasce restrito ao dono
        with closing(sqlite3.connect(db_path)) as source, closing(sqlite3.connect(partial)) as dest:
            source.backup(dest)
            checked = dest.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        if not checked:
            raise error('O backup precisa de revisão. Nenhuma meta foi alterada.')
        partial.chmod(0o600)
        os.replace(partial, final)
    except BaseException as failure:
        for leftover in (partial, *(partial.with_name(partial.name + suffix) for suffix in ('-journal', '-wal', '-shm'))):
            try:
                leftover.unlink()  # a cópia parcial e os arquivos auxiliares do SQLite dela
            except OSError:
                pass
        if isinstance(failure, (sqlite3.Error, OSError)):
            raise error('Não foi possível fazer o backup. Nenhuma meta foi alterada.') from None
        raise
    return final


def goal_list(db, config):
    """Metas gerais em ordem de início, com o retrato de encerramento quando houver."""
    settings = {r['key']: r['value'] for r in db.execute("SELECT key,value FROM meta WHERE key IN ('goal_start','goal_start_estimated')")}
    estimated = settings.get('goal_start_estimated', str(bool(config.get('goal_start_estimated', False))).lower()) == 'true'
    goals = [{'id': 'base', 'goal_cents': config['goal_cents'], 'goal_start': settings.get('goal_start', config['goal_start']),
              'goal_start_estimated': estimated, 'deadline': config['goal_deadline']}]
    for row in db.execute("SELECT key,value FROM meta WHERE key LIKE 'general_goal:%'"):
        goals.append({'goal_start_estimated': False, **json.loads(row['value']), 'id': row['key'].split(':', 1)[1]})
    closed = {r['key'].split(':', 1)[1]: json.loads(r['value']) for r in db.execute("SELECT key,value FROM meta WHERE key LIKE 'general_closed:%'")}
    goals.sort(key=lambda goal: goal['goal_start'])
    for goal in goals:
        goal['closed'] = closed.get(goal['id'])
    return goals


def current_goal(goals, day):
    """A meta mais recente já iniciada; antes de qualquer início, a primeira."""
    started = [goal for goal in goals if goal['goal_start'] <= day]
    return started[-1] if started else goals[0]


def months_range(goals):
    return goals[0]['goal_start'][:7], max(goal['deadline'] for goal in goals)[:7]


def add_months(start, months):
    """Último dia de um período de ``months`` meses iniciado em ``start``."""
    first = date.fromisoformat(start)
    index = first.year * 12 + first.month - 1 + months
    year, month = divmod(index, 12)
    day = min(first.day, calendar.monthrange(year, month + 1)[1])
    return (date(year, month + 1, day) - timedelta(days=1)).isoformat()


def general_state(db, config, ledger, day):
    goals = goal_list(db, config)
    active = current_goal(goals, day)
    cycles = []
    for goal in goals:
        totals = goal_totals(ledger, day, goal['goal_start'], goal['deadline'], goal['goal_cents'], None)
        cycles.append({**goal, 'received_cents': totals['received_cents'], 'pending_cents': totals['pending_cents'],
                       'current': goal is active, 'upcoming': goal['goal_start'] > day,
                       'can_close': day >= goal['deadline'] and not goal['closed'],
                       'can_update': goal is goals[-1] and goal['id'] != 'base' and not goal['closed']})
    latest = goals[-1]
    # A próxima meta pode ser planejada com antecedência; só uma por vez.
    return {'general_goals': cycles, 'general_can_create': bool(latest['closed']) or latest['goal_start'] <= day,
            'general_next_start': (date.fromisoformat(latest['deadline']) + timedelta(days=1)).isoformat()}


class GeneralGoals:
    def _general_period(self, previous, amount, start, deadline, months):
        from domain import iso_day, money, today
        try:
            value = money(amount)
            first = iso_day(start)
            if months is not None:
                if isinstance(months, bool) or not isinstance(months, int) or not 1 <= months <= MAX_MONTHS:
                    raise GeneralGoalError(f'Escolha uma duração entre 1 e {MAX_MONTHS} meses.')
                last = add_months(first, months)
            else:
                last = iso_day(deadline)
        except GeneralGoalError:
            raise
        except ValueError as error:
            raise GeneralGoalError(str(error)) from None
        if previous:
            # Períodos contíguos: sem sobreposição (nada conta duas vezes) e sem lacuna (nada fica fora).
            expected = (date.fromisoformat(previous['deadline']) + timedelta(days=1)).isoformat()
            if first != expected:
                raise GeneralGoalError('A nova meta precisa começar em %s/%s/%s, o dia seguinte ao prazo da anterior, para nenhum recebimento ficar fora das metas nem contar duas vezes.' % (expected[8:], expected[5:7], expected[:4]))
        if first > (date.fromisoformat(today()) + timedelta(days=366)).isoformat():
            raise GeneralGoalError('O início precisa estar dentro dos próximos 12 meses.')
        if last <= first:
            raise GeneralGoalError('O prazo precisa ser posterior ao início.')
        if last > add_months(first, MAX_MONTHS):
            raise GeneralGoalError(f'A meta pode durar no máximo {MAX_MONTHS} meses.')
        return value, first, last

    def manage_general_goal(self, action, ident=None, amount=None, start=None, deadline=None, months=None, request_key=None, expected=None, monthly=None):
        from domain import TZ, today, money
        if action not in ('create', 'update', 'close'):
            raise GeneralGoalError('Ação da meta não reconhecida.')
        if not isinstance(request_key, str) or not re.fullmatch(r'[a-zA-Z0-9-]{1,100}', request_key):
            raise GeneralGoalError('Atualize a página antes de confirmar a meta.')
        day = today()
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            key = 'general_request:' + request_key
            try:
                fingerprint = json.dumps({'action': action, 'id': ident, 'amount': amount, 'start': start, 'deadline': deadline,
                                          'months': months, 'expected': expected, 'monthly': monthly}, sort_keys=True, ensure_ascii=False)
            except (TypeError, ValueError):
                raise GeneralGoalError('Confira os dados informados.') from None
            prior = db.execute('SELECT value FROM meta WHERE key=?', (key,)).fetchone()
            if prior:
                if json.loads(prior['value']).get('fingerprint') != fingerprint:
                    raise GeneralGoalError('Esta confirmação já foi utilizada com outros dados. Atualize a página e confira a meta.')
                return {'repeated': True}
            goals = goal_list(db, self.config)
            latest = goals[-1]
            closing = record = None
            planned = {}
            if monthly and action != 'create':
                raise GeneralGoalError('As metas mensais são planejadas ao criar a meta geral.')
            if action == 'create':
                if not latest['closed'] and latest['goal_start'] > day:
                    raise GeneralGoalError('Já existe uma próxima meta planejada. Ajuste-a ou aguarde o início dela para planejar outra.')
                value, first, last = self._general_period(latest, amount, start, deadline, months)
                if monthly is not None:
                    # Alvos mensais de freelance do novo período, opcionais. Alvo não é renda.
                    if not isinstance(monthly, dict) or len(monthly) > MAX_MONTHS:
                        raise GeneralGoalError('Confira as metas mensais informadas.')
                    for month, target in monthly.items():
                        if not isinstance(month, str) or not re.fullmatch(r'[0-9]{4}-(0[1-9]|1[0-2])', month) or not first[:7] <= month <= last[:7]:
                            raise GeneralGoalError('As metas mensais precisam estar dentro do período da nova meta.')
                        if month in self.config['monthly_goals'] or db.execute('SELECT 1 FROM meta WHERE key=?', ('monthly_goal:' + month,)).fetchone():
                            raise GeneralGoalError('Um dos meses já tem meta mensal. Ela foi preservada; atualize a página.')
                        try:
                            planned[month] = money(target)
                        except ValueError as error:
                            raise GeneralGoalError('Meta mensal: ' + str(error)) from None
                ident = uuid.uuid4().hex
                record = {'goal_cents': value, 'goal_start': first, 'deadline': last, 'created_at': datetime.now(TZ).isoformat()}
                signature = {'action': action, 'goal_cents': value, 'goal_start': first, 'deadline': last}
            elif action == 'update':
                if ident != latest['id'] or ident == 'base':
                    raise GeneralGoalError('Somente a meta mais recente pode ser ajustada. As anteriores permanecem no histórico.')
                if latest['closed']:
                    raise GeneralGoalError('Esta meta já foi encerrada. Ela permanece no histórico.')
                if expected != {k: latest[k] for k in ('goal_cents', 'goal_start', 'deadline')}:
                    raise GeneralGoalError('A meta mudou. Atualize e confira antes de confirmar.')
                value, first, last = self._general_period(goals[-2], amount, start, deadline, months)
                # Encurtar o prazo não pode deixar uma meta mensal já planejada fora de todo período.
                with_goal = {r['key'].split(':', 1)[1] for r in db.execute("SELECT key FROM meta WHERE key LIKE 'monthly_goal:%'")} | set(self.config['monthly_goals'])
                outside = sorted(m for m in with_goal if last[:7] < m <= latest['deadline'][:7])
                if outside:
                    raise GeneralGoalError('Há meta mensal planejada para %s/%s, depois do novo prazo. Mantenha o prazo até esse mês.' % (outside[-1][5:], outside[-1][:4]))
                stored = json.loads(db.execute('SELECT value FROM meta WHERE key=?', ('general_goal:' + ident,)).fetchone()['value'])
                record = {**stored, 'goal_cents': value, 'goal_start': first, 'deadline': last}
                signature = {'action': action, 'id': ident, 'goal_cents': value, 'goal_start': first, 'deadline': last}
            else:
                target = next((goal for goal in goals if goal['id'] == ident), None)
                if not target:
                    raise GeneralGoalError('Meta não encontrada. Atualize a página.')
                if target['closed']:
                    raise GeneralGoalError('Esta meta já foi encerrada. Ela permanece no histórico.')
                if day < target['deadline']:
                    raise GeneralGoalError('Você poderá encerrar esta meta a partir do último dia do prazo.')
                ledger = [self._effective_entry(db, r) for r in db.execute('SELECT * FROM ledger')]
                totals = goal_totals(ledger, target['deadline'], target['goal_start'], target['deadline'], target['goal_cents'], None)
                closing = {'goal_cents': target['goal_cents'], 'goal_start': target['goal_start'], 'deadline': target['deadline'],
                           'received_cents': totals['received_cents'], 'pending_cents': totals['pending_cents'],
                           'outcome': 'reached' if totals['received_cents'] >= target['goal_cents'] else 'not_reached',
                           'closed_at': datetime.now(TZ).isoformat()}
                if expected != {k: closing[k] for k in ('goal_cents', 'goal_start', 'deadline', 'received_cents', 'pending_cents')}:
                    raise GeneralGoalError('Os valores mudaram ou o período foi ajustado. Atualize e confira o resumo antes de encerrar.')
                signature = {'action': action, 'id': ident}
            # Mesmo cuidado do ciclo mensal: backup consistente por uma segunda conexão
            # enquanto esta mantém o bloqueio de escrita. Nunca copiar o arquivo em uso.
            backups = self.folder / 'backups'
            backup_path = write_backup(self.db_path, backups, 'antes-meta-geral-', GeneralGoalError)
            register_backup(db, backup_path)
            if closing:
                db.execute('INSERT INTO meta VALUES(?,?)', ('general_closed:' + ident, json.dumps(closing)))
            else:
                db.execute('INSERT INTO meta VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value', ('general_goal:' + ident, json.dumps(record)))
            for month, target in planned.items():
                db.execute('INSERT INTO meta VALUES(?,?)', ('monthly_goal:' + month, str(target)))
            db.execute('INSERT INTO meta VALUES(?,?)', (key, json.dumps({**signature, 'fingerprint': fingerprint})))
            # Por último: só remove backups antigos depois que tudo desta operação já foi gravado.
            prune_backups(db, backups, backup_path)
        return {'repeated': False, 'id': ident}
