"""Comemoração da meta do mês batida (#88, bloco B do Rei; versão 3.14.0).

Regra (decisões do dono de 28 e 29/12/2026):
- só comemora quando uma escrita que confirma um RECEBIMENTO do mês faz a meta do mês passar de não batida para batida,
  comparando o recebido do mês antes e depois da escrita no servidor. Previsto nunca conta;
- todos os números vêm do cálculo oficial (``Store.snapshot`` → ``calculations.goal_totals``): ``monthly_received_cents`` e
  ``monthly_target_cents``;
- uma vez por meta e mês: a marca ``rei_celebrated:AAAA-MM:<target_cents>`` é gravada com ``INSERT OR IGNORE`` na tabela
  ``meta`` (que já existe), dentro de ``BEGIN IMMEDIATE``; só quem grava a linha (``rowcount == 1``) comemora. Desfazer não
  apaga a marca. Se a meta do mês for aumentada e a nova for batida, a chave é outra e comemora de novo. Só a meta maior
  que todas as já comemoradas no mês comemora de novo: a meta baixada (ou devolvida a um valor já comemorado) não comemora
  e não grava marca (revisão da 3.14.0);
- nunca comemora só por abrir o painel com um mês já batido (por exemplo, logo depois do deploy): precisa da transição
  numa escrita;
- virada do dia entre a leitura de antes e a escrita: o "antes" é recalculado, pelo mesmo cálculo oficial
  (``calculations.goal_totals``), com os lançamentos lidos antes e o dia de depois;
- repetição idempotente (o mesmo ``request_key`` de ``/api/action`` ou o mesmo ``id`` de ``/api/apply``) de uma escrita que
  comemorou: devolve de novo o que a marca guardou, se a meta continuar batida e a escrita original não tiver sido desfeita.
  Sem isso, uma resposta perdida deixava a meta marcada como comemorada sem que a tela tivesse aparecido. Desfeita a
  escrita, a repetição não comemora, nem se outro recebimento tiver levado o mês de volta à meta (revisão da 3.14.0);
- sem meta do mês, não há comemoração mensal (a meta geral segue o marco que já existe em ``static/emotion.js``).

Rotas que comemoram na 3.14.0: ``/api/apply`` (cartões do chat e de "Esperando você", e os formulários que lançam pelo
mesmo caminho) e ``/api/action`` com recebimento, edição, criação, confirmação ou conclusão. Desfazer, cancelar, notas e
remarcar nunca comemoram. Na Rei 2 (3.15.0), ``watch_route`` (fim do arquivo) leva a mesma regra a ``/api/proposal-edit``,
``/api/workplace-edit`` e ``/api/client-agreement``. Metas (``/api/monthly-goal``, ``/api/general-goal``) não comemoram: mudar
a meta não é receber.
"""
import json
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime

from calculations import counts_in_monthly, goal_totals

PREFIX = 'rei_celebrated:'
# Ações de /api/action que podem confirmar um recebimento. Desfazer e cancelar ficam de fora de propósito: desfazer um
# cancelamento devolveria o recebido e não é uma conquista nova.
ACTIONS = frozenset({'receive', 'edit', 'create', 'confirm', 'complete'})


def key(month, target_cents):
    return f'{PREFIX}{month}:{int(target_cents)}'


def _signature(row):
    return (row.get('status'), row.get('received_on'), row.get('amount_cents'), row.get('revision'), row.get('income_category'))


@dataclass
class Watch:
    """O que se sabia antes da escrita: o dia avaliado, o recebido do mês, a assinatura de cada lançamento e os lançamentos
    (para recalcular o recebido de antes se o dia virar até a escrita; sem eles, outro dia não comemora)."""
    day: str
    month: str
    received_cents: int
    rows: dict
    ledger: list = None


def watch(store, day):
    """Lê o estado oficial antes da escrita."""
    state = store.snapshot(day)
    return Watch(day=state['date'], month=state['month'], received_cents=int(state['monthly_received_cents'] or 0),
                 rows={row['id']: _signature(row) for row in state['ledger']}, ledger=[dict(row) for row in state['ledger']])


def watch_action(store, payload, day):
    """Só as ações que podem confirmar um recebimento são observadas."""
    if not isinstance(payload, dict) or payload.get('action') not in ACTIONS:
        return None
    return watch(store, day)


def _touched_receipt(before, state):
    """A própria escrita criou ou mudou um lançamento recebido no mês avaliado, até o dia do painel, que conta na meta do mês."""
    month, day = state['month'], state['date']
    for row in state['ledger']:
        received_on = row.get('received_on') or ''
        if row.get('status') != 'received' or received_on[:7] != month or received_on > day:
            continue
        if not counts_in_monthly(row.get('income_category'), month):
            continue
        if before.rows.get(row['id']) != _signature(row):
            return True
    return False


def received_before(before, state):
    """Recebido do mês de antes da escrita, no dia de depois. Mesmo dia: o lido antes. O dia virou entre a leitura e a escrita:
    o cálculo oficial sobre os lançamentos lidos antes, no dia novo (o mês pode ser outro). Sem esses lançamentos: None."""
    if state['date'] == before.day:
        return before.received_cents
    if before.ledger is None:
        return None
    day = state['date']
    return int(goal_totals(before.ledger, day, day, day, 0, 0)['monthly_received_cents'])


def crossed(before, state):
    """Meta do mês que passou de não batida para batida com valor recebido, nesta escrita."""
    if before is None:
        return False
    target = state.get('monthly_target_cents')
    if not isinstance(target, int) or target <= 0:
        return False
    previous = received_before(before, state)
    if previous is None:
        return False
    after = int(state['monthly_received_cents'] or 0)
    return previous < target <= after and _touched_receipt(before, state)


def repeated(store, state, request):
    """Repetição de uma escrita que já comemorou: o que a marca guardou para esse pedido, se a meta do mês continua batida."""
    target = state.get('monthly_target_cents')
    if not request or not isinstance(target, int) or target <= 0 or int(state['monthly_received_cents'] or 0) < target:
        return None
    with store.connection() as db:
        row = db.execute('SELECT value FROM meta WHERE key=?', (key(state['month'], target),)).fetchone()
    try:
        saved = json.loads(row['value']) if row else None
    except (TypeError, ValueError):
        return None
    if not isinstance(saved, dict) or saved.get('request') != request:
        return None
    if undone(store, request):
        return None
    return {'kind': 'month', 'month': state['month'], 'target_cents': target, 'received_cents': saved.get('received_cents'),
            'previous_target_cents': saved.get('previous_target_cents'), 'again': bool(saved.get('again'))}


def undone(store, request):
    """A escrita do pedido foi desfeita: o evento dela (``request_key`` de ``/api/action`` ou ``id`` da proposta de
    ``/api/apply``) está marcado como desfeito."""
    kind, _, ident = str(request).partition(':')
    if kind not in ('action', 'apply') or not ident:
        return False
    with store.connection() as db:
        return db.execute('SELECT 1 FROM action_events WHERE request_key=? AND undone=1 LIMIT 1', (ident,)).fetchone() is not None


def celebrated_targets(db, month):
    """Metas do mês já comemoradas (o valor de cada marca ``rei_celebrated:AAAA-MM:<meta>``)."""
    prefix = PREFIX + month + ':'
    found = []
    for row in db.execute('SELECT key FROM meta WHERE substr(key,1,?)=?', (len(prefix), prefix)):
        try:
            found.append(int(row['key'][len(prefix):]))
        except ValueError:
            continue
    return found


def celebrate(store, before, state, moment, request=None):
    """Depois da escrita: grava a marca e devolve o que a tela mostra, ou None. ``state`` é o estado oficial de depois;
    ``request`` identifica o pedido (para devolver a mesma comemoração a uma repetição dele)."""
    if not crossed(before, state):
        return repeated(store, state, request)
    month, target, received = state['month'], state['monthly_target_cents'], int(state['monthly_received_cents'])
    goals = state.get('monthly_goals') or {}
    year, number = int(month[:4]), int(month[5:7])
    previous_month = f'{year - 1}-12' if number == 1 else f'{year}-{number - 1:02}'
    previous = goals.get(previous_month)
    previous = previous if isinstance(previous, int) and previous > 0 else None
    with store.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        # Outra meta do mesmo mês já comemorada: só comemora de novo se esta for maior que todas elas (a meta foi aumentada e a
        # nova também foi batida). Meta baixada, ou de volta a um valor já comemorado, não comemora nem grava marca.
        done = celebrated_targets(db, month)
        if done and target <= max(done):
            return None
        again = bool(done)
        value = json.dumps({'target_cents': target, 'received_cents': received, 'at': moment, 'request': request,
                            'previous_target_cents': previous, 'again': again}, sort_keys=True)
        won = db.execute('INSERT OR IGNORE INTO meta(key,value) VALUES(?,?)', (key(month, target), value)).rowcount == 1
    if not won:
        return None
    return {'kind': 'month', 'month': month, 'target_cents': target, 'received_cents': received,
            'previous_target_cents': previous, 'again': again}


# ---------------------------------------------------------------- Rei 2 (3.15.0): gancho de escrita das rotas
# Contrato em docs/rei2/contratos.md, seção 3. As funções acima (``watch``, ``watch_action``, ``celebrate``) continuam como
# estão: os testes da 3.14.0 dependem delas, e o gancho só as chama (pelo nome do módulo, para os testes poderem trocá-las).
#
# Regra de cada rota (a mesma da 3.14.0, que vale para todas): comemora só quando a escrita leva o recebido do mês de abaixo da
# meta para a meta ou acima E algum lançamento recebido no mês, até o dia do painel, que conta na meta do mês, foi criado ou
# mudou (``_touched_receipt``: passou a recebido, ou mudou valor, data, tipo de renda ou revisão estando recebido). Previsto,
# salário, mês anterior e mês já batido nunca comemoram; uma vez por meta e mês (marca ``rei_celebrated:``).
#
# No código da 3.14.0, ``/api/proposal-edit`` (só edita cartão pendente), ``/api/workplace-edit`` e ``/api/client-agreement``
# ("vale só para o que for lançado depois") não mudam nenhum lançamento: o gancho fica nelas para que, se um dia mudarem o
# recebido, a regra já valha, e nunca comemoram por conta própria. Limitação conhecida (a mesma de /api/action e /api/apply na
# 3.14.0): com duas escritas ao mesmo tempo, em abas diferentes, a marca garante uma comemoração só, mas ela pode sair na
# resposta da outra rota, se essa terminar no meio da escrita de recebimento.
ROUTES = ('/api/action', '/api/apply', '/api/proposal-edit', '/api/workplace-edit', '/api/client-agreement')


def _before_route(store, route, payload, day):
    """Leitura de antes de cada rota. /api/action: só as ações que podem confirmar um recebimento (``watch_action``). As outras
    rotas da lista: sempre. Rota fora da lista: nada (nunca comemora)."""
    if route == '/api/action':
        return watch_action(store, payload, day)
    if route in ROUTES:
        return watch(store, day)
    return None


def request_of(route, payload):
    """O pedido que identifica a escrita para a repetição idempotente, no formato que a 3.14.0 grava na marca: ``action:<request_key>``
    em /api/action e ``apply:<id>`` em /api/apply. As outras rotas não repetem comemoração: None."""
    if not isinstance(payload, dict):
        return None
    if route == '/api/action' and payload.get('request_key'):
        return 'action:' + str(payload['request_key'])
    if route == '/api/apply' and payload.get('id'):
        return 'apply:' + str(payload['id'])
    return None


@dataclass
class RouteWatch:
    """O que a rota observou. ``result`` é o ``celebrate`` da resposta (o mesmo formato de ``celebrate``), ou None."""
    route: str
    payload: dict = None
    before: Watch = None
    result: dict = None
    extra: dict = None  # Rei 3 (seção 6.8): frase extra da escrita (recorde, primeiro local, volta). Stub: sempre None.

    def settle(self, store, state, request=None, moment=None):
        """Depois da escrita, com o estado oficial de depois (``store.snapshot()`` no momento da resposta): grava a marca e guarda
        em ``result`` o que a tela mostra. ``request`` vazio: o de ``request_of`` (mesmo formato). Nunca levanta
        ``sqlite3.Error``: a escrita já foi confirmada e uma falha na marca (banco ocupado) só deixa a resposta sem comemoração."""
        self.result = None
        if self.before is None or not isinstance(state, dict):
            return None
        if request is None:
            request = request_of(self.route, self.payload)
        if moment is None:
            from domain import TZ  # import tardio: domain não depende deste módulo, e os testes de regra não precisam dele
            moment = datetime.now(TZ).isoformat()
        try:
            self.result = celebrate(store, self.before, state, moment, request)
        except sqlite3.Error:
            self.result = None
        return self.result


@contextmanager
def watch_route(store, route, payload=None, day=None):
    """``with rei_events.watch_route(store, route, payload, today()) as w:`` em volta da escrita. Lê o estado oficial de antes (o
    mesmo ``watch`` da 3.14.0). Se essa leitura falhar com ``sqlite3.Error``, a escrita segue sem comemoração (a leitura de
    antes nunca impede uma escrita). Uma exceção da escrita sai do ``with`` como veio, e ``result`` fica None."""
    payload = payload if isinstance(payload, dict) else None
    try:
        before = _before_route(store, route, payload, day)
    except sqlite3.Error:
        before = None
    yield RouteWatch(route=route, payload=payload, before=before)


# ---------------------------------------------------------------------------------------------------------------------------
# Rei 3 (3.16.0): stub da S0 (docs/rei3/contratos.md, seção 6.8). A S5 é dona e substitui; nada aqui é chamado ainda.
def extras(store, before, state, request=None, moment=None):
    """Frase extra da escrita: ``{"kind": "record"|"first_place"|"comeback", "text"}`` ou None. Stub: None."""
    return None
