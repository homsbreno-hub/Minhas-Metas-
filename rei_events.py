"""Comemoração da meta do mês batida (#88, bloco B do Rei; versão 3.15.0).

Regra (decisões do dono de 28 e 29/12/2026):
- só comemora quando uma escrita que confirma um RECEBIMENTO do mês faz a meta do mês passar de não batida para batida,
  comparando o recebido do mês antes e depois da escrita no servidor. Previsto nunca conta;
- todos os números vêm do cálculo oficial (``Store.snapshot`` → ``calculations.goal_totals``): ``monthly_received_cents`` e
  ``monthly_target_cents``;
- uma vez por meta e mês: a marca ``rei_celebrated:AAAA-MM:<target_cents>`` é gravada com ``INSERT OR IGNORE`` na tabela
  ``meta`` (que já existe), dentro de ``BEGIN IMMEDIATE``; só quem grava a linha (``rowcount == 1``) comemora. Desfazer não
  apaga a marca. Se a meta do mês for aumentada e a nova for batida, a chave é outra e comemora de novo;
- nunca comemora só por abrir o painel com um mês já batido (por exemplo, logo depois do deploy): precisa da transição
  numa escrita;
- sem meta do mês, não há comemoração mensal (a meta geral segue o marco que já existe em ``static/emotion.js``).

Rotas que comemoram nesta versão: ``/api/apply`` (cartões do chat e de "Esperando você", e os formulários que lançam pelo
mesmo caminho) e ``/api/action`` com recebimento, edição, criação, confirmação ou conclusão. Desfazer, cancelar, notas e
remarcar nunca comemoram. As outras rotas que mudam o recebido (edição de proposta, de local, acordo do cliente, metas)
ficam para a Rei 2: limitação registrada no CHANGELOG.
"""
import json
from dataclasses import dataclass

from calculations import counts_in_monthly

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
    """O que se sabia antes da escrita: o dia avaliado, o recebido do mês e a assinatura de cada lançamento."""
    day: str
    month: str
    received_cents: int
    rows: dict


def watch(store, day):
    """Lê o estado oficial antes da escrita."""
    state = store.snapshot(day)
    return Watch(day=state['date'], month=state['month'], received_cents=int(state['monthly_received_cents'] or 0),
                 rows={row['id']: _signature(row) for row in state['ledger']})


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


def crossed(before, state):
    """Meta do mês que passou de não batida para batida com valor recebido, nesta escrita."""
    if before is None or state['month'] != before.month or state['date'] != before.day:
        return False
    target = state.get('monthly_target_cents')
    if not isinstance(target, int) or target <= 0:
        return False
    after = int(state['monthly_received_cents'] or 0)
    return before.received_cents < target <= after and _touched_receipt(before, state)


def celebrate(store, before, state, moment):
    """Depois da escrita: grava a marca e devolve o que a tela mostra, ou None. ``state`` é o estado oficial de depois."""
    if not crossed(before, state):
        return None
    month, target, received = state['month'], state['monthly_target_cents'], int(state['monthly_received_cents'])
    with store.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        # Outra meta do mesmo mês já comemorada: a meta foi aumentada e a nova também foi batida.
        again = db.execute('SELECT 1 FROM meta WHERE substr(key,1,?)=? LIMIT 1',
                           (len(PREFIX + month + ':'), PREFIX + month + ':')).fetchone() is not None
        value = json.dumps({'target_cents': target, 'received_cents': received, 'at': moment}, sort_keys=True)
        won = db.execute('INSERT OR IGNORE INTO meta(key,value) VALUES(?,?)', (key(month, target), value)).rowcount == 1
    if not won:
        return None
    goals = state.get('monthly_goals') or {}
    year, number = int(month[:4]), int(month[5:7])
    previous_month = f'{year - 1}-12' if number == 1 else f'{year}-{number - 1:02}'
    previous = goals.get(previous_month)
    return {'kind': 'month', 'month': month, 'target_cents': target, 'received_cents': received,
            'previous_target_cents': previous if isinstance(previous, int) and previous > 0 else None, 'again': again}
