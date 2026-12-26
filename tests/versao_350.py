"""Código da versão 3.5.0 publicada, lido do Git, para os testes do pacote 3.6.0.

A 3.5.0 está no ar desde 24/12/2026, gerada do commit registrado em deploy/versao-3.5.0/publicacao.json. Os testes de
publicação da 3.6.0 montam a árvore e a base da 3.5.0 a partir desse commit, sem usar o código da raiz (que já é o da 3.6.0).

``METAS_COMMIT_350`` troca o commit. O CI busca o histórico inteiro (fetch-depth 0) para o commit estar disponível.
"""
import ast
import json
import os
import subprocess
import sys
from pathlib import Path

import versao_340

REPO = Path(__file__).resolve().parents[1]
COMMIT_350 = os.environ.get('METAS_COMMIT_350') or '4caafd940b07ee0b96f754e54bd2f3cc91a7376e'
LIST_350 = 'deploy/versao-3.5.0/arquivos.py'


def git(*args, repo=REPO):
    done = subprocess.run(('git', '-C', str(repo)) + args, capture_output=True)
    if done.returncode:
        raise RuntimeError(f'git {" ".join(args[:2])} falhou: {done.stderr.decode(errors="replace").strip()[:300]}. '
                           f'O commit da 3.5.0 ({COMMIT_350[:12]}) precisa estar no clone (git fetch --unshallow).')
    return done.stdout


def commit():
    return git('rev-parse', '--verify', COMMIT_350 + '^{commit}').decode().strip()


def read(name):
    return git('show', f'{COMMIT_350}:{name}')


def files_350():
    """Lista do pacote 3.5.0 (``FILES`` de deploy/versao-3.5.0/arquivos.py) como estava no commit."""
    values = {}
    for node in ast.parse(read(LIST_350).decode()).body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) and node.targets[0].id in ('PYTHON_FILES', 'STATIC_FILES'):
            if node.targets[0].id == 'PYTHON_FILES':
                values['py'] = ast.literal_eval(node.value)
            else:  # tuple('static/' + name for name in (...))
                values['static'] = tuple('static/' + name for name in ast.literal_eval(node.value.args[0].generators[0].iter))
    return values['py'] + values['static']


def extract(target, names=None):
    """Grava em ``target`` os arquivos do commit (por padrão, os do pacote 3.5.0). Devolve {nome: bytes}."""
    contents = {}
    for name in list(names or files_350()):
        data = read(name)
        path = Path(target) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        contents[name] = data
    return contents


# Depois dos lançamentos de base (versao_340.BASE_SCRIPT), um cliente de projeto por hora e um lançamento por horas, que só
# a 3.5.0 sabe gravar (linha em entry_terms).
PROJECT_SCRIPT = r'''
import copy, json, sys
from pathlib import Path
code, data, config = Path(sys.argv[1]), Path(sys.argv[2]), json.loads(sys.argv[3])
sys.path.insert(0, str(code))
from domain import Store
store = Store(data, copy.deepcopy(config))
place = store.add_workplace({"name": "Cliente Projeto Fictício", "category": "project", "mode": "hourly", "amount": "80"})
store.apply(store.proposal({"kind": "pending", "date": "2026-12-20", "income_category": "project", "workplace_id": place,
                            "hours": "3:30", "amounts": ["280.00"], "label": "Horas fictícias"}))
print("ok")
'''


def make_base(code, data, config):
    """Cria ``data/metas.sqlite3`` com o código da 3.5.0 em ``code``: base no esquema de clientes, com dados fictícios."""
    versao_340.make_base(code, data, config)
    done = subprocess.run([sys.executable, '-I', '-c', PROJECT_SCRIPT, str(code), str(data), json.dumps(config)],
                          cwd=str(code), capture_output=True, text=True, timeout=300)
    if done.returncode or not done.stdout.strip().endswith('ok'):
        raise RuntimeError('a base fictícia da 3.5.0 não foi criada: ' + done.stderr.strip()[-500:])


open_with = versao_340.open_with  # abre a base com o código de uma pasta e devolve totais e lançamentos


def names():
    """Arquivos do commit da 3.5.0 (caminhos do repositório)."""
    return git('ls-tree', '-r', '--name-only', COMMIT_350).decode().splitlines()
