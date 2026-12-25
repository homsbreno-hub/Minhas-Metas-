"""Base fictícia com a forma dos dados do dono, criada pelo código de uma versão (a publicada, no CI). Só dados fictícios.

Uso:
    python3 tests/homologacao/base_dono.py --codigo <pasta com o código da versão> --dados <pasta nova> [--hoje 2026-12-24]

O banco nasce com o esquema daquela versão porque é ela que o cria e grava tudo pela própria API (Store, propostas,
comandos da agenda), com o relógio fixado: ``--hoje`` é o "hoje" da base, e os trabalhos ficam em ontem, hoje e amanhã
em relação a ele. Na pasta de dados ficam também ``config.json`` (com os valores importados sem dia), ``deployment.json``
e ``owner-auth.json`` fictícios, como na hospedagem.

Conteúdo (cada item existe na base real do dono, com outros nomes e valores):
- clientes: "Central Freela", "A+ Gastronomia" e "Esfiharia Exemplo" (freelance, valor fixo), "RT166" (por hora, com
  comissão por comanda) e "Projeto Exemplo" (projeto por hora);
- lançamentos recebidos, a receber, programados, cancelado e pago antes do trabalho; salário e projeto;
- valores importados sem dia (``seed`` da configuração, com só o mês);
- agenda confirmada ontem (A+ e RT166, este com turno encerrado e comandas), hoje (Central Freela e RT166) e amanhã
  (Esfiharia, e Central Freela já paga antes), ligada a lançamentos quando há valor combinado; uma possibilidade;
- um turno de valor fixo ABERTO na Central Freela, ligado à agenda de hoje, como na produção em 24/12/2026;
- meta geral até 31/12/2026 e meta do mês.
"""
import argparse
import hashlib
import json
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

HOJE = '2026-12-24'
ORIGIN = 'https://exemplo.test'
SENHA_FICTICIA = 'senha-apenas-ficticia-123'

CONFIG = {
    'name': 'Minhas metas', 'owner': 'Pessoa fictícia', 'timezone': 'America/Sao_Paulo',
    'goal_cents': 3000000, 'goal_start': '2026-10-08', 'goal_start_estimated': False, 'goal_deadline': '2026-12-31',
    'monthly_goals': {'2026-10': 300000, '2026-11': 400000, '2026-12': 350000},
    'hourly_cents': 2200, 'closed_ticket_commission_divisor': 11, 'baseline_date': '2026-10-28', 'schedule': [],
    # Valores importados só com o mês (sem dia exato), como os que vieram da planilha do dono.
    'seed': [
        {'source': 'Central Freela', 'label': 'Importado de outubro (sem dia)', 'amount_cents': 98000, 'status': 'received',
         'received_on': '2026-10-01', 'due_on': None},
        {'source': 'A+ Gastronomia', 'label': 'Importado de novembro (sem dia)', 'amount_cents': 132000, 'status': 'received',
         'received_on': '2026-11-01', 'due_on': None},
    ],
}

SCRIPT = r'''
import copy, datetime as _dt, json, sys
from pathlib import Path
from zoneinfo import ZoneInfo
code, data, config, days = Path(sys.argv[1]).resolve(), Path(sys.argv[2]), json.loads(sys.argv[3]), json.loads(sys.argv[4])
sys.path.insert(0, str(code))
TZ = ZoneInfo("America/Sao_Paulo")


class Relogio(_dt.datetime):
    agora = None

    @classmethod
    def now(cls, tz=None):
        return cls.agora.astimezone(tz) if tz is not None else cls.agora.replace(tzinfo=None)


def fixar(texto):
    Relogio.agora = _dt.datetime.fromisoformat(texto).replace(tzinfo=TZ)


import importlib
for nome in ("domain", "operations", "clients", "monthly_goals", "general_goals", "calculations", "chat_rules"):
    modulo = importlib.import_module(nome)
    if getattr(modulo, "datetime", None) is _dt.datetime:
        modulo.datetime = Relogio
from domain import Store

H, O, A = days["hoje"], days["ontem"], days["amanha"]
chaves = iter(range(1000))
def chave():
    return "base-dono-" + str(next(chaves))

def lancar(**payload):
    return store.apply(store.proposal(payload))

def entrada(**filtro):
    for row in store.snapshot(H)["ledger"]:
        if all(row.get(k) == v for k, v in filtro.items()):
            return row
    raise SystemExit("lançamento não encontrado: " + json.dumps(filtro))

def agenda(**campos):
    store.command({"entity": "agenda", "action": "create", "request_key": chave(), "state": "confirmed", **campos})
    jobs = store.snapshot(H)["schedule"]
    return next(j for j in jobs if j["date"] == campos["date"] and j.get("workplace_id") == campos.get("workplace_id"))

# Ontem à noite: turno por hora na RT166, ligado à agenda, com comandas e comissão; fica a receber.
fixar(O + "T10:00:00")
store = Store(data, copy.deepcopy(config))
places = {p["name"]: p["id"] for p in store.snapshot(O)["workplaces"]}
store.edit_workplace({"request_key": chave(), "id": places["A+ Gastronomia"], "mode": "fixed", "amount": "220,00",
                      "expected": {"mode": "fixed", "amount_cents": 0}})
central = store.add_workplace({"name": "Central Freela", "category": "freelance", "mode": "fixed", "amount": "250,00"})
esfiharia = store.add_workplace({"name": "Esfiharia Exemplo", "category": "freelance", "mode": "fixed", "amount": "180,00"})
projeto = store.add_workplace({"name": "Projeto Exemplo", "category": "project", "mode": "hourly", "amount": "80,00"})
aplus, rt = places["A+ Gastronomia"], places["RT166"]
rt_ontem = agenda(workplace_id=rt, date=O, start_time="18:00")
fixar(O + "T23:50:00")
lancar(kind="start", date=O, start_time="18:00", workplace_id=rt, fixed_amount="", expected_end=None, agenda_id=rt_ontem["id"])
lancar(kind="tickets", amounts=["330,00", "495,00", "1.210,00"])
lancar(kind="close", date=O, end_time="23:30", workplace_id=rt, closed_total="2.035,00", payment_date=days["mais3"])

fixar(H + "T08:30:00")
# Salário e projeto.
lancar(kind="payment", income_category="salary", source="Empresa Exemplo", label="Salário de dezembro", amounts=["8.500,00"], date="2026-12-05")
lancar(kind="scheduled", income_category="salary", source="Empresa Exemplo", label="Salário de janeiro", amounts=["8.500,00"], date="2027-01-05")
lancar(kind="payment", income_category="project", source="Projeto Exemplo", workplace_id=projeto, label="Horas do projeto",
       hours="3:30", amounts=["280,00"], date="2026-12-10")
lancar(kind="pending", income_category="project", source="Projeto Exemplo", workplace_id=projeto, label="Entrega do projeto",
       amounts=["1.200,00"], date=days["mais4"])
# Freelance de valor fixo: recebido, a receber, programado sem agenda e cancelado.
lancar(kind="payment", income_category="freelance", source="Central Freela", workplace_id=central, label="Evento de sábado",
       amounts=["250,00"], date="2026-12-15", work_date="2026-12-14")
lancar(kind="pending", income_category="freelance", source="Esfiharia Exemplo", workplace_id=esfiharia, label="Rodízio",
       amounts=["180,00"], date=O, work_date=days["menos5"])
lancar(kind="scheduled", income_category="freelance", source="Central Freela", workplace_id=central, label="Evento de janeiro",
       amounts=["250,00"], date="2027-01-12", work_date="2027-01-10")
lancar(kind="pending", income_category="freelance", source="A+ Gastronomia", workplace_id=aplus, label="Jantar fechado",
       amounts=["220,00"], date=days["mais2"], work_date=days["menos3"])
cancelado = entrada(label="Jantar fechado")
store.command({"entity": "ledger", "action": "cancel", "id": cancelado["id"], "revision": cancelado["revision"], "request_key": chave()})
# Agenda: ontem (A+), hoje (Central Freela e RT166) e amanhã (Esfiharia), com valor combinado e previsão: lançamento programado.
agenda(workplace_id=aplus, date=O, start_time="11:00", amount="220,00", payment_date=days["mais5"])
central_hoje = agenda(workplace_id=central, date=H, start_time="09:00", amount="250,00", payment_date=days["mais7"])
agenda(workplace_id=rt, date=H, start_time="18:00")
agenda(workplace_id=esfiharia, date=A, start_time="18:00", amount="180,00", payment_date=days["mais3"])
# Pago antes do trabalho: Central Freela amanhã, recebido hoje.
pago = agenda(workplace_id=central, date=A, start_time="20:00", amount="250,00", payment_date=H)
row = entrada(id=pago["entry_id"])
store.command({"entity": "ledger", "action": "receive", "id": row["id"], "revision": row["revision"], "request_key": chave(), "date": H})
store.command({"entity": "agenda", "action": "create", "request_key": chave(), "state": "possible", "date": days["mais10"]})
# Turno de valor fixo aberto na Central Freela, ligado à agenda de hoje (como na produção em 24/12/2026).
fixar(H + "T10:15:00")
lancar(kind="start", date=H, start_time="09:00", workplace_id=central, fixed_amount="250,00", expected_end="17:00", agenda_id=central_hoje["id"])
state = store.snapshot(H)
assert state["active_shift"] and state["active_shift"]["workplace_id"] == central, "turno aberto não ficou na Central Freela"
print(json.dumps({"lancamentos": len(state["ledger"]), "agenda": len(state["schedule"]), "clientes": len(state["workplaces"])}))
'''


def dias(hoje):
    base = date.fromisoformat(hoje)
    deslocar = lambda n: (base + timedelta(days=n)).isoformat()
    return {'hoje': hoje, 'ontem': deslocar(-1), 'amanha': deslocar(1), 'menos3': deslocar(-3), 'menos5': deslocar(-5),
            'mais2': deslocar(2), 'mais3': deslocar(3), 'mais4': deslocar(4), 'mais5': deslocar(5), 'mais7': deslocar(7),
            'mais10': deslocar(10)}


def criar(codigo, dados, hoje=HOJE, python=None):
    """Cria a base em ``dados`` (pasta nova) com o código de ``codigo``. Devolve as contagens (sem valores)."""
    codigo, dados = Path(codigo).resolve(), Path(dados).resolve()
    if (dados / 'metas.sqlite3').exists():
        raise SystemExit(f'{dados} já tem um banco: use uma pasta nova.')
    dados.mkdir(parents=True, exist_ok=True, mode=0o700)
    feito = subprocess.run([python or sys.executable, '-I', '-B', '-c', SCRIPT, str(codigo), str(dados), json.dumps(CONFIG), json.dumps(dias(hoje))],
                           cwd=str(codigo), capture_output=True, text=True, timeout=600)
    if feito.returncode:
        raise SystemExit('A base fictícia não foi criada: ' + (feito.stderr.strip()[-2000:] or f'saída {feito.returncode}'))
    (dados / 'config.json').write_text(json.dumps(CONFIG, ensure_ascii=False, indent=2))
    (dados / 'deployment.json').write_text(json.dumps({'origin': ORIGIN}))
    sal = bytes(range(16))
    (dados / 'owner-auth.json').write_text(json.dumps({'salt': sal.hex(), 'iterations': 600000, 'password_hash': hashlib.pbkdf2_hmac(
        'sha256', SENHA_FICTICIA.encode(), sal, 600000).hex()}))
    return json.loads(feito.stdout.strip().splitlines()[-1])


def main(argv=None):
    parser = argparse.ArgumentParser(description='Cria a base fictícia com a forma dos dados do dono.')
    parser.add_argument('--codigo', required=True, help='pasta com o código da versão que cria a base (a publicada, no CI)')
    parser.add_argument('--dados', required=True, help='pasta nova para metas.sqlite3 e a configuração')
    parser.add_argument('--hoje', default=HOJE, help=f'"hoje" da base, AAAA-MM-DD (padrão {HOJE})')
    args = parser.parse_args(argv)
    print(json.dumps(criar(args.codigo, args.dados, args.hoje), ensure_ascii=False))


if __name__ == '__main__':
    main()
