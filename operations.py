"""Comandos auditáveis da central, preservando integralmente o esquema financeiro original."""
import clients
import hashlib
import json
import re
import unicodedata
import uuid
from datetime import datetime, timedelta

import earnings
import rei_state

WORKPLACE_IN_USE='Esse cadastro já está em uso. Ajuste em Empresas e ajustes.'

REUSED_KEY='Este identificador de ação já foi usado em outra solicitação. Atualize a página e confira os registros antes de repetir.'


def place_key(name):
    """Chave de comparação de um local: sem diferença de maiúsculas, acentos ou espaços extras.

    A origem é texto livre no formulário ('bar exemplo' para o local 'Bar Exemplo'); o chat compara do mesmo jeito.
    """
    text=unicodedata.normalize('NFKD',str(name or '').casefold())
    return ' '.join(''.join(ch for ch in text if not unicodedata.combining(ch)).split())


class ActionValidationError(ValueError):
    """Mensagem de validação segura para apresentar ao proprietário."""


class Operations:
    def init_operations(self):
        with self.connection() as db:
            db.executescript('''
            CREATE TABLE IF NOT EXISTS entry_versions(entry_id TEXT PRIMARY KEY REFERENCES ledger(id),revision INTEGER NOT NULL DEFAULT 0,exact_date INTEGER,status_override TEXT CHECK(status_override IS NULL OR status_override='cancelled'));
            CREATE TABLE IF NOT EXISTS agenda(id TEXT PRIMARY KEY,payload TEXT NOT NULL,revision INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS action_events(id TEXT PRIMARY KEY,request_key TEXT UNIQUE NOT NULL,entity TEXT NOT NULL,entity_id TEXT NOT NULL,before_json TEXT,after_json TEXT NOT NULL,revision INTEGER NOT NULL,created_at TEXT NOT NULL,undo_until TEXT NOT NULL,undone INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS shift_settlements(shift_id TEXT PRIMARY KEY REFERENCES shifts(id),total_cents INTEGER NOT NULL CHECK(total_cents>=0),confirmed_at TEXT NOT NULL,request_key TEXT UNIQUE NOT NULL);
            CREATE TABLE IF NOT EXISTS shift_agenda(shift_id TEXT PRIMARY KEY REFERENCES shifts(id),agenda_id TEXT NOT NULL REFERENCES agenda(id));
            CREATE TABLE IF NOT EXISTS proposal_versions(proposal_id TEXT PRIMARY KEY REFERENCES proposals(id),revision INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS entry_notes(entry_id TEXT PRIMARY KEY REFERENCES ledger(id),notes TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS ticket_cancellations(ticket_id TEXT PRIMARY KEY REFERENCES tickets(id),cancelled_at TEXT NOT NULL,request_key TEXT UNIQUE NOT NULL);
            -- Histórico de cada agenda ou lançamento: o retrato consulta uma vez por agenda concluída.
            -- Sem o índice, cada consulta varria a tabela inteira e uma base grande travava os outros processos.
            CREATE INDEX IF NOT EXISTS action_events_entity ON action_events(entity,entity_id);
            ''')
            # Leitura e gravação da agenda na mesma transação de escrita: com vários processos subindo juntos,
            # só um reconcilia; os outros esperam e já encontram a agenda corrigida.
            db.execute('BEGIN IMMEDIATE')
            for i, row in enumerate(self.config.get('schedule', [])):
                db.execute('INSERT OR IGNORE INTO agenda(id,payload) VALUES(?,?)', (f'agenda:{i}', json.dumps({**row, 'state':'possible' if row['status']=='Possibilidade' else 'confirmed', 'workplace_id':'rt166' if row['place']=='RT166' else None})))
            self._reconcile_agenda(db)

    def _link_agenda(self, db, source, work_on, entry_id, agenda_id=None, dry=False):
        """Liga o lançamento ao trabalho da agenda do mesmo local e dia.

        Vale para agenda confirmada e, quando não há confirmada no mesmo local e dia, para agenda concluída cujo
        lançamento foi cancelado (cancelar e relançar). O local é comparado por place_key.
        Em bases antigas, mais de uma agenda pode apontar para o mesmo lançamento: é um destino só e todas
        acompanham, com uma chave de evento por agenda ('linked:<lançamento>' na primeira e
        'linked:<lançamento>:<agenda>' nas demais), que o desfazer usa para devolver todas.
        Sem destino, ou com mais de um destino possível, nada é ligado. Devolve False, sem mexer em nada,
        quando o destino já aponta para OUTRO lançamento ativo: trocar o vínculo deixaria esse lançamento
        órfão e o mesmo trabalho contaria duas vezes.
        ``dry=True`` só confere (mesma resposta) e não liga nada: é o caso do lançamento agendado.
        """
        jobs=[(row,json.loads(row['payload'])) for row in db.execute('SELECT * FROM agenda').fetchall()]
        statuses={}
        def status(ident):
            if ident not in statuses:
                entry=db.execute('SELECT * FROM ledger WHERE id=?',(ident,)).fetchone() if ident else None
                statuses[ident]=self._effective_entry(db,entry)['status'] if entry else None
            return statuses[ident]
        def eligible(payload):
            # Ainda espera o trabalho, ou consta concluída por um lançamento que depois foi cancelado.
            linked=payload.get('entry_id')
            return payload.get('state')=='confirmed' or (payload.get('state')=='worked' and linked!=entry_id and status(linked)=='cancelled')
        # Agenda com turno aberto ligado espera o encerramento: um lançamento feito durante o turno não é ligado a ela; o encerramento
        # pergunta se é o mesmo trabalho (issue #58), para as horas e a comissão do turno não se perderem.
        running={r['agenda_id'] for r in db.execute("SELECT sa.agenda_id FROM shift_agenda sa JOIN shifts s ON s.id=sa.shift_id WHERE s.status='open'")}
        found=[(row,payload) for row,payload in jobs if eligible(payload) and row['id'] not in running and place_key(payload.get('place'))==place_key(source) and payload.get('date')==work_on and (not agenda_id or row['id']==agenda_id)]
        # Como no fechamento do turno: primeiro a agenda que ainda espera o trabalho. A concluída cujo lançamento
        # foi cancelado só volta a ser destino quando não há nenhuma confirmada no mesmo local e dia.
        matches=[(row,payload) for row,payload in found if payload.get('state')=='confirmed'] or found
        if len({payload.get('entry_id') or ('agenda',row['id']) for row,payload in matches})!=1: return True
        shared=matches[0][1].get('entry_id')
        if shared and shared!=entry_id and status(shared) not in (None,'cancelled'): return False
        if dry: return True
        group=[(row,payload) for row,payload in jobs if payload.get('entry_id')==shared and eligible(payload)] if shared else matches
        for index,(row,payload) in enumerate(group):
            after={**payload,'state':'worked','entry_id':entry_id}
            db.execute('UPDATE agenda SET payload=?,revision=revision+1 WHERE id=?',(json.dumps(after),row['id']))
            self._record_change(db,'agenda',row['id'],payload,after,row['revision']+1,'linked:'+entry_id+(':'+row['id'] if index else ''))
        return True

    def _sync_agenda(self, db, entry_id, state, key, also=(), skip=None):
        """A agenda acompanha o lançamento vinculado: cancelado cancela, recebido conclui.

        ``also`` traz agendas já concluídas que mesmo assim acompanham esta mudança: as que só constavam
        concluídas por causa do pagamento antecipado e ainda esperavam o turno.
        """
        # Só as agendas cujo texto cita o lançamento (o vínculo é conferido abaixo): reler e decodificar a agenda
        # inteira a cada chamada deixava a reconciliação de uma base grande quadrática.
        rows=db.execute('SELECT * FROM agenda WHERE instr(payload,?)>0',(entry_id,)).fetchall() if entry_id else ()
        for row in rows:
            payload=json.loads(row['payload'])
            if payload.get('entry_id')!=entry_id or row['id']==skip or (payload.get('state') not in ('possible','confirmed') and row['id'] not in also): continue
            after={**payload,'state':state}
            db.execute('UPDATE agenda SET payload=?,revision=? WHERE id=?',(json.dumps(after),row['revision']+1,row['id']))
            # Bases antigas podem ter mais de uma agenda no mesmo lançamento: uma chave por agenda.
            self._record_change(db,'agenda',row['id'],payload,after,row['revision']+1,key+':'+row['id'])

    def _entry_terms_mode(self, db, entry_id):
        """Forma gravada nas condições do lançamento (``entry_terms``), ou None (lançamento antigo, ou base sem a tabela)."""
        if not entry_id or not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='entry_terms'").fetchone():
            return None
        row = db.execute('SELECT mode FROM entry_terms WHERE entry_id=?', (entry_id,)).fetchone()
        return row['mode'] if row else None

    def _job_pay_mode(self, db, payload):
        """Regra única da forma de pagamento de um trabalho da agenda (issue #45): 'hourly', 'fixed' ou None.

        A forma vem do próprio trabalho já lançado: as condições gravadas do lançamento ligado (``entry_terms``) ou, sem elas, a
        forma do cliente quando o lançamento ligado nasceu (se a forma do cliente mudou depois, vale a de antes da primeira
        mudança). O cadastro atual do cliente só vale para o trabalho sem lançamento. Trocar a forma do cliente não muda o que
        já foi lançado. A tela recebe esta forma em ``pay_mode``; o início e o encerramento do turno usam a mesma regra.
        """
        recorded = self._entry_terms_mode(db, payload.get('entry_id'))
        if recorded:
            return recorded
        place = db.execute('SELECT mode FROM workplaces WHERE id=?', (payload.get('workplace_id'),)).fetchone() if payload.get('workplace_id') else None
        if not place:
            return None
        entry = db.execute('SELECT created_at FROM ledger WHERE id=?', (payload.get('entry_id'),)).fetchone() if payload.get('entry_id') else None
        if entry:
            first = db.execute("SELECT before_json FROM action_events WHERE entity='workplace' AND entity_id=? AND undone=0 AND created_at>? ORDER BY created_at LIMIT 1",
                               (payload['workplace_id'], entry['created_at'])).fetchone()
            if first:
                return json.loads(first['before_json']).get('mode') or place['mode']
        return place['mode']

    def _same_day_entries(self, db, source, work_on, exclude=(), category=None):
        """Lançamentos ativos (recebidos, a receber ou programados) do mesmo cliente para o mesmo dia de trabalho, com ou sem agenda
        e com ou sem turno. São os candidatos a "mesmo trabalho" (issue #58)."""
        # O turno que atravessa a meia-noite é do dia em que começou e do dia em que terminou: é candidato nos dois.
        rows=db.execute("SELECT l.* FROM ledger l LEFT JOIN job_dates j ON j.entry_id=l.id LEFT JOIN shifts s ON s.id=l.shift_id "
                        "WHERE j.work_on=? OR substr(s.started_at,1,10)=? OR substr(s.ended_at,1,10)=? ORDER BY l.created_at,l.id",(work_on,work_on,work_on)).fetchall()
        found=[]
        for raw in rows:
            if raw['id'] in exclude or place_key(raw['source'])!=place_key(source): continue
            row=self._effective_entry(db,raw)
            if row['status']!='cancelled' and (category is None or row['income_category']==category): found.append(row)
        # O lançamento e os restantes dele (parcial, diferença das horas) são um trabalho só: aparecem juntos, uma vez, pelo mais antigo.
        grouped,seen=[],set()
        for row in found:
            if row['id'] in seen: continue
            family=self._job_members(db,row['id'])
            members=[self._effective_entry(db,r) for r in db.execute('SELECT * FROM ledger WHERE id IN (%s)'%','.join('?'*len(family)),tuple(family)).fetchall()]
            order=self._ledger_order(db,family)
            members=sorted((m for m in members if m['status']!='cancelled' and m['id'] not in exclude),key=lambda m:(m['created_at'],order[m['id']]))
            seen.update(family)
            if not members: continue
            # Turno encerrado de que este trabalho já faz parte: a conta dele decide o que falta (a pergunta e o "Sim" usam a mesma marca).
            account=self._account_of(db,[m['id'] for m in members])
            # Os em aberto, do mais antigo ao mais novo: a pergunta simula a mesma quitação do "Sim" (valores e previsões que ficam).
            plan={'_open_members':[m for m in members if m['status'] in ('pending','scheduled')],'_first_due':members[0]['due_on'],
                  '_account_shift':account['id'] if account else None,'_account_day':account['started_at'][:10] if account else None}
            if len(members)<2:
                grouped.append({**row,**plan});continue
            from domain import brl
            first=dict(members[0])
            received=sum(m['amount_cents'] for m in members if m['status']=='received')
            pending=sum(m['amount_cents'] for m in members if m['status']!='received')
            first.update(_family=[m['id'] for m in members],_family_total=received+pending,_family_open=pending,**plan,
                         _family_seen=[[m['id'],m['revision'],m['status'],m['amount_cents'],m['due_on'],m['received_on']] for m in members],
                         _situation=' e '.join(t for t in (f"{brl(received)} recebidos" if received else '',f"{brl(pending)} a receber" if pending else '') if t))
            grouped.append(first)
        return grouped

    # ------------------------------------------------------------------ conta única do trabalho (issue #58, decisões 1 a 7)
    #
    # Um trabalho pode ter vários lançamentos: o lançado antes (a base do turno), o restante de um recebimento parcial, a diferença
    # do turno e o que falta das comandas incluídas depois. Eles são um trabalho só, e a conta é uma só:
    #
    #   soma dos lançamentos ativos = max(total do turno, o que a base valia, o que já foi recebido) − o que o dono cancelou a receber
    #
    # A base cancelada pelo dono, recebida ou não, também sai da conta (decisão 9): fica só o que ele não cancelou.
    #
    # Toda mudança (encerramento, recebimento parcial ou maior, comanda incluída ou cancelada) recalcula só o "a receber que equilibra":
    # o mais novo dos a receber do trabalho criados pelo painel. Nada é somado por fora, e um lançamento cancelado pelo dono nunca volta.

    @staticmethod
    def _ledger_order(db, ids):
        """Ordem de criação dos lançamentos (rowid), para desempatar o mesmo horário (relógio parado ou atrasado): "o mais novo" e "do
        mais antigo ao mais novo" não podem depender do id sorteado."""
        ids=list(ids)
        return {r[1]:r[0] for r in db.execute('SELECT rowid,id FROM ledger WHERE id IN (%s)'%','.join('?'*len(ids)),tuple(ids))} if ids else {}

    def _family(self, db, ids):
        """Lançamentos ligados ao mesmo trabalho pelo vínculo ``partial_of:`` (restante de um parcial, diferença das horas), nos dois sentidos."""
        found={i for i in ids if i}
        todo=list(found)
        while todo:
            ident=todo.pop()
            links=[r['value'] for r in db.execute('SELECT value FROM meta WHERE key=?',('partial_of:'+ident,))]
            links+=[r['key'][len('partial_of:'):] for r in db.execute("SELECT key FROM meta WHERE key LIKE 'partial_of:%' AND value=?",(ident,))]
            for other in links:
                if other not in found:
                    found.add(other);todo.append(other)
        return found

    # Chaves de mudanças feitas pelo painel (não pelo dono): desfazer, conta do trabalho, parcial, encerramento, agenda e comandas.
    SYSTEM_KEYS=('undo','balance:','partial:','close:','agenda-ledger:','same-job:','rest:','tickets:','ticket-del:','linked:','reconcile:')

    def _owner_adjustments(self, db, ids, since, base_family=(), base_id=None, current=None, legacy=False):
        """O que o dono tirou (ou pôs) do que o trabalho deve, depois de ``since`` (o encerramento do turno).

        - A receber ou programado cancelado pelo dono sai da conta: o cliente não vai pagar (decisão 9 para a base ainda não recebida).
        - Recebido cancelado nunca sai: é dinheiro que não entrou e volta a receber no próprio cancelamento, seja da base ou não, também
          a parte recebida de uma base paga em parte (decisões 10 e 11; ver after_owner_cancel).
        - Valor corrigido de uma diferença ou de um restante é desconto do dono; o da base (a receber, programada ou recebida) corrige
          o que ela vale, e o de um recebido não tira nada (a conta usa o recebido de agora).
        - Turno de versão anterior (``legacy``): "Recebi outro valor" menor gravado por ela, sem restante, encerrava o trabalho; a falta
          conta como desconto enquanto esse recebido estiver ativo (``current``: os lançamentos de agora).
        Devolve (ajuste, correção da base por lançamento)."""
        total=0;corrected={}
        # ``since`` é a posição do último evento no encerramento (``seq``): a ordem dos eventos, não o horário, que pode ser o mesmo
        # (relógio parado ou atrasado). Conta aberta por uma versão anterior sem a posição: o horário.
        after=(" AND rowid>?" if isinstance(since,int) else " AND created_at>?") if since is not None else ""
        query="SELECT * FROM action_events WHERE entity='ledger' AND undone=0 AND entity_id IN (%s)"%','.join('?'*len(ids))+after
        for event in db.execute(query,tuple(ids)+((since,) if since is not None else ())).fetchall():
            if event['request_key'].startswith(self.SYSTEM_KEYS) or not event['before_json']: continue
            before,after=json.loads(event['before_json']),json.loads(event['after_json'])
            if after.get('status')=='cancelled' and before.get('status')!='cancelled':
                if before.get('status')!='received': total+=before.get('amount_cents') or 0
            elif after.get('status')==before.get('status') and after.get('amount_cents')!=before.get('amount_cents'):
                delta=(before.get('amount_cents') or 0)-(after.get('amount_cents') or 0)
                if before.get('status') in ('pending','scheduled') and event['entity_id']!=base_id: total+=delta  # desconto numa diferença ou restante
                elif before.get('status')=='received' and self._had_partial(db,event['entity_id']):
                    # Recebido de uma base paga em parte (ou o restante dela): o valor da base não muda; o restante acompanha. A base recebida
                    # inteira, mesmo com a diferença das horas ligada, corrige o que ela vale (abaixo).
                    pass
                elif before.get('status') in ('pending','scheduled','received'): corrected[event['entity_id']]=corrected.get(event['entity_id'],0)+delta
            elif legacy and before.get('status') in ('pending','scheduled') and after.get('status')=='received' and \
                    (after.get('amount_cents') or 0)<(before.get('amount_cents') or 0):
                row=(current or {}).get(event['entity_id'])
                rest=db.execute('SELECT 1 FROM meta WHERE key LIKE ? AND value=?',('partial_of:%',event['entity_id'])).fetchone()
                if row and row['status']=='received' and not rest:
                    total+=(before.get('amount_cents') or 0)-row['amount_cents']
        return total,corrected

    def _shift_members(self, db, shift_id, base_id=None):
        """Lançamentos do trabalho de um turno: a base, os lançamentos do turno, os a receber ligados a ele e os vínculos de cada um."""
        if base_id is None:
            mark=db.execute('SELECT value FROM meta WHERE key=?',('shift_base:'+shift_id,)).fetchone()
            base_id=mark['value'] if mark else None
        seeds=[base_id]+[r['id'] for r in db.execute('SELECT id FROM ledger WHERE shift_id=?',(shift_id,))]
        seeds+=[r['key'][len('shift_extra:'):] for r in db.execute("SELECT key FROM meta WHERE key LIKE 'shift_extra:%' AND value=?",(shift_id,))]
        return self._family(db,seeds)

    def _account(self, db, shift_id, total, base_id=None):
        """A conta do trabalho de um turno, sem gravar nada. ``total`` é o valor do turno; ``base_id``, o lançamento que já era o mesmo
        trabalho (o da pergunta, antes do encerramento). Depois do encerramento, o valor da base e o momento ficam em ``shift_account:``:
        a conta não depende dos valores que ela mesma mudou."""
        mark=db.execute('SELECT value FROM meta WHERE key=?',('shift_account:'+shift_id,)).fetchone()
        info=json.loads(mark['value']) if mark and base_id is None else None
        if base_id is None:
            base_mark=db.execute('SELECT value FROM meta WHERE key=?',('shift_base:'+shift_id,)).fetchone()
            base_id=base_mark['value'] if base_mark else None
        ids=self._shift_members(db,shift_id,base_id)
        rows=[self._effective_entry(db,r) for r in db.execute('SELECT * FROM ledger WHERE id IN (%s)'%','.join('?'*len(ids)),tuple(ids)).fetchall()] if ids else []
        order=self._ledger_order(db,ids)
        rows.sort(key=lambda r:(r['created_at'],order[r['id']]))
        base=next((r for r in rows if r['id']==base_id),None)
        family=self._family(db,[base_id]) if base_id else set()
        active=[r for r in rows if r['status']!='cancelled']
        legacy=None
        if not info and not mark and base_id is None:
            # Turno encerrado por uma versão anterior (3.5.0), sem a conta gravada e sem base: o marco é o evento que ligou o lançamento ao
            # turno no encerramento (pela ordem dos eventos); sem ele, o horário de saída. Contam as mudanças do dono feitas depois dele.
            legacy=db.execute("SELECT ended_at FROM shifts WHERE id=? AND status='closed'",(shift_id,)).fetchone()
        # Decisão 13 do dono: as horas registradas (formulário ou "Registrar ganhos", com a diferença ligada) valem como o turno: o
        # trabalho vale max(turno, horas, base). A base é só o lançado; a diferença das horas fica fora dela, e corrigir o recebido (da
        # base ou da diferença) só diz quanto entrou.
        hours=self._hours_part(db,family) if info and 'hours' in info and family else None
        hours_ids=hours['ids'] if hours else set()
        adj_base=hours['root'] if hours and base_id in hours_ids else base_id
        if info:
            base_value,since=info.get('base_value',0),info['seq'] if isinstance(info.get('seq'),int) else info.get('at')
        elif legacy:
            base_value,since=0,self._legacy_mark(db,shift_id,[r['id'] for r in rows]) or legacy['ended_at']
        else:
            # Antes do encerramento: o que o trabalho da base vale agora.
            base_value,since=sum(r['amount_cents'] for r in active if r['id'] in family),None
        adjusted,corrected=self._owner_adjustments(db,[r['id'] for r in rows],since,family,adj_base,{r['id']:r for r in rows},bool(legacy)) \
            if rows and (info or since) else (0,{})
        base_value-=sum(v for k,v in corrected.items() if k in family and k not in hours_ids)
        if hours: base_value=max(base_value,info['hours'])
        received=sum(r['amount_cents'] for r in active if r['status']=='received')
        # O que o dono tirou ou pôs (desconto, acréscimo, cancelamento) vale sobre o que o trabalho valia; o recebido nunca é desfeito:
        # recebido acima disso vale o que entrou (decisão 4), sem somar de novo um acréscimo que já entrou no recebido.
        target=max(max(total,base_value)-adjusted,received)
        open_rows=[r for r in active if r['status'] in ('pending','scheduled') and r['id']!=base_id]
        open_ids={r['id'] for r in open_rows}
        fixed=sum(r['amount_cents'] for r in active if r['id'] not in open_ids)
        needed=max(0,target-fixed)
        return {'rows':rows,'active':active,'base':base if base and base['status']!='cancelled' else None,'base_id':base_id,'family':family,'base_value':base_value,
                'received':received,'adjusted':adjusted,'target':target,'open':open_rows,'current':sum(r['amount_cents'] for r in open_rows),
                'needed':needed,'total':total,'excess':max(0,fixed-target),
                'open_total':sum(r['amount_cents'] for r in active if r['status'] in ('pending','scheduled'))}

    @staticmethod
    def _legacy_mark(db, shift_id, ids):
        """Posição (rowid) do primeiro evento que ligou um lançamento ao turno de versão anterior (o encerramento: a criação do lançamento
        com o vínculo, ou a mudança que gravou o vínculo; os vínculos que a conta passa depois vêm mais tarde). O que o dono fez antes
        disso (por exemplo, corrigir o lançado antes do encerramento) já está no turno."""
        mark=None
        if not ids: return None
        for event in db.execute("SELECT rowid,* FROM action_events WHERE entity='ledger' AND entity_id IN (%s)"%','.join('?'*len(ids)),tuple(ids)).fetchall():
            try:
                after=json.loads(event['after_json']);before=json.loads(event['before_json']) if event['before_json'] else {}
            except (TypeError,ValueError):
                continue
            # Só o encerramento da versão anterior (a criação do lançamento pela proposta, ou a mudança 'close:'); os vínculos que o painel
            # passa depois (conta do trabalho, Desfazer) não movem o marco. A 3.5.0 cria o lançamento sem evento: aí vale o horário de saída.
            if event['request_key'].startswith(('undo','balance:','partial:','agenda-ledger:','same-job:','rest:','tickets:','ticket-del:','linked:','reconcile:')):
                continue
            if after.get('shift_id')==shift_id and before.get('shift_id')!=shift_id:
                mark=event['rowid'] if mark is None else min(mark,event['rowid'])
        return mark

    def _open_account(self, db, shift_id, base_id=None):
        """Grava, no encerramento, o valor da base do trabalho e o momento: a partir dele, o que o dono cancelar ou editar entra na conta."""
        from domain import TZ
        family=self._family(db,[base_id]) if base_id else set()
        rows=[self._effective_entry(db,r) for r in db.execute('SELECT * FROM ledger WHERE id IN (%s)'%','.join('?'*len(family)),tuple(family)).fetchall()] if family else []
        hours=self._hours_part(db,family) if family else None
        value=sum(r['amount_cents'] for r in rows if r['status']!='cancelled' and not (hours and r['id'] in hours['ids']))
        seq=db.execute('SELECT COALESCE(MAX(rowid),0) FROM action_events').fetchone()[0]
        info={'base_value':value,'at':datetime.now(TZ).isoformat(),'seq':seq}
        if hours:
            # Decisão 13: as horas registradas valem como o turno (o valor delas, menos o que o dono tirou depois que foram registradas), e
            # a base é a da medida (o lançado no momento dela), corrigida pelo que o dono corrigiu na raiz depois: a mesma conta sem turno.
            owner,corrected=self._owner_adjustments(db,list(family),hours['seq'],family,hours['root'])
            info['hours']=hours['worth']-owner
            info['base_value']=hours['base']-corrected.get(hours['root'],0)-owner
        db.execute('INSERT OR REPLACE INTO meta(key,value) VALUES(?,?)',('shift_account:'+shift_id,json.dumps(info)))

    def _hours_subtree(self, db, family):
        """Linhas de diferença das horas do trabalho (marca ``hours_diff:`` ou ``partial_value`` sem parcial) e os restantes delas."""
        family=list(family)
        if not family: return set()
        starts={r['key'][len('hours_diff:'):] for r in db.execute('SELECT key FROM meta WHERE key IN (%s)'%','.join('?'*len(family)),tuple('hours_diff:'+i for i in family))}
        for r in db.execute('SELECT key,value FROM meta WHERE key IN (%s)'%','.join('?'*len(family)),tuple('partial_value:'+i for i in family)).fetchall():
            try: info=json.loads(r['value'])
            except (TypeError,ValueError): continue
            if isinstance(info,dict) and info.get('partial') is False: starts.add(r['key'][len('partial_value:'):])
        ids,todo=set(starts),list(starts)
        while todo:
            for c in db.execute("SELECT key FROM meta WHERE key LIKE 'partial_of:%' AND value=?",(todo.pop(),)).fetchall():
                child=c['key'][len('partial_of:'):]
                if child not in ids: ids.add(child);todo.append(child)
        return ids

    def _family_root(self, db, family):
        """A raiz do trabalho: a primeira linha lançada (a que não é restante nem diferença de outra)."""
        children={r['key'][len('partial_of:'):] for r in db.execute('SELECT key FROM meta WHERE key IN (%s)'%','.join('?'*len(family)),tuple('partial_of:'+i for i in family))} if family else set()
        roots=[i for i in family if i not in children]
        order=self._ledger_order(db,roots)
        return min(roots,key=lambda i:order[i]) if roots else None

    def _hours_mark(self, db, family):
        """Medida de VALOR do trabalho sem turno: as horas registradas com "Sim" mais recentes (``hours_measure:`` com ``worth``), com a
        base daquele momento e a posição. None sem ela (o trabalho segue a regra do parcial, decisão 12)."""
        family=set(family);marks=[]
        for r in db.execute("SELECT value FROM meta WHERE key LIKE 'hours_measure:%'").fetchall():
            try: info=json.loads(r['value'])
            except (TypeError,ValueError): continue
            if isinstance(info,dict) and info.get('entry') in family and isinstance(info.get('worth'),int) and isinstance(info.get('base'),int):
                marks.append(((info.get('seq') or 0,info.get('n') or 0),info))
        # Gravado pela 3.6.0 (sem hours_measure): a marca da diferença das horas (partial_value sem parcial) é a medida; a base é o
        # valor das horas menos o valor com que a diferença nasceu (o lançado antes dela).
        for r in db.execute('SELECT key,value FROM meta WHERE key IN (%s)'%','.join('?'*len(family)),tuple('partial_value:'+i for i in family)).fetchall() if family else ():
            try: info=json.loads(r['value'])
            except (TypeError,ValueError): continue
            if not isinstance(info,dict) or info.get('partial') is not False or not isinstance(info.get('worth'),int): continue
            born=db.execute("SELECT after_json FROM action_events WHERE entity='ledger' AND entity_id=? AND before_json IS NULL ORDER BY rowid LIMIT 1",(r['key'][len('partial_value:'):],)).fetchone()
            if not born: continue
            marks.append(((info.get('seq') or 0,0),{'worth':info['worth'],'base':info['worth']-(json.loads(born['after_json']).get('amount_cents') or 0),'seq':info.get('seq') or 0}))
        if not marks: return None
        info=max(marks,key=lambda m:m[0])[1]
        return {'worth':info['worth'],'base':info['base'],'seq':info.get('seq') or 0,'root':self._family_root(db,family)}

    def _hours_target(self, db, family, mark):
        """Conta do trabalho sem turno com horas registradas (decisões 9, 13 e a da base corrigida, como no turno): max(max(horas, base)
        − o que o dono tirou depois, recebido). A base é a da medida, corrigida pelo que o dono corrigiu na raiz depois dela."""
        ids=list(family)
        adjusted,corrected=self._owner_adjustments(db,ids,mark['seq'],set(ids),mark['root'])
        rows=[self._effective_entry(db,r) for r in db.execute('SELECT * FROM ledger WHERE id IN (%s)'%','.join('?'*len(ids)),tuple(ids)).fetchall()]
        received=sum(r['amount_cents'] for r in rows if r['status']=='received')
        base=mark['base']-corrected.get(mark['root'],0)
        return max(max(mark['worth'],base)-adjusted,received)

    def _settle_hours(self, db, row, key):
        """A base (a raiz) a receber corrigida ou cancelada pelo dono num trabalho sem turno com horas registradas com "Sim": a conta é
        refeita como no turno (_hours_target). A diferença das horas acompanha (nasce quando falta, com o nome do dia do trabalho), com
        chaves ``balance:<key>:h<n>`` que o "Desfazer" devolve. Devolve o aviso (vazio sem mudança)."""
        if self._account_of(db,[row['id']]): return ''
        family=self._family(db,[row['id']]);mark=self._hours_mark(db,family)
        if not mark or row['id']!=mark['root']: return ''
        rows=[self._effective_entry(db,r) for r in db.execute('SELECT * FROM ledger WHERE id IN (%s)'%','.join('?'*len(family)),tuple(family)).fetchall()]
        order=self._ledger_order(db,family)
        active=[r for r in rows if r['status']!='cancelled']
        open_rows=sorted((r for r in active if r['status'] in ('pending','scheduled') and r['id']!=mark['root']),key=lambda r:(r['created_at'],order[r['id']]))
        current=sum(r['amount_cents'] for r in open_rows)
        fixed=sum(r['amount_cents'] for r in active)-current
        target=self._hours_target(db,family,mark)
        change=max(0,target-fixed)-current
        root=next(r for r in rows if r['id']==mark['root'])
        # O que já está fixo passa da conta (como no turno, _settle): a base a receber baixa também, nunca a recebida.
        excess=max(0,fixed-target) if root['status'] in ('pending','scheduled') else 0
        if not change and not excess: return ''
        steps=iter(range(1,1000));k=lambda:f'balance:{key}:h{next(steps)}'
        before=sum(r['amount_cents'] for r in active if r['status'] in ('pending','scheduled'))
        if excess:
            cut=min(excess,root['amount_cents']);raw=db.execute('SELECT * FROM ledger WHERE id=?',(root['id'],)).fetchone()
            if cut<root['amount_cents']: self._ledger_change(db,raw,{'amount_cents':root['amount_cents']-cut},k())
            else: self._ledger_change(db,raw,{'status':'cancelled'},k())
        if change>0 and open_rows:
            last=open_rows[-1]
            self._ledger_change(db,db.execute('SELECT * FROM ledger WHERE id=?',(last['id'],)).fetchone(),{'amount_cents':last['amount_cents']+change},k())
        elif change>0:
            work=root.get('_work_on') or (root.get('created_at') or '')[:10]
            made=self._create_rest(db,root,change,k(),f"Diferença das horas de {work[8:10]}/{work[5:7]}")
            db.execute('INSERT OR IGNORE INTO meta(key,value) VALUES(?,?)',('hours_diff:'+made,'1'))
        else:
            left=-change
            for item in reversed(open_rows):
                if left<=0: break
                raw=db.execute('SELECT * FROM ledger WHERE id=?',(item['id'],)).fetchone()
                if item['amount_cents']>left: self._ledger_change(db,raw,{'amount_cents':item['amount_cents']-left},k());left=0
                else: self._ledger_change(db,raw,{'status':'cancelled'},k());left-=item['amount_cents']
        from domain import brl
        total=before+change-excess;moved=total-before;sign=('+' if moved>=0 else '−')+brl(abs(moved))
        rest=f"o a receber deste trabalho passa a {brl(total)}" if total else "não fica nada a receber deste trabalho"
        return f" A conta do trabalho foi refeita pelas horas registradas: {rest} ({sign})."

    def _hours_part(self, db, family):
        """A diferença das horas ligada ao trabalho (marca ``partial=False``): o valor das horas, a posição, a diferença e os restantes
        dela (``ids``) e o lançamento de que ela é diferença (``root``). None sem horas registradas."""
        # A mesma medida do trabalho sem turno (_hours_mark: a mais recente, com a base do lançado naquele momento; decisão 13 igual com
        # e sem turno). As diferenças de todas as medidas ficam fora da soma da base no encerramento.
        measured=self._hours_mark(db,family)
        if not measured: return None
        return {**measured,'ids':self._hours_subtree(db,family)}

    def _settle(self, db, shift, total, key, base_id=None, label=None, due=None, category=None, prefer_due=None, returning=False):
        """Aplica a conta: ajusta o "a receber que equilibra" (o mais novo dos a receber do trabalho), cria um só quando não há nenhum
        e cancela (pelo painel, sem contar como cancelamento do dono) o que sobrar. Cada mudança tem a chave ``balance:<key>:<n>``, que
        o "Desfazer" da ação devolve (ver _undo_related). Turno de valor fixo de uma versão anterior, ligado a um lançamento ("Sim"),
        fica com o valor combinado: nada é acertado. Devolve a conta depois, com ``changed`` (o quanto o a receber mudou), ``created``
        e ``adjusted`` (o a receber que já existia e mudou)."""
        from domain import TZ, today
        fixed_shift=bool(shift['fixed_cents']) and not shift['rate_cents']
        has_base=base_id or db.execute('SELECT 1 FROM meta WHERE key=?',('shift_base:'+shift['id'],)).fetchone()
        if fixed_shift and has_base:
            # Turno de valor fixo de versão anterior ligado a um lançamento ("Sim"): o trabalho vale o que a base valia (o combinado do
            # turno não entra). Assim nada é acertado por recebimento ou comanda, mas o recebido cancelado volta (decisão 11).
            if base_id: return {**self._account(db,shift['id'],total,base_id),'changed':0,'created':None,'adjusted':None,'removed':[]}
            total=self._account(db,shift['id'],total)['base_value']
        acc=self._account(db,shift['id'],total,base_id)
        change=acc['needed']-acc['current']
        made=adjusted=None;step=0;removed=[]
        before_open=acc['open_total']
        def k():
            nonlocal step;step+=1;return f'balance:{key}:{step}'
        if change>0:
            # ``prefer_due`` (o que volta a receber, decisões 10 e 11): fica com a previsão do próprio lançamento (#29); junta-se só a um a
            # receber do trabalho com a mesma previsão, senão nasce à parte (marcado ``returned:``). Sem ``prefer_due`` (comissão de comanda,
            # diferença do turno): vai para a diferença ou o restante do turno, nunca para um valor que voltou com a previsão dele.
            returned=lambda r: db.execute('SELECT 1 FROM meta WHERE key=?',('returned:'+r['id'],)).fetchone()
            target=(next((r for r in reversed(acc['open']) if r['due_on']==prefer_due),None) if prefer_due else
                    next((r for r in reversed(acc['open']) if not returned(r)),None))
            if target:
                row=target;adjusted=row
                self._ledger_change(db,db.execute('SELECT * FROM ledger WHERE id=?',(row['id'],)).fetchone(),{'amount_cents':row['amount_cents']+change},k())
            else:
                made=uuid.uuid4().hex;started=datetime.fromisoformat(shift['started_at'])
                base=acc['base'];others=[r for r in acc['active']]
                holder_row=next((r for r in acc['active'] if r.get('shift_id')==shift['id']),None)
                # Previsão: a pedida; a do lançamento ligado ao turno; a da base; a de outro lançamento ativo; sem nenhum, a do mais novo do
                # trabalho (mesmo cancelado). Nunca hoje se o trabalho tem uma data combinada.
                due=prefer_due or due or next((r['due_on'] for r in ([holder_row] if holder_row else [])+([base] if base else [])+others if r and r.get('due_on')),None) or \
                    next((r['due_on'] for r in reversed(acc['rows']) if r.get('due_on')),None) or today()
                # Tipo de renda: o do trabalho (a base, outro lançamento, o mais novo mesmo cancelado ou o cliente): projeto nunca vira freelance.
                place=db.execute('SELECT * FROM workplaces WHERE id=?',(shift['workplace_id'],)).fetchone() if shift['workplace_id'] else None
                category=category or (base['income_category'] if base else next((r['income_category'] for r in others),None)) or \
                    next((r['income_category'] for r in reversed(acc['rows']) if r.get('income_category')),None) or \
                    (clients.place_category(place) if place else 'freelance')
                # Dia do trabalho: o da base (no turno que atravessa a meia-noite ou o mês, o dia ao qual o trabalho foi ligado); sem base, o
                # do início do turno.
                # A base gravada no encerramento (shift_base:), também quando a conta é refeita depois (sem ``base_id``) ou ela foi cancelada.
                base_row=next((r for r in acc['rows'] if r['id']==acc['base_id']),None) if acc['base_id'] else None
                work_day=(base_row or {}).get('_work_on') or started.date().isoformat()
                name=label or (f'Restante do contador de {started:%d/%m}' if category=='project' else f'Restante do turno de {started:%d/%m}')
                # Cancelado que ainda tem o vínculo (cancelado pelo chat, por uma versão anterior ou turno sem conta): solta o vínculo
                # antes, continuando na conta (shift_id é único).
                self._release_cancelled_holder(db,shift['id'],k)
                holder=self._shift_holder(db,shift['id'])
                db.execute('INSERT INTO ledger VALUES(?,?,?,?,?,?,?,?,?,?)',(made,shift['source'],name[:250],change,'pending',None,due,
                                                                             None if holder else shift['id'],datetime.now(TZ).isoformat(),'balance-row:'+key))
                db.execute('INSERT INTO meta VALUES(?,?)',('income_category:'+made,category))
                if holder:
                    # O turno já está ligado a outro lançamento (a base): este a receber fica ligado a ele pela conta, com o dia do trabalho.
                    db.execute('INSERT INTO meta VALUES(?,?)',('shift_extra:'+made,shift['id']))
                if holder or work_day!=started.date().isoformat():
                    db.execute('INSERT INTO job_dates VALUES(?,?)',(made,work_day))
                if returning and prefer_due: db.execute('INSERT INTO meta VALUES(?,?)',('returned:'+made,prefer_due))
                created=db.execute('SELECT * FROM ledger WHERE id=?',(made,)).fetchone()
                self._record_change(db,'ledger',made,None,{**dict(created),'income_category':category},0,k())
        elif change<0:
            excess=-change
            for row in reversed(acc['open']):
                if excess<=0: break
                raw=db.execute('SELECT * FROM ledger WHERE id=?',(row['id'],)).fetchone()
                if row['amount_cents']>excess:
                    self._ledger_change(db,raw,{'amount_cents':row['amount_cents']-excess},k());excess=0;adjusted=row
                else:
                    # O a receber que sai solta o vínculo com o turno, que passa para outro lançamento ativo do trabalho (abaixo). Ele continua
                    # na conta (shift_extra:): uma edição do dono feita nele antes segue valendo.
                    if raw['shift_id']:
                        db.execute('INSERT OR IGNORE INTO meta(key,value) VALUES(?,?)',('shift_extra:'+row['id'],shift['id']))
                        self._keep_work_day(db,row['id'],shift['id'])
                    self._ledger_change(db,raw,{'status':'cancelled','shift_id':None},k());excess-=row['amount_cents'];removed.append(row)
            self._keep_holder(db,shift['id'],k,base_id)
        base=acc['base']
        if acc['excess']>0 and base and base['status'] in ('pending','scheduled'):
            # O que já está fixo (recebidos e a base) passa da conta: a base a receber ou programada baixa também, nunca a recebida.
            raw=db.execute('SELECT * FROM ledger WHERE id=?',(base['id'],)).fetchone()
            cut=min(acc['excess'],base['amount_cents'])
            if cut<base['amount_cents']: self._ledger_change(db,raw,{'amount_cents':base['amount_cents']-cut},k())
            else: self._ledger_change(db,raw,{'status':'cancelled'},k())
            adjusted=adjusted or base
            self._keep_holder(db,shift['id'],k,base_id)
        after=self._account(db,shift['id'],total,base_id)
        return {**after,'changed':after['open_total']-before_open,'created':made,'adjusted':adjusted,'removed':removed}

    @staticmethod
    def _shift_holder(db, shift_id):
        """Lançamento ativo (não cancelado) ligado ao turno pelo ``shift_id``, ou None."""
        return db.execute("SELECT l.* FROM ledger l LEFT JOIN entry_versions v ON v.entry_id=l.id WHERE l.shift_id=? AND l.status!='cancelled' AND v.status_override IS NULL",(shift_id,)).fetchone()

    def _release_cancelled_holder(self, db, shift_id, k):
        """O lançamento cancelado que ainda tem o vínculo do turno o solta, e continua na conta do trabalho (``shift_extra:``)."""
        for raw in db.execute("SELECT l.* FROM ledger l LEFT JOIN entry_versions v ON v.entry_id=l.id WHERE l.shift_id=? AND (l.status='cancelled' OR v.status_override IS NOT NULL)",(shift_id,)).fetchall():
            db.execute('INSERT OR IGNORE INTO meta(key,value) VALUES(?,?)',('shift_extra:'+raw['id'],shift_id))
            self._keep_work_day(db,raw['id'],shift_id)
            self._ledger_change(db,raw,{'shift_id':None},k())

    @staticmethod
    def _account_note(settled):
        """O que mudou no a receber quando a conta do trabalho foi refeita, para a mensagem da ação (vazio sem mudança)."""
        if not settled or not settled.get('changed'): return ''
        from domain import brl
        change,total=settled['changed'],settled['open_total']
        sign=('+' if change>0 else '−')+brl(abs(change))
        gone=settled.get('removed') or []
        if gone:
            # O a receber que a conta tirou (por exemplo, a diferença do turno que a base corrigida já cobre) é dito pelo nome.
            what=' e '.join(f"“{r['label']}” ({brl(r['amount_cents'])})" for r in gone)
            rest=f"o a receber deste trabalho passa a {brl(total)}" if total else "não fica nada a receber deste trabalho"
            return f" A conta do trabalho foi refeita: {what} saiu, porque o que foi lançado cobre o trabalho; {rest} ({sign})."
        if not total: return f" A conta do trabalho foi refeita: o que foi lançado cobre o trabalho, e não fica nada a receber dele ({sign})."
        return f" A conta do trabalho foi refeita: o a receber deste trabalho passa a {brl(total)} ({sign})."

    def _receive_line(self, db, raw, value, day, key, extra=None):
        """Recebimento numa linha (central, Registros e o cartão do chat ou de "Esperando você", com a mesma regra e o mesmo texto):

        - "Recebi" (valor exato) quita essa linha;
        - "Outro valor" menor é parcial dessa linha: o restante fica nela, com a previsão e o dia do trabalho dela (decisões 1 e 7);
        - "Outro valor" maior quita a linha, e o que passa quita os outros a receber do mesmo trabalho, do mais antigo ao mais novo; o
          que passar do total em aberto vale o que entrou (decisão 4).
        Depois, a conta do trabalho do turno é refeita, com o aviso do que mudou. Devolve o evento (com "Desfazer") e a mensagem."""
        from domain import brl
        row=self._effective_entry(db,raw)
        amount=row['amount_cents']
        others=[m for m in (self._open_job(db,row) or []) if m['id']!=row['id'] and m['status'] in ('pending','scheduled')] if value>amount else []
        if not others:
            result,rest,settled=self._receive_amount(db,raw,value,day,key,extra)
            note=self._account_note(settled)
            if rest:
                # Com outros a receber no trabalho, o aviso diz também o total que o trabalho fica devendo (a linha e os outros).
                job=[m for m in (self._open_job(db,self._effective_entry(db,raw)) or []) if m['status'] in ('pending','scheduled') and m['id']!=rest]
                whole=(f" Nesta linha ficam {brl(amount-value)}; o trabalho fica com {brl(amount-value+sum(m['amount_cents'] for m in job))} a receber (com "
                       + ' e '.join(f"“{m['label']}”, {brl(m['amount_cents'])}" for m in job)+")." if job else "")
                message=(f"{brl(value)} recebidos. {brl(amount-value)} continuam a receber, ligados ao mesmo trabalho, com a mesma previsão."+whole+
                         " Se o cliente pagou menos de propósito, cancele o restante em Registros."+note)
            elif value!=amount:
                message=f"{brl(value)} recebidos (eram {brl(amount)} previstos)."+note
            else:
                message=(f"{brl(value)} recebidos."+note) if note else None
            return {**result,**({'message':message} if message else {})}
        # Maior que a linha, com outros a receber no trabalho: a linha é quitada e o que passa vai do mais antigo ao mais novo.
        order=self._ledger_order(db,[m['id'] for m in others])
        others.sort(key=lambda m:(m['created_at'],order[m['id']]))
        worth=self._family_worth(db,row['id'])  # o trabalho antes do recebimento (para a marca do parcial, abaixo)
        result,_,_=self._receive_amount(db,raw,amount,day,key,extra)
        from domain import Store
        paid,remain=Store._payment_plan(others,value-amount)
        for index,(other,pay) in enumerate(paid,1):
            sub=f'balance:{key}:r{index}'
            changes={'status':'received','received_on':day,**({'amount_cents':pay} if pay!=other['amount_cents'] else {})}
            self._ledger_change(db,db.execute('SELECT * FROM ledger WHERE id=?',(other['id'],)).fetchone(),changes,sub)
            self._sync_agenda(db,other['id'],'worked',f'ledger-agenda:{key}:r{index}')
            db.execute('INSERT INTO payment_checks VALUES(?,?,?,1)',(uuid.uuid4().hex,other['id'],day))
            if pay<other['amount_cents']:
                self._create_rest(db,other,other['amount_cents']-pay,'partial:'+key)
                self._mark_partial(db,other['id'],worth,key)
        note=self._account_note(self._resettle(db,[row['id']],key))
        spread=sum(p for _,p in paid)
        labels=' e '.join(f"“{o['label']}”" for o,_ in paid)
        left=(f"; {Store._remaining_text(remain)}" if remain else "; nada fica a receber deste trabalho")
        return {**result,'message':f"{brl(value)} recebidos: {brl(amount)} quitam esta linha e {brl(spread)} vão para {labels}, do mesmo trabalho{left}."+note}

    def _correct_rest(self, db, row, value, key):
        """Recebido de um parcial sem turno (família ``partial_of``) com o valor corrigido: o restante acompanha, para cima e para baixo,
        até o que o trabalho valia (150 + 50 corrigido para 170 dá 170 + 30; corrigido para 260 e depois para 160, volta a 160 + 40). O
        que o dono cancelou do restante não volta. Chave ``balance:<key>:p<n>``, devolvida pelo "Desfazer". Devolve o aviso."""
        from domain import brl
        if self._account_of(db,[row['id']]): return ''
        ids=self._family(db,[row['id']])-{row['id']}
        # Só o trabalho com recebimento parcial: o recebido inteiro corrigido (mesmo com a diferença das horas ligada) só corrige a linha.
        mark=self._job_worth(db,ids|{row['id']})
        hours=self._hours_mark(db,ids|{row['id']})
        if mark is None and not hours: return ''
        rests=[self._effective_entry(db,r) for r in db.execute('SELECT * FROM ledger WHERE id IN (%s)'%','.join('?'*len(ids)),tuple(ids)).fetchall()] if ids else []
        open_rows=[r for r in rests if r['status'] in ('pending','scheduled')]
        order=self._ledger_order(db,[r['id'] for r in open_rows])
        open_rows.sort(key=lambda r:(r['created_at'],order[r['id']]))
        current=sum(r['amount_cents'] for r in open_rows)
        # O que o trabalho valia no primeiro parcial (a soma das linhas dele, gravada na marca) e o que o dono fez depois dele (o que
        # ele corrigiu antes já está na marca: não conta de novo).
        others=sum(r['amount_cents'] for r in rests if r['status']=='received')  # outra parte do trabalho já recebida (o restante pago)
        if hours:
            # Horas registradas com "Sim" (decisão 13): a conta do trabalho é a das horas, como no turno (_hours_target).
            target=max(0,self._hours_target(db,ids|{row['id']},hours)-value-others)
        else:
            worth,since=mark
            owner,_=self._owner_adjustments(db,[r['id'] for r in rests]+[row['id']],since)
            target=max(0,worth-value-others-owner)
        change=target-current
        if not change: return ''
        step=0
        if change>0 and open_rows:
            step+=1;rest=open_rows[-1]
            self._ledger_change(db,db.execute('SELECT * FROM ledger WHERE id=?',(rest['id'],)).fetchone(),{'amount_cents':rest['amount_cents']+change},f'balance:{key}:p{step}')
        elif change>0:
            # O restante que uma correção anterior zerou volta a existir, com a previsão e o dia do trabalho do lançamento.
            parent=self._effective_entry(db,db.execute('SELECT * FROM ledger WHERE id=?',(row['id'],)).fetchone())
            self._create_rest(db,parent,change,f'balance:{key}:p1')
        else:
            left=-change
            for rest in reversed(open_rows):
                if left<=0: break
                step+=1;raw=db.execute('SELECT * FROM ledger WHERE id=?',(rest['id'],)).fetchone()
                if rest['amount_cents']>left:
                    self._ledger_change(db,raw,{'amount_cents':rest['amount_cents']-left},f'balance:{key}:p{step}');left=0
                else:
                    self._ledger_change(db,raw,{'status':'cancelled'},f'balance:{key}:p{step}');left-=rest['amount_cents']
        sign=('+' if change>0 else '−')+brl(abs(change))
        return f" O restante deste trabalho acompanha a correção: passa a {brl(target)} a receber ({sign})."

    def _open_job(self, db, row):
        """Lançamentos ativos do trabalho desta linha, se ele tem mais de um em aberto (a receber ou programado); senão None."""
        ids=self._job_members(db,row['id'])
        if len(ids)<2: return None
        members=[self._effective_entry(db,r) for r in db.execute('SELECT * FROM ledger WHERE id IN (%s)'%','.join('?'*len(ids)),tuple(ids)).fetchall()]
        active=[m for m in members if m['status']!='cancelled']
        return active if sum(1 for m in active if m['status'] in ('pending','scheduled'))>1 else None

    def _refuse_cancel_with_open_shift(self, db, entry_id):
        """O programado da agenda cujo turno está aberto não é cancelado (central e chat): a mesma regra de "Não trabalhei"."""
        for job in db.execute('SELECT id,payload FROM agenda').fetchall():
            payload=json.loads(job['payload'])
            if payload.get('entry_id')==entry_id and db.execute("SELECT 1 FROM shift_agenda sa JOIN shifts s ON s.id=sa.shift_id WHERE sa.agenda_id=? AND s.status='open'",(job['id'],)).fetchone():
                raise ActionValidationError('O turno deste trabalho está aberto. Encerre o turno antes; se o trabalho não aconteceu, encerre e desfaça o encerramento ou cancele o lançamento. Nada foi alterado.')

    def owner_cancel(self, db, raw, row, key, prepaid=()):
        """Cancelamento pelo dono, na central e no chat (o mesmo efeito): o lançamento fica cancelado, no histórico; a conta do trabalho
        acompanha (after_owner_cancel) e a agenda ligada também. Quando o valor volta a receber (decisões 10, 11 e 12), o trabalho não
        foi cancelado, só o pagamento: a agenda fica como estava, ligada ao a receber que passou a ter o valor. Senão, ela é cancelada
        (com a concluída só pelo pagamento antecipado, ``prepaid``). Tudo com chaves que o "Desfazer" devolve. Devolve (evento, aviso)."""
        result=self._ledger_change(db,raw,{'status':'cancelled'},key)
        note,into=self.after_owner_cancel(db,row,key)
        # Sem valor que volte, mas com outro lançamento ativo do mesmo trabalho (parte já recebida, o restante): o trabalho continua, e a
        # agenda passa para ele (o a receber mais novo; sem nenhum, o recebido mais novo). Só o trabalho sem nada ativo cancela a agenda.
        into=into or self._job_survivor(db,row['id'])
        if into: self._move_agenda(db,row['id'],into,'ledger-agenda:'+key,also=prepaid)
        else: self._sync_agenda(db,row['id'],'cancelled','ledger-agenda:'+key,also=prepaid)
        return result,note

    def _job_survivor(self, db, entry_id):
        """Outro lançamento ativo do mesmo trabalho: o a receber mais novo; sem nenhum, o recebido mais novo. None se não há."""
        ids=list(self._job_members(db,entry_id)-{entry_id})
        if not ids: return None
        rows=[self._effective_entry(db,r) for r in db.execute('SELECT * FROM ledger WHERE id IN (%s)'%','.join('?'*len(ids)),tuple(ids)).fetchall()]
        order=self._ledger_order(db,ids)
        rows=sorted((r for r in rows if r['status']!='cancelled'),key=lambda r:(r['status'] in ('pending','scheduled'),r['created_at'],order[r['id']]))
        return rows[-1]['id'] if rows else None

    def _move_agenda(self, db, entry_id, into, key, also=()):
        """A agenda deste lançamento passa a apontar para ``into`` (o a receber que ficou com o valor, ou outro lançamento ativo do
        trabalho). A concluída só pelo pagamento
        antecipado (``also``) volta à situação de antes dele (confirmada): o trabalho continua na Agenda, aguardando o recebimento ou o
        turno, como antes de o pagamento entrar."""
        for row in db.execute('SELECT * FROM agenda WHERE instr(payload,?)>0',(entry_id,)).fetchall():
            payload=json.loads(row['payload'])
            # As mesmas agendas que o cancelamento cancelaria (_sync_agenda); a concluída pelo trabalho registrado fica como está.
            if payload.get('entry_id')!=entry_id or (payload.get('state') not in ('possible','confirmed') and row['id'] not in also): continue
            after={**payload,'entry_id':into}
            target=self._effective_entry(db,db.execute('SELECT * FROM ledger WHERE id=?',(into,)).fetchone())
            if row['id'] in also and target['status'] in ('pending','scheduled'):
                concluded=[e for e in db.execute("SELECT before_json,after_json,request_key FROM action_events WHERE entity='agenda' AND entity_id=? AND undone=0 ORDER BY rowid",(row['id'],))
                           if e['request_key'].startswith(('ledger-agenda:','reconcile:')) and e['before_json'] and json.loads(e['after_json']).get('state')=='worked']
                before=json.loads(concluded[-1]['before_json']).get('state') if concluded else None
                after['state']=before if before in ('possible','confirmed') else 'confirmed'
            elif target['status']=='received' and payload.get('state') in ('possible','confirmed'):
                after['state']='worked'  # ligada a um recebido: concluída, como no recebimento (_sync_agenda)
            db.execute('UPDATE agenda SET payload=?,revision=? WHERE id=?',(json.dumps(after),row['revision']+1,row['id']))
            self._record_change(db,'agenda',row['id'],payload,after,row['revision']+1,key+':'+row['id'])

    def after_owner_cancel(self, db, row, key):
        """Cancelamento pelo dono (central ou chat) de um lançamento do trabalho de um turno encerrado (também encerrado por uma versão
        anterior): o vínculo passa para outro lançamento ativo do trabalho ("Comandas" continua; decisão 6), e o recebido cancelado volta a
        receber na hora (decisão 10), com chaves ``balance:<key>:…`` que o "Desfazer" devolve. Devolve o aviso do que mudou na conta e o
        a receber que ficou com o valor que voltou (ou None)."""
        steps=iter(range(1,1000))
        k=lambda:f'balance:{key}:h{next(steps)}'
        if row['shift_id'] and db.execute("SELECT 1 FROM shifts WHERE id=? AND status='closed'",(row['shift_id'],)).fetchone():
            self._keep_holder(db,row['shift_id'],k)
        if row['status']=='received':
            # Decisões 10 e 11 do dono: recebido do trabalho de um turno encerrado cancelado (o dinheiro não entrou) volta a receber na
            # hora, seja da base ou não, com aviso e "Desfazer", e com a previsão do próprio lançamento cancelado (#29).
            settled=self._resettle(db,[row['id']],key,due=row['due_on'])
            if settled and settled['changed']>0:
                from domain import brl
                # A data prevista sempre aparece: a do lançamento cancelado ou, sem ela, a do a receber em que o valor entrou.
                into=settled['created'] or (settled.get('adjusted') or {}).get('id')
                due=row['due_on'] or (into and db.execute('SELECT due_on FROM ledger WHERE id=?',(into,)).fetchone()['due_on'])
                when=f", previstos para {due[8:10]}/{due[5:7]}" if due else ''
                return f" {brl(settled['changed'])} voltam a receber deste trabalho{when} (o a receber passa a {brl(settled['open_total'])}).",into
            if settled is None:
                return self._restore_partial(db,row,key) or ('',None)
            return self._account_note(settled),None
        # A base a receber cancelada num trabalho sem turno com horas registradas: a conta das horas (decisão 9 como no turno).
        return self._settle_hours(db,row,key),None

    def _family_worth(self, db, entry_id):
        """O que o trabalho deste lançamento vale agora: a soma dos lançamentos ativos ligados a ele (a linha, os restantes e a
        diferença das horas), com o que o dono já corrigiu ou cancelou."""
        ids=list(self._family(db,[entry_id]))
        rows=[self._effective_entry(db,r) for r in db.execute('SELECT * FROM ledger WHERE id IN (%s)'%','.join('?'*len(ids)),tuple(ids)).fetchall()]
        return sum(r['amount_cents'] for r in rows if r['status']!='cancelled')

    @staticmethod
    def _mark_partial(db, entry_id, worth, key, partial=True, minutes=None):
        """Marca o recebimento parcial desta linha: o que o trabalho inteiro valia logo antes (``worth``, já com as correções do dono
        feitas antes), a posição do último evento (``seq``: só o que o dono fizer depois conta como ajuste) e a ação (``key``: o
        "Desfazer" dela tira a marca). ``partial=False``: a diferença das horas ligada ao trabalho sem turno ("Sim"), que marca o que o
        trabalho passou a valer (a base e a diferença), sem ser recebimento parcial."""
        seq=db.execute('SELECT COALESCE(MAX(rowid),0) FROM action_events').fetchone()[0]
        db.execute('INSERT OR IGNORE INTO meta(key,value) VALUES(?,?)',('partial_value:'+entry_id,json.dumps({'worth':worth,'seq':seq,'key':key,'partial':partial,**({'minutes':minutes} if minutes else {})})))

    @staticmethod
    def _unmark_partial(db, key):
        """O "Desfazer" do recebimento parcial tira a marca gravada por ele: o trabalho volta a não ter parcial."""
        for r in db.execute("SELECT key,value FROM meta WHERE key LIKE 'partial_value:%'").fetchall():
            try: info=json.loads(r['value'])
            except (TypeError,ValueError): continue
            if isinstance(info,dict) and info.get('key')==key: db.execute('DELETE FROM meta WHERE key=?',(r['key'],))
        db.execute('DELETE FROM meta WHERE key=?',('hours_measure:'+key,))  # medida de horas da ação (issue #29, decisão 13)

    @staticmethod
    def _job_worth(db, ids):
        """O que o trabalho sem turno valia no primeiro recebimento parcial (a soma das linhas dele naquele momento, com a diferença das
        horas e as correções do dono feitas antes) e a posição desse momento: (valor, seq), ou None sem parcial."""
        ids=list(ids)
        if not ids: return None
        marks=[]
        for r in db.execute('SELECT value FROM meta WHERE key IN (%s)'%','.join('?'*len(ids)),tuple('partial_value:'+i for i in ids)):
            try: info=json.loads(r['value'])
            except (TypeError,ValueError): continue
            if isinstance(info,dict) and isinstance(info.get('worth'),int): marks.append((info.get('seq') or 0,info['worth'],info.get('partial',True)))
        if not marks: return None
        # Decisão 13: as horas registradas definem o valor do trabalho, e vale a medida mais recente (a marca de horas mais nova, mesmo
        # depois de um parcial ou de outra medida). Sem horas, vale o primeiro parcial. O que o dono faz depois da marca conta como ajuste.
        hours=[m for m in marks if not m[2]]
        seq,worth,_=max(hours) if hours else min(marks)
        return worth,seq

    def _had_partial(self, db, entry_id):
        """A linha teve recebimento parcial (tem a marca) ou é o restante de um parcial; a diferença das horas, ligada ao mesmo trabalho
        sem parcial nenhum, não conta."""
        mark=db.execute('SELECT value FROM meta WHERE key=?',('partial_value:'+entry_id,)).fetchone()
        try: info=json.loads(mark['value']) if mark else None
        except (TypeError,ValueError): info=None
        if isinstance(info,dict) and info.get('partial',True): return True
        row=db.execute('SELECT request_key FROM ledger WHERE id=?',(entry_id,)).fetchone()
        made=row['request_key'] if row else ''
        return made.startswith('partial:') or bool(re.match(r'balance:.+:[pv]\d+$',made))

    def _restore_partial(self, db, row, key):
        """Decisão 12 do dono: num trabalho sem turno com recebimento parcial (família ``partial_of``), o recebido cancelado (o dinheiro
        não entrou) volta a receber na hora, com aviso e "Desfazer" (chaves ``balance:<key>:v<n>``). O restante volta até o que o trabalho
        valia, menos o que já foi recebido em outras partes e o que o dono tirou. Previsão em níveis: a do próprio cancelado; sem ela, a de
        outro lançamento do trabalho; sem nenhuma, hoje. Devolve (aviso, a receber que ficou com o valor), ou None se nada volta."""
        from domain import brl, today
        ids=self._family(db,[row['id']])
        mark=self._job_worth(db,ids)
        members=[self._effective_entry(db,r) for r in db.execute('SELECT * FROM ledger WHERE id IN (%s)'%','.join('?'*len(ids)),tuple(ids)).fetchall()]
        # Sem parcial (a marca), só o trabalho com outra linha ativa (a diferença das horas): o restante cancelado de um parcial desfeito
        # não faz do trabalho um parcial.
        hours=self._hours_mark(db,ids)
        if mark is None and not hours and not any(m['id']!=row['id'] and m['status']!='cancelled' for m in members): return None
        open_rows=[m for m in members if m['status'] in ('pending','scheduled')]
        order=self._ledger_order(db,[m['id'] for m in open_rows])
        open_rows.sort(key=lambda m:(m['created_at'],order[m['id']]))
        current=sum(m['amount_cents'] for m in open_rows)
        received=sum(m['amount_cents'] for m in members if m['status']=='received')
        if mark:
            # O que o trabalho valia no primeiro parcial, menos o que o dono tirou depois dele (o de antes já está na marca).
            worth,since=mark
            owner,_=self._owner_adjustments(db,list(ids),since)
        else:
            # Sem parcial: o trabalho vale o que estava lançado logo antes deste cancelamento (já com as correções do dono).
            worth,owner=row['amount_cents']+current+received,0
        change=max(0,worth-received-owner)-current
        if hours:
            # Horas registradas com "Sim" (decisão 13): a conta do trabalho é a das horas, como no turno (_hours_target).
            change=max(0,self._hours_target(db,ids,hours)-received)-current
        if change<=0: return None
        due=row['due_on'] or next((m['due_on'] for m in members if m['id']!=row['id'] and m.get('due_on')),None) or today()
        same=next((m for m in reversed(open_rows) if m['due_on']==due),None)
        if same:
            into=same['id']
            self._ledger_change(db,db.execute('SELECT * FROM ledger WHERE id=?',(same['id'],)).fetchone(),{'amount_cents':same['amount_cents']+change},f'balance:{key}:v1')
        else:
            parent={**self._effective_entry(db,db.execute('SELECT * FROM ledger WHERE id=?',(row['id'],)).fetchone()),'due_on':due}
            into=self._create_rest(db,parent,change,f'balance:{key}:v1')
        return f" {brl(change)} voltam a receber deste trabalho, previstos para {due[8:10]}/{due[5:7]} (o a receber passa a {brl(current+change)}).",into


    @staticmethod
    def _keep_work_day(db, entry_id, shift_id):
        """O lançamento que solta o vínculo do turno guarda o dia do trabalho (o do turno), que antes vinha do vínculo."""
        shift=db.execute('SELECT started_at FROM shifts WHERE id=?',(shift_id,)).fetchone()
        if shift: db.execute('INSERT OR IGNORE INTO job_dates VALUES(?,?)',(entry_id,shift['started_at'][:10]))

    def _keep_holder(self, db, shift_id, k, base_id=None):
        """O turno encerrado continua ligado a um lançamento ativo do trabalho (a base, ou o mais antigo): "Comandas" e o detalhe do
        turno seguem nele (decisão 6). O cancelado que tinha o vínculo solta o turno, mas continua na conta (``shift_extra:``): o que
        o dono cancelou conta sempre. ``k`` dá a chave de cada mudança (``balance:…``, devolvida pelo "Desfazer" da ação)."""
        if self._shift_holder(db,shift_id): return
        if base_id is None:
            mark=db.execute('SELECT value FROM meta WHERE key=?',('shift_base:'+shift_id,)).fetchone()
            base_id=mark['value'] if mark else None
        ids=self._shift_members(db,shift_id,base_id)
        rows=[self._effective_entry(db,r) for r in db.execute('SELECT * FROM ledger WHERE id IN (%s)'%','.join('?'*len(ids)),tuple(ids)).fetchall()] if ids else []
        order=self._ledger_order(db,ids)
        active=sorted((r for r in rows if r['status']!='cancelled' and not r['shift_id']),key=lambda r:(r['id']!=base_id,r['created_at'],order[r['id']]))
        if not active: return
        self._release_cancelled_holder(db,shift_id,k)
        self._ledger_change(db,db.execute('SELECT * FROM ledger WHERE id=?',(active[0]['id'],)).fetchone(),{'shift_id':shift_id},k())

    def _job_members(self, db, entry_id):
        """Todos os lançamentos do mesmo trabalho: os vínculos (restantes) e, se ele é de um turno encerrado, toda a conta do turno."""
        family=self._family(db,[entry_id])
        shift=self._account_of(db,family)
        return self._shift_members(db,shift['id']) | family if shift else family

    def _account_of(self, db, entry_ids):
        """Turno encerrado cujo trabalho inclui estes lançamentos (pela base, pelo turno ou pelos vínculos), ou None."""
        for ident in sorted(self._family(db,entry_ids)):
            shift_id=None
            row=db.execute('SELECT shift_id FROM ledger WHERE id=?',(ident,)).fetchone()
            if row and row['shift_id']: shift_id=row['shift_id']
            mark=db.execute('SELECT value FROM meta WHERE key=?',('shift_extra:'+ident,)).fetchone()
            if not shift_id and mark: shift_id=mark['value']
            base=db.execute("SELECT key FROM meta WHERE key LIKE 'shift_base:%' AND value=?",(ident,)).fetchone()
            if not shift_id and base: shift_id=base['key'][len('shift_base:'):]
            shift=db.execute("SELECT * FROM shifts WHERE id=? AND status='closed'",(shift_id,)).fetchone() if shift_id else None
            if shift: return shift
        return None

    @staticmethod
    def rest_label(label):
        """Nome do restante de um parcial: "Restante de <linha>"; o restante de um restante fica com o nome dele, sem encadear
        ("Restante do turno de 23/12", não "Restante de Restante do turno de 23/12"; issue #63)."""
        return label if label.startswith('Restante ') else 'Restante de '+label

    def _create_rest(self, db, parent, amount, key, label=None):
        """Restante de um recebimento parcial (decisões 1 e 7): a receber, ligado ao mesmo trabalho (``partial_of:``), com a mesma
        previsão, o mesmo tipo e o mesmo dia do trabalho (o do lançamento ou, no lançamento de um turno, o dia do turno)."""
        from domain import TZ, today
        import clients
        ident=uuid.uuid4().hex;now=datetime.now(TZ).isoformat()
        due=parent['due_on'] or today()
        db.execute('INSERT INTO ledger VALUES(?,?,?,?,?,?,?,?,?,?)',(ident,parent['source'],(label or self.rest_label(parent['label']))[:250],amount,'pending',None,due,None,now,key))
        db.execute('INSERT INTO meta VALUES(?,?)',('income_category:'+ident,parent['income_category']))
        db.execute('INSERT INTO meta VALUES(?,?)',('partial_of:'+ident,parent['id']))
        work=parent.get('_work_on')
        if not work and parent.get('shift_id'):
            shift=db.execute('SELECT started_at FROM shifts WHERE id=?',(parent['shift_id'],)).fetchone()
            work=shift['started_at'][:10] if shift else None
        if work: db.execute('INSERT INTO job_dates VALUES(?,?)',(ident,work))
        if clients.table_exists(db,'entry_terms'):
            db.execute('INSERT OR IGNORE INTO entry_terms(entry_id,workplace_id,mode,rate_cents,minutes,created_at) SELECT ?,workplace_id,mode,rate_cents,NULL,? FROM entry_terms WHERE entry_id=?',(ident,now,parent['id']))
        created=db.execute('SELECT * FROM ledger WHERE id=?',(ident,)).fetchone()
        self._record_change(db,'ledger',ident,None,{**dict(created),'income_category':parent['income_category']},0,key)
        return ident

    def _receive_amount(self, db, raw, value, day, key, extra=None):
        """Recebimento de um lançamento a receber (decisões 1, 4 e 7): valor igual quita; menor fica recebido com o que entrou e o resto
        continua a receber, ligado ao mesmo trabalho; maior vale o que entrou. Se o lançamento é de um trabalho de turno, a conta do
        trabalho é refeita (ver _settle). Devolve (evento da mudança, restante criado ou None, conta refeita ou None)."""
        row=self._effective_entry(db,raw)
        # O que o trabalho valia antes do recebimento parcial (a linha e as ligadas a ela): a correção ou o cancelamento do recebido depois
        # refaz o restante até esse valor.
        worth=self._family_worth(db,row['id']) if value<row['amount_cents'] else None
        changes={'status':'received','received_on':day,**(extra or {})}
        if value!=row['amount_cents']: changes['amount_cents']=value
        event=self._ledger_change(db,raw,changes,key)
        self._sync_agenda(db,row['id'],'worked','ledger-agenda:'+key)
        db.execute('INSERT INTO payment_checks VALUES(?,?,?,1)',(uuid.uuid4().hex,row['id'],day))
        rest=self._create_rest(db,row,row['amount_cents']-value,'partial:'+key) if value<row['amount_cents'] else None
        if rest: self._mark_partial(db,row['id'],worth,key)
        return event,rest,self._resettle(db,[row['id']],key)

    def _resettle(self, db, ids, key, due=None):
        """Refaz a conta do trabalho de turno a que estes lançamentos pertencem, se houver. ``due``: a previsão do que voltar a receber."""
        shift=self._account_of(db,ids)
        if not shift: return None
        total=self.shift_summary(db,shift)['total_cents']
        return self._settle(db,shift,total,key+':s',due=due,prefer_due=due,returning=due is not None)

    def _refuse_if_job_changed(self, db, event, strict=False):
        """O "Desfazer" de uma ação é recusado quando o trabalho dela mudou depois (outro lançamento do mesmo trabalho, uma comanda do
        turno), em qualquer tela, aparelho ou pela API, mesmo dentro dos 10 segundos: desfazer só aquela ação deixaria a conta errada."""
        key=event['request_key']
        if event['entity']=='account':
            shift_id=event['entity_id'];members=self._shift_members(db,shift_id)
        else:
            members=self._job_members(db,event['entity_id']);shift=self._account_of(db,[event['entity_id']]);shift_id=shift['id'] if shift else None
        start=db.execute('SELECT rowid FROM action_events WHERE id=?',(event['id'],)).fetchone()[0]
        prefixes=('balance:','partial:','ledger-agenda:','agenda-ledger:','same-job:','close:','rest:','linked:')
        own=lambda k: k==key or any(k.startswith(p+key) for p in prefixes)
        # Horas registradas com "Sim" depois desta ação, sem lançamento novo (issue #29, decisão 13: elas definem o valor do trabalho):
        # também num lançamento sozinho, cuja revisão não muda com elas.
        later=[]
        for mark in db.execute("SELECT key,value FROM meta WHERE key LIKE 'hours_measure:%'").fetchall():
            try: info=json.loads(mark['value'])
            except (TypeError,ValueError): continue
            if isinstance(info,dict) and isinstance(info.get('worth'),int) and info.get('entry') in members and (info.get('seq') or 0)>=start \
                    and not own(mark['key'][len('hours_measure:'):]):
                later.append({'request_key':mark['key']})
        # Lançamento sozinho: a revisão dele já recusa o Desfazer antigo; ``strict`` (só detalhes do #29, sem revisão) confere sempre.
        if len(members)<2 and not shift_id and not strict and not later: return
        ids=list(members)
        later+=db.execute("SELECT request_key FROM action_events WHERE rowid>? AND undone=0 AND ((entity='ledger' AND entity_id IN (%s)) OR (entity='account' AND entity_id=?))"
                          %','.join('?'*len(ids)),(start,*ids,shift_id)).fetchall()
        if any(not own(r['request_key']) for r in later):
            raise ActionValidationError('Este trabalho mudou depois desta ação (em outra tela, outro aparelho ou por outra ação). Nada foi desfeito: '
                                        'desfazer só esta ação deixaria a conta do trabalho errada. Confira os registros e corrija pela ação certa.')

    @staticmethod
    def _related_events(db, key, entity_id=None):
        """Mudanças feitas pela conta do trabalho numa ação (``partial:<key>`` e ``balance:<key>:…``), na ordem."""
        return db.execute("SELECT * FROM action_events WHERE entity='ledger' AND undone=0 AND (request_key=? OR substr(request_key,1,?)=?)"+(" AND entity_id=?" if entity_id else "")+" ORDER BY created_at,rowid",
                          ('partial:'+key,len('balance:'+key+':'),'balance:'+key+':')+((entity_id,) if entity_id else ())).fetchall()

    def _related_revision(self, db, key, entity_id):
        """Revisão deste lançamento depois da última mudança da conta do trabalho na mesma ação, ou None."""
        events=self._related_events(db,key,entity_id)
        return events[-1]['revision'] if events else None

    def _undo_related(self, db, key, undo_key):
        """Desfazer de uma ação que mexeu na conta do trabalho: devolve, a cada lançamento, o estado de antes da ação (o criado nela fica
        cancelado, no histórico, sem vínculo de turno). Recusa se algum deles mudou depois."""
        events=self._related_events(db,key)
        self._unmark_partial(db,key)  # o recebimento parcial desfeito deixa de marcar o trabalho
        touched={}
        for event in events:
            item=touched.setdefault(event['entity_id'],{'before':event['before_json'],'revision':event['revision'],'events':[]})
            item['revision']=event['revision'];item['events'].append(event['id'])
        for ident,item in touched.items():
            current=db.execute('SELECT revision FROM entry_versions WHERE entry_id=?',(ident,)).fetchone()
            if (current['revision'] if current else 0)!=item['revision']:
                raise ActionValidationError('Um lançamento deste trabalho mudou depois desta ação. Confira os registros antes de desfazer.')
        # O vínculo do turno é de um lançamento só (shift_id único): primeiro saem os que o soltam, depois volta quem o tinha.
        for index,(ident,item) in enumerate(sorted(touched.items(),key=lambda kv:bool(kv[1]['before'] and json.loads(kv[1]['before']).get('shift_id')))):
            row=db.execute('SELECT * FROM ledger WHERE id=?',(ident,)).fetchone()
            before=json.loads(item['before']) if item['before'] else {'status':'cancelled','shift_id':None}
            self._ledger_change(db,row,before,f'undo-op:{undo_key}:{index}')
            db.execute('UPDATE action_events SET undone=1 WHERE id IN (%s)'%','.join('?'*len(item['events'])),tuple(item['events']))

    @staticmethod
    def _same_job_token(context, candidates):
        """Prova da pergunta "É o mesmo trabalho?" (issue #58): amarra a resposta ao pedido (``context``: a proposta ou a ação) e ao
        estado dos lançamentos do dia que a pergunta mostrou (id, revisão, situação, valor e datas). Qualquer mudança nesses
        lançamentos, ou um lançamento novo no dia, troca a prova: a resposta dada antes não vale e a pergunta é refeita. Sem gravar
        nada no banco (a 3.6.0 não muda o banco)."""
        seen=[[r['id'],r['revision'],r['status'],r['amount_cents'],r['due_on'],r['received_on'],r.get('_family_seen')] for r in candidates]
        return hashlib.sha256(json.dumps(['mesmo-trabalho',context,seen]).encode()).hexdigest()[:40]

    def _same_job(self, db, a, candidates, source, work_on, context, effect=None):
        """Decisão do dono (issue #58): com lançamento do mesmo cliente e dia, o novo registro precisa da resposta "É o mesmo trabalho?".

        A resposta só vale com a prova da pergunta (``same_job_token``) e sobre os mesmos lançamentos que a pergunta mostrou:
        ``same_job`` true com ``same_job_entry`` (um dos lançamentos) usa esse lançamento; false registra um trabalho novo. Sem resposta,
        sem prova, com um lançamento que não está entre os do dia ou com o dia mudado depois da pergunta (outro aparelho), a pergunta
        volta para a tela e nada é gravado. Devolve o lançamento escolhido ou None (trabalho novo, ou nenhum no dia).
        """
        answer=a.get('same_job')
        if answer is not None and not isinstance(answer,bool): raise ActionValidationError('Responda se é o mesmo trabalho.')
        if not candidates:
            # "Sim" respondido sobre um lançamento que deixou de existir no dia (outro aparelho): nada é presumido.
            if answer is True and a.get('same_job_token'):
                raise ActionValidationError('Os lançamentos desse dia mudaram depois da pergunta (outra ação ou outro aparelho) e o lançamento escolhido '
                                            'não está mais ativo. Nada foi gravado. Confira os registros e registre de novo.')
            return None
        token=self._same_job_token(context,candidates)
        if answer is not None and a.get('same_job_token')==token:
            if answer is False: return None
            chosen=next((row for row in candidates if row['id']==a.get('same_job_entry')),None)
            if chosen: return chosen
        from domain import SameJobQuestion
        raise SameJobQuestion(candidates,source,work_on,token,stale=answer is not None and bool(a.get('same_job_token')),effect=effect)

    def _paid_before_work(self, db, agenda_id, payload):
        """Agenda concluída só porque o lançamento foi recebido até o dia do trabalho, antes de o trabalho ser registrado.

        Ela ainda é o destino do turno daquele local e dia: o fechamento reaproveita o lançamento já recebido
        em vez de criar outro a receber. Trabalho registrado pela central ou pelo chat e pago depois não entra
        aqui: nesse caso quem concluiu a agenda foi o registro do trabalho, não o recebimento.
        """
        entry=self._received_without_shift(db,agenda_id,payload) or self._linked_payment(db,agenda_id,payload)
        # Recebido depois do dia do trabalho não é pagamento antecipado: o trabalho já passou sem turno e a agenda
        # fica só concluída, sem esperar turno nem barrar outro lançamento daquele local e dia.
        return bool(entry) and (entry['received_on'] or '')<=(payload.get('date') or '')

    def _received_without_shift(self, db, agenda_id, payload):
        """Agenda concluída por um recebimento sem turno, antes ou depois do dia do trabalho. Devolve o lançamento."""
        if payload.get('state')!='worked' or not payload.get('entry_id'): return None
        entry=db.execute('SELECT * FROM ledger WHERE id=?',(payload['entry_id'],)).fetchone()
        if not entry or entry['shift_id'] or self._effective_entry(db,entry)['status']!='received': return None
        # Já é a base de um turno encerrado (pago antes e o turno lançou a diferença): o trabalho está registrado; nada espera turno.
        if self._account_of(db,[entry['id']]): return None
        return entry if self._concluded_by_payment(db,agenda_id) else None

    def _linked_payment(self, db, agenda_id, payload):
        """Agenda concluída ao ser ligada a um lançamento que já nasceu recebido (recebimento com o dia do trabalho).

        Para o turno, é o mesmo caso do recebimento pela lista: pago até o dia do trabalho, o turno reaproveita o valor.
        Só vale para o pagamento antecipado (``_paid_before_work``); o cancelamento segue a regra do vínculo comum.
        """
        if payload.get('state')!='worked' or not payload.get('entry_id'): return None
        entry=db.execute('SELECT * FROM ledger WHERE id=?',(payload['entry_id'],)).fetchone()
        if not entry or entry['shift_id'] or self._effective_entry(db,entry)['status']!='received': return None
        if self._account_of(db,[entry['id']]): return None  # já é a base de um turno encerrado
        keys=('linked:'+entry['id'],'linked:'+entry['id']+':'+str(agenda_id))
        if not db.execute("SELECT 1 FROM action_events WHERE entity='agenda' AND entity_id=? AND undone=0 AND request_key IN (?,?)",(agenda_id,*keys)).fetchone(): return None
        born=db.execute("SELECT after_json FROM action_events WHERE entity='ledger' AND entity_id=? AND before_json IS NULL ORDER BY created_at LIMIT 1",(entry['id'],)).fetchone()
        return entry if born and json.loads(born['after_json']).get('status')=='received' else None

    def _concluded_by_payment(self, db, agenda_id):
        """A agenda passou a concluída por um recebimento (ao vivo ou na reconciliação), não pelo registro do trabalho."""
        events=db.execute("SELECT request_key,after_json FROM action_events WHERE entity='agenda' AND entity_id=? AND undone=0",(agenda_id,)).fetchall()
        return any(e['request_key'].startswith(('ledger-agenda:','reconcile:')) and e['request_key'].endswith(':'+str(agenda_id)) and json.loads(e['after_json']).get('state')=='worked' for e in events)

    def _agendas_concluded_by_receipt(self, db, entry_id):
        """Agendas que só constam concluídas por causa deste recebimento: acompanham o cancelamento dele."""
        return [row['id'] for row in db.execute('SELECT * FROM agenda').fetchall() if json.loads(row['payload']).get('entry_id')==entry_id and self._received_without_shift(db,row['id'],json.loads(row['payload']))]

    def _reconcile_agenda(self, db):
        """Corrige agendas que ficaram abertas depois de o lançamento ser cancelado ou recebido."""
        for row in db.execute('SELECT * FROM agenda').fetchall():
            payload=json.loads(row['payload'])
            if not payload.get('entry_id'): continue
            entry=db.execute('SELECT * FROM ledger WHERE id=?',(payload['entry_id'],)).fetchone()
            status=self._effective_entry(db,entry)['status'] if entry else None
            if payload.get('state') in ('possible','confirmed'):
                state={'cancelled':'cancelled','received':'worked'}.get(status)
                if state: self._sync_agenda(db,payload['entry_id'],state,f"reconcile:{row['revision']}")
            # Concluída só pelo pagamento antecipado e o lançamento foi cancelado antes de haver turno: cancela também.
            elif payload.get('state')=='worked' and status=='cancelled' and not entry['shift_id'] and self._concluded_by_payment(db,row['id']):
                self._sync_agenda(db,payload['entry_id'],'cancelled',f"reconcile:{row['revision']}",also=(row['id'],))

    def _record_change(self, db, entity, ident, before, after, revision, key):
        from domain import TZ
        now = datetime.now(TZ)
        event = uuid.uuid4().hex
        db.execute('INSERT INTO action_events VALUES(?,?,?,?,?,?,?,?,?,0)', (event,key,entity,ident,json.dumps(before) if before is not None else None,json.dumps(after),revision,now.isoformat(),(now+timedelta(seconds=10)).isoformat()))
        return {'event_id':event,'undo_until':(now+timedelta(seconds=10)).isoformat()}

    def _effective_entry(self, db, row):
        from calculations import income_category
        row=dict(row)
        category=db.execute('SELECT value FROM meta WHERE key=?',('income_category:'+row['id'],)).fetchone()
        row['income_category']=income_category({**row,**({'income_category':category['value']} if category else {})})
        v=db.execute('SELECT * FROM entry_versions WHERE entry_id=?',(row['id'],)).fetchone()
        row['_exact_date']=v['exact_date'] if v else None
        row['revision']=v['revision'] if v else 0
        row['_stored_status']=row['status']
        work=db.execute('SELECT work_on FROM job_dates WHERE entry_id=?',(row['id'],)).fetchone()
        row['_work_on']=work['work_on'] if work else None
        note=db.execute('SELECT notes FROM entry_notes WHERE entry_id=?',(row['id'],)).fetchone()
        row['_notes']=note['notes'] if note else ''
        if v and v['status_override']: row['status']=v['status_override']
        return row

    def _ledger_change(self, db, row, changes, key):
        before=self._effective_entry(db,row)
        revision=before['revision']+1
        after={**before,**changes}
        # Soft cancellation lives in metadata; original ledger constraint and FKs stay intact.
        stored=after['status'] if after['status']!='cancelled' else before['_stored_status']
        for col in ('amount_cents','received_on','due_on','label','source','shift_id'):
            db.execute(f'UPDATE ledger SET {col}=? WHERE id=?',(after[col],row['id']))
        if '_work_on' in changes:
            if changes['_work_on']: db.execute('INSERT INTO job_dates VALUES(?,?) ON CONFLICT(entry_id) DO UPDATE SET work_on=excluded.work_on',(row['id'],changes['_work_on']))
            else: db.execute('DELETE FROM job_dates WHERE entry_id=?',(row['id'],))
        if '_notes' in changes:
            db.execute('INSERT INTO entry_notes VALUES(?,?) ON CONFLICT(entry_id) DO UPDATE SET notes=excluded.notes',(row['id'],self._validate_notes(changes['_notes'])))
        db.execute('UPDATE ledger SET status=? WHERE id=?',(stored,row['id']))
        exact=changes.get('_exact_date',1 if changes.get('received_on') else before['_exact_date'])
        db.execute('INSERT INTO entry_versions VALUES(?,?,?,?) ON CONFLICT(entry_id) DO UPDATE SET revision=excluded.revision,exact_date=excluded.exact_date,status_override=excluded.status_override',(row['id'],revision,exact,'cancelled' if after['status']=='cancelled' else None))
        return self._record_change(db,'ledger',row['id'],before,{**after,'_exact_date':exact,'revision':revision},revision,key)

    @staticmethod
    def _validate_notes(value):
        if not isinstance(value,str) or len(value)>3000:
            raise ActionValidationError('As notas devem ser um texto de até 3.000 caracteres.')
        return value.strip()

    @staticmethod
    def _legacy_request(old,a,key):
        """Evento gravado pela versão anterior para esta mesma ação do painel, sem a impressão do pedido (meta action_request:).

        Só chaves do painel: as do sistema têm prefixo com dois-pontos ou são ids de proposta (hexadecimais). E só a mesma
        entidade e o mesmo registro (na criação de agenda, um evento de criação; no desfazer, um desfazer).
        """
        if not old or ':' in key or key.startswith('undo-') or re.fullmatch(r'[0-9a-f]{32}|[0-9a-f]{64}',key): return False
        kind=a.get('action')
        if kind=='undo': return old['entity'] in ('ledger','agenda')
        if old['entity']!=a.get('entity','ledger'): return False
        return old['entity_id']==a.get('id') or (kind=='create' and old['before_json'] is None and a.get('id') is None)

    def command(self, a):
        from domain import TZ, today, iso_day, money, local_time
        from calculations import shift_amounts, commission_divisor
        key=a.get('request_key')
        if not isinstance(key,str) or not 1<=len(key)<=100: raise ActionValidationError('Identificador da ação ausente. Atualize a página.')
        kind=a.get('action')
        # A mesma solicitação = mesma ação, entidade, registro e dados. A revisão fica de fora da
        # impressão: quem repete depois de atualizar a página a envia já avançada (conferida abaixo).
        try: fingerprint=hashlib.sha256(json.dumps({'entity':'ledger',**{k:v for k,v in a.items() if k not in ('request_key','revision')}},sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        except (TypeError,ValueError): raise ActionValidationError('Confira os dados informados.') from None
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            old=db.execute('SELECT * FROM action_events WHERE request_key=?',(key,)).fetchone()
            known=db.execute('SELECT value FROM meta WHERE key=?',('action_request:'+key,)).fetchone()
            if old or known:
                # Repetição só vale para a mesma solicitação. Chave vista com outro conteúdo, ou que
                # pertence a um evento gerado pelo sistema (agenda-ledger:, linked:, undo-..., proposta),
                # não pode responder como sucesso: a ação pedida agora não foi executada.
                # Exceção: ação aplicada antes da 3.4.0, que não gravava a impressão do pedido. A aba aberta durante a
                # publicação reenvia a mesma chave em "Tentar de novo"; se a chave é do painel e o evento é da mesma
                # entidade e registro, é a mesma ação e vale como repetição, como na versão anterior.
                if not known and self._legacy_request(old,a,key): known={'value':fingerprint}
                if not known or known['value']!=fingerprint: raise ActionValidationError(REUSED_KEY)
                # A revisão separa o reenvio do pedido original (mesma revisão) de um pedido novo feito
                # sobre o registro já atualizado. O pedido novo só é repetição enquanto o efeito do
                # original é o estado atual; se ele foi desfeito ou alterado depois, responder sucesso
                # esconderia que a ação pedida agora não foi executada.
                if old and kind!='undo' and 'revision' in a and a['revision']!=old['revision']-1:
                    current=db.execute('SELECT revision FROM entry_versions WHERE entry_id=?' if old['entity']=='ledger' else 'SELECT revision FROM agenda WHERE id=?',(old['entity_id'],)).fetchone()
                    if old['undone'] or (current['revision'] if current else 0)!=old['revision']: raise ActionValidationError(REUSED_KEY)
                return {'event_id':old['id'],'undo_until':old['undo_until'] if not old['undone'] else None,'repeated':True} if old else {'repeated':True}
            db.execute('INSERT INTO meta VALUES(?,?)',('action_request:'+key,fingerprint))
            if kind=='undo': return self._undo(db,a)
            entity=a.get('entity','ledger')
            if a.get('workplace_change') is not None:
                # Troca da forma do cliente junto com o agendamento ou a edição da agenda, na mesma transação (issue #45).
                if entity!='agenda' or kind not in ('create','edit','confirm'): raise ActionValidationError('A forma de pagamento só muda ao agendar ou editar o trabalho.')
                try: change=self._workplace_change(a['workplace_change'])
                except ValueError as error: raise ActionValidationError(str(error)) from None
                if change['id']!=a.get('workplace_id'): raise ActionValidationError('Confira o cliente do trabalho antes de mudar a forma de pagamento.')
                if kind!='create':
                    current=db.execute('SELECT payload FROM agenda WHERE id=?',(a.get('id'),)).fetchone()
                    current=json.loads(current['payload']) if current else {}
                    if current.get('entry_id') and db.execute('SELECT 1 FROM ledger WHERE id=?',(current['entry_id'],)).fetchone():
                        raise ActionValidationError('Este trabalho já tem lançamento, com a forma em que foi lançado: ela não muda pela edição. Para mudar, cancele o trabalho (Descartar ou “Não trabalhei”) e agende de novo. Nada foi alterado.')
                try: self._change_workplace(db,change,'agenda:'+key)
                except ValueError as error: raise ActionValidationError(str(error)) from None
            if entity=='agenda' and kind=='create':
                return self._create_agenda(db,a,key)
            if entity=='ledger':
                raw=db.execute('SELECT * FROM ledger WHERE id=?',(a.get('id'),)).fetchone()
                if not raw: raise ActionValidationError('Pagamento não encontrado.')
                row=self._effective_entry(db,raw)
                if a.get('revision')!=row['revision']: raise ActionValidationError('Este registro mudou em outra ação. Atualize e confira os dados.')
                if row['status']=='cancelled' and kind!='notes': raise ActionValidationError('Este lançamento está cancelado. Ele continua no histórico.')
                if kind=='receive':
                    if row['status']=='received': raise ActionValidationError('Este pagamento já foi recebido. Atualize a página.')
                    day=iso_day(a.get('date') or today())
                    if day>today(): raise ActionValidationError('O recebimento não pode estar no futuro.')
                    # "Recebi" e "Recebi outro valor" (decisão 7): menor que o previsto é parcial, maior vale o que entrou.
                    value=money(a['amount']) if a.get('amount') is not None else row['amount_cents']
                    extra={'_notes':self._validate_notes(a['notes'])} if 'notes' in a else {}
                    return self._receive_line(db,raw,value,day,key,extra)
                elif kind=='reschedule':
                    if row['status']=='received': raise ActionValidationError('Pagamento recebido não pode ser remarcado.')
                    changes={'due_on':iso_day(a.get('date'))}
                elif kind=='cancel': changes={'status':'cancelled'}
                elif kind=='notes': changes={'_notes':self._validate_notes(a.get('notes'))}
                elif kind=='edit':
                    changes={'amount_cents':money(a.get('amount'))}
                    if a.get('work_date'): changes['_work_on']=iso_day(a['work_date'])
                    if a.get('date'):
                        day=iso_day(a['date'])
                        if row['status']=='received' and day>today(): raise ActionValidationError('O recebimento não pode estar no futuro.')
                        changes['received_on' if row['status']=='received' else 'due_on']=day
                    if 'notes' in a: changes['_notes']=self._validate_notes(a['notes'])
                else: raise ActionValidationError('Ação não reconhecida.')
                # Conferido antes da mudança: depois de cancelado, o lançamento já não conta como pago antes do trabalho.
                if kind=='cancel':
                    prepaid=self._agendas_concluded_by_receipt(db,row['id'])
                    self._refuse_cancel_with_open_shift(db,row['id'])
                    result,note=self.owner_cancel(db,raw,row,key,prepaid)
                    if note: result={**result,'message':'Cancelado; o registro continua no histórico.'+note}
                    return result
                result=self._ledger_change(db,raw,changes,key)
                if kind=='edit' and changes.get('amount_cents')!=row['amount_cents']:
                    # Valor corrigido num lançamento de turno encerrado: a conta do trabalho é refeita na hora, com "Desfazer".
                    note=self._account_note(self._resettle(db,[row['id']],key))
                    if not note and row['status']=='received': note=self._correct_rest(db,row,changes['amount_cents'],key)
                    elif not note: note=self._settle_hours(db,row,key)  # a base a receber corrigida num trabalho com horas (decisão 13)
                    if note: result={**result,'message':'Valor corrigido.'+note}
                return result
            if entity!='agenda': raise ActionValidationError('Registro não reconhecido.')
            row=db.execute('SELECT * FROM agenda WHERE id=?',(a.get('id'),)).fetchone()
            if not row or a.get('revision')!=row['revision']: raise ActionValidationError('Agenda alterada. Atualize antes de continuar.')
            before=json.loads(row['payload']);after=dict(before)
            if kind=='complete' and before['state']=='worked' and before.get('entry_id'):
                # Já registrado (pelo turno, pela agenda ou pelo recebimento): o mesmo trabalho não ganha outro lançamento (issue #45).
                done=db.execute('SELECT * FROM ledger WHERE id=?',(before['entry_id'],)).fetchone()
                if done and self._effective_entry(db,done)['status']!='cancelled':
                    from domain import brl
                    row=self._effective_entry(db,done)
                    situation={'received':'recebido','pending':'a receber','scheduled':'agendado'}.get(row['status'],row['status'])
                    raise ActionValidationError(f"Este trabalho já está registrado: {brl(row['amount_cents'])}, {situation}, em “{row['label']}”. Para não contar duas vezes, nada novo foi lançado; para mudar o valor ou a data, edite esse lançamento em Registros.")
            if before['state'] in ('cancelled','worked'): raise ActionValidationError('Este trabalho já foi concluído ou descartado.')
            if kind=='cancel':
                # "Não trabalhei" com o turno deste trabalho aberto: o turno diz que o trabalho está acontecendo.
                if db.execute("SELECT 1 FROM shift_agenda sa JOIN shifts s ON s.id=sa.shift_id WHERE sa.agenda_id=? AND s.status='open'",(row['id'],)).fetchone():
                    raise ActionValidationError('O turno deste trabalho está aberto. Encerre o turno antes; se o trabalho não aconteceu, encerre e desfaça o encerramento ou cancele o lançamento. Nada foi alterado.')
                after['state']='cancelled'
                if before.get('entry_id'):
                    entry=db.execute('SELECT * FROM ledger WHERE id=?',(before['entry_id'],)).fetchone()
                    # Legacy agendas may retain a link after the financial row is gone.
                    # Preserve that link in the audit history; cancel only this agenda.
                    if entry:
                        if self._effective_entry(db,entry)['status']=='received': raise ActionValidationError('Este trabalho já foi pago. Confira o recebimento antes de cancelar.')
                        self._ledger_change(db,entry,{'status':'cancelled'},'agenda-ledger:'+key)
                        # As outras agendas do mesmo lançamento (bases antigas) acompanham; esta é gravada logo abaixo.
                        self._sync_agenda(db,before['entry_id'],'cancelled','ledger-agenda:'+key,skip=row['id'])
            elif kind in ('confirm','edit'):
                if kind=='confirm': after.update(state='confirmed',status='Confirmado por você')
                if a.get('workplace_id'):
                    place=db.execute('SELECT * FROM workplaces WHERE id=?',(a['workplace_id'],)).fetchone()
                    if not place: raise ActionValidationError('Selecione um local cadastrado.')
                    after.update(place=place['name'],workplace_id=place['id'])
                if a.get('amount'): after['agreed_cents']=money(a['amount'])
                if a.get('date'): after['date']=iso_day(a['date'])
                if a.get('start_time'):
                    local_time(after['date'],a['start_time']);after['start_time']=a['start_time'];after['time_note']='Chegada confirmada: '+a['start_time']
                if a.get('payment_date'): after['due_on']=iso_day(a['payment_date'])
                if (after.get('date'),place_key(after.get('place')))!=(before.get('date'),place_key(before.get('place'))) and \
                        db.execute("SELECT 1 FROM shift_agenda sa JOIN shifts s ON s.id=sa.shift_id WHERE sa.agenda_id=? AND s.status='open'",(row['id'],)).fetchone():
                    # Dia ou cliente trocado com o turno deste trabalho aberto: a mesma regra de "Não trabalhei" (o turno diz que o trabalho está acontecendo).
                    raise ActionValidationError('O turno deste trabalho está aberto. Encerre o turno antes de trocar o dia ou o cliente; se o trabalho não aconteceu, encerre e desfaça o encerramento ou cancele o lançamento. Nada foi alterado.')
                if after.get('entry_id') and not db.execute('SELECT 1 FROM ledger WHERE id=?',(after['entry_id'],)).fetchone():
                    after.pop('entry_id')  # vínculo órfão de base antiga: o valor combinado precisa de um lançamento real
                if not after.get('entry_id') and after['state']=='confirmed' and after.get('agreed_cents') and after.get('due_on'):
                    if not after.get('workplace_id') and after.get('place')=='Local a definir': raise ActionValidationError('Selecione o local antes de confirmar o valor combinado.')
                    # Issue #58: o valor da agenda vira um programado; com lançamento do mesmo cliente e dia, pergunta antes.
                    same=self._same_job(db,a,self._same_day_entries(db,after['place'],after['date'],category='freelance'),after['place'],after['date'],
                                        'action:'+key,self._agenda_effect('schedule'))
                    if same:
                        if self._agenda_refuses(db,a,same,row['id']): raise ActionValidationError(self._already_on_agenda(same))
                        return self._agenda_takes(db,row,before,after,same,key)
                    entry=uuid.uuid4().hex;after['entry_id']=entry
                    db.execute('INSERT INTO ledger VALUES(?,?,?,?,?,?,?,?,?,?)',(entry,after['place'],'Trabalho agendado de '+after['date'],after['agreed_cents'],'scheduled',None,after['due_on'],None,datetime.now(TZ).isoformat(),'agenda-confirm:'+key))
                    db.execute('INSERT INTO job_dates VALUES(?,?)',(entry,after['date']))
                entry=db.execute('SELECT * FROM ledger WHERE id=?',(after['entry_id'],)).fetchone() if after.get('entry_id') else None
                # Agendas legadas podem manter o vínculo depois que o lançamento deixou de existir.
                if entry:
                    effective=self._effective_entry(db,entry)
                    if effective['status']!='scheduled': raise ActionValidationError('Este trabalho já tem ganhos registrados. Edite pelos registros.')
                    if before.get('entry_id')==after.get('entry_id') and (after.get('date'),place_key(after.get('place')))!=(before.get('date'),place_key(before.get('place'))):
                        # Trabalho levado para outro dia ou cliente onde já há lançamento: pergunta (issue #58). "Sim": o programado próprio
                        # desta agenda é o mesmo trabalho em dobro e sai (cancelado, no histórico); a agenda fica com o lançamento escolhido.
                        same=self._same_job(db,a,self._same_day_entries(db,after['place'],after['date'],exclude={entry['id']},category='freelance'),after['place'],after['date'],
                                            'action:'+key,self._agenda_effect('schedule',own=effective))
                        if same:
                            if self._agenda_refuses(db,a,same,row['id']): raise ActionValidationError(self._already_on_agenda(same))
                            self._ledger_change(db,entry,{'status':'cancelled'},'agenda-ledger:'+key)
                            return self._agenda_takes(db,row,before,after,same,key,own=effective)
                    if before.get('entry_id')==after.get('entry_id'):
                        # Só o que este pedido mudou vai para o lançamento. Valor e previsão são comparados com o lançamento
                        # (é o que a tela mostra): editados ou remarcados pela lista, não voltam aos dados antigos da agenda
                        # quando a pessoa muda só o dia ou o local.
                        changes={}
                        if after.get('place')!=before.get('place'): changes['source']=after['place']
                        if a.get('amount') and after['agreed_cents']!=effective['amount_cents']: changes['amount_cents']=after['agreed_cents']
                        if a.get('payment_date') and after['due_on']!=effective['due_on']: changes['due_on']=after['due_on']
                        if after.get('date')!=before.get('date'): changes['_work_on']=after['date']
                        if changes: self._ledger_change(db,entry,changes,'agenda-ledger:'+key)
                        after.update(agreed_cents=changes.get('amount_cents',effective['amount_cents']),due_on=changes.get('due_on',effective['due_on']))
            elif kind=='complete':
                if before['date']>today(): raise ActionValidationError('O trabalho ainda está no futuro.')
                place=db.execute('SELECT * FROM workplaces WHERE id=?',(a.get('workplace_id') or before.get('workplace_id'),)).fetchone()
                if not place: raise ActionValidationError('Selecione o local trabalhado.')
                # Issue #29: serviço ou projeto e duração do trabalho (opcionais). Por hora, a duração é a chegada até a saída.
                try: service=earnings.clean_service(a.get('service'));worked=earnings.clean_duration(a.get('duration'))
                except ValueError as error: raise ActionValidationError(str(error)) from None
                # Regra única da forma (issue #45): no mesmo cliente, vale a forma com que o trabalho foi lançado. Horas só quando o
                # trabalho e o cliente são por hora: com a forma do cliente trocada, o valor da hora do cadastro não é o da época, e
                # o valor vai em reais.
                job_mode=self._job_pay_mode(db,before) if place['id']==before.get('workplace_id') else place['mode']
                if job_mode=='hourly' and place['mode']=='hourly':
                    start=local_time(before['date'],a.get('start_time'));end=local_time(before['date'],a.get('end_time'))
                    if end<=start: end+=timedelta(days=1)
                    if end>datetime.now(TZ)+timedelta(minutes=5): raise ActionValidationError('A saída ainda está no futuro.')
                    minutes=int((end-start).total_seconds()//60)
                    closed=money(a['closed_total']) if a.get('closed_total') else 0
                    if closed and place['id']!='rt166': raise ActionValidationError('Comissão exclusiva da RT166.')
                    value=shift_amounts(minutes,place['amount_cents'],0,closed,commission_divisor(place['id'],before['date'],place['commission_divisor']))['total_cents']
                    worked=minutes
                else: value=money(a.get('amount'))
                # Turno deste trabalho ainda aberto: o encerramento é que registra o trabalho; registrar agora contaria duas vezes.
                if db.execute("SELECT 1 FROM shift_agenda sa JOIN shifts s ON s.id=sa.shift_id WHERE sa.agenda_id=? AND s.status='open'",(row['id'],)).fetchone():
                    raise ActionValidationError('O turno deste trabalho ainda está aberto. Encerre o turno: o encerramento registra o trabalho. Nada foi lançado.')
                # Issue #58: lançamento do mesmo cliente e dia (fora o desta agenda) só com a resposta "é o mesmo trabalho?".
                own=db.execute('SELECT * FROM ledger WHERE id=?',(before['entry_id'],)).fetchone() if before.get('entry_id') else None
                own=self._effective_entry(db,own) if own else None
                own=own if own and own['status']=='scheduled' else None
                hourly=value if job_mode=='hourly' and place['mode']=='hourly' else None
                same=self._same_job(db,a,self._same_day_entries(db,place['name'],before['date'],exclude={before.get('entry_id')},category='freelance'),place['name'],before['date'],
                                    'action:'+key,self._agenda_effect('complete',hourly,own))
                if same and self._agenda_refuses(db,a,same,row['id']): raise ActionValidationError(self._already_on_agenda(same))
                if same:
                    launched=self._family_worth(db,same['id'])  # o que o trabalho tinha lançado antes deste "Sim" (base da medida de horas)
                    # "Sim": a agenda fica com o trabalho existente; o agendado próprio desta agenda, se houver, é o mesmo trabalho em
                    # dobro e sai (cancelado, no histórico, e a pergunta avisa).
                    if own: self._ledger_change(db,db.execute('SELECT * FROM ledger WHERE id=?',(own['id'],)).fetchone(),{'status':'cancelled'},'agenda-ledger:'+key)
                    # O trabalho aconteceu: o programado escolhido passa a "a receber" (decisão do dono, 25/12), como no encerramento do turno.
                    chosen=db.execute('SELECT * FROM ledger WHERE id=?',(same['id'],)).fetchone()
                    if same['status']=='scheduled': self._ledger_change(db,chosen,{'status':'pending'},'same-job:'+key)
                    # Decisão 5 também em "Registrar ganhos" por hora: as horas (e a comissão) a mais que o já lançado entram a receber,
                    # ligadas ao mesmo trabalho; o total nunca passa do valor das horas, e o lançado maior fica com o próprio valor.
                    # Trabalho de um turno encerrado: o turno já registrou as horas e a conta dele decide o que falta (sem diferença por fora).
                    diff=(hourly-same.get('_family_total',same['amount_cents'])) if hourly and not same.get('_account_shift') else 0
                    if diff>0:
                        made=self._create_rest(db,self._effective_entry(db,chosen),diff,'balance:'+key+':c1',f"Diferença das horas de {before['date'][8:10]}/{before['date'][5:7]}")
                        db.execute('INSERT OR IGNORE INTO meta(key,value) VALUES(?,?)',('hours_diff:'+made,'1'))
                        self._mark_partial(db,made,hourly,key,partial=False,minutes=worked)  # o trabalho passou a valer as horas (ver _job_worth)
                    # Issue #29 com "Sim": o serviço e a duração informados ficam no lançamento escolhido (o desfazer volta aos de antes). No
                    # trabalho de um turno encerrado, o tempo é o do turno (o real dá lugar ao informado), e só o serviço é gravado.
                    earnings.record_details(db,same['id'],service,None if same.get('_account_shift') or hourly else worked,key)
                    # Por hora, a chegada até a saída é a medida de horas do trabalho, a mais recente, também sem diferença (decisão 13).
                    if hourly and not same.get('_account_shift'): earnings.record_hours(db,same['id'],worked,key,hourly,launched)
                    after.update(state='worked',entry_id=same['id'],place=place['name'],workplace_id=place['id'])
                    revision=row['revision']+1
                    db.execute('UPDATE agenda SET payload=?,revision=? WHERE id=?',(json.dumps(after),revision,row['id']))
                    # A marca _same_job fica só no evento: o desfazer devolve a agenda e o agendado próprio, sem cancelar o lançamento existente.
                    return {**self._record_change(db,'agenda',row['id'],before,{**after,'_same_job':True},revision,key),
                            'message':self._same_job_message(same,'complete',max(0,diff),own)}
                due=iso_day(a.get('date'));ident=uuid.uuid4().hex
                entry=db.execute('SELECT * FROM ledger WHERE id=?',(before['entry_id'],)).fetchone() if before.get('entry_id') else None
                if entry:
                    ident=before['entry_id']
                    if self._effective_entry(db,entry)['status']!='scheduled': raise ActionValidationError('Os ganhos deste trabalho já foram registrados. Confira os registros.')
                    self._ledger_change(db,entry,{'amount_cents':value,'status':'pending','source':place['name'],'due_on':due},'agenda-ledger:'+key)
                else:
                    db.execute('INSERT INTO ledger VALUES(?,?,?,?,?,?,?,?,?,?)',(ident,place['name'],'Trabalho de '+before['date'],value,'pending',None,due,None,datetime.now(TZ).isoformat(),key))
                    db.execute('INSERT INTO job_dates VALUES(?,?)',(ident,before['date']))
                earnings.record_details(db,ident,service,None if hourly else worked,key)
                if hourly: earnings.record_hours(db,ident,worked,key)  # por hora, a chegada até a saída é a medida de horas
                after.update(state='worked',entry_id=ident,place=place['name'],workplace_id=place['id'])
            else: raise ActionValidationError('Ação da agenda não reconhecida.')
            revision=row['revision']+1
            db.execute('UPDATE agenda SET payload=?,revision=? WHERE id=?',(json.dumps(after),revision,row['id']))
            return self._record_change(db,'agenda',row['id'],before,after,revision,key)

    @staticmethod
    def _agenda_effect(kind,hourly=None,own=None):
        """O que "Sim" faz com cada lançamento, na pergunta da agenda: "Registrar ganhos" (complete) ou agendamento e edição com valor
        (schedule). ``hourly``: o valor das horas (e da comissão) do trabalho por hora; ``own``: o programado desta agenda, que sai."""
        from domain import brl
        def effect(row):
            total=row.get('_family_total',row['amount_cents'])
            gone=(f" O programado deste trabalho ({brl(own['amount_cents'])}" + (f", previsto para {own['due_on'][8:10]}/{own['due_on'][5:7]}" if own.get('due_on') else '')
                  + ") é cancelado, para não contar duas vezes.") if own else ''
            if kind=='complete':
                state=('o programado passa a a receber, com o mesmo valor e a mesma data prevista' if row['status']=='scheduled' else
                       'valor, data prevista e situação do que já existe ficam iguais')
                # Trabalho de um turno encerrado: o turno já registrou as horas, e a conta dele decide o que falta (o "Sim" não lança diferença).
                diff=(hourly-total) if hourly and not row.get('_account_shift') else 0
                if diff>0:
                    # A diferença fica com a previsão do lançamento existente (data combinada mantida, #29), e a pergunta diz isso.
                    first=row.get('_first_due',row.get('due_on'))
                    due=f", prevista para {first[8:10]}/{first[5:7]}, como o lançamento existente" if first else ''
                    return f"Sim: {state}, e a diferença das horas, {brl(diff)}, entra a receber{due}, ligada ao mesmo trabalho ({brl(hourly)} no total).{gone}"
                shift=(f" As horas desse dia já estão no turno encerrado de {row['_account_day'][8:10]}/{row['_account_day'][5:7]}, que é este trabalho."
                       if hourly and row.get('_account_shift') else '')
                return f"Sim: este trabalho fica ligado a esse lançamento; {state}. Nada novo é lançado.{shift}{gone}"
            return f"Sim: a agenda fica ligada a esse lançamento, que continua como está (valor, data prevista e situação). Nenhum programado novo é lançado.{gone}"
        return effect

    @staticmethod
    def _already_on_agenda(same):
        from domain import brl
        return (f"Esse lançamento ({brl(same['amount_cents'])} da {same['source']}) já está ligado a outro trabalho da agenda. Para não aparecer duas vezes, "
                "descarte este trabalho, ou responda “Não” se for outro trabalho. Nada foi alterado.")

    @staticmethod
    def _same_job_message(same,kind,diff=0,own=None):
        from domain import brl, SITUATION
        gone=(f" O programado deste trabalho ({brl(own['amount_cents'])}) foi cancelado, para não contar duas vezes; ele fica no histórico.") if own else ''
        if diff:
            moved='passou de programado para a receber' if same['status']=='scheduled' else 'ficou como estava'
            first=same.get('_first_due',same.get('due_on'))
            due=f", prevista para {first[8:10]}/{first[5:7]}, como o lançamento existente" if first else ''
            total=same.get('_family_total',same['amount_cents'])
            # O total do trabalho, como no formulário com horas ("R$ 180,00 no total"; issue #63).
            return (f"É o mesmo trabalho: {brl(total)} da {same['source']} {moved} e a diferença das horas, {brl(diff)}, "
                    f"entrou a receber{due}, ligada ao mesmo trabalho ({brl(total+diff)} no total).{gone}")
        due=f", previsto para {same['due_on'][8:10]}/{same['due_on'][5:7]}" if same.get('due_on') else ''
        if same['status']=='received':
            state='recebido'+(f" em {same['received_on'][8:10]}/{same['received_on'][5:7]}" if same.get('received_on') else '')
        else:
            state=SITUATION.get(same['status'],same['status'])+due
        if kind=='complete' and same['status']=='scheduled':
            return f"É o mesmo trabalho: {brl(same['amount_cents'])} da {same['source']} passou de programado para a receber{due}{',' if due else ''} e ficou ligado a este trabalho da agenda. Nada novo foi lançado.{gone}"
        if kind=='complete':
            return f"É o mesmo trabalho: {brl(same['amount_cents'])} da {same['source']}, {state}, ficou ligado a este trabalho da agenda. Nada novo foi lançado.{gone}"
        return f"Agenda ligada ao lançamento que já existia: {brl(same['amount_cents'])} da {same['source']}, {state}. Nenhum programado novo foi lançado.{gone}"

    def _agenda_refuses(self,db,a,same,agenda_id):
        """Recusas do "Sim" na agenda: com troca da forma do cliente no mesmo pedido (como no lançamento), ou com o lançamento já
        ligado a outro trabalho ativo da agenda (o mesmo trabalho apareceria duas vezes). Devolve essa outra agenda, ou None."""
        if a.get('workplace_change') is not None:
            raise ActionValidationError('Este agendamento muda a forma de pagamento do cliente, mas é o mesmo trabalho de um lançamento que já existe: nada foi '
                                        'alterado. Para mudar só a forma, use Ajustes; para agendar um trabalho novo, responda “Não”.')
        for row in db.execute('SELECT * FROM agenda WHERE id!=? AND instr(payload,?)>0',(agenda_id or '',same['id'])).fetchall():
            payload=json.loads(row['payload'])
            if payload.get('entry_id')==same['id'] and payload.get('state') in ('possible','confirmed','worked'): return payload
        return None

    def _agenda_takes(self,db,row,before,after,same,key,own=None):
        """Agendamento ou edição com "Sim" (issue #58): a agenda passa a apontar para o lançamento existente, que não muda. Programado:
        a agenda fica confirmada com o valor e a previsão dele; a receber ou recebido: o trabalho já está registrado (concluída). O
        recebido até o dia do trabalho fica como pago antes, esperando o turno se o trabalho for por hora."""
        after={**after,'entry_id':same['id'],'agreed_cents':same['amount_cents']}
        if same['status']=='scheduled':
            after['due_on']=same['due_on']
        else:
            after['state']='worked'
        revision=row['revision']+1
        db.execute('UPDATE agenda SET payload=?,revision=? WHERE id=?',(json.dumps(after),revision,row['id']))
        if same['status']=='received' and (same.get('received_on') or '')<=after['date']:
            # Concluída pelo recebimento (ver _concluded_by_payment e _paid_before_work): a agenda mostra "Recebido antes do trabalho" e,
            # no trabalho por hora, ainda espera o turno, como no recebimento antecipado ligado pela lista.
            self._record_change(db,'agenda',row['id'],before,after,revision,'ledger-agenda:same-job:'+key+':'+row['id'])
        return {**self._record_change(db,'agenda',row['id'],before,{**after,'_same_job':True},revision,key),'message':self._same_job_message(same,'schedule',own=own)}

    def _undo(self, db, a):
        from domain import TZ
        event=db.execute('SELECT * FROM action_events WHERE id=?',(a.get('event_id'),)).fetchone()
        if not event: raise ActionValidationError('Ação não encontrada.')
        if event['undone']: return {'repeated':True}
        if event['entity'] not in ('ledger','agenda','shift','account','details','workplace_new','salary_new'): raise ActionValidationError('Esta alteração não pode ser desfeita. Edite o cadastro de novo, se precisar.')
        if datetime.now(TZ)>datetime.fromisoformat(event['undo_until']): raise ActionValidationError('O prazo de 10 segundos terminou. Você pode editar o registro.')
        # Rei 3 (C5): cadastro feito pelo Rei. Entidades próprias, nunca 'workplace' (a troca da forma de pagamento, sem desfazer).
        if event['entity']=='workplace_new': return self._undo_workplace_new(db,event)
        if event['entity']=='salary_new': return self._undo_salary_new(db,event)
        before=json.loads(event['before_json']) if event['before_json'] is not None else None
        if event['entity']=='shift': return self._undo_close(db,event,a)
        if event['entity']=='details':
            # "Sim" sem mudança de valor que gravou serviço, duração ou horas (issue #29): o Desfazer volta os detalhes de antes. Recusado
            # quando o trabalho mudou depois, como o de qualquer ação do trabalho.
            self._refuse_if_job_changed(db,{'request_key':event['request_key'],'entity':'ledger','entity_id':event['entity_id'],'id':event['id']},strict=True)
            earnings.forget_details(db,event['request_key'])
            db.execute('DELETE FROM meta WHERE key=?',('hours_measure:'+event['request_key'],))
            db.execute('UPDATE action_events SET undone=1 WHERE id=?',(event['id'],))
            return {'undone':True}
        if event['entity'] in ('ledger','account'): self._refuse_if_job_changed(db,event)
        if event['entity']=='account':
            # Comanda incluída ou cancelada num turno encerrado: a conta do trabalho e a comanda voltam como estavam.
            self._undo_related(db,event['request_key'],a['request_key'])
            self._undo_tickets(db,event['request_key'],a['request_key'])
            db.execute('UPDATE action_events SET undone=1 WHERE id=?',(event['id'],))
            return {'undone':True}
        if event['entity']=='ledger':
            v=db.execute('SELECT revision FROM entry_versions WHERE entry_id=?',(event['entity_id'],)).fetchone()
            # A conta do trabalho refeita na mesma ação pode ter mexido neste lançamento (o vínculo do turno): essa mudança é da ação.
            own=self._related_revision(db,event['request_key'],event['entity_id'])
            if (v['revision'] if v else 0)!=max(event['revision'],own or 0): raise ActionValidationError('O registro recebeu outra alteração. Confira antes de editar.')
            row=db.execute('SELECT * FROM ledger WHERE id=?',(event['entity_id'],)).fetchone()
            if before is not None: self._refuse_revived_duplicate(db,row,before,event)
            self._restore_agendas(db,'ledger-agenda:'+event['request_key']+':')
            if before is None: self._restore_agendas(db,'linked:'+row['id']+':',exact='linked:'+row['id'])
            # O restante de um recebimento parcial e a conta do trabalho refeita junto voltam como estavam (ver _undo_related).
            self._undo_related(db,event['request_key'],a['request_key'])
            row=db.execute('SELECT * FROM ledger WHERE id=?',(event['entity_id'],)).fetchone()
            result=self._ledger_change(db,row,before if before is not None else {'status':'cancelled'},a['request_key'])
            removed=self._remove_created_workplace(db,row['id']) if before is None else None
            self._undo_tickets(db,event['request_key'],a['request_key'])
            self._forget_taught_alias(db,event['request_key'])
            if before is None: self._undo_workplace_change(db,'proposal:'+event['request_key'])
        else:
            removed=None
            row=db.execute('SELECT * FROM agenda WHERE id=?',(event['entity_id'],)).fetchone()
            if row['revision']!=event['revision']: raise ActionValidationError('A agenda recebeu outra alteração. Confira antes de editar.')
            # "Registrar ganhos" com "Sim" que mexeu no trabalho (diferença das horas, programado que passou a a receber): o Desfazer é
            # recusado quando o trabalho mudou depois, como o de qualquer ação do trabalho (_refuse_if_job_changed).
            moved=self._related_events(db,event['request_key']) or db.execute("SELECT * FROM action_events WHERE request_key=? AND entity='ledger' AND undone=0",('same-job:'+event['request_key'],)).fetchall()
            if moved: self._refuse_if_job_changed(db,{'request_key':event['request_key'],'entity':'ledger','entity_id':moved[0]['entity_id'],'id':event['id']})
            elif json.loads(event['after_json']).get('_same_job') and (db.execute('SELECT 1 FROM meta WHERE key=?',('hours_measure:'+event['request_key'],)).fetchone()
                                                                       or db.execute('SELECT 1 FROM entry_details WHERE request_key=?',(event['request_key'],)).fetchone()):
                # Só serviço, duração ou horas gravados no lançamento escolhido (issue #29): a mesma regra do Desfazer antigo.
                self._refuse_if_job_changed(db,{'request_key':event['request_key'],'entity':'ledger','entity_id':json.loads(event['after_json'])['entry_id'],'id':event['id']},strict=True)
            after=json.loads(event['after_json'])
            linked=db.execute('SELECT * FROM action_events WHERE request_key=?',('agenda-ledger:'+event['request_key'],)).fetchone()
            if linked:
                ledger=db.execute('SELECT * FROM ledger WHERE id=?',(linked['entity_id'],)).fetchone()
                if self._effective_entry(db,ledger)['revision']!=linked['revision']: raise ActionValidationError('O pagamento deste trabalho já mudou. Confira os registros.')
                self._refuse_revived_duplicate(db,ledger,json.loads(linked['before_json']),event)
                self._ledger_change(db,ledger,json.loads(linked['before_json']),'undo-agenda-ledger:'+a['request_key'])
                db.execute('UPDATE action_events SET undone=1 WHERE id=?',(linked['id'],))
            self._restore_agendas(db,'ledger-agenda:'+event['request_key']+':')
            self._undo_related(db,event['request_key'],a['request_key'])  # diferença das horas lançada pelo "Sim" (ver complete)
            reused=db.execute('SELECT * FROM action_events WHERE request_key=?',('same-job:'+event['request_key'],)).fetchone()
            if reused:  # "É o mesmo trabalho" na agenda: o lançamento existente volta a programado, como estava
                entry=db.execute('SELECT * FROM ledger WHERE id=?',(reused['entity_id'],)).fetchone()
                if self._effective_entry(db,entry)['revision']!=reused['revision']: raise ActionValidationError('O pagamento deste trabalho já mudou. Confira os registros.')
                self._ledger_change(db,entry,{'status':'scheduled'},'undo-same-job:'+a['request_key'])
                db.execute('UPDATE action_events SET undone=1 WHERE id=?',(reused['id'],))
            if after.get('entry_id') and after.get('entry_id')!=(before or {}).get('entry_id') and not json.loads(event['after_json']).get('_same_job'):  # lançamento criado por esta ação, inclusive ao substituir um vínculo órfão
                ledger=db.execute('SELECT * FROM ledger WHERE id=?',(after['entry_id'],)).fetchone()
                current=self._effective_entry(db,ledger)
                if current['revision'] or current['status'] not in ('pending','scheduled'): raise ActionValidationError('O pagamento deste trabalho já mudou. Confira os registros.')
                self._ledger_change(db,ledger,{'status':'cancelled'},'undo-entry:'+a['request_key'])
            self._undo_workplace_change(db,'agenda:'+event['request_key'])
            if json.loads(event['after_json']).get('_same_job'):
                # Marca de pago antes gravada pelo "Sim" (ver _agenda_takes): sai junto com o desfazer.
                db.execute("UPDATE action_events SET undone=1 WHERE entity='agenda' AND entity_id=? AND undone=0 AND request_key=?",
                           (row['id'],'ledger-agenda:same-job:'+event['request_key']+':'+row['id']))
            restored=before if before is not None else {**{k:v for k,v in after.items() if k!='_same_job'},'state':'cancelled'}
            db.execute('UPDATE agenda SET payload=?,revision=revision+1 WHERE id=?',(json.dumps(restored),row['id']))
            result=self._record_change(db,'agenda',row['id'],after,restored,row['revision']+1,a['request_key'])
        db.execute('UPDATE action_events SET undone=1 WHERE id IN (?,?)',(event['id'],result['event_id']))
        # Serviço e duração gravados pela ação desfeita saem com ela (issue #29).
        earnings.forget_details(db,event['request_key'])
        # O cliente criado junto sai com o lançamento, ou fica (já em uso) e a resposta diz qual dos dois.
        return {'undone':True,**({removed[0]+'_workplace':removed[1]} if removed else {})}

    def _undo_tickets(self, db, key, undo_key):
        """Desfazer a mudança de valor de uma comanda num turno encerrado (ver Store._ticket_account) também desfaz a comanda: a incluída
        fica cancelada (no histórico) e a cancelada volta a contar."""
        mark=db.execute('SELECT value FROM meta WHERE key=?',('ticket_undo:'+key,)).fetchone()
        if not mark: return
        info=json.loads(mark['value'])
        from domain import TZ
        for index,ticket in enumerate(info.get('added') or []):
            db.execute('INSERT OR IGNORE INTO ticket_cancellations VALUES(?,?,?)',(ticket,datetime.now(TZ).isoformat(),f'undo-ticket:{undo_key}:{index}'))
        if info.get('cancelled'):
            db.execute('DELETE FROM ticket_cancellations WHERE ticket_id=? AND request_key=?',(info['cancelled'],key))
        db.execute('DELETE FROM meta WHERE key=?',('ticket_undo:'+key,))

    def _undo_close(self, db, event, a):
        """Desfaz o encerramento de um turno: o turno volta aberto, o lançamento criado sai (cancelado, no histórico, sem o vínculo) ou
        o reaproveitado perde só o vínculo e volta à situação de antes, e a agenda volta como estava. Recusa se algo mudou depois."""
        info=json.loads(event['before_json'])
        if db.execute("SELECT 1 FROM shifts WHERE status='open'").fetchone(): raise ActionValidationError('Há um turno aberto. Encerre-o antes de desfazer este encerramento.')
        # Qualquer mudança no trabalho do turno depois do encerramento (comanda, recebimento, correção, em qualquer aparelho) recusa.
        self._refuse_if_job_changed(db,{'request_key':event['request_key'],'entity':'account','entity_id':info['shift_id'],'id':event['id']})
        shift=db.execute('SELECT * FROM shifts WHERE id=?',(info['shift_id'],)).fetchone()
        entry=db.execute('SELECT * FROM ledger WHERE id=?',(info['entry_id'],)).fetchone()
        if not shift or shift['status']!='closed' or not entry or self._effective_entry(db,entry)['revision']!=info['entry_revision']:
            raise ActionValidationError('O lançamento deste turno mudou depois do encerramento. Confira os registros antes de desfazer.')
        for ident,old in info['agendas'].items():
            current=db.execute('SELECT revision FROM agenda WHERE id=?',(ident,)).fetchone()
            if not current or current['revision']!=old['after']: raise ActionValidationError('A agenda mudou depois do encerramento. Confira antes de desfazer.')
        db.execute("UPDATE shifts SET status='open',ended_at=NULL,fixed_cents=? WHERE id=?",(info['fixed_cents'],shift['id']))
        db.execute("DELETE FROM meta WHERE key IN (?,?)",('shift_base:'+shift['id'],'shift_account:'+shift['id']))
        db.execute('DELETE FROM shift_settlements WHERE shift_id=? AND request_key=?',(shift['id'],event['request_key']))
        # O que a conta do trabalho lançou ou mudou no encerramento (a diferença do turno) volta como estava (ver _undo_related).
        self._undo_related(db,event['request_key'],a['request_key'])
        if info['created']:
            self._ledger_change(db,entry,{'status':'cancelled','shift_id':None},'undo-close:'+a['request_key'])
        else:
            previous=db.execute("SELECT before_json FROM action_events WHERE entity='ledger' AND entity_id=? AND request_key=?",(entry['id'],'close:'+event['request_key'])).fetchone()
            if previous:  # só o que este encerramento mudou (vínculo e situação) volta; sem mudança, o lançamento fica como está
                old=json.loads(previous['before_json'])
                self._ledger_change(db,entry,{'shift_id':old.get('shift_id'),'status':old['status']},'undo-close:'+a['request_key'])
            # A chave do vínculo desfeito também fica livre, para o mesmo turno poder ser encerrado de novo.
            db.execute("UPDATE action_events SET request_key=request_key||':desfeito:'||id WHERE entity='ledger' AND entity_id=? AND request_key=?",(entry['id'],'close:'+event['request_key']))
        for ident,old in info['agendas'].items():
            db.execute('UPDATE agenda SET payload=?,revision=revision+1 WHERE id=?',(json.dumps(old['payload']),ident))
            # O vínculo desfeito libera a chave: o mesmo lançamento pode ser ligado de novo num próximo encerramento.
            db.execute("UPDATE action_events SET undone=1,request_key=request_key||':desfeito:'||id WHERE entity='agenda' AND entity_id=? AND undone=0 AND request_key LIKE ?",(ident,'linked:'+entry['id']+'%'))
        db.execute('UPDATE action_events SET undone=1 WHERE id=?',(event['id'],))
        # Issue #29: a duração real gravada pelo encerramento no lançamento reaproveitado volta à de antes.
        earnings.forget_details(db,'close:'+event['request_key'])
        return {'undone':True}

    def _undo_workplace_change(self, db, key):
        """Desfazer o lançamento ou o agendamento também desfaz a troca da forma do cliente feita junto (issue #45), se o cadastro
        ainda está como ela deixou; se mudou depois, o desfazer é recusado, para não apagar a mudança mais nova."""
        event=db.execute("SELECT * FROM action_events WHERE request_key=? AND entity='workplace' AND undone=0",('workplace-edit:'+key,)).fetchone()
        if not event: return
        place=db.execute('SELECT * FROM workplaces WHERE id=?',(event['entity_id'],)).fetchone()
        after,before=json.loads(event['after_json']),json.loads(event['before_json'])
        if not place or {'mode':place['mode'],'amount_cents':place['amount_cents']}!=after:
            raise ActionValidationError('A forma de pagamento do cliente mudou depois. Confira o cadastro antes de desfazer.')
        db.execute('UPDATE workplaces SET mode=?,amount_cents=? WHERE id=?',(before['mode'],before['amount_cents'],place['id']))
        db.execute('UPDATE action_events SET undone=1 WHERE id=?',(event['id'],))

    def _workplace_in_use(self, db, place, since):
        """O cadastro já é usado por algo além do cartão que o criou: turno, agenda ou condições que apontam para ele, lançamento
        ativo com o nome dele feito depois de ``since``, ou forma de pagamento ou acordo alterados depois. Os mesmos testes de uso de
        ``_remove_created_workplace``, sem o lançamento de origem (o cadastro pelo Rei não lança nada)."""
        if db.execute('SELECT 1 FROM shifts WHERE workplace_id=? LIMIT 1',(place['id'],)).fetchone(): return True
        if any(json.loads(job['payload']).get('workplace_id')==place['id'] for job in db.execute('SELECT payload FROM agenda').fetchall()): return True
        if db.execute('SELECT 1 FROM entry_terms WHERE workplace_id=? LIMIT 1',(place['id'],)).fetchone(): return True
        if db.execute("SELECT 1 FROM action_events WHERE entity IN ('workplace','agreement') AND entity_id=? LIMIT 1",(place['id'],)).fetchone(): return True
        def later(other):
            try: return datetime.fromisoformat(other['created_at'])>datetime.fromisoformat(since)
            except (TypeError,ValueError): return False
        return any(place_key(other['source'])==place_key(place['name']) and later(other) and self._effective_entry(db,other)['status']!='cancelled'
                   for other in db.execute('SELECT * FROM ledger').fetchall())

    def _undo_workplace_new(self, db, event):
        """Desfazer de 10 s do cadastro de freelance ou projeto feito pelo Rei (D1, C5): se nada usa o cadastro, apaga a linha de
        ``workplaces`` e a de ``client_agreements`` que aquele cartão criou (a exceção autorizada da D1). Em uso, recusa e nada muda.
        A marca ``created_workplace_card:base:`` fica (é registro)."""
        place=db.execute('SELECT * FROM workplaces WHERE id=?',(event['entity_id'],)).fetchone()
        if place is None:
            db.execute('UPDATE action_events SET undone=1 WHERE id=?',(event['id'],))
            return {'undone':True}
        if self._workplace_in_use(db,place,event['created_at']): raise ActionValidationError(WORKPLACE_IN_USE)
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='client_agreements'").fetchone():
            db.execute('DELETE FROM client_agreements WHERE workplace_id=?',(place['id'],))
        db.execute('DELETE FROM workplaces WHERE id=?',(place['id'],))
        db.execute('UPDATE action_events SET undone=1 WHERE id=?',(event['id'],))
        return {'undone':True,'removed_workplace':place['name']}

    def _undo_salary_new(self, db, event):
        """Desfazer de 10 s do salário guardado pelo Rei (D3): ``removed_at`` no salário que esse cartão gravou. Nunca DELETE."""
        from domain import TZ
        key=rei_state.SALARY_PREFIX+event['entity_id']
        row=db.execute('SELECT value FROM meta WHERE key=?',(key,)).fetchone()
        try: value=json.loads(row['value']) if row else None
        except ValueError: value=None
        if isinstance(value,dict) and value.get('proposal_id')==event['request_key'] and not value.get('removed_at'):
            value['removed_at']=datetime.now(TZ).isoformat()
            db.execute('UPDATE meta SET value=? WHERE key=?',(json.dumps(value,ensure_ascii=False),key))
        db.execute('UPDATE action_events SET undone=1 WHERE id=?',(event['id'],))
        return {'undone':True}

    def _forget_taught_alias(self, db, proposal_id):
        """Desfazer o lançamento que ensinou um apelido (D9) grava ``removed_at`` nesse apelido, se ele ainda é o daquele cartão."""
        from domain import TZ
        for row in db.execute('SELECT key,value FROM meta WHERE substr(key,1,?)=?',(len(rei_state.ALIAS_PREFIX),rei_state.ALIAS_PREFIX)).fetchall():
            try: value=json.loads(row['value'])
            except ValueError: continue
            if isinstance(value,dict) and value.get('proposal_id')==proposal_id and not value.get('removed_at'):
                value['removed_at']=datetime.now(TZ).isoformat()
                db.execute('UPDATE meta SET value=? WHERE key=?',(json.dumps(value,ensure_ascii=False),row['key']))

    def _remove_created_workplace(self, db, entry_id):
        """Desfazer um lançamento do passo a passo (ou do formulário) também tira o cliente cadastrado junto com ele, se nada mais o usa.

        Devolve ``('removed', nome)``, ``('kept', nome)`` quando o cliente já está em uso
        depois de criado (turno, agenda ou condições que apontam para ele, ou outro lançamento ativo do mesmo nome feito
        depois): nesse caso o cadastro fica. Lançamentos do mesmo nome anteriores ao cadastro (um projeto antigo, sem forma
        de pagamento) não contam: eles já existiam sem cadastro e continuam iguais sem ele. None quando não havia cliente
        criado por esse lançamento.
        """
        key='created_workplace:'+entry_id
        mark=db.execute('SELECT value FROM meta WHERE key=?',(key,)).fetchone()
        if not mark: return None
        db.execute('DELETE FROM meta WHERE key=?',(key,))
        place=db.execute('SELECT * FROM workplaces WHERE id=?',(mark['value'],)).fetchone()
        if not place: return None
        kept=('kept',place['name'])
        if db.execute('SELECT 1 FROM shifts WHERE workplace_id=? LIMIT 1',(place['id'],)).fetchone(): return kept
        for job in db.execute('SELECT payload FROM agenda').fetchall():
            payload=json.loads(job['payload'])
            # A agenda que nasce com um cliente cadastrado guarda o id dele; só pelo nome, ela é anterior ao cadastro.
            if payload.get('workplace_id')==place['id']: return kept
        born=db.execute('SELECT created_at FROM ledger WHERE id=?',(entry_id,)).fetchone()['created_at']
        def later(other):
            try: return datetime.fromisoformat(other['created_at'])>datetime.fromisoformat(born)
            except (TypeError,ValueError): return False  # data fora do padrão (importação antiga): é anterior ao cadastro
        for other in db.execute('SELECT * FROM ledger WHERE id!=?',(entry_id,)).fetchall():
            if place_key(other['source'])==place_key(place['name']) and later(other) and self._effective_entry(db,other)['status']!='cancelled': return kept
        if db.execute('SELECT 1 FROM entry_terms WHERE workplace_id=? AND entry_id!=? LIMIT 1',(place['id'],entry_id)).fetchone(): return kept
        # As condições do lançamento desfeito apontam para o cliente criado junto: saem com ele.
        db.execute('DELETE FROM entry_terms WHERE entry_id=? AND workplace_id=?',(entry_id,place['id']))
        # Acordo salvo nesse meio tempo (issue #29) é do cliente que sai: sai junto.
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='client_agreements'").fetchone():
            db.execute('DELETE FROM client_agreements WHERE workplace_id=?',(place['id'],))
        db.execute('DELETE FROM workplaces WHERE id=?',(place['id'],))
        return ('removed',place['name'])

    def _refuse_revived_duplicate(self, db, row, restored, event):
        """Desfazer um cancelamento não devolve o lançamento se, depois dele, o mesmo trabalho ganhou outro registro.

        Caso típico: o lançamento agendado é cancelado com o turno aberto, o turno é encerrado (e cria o próprio
        lançamento) e o cancelamento é desfeito ainda dentro do prazo.
        """
        current=self._effective_entry(db,row)
        if current['status']!='cancelled' or restored.get('status')=='cancelled': return
        shift=db.execute('SELECT started_at FROM shifts WHERE id=?',(row['shift_id'],)).fetchone() if row['shift_id'] else None
        work_on=current['_work_on'] or (shift['started_at'][:10] if shift else None)
        if not work_on: return
        others=db.execute("SELECT l.* FROM ledger l LEFT JOIN job_dates j ON j.entry_id=l.id LEFT JOIN shifts s ON s.id=l.shift_id WHERE l.source=? AND l.id!=? AND (j.work_on=? OR substr(s.started_at,1,10)=?)",(row['source'],row['id'],work_on,work_on)).fetchall()
        def later(other):
            try: return datetime.fromisoformat(other['created_at'])>datetime.fromisoformat(event['created_at'])
            except (TypeError,ValueError): return False  # data de criação fora do padrão (importação antiga): não é um registro novo
        # Os lançamentos da mesma conta do trabalho (restante, diferença, o que a conta criou depois) não são outro registro: a conta
        # é refeita junto no Desfazer.
        job=self._job_members(db,row['id'])
        if any(later(other) and other['id'] not in job and self._effective_entry(db,other)['status']!='cancelled' for other in others):
            raise ActionValidationError('Depois desta ação foi registrado outro lançamento deste local nesta data. Desfazer contaria o trabalho duas vezes; confira os registros.')

    def _restore_agendas(self, db, prefix, exact=None):
        """Devolve ao estado anterior as agendas que acompanharam a ação desfeita (uma chave por agenda)."""
        synced=db.execute('SELECT * FROM action_events WHERE (substr(request_key,1,?)=? OR request_key=?) AND undone=0',(len(prefix),prefix,exact)).fetchall()
        for item in synced:
            agenda=db.execute('SELECT * FROM agenda WHERE id=?',(item['entity_id'],)).fetchone()
            if agenda['revision']!=item['revision']: raise ActionValidationError('A agenda deste registro já mudou. Confira os dados antes de desfazer.')
        for item in synced:
            db.execute('UPDATE agenda SET payload=?,revision=revision+1 WHERE id=?',(item['before_json'],item['entity_id']))
            db.execute('UPDATE action_events SET undone=1 WHERE id=?',(item['id'],))

    def _create_agenda(self,db,a,key):
        from domain import iso_day,money,local_time,TZ
        date=iso_day(a.get('date'));state=a.get('state','possible')
        if state not in ('possible','confirmed'): raise ActionValidationError('Escolha possibilidade ou confirmado.')
        place=db.execute('SELECT * FROM workplaces WHERE id=?',(a.get('workplace_id'),)).fetchone()
        if state=='confirmed' and not place: raise ActionValidationError('Selecione o local confirmado.')
        payload={'date':date,'place':place['name'] if place else 'Local a definir','workplace_id':place['id'] if place else None,'state':state,'status':'Possibilidade' if state=='possible' else 'Confirmado por você','time_note':'Horário a reconfirmar'}
        if a.get('start_time'):
            local_time(date,a['start_time']);payload.update(start_time=a['start_time'],time_note='Chegada confirmada: '+a['start_time'])
        if a.get('amount'): payload['agreed_cents']=money(a['amount'])
        if a.get('payment_date'): payload['due_on']=iso_day(a['payment_date'])
        if state=='confirmed' and payload.get('agreed_cents'):
            if not payload.get('due_on'): raise ActionValidationError('Informe a previsão de recebimento do valor combinado.')
            # Issue #58: o agendamento com valor vira um programado; com lançamento do mesmo cliente e dia, pergunta antes.
            same=self._same_job(db,a,self._same_day_entries(db,payload['place'],date,category='freelance'),payload['place'],date,'action:'+key,self._agenda_effect('schedule'))
            if same:
                if self._agenda_refuses(db,a,same,None):
                    # Já está na agenda: "Sim" não cria outra agenda para o mesmo trabalho (nada é gravado).
                    from domain import brl
                    return {'message':f"É o mesmo trabalho: {brl(same['amount_cents'])} da {same['source']} já está na agenda de {date[8:10]}/{date[5:7]}. Nada novo foi agendado."}
                ident=uuid.uuid4().hex
                db.execute('INSERT INTO agenda VALUES(?,?,0)',(ident,json.dumps(payload)))
                return self._agenda_takes(db,{'id':ident,'revision':-1},None,payload,same,key)
            entry=uuid.uuid4().hex;payload['entry_id']=entry
            db.execute('INSERT INTO ledger VALUES(?,?,?,?,?,?,?,?,?,?)',(entry,payload['place'],'Trabalho agendado de '+date,payload['agreed_cents'],'scheduled',None,payload['due_on'],None,datetime.now(TZ).isoformat(),key))
            db.execute('INSERT INTO job_dates VALUES(?,?)',(entry,date))
        ident=uuid.uuid4().hex
        db.execute('INSERT INTO agenda VALUES(?,?,0)',(ident,json.dumps(payload)))
        return self._record_change(db,'agenda',ident,None,payload,0,key)
