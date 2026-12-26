"""Meus trabalhos e ganhos (issue #29): serviço ou projeto e duração dos lançamentos novos, acordo por cliente,
consulta por cliente, por serviço ou projeto, tempo e rendimento, e exportação em planilha.

Duas tabelas novas, laterais, no padrão de ``entry_notes`` e ``entry_terms`` (o esquema financeiro original fica intacto):

- ``entry_details``: serviço ou projeto e duração informados num lançamento NOVO (formulário, chat ou conclusão da agenda).
  Lançamentos antigos não ganham linha: aparecem como "Sem classificação" e, sem outro tempo conhecido, "Tempo não informado".
- ``client_agreements``: prazo habitual de pagamento e observações do acordo de um cliente cadastrado. A forma de pagamento e o
  valor continuam em ``workplaces`` (issue #34). O acordo só SUGERE valor e data ao lançar; mudar o acordo não altera nada
  já lançado.

As duas são ligadas por id (lançamento e cadastro), sem nome fixo de empresa nem dono no código: servem igual quando houver
mais de uma conta (issue #28). A migração cria as duas tabelas uma única vez, com backup conferido antes (mesmo padrão da
issue #34, ``clients.migrate``) e sem ler, recalcular ou alterar nenhuma linha existente.
"""
import calendar
import json
import re
import uuid
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from zoneinfo import ZoneInfo

import clients
import xlsx
from calculations import INCOME_CATEGORIES, hours_minutes

TZ = ZoneInfo('America/Sao_Paulo')
ENTRY_DETAILS = ("CREATE TABLE IF NOT EXISTS entry_details(entry_id TEXT PRIMARY KEY REFERENCES ledger(id),"
                 "service TEXT CHECK(service IS NULL OR length(service) BETWEEN 1 AND 100),"
                 "minutes INTEGER CHECK(minutes IS NULL OR minutes>0),request_key TEXT,created_at TEXT NOT NULL,previous TEXT)")
# Sem REFERENCES para workplaces de propósito: numa volta para a 3.5.0 (só o código), ela desfaz um lançamento que criou um
# cliente apagando o cadastro com as chaves estrangeiras ligadas, e um acordo salvo desse cliente travaria o desfazer
# (FOREIGN KEY constraint failed). O código atual apaga o acordo antes do cadastro; um acordo órfão não aparece em lugar nenhum.
CLIENT_AGREEMENTS = ("CREATE TABLE IF NOT EXISTS client_agreements(workplace_id TEXT PRIMARY KEY,"
                     "payment_days INTEGER CHECK(payment_days IS NULL OR payment_days BETWEEN 0 AND 365),"
                     "notes TEXT NOT NULL DEFAULT '' CHECK(length(notes)<=1000),updated_at TEXT NOT NULL)")
BACKUP_PREFIX = 'antes-trabalhos-'
SCHEMA_KEY = 'schema_trabalhos'
SERVICE_LIMIT = 100
NOTES_LIMIT = 1000
NO_SERVICE = '__sem_classificacao__'
UNCLASSIFIED = 'Sem classificação'
PERIODS = ('month', 'previous', 'range', 'all')
STATUSES = ('all', 'received', 'pending', 'scheduled', 'cancelled')
BASES = ('payment', 'work')
MONTHS = ('janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho', 'julho', 'agosto', 'setembro', 'outubro', 'novembro', 'dezembro')
STATUS_LABELS = {'received': 'Recebido', 'pending': 'A receber', 'scheduled': 'Agendado', 'cancelled': 'Cancelado'}
CATEGORY_LABELS = {'salary': 'Salário', 'project': 'Projeto', 'freelance': 'Freelance'}


class WorkMigrationError(clients.ClientMigrationError):
    """A base não foi alterada: o painel não sobe até o backup ser possível."""


def needs_migration(db):
    if not (clients.table_exists(db, 'entry_details') and clients.table_exists(db, 'client_agreements')):
        return True
    # Base criada por um commit anterior desta versão, antes da coluna ``previous`` (usada pelo desfazer).
    return 'previous' not in [row[1] for row in db.execute('PRAGMA table_info(entry_details)')]


def migrate(store, existed):
    """Tabelas ``entry_details`` e ``client_agreements``, uma única vez, com backup antes.

    Idempotente e segura com vários processos subindo juntos: a conferência é refeita dentro do BEGIN IMMEDIATE, então só
    um processo faz o backup e a mudança. Base nova, criada agora sem dados, não precisa de backup. Se o backup falhar, a
    transação é desfeita, a base fica como estava e ``WorkMigrationError`` impede a subida. Devolve o caminho do backup ou None.
    """
    with store.connection() as db:
        if not needs_migration(db):
            return None
        db.execute('BEGIN IMMEDIATE')
        if not needs_migration(db):
            return None
        backup = clients.backup_database(store.db_path, store.folder, prefix=BACKUP_PREFIX,
                                         subject='a área de trabalhos e ganhos', error=WorkMigrationError) if existed else None
        db.execute(ENTRY_DETAILS)
        db.execute(CLIENT_AGREEMENTS)
        if 'previous' not in [row[1] for row in db.execute('PRAGMA table_info(entry_details)')]:
            db.execute('ALTER TABLE entry_details ADD COLUMN previous TEXT')
        db.execute('INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value', (SCHEMA_KEY, '1'))
        return backup


def clean_service(value):
    """Serviço ou projeto digitado: espaços extras saem; vazio é "sem classificação" (None)."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError('Escreva o serviço ou projeto como texto.')
    text = ' '.join(value.split())
    if len(text) > SERVICE_LIMIT:
        raise ValueError('Use até 100 caracteres no serviço ou projeto.')
    return text or None


def clean_duration(value):
    """Duração digitada (3:30, 3h30, 3,5): minutos de 1 a 24 horas, ou None quando não foi informada."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    try:
        return hours_minutes(value)
    except ValueError as error:
        raise ValueError(str(error).replace('as horas', 'a duração')) from None


def record_details(db, entry_id, service=None, minutes=None, key=None):
    """Serviço e duração de um lançamento novo. Sem nenhum dos dois, nada é gravado.

    Numa linha que já existe, só o que veio preenchido muda (a conclusão da agenda acrescenta a duração a um lançamento
    agendado que já tinha o serviço). ``key`` é a ação que gravou por último: o desfazer dessa ação remove a linha ou, se
    ela já existia, volta aos valores de antes (guardados em ``previous``).
    """
    if service is None and minutes is None:
        return
    old = db.execute('SELECT service,minutes,request_key,previous FROM entry_details WHERE entry_id=?', (entry_id,)).fetchone()
    if old is None:
        db.execute('INSERT INTO entry_details(entry_id,service,minutes,request_key,created_at) VALUES(?,?,?,?,?)',
                   (entry_id, service, minutes, key, datetime.now(TZ).isoformat()))
        return
    previous = json.dumps({'service': old[0], 'minutes': old[1], 'request_key': old[2], 'previous': old[3]})
    db.execute('UPDATE entry_details SET service=COALESCE(?,service),minutes=COALESCE(?,minutes),request_key=?,previous=? WHERE entry_id=?',
               (service, minutes, key, previous, entry_id))


def forget_details(db, key):
    """O desfazer de uma ação tira o serviço e a duração que ela gravou, ou volta aos de antes se a linha já existia."""
    if not key or not clients.table_exists(db, 'entry_details'):
        return
    for entry_id, previous in db.execute('SELECT entry_id,previous FROM entry_details WHERE request_key=?', (key,)).fetchall():
        if previous:
            old = json.loads(previous)
            db.execute('UPDATE entry_details SET service=?,minutes=?,request_key=?,previous=? WHERE entry_id=?',
                       (old['service'], old['minutes'], old['request_key'], old['previous'], entry_id))
        else:
            db.execute('DELETE FROM entry_details WHERE entry_id=?', (entry_id,))


def read_extras(db):
    """Serviço, duração e cliente de cada lançamento, e o acordo de cada cliente. Tolerante à base ainda não migrada."""
    details = {r['entry_id']: dict(r) for r in db.execute('SELECT * FROM entry_details')} if clients.table_exists(db, 'entry_details') else {}
    terms = {r['entry_id']: dict(r) for r in db.execute('SELECT entry_id,workplace_id,minutes FROM entry_terms')} if clients.table_exists(db, 'entry_terms') else {}
    agreements = {r['workplace_id']: dict(r) for r in db.execute('SELECT * FROM client_agreements')} if clients.table_exists(db, 'client_agreements') else {}
    return details, terms, agreements


def enrich_entry(row, details, terms):
    """Serviço, duração e cliente cadastrado de um lançamento do retrato, só da própria linha. O tempo e o serviço que valem são os
    do TRABALHO, que enrich_jobs grava em seguida (turno; senão a medida de horas mais recente; senão a duração informada).
    """
    detail, term = details.get(row['id']) or {}, terms.get(row['id']) or {}
    shift = row.get('shift_detail') or {}
    minutes, source = None, None
    if detail.get('minutes'):
        minutes, source = detail['minutes'], 'informed'
    elif term.get('minutes'):
        minutes, source = term['minutes'], 'hours'
    elif shift.get('ended_at') and (shift.get('minutes') or 0) > 0:
        minutes, source = shift['minutes'], 'shift'
    row['service'] = detail.get('service') or None
    row['duration_minutes'] = minutes
    row['duration_source'] = source
    row['client_id'] = term.get('workplace_id')


def record_hours(db, entry_id, minutes, key, worth=None, base=None):
    """Medida de horas de um trabalho que já existia ("Sim" com horas, no formulário, no chat ou no "Registrar ganhos" por hora), mesmo
    sem diferença a lançar (decisão 13: a medida mais recente é o tempo do trabalho). Chave própria ``hours_measure:<ação>``, que não
    entra na conta do trabalho; o Desfazer da ação a tira (Operations._unmark_partial). Com ``worth`` (as horas com "Sim" num trabalho que já
    existia), ela é também a medida de VALOR do trabalho (decisão 13: max(horas, base)), com ``base``, o que o lançado do trabalho
    valia nesse momento (sem a diferença das horas); ver Operations._hours_target."""
    if not minutes:
        return
    seq = db.execute('SELECT COALESCE(MAX(rowid),0) FROM action_events').fetchone()[0]
    # Duas medidas sem evento no meio têm a mesma posição: a ordem de gravação (n) desempata.
    n = db.execute("SELECT COUNT(*) FROM meta WHERE key LIKE 'hours_measure:%'").fetchone()[0] + 1
    db.execute('INSERT OR REPLACE INTO meta(key,value) VALUES(?,?)', ('hours_measure:' + key, json.dumps({'entry': entry_id, 'minutes': minutes, 'seq': seq, 'n': n,
                                                                                      **({'worth': worth, 'base': base} if worth is not None else {})})))


def hours_marks(db):
    """Medidas de horas registradas com "Sim" num trabalho que já existia (marca ``partial_value:`` sem parcial, decisão 13):
    {lançamento: (posição, minutos)}."""
    found = {}
    for r in db.execute("SELECT key,value FROM meta WHERE key LIKE 'partial_value:%'"):
        try:
            info = json.loads(r['value'])
        except (TypeError, ValueError):
            continue
        if isinstance(info, dict) and info.get('partial') is False and info.get('minutes'):
            found.setdefault(r['key'][len('partial_value:'):], []).append((info.get('seq') or 0, 0, info['minutes']))
    for r in db.execute("SELECT value FROM meta WHERE key LIKE 'hours_measure:%'"):
        try:
            info = json.loads(r['value'])
        except (TypeError, ValueError):
            continue
        if isinstance(info, dict) and info.get('entry') and info.get('minutes'):
            found.setdefault(info['entry'], []).append((info.get('seq') or 0, info.get('n') or 0, info['minutes']))
    # As horas de um lançamento lançado por horas (entry_terms) valem a partir da criação dele (a posição do evento que o criou).
    created = {r[0]: r[1] for r in db.execute("SELECT entity_id,MIN(rowid) FROM action_events WHERE entity='ledger' AND before_json IS NULL GROUP BY entity_id")}
    return found, created


def enrich_jobs(ledger, details, terms, measures):
    """Tempo e serviço do TRABALHO (o ``job`` do retrato: a base, os restantes, a diferença do turno ou das horas), uma vez só.

    Tempo, nesta ordem (decisão do responsável técnico, 26/12): o do turno ligado ao trabalho; a medida de horas mais recente
    (decisão 13: a registrada com "Sim", senão as horas do lançamento); a duração informada. Turno com tempo zero ou inconsistente
    não conta. Cada linha do trabalho mostra o tempo e o serviço dele: o restante de um parcial herda os dois.
    """
    jobs = {}
    for row in ledger:
        jobs.setdefault(row.get('job') or row['id'], []).append(row)
    for rows in jobs.values():
        minutes, source = None, None
        shift = next((r['shift_detail'] for r in rows if (r.get('shift_detail') or {}).get('ended_at') and (r['shift_detail'].get('minutes') or 0) > 0), None)
        hours, created = measures
        # Medidas de horas do trabalho, cada uma com a posição: as marcas ("Sim" com horas) e as horas dos lançamentos lançados por horas.
        # Na mesma posição, a marca (gravada depois do evento) vale mais que as horas do lançamento.
        measured = [(seq, 1, n, minutes) for r in rows for seq, n, minutes in hours.get(r['id'], [])]
        measured += [(created.get(r['id'], 0), 0, 0, terms[r['id']]['minutes']) for r in rows if (terms.get(r['id']) or {}).get('minutes')]
        told = sorted(((details[r['id']].get('created_at') or '', details[r['id']]['minutes']) for r in rows if (details.get(r['id']) or {}).get('minutes')), reverse=True)
        if shift:
            minutes, source = shift['minutes'], 'shift'
        elif measured:
            minutes, source = max(measured)[3], 'hours'
        elif told:
            minutes, source = told[0][1], 'informed'
        services = sorted(((details[r['id']].get('created_at') or '', details[r['id']]['service']) for r in rows if (details.get(r['id']) or {}).get('service')), reverse=True)
        service = services[0][1] if services else None
        for row in rows:
            row['duration_minutes'], row['duration_source'], row['service'] = minutes, source, service


def agreement_fields(place, agreements):
    found = agreements.get(place['id']) or {}
    return {'payment_days': found.get('payment_days'), 'agreement_notes': found.get('notes') or ''}


def _day(value, message='Informe uma data válida.'):
    try:
        return date.fromisoformat(str(value)).isoformat()
    except (TypeError, ValueError):
        raise ValueError(message) from None


def undated_month(row, basis, was_received):
    """Mês conhecido de um lançamento sem a data do critério (AAAA-MM), ou None.

    Regra do dono: um valor sem dia exato entra no período pelo mês dele. Pela data de recebimento, só o recebido importado
    tem mês (o do recebimento). Pela data do trabalho, sem o dia trabalhado, vale o mês do recebimento ou, se ainda não
    entrou, o da previsão. Sem nenhum mês, o lançamento não entra em período nenhum (só em "Todo o histórico").
    """
    if basis == 'work':
        known = row.get('received_on') if was_received else row.get('due_on')
    else:
        known = row.get('received_on') if was_received else None
    known = str(known or '')
    return known[:7] if re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])', known[:7]) else None


def month_overlaps(month, start, end):
    first, last = month_bounds(int(month[:4]), int(month[5:7]))
    return not (end < first or start > last)


def month_bounds(year, month):
    return f'{year:04}-{month:02}-01', f'{year:04}-{month:02}-{calendar.monthrange(year, month)[1]:02}'


def short_date(iso):
    return f'{iso[8:10]}/{iso[5:7]}/{iso[:4]}' if iso else ''


def date_cell(iso):
    """Data da planilha: data do Excel quando é um dia válido; texto como veio quando não é (importação antiga fora do padrão)."""
    if not iso:
        return ''
    try:
        return xlsx.Date(iso)
    except ValueError:
        return str(iso)


def month_text(iso):
    """Recebido importado só com o mês: o dia não é mostrado como se fosse conhecido."""
    return f'{iso[5:7]}/{iso[:4]} (sem dia)' if iso else ''


def hours_text(minutes):
    return f'{minutes // 60}h{minutes % 60:02}'


def brl(cents):
    return 'R$ ' + f'{cents / 100:,.2f}'.replace(',', '_').replace('.', ',').replace('_', '.')


def resolve_period(filters, today):
    """(período, início, fim, rótulo). Mês atual e mês anterior seguem a data do painel; "todo o histórico" não tem limites."""
    period = filters.get('period') or 'month'
    if period not in PERIODS:
        raise ValueError('Escolha um período válido.')
    year, month = int(today[:4]), int(today[5:7])
    if period == 'previous':
        year, month = (year - 1, 12) if month == 1 else (year, month - 1)
    if period in ('month', 'previous'):
        start, end = month_bounds(year, month)
        return period, start, end, f'{MONTHS[month - 1].capitalize()} de {year}'
    if period == 'all':
        return period, None, None, 'Todo o histórico'
    start = _day(filters.get('from'), 'Informe a data inicial do período.')
    end = _day(filters.get('to'), 'Informe a data final do período.')
    if start > end:
        raise ValueError('A data inicial precisa ser anterior ou igual à data final.')
    return period, start, end, f'{short_date(start)} a {short_date(end)}'


def rate(cents, minutes):
    """Reais por hora, em centavos, arredondados meio para cima. Sem horas, não há média."""
    if not minutes or minutes <= 0:
        return None
    return int((Decimal(cents) * 60 / Decimal(minutes)).quantize(Decimal('1'), rounding=ROUND_HALF_UP))


def summarize(rows):
    """Totais de um grupo de lançamentos, contados por TRABALHO (o ``job`` do retrato). Cancelados ficam fora de tudo, menos da
    contagem própria (de lançamentos cancelados).

    O dinheiro de um trabalho é a soma das linhas ativas dele; o tempo conta uma vez por trabalho (enrich_jobs). Média por hora =
    recebido dos trabalhos com tempo conhecido ÷ tempo desses trabalhos (os que já têm algo recebido). A projeção junta o que ainda
    vai entrar (a receber e agendado) dos trabalhos com tempo, separada da média do que já entrou. Tempo e média são só de
    trabalhos (freelance e projeto): o salário entra nos valores, mas não conta como trabalho com ou sem tempo.
    """
    active = [r for r in rows if r['status'] != 'cancelled']
    cancelled = [r for r in rows if r['status'] == 'cancelled']
    total = lambda items: sum(r['amount_cents'] for r in items)
    by = lambda status: [r for r in active if r['status'] == status]
    jobs = {}
    for row in active:
        jobs.setdefault(row.get('job') or row['id'], []).append(row)
    work = [items for items in jobs.values() if any(r['income_category'] != 'salary' for r in items)]
    timed = [items for items in work if items[0]['duration_minutes']]
    timed_received = [items for items in timed if any(r['status'] == 'received' for r in items)]
    minutes = sum(items[0]['duration_minutes'] for items in timed)
    received_minutes = sum(items[0]['duration_minutes'] for items in timed_received)
    received_cents = sum(r['amount_cents'] for items in timed_received for r in items if r['status'] == 'received')
    timed_cents = sum(r['amount_cents'] for items in timed for r in items)
    pending, scheduled = total(by('pending')), total(by('scheduled'))
    return {'count': len(jobs), 'received_cents': total(by('received')), 'pending_cents': pending, 'scheduled_cents': scheduled,
            'to_receive_cents': pending + scheduled, 'total_cents': total(active),
            'cancelled_count': len(cancelled), 'cancelled_cents': total(cancelled),
            'timed_count': len(timed), 'untimed_count': len(work) - len(timed), 'minutes': minutes,
            'received_minutes': received_minutes, 'received_timed_cents': received_cents,
            'hourly_cents': rate(received_cents, received_minutes),
            'projected_timed_cents': timed_cents, 'projected_hourly_cents': rate(timed_cents, minutes)}


def group(rows, key, empty_label=None):
    names = []
    for row in rows:
        if row[key] not in names:
            names.append(row[key])
    result = [{'key': name if name is not None else NO_SERVICE, 'name': name if name is not None else empty_label,
               'unclassified': name is None, **summarize([r for r in rows if r[key] == name])} for name in names]
    result.sort(key=lambda item: (-item['total_cents'], -item['received_cents'], item['unclassified'], str(item['name']).casefold()))
    return result


def build_report(state, filters=None, generated_at=None):
    """Consulta da área "Meus trabalhos e ganhos" sobre o retrato do painel. Só lê.

    A mesma função alimenta a tela e a planilha: os arquivos exportados refletem exatamente os filtros aplicados na tela.
    Filtros: ``period`` (month, previous, range com ``from`` e ``to``, all), ``basis`` (payment: recebimento ou previsão;
    work: dia do trabalho), ``source`` (cliente ou local), ``service`` (nome, ``NO_SERVICE`` para os sem classificação),
    ``status``, ``income_category`` e ``include_undated`` (padrão: sim).

    Valor sem data exata (recebido importado só com o mês): com ``include_undated`` (opção "Incluir valores sem data exata",
    marcada por padrão; decisão do dono de 24/12/2026), entra no total de "Mês atual", "Mês anterior" e "Período" quando o
    mês dele encosta no período, como a aba Registros fazia por padrão; sem, fica fora e é avisado. A planilha segue a mesma escolha.
    """
    filters = filters if isinstance(filters, dict) else {}
    today = state['date']
    period, start, end, period_label = resolve_period(filters, today)
    if filters.get('expected_date') and period in ('month', 'previous') and filters['expected_date'] != today:
        # A exportação manda o dia da consulta da tela: se o mês virou, "mês atual" já não é o mesmo mês que a tela mostra.
        # Dia diferente no mesmo mês não muda o período: a planilha sai igual à tela.
        shown = resolve_period({'period': period}, _day(filters['expected_date'], 'Atualize a consulta antes de exportar.'))
        if shown[1:3] != (start, end):
            raise ValueError('O dia mudou desde a consulta na tela. Atualize a consulta antes de exportar.')
    basis, status = filters.get('basis') or 'payment', filters.get('status') or 'all'
    # O cliente vem da lista, com o nome exatamente como está nos lançamentos (nome antigo pode ter espaço sobrando).
    source, service = filters.get('source') or '', filters.get('service') or ''
    if not isinstance(source, str):
        raise ValueError('Cliente não encontrado. Escolha um da lista.')
    category = filters.get('income_category') or ''
    include_undated = filters.get('include_undated', True)
    if basis not in BASES or status not in STATUSES or not isinstance(service, str) or not isinstance(include_undated, bool):
        raise ValueError('Escolha uma opção válida para o filtro.')
    if category and category not in INCOME_CATEGORIES:
        raise ValueError('Escolha um tipo de renda válido.')
    ledger, places = state['ledger'], state['workplaces']
    sources = sorted({r['source'] for r in ledger} | {p['name'] for p in places}, key=str.casefold)
    services = sorted({r['service'] for r in ledger if r.get('service')}, key=str.casefold)
    # Cliente ou serviço que não existe mais (o único lançamento dele foi desfeito, por exemplo) não é erro: a consulta sai
    # vazia, e a tela volta a "Todos" quando a opção some da lista.
    selected, outside, undated = [], [], []
    for row in ledger:
        if category and row['income_category'] != category or source and row['source'] != source:
            continue
        if service == NO_SERVICE and row.get('service') or service and service != NO_SERVICE and row.get('service') != service:
            continue
        if status != 'all' and row['status'] != status:
            continue
        was_received = row['status'] == 'received' or row['status'] == 'cancelled' and bool(row.get('received_on'))
        when = row.get('work_on') if basis == 'work' else (row['received_on'] if row.get('received_date_exact') else None) if was_received else row.get('due_on')
        item = {key: row.get(key) for key in ('id', 'source', 'label', 'service', 'income_category', 'status', 'amount_cents', 'work_on',
                                               'received_on', 'due_on', 'received_date_exact', 'duration_minutes', 'duration_source', 'created_at', 'client_id', 'job')}
        item['date'] = when
        if period == 'all':
            selected.append(item)
        elif when is None:
            # Sem a data do critério: entra pelo mês conhecido dele (undated_month), se a pessoa mantém a opção marcada e o
            # mês encosta no período; mês de outro período não conta nem é avisado. Sem mês nenhum, fica fora e é avisado.
            month = undated_month(row, basis, was_received)
            if month and not month_overlaps(month, start, end):
                continue
            if month and include_undated:
                selected.append(item)
                undated.append(item)
                continue
            outside.append(item)
        elif start <= when <= end:
            selected.append(item)
    selected.sort(key=lambda r: (r['date'] is not None, r['date'] or '', r['created_at'] or '', r['id']), reverse=True)
    by_client = group(selected, 'source')
    totals_by_name = {item['name']: item for item in by_client}
    clients_list = []
    for place in sorted(places, key=lambda p: (clients.place_category(p), p['name'].casefold())):
        found = totals_by_name.get(place['name'])
        clients_list.append({'id': place['id'], 'name': place['name'], 'category': clients.place_category(place), 'mode': place['mode'],
                             'amount_cents': place['amount_cents'], 'pay_label': clients.pay_label(place),
                             'payment_days': place.get('payment_days'), 'agreement_notes': place.get('agreement_notes') or '',
                             'count': found['count'] if found else 0, 'received_cents': found['received_cents'] if found else 0,
                             'to_receive_cents': found['to_receive_cents'] if found else 0})
    # A opção só muda alguma coisa com período limitado e data de recebimento: fora disso, não aparece na legenda.
    undated_applies = period != 'all'
    labels = {'period': period_label, 'basis': 'Dia do trabalho' if basis == 'work' else 'Recebimento ou previsão',
              'undated': '' if include_undated or not undated_applies else 'Valores sem data exata fora do total',
              'source': source or 'Todos os clientes', 'service': UNCLASSIFIED if service == NO_SERVICE else service or 'Todos os serviços e projetos',
              'status': STATUS_LABELS.get(status, 'Todas as situações'), 'income_category': CATEGORY_LABELS.get(category, 'Todos os tipos de renda')}
    return {'filters': {'period': period, 'from': start, 'to': end, 'basis': basis, 'source': source, 'service': service,
                        'status': status, 'income_category': category, 'include_undated': include_undated},
            'labels': labels, 'date': today, 'generated_at': (generated_at or datetime.now(TZ)).isoformat(timespec='minutes'),
            'options': {'sources': sources, 'services': services},
            'totals': summarize(selected), 'outside': {'count': len([r for r in outside if r['status'] != 'cancelled']),
                                                         'cents': sum(r['amount_cents'] for r in outside if r['status'] != 'cancelled')},
            'undated': {'count': len([r for r in undated if r['status'] != 'cancelled']),
                        'cents': sum(r['amount_cents'] for r in undated if r['status'] != 'cancelled')},
            'by_client': by_client, 'by_service': group(selected, 'service', UNCLASSIFIED), 'rows': selected, 'clients': clients_list}


def caption(report):
    labels = report['labels']
    parts = (labels['period'], labels['source'], labels['service'], labels['status'], labels['income_category'], labels['basis'], labels['undated'])
    return ' · '.join(part for part in parts if part)


def filename(report):
    f = report['filters']
    when = 'todo-o-historico' if f['period'] == 'all' else f['from'][:7] if f['period'] in ('month', 'previous') else f"{f['from']}-a-{f['to']}"
    return f'meus-trabalhos-e-ganhos-{when}.xlsx'


def spreadsheet(report, owner=''):
    """Planilha da consulta: Resumo (filtros, totais e médias), Por cliente, Por serviço ou projeto e Lançamentos."""
    t, labels = report['totals'], report['labels']
    made = datetime.fromisoformat(report['generated_at'])
    hourly = lambda cents: xlsx.Money(cents) if cents is not None else 'Sem base: nenhum recebido com tempo informado'
    projected = lambda cents: xlsx.Money(cents) if cents is not None else 'Sem base: nenhum trabalho com tempo informado'
    summary = [
        [xlsx.Title('Meus trabalhos e ganhos')],
        ['Pessoa', owner] if owner else None,
        ['Gerado em', f'{made:%d/%m/%Y às %H:%M}'],
        [],
        [xlsx.Bold('Filtros desta consulta')],
        ['Período', labels['period']], ['Cliente ou local', labels['source']], ['Serviço ou projeto', labels['service']],
        ['Situação', labels['status']], ['Tipo de renda', labels['income_category']], ['Data usada', labels['basis']],
        ['Valores sem data exata', 'Fora do total' if labels['undated'] else
         'Incluídos pelo mês conhecido' if report['filters']['period'] != 'all' else 'Não se aplica'],
        [],
        [xlsx.Bold('Totais'), xlsx.Bold('Valor'), xlsx.Bold('Quantidade')],
        ['Recebido', xlsx.Money(t['received_cents'])],
        ['A receber', xlsx.Money(t['pending_cents'])],
        ['Agendado', xlsx.Money(t['scheduled_cents'])],
        ['Total (recebido + a receber + agendado)', xlsx.Money(t['total_cents']), t['count']],
        ['Cancelados (fora dos totais)', xlsx.Money(t['cancelled_cents']), t['cancelled_count']],
        [],
        [xlsx.Bold('Tempo e rendimento')],
        ['Horas informadas', xlsx.Hours(t['minutes']), t['timed_count']],
        ['Tempo não informado (fora da média)', None, t['untimed_count']],
        ['Média por hora do recebido', hourly(t['hourly_cents'])],
        ['Projeção por hora com o que falta receber', projected(t['projected_hourly_cents'])],
        [],
        ['Média por hora = recebido dos trabalhos com duração conhecida ÷ horas desses trabalhos. Previsto nunca conta como recebido. '
         'Salário fica fora do tempo e da média por hora.'],
    ]
    if report['undated']['count']:
        summary.append(['Valores sem data exata, incluídos pelo mês conhecido', xlsx.Money(report['undated']['cents']), report['undated']['count']])
    if report['outside']['count']:
        summary.append(['Fora do período por falta de data', xlsx.Money(report['outside']['cents']), report['outside']['count']])
    summary = [row for row in summary if row is not None]
    head = lambda first: [xlsx.Bold(first), xlsx.Bold('Trabalhos'), xlsx.Bold('Recebido'), xlsx.Bold('A receber e agendado'), xlsx.Bold('Total'),
                          xlsx.Bold('Horas informadas'), xlsx.Bold('Média por hora (recebido)'), xlsx.Bold('Sem tempo informado'), xlsx.Bold('Cancelados')]
    line = lambda item: [item['name'], item['count'], xlsx.Money(item['received_cents']), xlsx.Money(item['to_receive_cents']), xlsx.Money(item['total_cents']),
                         xlsx.Hours(item['minutes']), xlsx.Money(item['hourly_cents']) if item['hourly_cents'] is not None else 'Sem base',
                         item['untimed_count'], item['cancelled_count']]
    widths = (34, 12, 16, 20, 16, 16, 22, 18, 12)
    # O tempo é do trabalho (enrich_jobs): aparece uma vez, na primeira linha ativa (fora salário) de cada trabalho, e a soma da coluna
    # bate com as horas do Resumo. A coluna "Trabalho" (T1, T2…) agrupa as linhas do mesmo trabalho.
    entries = [[xlsx.Bold(name) for name in ('Data', 'Cliente ou local', 'Serviço ou projeto', 'Descrição', 'Tipo de renda', 'Situação', 'Valor',
                                              'Duração (horas)', 'Tempo', 'Dia do trabalho', 'Recebido em', 'Previsão', 'Trabalho')]]
    names, timed = {}, set()
    for row in report['rows']:
        job = row.get('job') or row['id']
        names.setdefault(job, f'T{len(names) + 1}')
        first = row['status'] != 'cancelled' and row['income_category'] != 'salary' and job not in timed
        if first:
            timed.add(job)
        known = undated_month(row, report['filters']['basis'], row['status'] == 'received' or row['status'] == 'cancelled' and bool(row['received_on']))
        month = not row['date'] and known and month_text(known + '-01')
        entries.append([date_cell(row['date']) or month or 'Sem data', row['source'], row['service'] or UNCLASSIFIED, row['label'],
                        CATEGORY_LABELS.get(row['income_category'], ''), STATUS_LABELS.get(row['status'], row['status']), xlsx.Money(row['amount_cents']),
                        xlsx.Hours(row['duration_minutes']) if first and row['duration_minutes'] else None,
                        (hours_text(row['duration_minutes']) if row['duration_minutes'] else 'Tempo não informado') if first else '',
                        date_cell(row['work_on']), (date_cell(row['received_on']) if row['received_date_exact'] else month_text(row['received_on'])) if row['status'] == 'received' else '',
                        date_cell(row['due_on']) if row['status'] != 'received' else '', names[job]])
    return xlsx.workbook([
        ('Resumo', summary, (44, 22, 14), 0),
        ('Por cliente', [head('Cliente ou local')] + [line(item) for item in report['by_client']], widths, 1),
        ('Por serviço ou projeto', [head('Serviço ou projeto')] + [line(item) for item in report['by_service']], widths, 1),
        ('Lançamentos', entries, (12, 30, 26, 34, 14, 12, 14, 14, 18, 14, 14, 14, 10), 1),
    ], title='Meus trabalhos e ganhos · ' + caption(report))


def _payment_days(value):
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        raise ValueError('Informe o prazo em dias, de 0 a 365.')
    text = str(value).strip()
    if not text.isdigit() or not 0 <= int(text) <= 365:
        raise ValueError('Informe o prazo em dias, de 0 a 365.')
    return int(text)


class Earnings:
    """Métodos da área nova no Store: consulta, planilha e acordo por cliente."""

    def earnings_report(self, filters=None, day=None):
        return build_report(self.snapshot(day), filters)

    def earnings_spreadsheet(self, filters=None, day=None):
        report = self.earnings_report(filters, day)
        return filename(report), spreadsheet(report, self.config.get('owner') or ''), report

    def edit_agreement(self, a):
        """Prazo habitual de pagamento e observações do acordo de um cliente. Vale só para o que for lançado depois.

        ``expected`` é o acordo que a tela mostrava: se mudou nesse meio tempo, nada é gravado. A mudança fica registrada em
        ``action_events`` (entidade ``agreement``), sem desfazer. Nenhum lançamento é lido ou alterado.
        """
        key, expected = a.get('request_key'), a.get('expected')
        if not isinstance(key, str) or not 1 <= len(key) <= 100:
            raise ValueError('Atualize a página antes de alterar o acordo.')
        if not isinstance(a.get('id'), str) or not isinstance(expected, dict):
            raise ValueError('Cliente não encontrado. Atualize a página.')
        notes = a.get('notes') if a.get('notes') is not None else ''
        if not isinstance(notes, str) or len(notes.strip()) > NOTES_LIMIT:
            raise ValueError('As observações do acordo devem ter até 1.000 caracteres.')
        after = {'payment_days': _payment_days(a.get('payment_days')), 'notes': notes.strip()}
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            done = db.execute('SELECT entity_id,after_json FROM action_events WHERE request_key=?', ('agreement-edit:' + key,)).fetchone()
            if done:
                if done['entity_id'] != a['id'] or json.loads(done['after_json']) != after:
                    raise ValueError('Esta alteração já foi usada com outros dados. Atualize a página e confira o acordo.')
                return {'changed': False, 'repeated': True}
            place = db.execute('SELECT * FROM workplaces WHERE id=?', (a['id'],)).fetchone()
            if not place:
                raise ValueError('Cliente não encontrado. Atualize a página.')
            row = db.execute('SELECT * FROM client_agreements WHERE workplace_id=?', (place['id'],)).fetchone()
            before = {'payment_days': row['payment_days'] if row else None, 'notes': row['notes'] if row else ''}
            if {'payment_days': expected.get('payment_days'), 'notes': expected.get('notes') or ''} != before:
                raise ValueError('O acordo deste cliente mudou em outra ação. Atualize e confira antes de salvar.')
            if after == before:
                return {'changed': False}
            moment = datetime.now(TZ).isoformat()
            db.execute('INSERT INTO client_agreements(workplace_id,payment_days,notes,updated_at) VALUES(?,?,?,?) '
                       'ON CONFLICT(workplace_id) DO UPDATE SET payment_days=excluded.payment_days,notes=excluded.notes,updated_at=excluded.updated_at',
                       (place['id'], after['payment_days'], after['notes'], moment))
            revision = db.execute("SELECT COUNT(*) FROM action_events WHERE entity='agreement' AND entity_id=?", (place['id'],)).fetchone()[0] + 1
            db.execute('INSERT INTO action_events VALUES(?,?,?,?,?,?,?,?,?,0)', (uuid.uuid4().hex, 'agreement-edit:' + key, 'agreement', place['id'],
                                                                                json.dumps(before), json.dumps(after), revision, moment, moment))
        return {'changed': True}
