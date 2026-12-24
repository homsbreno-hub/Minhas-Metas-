"""Código da versão 3.4.0, lido do Git, para os testes dos pacotes 3.4.0 e 3.5.0.

A 3.4.0 sai da main anterior ao cadastro de clientes (issue #34). Nesta branch, o código da raiz já é o da 3.5.0, que migra o
banco; por isso os testes de publicação montam a árvore e a base da 3.4.0 a partir deste commit, sem usar o código da raiz.

``METAS_COMMIT_340`` troca o commit (por exemplo, pelo commit em que o pacote 3.4.0 foi de fato gerado). O CI busca o
histórico inteiro (fetch-depth 0) para o commit estar disponível.
"""
import ast
import json
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
# main de 24/12/2026, depois das correções da revisão da 3.4.0 (PR #42) e antes da issue #34.
COMMIT_340 = os.environ.get('METAS_COMMIT_340') or 'b57b5fb9f11adfa40f1f7cea96c4cc5ba0bc4877'


def git(*args, repo=REPO):
    done = subprocess.run(('git', '-C', str(repo)) + args, capture_output=True)
    if done.returncode:
        raise RuntimeError(f'git {" ".join(args[:2])} falhou: {done.stderr.decode(errors="replace").strip()[:300]}. '
                           f'O commit da 3.4.0 ({COMMIT_340[:12]}) precisa estar no clone (git fetch --unshallow).')
    return done.stdout


def commit():
    return git('rev-parse', '--verify', COMMIT_340 + '^{commit}').decode().strip()


def read(name):
    return git('show', f'{COMMIT_340}:{name}')


def files_340():
    """Lista do pacote 3.4.0 (``FILES`` de deploy/versao-3.4.0/arquivos.py) como estava no commit."""
    tree = ast.parse(read('deploy/versao-3.4.0/arquivos.py').decode())
    values = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) and node.targets[0].id in ('PYTHON_FILES', 'STATIC_FILES'):
            if node.targets[0].id == 'PYTHON_FILES':
                values['py'] = ast.literal_eval(node.value)
            else:  # tuple('static/' + name for name in (...))
                values['static'] = tuple('static/' + name for name in ast.literal_eval(node.value.args[0].generators[0].iter))
    return values['py'] + values['static']


def extract(target, names=None):
    """Grava em ``target`` os arquivos do commit (por padrão, os do pacote 3.4.0). Devolve {nome: bytes}."""
    names = list(names or files_340())
    contents = {}
    for name in names:
        data = read(name)
        path = Path(target) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        contents[name] = data
    return contents


# Base fictícia criada pelo próprio código da 3.4.0, no formato que a hospedagem terá quando a 3.4.0 estiver no ar.
BASE_SCRIPT = r'''
import copy, json, sqlite3, sys
from pathlib import Path
code, data, config, older = Path(sys.argv[1]), Path(sys.argv[2]), json.loads(sys.argv[3]), sys.argv[4] == "1"
sys.path.insert(0, str(code))
from domain import Store
store = Store(data, copy.deepcopy(config))
place = store.add_workplace({"name": "Bar Fictício", "mode": "fixed", "amount": "100"})
for kind, amount in (("payment", "150"), ("pending", "200"), ("scheduled", "300")):
    store.apply(store.proposal({"kind": kind, "source": "Bar Fictício", "amounts": [amount], "date": "2026-12-20",
                                "label": "Fictício", "income_category": "freelance"}))
store.apply(store.proposal({"kind": "payment", "source": "Projeto Fictício", "amounts": ["900"], "date": "2026-12-15",
                            "label": "Parcela fictícia", "income_category": "project"}))
store.command({"entity": "agenda", "action": "create", "request_key": "agenda-ficticia", "state": "confirmed", "workplace_id": place,
               "date": "2026-12-18", "amount": "120", "payment_date": "2026-12-19"})
if older:
    with sqlite3.connect(data / "metas.sqlite3") as db:
        db.execute("DROP INDEX action_events_entity")  # base anterior à versão 3.4.0
        # Recebido por fora com a agenda ainda confirmada: a migração da 3.4.0 reconcilia a agenda (tabela auxiliar).
        db.execute("UPDATE ledger SET status='received',received_on='2026-12-19' WHERE request_key='agenda-ficticia'")
print("ok")
'''


def make_base(code, data, config, older=False):
    """Cria ``data/metas.sqlite3`` com o código da 3.4.0 em ``code``. ``older`` deixa a base como era antes da 3.4.0."""
    Path(data).mkdir(parents=True, exist_ok=True)
    done = subprocess.run([sys.executable, '-I', '-c', BASE_SCRIPT, str(code), str(data), json.dumps(config), '1' if older else '0'],
                          cwd=str(code), capture_output=True, text=True, timeout=300)
    if done.returncode or not done.stdout.strip().endswith('ok'):
        raise RuntimeError('a base fictícia da 3.4.0 não foi criada: ' + done.stderr.strip()[-500:])


OPEN_SCRIPT = r'''
import copy, json, sys
from pathlib import Path
code, data, config = Path(sys.argv[1]), Path(sys.argv[2]), json.loads(sys.argv[3])
sys.path.insert(0, str(code))
from domain import Store
state = Store(data, copy.deepcopy(config)).snapshot("2026-12-20")
result = {k: state[k] for k in ("received_cents", "pending_cents", "mapped_cents", "gap_cents")}
result["ledger"] = sorted([r["id"], r["source"], r["amount_cents"], r["status"], r.get("income_category")] for r in state["ledger"])
result["workplaces"] = sorted([p["id"], p["name"], p["mode"], p["amount_cents"]] for p in state["workplaces"])
print(json.dumps(result))
'''


def open_with(code, data, config):
    """Abre a base com o código em ``code`` (outro processo) e devolve totais e lançamentos, ou levanta RuntimeError com o erro."""
    done = subprocess.run([sys.executable, '-I', '-c', OPEN_SCRIPT, str(code), str(data), json.dumps(config)],
                          cwd=str(code), capture_output=True, text=True, timeout=300)
    if done.returncode:
        raise RuntimeError(done.stderr.strip().splitlines()[-1] if done.stderr.strip() else f'saída {done.returncode}')
    return json.loads(done.stdout)
