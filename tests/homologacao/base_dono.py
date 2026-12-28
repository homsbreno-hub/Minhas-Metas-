"""Base fictícia com a forma dos dados do dono, criada pelo código de uma versão. Só dados fictícios.

Uso:
    python3 tests/homologacao/base_dono.py --codigo <pasta com o código> --dados <pasta nova> [--hoje 2026-12-24] [--turno fixo]

O código que cria a base é sempre o da 3.5.0 (commit ``versao_publicada.BASE_COMMIT``, 4caafd9): é ele que deixa a base na
forma que a produção tem hoje, inclusive o turno de valor fixo aberto pela agenda, que versões com o PR #47 recusam. A
versão publicada do momento abre essa base depois (o verificador começa por isso), como aconteceria no ar.

O banco nasce com o esquema daquela versão porque é ela que o cria e grava tudo pela própria API (Store, propostas,
comandos da agenda), com o relógio fixado: ``--hoje`` é o "hoje" da base, e todas as datas são relativas a ele (qualquer
dia funciona). Na pasta de dados ficam também ``config.json`` (com os valores importados sem dia), ``deployment.json`` e
``owner-auth.json`` fictícios, como na hospedagem. A pasta só aparece quando a base está completa: se algo falha, nada fica.

Conteúdo (cada item existe na base real do dono, com outros nomes e valores):
- clientes: "Central Freela", "A+ Gastronomia", "Esfiharia Exemplo" e "Buffet Exemplo" (freelance, valor fixo; o Buffet
  sem valor cadastrado), "RT166" (por hora, com comissão por comanda) e "Projeto Exemplo" (projeto por hora);
- lançamentos recebidos, a receber (um vencido), programados, cancelado e pago antes do trabalho; salário e projeto; uma
  nota num lançamento e uma proposta do chat ainda sem resposta;
- valores importados sem dia (``seed`` da configuração, com só o mês);
- agenda: ontem (A+, e RT166 com turno encerrado e comandas), hoje (Central Freela e RT166), amanhã (Esfiharia, Central
  Freela já paga antes, RT166 e Buffet sem valor), ligada a lançamentos quando há valor combinado; uma possibilidade;
- um turno ABERTO (``--turno``): ``fixo`` (padrão, como na produção em 24/12/2026) é o de valor fixo na Central Freela,
  ligado à agenda de hoje; ``fixo-sem-vinculo`` é o mesmo turno sem vínculo com a agenda e com valor diferente do agendado;
  ``hora`` é um turno por hora na RT166, ligado à agenda de hoje, com comandas cuja comissão arredonda (a soma dividida
  por 33 deixa resto de 17 ou mais); ``pago-antes`` é um turno de valor fixo na Esfiharia, aberto pelo botão geral, de um
  trabalho de hoje já recebido ontem sem agenda; ``pago-antes-agenda`` é o mesmo, com o trabalho na agenda (concluído pelo
  recebimento) e o turno aberto por ela; ``hora-pago-parcial`` é um turno por hora na RT166, ligado à agenda de hoje, com um
  pagamento de parte do trabalho lançado durante o turno (decisão 1 do dono na #58: a diferença entra a receber);
  ``hora-lancado-antes`` é um turno por hora na RT166, ligado à agenda de hoje, com R$ 80 programados do mesmo trabalho lançados
  antes do turno e comandas que levam o turno acima disso (decisão 5: a diferença entra a receber); ``projeto-aberto`` é o
  contador de um projeto por hora (Projeto Exemplo) aberto, sem agenda: as horas são de projeto e nunca entram na meta mensal;
- um recebido no começo do mês por um trabalho do último dia do mês anterior (a meta do mês conta pelo recebimento);
- meta geral até 31/12/2026 e meta do mês.
"""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

HOJE = '2026-12-24'
TURNOS = ('fixo', 'fixo-sem-vinculo', 'hora', 'pago-antes', 'pago-antes-agenda', 'hora-pago-parcial', 'hora-lancado-antes', 'projeto-aberto')
ORIGIN = 'https://exemplo.test'
SENHA_FICTICIA = 'senha-apenas-ficticia-123'
EMAIL_FICTICIO = 'pessoa@exemplo.invalid'
APELIDO_FICTICIO = 'Pessoa fictícia'


def config_para(hoje):
    """Configuração fictícia; os valores importados sem dia ficam no dia 1 de dois meses e de um mês antes de ``hoje``."""
    base = date.fromisoformat(hoje).replace(day=1)
    antes = (base - timedelta(days=1)).replace(day=1)
    dois = (antes - timedelta(days=1)).replace(day=1)
    metas = {'2026-10': 300000, '2026-11': 400000, '2026-12': 350000}
    metas.setdefault(hoje[:7], 350000)
    return {
        'name': 'Minhas metas', 'owner': 'Pessoa fictícia', 'timezone': 'America/Sao_Paulo',
        'goal_cents': 3000000, 'goal_start': min('2026-10-08', dois.isoformat()), 'goal_start_estimated': False, 'goal_deadline': '2026-12-31',
        'monthly_goals': metas, 'hourly_cents': 2200, 'closed_ticket_commission_divisor': 11, 'baseline_date': '2026-10-28', 'schedule': [],
        'seed': [
            {'source': 'Central Freela', 'label': 'Importado (sem dia)', 'amount_cents': 98000, 'status': 'received',
             'received_on': dois.isoformat(), 'due_on': None},
            {'source': 'A+ Gastronomia', 'label': 'Importado (sem dia)', 'amount_cents': 132000, 'status': 'received',
             'received_on': antes.isoformat(), 'due_on': None},
        ],
    }


CONFIG = config_para(HOJE)

SCRIPT = r'''
import copy, datetime as _dt, json, sys
from pathlib import Path
from zoneinfo import ZoneInfo
code, data, config, days, turno = Path(sys.argv[1]).resolve(), Path(sys.argv[2]), json.loads(sys.argv[3]), json.loads(sys.argv[4]), sys.argv[5]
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
buffet = store.add_workplace({"name": "Buffet Exemplo", "category": "freelance", "mode": "fixed", "amount": "0"})
projeto = store.add_workplace({"name": "Projeto Exemplo", "category": "project", "mode": "hourly", "amount": "80,00"})
aplus, rt = places["A+ Gastronomia"], places["RT166"]
rt_ontem = agenda(workplace_id=rt, date=O, start_time="18:00")
fixar(O + "T23:50:00")
lancar(kind="start", date=O, start_time="18:00", workplace_id=rt, fixed_amount="", expected_end=None, agenda_id=rt_ontem["id"])
lancar(kind="tickets", amounts=["330,00", "495,00", "1.210,00"])
lancar(kind="close", date=O, end_time="23:30", workplace_id=rt, closed_total="2.035,00", payment_date=days["mais3"])

fixar(H + "T08:30:00")
# Salário e projeto.
lancar(kind="payment", income_category="salary", source="Empresa Exemplo", label="Salário do mês", amounts=["8.500,00"], date=days["menos19"])
lancar(kind="scheduled", income_category="salary", source="Empresa Exemplo", label="Salário do mês seguinte", amounts=["8.500,00"], date=days["mais12"])
lancar(kind="payment", income_category="project", source="Projeto Exemplo", workplace_id=projeto, label="Horas do projeto",
       hours="3:30", amounts=["280,00"], date=days["menos14"])
lancar(kind="pending", income_category="project", source="Projeto Exemplo", workplace_id=projeto, label="Entrega do projeto",
       amounts=["1.200,00"], date=days["mais4"])
# Freelance de valor fixo: recebido (com nota), a receber vencido, programado sem agenda e cancelado.
lancar(kind="payment", income_category="freelance", source="Central Freela", workplace_id=central, label="Evento de sábado",
       amounts=["250,00"], date=days["menos9"], work_date=days["menos10"], notes="Nota fictícia: pago no caixa")
lancar(kind="pending", income_category="freelance", source="Esfiharia Exemplo", workplace_id=esfiharia, label="Rodízio",
       amounts=["180,00"], date=O, work_date=days["menos5"])
lancar(kind="scheduled", income_category="freelance", source="Central Freela", workplace_id=central, label="Evento do mês seguinte",
       amounts=["250,00"], date=days["mais19"], work_date=days["mais17"])
# Trabalho no último dia do mês anterior, recebido no começo deste mês: a meta do mês conta pelo mês do recebimento.
lancar(kind="payment", income_category="freelance", source="A+ Gastronomia", workplace_id=aplus, label="Virada do mês",
       amounts=["220,00"], date=days["dia2_mes"], work_date=days["fim_mes_anterior"])
lancar(kind="pending", income_category="freelance", source="A+ Gastronomia", workplace_id=aplus, label="Jantar fechado",
       amounts=["220,00"], date=days["mais2"], work_date=days["menos3"])
cancelado = entrada(label="Jantar fechado")
store.command({"entity": "ledger", "action": "cancel", "id": cancelado["id"], "revision": cancelado["revision"], "request_key": chave()})
# Agenda: ontem (A+), hoje (Central Freela e RT166) e amanhã (Esfiharia, RT166 e Buffet sem valor).
agenda(workplace_id=aplus, date=O, start_time="11:00", amount="220,00", payment_date=days["mais5"])
central_hoje = agenda(workplace_id=central, date=H, start_time="09:00", amount="250,00", payment_date=days["mais7"])
rt_hoje = agenda(workplace_id=rt, date=H, start_time="18:00")
agenda(workplace_id=esfiharia, date=A, start_time="18:00", amount="180,00", payment_date=days["mais3"])
agenda(workplace_id=rt, date=A, start_time="18:00")
agenda(workplace_id=buffet, date=A, start_time="19:00")
# Pago antes do trabalho: Central Freela amanhã, recebido hoje.
pago = agenda(workplace_id=central, date=A, start_time="20:00", amount="250,00", payment_date=H)
row = entrada(id=pago["entry_id"])
store.command({"entity": "ledger", "action": "receive", "id": row["id"], "revision": row["revision"], "request_key": chave(), "date": H})
store.command({"entity": "agenda", "action": "create", "request_key": chave(), "state": "possible", "date": days["mais10"]})
# Proposta do chat ainda sem resposta.
proposta = store.proposal({"kind": "pending", "income_category": "freelance", "source": "Esfiharia Exemplo", "amounts": ["90,00"],
                           "date": days["mais3"], "label": "Proposta fictícia"})
store.message("assistant", "Confira os dados do lançamento.", proposal_id=proposta, request_key="proposal:" + proposta)
# Turno aberto.
if turno == "fixo":  # como na produção em 24/12/2026: valor fixo na Central Freela, ligado à agenda de hoje
    fixar(H + "T10:15:00")
    lancar(kind="start", date=H, start_time="09:00", workplace_id=central, fixed_amount="250,00", expected_end="17:00", agenda_id=central_hoje["id"])
elif turno == "fixo-sem-vinculo":  # pelo botão geral, sem agenda, com valor combinado diferente do agendado
    fixar(H + "T10:15:00")
    lancar(kind="start", date=H, start_time="09:00", workplace_id=central, fixed_amount="300,00", expected_end="17:00")
elif turno == "pago-antes":  # Esfiharia: recebido ontem pelo trabalho de hoje, sem agenda; turno de hoje pelo botão geral
    fixar(O + "T21:00:00")
    lancar(kind="payment", income_category="freelance", source="Esfiharia Exemplo", workplace_id=esfiharia, label="Adiantado",
           amounts=["180,00"], date=O, work_date=H)
    fixar(H + "T10:15:00")
    lancar(kind="start", date=H, start_time="09:00", workplace_id=esfiharia, fixed_amount="180,00", expected_end="17:00")
elif turno == "pago-antes-agenda":  # Esfiharia hoje pela agenda, recebido ontem (antes do trabalho); turno aberto pela agenda
    esf_hoje = agenda(workplace_id=esfiharia, date=H, start_time="09:00", amount="180,00", payment_date=H)
    row = entrada(id=esf_hoje["entry_id"])
    store.command({"entity": "ledger", "action": "receive", "id": row["id"], "revision": row["revision"], "request_key": chave(), "date": O})
    fixar(H + "T10:15:00")
    lancar(kind="start", date=H, start_time="09:00", workplace_id=esfiharia, fixed_amount="180,00", expected_end="17:00", agenda_id=esf_hoje["id"])
elif turno == "hora-pago-parcial":  # RT166 por hora pela agenda; durante o turno, R$ 20,00 recebidos pelo mesmo trabalho
    fixar(H + "T18:00:30")
    lancar(kind="start", date=H, start_time="18:00", workplace_id=rt, fixed_amount="", expected_end="23:00", agenda_id=rt_hoje["id"])
    fixar(H + "T18:40:00")
    lancar(kind="payment", income_category="freelance", source="RT166", workplace_id=rt, label="Parte paga no turno",
           amounts=["20,00"], date=H, work_date=H)
    # Marca que as versões com a #58 gravam ao abrir o turno: os lançamentos que já existiam (nenhum). Com ela, o pagamento acima
    # conta como feito durante o turno, como se o turno tivesse sido aberto por uma dessas versões. A 3.5.0 não lê esta chave.
    import sqlite3 as _sqlite
    with _sqlite.connect(str(data / "metas.sqlite3")) as _db:
        _db.execute("INSERT INTO meta VALUES(?,?)", ("shift_entries:" + store.snapshot(H)["active_shift"]["id"], "[]"))
elif turno == "projeto-aberto":  # contador de projeto por hora ABERTO (Projeto Exemplo, R$ 80/h), sem agenda
    fixar(H + "T14:30:00")
    lancar(kind="start", date=H, start_time="13:00", workplace_id=projeto, fixed_amount="", expected_end=None)
elif turno == "hora-lancado-antes":  # RT166: R$ 80 programados do trabalho de hoje, lançados ANTES do turno; turno por hora pela agenda
    fixar(H + "T17:00:00")
    # Programado (não conclui a agenda, que continua confirmada para o turno), com pagamento previsto para depois de amanhã.
    lancar(kind="scheduled", income_category="freelance", source="RT166", workplace_id=rt, label="Combinado antes do turno",
           amounts=["80,00"], date=days["mais2"], work_date=H)
    fixar(H + "T20:30:00")
    lancar(kind="start", date=H, start_time="18:00", workplace_id=rt, fixed_amount="", expected_end="23:00", agenda_id=rt_hoje["id"])
    # Comandas: o turno passa dos R$ 80 (2.326,61 / 33 = 70,503 de comissão, arredonda para 70,50).
    lancar(kind="tickets", amounts=["1.500,00", "826,61"])
else:  # por hora na RT166, ligado à agenda de hoje, com comandas cuja comissão arredonda (680,63 / 33 = 20,6252)
    fixar(H + "T20:30:00")
    lancar(kind="start", date=H, start_time="18:00", workplace_id=rt, fixed_amount="", expected_end="23:00", agenda_id=rt_hoje["id"])
    lancar(kind="tickets", amounts=["412,00", "268,63"])
state = store.snapshot(H)
assert state["active_shift"], "o turno aberto não ficou aberto"
print(json.dumps({"lancamentos": len(state["ledger"]), "agenda": len(state["schedule"]), "clientes": len(state["workplaces"])}))
'''


def dias(hoje):
    base = date.fromisoformat(hoje)
    deslocar = lambda n: (base + timedelta(days=n)).isoformat()
    nomes = {'hoje': 0, 'ontem': -1, 'amanha': 1}
    nomes.update({f'menos{n}': -n for n in (3, 5, 9, 10, 14, 19)})
    nomes.update({f'mais{n}': n for n in (2, 3, 4, 5, 7, 10, 12, 17, 19)})
    saida = {nome: deslocar(n) for nome, n in nomes.items()}
    primeiro = base.replace(day=1)
    saida['fim_mes_anterior'] = (primeiro - timedelta(days=1)).isoformat()
    saida['dia2_mes'] = min(base, primeiro + timedelta(days=1)).isoformat()
    return saida


def criar(codigo, dados, hoje=HOJE, turno='fixo', python=None):
    """Cria a base em ``dados`` (pasta nova ou vazia) com o código de ``codigo``. Devolve as contagens (sem valores).

    A base é montada numa pasta ao lado e só passa a ``dados`` quando está completa: uma falha não deixa banco parcial."""
    if turno not in TURNOS:
        raise SystemExit(f'--turno: use {", ".join(TURNOS)}.')
    date.fromisoformat(hoje)
    codigo, dados = Path(codigo).resolve(), Path(dados).resolve()
    if dados.exists() and any(dados.iterdir()):
        raise SystemExit(f'{dados} já tem arquivos: use uma pasta nova.')
    dados.parent.mkdir(parents=True, exist_ok=True)
    parcial = Path(tempfile.mkdtemp(prefix='.base-parcial-', dir=str(dados.parent)))
    try:
        config = config_para(hoje)
        feito = subprocess.run([python or sys.executable, '-I', '-B', '-c', SCRIPT, str(codigo), str(parcial), json.dumps(config),
                                json.dumps(dias(hoje)), turno], cwd=str(codigo), capture_output=True, text=True, timeout=600)
        if feito.returncode:
            raise SystemExit('A base fictícia não foi criada (nada ficou em ' + str(dados) + '): '
                             + (feito.stderr.strip()[-2000:] or f'saída {feito.returncode}'))
        (parcial / 'config.json').write_text(json.dumps(config, ensure_ascii=False, indent=2))
        (parcial / 'deployment.json').write_text(json.dumps({'origin': ORIGIN}))
        sal = bytes(range(16))
        (parcial / 'owner-auth.json').write_text(json.dumps({'salt': sal.hex(), 'iterations': 600000, 'password_hash': hashlib.pbkdf2_hmac(
            'sha256', SENHA_FICTICIA.encode(), sal, 600000).hex()}))
        if dados.exists():
            dados.rmdir()
        parcial.rename(dados)
        dados.chmod(0o700)
    finally:
        shutil.rmtree(parcial, ignore_errors=True)
    return json.loads(feito.stdout.strip().splitlines()[-1])


def criar_usuario(script, raiz, senha=SENHA_FICTICIA, email=EMAIL_FICTICIO, apelido=APELIDO_FICTICIO, final=None):
    """Usuário 1 fictício pelo ``criar_usuario_dono.py`` dado (o do pacote extraído, em ``scripts/``, como na hospedagem), com as
    respostas injetadas por chamada Python, sobre a hospedagem fictícia ``raiz`` (a pasta com ``data/``). Opcional: só para as
    versões com entrada por e-mail (#80). ``final``: (e-mail, senha) da conferência de ponta a ponta, quando diferentes.
    Devolve (código de saída, saída do script, só com dados fictícios)."""
    import importlib.util
    import io
    spec = importlib.util.spec_from_file_location('criar_usuario_dono_ensaio', str(script))
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    saida = io.StringIO()
    email_final, senha_final = final or (email, senha)
    codigo = modulo.main(['--raiz', str(raiz)], entrada=[senha, email, email, apelido, email_final, senha_final], saida=saida)
    return codigo, saida.getvalue()


def main(argv=None):
    parser = argparse.ArgumentParser(description='Cria a base fictícia com a forma dos dados do dono.')
    parser.add_argument('--codigo', required=True, help='pasta com o código que cria a base (o da 3.5.0, commit 4caafd9)')
    parser.add_argument('--dados', required=True, help='pasta nova para metas.sqlite3 e a configuração')
    parser.add_argument('--hoje', default=HOJE, help=f'"hoje" da base, AAAA-MM-DD (padrão {HOJE})')
    parser.add_argument('--turno', default='fixo', choices=TURNOS, help='turno aberto (padrão: fixo, como na produção)')
    args = parser.parse_args(argv)
    print(json.dumps(criar(args.codigo, args.dados, args.hoje, args.turno), ensure_ascii=False))


if __name__ == '__main__':
    main()
