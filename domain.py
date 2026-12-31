"""Regras e persistência. Sem dependências externas e sem chamadas de IA."""
from __future__ import annotations

import calendar
import copy
import hashlib
import json
import logging
import re
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zoneinfo import ZoneInfo
from calculations import calendar_progress, goal_totals, shift_amounts, commission_divisor, income_category, hours_minutes, INCOME_CATEGORIES, undated_month, month_overlaps
import chat_rules
import clients
import earnings
import rei_cadastro
import rei_initiatives
import rei_messages
import rei_names
import rei_state

TZ = ZoneInfo("America/Sao_Paulo")
OPENING_VISIBLE = timedelta(hours=10)  # por quanto tempo a conversa de abertura do dia aparece no chat
DRAFT_IDLE = timedelta(minutes=30)  # rascunho da conversa (lançamento incompleto, passo a passo) parado há mais tempo deixa de valer
CHAT_RESERVATION = timedelta(minutes=2)  # mensagem do chat em processamento em outro processo; a consulta à IA expira em 60 s
DRAFT_LIMIT = 2000  # maior rascunho guardado (caracteres do JSON)
DRAFT_OPTION_CHARS = 40  # Rei 2: rótulo e valor de cada botão guardado no rascunho (asked_options)
DRAFT_TRAIL = 5  # Rei 2: passos guardados para o "voltar"
UNDO_WINDOW = timedelta(seconds=10)  # Desfazer de uma confirmação (o mesmo prazo de Operations._record_change)
# Rei 3 (pedido 5, D2/D3): cartão de cadastro pelo Rei. Campos aceitos no payload e no Corrigir.
WORKPLACE_FIELDS = ("kind", "category", "name", "mode", "amount", "payment_days", "pay_day")
WORKPLACE_EDIT = frozenset(("name", "category", "mode", "amount", "payment_days", "pay_day"))
WORKPLACE_CATEGORIES = ("freelance", "project", "salary")
NAME_CLASH = "Já existe um cadastro chamado “{}”. Cada nome tem um tipo só; use outro nome."
WORKPLACE_IN_USE = "Esse cadastro já está em uso. Ajuste em Empresas e ajustes."
LOG = logging.getLogger("minhas_metas")


def today():
    return datetime.now(TZ).date().isoformat()


def now():
    """Agora, no fuso de São Paulo. Separado para os testes fixarem o horário da abertura do dia."""
    return datetime.now(TZ)


def money(value):
    """Entrada monetária em reais, com ponto ou vírgula decimal."""
    value = str(value).strip().replace("R$", "").replace(" ", "")
    if "," in value:
        value = value.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(?:\.\d{3})+", value):
        value = value.replace(".", "")
    try:
        n = Decimal(value)
        if not n.is_finite() or n <= 0 or n > 10000000:
            raise ValueError("Informe um valor positivo válido.")
        if n != n.quantize(Decimal("0.01")):
            raise ValueError("Use no máximo duas casas decimais.")
        return int(n * 100)
    except (InvalidOperation, TypeError):
        raise ValueError("Não consegui identificar esse valor.") from None


SITUATION = {'received': 'recebido', 'pending': 'a receber', 'scheduled': 'programado'}


class EntryChanged(ValueError):
    """O lançamento do cartão mudou depois da criação do cartão (Rei 2, P7). O servidor responde 409, com o mesmo texto de antes."""

    def __init__(self):
        super().__init__("Este registro mudou em outra ação. Atualize e confira os dados.")


class SameJobQuestion(ValueError):
    """Pergunta do dono (issue #58): já existe lançamento do mesmo cliente para o mesmo dia de trabalho.

    A pergunta traz todos os lançamentos do dia (``candidates``), cada um com o que "Sim" faz com ele (``effect``), e a prova da
    pergunta (``token``), que amarra a resposta ao pedido e ao estado desses lançamentos. A tela reenvia o mesmo pedido com
    ``same_job`` true e ``same_job_entry`` (o lançamento escolhido) ou false (nenhum: trabalho novo), sempre com o ``same_job_token``.
    Resposta sem a prova, ou dada sobre lançamentos que mudaram depois da pergunta (outro aparelho), refaz a pergunta (``stale``).
    """

    def __init__(self, candidates, source, work_on, token, stale=False, effect=None):
        rows = []
        for entry in candidates:
            # Um trabalho com restante (recebimento parcial, diferença das horas) aparece uma vez, com o total e a situação de cada parte.
            rows.append({'entry_id': entry['id'], 'amount_cents': entry.get('_family_total', entry['amount_cents']), 'source': entry['source'], 'label': entry['label'],
                         'status': entry['status'], 'due_on': entry['due_on'], 'received_on': entry['received_on'],
                         'situation': entry.get('_situation') or SITUATION.get(entry['status'], entry['status']), 'effect': effect(entry) if effect else ''})
        first = rows[0]
        # Campos do primeiro lançamento no topo: compatibilidade com quem lê a pergunta de um lançamento só.
        self.question = {**first, 'work_on': work_on, 'candidates': rows, 'token': token, 'stale': stale}
        day = f"{work_on[8:10]}/{work_on[5:7]}"
        ask = (f"Já existe {brl(first['amount_cents'])} da {first['source']} para {day}. É o mesmo trabalho?" if len(rows) == 1 else
               f"Já existem {len(rows)} lançamentos da {first['source']} para {day}. Algum deles é o mesmo trabalho?")
        if stale:
            ask = "Os lançamentos desse dia mudaram depois da pergunta (outra ação ou outro aparelho), e nada foi gravado. Confira de novo: " + ask
        super().__init__(ask)


class _SameTransaction:
    """Conexão já dentro de uma transação (``BEGIN IMMEDIATE`` de quem chama): os ``BEGIN`` internos viram parte dela e o
    ``commit`` fica para o fim. Mesma ideia de ``server._NestedTransaction``, para um método do Store montar o retrato (que abre a
    própria conexão) dentro da transação de escrita que vai usá-lo."""

    def __init__(self, db):
        self._db = db

    def execute(self, sql, *args):
        if sql.strip().upper().startswith("BEGIN"):
            return None
        return self._db.execute(sql, *args)

    def commit(self):
        """A transação de fora confirma no fim."""

    def __getattr__(self, name):
        return getattr(self._db, name)


def brl(cents):
    return "R$ " + f"{cents / 100:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


def iso_day(value):
    try:
        return date.fromisoformat(str(value)).isoformat()
    except (TypeError, ValueError):
        raise ValueError("Informe uma data válida.") from None


def local_time(day, time):
    iso_day(day)
    try:
        return datetime.fromisoformat(f"{day}T{time}").replace(tzinfo=TZ)
    except (TypeError, ValueError):
        raise ValueError("Informe um horário válido, como 18:10.") from None


from operations import ActionValidationError, Operations, place_key
from monthly_goals import MonthlyGoals, monthly_state
from general_goals import GeneralGoals, GeneralGoalError, general_state, goal_list, current_goal


class Store(Operations, MonthlyGoals, GeneralGoals, earnings.Earnings):
    def __init__(self, folder, config):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.db_path = self.folder / "metas.sqlite3"
        self.config = config
        with self.connection() as db:
            # Base que já existia antes desta abertura: a migração de clientes precisa de backup antes de mudar algo.
            existed = clients.table_exists(db, "workplaces")
            db.executescript("""
            CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS ledger(
              id TEXT PRIMARY KEY, source TEXT NOT NULL, label TEXT NOT NULL,
              amount_cents INTEGER NOT NULL CHECK(amount_cents>0),
              status TEXT NOT NULL CHECK(status IN ('scheduled','pending','received')),
              received_on TEXT, due_on TEXT, shift_id TEXT UNIQUE,
              created_at TEXT NOT NULL, request_key TEXT UNIQUE NOT NULL
            );
            CREATE TABLE IF NOT EXISTS shifts(
              id TEXT PRIMARY KEY, started_at TEXT NOT NULL, ended_at TEXT,
              status TEXT NOT NULL CHECK(status IN ('open','closed')),
              workplace_id TEXT NOT NULL DEFAULT 'rt166', source TEXT NOT NULL DEFAULT 'RT166',
              rate_cents INTEGER NOT NULL DEFAULT 2200, fixed_cents INTEGER NOT NULL DEFAULT 0,
              commission_divisor INTEGER, expected_end_at TEXT
            );
            CREATE TABLE IF NOT EXISTS workplaces(
              id TEXT PRIMARY KEY, name TEXT UNIQUE NOT NULL,
              mode TEXT NOT NULL CHECK(mode IN ('hourly','fixed')),
              amount_cents INTEGER NOT NULL CHECK(amount_cents>=0), commission_divisor INTEGER,
              category TEXT NOT NULL DEFAULT 'freelance' CHECK(category IN ('freelance','project'))
            );
            CREATE UNIQUE INDEX IF NOT EXISTS one_open_shift ON shifts(status) WHERE status='open';
            CREATE TABLE IF NOT EXISTS tickets(
              id TEXT PRIMARY KEY, shift_id TEXT NOT NULL REFERENCES shifts(id),
              total_cents INTEGER NOT NULL CHECK(total_cents>0), ticket_ref TEXT,
              photo_ids TEXT NOT NULL, created_at TEXT NOT NULL,
              UNIQUE(shift_id,ticket_ref)
            );
            CREATE TABLE IF NOT EXISTS photos(
              id TEXT PRIMARY KEY, sha256 TEXT UNIQUE NOT NULL, filename TEXT NOT NULL,
              mime TEXT NOT NULL, created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS proposals(
              id TEXT PRIMARY KEY, payload TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
              created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS messages(
              id INTEGER PRIMARY KEY AUTOINCREMENT, role TEXT NOT NULL, text TEXT NOT NULL,
              photo_ids TEXT NOT NULL, proposal_id TEXT, created_at TEXT NOT NULL,
              request_key TEXT UNIQUE
            );
            CREATE TABLE IF NOT EXISTS payment_checks(
              id TEXT PRIMARY KEY, entry_id TEXT NOT NULL REFERENCES ledger(id),
              checked_on TEXT NOT NULL, received INTEGER NOT NULL CHECK(received IN (0,1))
            );
            CREATE TABLE IF NOT EXISTS job_dates(entry_id TEXT PRIMARY KEY REFERENCES ledger(id),work_on TEXT NOT NULL);
            """)
        # Antes de qualquer outra gravação: backup, coluna de tipo do cliente e tabela de condições (ver clients.migrate).
        clients.migrate(self, existed)
        # Issue #29: serviço e duração dos lançamentos novos e acordo por cliente, também com backup antes (ver earnings.migrate).
        earnings.migrate(self, existed)
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            # Colunas sempre nomeadas: a tabela pode ter colunas a mais conforme a idade da base.
            db.execute("INSERT OR IGNORE INTO workplaces(id,name,mode,amount_cents,commission_divisor) VALUES('rt166','RT166','hourly',2200,11)")
            db.execute("INSERT OR IGNORE INTO workplaces(id,name,mode,amount_cents,commission_divisor) VALUES('aplus','A+ Gastronomia','fixed',0,NULL)")
            if not db.execute("SELECT value FROM meta WHERE key='seeded'").fetchone():
                for i, row in enumerate(config["seed"]):
                    db.execute("INSERT INTO ledger VALUES(?,?,?,?,?,?,?,?,?,?)", (
                        uuid.uuid4().hex, row["source"], row["label"], row["amount_cents"],
                        row["status"], row["received_on"], row["due_on"], None,
                        datetime.now(TZ).isoformat(), f"seed:{i}"
                    ))
                db.execute("INSERT INTO meta VALUES('seeded','1')")
            db.commit()
        self.init_operations()
        self.db_path.chmod(0o600)

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.db_path, timeout=15)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def shift_summary(self, db, shift, now=None):
        shift = dict(shift)
        tickets = [dict(r) for r in db.execute("SELECT * FROM tickets WHERE shift_id=? AND id NOT IN (SELECT ticket_id FROM ticket_cancellations) ORDER BY created_at", (shift["id"],))]
        total = sum(r["total_cents"] for r in tickets)
        settlement = db.execute('SELECT total_cents FROM shift_settlements WHERE shift_id=?',(shift['id'],)).fetchone()
        if settlement: total=settlement['total_cents']
        divisor = shift["commission_divisor"]
        started = datetime.fromisoformat(shift["started_at"])
        ended = datetime.fromisoformat(shift["ended_at"]) if shift["ended_at"] else (now or datetime.now(TZ))
        minutes = max(0, int((ended - started).total_seconds() // 60))
        amounts = shift_amounts(minutes, shift["rate_cents"], shift["fixed_cents"], total, divisor)
        expected = datetime.fromisoformat(shift["expected_end_at"]) if shift["expected_end_at"] else None
        projected_minutes = max(0, int((expected - started).total_seconds() // 60)) if expected else None
        projected_total = shift_amounts(projected_minutes, shift["rate_cents"], shift["fixed_cents"], total, divisor)["total_cents"] if projected_minutes is not None else None
        return {**dict(shift), "tickets": tickets, "sales_cents": total, **amounts, "minutes": minutes,
                "projected_total_cents": projected_total}

    def snapshot(self, day=None):
        day = iso_day(day or today())
        month = day[:7]
        last = calendar.monthrange(int(day[:4]), int(day[5:7]))[1]
        month_end = f"{month}-{last:02}"
        # Rei 2: o instante do retrato (generated_at) é gravado ANTES do primeiro SELECT, e o retrato inteiro é lido numa única
        # transação de leitura. Um GET lento que começou antes de uma escrita nunca ganha um generated_at mais novo que ela.
        moment = now()
        with self.connection() as db:
            db.execute("BEGIN")
            ledger = [dict(r) for r in db.execute("SELECT * FROM ledger ORDER BY created_at DESC,id")]
            dates = {r["entry_id"]: r["work_on"] for r in db.execute("SELECT * FROM job_dates")}
            shift_dates = {r["id"]: r["started_at"][:10] for r in db.execute("SELECT id,started_at FROM shifts")}
            versions = {r["entry_id"]:dict(r) for r in db.execute("SELECT * FROM entry_versions")}
            # Última ação registrada em cada lançamento (criar, receber, editar, cancelar): é o que "o último" quer dizer no chat.
            changed = {r["entity_id"]: r["at"] for r in db.execute("SELECT entity_id,MAX(created_at) AS at FROM action_events WHERE entity='ledger' AND undone=0 GROUP BY entity_id")}
            categories = {r['key'].split(':',1)[1]:r['value'] for r in db.execute("SELECT key,value FROM meta WHERE key LIKE 'income_category:%'")}
            notes = {r['entry_id']:r['notes'] for r in db.execute('SELECT * FROM entry_notes')} if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='entry_notes'").fetchone() else {}
            # awaiting_shift: concluída só pelo pagamento antecipado; a tela continua oferecendo o turno desse trabalho.
            schedule = [{**json.loads(r["payload"]),"id":r["id"],"revision":r["revision"],"awaiting_shift":self._paid_before_work(db,r["id"],json.loads(r["payload"]))} for r in db.execute("SELECT * FROM agenda").fetchall()]
            # pay_mode (issue #45): a forma com que o trabalho foi lançado. A tela decide turno e "Aguardando recebimento" por ela, não pelo cadastro atual.
            for job in schedule:
                job["pay_mode"] = self._job_pay_mode(db, job)
                if job["awaiting_shift"] and job.get("entry_id"):
                    # Pago em parte antes do trabalho: o que ainda falta do mesmo trabalho (restante do parcial), para a agenda não dizer
                    # "Recebido antes do trabalho" com valor ainda a receber.
                    rest = [self._effective_entry(db, r) for r in db.execute("SELECT * FROM ledger WHERE id IN (%s)" % ",".join("?" * len(f)), tuple(f)).fetchall()] \
                        if (f := self._family(db, [job["entry_id"]]) - {job["entry_id"]}) else []
                    rest = [r for r in rest if r["status"] in ("pending", "scheduled")]
                    if rest:
                        job["rest_cents"] = sum(r["amount_cents"] for r in rest)
                        job["rest_due_on"] = min((r["due_on"] for r in rest if r["due_on"]), default=None)
            proposal_versions={r['proposal_id']:r['revision'] for r in db.execute('SELECT * FROM proposal_versions')}
            pending_proposals = [{**json.loads(r["payload"]),"id":r["id"],"status":r["status"],"revision":proposal_versions.get(r['id'],0)} for r in db.execute("SELECT * FROM proposals WHERE status='pending'")]
            seed_rows = {f"seed:{i}": row for i, row in enumerate(self.config["seed"])}
            shift_rows = {r["id"]: dict(r) for r in db.execute("SELECT * FROM shifts")}
            # Issue #29: serviço ou projeto, duração conhecida e cliente de cada lançamento; acordo de cada cliente.
            details, terms, agreements = earnings.read_extras(db)
            for row in ledger:
                row['income_category'] = income_category({**row,**({'income_category':categories[row['id']]} if row['id'] in categories else {})})
                seed = seed_rows.get(row["request_key"], {})
                if row.get("shift_id") in shift_rows:
                    summary = self.shift_summary(db, shift_rows[row["shift_id"]])
                    row["shift_detail"] = {"workplace_id": shift_rows[row["shift_id"]]["workplace_id"], "minutes": summary["minutes"], "started_at": summary["started_at"], "ended_at": summary["ended_at"], "rate_cents": summary["rate_cents"], "fixed_cents": summary["fixed_cents"], "total_cents": summary["total_cents"], "commission_divisor": summary["commission_divisor"], "hourly_cents": summary["hourly_cents"], "commission_cents": summary["commission_cents"], "sales_cents": summary["sales_cents"], "tickets": [{"id": t["id"], "created_at": t["created_at"], "total_cents": t["total_cents"]} for t in summary["tickets"]]}
                row["work_on"] = dates.get(row["id"]) or shift_dates.get(row["shift_id"]) or seed.get("work_on")
                version = versions.get(row["id"], {})
                row["revision"] = version.get("revision", 0)
                row["changed_at"] = max(changed.get(row["id"]) or "", row["created_at"] or "")
                row['notes'] = notes.get(row['id'],'')
                row["status"] = version.get("status_override") or row["status"]
                row["received_date_exact"] = bool(version["exact_date"]) if version.get("exact_date") is not None else not (seed.get("status") == "received")
                earnings.enrich_entry(row, details, terms)
            # Trabalho de cada lançamento (``job``): os ligados pelo restante (partial_of) e pela conta de um turno (shift_id, shift_extra,
            # shift_base) são um trabalho só. O chat conta trabalhos (não lançamentos) e mostra o total do trabalho.
            parent = {row["id"]: row["id"] for row in ledger}
            def root(ident):
                while parent.get(ident, ident) != ident:
                    parent[ident] = parent.get(parent[ident], parent[ident]); ident = parent[ident]
                return ident
            def join(a_id, b_id):
                if a_id in parent and b_id in parent: parent[root(a_id)] = root(b_id)
            by_shift = {}
            for row in ledger:
                if row.get("shift_id"): by_shift.setdefault(row["shift_id"], []).append(row["id"])
            for r in db.execute("SELECT key,value FROM meta WHERE key LIKE 'partial_of:%' OR key LIKE 'shift_extra:%' OR key LIKE 'shift_base:%'"):
                kind, ident = r["key"].split(":", 1)
                if kind == "partial_of": join(ident, r["value"])
                elif kind == "shift_extra": by_shift.setdefault(r["value"], []).append(ident)
                else: by_shift.setdefault(ident, []).append(r["value"])
            for members in by_shift.values():
                for other in members[1:]: join(other, members[0])
            for row in ledger:
                row["job"] = root(row["id"])
            # Trabalho sem turno com recebimento parcial ou horas registradas (marca partial_value:): o recebido cancelado volta a receber
            # (decisão 12, ver Operations._restore_partial). O cartão de cancelamento do chat usa isto para não dizer "sai das metas".
            marked = {root(r["key"][len("partial_value:"):]) for r in db.execute("SELECT key FROM meta WHERE key LIKE 'partial_value:%'") if r["key"][len("partial_value:"):] in parent}
            # Horas registradas com "Sim", com ou sem diferença (hours_measure com valor): o mesmo critério do servidor (_hours_mark).
            for r in db.execute("SELECT value FROM meta WHERE key LIKE 'hours_measure:%'"):
                try: info = json.loads(r["value"])
                except (TypeError, ValueError): continue
                if isinstance(info, dict) and isinstance(info.get("worth"), int) and info.get("entry") in parent: marked.add(root(info["entry"]))
            for row in ledger:
                row["partial_job"] = row["job"] in marked
            # Issue #29: o tempo e o serviço são do trabalho (o turno, a medida de horas mais recente ou a duração informada), uma vez só.
            earnings.enrich_jobs(ledger, details, terms, earnings.hours_marks(db))
            # Agenda que ainda espera o trabalho mostra o valor e a previsão do lançamento agendado dela: editados ou
            # remarcados pela lista, são esses que valem, e é deles que a edição da agenda parte.
            booked = {row["id"]: row for row in ledger if row["status"] == "scheduled"}
            for job in schedule:
                linked = booked.get(job.get("entry_id"))
                if linked and job.get("state") in ("possible", "confirmed"):
                    job["agreed_cents"], job["due_on"] = linked["amount_cents"], linked["due_on"]
            messages = [dict(r) for r in db.execute("SELECT * FROM messages ORDER BY id DESC LIMIT 50")][::-1]
            # Abertura do dia: aparece por 10 horas e depois deixa de ser exibida. As demais mensagens e os lançamentos não mudam.
            opening = {int(r["key"].split(":", 1)[1]) for r in db.execute("SELECT key FROM meta WHERE key LIKE 'opening_message:%'") if r["key"].split(":", 1)[1].isdigit()}
            expired = moment - OPENING_VISIBLE
            messages = [m for m in messages if m["id"] not in opening or datetime.fromisoformat(m["created_at"]) > expired]
            saved_options = db.execute("SELECT value FROM meta WHERE key='chat_options'").fetchone()
            for msg in messages:
                msg["photo_ids"] = json.loads(msg["photo_ids"])
                msg["proposal"] = None
                if msg["id"] in opening:
                    msg["opening"] = True
                if msg["proposal_id"]:
                    p = db.execute("SELECT * FROM proposals WHERE id=?", (msg["proposal_id"],)).fetchone()
                    if p:
                        msg["proposal"] = {**json.loads(p["payload"]),"id": p["id"], "status": p["status"],"revision":proposal_versions.get(p['id'],0)}
                        note = self._revised_note(msg["proposal"])
                        if note:
                            msg["revised_note"] = note
            opened = db.execute("SELECT * FROM shifts WHERE status='open'").fetchone()
            active = self.shift_summary(db, opened) if opened else None
            # Base ainda não migrada (só a leitura pública abre assim): todo local é freelance, como sempre foi.
            workplaces = [{**dict(r), "category": clients.place_category(r), **earnings.agreement_fields(r, agreements)} for r in db.execute("SELECT * FROM workplaces ORDER BY name")]
            if active:
                # Trabalho da agenda ligado ao turno aberto: a tela usa a previsão do lançamento dele ao encerrar.
                link = db.execute("SELECT agenda_id FROM shift_agenda WHERE shift_id=?", (opened["id"],)).fetchone()
                active["agenda_id"] = link["agenda_id"] if link else None
                # Tipo do contador aberto: projeto por hora ou freelance (local apagado conta como freelance, como sempre).
                active["category"] = next((p["category"] for p in workplaces if p["id"] == active["workplace_id"]), "freelance")
            monthly_goals = {**self.config["monthly_goals"], **{r["key"].split(":",1)[1]:int(r["value"]) for r in db.execute("SELECT key,value FROM meta WHERE key LIKE 'monthly_goal:%'")}}
            cycles = monthly_state(db, self.config, monthly_goals, ledger, day)
            general = general_state(db, self.config, ledger, day)
            period = self._goal_period(db, day)
            start, deadline = period["goal_start"], period["deadline"]
            target = monthly_goals.get(month)
            totals = goal_totals(ledger, day, start, deadline, period["goal_cents"], target)
            # Na mesma transação (antes era uma segunda conexão): o retrato inteiro é de um instante só.
            checked_today = {r["entry_id"] for r in db.execute("SELECT entry_id FROM payment_checks WHERE checked_on=? AND received=0", (day,))}
            due = [r for r in ledger if r["status"] in ("pending","scheduled") and r["due_on"] and r["due_on"] <= day]
            for row in due:
                row["checked_today"] = row["id"] in checked_today
            # Botões de resposta rápida: só valem enquanto a mensagem que os trouxe for a última da conversa e (Rei 2, P5) no dia
            # em que foram gravados; os do passo a passo, só enquanto o rascunho que os trouxe continua valendo.
            try:
                saved_options = json.loads(saved_options["value"]) if saved_options else None
            except ValueError:
                saved_options = None
            current = isinstance(saved_options, dict) and messages and saved_options.get("message_id") == messages[-1]["id"]
            if current and saved_options.get("day") not in (None, day):
                current = False
            if current and saved_options.get("draft_bound") and rei_state.draft_alive(db, moment)[0] is None:
                current = False
            chat_options = saved_options["options"] if current and isinstance(saved_options.get("options"), list) else []
            state = {"date": day, "month": month, "month_end": month_end, "due": due,
                     "workplaces": workplaces, "schedule": schedule, "pending_proposals":pending_proposals,
                     "owner": self.config["owner"], "chat_options": chat_options,
                     **period, **totals, **cycles, **general, "monthly_target_cents": target,
                     "ledger": ledger, "active_shift": active, "messages": messages, "monthly_goals":monthly_goals}
            if chat_options and str(messages[-1].get("request_key") or "").startswith("payday:"):
                # Rei 3 (seção 4.4): os botões da mensagem dos pagamentos do dia valem só enquanto o item deles continua no dia
                # (recebido ou removido, o botão sai; sem item, saem todos). A regra é da S5 (payday_buttons_valid).
                state["chat_options"] = self._clean_options(rei_messages.payday_buttons_valid(state, rei_state.read_reminders(db)))
            elif chat_options and not rei_messages.reminder_buttons_valid(state, rei_state.read_reminders(db)):
                state["chat_options"] = []  # o lembrete do bom dia saiu da tela: os botões dele também
            # Rei 2: version, generated_at, rei e chat_memory, lidos na mesma transação.
            return rei_state.enrich(state, db, moment)

    @staticmethod
    def _revised_note(proposal):
        """P9: cartão que não é do passo a passo (o texto da mensagem não acompanha a edição) e já foi revisado: a nota
        "(revisado: R$ X)" com o valor atual do cartão, só para exibição. ``messages.text`` não muda."""
        if proposal.get("guided") or not proposal.get("revision"):
            return None
        amounts = proposal.get("amounts")
        if not isinstance(amounts, list) or len(amounts) != 1:
            return None
        try:
            return f"(revisado: {brl(money(amounts[0]))})"
        except ValueError:
            return None

    def _goal_period(self, db, day):
        goal = current_goal(goal_list(db, self.config), day)
        return {"goal_id": goal["id"], "goal_cents": goal["goal_cents"], "goal_start": goal["goal_start"],
                "goal_start_estimated": goal["goal_start_estimated"], "deadline": goal["deadline"],
                **calendar_progress(goal["goal_start"], goal["deadline"], day)}

    def goal_period(self, day=None):
        """Período da meta geral vigente em ``day``; metas anteriores ficam no histórico."""
        day = iso_day(day or today())
        with self.connection() as db:
            return self._goal_period(db, day)

    def update_goal_start(self, value, estimated=False):
        start = iso_day(value)
        if not isinstance(estimated, bool):
            raise ValueError("Informe se a data é aproximada.")
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            goals = goal_list(db, self.config)
            goal = current_goal(goals, today())
            if goal["closed"]:
                raise ValueError("Esta meta já foi encerrada. O período dela permanece no histórico.")
            if start > min(today(), goal["deadline"]):
                raise ValueError("O início precisa ser uma data até hoje e anterior ao prazo final.")
            if goal["id"] != "base":
                raise ValueError("O início desta meta é o dia seguinte ao prazo da anterior e não pode ser alterado, para nenhum recebimento ficar fora das metas.")
            # Mesmo cuidado de encurtar o prazo, do lado do início: adiar o início não pode deixar uma meta
            # mensal já cadastrada (aberta ou encerrada) fora de todo período, onde ela some do painel e
            # não pode mais ser encerrada. Conferido aqui, com o bloqueio de escrita já obtido.
            with_goal = {r["key"].split(":", 1)[1] for r in db.execute("SELECT key FROM meta WHERE key LIKE 'monthly_goal:%'")} | set(self.config["monthly_goals"])
            outside = sorted(m for m in with_goal if goal["goal_start"][:7] <= m < start[:7])
            if outside:
                raise ValueError("Há meta mensal cadastrada para %s/%s, antes do novo início. Mantenha o início até esse mês." % (outside[0][5:], outside[0][:4]))
            for key, value in (("goal_start", start), ("goal_start_estimated", str(estimated).lower())):
                db.execute("INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))
        return self.goal_period()

    def report(self, filters=None, day=None):
        filters = filters or {}
        state = self.snapshot(day)
        start = iso_day(filters.get("from") or state["goal_start"])
        end = iso_day(filters.get("to") or state["deadline"])
        if start > end:
            raise ValueError("A data inicial precisa ser anterior ou igual à data final.")
        basis = filters.get("basis", "payment")
        status = filters.get("status", "all")
        source = str(filters.get("source") or "")
        category = filters.get('income_category') or ''
        if category and category not in INCOME_CATEGORIES:
            raise ValueError('Escolha um tipo de renda válido.')
        sources = sorted({r["source"] for r in state["ledger"]} | {r["name"] for r in state["workplaces"]}, key=str.casefold)
        if basis not in ("payment", "work") or status not in ("all", "received", "pending", "scheduled", "cancelled"):
            raise ValueError("Escolha uma opção válida para o filtro.")
        if source and source not in sources:
            raise ValueError("Empresa não encontrada. Escolha uma das empresas cadastradas.")
        include_unknown = filters.get("include_undated", start == state["goal_start"] and end == state["deadline"])
        if not isinstance(include_unknown, bool):
            raise ValueError("Informe se deseja incluir valores sem data exata.")
        selected, unknown, no_month = [], [], []
        for row in state["ledger"]:
            if category and row['income_category'] != category:
                continue
            if source and row["source"] != source or status != "all" and row["status"] != status:
                continue
            was_received = row["status"] == "received" or row["status"] == "cancelled" and bool(row["received_on"])
            when = row["work_on"] if basis == "work" else row["received_on"] if was_received and row["received_date_exact"] else row["due_on"] if not was_received else None
            item = {**row, "report_date": when}
            if when is None:
                # Regra do dono (#59): valor sem dia exato entra no período pelo mês dele (calculations.undated_month, para
                # as duas datas). Mês de outro período não conta; sem mês nenhum, não entra em período nenhum e é avisado.
                known_month = undated_month(row, basis, was_received)
                if not known_month:
                    no_month.append(item)
                    continue
                if not month_overlaps(known_month, start, end):
                    continue
                unknown.append(item)
                if include_unknown:
                    selected.append(item)
            elif start <= when <= end:
                selected.append(item)
        selected.sort(key=lambda row: (row["report_date"] is not None, row["report_date"] or "", row["created_at"]), reverse=True)

        def totals(rows):
            result = {f"{s}_cents": sum(r["amount_cents"] for r in rows if r["status"] == s) for s in ("received", "pending", "scheduled")}
            result.update(mapped_cents=sum(r["amount_cents"] for r in rows if r["status"] != "cancelled"), count=len(rows),
                          active_count=sum(1 for r in rows if r["status"] != "cancelled"),
                          undated_cents=sum(r["amount_cents"] for r in rows if r["report_date"] is None and r["status"] != "cancelled"))
            return result

        companies = [{"source": company, **totals([r for r in selected if r["source"] == company])} for company in sources if any(r["source"] == company for r in selected)]
        companies.sort(key=lambda row: (-row["received_cents"], -row["mapped_cents"], row["source"]))
        return {"filters": {"from": start, "to": end, "basis": basis, "status": status, "source": source, "income_category":category, "include_undated": include_unknown},
                "sources": sources, "totals": totals(selected), "undated": totals(unknown), "no_month": totals(no_month), "companies": companies, "rows": selected}

    def message(self, role, text, photo_ids=None, proposal_id=None, request_key=None):
        """Grava uma mensagem da conversa. Devolve o id dela, ou None quando a chave já existia e nada foi gravado."""
        with self.connection() as db:
            done = db.execute("INSERT OR IGNORE INTO messages(role,text,photo_ids,proposal_id,created_at,request_key) VALUES(?,?,?,?,?,?)",
                              (role, text, json.dumps(photo_ids or []), proposal_id, now().isoformat(), request_key))
            return done.lastrowid if done.rowcount else None

    def reserve_chat_request(self, key):
        """Reserva a chave de uma mensagem do chat no banco, antes de processá-la.

        Devolve "done" quando a mensagem já foi gravada, "busy" quando outro processo está com ela agora e
        "reserved" quando esta requisição pode processar. A trava em memória da rota vale só dentro de um processo;
        com vários processos, o reenvio da mesma mensagem passava pelos dois e gerava dois cartões.
        Uma reserva mais velha que CHAT_RESERVATION (processo que morreu no meio) deixa de valer.
        """
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            situation = self._chat_request_state(db, key)
            if situation != "free":
                return situation
            db.execute("INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", ("chat_request:" + key, now().isoformat()))
        return "reserved"

    def chat_request_state(self, key):
        """Só consulta, sem reservar: "done", "busy" ou "free". A rota usa antes da trava em memória, para o reenvio de
        uma mensagem ainda em processamento responder na hora em vez de esperar a trava."""
        with self.connection() as db:
            return self._chat_request_state(db, key)

    @staticmethod
    def _chat_request_state(db, key):
        if db.execute("SELECT 1 FROM messages WHERE request_key=?", (key,)).fetchone():
            return "done"
        row = db.execute("SELECT value FROM meta WHERE key=?", ("chat_request:" + key,)).fetchone()
        try:
            busy = bool(row) and now() - datetime.fromisoformat(row["value"]) < CHAT_RESERVATION
        except (ValueError, TypeError):
            busy = False
        return "busy" if busy else "free"

    def release_chat_request(self, key):
        """Devolve a reserva da mensagem, com ou sem sucesso. Gravada, a própria mensagem passa a barrar o reenvio."""
        with self.connection() as db:
            db.execute("DELETE FROM meta WHERE key=?", ("chat_request:" + key,))

    @staticmethod
    def _clean_options(options):
        return [{"label": str(o["label"])[:60], "value": str(o["value"])[:200]} for o in options or []
                if isinstance(o, dict) and o.get("label") and o.get("value")][:8]

    def set_chat_options(self, message_id, options, draft_bound=False):
        """Guarda os botões de resposta rápida da última mensagem do assistente, ou apaga os anteriores quando não há botões.

        Rei 2 (P5): com o dia em que foram gravados (``day``) e se vieram de um rascunho (``draft_bound``): o retrato deixa de
        mostrá-los na virada do dia e quando o rascunho que os trouxe expira ou é descartado."""
        clean = self._clean_options(options)
        with self.connection() as db:
            if not clean or not message_id:
                db.execute("DELETE FROM meta WHERE key='chat_options'")
            else:
                value = {"message_id": message_id, "options": clean, "day": today(), "draft_bound": bool(draft_bound)}
                db.execute("INSERT INTO meta(key,value) VALUES('chat_options',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                           (json.dumps(value, ensure_ascii=False),))

    def mark_opening_messages(self, message_ids):
        """Marca mensagens como parte da abertura do dia: elas deixam de ser exibidas depois de 10 horas."""
        with self.connection() as db:
            for ident in message_ids:
                if ident:
                    db.execute("INSERT OR IGNORE INTO meta(key,value) VALUES(?,'1')", (f"opening_message:{int(ident)}",))

    @staticmethod
    def _day_opened(db, day):
        row = db.execute("SELECT value FROM meta WHERE key='day_opening'").fetchone()
        try:
            saved = json.loads(row["value"]) if row else None
        except ValueError:
            saved = None
        return isinstance(saved, dict) and saved.get("date") == day

    def open_day(self, compose):
        """Primeiro acesso do dia desta conta, pela data de São Paulo: grava a conversa de abertura uma única vez.

        ``compose(retrato, hora)`` devolve ``{"greeting", "reply", "options"}``. Quem chega depois no mesmo dia (outro aparelho,
        outra aba) recebe ``first: False`` e nada é gravado de novo.

        Rei 3 (D7, seção 4.2 do contrato): primeiro acesso a partir das 19h, com pagamento de hoje e Lembretes em 'all': logo depois
        do bom dia, na mesma transação, entra a mensagem dos pagamentos do horário 19, com a marca ``rei_payday:base:<dia>:19``. Ela
        leva os botões do bom dia (``carry``), e os botões guardados passam a ser os dela. A resposta ganha ``payday``.
        """
        day, moment = today(), now()
        with self.connection() as db:
            if self._day_opened(db, day):
                return {"first": False}
        state = self.snapshot(day)
        opening = compose(state, moment.hour)
        options = self._clean_options(opening.get("options"))
        payday = self._opening_payday(state, moment, self.rei_reminders(), options)
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            if self._day_opened(db, day):
                return {"first": False}
            key = "day-open:" + day
            db.execute("INSERT OR IGNORE INTO messages(role,text,photo_ids,proposal_id,created_at,request_key) VALUES('assistant',?,'[]',NULL,?,?)",
                       (str(opening["reply"])[:400], moment.isoformat(), key))
            ident = db.execute("SELECT id FROM messages WHERE request_key=?", (key,)).fetchone()["id"]
            db.execute("INSERT OR IGNORE INTO meta(key,value) VALUES(?,'1')", (f"opening_message:{ident}",))
            for name, value in (("day_opening", {"date": day, "at": moment.isoformat(), "message_id": ident}),
                                ("chat_options", {"message_id": ident, "options": options, "day": day, "draft_bound": False})):
                db.execute("INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (name, json.dumps(value, ensure_ascii=False)))
            # Rei 2 (D4): o bom dia é a iniciativa do dia. Marca autorizada, só acréscimo (INSERT OR IGNORE), na mesma transação.
            initiative = opening.get("initiative") if isinstance(opening.get("initiative"), dict) else {}
            reminder = initiative.get("reminder_kind") if initiative.get("reminder_kind") in rei_state.REMINDER_KINDS else None
            mark = {"kind": "opening", "message_id": ident, "reminder_kind": reminder, "at": moment.isoformat()}
            if reminder == "idle_place" and isinstance(initiative.get("place_key"), str) and initiative["place_key"]:
                # Rei 3 (A7, seção 5.2): o local sugerido fica na marca, para não ser sugerido de novo nos 7 dias seguintes.
                mark["place_key"] = place_key(initiative["place_key"])
            db.execute("INSERT OR IGNORE INTO meta(key,value) VALUES(?,?)", (rei_state.INITIATIVE_PREFIX + day, json.dumps(mark, ensure_ascii=False)))
            later = self._write_payday(db, day, "19", payday, moment) if payday else None
        opened = {"first": True, "greeting": str(opening.get("greeting") or ""), "text": str(opening["reply"])[:400], "options": options}
        if later:
            opened["payday"] = later
        return opened

    @staticmethod
    def _opening_payday(state, moment, reminders, carry):
        """Mensagem dos pagamentos do horário 19 no primeiro acesso a partir das 19h (D7), ou None. Quem decide o horário é
        ``rei_initiatives.payday_schedule`` (``after_last``, seção 4.2), e o texto e os botões, ``rei_messages.compose_payday``."""
        if reminders != "all":
            return None
        # D14: só o que já era a receber de hoje às 19:00; o lançado depois das 19h fica para o bom dia seguinte (vencido).
        items = rei_initiatives.payday_items(state, at=rei_initiatives.slot_at(state["date"], "19")) or []
        schedule = rei_initiatives.payday_schedule(state["date"], moment, moment, frozenset(), bool(items), reminders, bool(items))
        if not items or not isinstance(schedule, dict) or not schedule.get("after_last"):
            return None
        composed = rei_messages.compose_payday(state, "19", carry or None)
        return composed if isinstance(composed, dict) and str(composed.get("reply") or "").strip() else None

    def _write_payday(self, db, day, slot, composed, moment):
        """Grava, dentro da transação de quem chama, a mensagem dos pagamentos do dia (``request_key`` ``payday:<dia>:<HH>``), a
        marca ``rei_payday:base:<dia>:<HH>`` (D1, só acréscimo) e os botões dela. Horário já marcado: nada é gravado (None).
        Devolve ``{"message_id", "text", "options"}``."""
        if slot not in rei_initiatives.PAYDAY_SLOTS or not isinstance(composed, dict) or not str(composed.get("reply") or "").strip():
            return None
        key = rei_state.PAYDAY_PREFIX + day + ":" + slot
        if db.execute("SELECT 1 FROM meta WHERE key=?", (key,)).fetchone():
            return None
        text = str(composed["reply"])[:400]
        done = db.execute("INSERT OR IGNORE INTO messages(role,text,photo_ids,proposal_id,created_at,request_key) VALUES('assistant',?,'[]',NULL,?,?)",
                          (text, moment.isoformat(), f"payday:{day}:{slot}"))
        if not done.rowcount:
            return None
        ident = done.lastrowid
        options = self._clean_options(composed.get("options"))
        entries = [str(e) for e in composed.get("entry_ids") or [] if isinstance(e, str)]
        db.execute("INSERT OR IGNORE INTO meta(key,value) VALUES(?,?)", (key, json.dumps(
            {"message_id": ident, "entry_ids": entries, "at": moment.isoformat(), "seen_at": None, "user": None}, ensure_ascii=False)))
        value = {"message_id": ident, "options": options, "day": day, "draft_bound": False}
        if options:
            db.execute("INSERT INTO meta(key,value) VALUES('chat_options',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                       (json.dumps(value, ensure_ascii=False),))
        else:
            db.execute("DELETE FROM meta WHERE key='chat_options'")
        return {"message_id": ident, "text": text, "options": options}

    def _within(self, db):
        """Cópia do Store cujos métodos usam a conexão ``db``, já dentro de uma transação de escrita (``_SameTransaction``)."""
        shared = _SameTransaction(db)

        @contextmanager
        def same_connection():
            yield shared

        twin = copy.copy(self)
        twin.connection = same_connection
        return twin

    def rei_payday(self, request_key):
        """``POST /api/rei-payday`` (pedido 6, seções 4.2 e 4.3): grava a mensagem do horário devido, uma vez por dia e horário.

        Tudo numa transação ``BEGIN IMMEDIATE``: o retrato que decide e a gravação são do mesmo instante, e duas chamadas ao mesmo
        tempo gravam uma mensagem e uma marca. Não interrompe: com rascunho vivo, cartão do Rei esperando resposta ou mensagem da
        pessoa há menos de 2 minutos, nada é gravado e a resposta traz ``retry_at``. Fora do horário, sem item ou com "Sem
        lembretes", nada é gravado. ``request_key`` é obrigatória e não é gravada."""
        self._rei_request_key(request_key)
        day, moment = today(), now()
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            state = self._within(db).snapshot(day)
            payday = state["rei"]["payday"]
            if not payday.get("due") or payday.get("slot") not in rei_initiatives.PAYDAY_SLOTS:
                return {"created": False}
            if self._payday_waits(state, moment):
                return {"created": False, "retry_at": (moment + rei_state.PAYDAY_QUIET).isoformat()}
            messages, initiative = state["messages"], state["rei"].get("initiative")
            # carry (4.4): a última mensagem é o bom dia de hoje e os botões dele ainda valem (o retrato já tirou os que não valem).
            carry = state["chat_options"] if messages and initiative and messages[-1]["id"] == initiative.get("message_id") and state["chat_options"] else None
            written = self._write_payday(db, day, payday["slot"], rei_messages.compose_payday(state, payday["slot"], carry), moment)
        return {"created": True, "message_id": written["message_id"]} if written else {"created": False}

    @staticmethod
    def _payday_waits(state, moment):
        """A mensagem dos pagamentos esperaria a conversa (C4, seção 4.3): rascunho vivo, cartão pendente na última mensagem do Rei
        ou mensagem da pessoa há menos de 2 minutos."""
        rei = state["rei"]
        if rei["draft"]["active"]:
            return True
        said = [m for m in state["messages"] if m.get("role") == "assistant" and not rei_state.panel_message(m)]
        if said and any(item["kind"] == "card" and item["message_id"] == said[-1]["id"] for item in rei["waiting"]["items"]):
            return True
        person = [m for m in state["messages"] if m.get("role") == "user"]
        if person:
            try:
                return moment - datetime.fromisoformat(person[-1]["created_at"]) < rei_state.PAYDAY_QUIET
            except (TypeError, ValueError):
                return False
        return False

    def recent_place_keys(self, day=None, days=7):
        """Locais sugeridos pelo bom dia (A7, ``place_key`` das marcas ``rei_initiative:*``) nos ``days`` dias antes de ``day``."""
        day = date.fromisoformat(iso_day(day or today()))
        first = (day - timedelta(days=days)).isoformat()
        keys = set()
        with self.connection() as db:
            for suffix, value in rei_state.prefixed(db, rei_state.INITIATIVE_PREFIX):
                if first <= suffix < day.isoformat() and isinstance(value, dict) and isinstance(value.get("place_key"), str):
                    keys.add(value["place_key"])
        return tuple(sorted(keys))

    def last_question_id(self):
        """Id da última mensagem do Rei, sem as mensagens de sistema das ações do painel (P6)."""
        with self.connection() as db:
            return rei_state.last_question_id(db)

    def version(self, day=None):
        """``version`` de ``/api/version``: só agregados, sem montar o retrato (o mesmo cálculo do ``/api/state``)."""
        day = iso_day(day or today())
        with self.connection() as db:
            db.execute("BEGIN")
            return rei_state.compute_version(db, day)

    def rei_reminders(self):
        """Lembretes do Rei (D3): 'all' (sem a chave) ou 'off' ('opening_only', antigo, é lido como 'off')."""
        with self.connection() as db:
            return rei_state.read_reminders(db)

    def set_rei_reminders(self, value, request_key):
        """Grava ``rei_reminders`` (D3, chave autorizada): só essa chave, por upsert. Valor fora da lista: recusa."""
        self._rei_request_key(request_key)
        if value not in rei_state.REMINDERS:
            raise ValueError("Escolha Todos ou Sem lembretes.")
        with self.connection() as db:
            db.execute("INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (rei_state.REMINDERS_KEY, value))
        return {"ok": True}

    @staticmethod
    def _rei_request_key(request_key):
        if not isinstance(request_key, str) or not 1 <= len(request_key) <= 100:
            raise ValueError("Atualize a página e tente de novo.")

    def rei_seen(self, kind, request_key, message_id=None, month=None):
        """O Rei foi visto (Rei 2). Idempotente: repetir dá o mesmo resultado.

        - ``initiative`` (D2): grava ``seen_at`` na marca ``rei_initiative:<hoje>``, só esse campo e só se ainda não houver. Sem
          bom dia hoje (ou com ``message_id`` de outra mensagem), nada muda.
        - ``missed_month``: ``INSERT OR IGNORE`` de ``rei_missed_shown:<mês>`` com os números que a tela mostrou, vindos do
          retrato oficial (``rei.due.missed_month``). Mês que não está devido agora não grava nada. Nunca mexe na meta.
        """
        self._rei_request_key(request_key)
        if kind == "initiative":
            if message_id is not None and type(message_id) is not int:
                raise ValueError("Mensagem inválida.")
            key = rei_state.INITIATIVE_PREFIX + today()
            with self.connection() as db:
                db.execute("BEGIN IMMEDIATE")
                row = db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
                try:
                    mark = json.loads(row["value"]) if row else None
                except ValueError:
                    mark = None
                if isinstance(mark, dict) and not mark.get("seen_at") and (message_id is None or mark.get("message_id") == message_id):
                    mark["seen_at"] = now().isoformat()
                    db.execute("UPDATE meta SET value=? WHERE key=?", (json.dumps(mark, ensure_ascii=False), key))
            return {"ok": True}
        if kind == "payday":
            # Rei 3 (seção 4.4): a mensagem dos pagamentos do dia foi vista. Só ``seen_at``, só se ainda não houver.
            if type(message_id) is not int:
                raise ValueError("Mensagem inválida.")
            prefix = rei_state.PAYDAY_PREFIX + today() + ":"
            with self.connection() as db:
                db.execute("BEGIN IMMEDIATE")
                for slot, mark in rei_state.prefixed(db, prefix):
                    if isinstance(mark, dict) and mark.get("message_id") == message_id and not mark.get("seen_at"):
                        mark["seen_at"] = now().isoformat()
                        db.execute("UPDATE meta SET value=? WHERE key=?", (json.dumps(mark, ensure_ascii=False), prefix + slot))
            return {"ok": True}
        if kind == "missed_month":
            if not isinstance(month, str) or not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", month):
                raise ValueError("Mês inválido.")
            missed = self.snapshot()["rei"]["due"]["missed_month"]
            if isinstance(missed, dict) and missed.get("month") == month:
                value = {"target_cents": missed.get("target_cents"), "received_cents": missed.get("received_cents"),
                         "source": missed.get("source"), "shown_at": now().isoformat()}
                with self.connection() as db:
                    db.execute("INSERT OR IGNORE INTO meta(key,value) VALUES(?,?)", (rei_state.MISSED_SHOWN_PREFIX + month, json.dumps(value, ensure_ascii=False)))
            return {"ok": True}
        raise ValueError("Tipo de aviso do Rei não reconhecido.")

    @staticmethod
    def _draft_is_stale(db):
        """O rascunho guardado está parado há mais de DRAFT_IDLE (pelo horário da última gravação). Sem horário gravado, ele vale."""
        at = db.execute("SELECT value FROM meta WHERE key='chat_draft_at'").fetchone()
        try:
            return bool(at) and now() - datetime.fromisoformat(at["value"]) > DRAFT_IDLE
        except (ValueError, TypeError):
            return False

    def chat_draft(self):
        """Rascunho da conversa do chat por regras (o que a pessoa já disse de um lançamento incompleto).

        Um rascunho parado há mais de 30 minutos não é devolvido: quem volta ao chat horas depois começa do zero,
        em vez de ter a mensagem nova tratada como resposta de uma pergunta antiga.
        """
        with self.connection() as db:
            row = db.execute("SELECT value FROM meta WHERE key='chat_draft'").fetchone()
            stale = bool(row) and self._draft_is_stale(db)
        try:
            draft = json.loads(row["value"]) if row and not stale else None
        except ValueError:
            return None
        if isinstance(draft, dict) and isinstance(draft.get("asked_options"), list):
            draft["asked_options"] = [{"label": o["label"], "value": o.get("value", o["label"])} for o in draft["asked_options"]
                                      if isinstance(o, dict) and o.get("label")]
        return draft if isinstance(draft, dict) else None

    def drop_stale_chat_draft(self):
        """Apaga o rascunho que expirou por tempo. Devolve True quando havia um, para o chat avisar uma única vez."""
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT value FROM meta WHERE key='chat_draft'").fetchone()
            if not row or not self._draft_is_stale(db):
                return False
            db.execute("DELETE FROM meta WHERE key IN ('chat_draft','chat_draft_at')")
        return True

    def drop_chat_draft(self):
        """Apaga o rascunho, qualquer que seja a idade dele (P6: outra pergunta do Rei veio depois). Devolve True quando havia um."""
        with self.connection() as db:
            return db.execute("DELETE FROM meta WHERE key IN ('chat_draft','chat_draft_at')").rowcount > 0

    @staticmethod
    def _fit_draft(draft):
        """Limites do rascunho (Rei 2, 2.4): ``asked_options`` com até MAX_OPTIONS itens de até 40 caracteres, ``trail`` com até 5
        passos de valor escalar. Se ainda passar de DRAFT_LIMIT, sai primeiro o ``trail`` e depois os ``asked_options``, com
        registro no log (sem o conteúdo), em vez de apagar o rascunho em silêncio. Devolve o texto JSON, ou None se nem assim couber."""
        draft = dict(draft)
        if "asked_options" in draft:
            options = draft["asked_options"] if isinstance(draft["asked_options"], list) else []
            # Botão com valor igual ao rótulo (o caso comum) guarda só o rótulo; chat_draft devolve os dois.
            draft["asked_options"] = [{"label": label, **({} if value == label else {"value": value})}
                                      for label, value in ((str(o.get("label"))[:DRAFT_OPTION_CHARS], str(o.get("value"))[:DRAFT_OPTION_CHARS])
                                                           for o in options if isinstance(o, dict) and o.get("label") and o.get("value"))][:chat_rules.MAX_OPTIONS]
        if "trail" in draft:
            # Só passos de valor escalar curto. Um passo que não cabe interrompe o "voltar" ali: ficam só os passos depois dele,
            # para o "voltar" nunca restaurar um campo e pular outro.
            trail, kept = draft["trail"] if isinstance(draft["trail"], list) else [], []
            for step in trail:
                before = step.get("before") if isinstance(step, dict) else None
                if (not isinstance(step, dict) or not isinstance(step.get("field"), str) or not step["field"] or len(step["field"]) > DRAFT_OPTION_CHARS
                        or not (before is None or isinstance(before, (int, float, bool)) or (isinstance(before, str) and len(before) <= DRAFT_OPTION_CHARS))):
                    kept = []
                    continue
                kept.append({"field": step["field"], "before": before})
            draft["trail"] = kept[-DRAFT_TRAIL:]
        raw = json.dumps(draft, ensure_ascii=False, separators=(",", ":"))
        for cut in ("trail", "asked_options"):
            if len(raw) <= DRAFT_LIMIT:
                break
            if draft.get(cut):
                LOG.warning("Rascunho do chat acima de %s caracteres: %s retirado para caber.", DRAFT_LIMIT, cut)
                draft[cut] = []
                raw = json.dumps(draft, ensure_ascii=False, separators=(",", ":"))
        if len(raw) > DRAFT_LIMIT:
            LOG.warning("Rascunho do chat acima de %s caracteres mesmo sem trail e opções: não foi guardado.", DRAFT_LIMIT)
            return None
        return raw

    def set_chat_draft(self, draft):
        """Guarda ou apaga o rascunho. Ele não entra no snapshot nem nas metas: é só memória da conversa."""
        raw = self._fit_draft(draft) if isinstance(draft, dict) else None
        with self.connection() as db:
            if raw is None:
                db.execute("DELETE FROM meta WHERE key IN ('chat_draft','chat_draft_at')")
            else:
                for key, value in (("chat_draft", raw), ("chat_draft_at", now().isoformat())):
                    db.execute("INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))

    def proposal(self, payload):
        if 'income_category' in payload and payload['income_category'] not in INCOME_CATEGORIES:
            raise ValueError('Escolha Salário, Projeto ou Freelance.')
        if payload.get("kind") not in ("tickets", "ticket_delete", "start", "close", "receive", "payment", "pending", "scheduled", "not_received", "cancel_entry",
                                       "workplace"):
            raise ValueError("Tipo de lançamento não reconhecido.")
        key=payload.get('request_key')
        if key is not None and (not isinstance(key,str) or not 1<=len(key)<=100):
            raise ValueError('Identificador da ação inválido.')
        ident = hashlib.sha256(('manual:'+key).encode()).hexdigest() if key else uuid.uuid4().hex
        # A resposta de "É o mesmo trabalho?" (issue #58) só vale na confirmação, com a prova da pergunta: nunca gravada na proposta.
        payload={k:v for k,v in payload.items() if k not in ('id','status','revision','request_key','same_job','same_job_entry','same_job_token')}
        if payload['kind']=='workplace':
            # Rei 3 (pedido 5): cadastro pelo Rei, sem lançamento. Conferido como o formulário; gravado só no Confirmar.
            payload=self._workplace_payload(payload)
        if 'alias' in payload:
            # Rei 3 (D9): apelido ensinado por [Sim, sempre]. Só é gravado no Confirmar, junto com o lançamento.
            if payload['kind'] not in ('payment','pending','scheduled','receive'): raise ValueError('O apelido só vale junto com um lançamento.')
            payload={**payload,'alias':self._alias_payload(payload['alias'])}
        if payload['kind']=='cancel_entry':
            # Cartão de cancelamento: só identifica o lançamento. Sem valores nem datas editáveis.
            payload={k:payload.get(k) for k in ('kind','entry_id','entry_revision','source','amount_cents','entry_date')}
            if not isinstance(payload['entry_id'],str) or not payload['entry_id'] or type(payload['entry_revision']) is not int:
                raise ValueError("Tipo de lançamento não reconhecido.")
        if 'guided' in payload:
            # Lançamento montado no passo a passo do chat: o cartão mostra só os três botões e o resumo fica na mensagem.
            guided=payload['guided'] is True
            payload={k:v for k,v in payload.items() if k!='guided'}
            if guided: payload['guided']=True
        if payload.get('hours') not in (None, ''):
            # Horas trabalhadas (cliente por hora): conferidas aqui; o valor é calculado na confirmação.
            if payload['kind'] not in ('payment', 'pending', 'scheduled'): raise ValueError('Horas só valem em um lançamento de freelance ou projeto.')
            hours_minutes(payload['hours'])
        self._check_details(payload)
        if 'workplace_change' in payload:
            # Troca da forma de pagamento de um cliente cadastrado, gravada na confirmação junto com o lançamento (issue #45).
            if payload['kind'] not in ('payment','pending','scheduled'): raise ValueError('A forma de pagamento só muda junto com um lançamento de freelance ou projeto.')
            change=self._workplace_change(payload['workplace_change'])
            if change['id']!=payload.get('workplace_id'): raise ValueError('Confira o cliente do lançamento antes de mudar a forma de pagamento.')
            payload={**payload,'workplace_change':change}
        if 'new_workplace' in payload:
            # Cliente novo de freelance ou projeto: só é cadastrado junto com o lançamento, na confirmação.
            place=payload['new_workplace']
            if payload['kind'] not in ('payment','pending','scheduled') or not isinstance(place,dict) or place.get('mode') not in ('hourly','fixed'):
                raise ValueError('Confira como esse local paga: por hora ou valor fixo.')
            raw=str(place.get('amount') or '0').strip()
            cents=0 if raw in ('0','0.00','0,00') else money(raw)
            if place['mode']=='hourly' and not cents: raise ValueError('Informe o valor da hora desse cliente.')
            # Rei 3 (D2): prazo habitual opcional do cliente novo (0 a 365 dias), gravado no acordo dele na confirmação.
            days=earnings._payment_days(place.get('payment_days'))
            payload={**payload,'new_workplace':{'mode':place['mode'],'amount':f'{cents//100}.{cents%100:02d}',**({'payment_days':days} if days is not None else {})}}
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            existing=db.execute('SELECT id,payload FROM proposals WHERE id=?',(ident,)).fetchone()
            if existing:
                previous=json.loads(existing['payload'])
                # O turno aberto que o servidor vinculou às comandas não fazia parte do pedido original.
                filled={'shift_id'} if previous.get('kind')=='tickets' and 'shift_id' not in payload else set()
                # A revisão do lançamento que o servidor gravou no cartão de recebimento (P7) também não.
                if previous.get('kind')=='receive' and 'entry_revision' not in payload: filled.add('entry_revision')
                if set(previous)-filled!=set(payload) or any(previous.get(k)!=v for k,v in payload.items()):
                    raise ValueError('Esta intenção já existe com outros dados. Atualize o painel antes de continuar.')
                return ident
            if payload['kind']=='cancel_entry':
                target=db.execute('SELECT * FROM ledger WHERE id=?',(payload['entry_id'],)).fetchone()
                if not target: raise ValueError('Lançamento não encontrado.')
                if self._effective_entry(db,target)['status']=='cancelled': raise ValueError('Este lançamento está cancelado. Ele continua no histórico.')
            if payload['kind']=='workplace':
                self._workplace_clash(db, payload)
            elif self._registers_place(db, payload):
                self._salary_name_clash(db, payload.get('source'))
            if payload.get("kind")=="tickets" and not payload.get("shift_id"):
                opened=db.execute("SELECT id FROM shifts WHERE status='open'").fetchone()
                if opened: payload={**payload,"shift_id":opened["id"]}
            if payload.get('kind')=='receive' and isinstance(payload.get('entry_id'),str):
                # Rei 2 (P7): o cartão de recebimento guarda a revisão do lançamento na criação, como o de cancelamento. Se a linha
                # mudar depois (editada, recebida ou cancelada pela lista), a confirmação recusa e o cartão aparece como velho.
                if 'entry_revision' in payload and type(payload['entry_revision']) is not int: raise ValueError("Tipo de lançamento não reconhecido.")
                target=db.execute('SELECT * FROM ledger WHERE id=?',(payload['entry_id'],)).fetchone()
                if target and 'entry_revision' not in payload: payload={**payload,'entry_revision':self._effective_entry(db,target)['revision']}
            db.execute("INSERT INTO proposals(id,payload,created_at) VALUES(?,?,?)", (ident, json.dumps(payload), datetime.now(TZ).isoformat()))
        return ident

    def apply(self, proposal_id, edited_amounts=None, expected_revision=None, same_job=None, same_job_entry=None, same_job_token=None):
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            p = db.execute("SELECT * FROM proposals WHERE id=?", (proposal_id,)).fetchone()
            if not p:
                raise ValueError("Lançamento não encontrado.")
            if p["status"] == "applied":
                answered = db.execute("SELECT value FROM meta WHERE key=?", ("same_job_answer:" + proposal_id,)).fetchone()
                if answered and same_job is not None:
                    # Duas abas responderam a mesma pergunta: a segunda fica sabendo qual resposta valeu e o que foi gravado.
                    first = json.loads(answered["value"])
                    said = "é o mesmo trabalho" if first["same_job"] else "é outro trabalho"
                    differs = first["same_job"] != same_job or (same_job and first.get("entry") != same_job_entry)
                    return ((f"Esta pergunta já foi respondida em outra aba ou aparelho (“{said}”); vale essa resposta. " if differs else
                             f"Esta pergunta já foi respondida em outra aba ou aparelho, com a mesma resposta (“{said}”). ") +
                            f"O que foi gravado: {first.get('result') or 'o lançamento'} Nenhum valor foi duplicado.")
                return "Esse lançamento já foi registrado. Nenhum valor foi duplicado."
            if p["status"] != "pending":
                raise ValueError("Esse lançamento foi descartado.")
            revision=db.execute('SELECT revision FROM proposal_versions WHERE proposal_id=?',(proposal_id,)).fetchone()
            revision=revision['revision'] if revision else 0
            if expected_revision is not None and expected_revision!=revision: raise ValueError('Esta proposta foi revisada em outra ação. Atualize e confira antes de confirmar.')
            a = {k: v for k, v in json.loads(p["payload"]).items() if k not in ("same_job", "same_job_entry", "same_job_token")}
            kind = a["kind"]
            if same_job is not None:
                # Resposta da pergunta "É o mesmo trabalho?" (issue #58), dada na confirmação com a prova da pergunta (ver Operations._same_job).
                if not isinstance(same_job, bool): raise ValueError("Responda se é o mesmo trabalho.")
                a = {**a, "same_job": same_job, "same_job_entry": same_job_entry, "same_job_token": same_job_token}
            if a.get("workplace_change"):
                # Mesma transação do lançamento: recusado o lançamento, a forma do cliente fica como estava.
                if a["workplace_change"].get("id") != a.get("workplace_id"): raise ValueError("Confira o cliente do lançamento antes de mudar a forma de pagamento.")
                self._change_workplace(db, a["workplace_change"], "proposal:" + proposal_id)
            opened = db.execute("SELECT * FROM shifts WHERE status='open'").fetchone()
            now = datetime.now(TZ).isoformat()
            day = today() if kind in ("tickets", "ticket_delete") else iso_day(a.get("date") or today())
            if kind == "workplace":
                # Rei 3 (pedido 5): cadastro de freelance, projeto ou salário pelo Rei. Nenhum valor é lançado.
                result = self._apply_workplace(db, a, proposal_id)
            elif kind == "start":
                if opened:
                    raise ValueError("Já existe um turno em andamento. Encerre-o antes de iniciar outro.")
                started = local_time(day, a.get("start_time"))
                # Sem trabalho escolhido não há contador: nenhum local é presumido.
                place = db.execute("SELECT * FROM workplaces WHERE id=?", (a["workplace_id"],)).fetchone() if a.get("workplace_id") else None
                if not place: raise ValueError("Escolha em qual trabalho o contador vai rodar.")
                project = clients.place_category(place) == "project"
                if project and place["mode"] == "fixed": raise ValueError("Projeto de valor fixo é lançado por entrega, sem contador.")
                if project and a.get("agenda_id"): raise ValueError("A agenda é só de freelance. Inicie o contador do projeto sem agenda.")
                # Turno e contador só para trabalho por hora (regra do dono, issue #45): o de valor fixo aguarda o recebimento, pela agenda,
                # pelo botão geral ou pelo chat. Um turno de valor fixo aberto por uma versão anterior continua podendo ser encerrado.
                if place["mode"] == "fixed": raise ValueError(f"{place['name']} é de valor fixo: sem turno, o trabalho aguarda o recebimento. "
                                                              "Para lançar, use “Fazer um registro”. Nada foi iniciado.")
                rate, fixed = place["amount_cents"], 0
                expected = local_time(day, a["expected_end"]) if a.get("expected_end") else None
                if expected and expected <= started: expected += timedelta(days=1)
                if started > datetime.now(TZ) + timedelta(minutes=5):
                    raise ValueError("Esse início ainda está no futuro. Registre quando começar o turno.")
                shift_id=uuid.uuid4().hex
                db.execute("INSERT INTO shifts VALUES(?,?,NULL,'open',?,?,?,?,?,?)", (shift_id, started.isoformat(), place["id"], place["name"], rate, fixed, commission_divisor(place["id"], day, place["commission_divisor"]), expected.isoformat() if expected else None))
                if a.get('agenda_id'):
                    job=db.execute('SELECT payload FROM agenda WHERE id=?',(a['agenda_id'],)).fetchone()
                    job=json.loads(job['payload']) if job else None
                    # Agenda já paga antes do trabalho consta como concluída, mas ainda espera este turno.
                    # Regra única da forma do trabalho (issue #45): lançado com valor fixo, ele aguarda o recebimento, em qualquer dia.
                    if job and self._job_pay_mode(db, job) == 'fixed': raise ValueError("Este trabalho foi lançado com valor fixo e aguarda o recebimento, sem turno. Nada foi iniciado.")
                    if job and job['state']=='worked' and not self._paid_before_work(db,a['agenda_id'],job):
                        done=db.execute('SELECT * FROM ledger WHERE id=?',(job.get('entry_id'),)).fetchone() if job.get('entry_id') else None
                        done=self._effective_entry(db,done) if done else None
                        if done and done['status']!='cancelled':
                            raise ValueError(f"Este trabalho já está registrado ({brl(done['amount_cents'])}, {dict(received='recebido',pending='a receber',scheduled='programado').get(done['status'],done['status'])}). "
                                             "Para registrar o horário, inicie o turno pelo botão geral, sem a agenda: ao encerrar, o painel pergunta se é o mesmo trabalho. Nada foi iniciado.")
                    if not job or not (job['state']=='confirmed' or self._paid_before_work(db,a['agenda_id'],job)) or job.get('workplace_id')!=place['id'] or job['date']!=day:
                        raise ValueError(f"Confira o local e a data: este trabalho é de {job.get('place') if job else 'outro local'} em {(job or {}).get('date','')[8:10]}/{(job or {}).get('date','')[5:7]}. Nada foi iniciado." if job and job['state'] in ('confirmed','worked') else 'Este trabalho da agenda não espera mais um turno. Atualize a página. Nada foi iniciado.')
                    db.execute('INSERT INTO shift_agenda VALUES(?,?)',(shift_id,a['agenda_id']))
                # Lançamentos do cliente e dia que já existiam no início (e o da agenda escolhida): um feito durante o turno é conhecido
                # no encerramento, que pergunta se é o mesmo trabalho e não deixa as horas e a comissão se perderem (issue #58).
                known = [ident for r in self._same_day_entries(db, place['name'], started.date().isoformat()) for ident in r.get('_family', [r['id']])]
                if a.get('agenda_id') and job and job.get('entry_id') and job['entry_id'] not in known: known.append(job['entry_id'])
                db.execute('INSERT INTO meta VALUES(?,?)', ('shift_entries:' + shift_id, json.dumps(known)))
                result = (f"Contador de {place['name']} iniciado às {started:%H:%M}. As horas só entram nas metas, como a receber, ao encerrar." if project else
                          f"Turno na {place['name']} iniciado às {started:%H:%M}. O total só entra nas metas, como a receber, ao encerrar.")
            elif kind == "tickets":
                if a.get("shift_id"):
                    target = db.execute("SELECT * FROM shifts WHERE id=?", (a["shift_id"],)).fetchone()
                    if not target: raise ValueError("Não encontrei o turno dessas comandas.")
                elif opened:
                    target = opened
                else:
                    raise ValueError("Registre primeiro o início do turno para vincular as comandas.")
                if target["workplace_id"] != "rt166":
                    raise ValueError("O cálculo de comissão por comanda é exclusivo da RT166. Neste local, usamos apenas o pagamento combinado.")
                if db.execute("SELECT 1 FROM shift_settlements WHERE shift_id=?", (target["id"],)).fetchone():
                    raise ValueError("Este turno usa um total consolidado no fechamento. Incluir comandas avulsas mudaria o valor a receber; nenhum valor foi alterado.")
                photo_ids = a.get("photo_ids", [])
                if not isinstance(photo_ids, list) or len(photo_ids) > 5 or any(not isinstance(v, str) for v in photo_ids):
                    raise ValueError("Confira os anexos das comandas.")
                if photo_ids:
                    used = {ident for row in db.execute("SELECT photo_ids FROM tickets") for ident in json.loads(row["photo_ids"])}
                    if used.intersection(photo_ids):
                        raise ValueError("Essa foto já teve comandas registradas. Não some os mesmos valores novamente.")
                amounts = edited_amounts if edited_amounts is not None else a.get("amounts", [])
                if not isinstance(amounts, list) or not 1 <= len(amounts) <= 100:
                    raise ValueError("Informe entre 1 e 100 comandas.")
                cents = [money(v) for v in amounts]
                before_commission = self.shift_summary(db, target)["commission_cents"]
                added = []
                times = a.get("ticket_times") or []
                if times and len(times) != len(cents): raise ValueError("Informe um horário para cada comanda.")
                refs = a.get("ticket_refs") or []
                for i, value in enumerate(cents):
                    ref = str(refs[i]).strip()[:100] if i < len(refs) and refs[i] else None
                    if ref and db.execute("SELECT id FROM tickets WHERE shift_id=? AND ticket_ref=?", (target["id"], ref)).fetchone():
                        raise ValueError(f"A comanda {ref} já está nesse turno. Confira a foto antes de repetir.")
                    created_at = now
                    if times:
                        if target["status"] != "closed": raise ValueError("O horário da comanda só pode ser informado em turno já fechado.")
                        start_dt = datetime.fromisoformat(target["started_at"])
                        clock = re.fullmatch(r"([01]?\d|2[0-3])[:h]([0-5]\d)", str(times[i]).strip())
                        if not clock: raise ValueError("Informe o horário de cada comanda como 20:30.")
                        when = start_dt.replace(hour=int(clock[1]), minute=int(clock[2]), second=0, microsecond=0)
                        if when < start_dt: when += timedelta(days=1)
                        created_at = when.isoformat()
                    added.append(uuid.uuid4().hex)
                    db.execute("INSERT INTO tickets VALUES(?,?,?,?,?,?)", (added[-1], target["id"], value, ref, json.dumps(a.get("photo_ids", [])), created_at))
                summary = self.shift_summary(db, target)
                before_total = summary["total_cents"] - (summary["commission_cents"] - before_commission)
                result = f"{len(cents)} {'comanda registrada' if len(cents) == 1 else 'comandas registradas'}. Comissão: {brl(summary['commission_cents'])}. Total estimado do turno: {brl(summary['total_cents'])} (ainda não recebido)."
                if target["status"] == "closed":
                    result = self._ticket_account(db, target, summary, proposal_id, {"added": added}, before_total)
            elif kind == "ticket_delete":
                ticket = db.execute("SELECT * FROM tickets WHERE id=?", (a.get("ticket_id"),)).fetchone()
                if not ticket: raise ValueError("Não encontrei essa comanda. Atualize a tela e tente de novo.")
                target = db.execute("SELECT * FROM shifts WHERE id=?", (ticket["shift_id"],)).fetchone()
                if db.execute('SELECT 1 FROM shift_settlements WHERE shift_id=?',(target['id'],)).fetchone():
                    raise ValueError('Este turno usa um total consolidado. Revise o fechamento antes de cancelar uma comanda; nenhum valor foi alterado.')
                if db.execute('SELECT 1 FROM ticket_cancellations WHERE ticket_id=?',(ticket['id'],)).fetchone():
                    raise ValueError('Esta comanda já foi cancelada. Atualize a tela.')
                before_total = self.shift_summary(db, target)["total_cents"]
                db.execute('INSERT INTO ticket_cancellations VALUES(?,?,?)',(ticket['id'],now,proposal_id))
                summary = self.shift_summary(db, target)
                result = f"Comanda cancelada (o original fica no histórico). Comissão: {brl(summary['commission_cents'])}. Total do turno: {brl(summary['total_cents'])}."
                if target["status"] == "closed":
                    result = self._ticket_account(db, target, summary, proposal_id, {"cancelled": ticket["id"]}, before_total)
            elif kind == "close":
                if not opened:
                    raise ValueError("Não existe um turno aberto para encerrar.")
                ended = local_time(day, a.get("end_time"))
                started = datetime.fromisoformat(opened["started_at"])
                if ended < started and ended.date() == started.date():
                    ended += timedelta(days=1)
                if ended <= started or ended - started > timedelta(hours=36):
                    raise ValueError("Confira as datas e os horários desse turno.")
                if ended > datetime.now(TZ) + timedelta(minutes=5):
                    raise ValueError("A saída informada ainda está no futuro. Use o horário real ao encerrar.")
                has_tickets=db.execute('SELECT 1 FROM tickets WHERE shift_id=? LIMIT 1',(opened['id'],)).fetchone()
                fixed_shift=bool(opened['fixed_cents']) and not opened['rate_cents']
                if a.get('agreed_amount') not in (None,''):
                    # Saída para o turno aberto com o valor combinado errado: não há outra edição de turno em andamento.
                    if not fixed_shift: raise ValueError('Só turnos de valor combinado permitem corrigir o valor ao encerrar.')
                    db.execute('UPDATE shifts SET fixed_cents=? WHERE id=?',(money(a['agreed_amount']),opened['id']))
                if a.get('closed_total') is not None:
                    if opened['workplace_id']!='rt166': raise ValueError('Comandas e comissão são exclusivas da RT166.')
                    raw=str(a['closed_total']).strip()
                    closed_total=0 if raw in ('0','0,00','0.00','') else money(raw)
                    # O diálogo do turno sempre manda o total (campo só de leitura, preenchido com a soma das comandas).
                    # Igual à soma, não há o que consolidar: sem o registro, uma comanda esquecida ainda pode entrar depois.
                    registered=db.execute('SELECT COALESCE(SUM(total_cents),0) FROM tickets WHERE shift_id=? AND id NOT IN (SELECT ticket_id FROM ticket_cancellations)',(opened['id'],)).fetchone()[0]
                    if closed_total!=registered:
                        db.execute('INSERT INTO shift_settlements VALUES(?,?,?,?)',(opened['id'],closed_total,now,proposal_id))
                agenda_before = {r["id"]: (r["payload"], r["revision"]) for r in db.execute("SELECT id,payload,revision FROM agenda").fetchall()}
                db.execute("UPDATE shifts SET ended_at=?,status='closed' WHERE id=?", (ended.isoformat(), opened["id"]))
                closed = db.execute("SELECT * FROM shifts WHERE id=?", (opened["id"],)).fetchone()
                summary = self.shift_summary(db, closed)
                place = db.execute("SELECT * FROM workplaces WHERE id=?", (opened["workplace_id"],)).fetchone()
                # Condições da época: as do turno, mesmo que a forma de pagamento do cliente tenha mudado depois do início.
                terms = {"id": place["id"], "mode": "fixed" if fixed_shift else "hourly", "amount_cents": closed["fixed_cents"] if fixed_shift else closed["rate_cents"]} if place else None
                day_iso = started.date().isoformat()
                question = self._close_effect(db, opened, summary, fixed_shift)
                if place and clients.place_category(place) == "project":
                    # Projeto por hora: as horas viram um lançamento de projeto (fora da meta mensal de freelance). A agenda é só de freelance.
                    # Issue #58: lançamento do mesmo cliente e dia só é reaproveitado com a resposta "é o mesmo trabalho" (vínculo e tempo).
                    found = self._close_candidates(db, summary['source'], day_iso, ended, 'project')
                    existing = self._same_job(db, a, found, summary['source'], self._close_day(found, day_iso, ended),
                                              'proposal:' + proposal_id, question)
                    due = iso_day(a.get('payment_date') or ended.date().isoformat())
                    label = f"Horas de {started:%d/%m} — {summary['minutes']//60}h{summary['minutes']%60:02}"
                    rest_id = None
                    if existing:
                        entry_id, rest_id, result = self._join_shift(db, existing, opened, summary, terms, 'project', due, label, fixed_shift, now, proposal_id)
                    else:
                        entry_id = uuid.uuid4().hex
                        db.execute("INSERT INTO ledger VALUES(?,?,?,?,?,?,?,?,?,?)", (entry_id, summary["source"], label, summary["total_cents"], "pending", None, due, opened["id"], now, proposal_id))
                        db.execute('INSERT INTO meta VALUES(?,?)', ('income_category:' + entry_id, 'project'))
                        clients.record_terms(db, entry_id, terms, summary["minutes"] or None)
                        self._open_account(db, opened["id"])  # a conta do trabalho do contador começa aqui (ver Operations._account)
                        result = f"Contador encerrado: {summary['minutes']//60}h{summary['minutes']%60:02} × {brl(closed['rate_cents'])}/h = {brl(summary['total_cents'])} a receber do projeto. Marque como recebido quando o pagamento entrar."
                else:
                    link=db.execute('SELECT agenda_id FROM shift_agenda WHERE shift_id=?',(opened['id'],)).fetchone()
                    agenda_id=link['agenda_id'] if link else None
                    # O turno começado pelo trabalho da agenda já disse qual é o trabalho: o lançamento que a agenda tinha QUANDO o turno
                    # começou é o mesmo trabalho. Um lançamento feito durante o turno (pagamento pelo chat ou pelo formulário) e qualquer
                    # outro do mesmo cliente e dia (recebido, a receber ou programado, com ou sem agenda) precisam da resposta
                    # "é o mesmo trabalho?" (decisão do dono, issue #58).
                    job=db.execute('SELECT payload FROM agenda WHERE id=?',(agenda_id,)).fetchone() if agenda_id else None
                    job=json.loads(job['payload']) if job else {}
                    own=db.execute('SELECT * FROM ledger WHERE id=?',(job['entry_id'],)).fetchone() if job.get('entry_id') else None
                    own=self._effective_entry(db,own) if own else None
                    if own and (own['status']=='cancelled' or not self._entry_before_shift(db, own, opened)): own=None
                    # Só presume o lançamento da agenda quando o cliente e o dia batem com o turno; fora disso, a pergunta decide.
                    if own and (place_key(own['source']) != place_key(summary['source']) or (own.get('_work_on') or job.get('date')) not in (day_iso, ended.date().isoformat())): own=None
                    # O lançamento da agenda já é de outro turno encerrado (um lançamento é de uma conta só): a pergunta mostra isso e "Não" segue.
                    other = self._account_of(db, [own['id']]) if own else None
                    if other and other['id'] != opened['id']: own=None
                    found=None if own else self._close_candidates(db,summary['source'],day_iso,ended,'freelance')
                    existing=own or self._same_job(db,a,found,summary['source'],self._close_day(found,day_iso,ended),
                                                   'proposal:'+proposal_id,question)
                    due=iso_day(a.get('payment_date') or ended.date().isoformat())
                    label=f"Turno de {started:%d/%m} — {summary['minutes']//60}h{summary['minutes']%60:02}"
                    rest_id=None
                    if existing:
                        # "Sim": o lançamento existente fica com o valor e a data prevista (o programado passa a a receber); o turno ganha
                        # o vínculo e o tempo. Feito durante o turno e menor que o turno por hora, a diferença entra a receber.
                        entry_id,rest_id,result=self._join_shift(db,existing,opened,summary,terms,'freelance',due,label,fixed_shift,now,proposal_id)
                        self._link_agenda(db,summary["source"],day_iso,entry_id,agenda_id)
                    else:
                        entry_id=uuid.uuid4().hex
                        db.execute("INSERT INTO ledger VALUES(?,?,?,?,?,?,?,?,?,?)", (entry_id, summary["source"],label, summary["total_cents"], "pending", None,due, opened["id"], now, proposal_id))
                        db.execute('INSERT INTO meta VALUES(?,?)',('income_category:'+entry_id,'freelance'))
                        if terms: clients.record_terms(db, entry_id, terms, summary["minutes"] or None)
                        if not fixed_shift: self._open_account(db, opened["id"])  # a conta do trabalho do turno começa aqui (ver Operations._account)
                        # Trabalho novo ("Não", ou sem lançamento no dia): liga a agenda do dia que ainda não tem lançamento.
                        self._link_agenda(db, summary["source"], day_iso, entry_id,agenda_id)
                        if fixed_shift:
                            # Valor fixo (turno aberto antes da issue #45): o valor é o combinado; comissão só aparece quando houver.
                            result = f"Saída registrada: {brl(summary['fixed_cents'])} pelo valor combinado" + (f" + {brl(summary['commission_cents'])} de comissão = {brl(summary['total_cents'])}" if summary['commission_cents'] else "")
                        else:
                            result = f"Turno encerrado: {brl(summary['hourly_cents'] + summary['fixed_cents'])} pelo trabalho + {brl(summary['commission_cents'])} de comissão = {brl(summary['total_cents'])}"
                        result += " a receber. Marque como recebido quando o pagamento entrar."
                self._record_close(db, opened, entry_id, not existing, agenda_before, proposal_id, rest_id)
            elif kind == "receive":
                row = db.execute("SELECT * FROM ledger WHERE id=?", (a.get("entry_id"),)).fetchone()
                if not row:
                    raise ValueError("Pagamento não encontrado.")
                row = self._effective_entry(db, row)
                if row["status"] == "cancelled": raise ValueError("Este lançamento está cancelado.")
                if day > today():
                    raise ValueError("A data de recebimento não pode estar no futuro.")
                if row["status"] == "received":
                    result = "Esse pagamento já estava recebido. Não somei novamente."
                elif "entry_revision" in a and a["entry_revision"] != row["revision"]:
                    # Rei 2 (P7): a linha mudou depois do cartão (outra ação ou outro aparelho). Nada é gravado (409).
                    raise EntryChanged()
                else:
                    original = db.execute("SELECT * FROM ledger WHERE id=?", (row["id"],)).fetchone()
                    extra = {}
                    value = row['amount_cents']
                    values=edited_amounts if edited_amounts is not None else a.get('amounts')
                    if values:
                        if not isinstance(values,list) or len(values)!=1: raise ValueError('Informe um único valor recebido.')
                        value = money(values[0])
                    if a.get('notes'):
                        # Descrição digitada no passo a passo para um valor que já estava lançado: fica como observação, sem trocar a descrição antiga.
                        extra['_notes']=self._validate_notes(((row['_notes']+'\n') if row['_notes'] else '')+str(a['notes']).strip())
                    # A mesma regra e o mesmo texto da central (Operations._receive_line): a linha primeiro; menor é parcial dela; o que
                    # passa vai para os outros a receber do mesmo trabalho; a conta do trabalho é refeita, com o aviso do que mudou.
                    done = self._receive_line(db, original, value, day, proposal_id, extra)
                    result = done.get("message") or f"{brl(value)} recebidos."
                    self._teach_alias(db, a.get("alias"), row["source"], None, proposal_id)
            elif kind == "not_received":
                row = db.execute("SELECT * FROM ledger WHERE id=?", (a.get("entry_id"),)).fetchone()
                if row: row = self._effective_entry(db, row)
                if not row or row["status"] not in ("pending", "scheduled"):
                    raise ValueError("Esse valor não está pendente de pagamento.")
                db.execute("INSERT INTO payment_checks VALUES(?,?,?,0)", (uuid.uuid4().hex, row["id"], today()))
                result = f"Anotado: o pagamento da {row['source']} ainda não entrou. Continua a receber; confiro de novo na próxima visita, a partir de amanhã."
            elif kind == "cancel_entry":
                # Mesmo cancelamento suave da central: o registro fica no histórico e a agenda vinculada acompanha.
                raw = db.execute("SELECT * FROM ledger WHERE id=?", (a.get("entry_id"),)).fetchone()
                if not raw: raise ValueError("Lançamento não encontrado.")
                row = self._effective_entry(db, raw)
                if row["status"] == "cancelled": raise ValueError("Este lançamento está cancelado. Ele continua no histórico.")
                if a.get("entry_revision") != row["revision"]: raise EntryChanged()
                # Como na central: a agenda concluída só pelo pagamento antecipado (ainda sem turno) também é cancelada.
                # Conferido antes da mudança: depois de cancelado, o lançamento já não conta como pago antes do trabalho.
                prepaid = self._agendas_concluded_by_receipt(db, row["id"])
                try:
                    self._refuse_cancel_with_open_shift(db, row["id"])  # programado da agenda com o turno aberto: mesma regra da central
                except ActionValidationError as refused:
                    raise ValueError(str(refused)) from None
                # O vínculo do turno encerrado passa para outro lançamento do trabalho; o valor que volta a receber leva a agenda junto.
                _, note = self.owner_cancel(db, raw, row, proposal_id, prepaid)
                result = f"Cancelado: {brl(row['amount_cents'])} · {row['source']}. O registro continua no histórico." + note
            else:
                if 'income_category' in a and a['income_category'] not in INCOME_CATEGORIES:
                    raise ValueError('Escolha Salário, Projeto ou Freelance.')
                category = income_category(a)
                # Cliente escolhido na lista (workplace_id) ou digitado: com outra grafia de um cadastro ('bar exemplo' para
                # 'Bar Exemplo') vale o nome cadastrado, o mesmo da agenda e do turno, para o trabalho não contar duas vezes.
                chosen = self._chosen_place(db, a)
                place = chosen
                source = place['name'] if place else str(a.get("source") or "").strip()[:100]
                if not source:
                    raise ValueError("Informe a origem do pagamento.")
                place = place or next((r for r in db.execute('SELECT * FROM workplaces ORDER BY name').fetchall() if place_key(r['name']) == place_key(source)), None)
                source = place['name'] if place else source
                registering = self._registers_place(db, a)
                if registering:
                    self._salary_name_clash(db, source)
                if place and category in clients.CLIENT_CATEGORIES and clients.place_category(place) != category:
                    # Um tipo por nome. Sem cliente escolhido, horas ou cadastro novo, o lançamento segue como sempre, sem condições.
                    if chosen or a.get('hours') not in (None, '') or isinstance(a.get('new_workplace'), dict):
                        kind_label = {'freelance': 'freelance', 'project': 'projeto'}[clients.place_category(place)]
                        raise ValueError(f"“{place['name']}” já está cadastrado como {kind_label}. Cada nome tem um tipo só; escolha o cliente certo ou use outro nome.")
                    place = None
                new = a.get('new_workplace')
                if isinstance(new, dict) and not registering and place and category in clients.CLIENT_CATEGORIES and a.get('hours') not in (None, ''):
                    # "Cliente novo" por horas com o nome de um cadastro do mesmo tipo: a conta mostrada usou o valor da hora
                    # informado, e o do cadastro mudaria o valor em silêncio. Igual à do cadastro, segue com ele. Sem horas, o
                    # valor é o mostrado e o lançamento segue com o cadastro, como antes (cartão do chat com a origem corrigida).
                    asked = (new.get('mode'), money(new['amount']) if new.get('amount') not in (None, '0', '0.00') else 0)
                    if asked != (place['mode'], place['amount_cents']):
                        raise ValueError(f"“{place['name']}” já está cadastrado ({clients.pay_label(place)}). Escolha-o na lista ou altere a forma de pagamento em Empresas e ajustes. Nada foi gravado.")
                terms_place = None
                if category in clients.CLIENT_CATEGORIES:
                    if registering:
                        terms_place = {'id': None, 'mode': new['mode'], 'amount_cents': money(new['amount']) if new['amount'] != '0.00' else 0}
                    elif place:
                        terms_place = dict(place)
                minutes = None
                if a.get('hours') not in (None, ''):
                    # Horas × valor da hora do cliente, calculado aqui: o valor digitado não vale para um lançamento por horas.
                    if not terms_place or terms_place['mode'] != 'hourly':
                        raise ValueError("Horas só valem para cliente de freelance ou projeto que paga por hora. Informe o valor.")
                    if terms_place.get('commission_divisor'):
                        raise ValueError(f"{terms_place.get('name') or source} paga comissão, que as horas não incluem. Informe o valor recebido em reais. Nada foi gravado.")
                    minutes = hours_minutes(a['hours'])
                    value = shift_amounts(minutes, terms_place['amount_cents'], 0, 0, None)['total_cents']
                    if edited_amounts is not None and (not isinstance(edited_amounts, list) or len(edited_amounts) != 1 or money(edited_amounts[0]) != value):
                        raise ValueError(f"Este lançamento é por horas ({minutes // 60}h{minutes % 60:02} = {brl(value)}). Para mudar o valor, toque em Corrigir no cartão e corrija as horas ou o valor.")
                else:
                    amounts = edited_amounts if edited_amounts is not None else a.get("amounts", [])
                    if not isinstance(amounts, list) or len(amounts) != 1:
                        raise ValueError("Informe o valor desse pagamento.")
                    value = money(amounts[0])
                status = "received" if kind == "payment" else ("scheduled" if kind == "scheduled" else "pending")
                if status == "received" and day > today():
                    raise ValueError("A data de recebimento não pode estar no futuro.")
                # Issue #58: com lançamento do mesmo cliente para o mesmo dia de trabalho (recebido, a receber ou programado, com ou sem
                # agenda), o registro só segue com a resposta "é o mesmo trabalho?". "Sim" não lança nada; "Não" registra um trabalho novo.
                work_on = iso_day(a["work_date"]) if a.get("work_date") else None
                same = self._same_job(db, a, self._same_day_entries(db, source, work_on, category=category), source, work_on, 'proposal:' + proposal_id,
                                      self._registration_effect(status, value, day, minutes is not None)) if work_on else None
                if same and a.get('workplace_change'):
                    raise ValueError("Este lançamento muda a forma de pagamento do cliente, mas é o mesmo trabalho de um lançamento que já existe: nada foi alterado. "
                                     "Para mudar só a forma, use Ajustes; para lançar um trabalho novo, responda “Não”.")
                # Issue #29: serviço ou projeto e duração informados (opcionais). As horas de cliente por hora já são a duração.
                self._check_details(a)
                service, duration = earnings.clean_service(a.get('service')), earnings.clean_duration(a.get('duration'))
                if same:
                    launched = self._family_worth(db, same['id'])  # o que o trabalho tinha lançado antes deste "Sim" (base da medida de horas)
                    result = self._same_registration(db, same, status, value, day, proposal_id, now, minutes is not None, minutes)
                    # "Sim": o serviço e a duração informados ficam no lançamento escolhido, e as horas são a medida mais recente do tempo
                    # do trabalho, também sem diferença a lançar (decisão 13). O Desfazer da confirmação volta aos de antes.
                    earnings.record_details(db, same['id'], service, duration, proposal_id)
                    if minutes and not same.get('_account_shift'):
                        earnings.record_hours(db, same['id'], minutes, proposal_id, value, launched)
                    result += self._details_kept(db, same, service, duration or (minutes if not same.get('_account_shift') else None), proposal_id)
                else:
                    entry_id = uuid.uuid4().hex
                    db.execute("INSERT INTO ledger VALUES(?,?,?,?,?,?,?,?,?,?)", (entry_id, source, str(a.get("label") or "Informado no chat")[:250], value, status, day if status == "received" else None, day if status != "received" else None, None, now, proposal_id))
                    created = db.execute("SELECT * FROM ledger WHERE id=?", (entry_id,)).fetchone()
                    db.execute('INSERT INTO meta VALUES(?,?)',('income_category:'+entry_id,category))
                    if 'notes' in a:
                        db.execute('INSERT INTO entry_notes VALUES(?,?)',(entry_id,self._validate_notes(a['notes'])))
                    self._record_change(db, "ledger", entry_id, None, {**dict(created),'income_category':category}, 0, proposal_id)
                    if a.get("work_date"):
                        db.execute("INSERT INTO job_dates VALUES(?,?)", (entry_id, iso_day(a["work_date"])))
                        # Agendado não conclui a agenda (o trabalho ainda vai acontecer), mas também não pode repetir o lançamento
                        # que a agenda desse local e dia já tem: a conferência é a mesma, sem gravar o vínculo.
                        if category == 'freelance' and not self._link_agenda(db, source, a["work_date"], entry_id, dry=status == "scheduled") and a.get('same_job') is not False:
                            # A agenda desse dia já tem um lançamento ativo: a recusa desfaz tudo, e o mesmo trabalho não conta duas vezes.
                            raise ValueError("Este trabalho já está agendado nesta data. Confirme pela agenda ou marque o recebimento do lançamento existente. Nada foi duplicado.")
                    result = f"{brl(value)} da {source}: {dict(received='recebido', pending='a receber', scheduled='agendado')[status]} registrado."
                    if registering:
                        # Cliente novo informado no lançamento (tela ou passo a passo): o cadastro acontece aqui, junto com o lançamento confirmado.
                        place_id = uuid.uuid4().hex
                        db.execute("INSERT INTO workplaces(id,name,mode,amount_cents,commission_divisor,category) VALUES(?,?,?,?,NULL,?)",
                                   (place_id, source, terms_place['mode'], terms_place['amount_cents'], category))
                        terms_place['id'] = place_id
                        # O cliente nasceu com este lançamento: se a confirmação for desfeita, ele sai junto (ver Operations._undo).
                        db.execute("INSERT INTO meta(key,value) VALUES(?,?)", ('created_workplace:' + entry_id, place_id))
                        if new.get('payment_days') is not None:
                            # Rei 3 (D2): prazo habitual dito no passo a passo, no acordo do cliente novo, na mesma transação.
                            # O Desfazer do lançamento apaga o acordo junto com o cliente (_remove_created_workplace).
                            db.execute("INSERT INTO client_agreements(workplace_id,payment_days,notes,updated_at) VALUES(?,?,'',?)",
                                       (place_id, earnings._payment_days(new['payment_days']), now))
                        result = result[:-1] + f", e {source} entrou no cadastro de {'locais' if category == 'freelance' else 'clientes'}."
                    if terms_place:
                        # Condições deste lançamento novo: cliente, forma de pagamento e valor da época e, quando houver, as horas.
                        clients.record_terms(db, entry_id, terms_place, minutes)
                    earnings.record_details(db, entry_id, service, duration, proposal_id)
                # Rei 3 (D9): o apelido ensinado por [Sim, sempre] entra na mesma transação do lançamento confirmado.
                self._teach_alias(db, a.get("alias"), source, place, proposal_id)
            db.execute("UPDATE proposals SET status='applied' WHERE id=?", (proposal_id,))
            if same_job is not None:
                # Resposta que valeu: outra aba ou aparelho que responder depois é avisado do que foi gravado.
                db.execute("INSERT OR REPLACE INTO meta(key,value) VALUES(?,?)", ("same_job_answer:" + proposal_id, json.dumps({"same_job": same_job, "entry": same_job_entry, "result": result})))
        # Rei 2 (P6): o resultado da confirmação é mensagem de sistema (request_key "apply:"), não uma pergunta nova do Rei: uma
        # confirmação no painel no meio do passo a passo não derruba a conversa.
        self.message("assistant", result, request_key="apply:" + proposal_id)
        return result

    @staticmethod
    def _details_kept(db, same, service, minutes, proposal_id):
        """"Sim" que não mudou nenhum valor mas gravou serviço, duração ou horas no lançamento escolhido (issue #29): o aviso diz o que
        foi gravado, e a ação ganha um evento ``details`` com a chave da proposta, para o "Desfazer" (Operations._undo). Quando o "Sim" já
        mudou algum lançamento, o "Desfazer" dele já volta os detalhes. Devolve o trecho do aviso (vazio sem nada gravado)."""
        if not service and not minutes:
            return ''
        if db.execute("SELECT 1 FROM action_events WHERE request_key=?", (proposal_id,)).fetchone():
            return ''
        moment = datetime.now(TZ)
        db.execute("INSERT INTO action_events VALUES(?,?,?,?,?,?,?,?,?,0)", (uuid.uuid4().hex, proposal_id, "details", same["id"], json.dumps({}),
                                                                           json.dumps({"service": service, "minutes": minutes}), 0, moment.isoformat(),
                                                                           (moment + timedelta(seconds=10)).isoformat()))
        what = "Serviço e duração gravados" if service and minutes else "Serviço gravado" if service else "Duração gravada"
        return f" {what} no lançamento de {brl(same['amount_cents'])}."

    @staticmethod
    def _check_details(payload):
        """Serviço ou projeto e duração (issue #29): opcionais, só em lançamento de valor, e a duração uma vez só."""
        service, duration = payload.get('service'), payload.get('duration')
        filled = lambda value: value is not None and not (isinstance(value, str) and not value.strip())
        if not filled(service) and not filled(duration):
            return
        if payload.get('kind') not in ('payment', 'pending', 'scheduled'):
            raise ValueError('Serviço e duração só valem em um lançamento de valor.')
        earnings.clean_service(service)
        if filled(duration):
            earnings.clean_duration(duration)
            if payload.get('hours') not in (None, ''):
                raise ValueError('Informe o tempo uma vez só: as horas trabalhadas já são a duração deste lançamento.')

    @staticmethod
    def _payment_plan(open_rows, value):
        """Quitação do "Sim" (e de "Recebi" numa linha de trabalho com vários lançamentos): do mais antigo ao mais novo, cada um até o
        próprio valor; o último em aberto fica com o que sobrar (maior vale o que entrou). Devolve (pagos [(linha, valor)], o que continua
        a receber [(linha, valor)])."""
        left, paid, remain = value, [], []
        for index, row in enumerate(open_rows):
            if left <= 0:
                remain.append((row, row["amount_cents"]))
                continue
            pay = left if index == len(open_rows) - 1 or left < row["amount_cents"] else row["amount_cents"]
            left -= pay
            paid.append((row, pay))
            if pay < row["amount_cents"]:
                remain.append((row, row["amount_cents"] - pay))
        return paid, remain

    @staticmethod
    def _remaining_text(remain):
        """"R$ 60,00 continuam a receber, previstos para 30/12", ou com a previsão de cada parte quando elas são diferentes."""
        total, dues = sum(v for _, v in remain), {}
        for row, value in remain:
            dues[row.get("due_on")] = dues.get(row.get("due_on"), 0) + value
        if len(dues) == 1:
            due = next(iter(dues))
            return f"{brl(total)} continuam a receber" + (f", previstos para {due[8:10]}/{due[5:7]}" if due else "")
        parts = [f"{brl(v)} para {d[8:10]}/{d[5:7]}" if d else f"{brl(v)} sem previsão" for d, v in sorted(dues.items(), key=lambda kv: kv[0] or "")]
        return f"{brl(total)} continuam a receber ({' e '.join(parts)})"

    @staticmethod
    def _open_label(open_rows, total):
        """Como chamar o que está em aberto: "o programado de R$ 250,00", "os R$ 110,00 a receber" ou os dois juntos."""
        if all(r["status"] == "scheduled" for r in open_rows):
            return f"o programado de {brl(total)}", "passa a recebido"
        if all(r["status"] == "pending" for r in open_rows):
            return f"os {brl(total)} a receber", "passam a recebidos"
        return f"os {brl(total)} em aberto (a receber e programado)", "passam a recebidos"

    @classmethod
    def _registration_effect(cls, status, value, day, hours=False):
        """O que "Sim" faz com cada lançamento (ou trabalho com restante), na pergunta do formulário e do cartão do chat (decisões 1, 2, 4 e
        5): o recebimento vale sobre o que ainda está a receber do trabalho, na mesma ordem de quitação do "Sim" (as previsões ditas são
        as que ficam gravadas). A diferença das horas fica com a previsão do lançamento existente (data combinada mantida, #29)."""
        dm = f"{day[8:10]}/{day[5:7]}"
        def effect(row):
            open_rows = row.get("_open_members")
            if open_rows is None:
                open_rows = [row] if row["status"] in ("pending", "scheduled") else []
            open_cents = sum(r["amount_cents"] for r in open_rows)
            total = row.get("_family_total", row["amount_cents"])
            if status == "received" and open_cents:
                if value < open_cents:
                    _, remain = cls._payment_plan(open_rows, value)
                    return f"Sim: recebimento parcial. {brl(value)} ficam recebidos em {dm} e {cls._remaining_text(remain)}, ligados ao mesmo trabalho."
                what, verb = cls._open_label(open_rows, open_cents)
                if value > open_cents:
                    return f"Sim: {what} {verb} em {dm}, com os {brl(value)} que entraram."
                return f"Sim: {what} {verb} em {dm}. Nada novo é lançado."
            # Trabalho de um turno encerrado: o turno já registrou as horas, e a conta dele decide o que falta (o "Sim" não lança diferença).
            if status == "pending" and hours and value > total and not row.get("_account_shift"):
                moved = "o programado passa a a receber" if row["status"] == "scheduled" else "os já lançados ficam como estão"
                first_due = row.get("_first_due", row.get("due_on"))
                due = f", prevista para {first_due[8:10]}/{first_due[5:7]}, como o lançamento existente" if first_due else ""
                return f"Sim: {moved} e a diferença das horas, {brl(value - total)}, entra a receber{due}, ligada ao mesmo trabalho ({brl(value)} no total)."
            if status == "pending" and row["status"] == "scheduled":
                return "Sim: o programado passa a a receber, com o mesmo valor e a mesma data prevista. Nada novo é lançado."
            return "Sim: nada novo é lançado; esse lançamento continua como está."
        return effect

    def _same_registration(self, db, same, status, value, day, proposal_id, now, hours=False, minutes=None):
        """Registro com "Sim" (issue #58): usa o trabalho que já existe (o lançamento e os restantes dele).

        Recebimento: vale sobre o que ainda está a receber do trabalho, do mais antigo ao mais novo (_payment_plan); menor que isso é
        parcial (o resto continua a receber, ligado ao mesmo trabalho), maior vale o que entrou. Trabalho feito (a receber): o programado
        passa a a receber; com horas a mais que o já lançado, a diferença entra a receber, com o nome do dia do trabalho e a previsão do
        lançamento existente. Se o trabalho é de um turno encerrado, a conta do trabalho é refeita (Operations._settle). A primeira mudança
        tem a chave da proposta: o "Desfazer" volta tudo."""
        ids = same.get('_family', [same['id']])
        members = [self._effective_entry(db, r) for r in db.execute('SELECT * FROM ledger WHERE id IN (%s)' % ','.join('?' * len(ids)), tuple(ids)).fetchall()]
        order = self._ledger_order(db, ids)
        members = sorted((m for m in members if m['status'] != 'cancelled'), key=lambda m: (m['created_at'], order[m['id']]))
        name, dm = same['source'], f"{day[8:10]}/{day[5:7]}"
        keys = iter([proposal_id] + [f'balance:{proposal_id}:r{i}' for i in range(1, 1000)])
        open_rows = [m for m in members if m['status'] in ('pending', 'scheduled')]
        total = sum(m['amount_cents'] for m in members)
        if status == 'received' and open_rows:
            paid, remain = self._payment_plan(open_rows, value)
            worth = self._family_worth(db, open_rows[0]['id'])  # o trabalho antes do recebimento (marca do parcial, abaixo)
            for row, pay in paid:
                key = next(keys)
                changes = {'status': 'received', 'received_on': day, **({'amount_cents': pay} if pay != row['amount_cents'] else {})}
                self._ledger_change(db, db.execute("SELECT * FROM ledger WHERE id=?", (row['id'],)).fetchone(), changes, key)
                self._sync_agenda(db, row['id'], 'worked', 'ledger-agenda:' + proposal_id + ('' if key == proposal_id else ':' + key[-3:]))
                db.execute("INSERT INTO payment_checks VALUES(?,?,?,1)", (uuid.uuid4().hex, row['id'], day))
                if pay < row['amount_cents']:
                    self._create_rest(db, row, row['amount_cents'] - pay, 'partial:' + proposal_id)
                    self._mark_partial(db, row['id'], worth, proposal_id)
            settled = self._resettle(db, ids, proposal_id)
            open_cents = sum(m['amount_cents'] for m in open_rows)
            extra = self._account_note(settled)
            if value < open_cents:
                labels = [f"“{self.rest_label(row['label'])}”" if any(row is p for p, _ in paid) else f"“{row['label']}”" for row, _ in remain]
                return (f"É o mesmo trabalho: recebimento parcial. {brl(value)} da {name} ficaram recebidos em {dm} e {self._remaining_text(remain)} "
                        f"({' e '.join(labels)}). Se o cliente pagou menos de propósito, cancele o restante em Registros." + extra)
            if value > open_cents:
                return (f"É o mesmo trabalho: a {name} pagou {brl(value)} (eram {brl(open_cents)} previstos), marcados como recebidos em {dm}. "
                        "Nada novo foi lançado." + extra)
            return f"É o mesmo trabalho: {brl(open_cents)} da {name} marcado como recebido em {dm}. Nada novo foi lançado." + extra
        if status == 'pending':
            moved = [m for m in members if m['status'] == 'scheduled']
            for row in moved:
                # Trabalho feito sobre o programado: passa a a receber, com o mesmo valor e a mesma data prevista; nunca vira recebido.
                key = next(keys)
                self._ledger_change(db, db.execute("SELECT * FROM ledger WHERE id=?", (row['id'],)).fetchone(), {'status': 'pending'}, key)
                self._sync_agenda(db, row['id'], 'worked', 'ledger-agenda:' + proposal_id + ('' if key == proposal_id else ':' + key[-3:]))
            # Trabalho de um turno encerrado: o turno já registrou as horas; a conta dele decide o que falta (sem diferença por fora).
            diff = value - total if hours and not same.get('_account_shift') else 0
            due_text = ""
            if diff > 0:
                # Decisão 5 também no formulário com horas: a diferença das horas entra a receber, ligada ao mesmo trabalho. O nome leva o dia
                # do trabalho; a previsão é a do lançamento existente (data combinada mantida, #29).
                work = members[0].get('_work_on') or same.get('_work_on') or day
                made = self._create_rest(db, members[0], diff, next(keys), f"Diferença das horas de {work[8:10]}/{work[5:7]}")
                db.execute('INSERT OR IGNORE INTO meta(key,value) VALUES(?,?)', ('hours_diff:' + made, '1'))  # diferença das horas (ver Operations._hours_subtree)
                self._mark_partial(db, made, value, proposal_id, partial=False, minutes=minutes)  # o trabalho passou a valer as horas (ver _job_worth)
                first_due = members[0]['due_on']
                due_text = f", prevista para {first_due[8:10]}/{first_due[5:7]}, como o lançamento existente" if first_due else ""
            if len(moved) == 1 and diff <= 0:
                self._resettle(db, ids, proposal_id)
                due = f", previsto para {moved[0]['due_on'][8:10]}/{moved[0]['due_on'][5:7]}" if moved[0]['due_on'] else ""
                return (f"É o mesmo trabalho: {brl(moved[0]['amount_cents'])} da {name} passou de programado para a receber{due}. "
                        "Valor e data prevista ficaram iguais; nada novo foi lançado.")
            if moved or diff > 0:
                self._resettle(db, ids, proposal_id)
                parts = ([f"{brl(sum(m['amount_cents'] for m in moved))} da {name} passaram de programado para a receber"] if moved else []) + \
                        ([f"a diferença das horas, {brl(diff)}, entrou a receber{due_text}, ligada ao mesmo trabalho ({brl(value)} no total)"] if diff > 0 else [])
                return "É o mesmo trabalho: " + "; ".join(parts) + ". Valor e data prevista do que já existia ficaram iguais."
        return (f"É o mesmo trabalho: nada novo foi lançado. Continua {brl(total)} da {name}, {same.get('_situation') or SITUATION.get(same['status'], same['status'])}. "
                "Para mudar o valor, a data ou a situação, edite esse lançamento em Registros.")

    def _record_close(self, db, opened, entry_id, created, agenda_before, proposal_id, rest_id=None):
        """Guarda o que o encerramento mudou, para o "Desfazer" de 10 segundos voltar exatamente ao estado anterior: turno aberto,
        lançamento (o criado sai; o reaproveitado perde o vínculo e volta à situação de antes; a diferença lançada sai), agenda e
        valor combinado do turno."""
        entry = self._effective_entry(db, db.execute("SELECT * FROM ledger WHERE id=?", (entry_id,)).fetchone())
        agendas = {}
        for ident, (payload, revision) in agenda_before.items():
            now_rev = db.execute("SELECT revision FROM agenda WHERE id=?", (ident,)).fetchone()["revision"]
            if now_rev != revision:
                agendas[ident] = {"payload": json.loads(payload), "revision": revision, "after": now_rev}
        info = {"shift_id": opened["id"], "entry_id": entry_id, "created": created, "fixed_cents": opened["fixed_cents"],
                "entry_revision": entry["revision"], "agendas": agendas, "rest_id": rest_id}
        moment = datetime.now(TZ)
        db.execute("INSERT INTO action_events VALUES(?,?,?,?,?,?,?,?,?,0)", (uuid.uuid4().hex, proposal_id, "shift", opened["id"], json.dumps(info),
                                                                           json.dumps({"status": "closed"}), 0, moment.isoformat(), (moment + timedelta(seconds=10)).isoformat()))

    @staticmethod
    def _entry_before_shift(db, entry, opened):
        """O lançamento já existia quando o turno começou (lista gravada no início). Turno aberto por uma versão anterior, sem a lista:
        vale como antes (já existia). Lançamento feito durante o turno não é presumido o mesmo trabalho."""
        mark = db.execute("SELECT value FROM meta WHERE key=?", ("shift_entries:" + opened["id"],)).fetchone()
        return entry["id"] in json.loads(mark["value"]) if mark else True

    def _close_candidates(self, db, source, day_iso, ended, category):
        """Candidatos a "mesmo trabalho" no encerramento: os do dia em que o turno começou e, no turno que atravessa a meia-noite, também
        os do dia em que terminou (sem repetir o mesmo trabalho)."""
        found = self._same_day_entries(db, source, day_iso, category=category)
        end_day = ended.date().isoformat()
        if end_day != day_iso:
            seen = {i for row in found for i in row.get("_family", [row["id"]])}
            found += [row for row in self._same_day_entries(db, source, end_day, category=category) if not seen & set(row.get("_family", [row["id"]]))]
        return found

    @staticmethod
    def _close_day(found, day_iso, ended):
        """Dia citado na pergunta do encerramento: o do início do turno, ou o dia em que ele terminou quando todos os lançamentos
        encontrados são desse dia (turno que atravessa a meia-noite)."""
        end_day = ended.date().isoformat()
        if found and end_day != day_iso and all(row.get("_work_on") == end_day for row in found):
            return end_day
        return day_iso

    def _close_effect(self, db, opened, summary, fixed_shift):
        """O que "Sim" faz com cada lançamento, mostrado na pergunta do encerramento: a mesma conta do trabalho (ver Operations._account)."""
        def effect(row):
            family = row.get("_family_total", row["amount_cents"])
            if row.get("_account_shift") and row["_account_shift"] != opened["id"]:
                day = row["_account_day"]
                return (f"Sim não é possível: esse lançamento já é do trabalho do turno encerrado de {day[8:10]}/{day[5:7]}. "
                        "Responda “Não” se este turno for outro trabalho.")
            if fixed_shift:
                diff = 0
            else:
                acc = self._account(db, opened["id"], summary["total_cents"], row["id"])
                diff = acc["needed"] - acc["current"]
            moved = "passam de programado para a receber, com a mesma previsão" if row["status"] == "scheduled" else f"ficam como estão ({row.get('_situation') or SITUATION.get(row['status'], row['status'])})"
            if diff > 0:
                # A diferença fica com a previsão do lançamento existente (data combinada mantida, #29), como no formulário.
                kept = row.get("_first_due") or row.get("due_on")
                when = f", prevista para {kept[8:10]}/{kept[5:7]}, como o lançamento existente" if kept else ""
                return f"Sim: os {brl(family)} {moved} e a diferença de {brl(diff)} do turno ({brl(summary['total_cents'])} no total) entra a receber{when}."
            if row["status"] == "scheduled":
                return "Sim: o programado passa a a receber, com o mesmo valor e a mesma data prevista, e o turno fica ligado a ele. Nada novo é lançado."
            return "Sim: o turno fica ligado a ele; valor, data prevista e situação ficam iguais. Nada novo é lançado."
        return effect

    def _join_shift(self, db, existing, opened, summary, terms, category, due, label, fixed_shift, now, proposal_id):
        """Encerramento com "Sim" (decisões 2, 3 e 5): o lançamento escolhido (com os restantes dele) é a base do trabalho do turno, gravada
        em ``shift_base:``. A conta do trabalho (Operations._settle) lança só o que falta para o valor do turno por hora, ligado ao turno;
        o lançado maior que o turno fica com o próprio valor. O programado passa a a receber. Devolve (base, a receber criado ou None,
        mensagem)."""
        other = self._account_of(db, existing.get("_family", [existing["id"]]))
        if other and other["id"] != opened["id"]:
            # Um lançamento é de uma conta só: juntar dois turnos encerrados no mesmo trabalho deixaria uma das contas sem refazer.
            day = other["started_at"][:10]
            raise ValueError(f"Esse lançamento já é do turno encerrado de {day[8:10]}/{day[5:7]}: um lançamento só entra num turno. "
                             "Nada foi gravado. Responda “Não”: o turno lança o valor dele. Se for o mesmo trabalho do outro turno, ajuste depois "
                             "em Registros o valor que este turno lançar, para não contar duas vezes.")
        db.execute("INSERT OR REPLACE INTO meta(key,value) VALUES(?,?)", ("shift_base:" + opened["id"], existing["id"]))
        self._open_account(db, opened["id"], existing["id"])
        before = dict(existing)
        # A diferença fica com a previsão do lançamento existente (data combinada mantida, #29); sem ela (recebido antes), a do diálogo.
        kept = existing.get("_first_due") or existing.get("due_on")
        due = kept or due
        # Com a previsão do lançamento existente, a diferença nasce à parte se o a receber aberto do trabalho tiver outra data (a pergunta
        # disse essa data).
        settled = None if fixed_shift else self._settle(db, opened, summary["total_cents"], proposal_id, existing["id"], (label + " — diferença"), due, category,
                                                        prefer_due=kept)
        entry_id = self._attach_shift(db, existing, opened, proposal_id)
        if not settled or not settled["changed"]:
            return entry_id, None, self._attached_message({**before, "amount_cents": before.get("_family_total", before["amount_cents"])}
                                                          if before.get("_situation") else before, before.get("_situation"))
        if terms and settled["created"]: clients.record_terms(db, settled["created"], terms, summary["minutes"] or None)
        family = before.get("_family_total", before["amount_cents"])
        state = ("passaram de programado para a receber" if before["status"] == "scheduled" else
                 "ficam como estão (" + (before.get("_situation") or SITUATION.get(before["status"], before["status"]) + (f" em {before['received_on'][8:10]}/{before['received_on'][5:7]}" if before["status"] == "received" and before.get("received_on") else "")) + ")")
        if settled["created"]:
            what = f"a diferença de {brl(settled['changed'])} entra a receber, prevista para {due[8:10]}/{due[5:7]}" + (", como o lançamento existente" if kept else "")
        else:
            row = settled["adjusted"]
            when = f", previsto para {row['due_on'][8:10]}/{row['due_on'][5:7]}" if row.get("due_on") else ""
            what = f"a diferença de {brl(settled['changed'])} entra no a receber “{row['label']}”, que passa a {brl(row['amount_cents'] + settled['changed'])}{when}"
        return entry_id, settled["created"], (f"{'Contador' if category == 'project' else 'Turno'} encerrado: {brl(summary['total_cents'])} no total. Os {brl(family)} já lançados são "
                                              f"do mesmo trabalho e {state}; {what}.")

    def _ticket_account(self, db, shift, summary, proposal_id, tickets, before_total):
        """Comanda incluída ou cancelada num turno já encerrado (decisão 6): a conta do trabalho do turno é refeita (Operations._settle):
        o a receber que equilibra muda pelo que a comanda muda, o que já foi recebido nunca muda e nada cancelado pelo dono volta. O
        "Desfazer" (evento ``account`` com a chave da proposta) devolve os valores e a comanda, também quando nada muda no a receber.
        A mensagem mostra só a comissão desta comanda e, à parte, o que veio de outro acerto da conta."""
        ids = self._shift_members(db, shift["id"])
        members = [self._effective_entry(db, r) for r in db.execute("SELECT * FROM ledger WHERE id IN (%s)" % ",".join("?" * len(ids)), tuple(ids)).fetchall()] if ids else []
        # Trabalho todo cancelado (com ou sem base): o dono decidiu que o cliente não paga; a comanda não traz nada de volta.
        if members and all(r["status"] == "cancelled" for r in members):
            raise ValueError("O lançamento deste turno está cancelado: a comanda não muda nenhum valor. Nada foi alterado.")
        settled = self._settle(db, shift, summary["total_cents"], proposal_id)
        moment = datetime.now(TZ)
        db.execute("INSERT INTO action_events VALUES(?,?,?,?,?,?,?,?,?,0)", (uuid.uuid4().hex, proposal_id, "account", shift["id"], json.dumps({"tickets": tickets}),
                                                                           json.dumps({"changed": settled["changed"]}), 0, moment.isoformat(), (moment + timedelta(seconds=10)).isoformat()))
        db.execute("INSERT INTO meta VALUES(?,?)", ("ticket_undo:" + proposal_id, json.dumps(tickets)))
        many = len(tickets.get("added") or []) > 1
        what = (f"{len(tickets['added'])} comandas registradas no turno encerrado" if many else "Comanda registrada no turno encerrado") if "added" in tickets \
            else "Comanda cancelada; original preservado no histórico"
        commission = summary["total_cents"] - before_total
        sign = lambda v: ("+" if v >= 0 else "−") + brl(abs(v))
        head = f"{what} ({brl(summary['total_cents'])} no total do turno; comissão {'destas comandas' if many else 'desta comanda'}: {sign(commission)})"
        change, open_total = settled["changed"], settled["open_total"]
        if not change:
            fixed = sum(r["amount_cents"] for r in settled["active"])
            if shift["fixed_cents"] and not shift["rate_cents"] and db.execute("SELECT 1 FROM meta WHERE key=?", ("shift_base:" + shift["id"],)).fetchone():
                # Turno de valor fixo de versão anterior ligado a um lançamento ("Sim"): o trabalho fica com o valor combinado (o da base),
                # e a comissão não muda o a receber (issue #63).
                return (f"{head}: este trabalho fica com o valor combinado ({brl(fixed)}); a comissão não muda o a receber. "
                        "O que já foi recebido não muda.")
            return (f"{head}: o valor já lançado deste trabalho ({brl(fixed)}) cobre o turno; nada muda no a receber. "
                    "O que já foi recebido não muda.")
        detail = f"o a receber deste trabalho passa a {brl(open_total)} ({sign(change)})" if open_total else "não fica nada a receber deste trabalho"
        if change != commission:
            if change * commission > 0 and abs(change) < abs(commission) and commission > 0:
                detail += "; o resto da comissão já está coberto pelo que foi lançado"
            elif change * commission > 0 and abs(change) < abs(commission):
                # Por que o resto não baixa: o que valia antes (a base ou o recebido) passa do turno, ou o dono já tinha acertado a conta.
                fixed = max(settled["base_value"], settled["received"])
                why = (f"porque o valor lançado antes ({brl(fixed)}) é maior que o turno" if fixed > summary["total_cents"] else
                       "porque a conta do trabalho já estava acertada pelo que o dono cancelou ou corrigiu")
                detail += f"; os outros {brl(abs(commission) - abs(change))} ficam, {why}"
            else:
                detail += f"; {sign(change - commission)} vêm de outro acerto da conta do trabalho, não desta comanda"
        return f"{head}: {detail}. O que já foi recebido não muda."

    def _attach_shift(self, db, entry, opened, proposal_id):
        """Liga o turno encerrado ao lançamento que é o mesmo trabalho, sem mudar valor nem data prevista (issue #58).

        O recebido continua recebido e o a receber continua a receber; o programado (trabalho que ainda ia acontecer) passa a
        "a receber", porque o trabalho aconteceu (decisão do dono, 25/12), e nunca a recebido. A descrição fica a mesma.
        """
        raw = db.execute("SELECT * FROM ledger WHERE id=?", (entry["id"],)).fetchone()
        # Lançamento que já tem outro turno fica com ele, e o turno que já tem o a receber da diferença fica com ele: o vínculo é a conta.
        taken = db.execute("SELECT 1 FROM ledger WHERE shift_id=?", (opened["id"],)).fetchone()
        changes = {} if raw["shift_id"] or taken else {"shift_id": opened["id"]}
        if self._effective_entry(db, raw)["status"] == "scheduled":
            changes["status"] = "pending"
        if changes:
            self._ledger_change(db, raw, changes, "close:" + proposal_id)
        return raw["id"]

    @staticmethod
    def _attached_message(entry, situation=None):
        due = f", previsto para {entry['due_on'][8:10]}/{entry['due_on'][5:7]}" if entry.get("due_on") else ""
        if situation:
            return (f"Turno encerrado e ligado ao trabalho que já existia: {brl(entry['amount_cents'])} da {entry['source']} ({situation}). "
                    "Valores, datas previstas e situações ficaram iguais; nada novo foi lançado.")
        if entry["status"] == "scheduled":
            return (f"Turno encerrado e ligado ao trabalho que já existia: {brl(entry['amount_cents'])} da {entry['source']}, que passou de programado "
                    f"para a receber{due}. Valor e data prevista ficaram iguais; nada novo foi lançado.")
        if entry["status"] == "received":
            state = f"recebido em {entry['received_on'][8:10]}/{entry['received_on'][5:7]}" if entry.get("received_on") else "recebido"
        else:
            state = "a receber" + due
        return (f"Turno encerrado e ligado ao trabalho que já existia: {brl(entry['amount_cents'])} da {entry['source']}, {state}. "
                "Valor, data prevista e situação ficaram iguais; nada novo foi lançado.")

    @staticmethod
    def _chosen_place(db, payload):
        """Cliente escolhido na lista (``workplace_id``) de um lançamento, ou None.

        Só vale quando a origem do cartão é o nome desse cadastro (ou está vazia). A origem corrigida no Corrigir vale mais do
        que um ``workplace_id`` que sobrou no cartão, e um ``workplace_id`` que não existe com a origem preenchida é ignorado,
        como antes desta issue: o lançamento segue pela origem. Sem origem, o cliente sumido é recusado.
        """
        ident = payload.get('workplace_id')
        if not ident:
            return None
        place = db.execute('SELECT * FROM workplaces WHERE id=?', (ident,)).fetchone() if isinstance(ident, str) else None
        source = str(payload.get('source') or '').strip()
        if place and (not source or place_key(source) == place_key(place['name'])):
            return place
        if not source:
            raise ValueError("Cliente não encontrado. Atualize a página.")
        return None

    @staticmethod
    def _registers_place(db, payload):
        """O cartão vai cadastrar um cliente novo na confirmação: freelance ou projeto, com a forma de pagamento, e ainda sem cadastro com esse nome."""
        place, source = payload.get('new_workplace'), str(payload.get('source') or '').strip()[:100]
        return isinstance(place, dict) and bool(source) and income_category(payload) in clients.CLIENT_CATEGORIES and not Store._chosen_place(db, payload) \
            and not any(place_key(r['name']) == place_key(source) for r in db.execute('SELECT name FROM workplaces').fetchall())  # mesma chave do apply

    @staticmethod
    def _hourly_rate(db, payload):
        """Valor da hora de um cartão: do cliente novo ou do cadastro (por id ou nome). None quando o cliente não paga por hora."""
        change = payload.get('workplace_change')
        if isinstance(change, dict) and change.get('id') == payload.get('workplace_id'):
            # Troca da forma no próprio cartão (issue #45): vale a forma nova, que a confirmação grava antes da conta.
            return money(change['amount']) if change.get('mode') == 'hourly' and change.get('amount') not in (None, '0.00') else None
        new = payload.get('new_workplace')
        if isinstance(new, dict) and Store._registers_place(db, payload):
            return money(new['amount']) if new.get('mode') == 'hourly' and new.get('amount') not in (None, '0.00') else None
        place = Store._chosen_place(db, payload) or \
            next((r for r in db.execute('SELECT * FROM workplaces').fetchall() if place_key(r['name']) == place_key(payload.get('source'))), None)
        # Cliente com comissão (RT166): horas × valor da hora deixariam a comissão de fora; o lançamento manual vai em reais.
        return place['amount_cents'] if place and place['mode'] == 'hourly' and not place['commission_divisor'] else None

    def discard(self, ident, announce=True):
        """Descarta um cartão pendente. Devolve True quando havia um cartão pendente com esse id.

        ``announce=False`` é para quem já vai dizer na conversa o que foi feito (descarte pedido por mensagem).
        """
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute("SELECT payload FROM proposals WHERE id=? AND status='pending'", (ident,)).fetchone()
            db.execute("UPDATE proposals SET status='discarded' WHERE id=? AND status='pending'", (ident,))
            if announce and row and json.loads(row['payload']).get('guided'):
                # No passo a passo, o chat diz em uma frase o que foi feito com o cartão.
                db.execute("INSERT OR IGNORE INTO messages(role,text,photo_ids,proposal_id,created_at,request_key) VALUES('assistant',?,'[]',NULL,?,?)",
                           ('Registro descartado. Nada foi gravado.', now().isoformat(), 'discard:' + ident))
            return bool(row)

    def edit_proposal(self,ident,changes,expected_revision=None):
        allowed={'amounts','source','label','date','work_date','workplace_id','start_time','end_time','fixed_amount','expected_end','income_category','hours','service','duration'}
        if not isinstance(changes,dict) or not set(changes)<=allowed|WORKPLACE_EDIT: raise ValueError('Campos de revisão inválidos.')
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT * FROM proposals WHERE id=?',(ident,)).fetchone()
            if not row or row['status']!='pending': raise ValueError('Esta proposta já foi confirmada ou descartada. Atualize a página.')
            version=db.execute('SELECT revision FROM proposal_versions WHERE proposal_id=?',(ident,)).fetchone()
            revision=version['revision'] if version else 0
            if expected_revision is not None and expected_revision!=revision: raise ValueError('A proposta mudou. Atualize e confira os dados.')
            payload=json.loads(row['payload'])
            if payload.get('kind')=='workplace':
                # Rei 3 (pedido 5): o Corrigir do cadastro aceita nome, tipo, forma, valor, prazo e dia (seção 7.4).
                return self._edit_workplace_card(db,ident,payload,changes,revision)
            if not set(changes)<=allowed: raise ValueError('Campos de revisão inválidos.')
            draft={**payload,**changes}
            if payload['kind']=='cancel_entry': raise ValueError('O cancelamento não pode ser editado. Descarte e peça de novo.')
            if 'income_category' in changes and changes['income_category'] not in INCOME_CATEGORIES:
                raise ValueError('Escolha Salário, Projeto ou Freelance.')
            if 'amounts' in changes:
                values=changes['amounts']
                if not isinstance(values,list) or not 1<=len(values)<=(100 if payload['kind']=='tickets' else 1): raise ValueError('Confira a quantidade de valores.')
                for value in values: money(value)
            for field in ('source','label'):
                if field in changes:
                    if not isinstance(changes[field],str) or not changes[field].strip(): raise ValueError('Preencha a origem e a descrição.')
                    draft[field]=changes[field].strip()[:100 if field=='source' else 250]
            if 'source' in changes and draft.get('workplace_id') and payload['kind'] in ('payment','pending','scheduled'):
                # Origem corrigida para outro nome: o cliente que estava no cartão deixa de valer (vale a origem digitada).
                kept=db.execute('SELECT name FROM workplaces WHERE id=?',(draft['workplace_id'],)).fetchone() if isinstance(draft['workplace_id'],str) else None
                if not kept or place_key(kept['name'])!=place_key(draft['source']): draft.pop('workplace_id')
            change=draft.get('workplace_change')
            if isinstance(change,dict) and (draft.get('workplace_id')!=change.get('id') or draft.get('income_category') not in (None,'freelance','project')):
                # Cliente trocado no cartão: a troca da forma era do cliente anterior e deixa de valer (issue #45).
                draft.pop('workplace_change')
            for field in ('date','work_date'):
                if changes.get(field): draft[field]=iso_day(changes[field])
            if changes.get('workplace_id') and not db.execute('SELECT id FROM workplaces WHERE id=?',(changes['workplace_id'],)).fetchone(): raise ValueError('Selecione uma empresa cadastrada.')
            for field in ('start_time','end_time','expected_end'):
                if changes.get(field): local_time(draft.get('date') or today(),changes[field])
            if changes.get('fixed_amount'): money(changes['fixed_amount'])
            if {'service','duration','hours'}&set(changes): self._check_details(draft)
            if changes.get('hours') not in (None,''):
                # Horas novas: o valor mostrado no cartão acompanha, pela forma de pagamento do cliente (a conta final é na confirmação).
                minutes=hours_minutes(changes['hours'])
                rate=self._hourly_rate(db,draft)
                if rate is None: raise ValueError('Horas só valem para cliente que paga por hora.')
                cents=shift_amounts(minutes,rate,0,0,None)['total_cents'];draft['amounts']=[f'{cents//100}.{cents%100:02d}']
            elif 'amounts' in changes and draft.get('hours'):
                # Valor digitado no cartão: o lançamento deixa de ser por horas. O editor sempre manda o valor, mesmo sem
                # mudança (só a descrição foi editada, por exemplo): valor igual ao do cartão mantém as horas.
                try: same=[money(v) for v in changes['amounts']]==[money(v) for v in payload.get('amounts') or []]
                except ValueError: same=False
                if same: draft['amounts']=payload['amounts']
                else: draft.pop('hours')
            if draft.get('hours') and changes.get('hours') in (None,'') and any(f in changes and changes[f]!=payload.get(f) for f in ('source','workplace_id','income_category')):
                # Cliente trocado num cartão por horas: as horas ficam e o valor passa a ser o do novo cliente, como a confirmação
                # vai gravar. Cliente que não cobra por hora não aceita horas: a pessoa corrige o valor.
                rate=self._hourly_rate(db,draft)
                if rate is None: raise ValueError(f"{draft.get('source') or 'Esse cliente'} não cobra por hora. Corrija o valor do cartão junto com a troca. Nada foi alterado.")
                cents=shift_amounts(hours_minutes(draft['hours']),rate,0,0,None)['total_cents'];draft['amounts']=[f'{cents//100}.{cents%100:02d}']
            if 'alias' in draft and any(f in changes and changes[f]!=payload.get(f) for f in ('source','workplace_id')):
                # Rei 3 (D9): mudar a origem no Corrigir tira o apelido ensinado; ele não é gravado na confirmação.
                draft.pop('alias')
            if draft.get('guided') and draft['kind'] in ('payment','pending','scheduled'):
                # A descrição automática ("Freelance a receber") acompanha o tipo de renda corrigido no cartão; a digitada fica como está.
                draft['label']=chat_rules.relabel_after_edit(payload,draft)
            db.execute('UPDATE proposals SET payload=? WHERE id=?',(json.dumps(draft),ident))
            if draft.get('guided'):
                # O resumo de uma linha é a própria mensagem do cartão: ele acompanha a edição e só fala em "local novo"
                # quando a confirmação vai mesmo cadastrar um (origem ainda sem cadastro e tipo freelance).
                entry=db.execute('SELECT * FROM ledger WHERE id=?',(draft.get('entry_id'),)).fetchone() if draft.get('entry_id') else None
                shown=draft if self._registers_place(db,draft) else {k:v for k,v in draft.items() if k!='new_workplace'}
                db.execute('UPDATE messages SET text=? WHERE proposal_id=?',(chat_rules.proposal_summary(shown,today(),dict(entry) if entry else None),ident))
            db.execute('INSERT INTO proposal_versions VALUES(?,?) ON CONFLICT(proposal_id) DO UPDATE SET revision=excluded.revision',(ident,revision+1))
        return {'id':ident,'revision':revision+1}

    def _edit_workplace_card(self, db, ident, payload, changes, revision):
        """Corrigir do cartão kind 'workplace', dentro da transação de ``edit_proposal``. Trocar para salário tira forma e prazo;
        trocar de salário para freelance ou projeto tira o dia. As conferências são as do cartão novo (``_workplace_payload``)."""
        if not set(changes) <= WORKPLACE_EDIT:
            raise ValueError('Campos de revisão inválidos.')
        draft = {**payload, **changes}
        if draft.get('category') == 'salary':
            draft.update({k: None for k in ('mode', 'payment_days') if k not in changes})
        elif payload.get('category') == 'salary' and 'pay_day' not in changes:
            draft['pay_day'] = None
        draft = self._workplace_payload(draft)
        self._workplace_clash(db, draft)
        db.execute('UPDATE proposals SET payload=? WHERE id=?', (json.dumps(draft), ident))
        summary = rei_cadastro.summary(draft) if draft.get('guided') else None
        if isinstance(summary, str) and summary.strip():
            db.execute('UPDATE messages SET text=? WHERE proposal_id=?', (summary[:400], ident))
        db.execute('INSERT INTO proposal_versions VALUES(?,?) ON CONFLICT(proposal_id) DO UPDATE SET revision=excluded.revision', (ident, revision + 1))
        return {'id': ident, 'revision': revision + 1}

    @staticmethod
    def _client_amount(mode, raw):
        """Valor do cadastro: valor da hora (obrigatório) ou valor fixo combinado (0 = varia a cada trabalho)."""
        raw = str(raw if raw is not None else "").strip()
        if mode == "fixed" and raw in ("", "0", "0,00", "0.00"):
            return 0
        if not raw:
            raise ValueError("Informe o valor da hora." if mode == "hourly" else "Informe o valor combinado ou marque que varia a cada trabalho.")
        return money(raw)

    def add_workplace(self, a):
        """Cliente novo de freelance ou projeto, com a forma de pagamento. Um tipo por nome: nomes iguais não se repetem."""
        name = str(a.get("name") or "").strip()[:100]
        mode, category = a.get("mode"), a.get("category") or "freelance"
        if category not in clients.CLIENT_CATEGORIES:
            raise ValueError("Escolha Freelance ou Projeto.")
        if not name or mode not in ("hourly", "fixed"):
            raise ValueError("Informe o nome e como esse cliente paga: por hora ou valor fixo.")
        amount = self._client_amount(mode, a.get("amount"))
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            return self._insert_workplace(db, name, mode, amount, category)

    @staticmethod
    def _insert_workplace(db, name, mode, amount, category):
        """Cadastro de cliente compartilhado pelo formulário e pelo cartão do Rei (pedido 5), dentro da transação de quem chama:
        mesma conferência de nome (um tipo por nome, pela chave do local) e mesma linha de ``workplaces``. Devolve o id."""
        clash = next((r["name"] for r in db.execute("SELECT name FROM workplaces").fetchall() if place_key(r["name"]) == place_key(name)), None)
        if clash:
            raise ValueError(NAME_CLASH.format(clash))
        Store._salary_name_clash(db, name)
        ident = uuid.uuid4().hex
        db.execute("INSERT INTO workplaces(id,name,mode,amount_cents,commission_divisor,category) VALUES(?,?,?,?,NULL,?)", (ident, name, mode, amount, category))
        return ident

    # ----------------------------------------------------------------------------------------------------------------------
    # Rei 3 (3.16.0, fatia S4): cadastro pelo Rei (pedido 5, D2, D3), apelidos (D9) e salários guardados (D3).
    def _workplace_payload(self, raw):
        """Confere e normaliza o cartão kind 'workplace' (seção 7.4 do contrato), com as regras do formulário: nome de 1 a 100
        caracteres; freelance e projeto com forma (por hora, valor obrigatório e maior que 0; fixo, 0 = varia) e prazo opcional de 0
        a 365 dias; salário com o valor do mês (0 = varia) e o dia opcional de 1 a 31, sem forma. Comissão não existe aqui (D2)."""
        if not isinstance(raw, dict) or set(raw) - set(WORKPLACE_FIELDS) - {"guided"}:
            raise ValueError("Confira os dados do cadastro.")
        category = raw.get("category")
        if category not in WORKPLACE_CATEGORIES:
            raise ValueError("Escolha Freelance, Projeto ou Salário.")
        name = str(raw.get("name") or "").strip() if isinstance(raw.get("name"), str) else ""
        if not name:
            raise ValueError("Informe o nome do cadastro.")
        if len(name) > 100:
            raise ValueError("O nome pode ter até 100 caracteres.")
        payload = {"kind": "workplace", "category": category, "name": name}
        if category == "salary":
            if raw.get("mode") not in (None, "") or raw.get("payment_days") not in (None, ""):
                raise ValueError("Salário guarda só o valor do mês e o dia do pagamento.")
            cents = self._client_amount("fixed", raw.get("amount"))
            payload.update(mode=None, amount=f"{cents // 100}.{cents % 100:02d}", payment_days=None, pay_day=self._pay_day(raw.get("pay_day")))
        else:
            if raw.get("mode") not in ("hourly", "fixed"):
                raise ValueError("Confira como esse cliente paga: por hora ou valor fixo.")
            if raw.get("pay_day") not in (None, ""):
                raise ValueError("O dia do pagamento só vale para salário.")
            if raw["mode"] == "hourly" and str(raw.get("amount") or "").strip() in ("", "0", "0,00", "0.00"):
                raise ValueError("Informe o valor da hora.")
            cents = self._client_amount(raw["mode"], raw.get("amount"))
            payload.update(mode=raw["mode"], amount=f"{cents // 100}.{cents % 100:02d}", payment_days=earnings._payment_days(raw.get("payment_days")), pay_day=None)
        if raw.get("guided") is True:
            payload["guided"] = True
        return payload

    @staticmethod
    def _pay_day(value):
        """Dia do mês em que o salário costuma cair: 1 a 31, ou None (varia)."""
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        if isinstance(value, bool) or not isinstance(value, (int, str)) or not str(value).strip().isdigit() or not 1 <= int(str(value).strip()) <= 31:
            raise ValueError("Informe o dia do pagamento, de 1 a 31.")
        return int(str(value).strip())

    @staticmethod
    def _salary_row(db, key):
        """Salário guardado com essa chave (ativo ou removido), ou None."""
        row = db.execute("SELECT value FROM meta WHERE key=?", (rei_state.SALARY_PREFIX + key,)).fetchone()
        try:
            value = json.loads(row["value"]) if row else None
        except ValueError:
            return None
        return value if isinstance(value, dict) else None

    @staticmethod
    def _salary_name_clash(db, name):
        """Um tipo por nome: o nome de um salário guardado ativo (D3) não vira cliente de freelance ou projeto, nem pelo formulário
        nem pelo cadastro junto com o lançamento."""
        salary = Store._salary_row(db, place_key(name))
        if salary and not salary.get("removed_at"):
            raise ValueError(NAME_CLASH.format(salary.get("name")))

    def _workplace_clash(self, db, payload):
        """Um tipo por nome (a mensagem do formulário): o nome do cadastro novo não pode ser o de um cliente cadastrado nem, para
        freelance e projeto, o de um salário guardado ativo. Salário já guardado com o mesmo nome também é recusado (para mudar,
        [Editar] em Empresas e ajustes)."""
        key = place_key(payload["name"])
        clash = next((r["name"] for r in db.execute("SELECT name FROM workplaces").fetchall() if place_key(r["name"]) == key), None)
        if clash:
            raise ValueError(NAME_CLASH.format(clash))
        salary = self._salary_row(db, key)
        if salary and not salary.get("removed_at"):
            if payload["category"] == "salary":
                raise ValueError(f"O salário de “{salary.get('name')}” já está guardado. Para mudar, use Editar em Empresas e ajustes. Nada foi gravado.")
            raise ValueError(NAME_CLASH.format(salary.get("name")))

    def _apply_workplace(self, db, a, proposal_id):
        """Confirmar do cartão kind 'workplace' (pedido 5), dentro da transação do ``apply``. Nenhum valor é lançado.

        Freelance e projeto: a linha de ``workplaces`` (mesma função do formulário), o acordo com o prazo (se houver), a marca
        ``created_workplace_card:base:<proposta>`` e o evento ``workplace_new`` (Desfazer de 10 s, C5). Salário (D3): a chave
        ``salary_source:base:<nome>`` (recadastrar um removido reativa e guarda o anterior em ``history``) e o evento ``salary_new``.
        """
        payload = self._workplace_payload({k: v for k, v in a.items() if k in WORKPLACE_FIELDS or k == "guided"})
        self._workplace_clash(db, payload)
        moment = datetime.now(TZ)
        at = moment.isoformat()
        name, category = payload["name"], payload["category"]
        cents = money(payload["amount"]) if payload["amount"] != "0.00" else 0
        if category != "salary":
            ident = self._insert_workplace(db, name, payload["mode"], cents, category)
            if payload["payment_days"] is not None:
                db.execute("INSERT INTO client_agreements(workplace_id,payment_days,notes,updated_at) VALUES(?,?,'',?)", (ident, payload["payment_days"], at))
            db.execute("INSERT OR IGNORE INTO meta(key,value) VALUES(?,?)", (rei_state.CREATED_CARD_PREFIX + proposal_id, json.dumps(
                {"workplace_id": ident, "category": category, "at": at, "user": None}, ensure_ascii=False)))
            after = {"id": ident, "name": name, "mode": payload["mode"], "amount_cents": cents, "category": category, "payment_days": payload["payment_days"]}
            db.execute("INSERT INTO action_events VALUES(?,?,?,?,?,?,?,?,?,0)", (uuid.uuid4().hex, proposal_id, "workplace_new", ident, None,
                                                                                json.dumps(after, ensure_ascii=False), 0, at, (moment + UNDO_WINDOW).isoformat()))
            return f"{name} entrou no cadastro de {'locais' if category == 'freelance' else 'clientes'}. Nenhum valor foi lançado."
        key = place_key(name)
        previous = self._salary_row(db, key)
        value = {"name": name, "amount_cents": cents or None, "pay_day": payload["pay_day"], "proposal_id": proposal_id, "created_at": at,
                 "user": None, "removed_at": None, "history": []}
        if previous is None:
            db.execute("INSERT INTO meta(key,value) VALUES(?,?)", (rei_state.SALARY_PREFIX + key, json.dumps(value, ensure_ascii=False)))
        else:
            # Removido antes (o ativo foi recusado em _workplace_clash): reativa, com o anterior em history. Nunca DELETE.
            kept = previous.get("history") if isinstance(previous.get("history"), list) else []
            value["history"] = kept + [{k: previous.get(k) for k in ("name", "amount_cents", "pay_day", "proposal_id", "created_at", "removed_at")}]
            db.execute("UPDATE meta SET value=? WHERE key=?", (json.dumps(value, ensure_ascii=False), rei_state.SALARY_PREFIX + key))
        db.execute("INSERT INTO action_events VALUES(?,?,?,?,?,?,?,?,?,0)", (uuid.uuid4().hex, proposal_id, "salary_new", key,
                                                                            json.dumps(previous, ensure_ascii=False) if previous is not None else None,
                                                                            json.dumps(value, ensure_ascii=False), 0, at, (moment + UNDO_WINDOW).isoformat()))
        said = f"{brl(cents)} por mês" if cents else "valor que varia"
        if payload["pay_day"]:
            said += f", costuma cair no dia {payload['pay_day']}"
        return f"Salário de {name} guardado: {said}. Nenhum valor foi lançado."

    def _alias_payload(self, raw):
        """Apelido do cartão (D9): ``{"term", "target", "target_key", "workplace_id"}``. O termo precisa poder ser apelido
        (``rei_names.alias_ok``: 3 letras ou mais, sem dígito, fora das palavras reservadas) e ser outro nome que não o alvo."""
        if not isinstance(raw, dict):
            raise ValueError("Confira o nome do lançamento.")
        term, target = raw.get("term"), raw.get("target")
        term = term.strip() if isinstance(term, str) else ""
        target = target.strip() if isinstance(target, str) else ""
        ident = raw.get("workplace_id")
        if not term or not target or len(term) > 100 or len(target) > 100 or (ident is not None and not isinstance(ident, str)):
            raise ValueError("Confira o nome do lançamento.")
        if not rei_names.alias_ok(term) or place_key(term) == place_key(target):
            raise ValueError("Esse nome não pode virar apelido. Nada foi gravado.")
        return {"term": term, "target": target, "target_key": place_key(target), "workplace_id": ident}

    def _teach_alias(self, db, alias, source, place, proposal_id):
        """Grava o apelido ensinado por [Sim, sempre] (D9), dentro da transação do lançamento confirmado. ``INSERT OR IGNORE``: um
        apelido ativo nunca é sobrescrito; um removido é reativado, com o anterior em ``history``. Sem efeito quando o lançamento
        foi confirmado com outra origem (o Corrigir tira o apelido) ou quando o termo é o nome de um cadastro (o nome exato vence)."""
        if not isinstance(alias, dict) or not isinstance(alias.get("term"), str) or place_key(source) != alias.get("target_key"):
            return False
        term_key = place_key(alias["term"])
        places = db.execute("SELECT id,name FROM workplaces").fetchall()
        if any(place_key(r["name"]) == term_key for r in places):
            return False
        target = place if place is not None else next((r for r in places if place_key(r["name"]) == place_key(source)), None)
        key = rei_state.ALIAS_PREFIX + term_key
        value = {"alias": alias["term"], "target": source, "target_key": place_key(source), "workplace_id": target["id"] if target is not None else None,
                 "proposal_id": proposal_id, "created_at": datetime.now(TZ).isoformat(), "user": None, "removed_at": None, "history": []}
        row = db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        if row is None:
            return db.execute("INSERT OR IGNORE INTO meta(key,value) VALUES(?,?)", (key, json.dumps(value, ensure_ascii=False))).rowcount > 0
        try:
            previous = json.loads(row["value"])
        except ValueError:
            return False
        if not isinstance(previous, dict) or not previous.get("removed_at"):
            return False
        kept = previous.get("history") if isinstance(previous.get("history"), list) else []
        value["history"] = kept + [{k: previous.get(k) for k in ("alias", "target", "target_key", "workplace_id", "proposal_id", "created_at", "removed_at")}]
        db.execute("UPDATE meta SET value=? WHERE key=?", (json.dumps(value, ensure_ascii=False), key))
        return True

    def remove_rei_alias(self, key, request_key):
        """``POST /api/rei-alias`` ([Remover] em "Nomes que o Rei conhece"): grava ``removed_at`` no apelido ativo. Sem apelido
        ativo com essa chave, nada muda. Nunca DELETE (D1)."""
        self._rei_request_key(request_key)
        if not isinstance(key, str) or not 1 <= len(key) <= 200:
            raise ValueError("Apelido não encontrado. Atualize a página.")
        meta_key = rei_state.ALIAS_PREFIX + key
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT value FROM meta WHERE key=?", (meta_key,)).fetchone()
            try:
                value = json.loads(row["value"]) if row else None
            except ValueError:
                value = None
            if isinstance(value, dict) and not value.get("removed_at"):
                value["removed_at"] = now().isoformat()
                db.execute("UPDATE meta SET value=? WHERE key=?", (json.dumps(value, ensure_ascii=False), meta_key))
        return {"ok": True}

    # ------------------------------------------------------------------ D13: locais que o Rei não sugere mais
    @staticmethod
    def place_off_target(state, requested, hint_key=None):
        """Local pedido por [Não sugerir mais esse local] (D13): ``{"key", "place"}``, ou None quando não é um local de trabalho
        conhecido (cadastro de freela ou projeto, origem de trabalho no histórico, ou um local já marcado). ``requested`` é o nome
        do valor do botão; "" (a pessoa escreveu "esse local") usa ``hint_key``, o local sugerido no bom dia de hoje."""
        key = place_key(requested) if requested else place_key(hint_key or "")
        if not key:
            return None
        names = {}
        for item in state.get("places_off") or []:
            if isinstance(item, dict) and item.get("key") and isinstance(item.get("place"), str):
                names.setdefault(place_key(item["key"]), item["place"])
        try:
            names.update(rei_initiatives._work_days(state)[1])
        except (TypeError, ValueError, KeyError, AttributeError):
            pass
        for place in state.get("workplaces") or []:
            if isinstance(place, dict) and place.get("name") and place.get("category") in ("freelance", "project"):
                names[place_key(place["name"])] = " ".join(str(place["name"]).split())
        return {"key": key, "place": names[key]} if key in names else None

    def today_idle_place_key(self, day=None):
        """``place_key`` do local sugerido no bom dia de hoje (marca ``rei_initiative:<hoje>``), ou None."""
        with self.connection() as db:
            row = db.execute("SELECT value FROM meta WHERE key=?", (rei_state.INITIATIVE_PREFIX + iso_day(day or today()),)).fetchone()
        try:
            mark = json.loads(row["value"]) if row else None
        except ValueError:
            return None
        return mark.get("place_key") if isinstance(mark, dict) and isinstance(mark.get("place_key"), str) else None

    def mark_place_off(self, key, place, message_id=None):
        """[Não sugerir mais esse local] (D13): grava ``rei_place_off:base:<chave>``, só por acréscimo (``INSERT OR IGNORE``). Uma
        marca ativa nunca é sobrescrita (o botão velho de outro aparelho não muda nada: ``"already"``); uma removida por [Voltar a
        sugerir] é reativada, com a anterior em ``history`` (``"again"``). Nova: ``"new"``. Nunca DELETE. Dentro da transação de
        quem chama, quando houver (a resposta do chat)."""
        meta_key = rei_state.PLACE_OFF_PREFIX + key
        value = {"place": " ".join(str(place).split())[:100], "message_id": message_id if type(message_id) is int else None,
                 "created_at": now().isoformat(), "user": None, "removed_at": None, "history": []}
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT value FROM meta WHERE key=?", (meta_key,)).fetchone()
            if row is None:
                db.execute("INSERT OR IGNORE INTO meta(key,value) VALUES(?,?)", (meta_key, json.dumps(value, ensure_ascii=False)))
                return "new"
            try:
                previous = json.loads(row["value"])
            except ValueError:
                return "already"  # linha ilegível: fica como está
            if not isinstance(previous, dict) or not previous.get("removed_at"):
                return "already"
            kept = previous.get("history") if isinstance(previous.get("history"), list) else []
            value["history"] = kept + [{k: previous.get(k) for k in ("place", "message_id", "created_at", "removed_at")}]
            db.execute("UPDATE meta SET value=? WHERE key=?", (json.dumps(value, ensure_ascii=False), meta_key))
            return "again"

    def restore_place(self, key, request_key):
        """``POST /api/rei-place-off`` ([Voltar a sugerir] em "Locais que o Rei não sugere mais", D13): grava ``removed_at`` na
        marca ativa. Sem marca ativa com essa chave, nada muda. Nunca DELETE."""
        self._rei_request_key(request_key)
        if not isinstance(key, str) or not 1 <= len(key) <= 200:
            raise ValueError("Local não encontrado. Atualize a página.")
        meta_key = rei_state.PLACE_OFF_PREFIX + key
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT value FROM meta WHERE key=?", (meta_key,)).fetchone()
            try:
                value = json.loads(row["value"]) if row else None
            except ValueError:
                value = None
            if isinstance(value, dict) and not value.get("removed_at"):
                value["removed_at"] = now().isoformat()
                db.execute("UPDATE meta SET value=? WHERE key=?", (json.dumps(value, ensure_ascii=False), meta_key))
        return {"ok": True}

    def salary_source(self, a):
        """``POST /api/salary-source`` (D3): [Editar] (valor do mês e dia; o anterior vai para ``history``) e [Remover]
        (``removed_at``) do salário guardado em Empresas e ajustes. Editar com os mesmos dados e remover um já removido não mudam
        nada. Nunca DELETE (D1). Nenhum lançamento é lido ou alterado."""
        self._rei_request_key(a.get("request_key"))
        action, key = a.get("action"), a.get("key")
        if action not in ("edit", "remove"):
            raise ValueError("Escolha Editar ou Remover.")
        if not isinstance(key, str) or not 1 <= len(key) <= 200:
            raise ValueError("Salário não encontrado. Atualize a página.")
        if action == "edit":
            cents = self._client_amount("fixed", a.get("amount"))
            pay_day = self._pay_day(a.get("pay_day"))
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            value = self._salary_row(db, key)
            if action == "remove":
                if value is not None and not value.get("removed_at"):
                    value["removed_at"] = now().isoformat()
                    db.execute("UPDATE meta SET value=? WHERE key=?", (json.dumps(value, ensure_ascii=False), rei_state.SALARY_PREFIX + key))
                return {"ok": True}
            if value is None or value.get("removed_at"):
                raise ValueError("Esse salário não está mais guardado. Atualize a página.")
            if (value.get("amount_cents"), value.get("pay_day")) == (cents or None, pay_day):
                return {"ok": True, "changed": False}
            kept = value.get("history") if isinstance(value.get("history"), list) else []
            value["history"] = kept + [{"amount_cents": value.get("amount_cents"), "pay_day": value.get("pay_day"), "until": now().isoformat()}]
            value["amount_cents"], value["pay_day"] = cents or None, pay_day
            db.execute("UPDATE meta SET value=? WHERE key=?", (json.dumps(value, ensure_ascii=False), rei_state.SALARY_PREFIX + key))
        return {"ok": True, "changed": True}

    def half_chat_draft(self):
        """Rascunho do chat qualquer que seja a idade dele (C3: o rascunho pela metade, que ``chat_draft`` já não devolve), ou
        None. Só leitura."""
        with self.connection() as db:
            row = db.execute("SELECT value FROM meta WHERE key='chat_draft'").fetchone()
        try:
            draft = json.loads(row["value"]) if row else None
        except ValueError:
            return None
        return draft if isinstance(draft, dict) else None

    def edit_workplace(self, a):
        """Muda a forma de pagamento de um cliente (Ajustes). Vale só para o que for lançado depois.

        Lançamentos e condições já gravados (``entry_terms``) e um contador já aberto ficam com o valor da época.
        ``expected`` é a forma de pagamento que a tela mostrava: se mudou nesse meio tempo, nada é gravado.
        A mudança fica registrada em ``action_events`` (entidade ``workplace``), sem desfazer.
        """
        key = a.get("request_key")
        if not isinstance(key, str) or not 1 <= len(key) <= 100:
            raise ValueError("Atualize a página antes de alterar a forma de pagamento.")
        change = self._workplace_change(a)
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            return self._change_workplace(db, change, key)

    def _workplace_change(self, raw):
        """Confere e normaliza a troca da forma de pagamento: {id, mode, amount, expected: {mode, amount_cents}}."""
        if not isinstance(raw, dict) or not isinstance(raw.get("id"), str) or not isinstance(raw.get("expected"), dict):
            raise ValueError("Cliente não encontrado. Atualize a página.")
        if raw.get("mode") not in ("hourly", "fixed"):
            raise ValueError("Escolha como esse cliente paga: por hora ou valor fixo.")
        cents = self._client_amount(raw["mode"], raw.get("amount"))
        expected = {"mode": raw["expected"].get("mode"), "amount_cents": raw["expected"].get("amount_cents")}
        return {"id": raw["id"], "mode": raw["mode"], "amount": f"{cents // 100}.{cents % 100:02d}", "expected": expected}

    def _change_workplace(self, db, change, key):
        """Grava a troca da forma de pagamento dentro da transação de quem chama (Ajustes, lançamento, agendamento ou cartão do chat).

        Se a ação que acompanha a troca for recusada, a transação inteira volta e o cadastro fica como estava (issue #45).
        A mesma chave com os mesmos dados é repetição; com outros dados, é recusada.
        """
        after = {"mode": change["mode"], "amount_cents": self._client_amount(change["mode"], change["amount"])}
        done = db.execute("SELECT entity_id,after_json FROM action_events WHERE request_key=?", ("workplace-edit:" + key,)).fetchone()
        if done:
            if done["entity_id"] != change["id"] or json.loads(done["after_json"]) != after:
                raise ValueError("Esta alteração já foi usada com outros dados. Atualize a página e confira o cadastro.")
            return {"changed": False, "repeated": True}
        place = db.execute("SELECT * FROM workplaces WHERE id=?", (change["id"],)).fetchone()
        if not place:
            raise ValueError("Cliente não encontrado. Atualize a página.")
        before = {"mode": place["mode"], "amount_cents": place["amount_cents"]}
        if change["expected"] != before:
            raise ValueError("A forma de pagamento deste cliente mudou em outra ação. Atualize e confira antes de salvar.")
        if after == before:
            return {"changed": False}
        db.execute("UPDATE workplaces SET mode=?,amount_cents=? WHERE id=?", (after["mode"], after["amount_cents"], place["id"]))
        revision = db.execute("SELECT COUNT(*) FROM action_events WHERE entity='workplace' AND entity_id=?", (place["id"],)).fetchone()[0] + 1
        moment = datetime.now(TZ).isoformat()
        db.execute("INSERT INTO action_events VALUES(?,?,?,?,?,?,?,?,?,0)", (uuid.uuid4().hex, "workplace-edit:" + key, "workplace", place["id"],
                                                                            json.dumps(before), json.dumps(after), revision, moment, moment))
        return {"changed": True}

    def export(self):
        with self.connection() as db:
            result = {"version": 2, "exported_at": datetime.now(TZ).isoformat(), "config": {**self.config, **self.goal_period()},
                    "tables": {name: [dict(r) for r in db.execute(f"SELECT * FROM {name}")] for name in ("meta", "ledger", "shifts", "tickets", "photos", "messages", "proposals", "payment_checks", "workplaces", "job_dates", "entry_versions", "entry_notes", "action_events", "agenda", "shift_settlements", "shift_agenda", "proposal_versions", "ticket_cancellations", "entry_terms", "entry_details", "client_agreements")}}
            result["config"]["monthly_goals"] = {**self.config["monthly_goals"],**{r["key"].split(":",1)[1]:int(r["value"]) for r in result["tables"]["meta"] if r["key"].startswith("monthly_goal:")}}
            overrides = {r["entry_id"]:r["status_override"] for r in result["tables"]["entry_versions"] if r["status_override"]}
            for row in result["tables"]["ledger"]:
                if row["id"] in overrides:
                    row["stored_status"] = row["status"]
                    row["status"] = overrides[row["id"]]
            return result
