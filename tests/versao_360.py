"""Código da versão 3.6.0, lido do Git, para os testes do pacote 3.6.0.

A 3.6.0 sai da ``main`` antes da área "Meus trabalhos e ganhos" (issue #29), que é publicação posterior (3.7.0). Depois da
#29, o código da raiz importa ``earnings.py`` e ``xlsx.py``, que não estão na lista da 3.6.0; por isso os testes do pacote
3.6.0 montam o código da 3.6.0 a partir de um commit fixo, e os scripts de publicação (deploy/versao-3.6.0) continuam vindo
da raiz.

O commit, nesta ordem: ``METAS_COMMIT_360``; o registrado em ``deploy/versao-3.6.0/publicacao.json`` quando a 3.6.0 for
publicada; senão, a ``main`` de antes da #29. O CI busca o histórico inteiro (fetch-depth 0).
"""
import json
import os
from pathlib import Path

import versao_350

REPO = Path(__file__).resolve().parents[1]
RECORD_360 = REPO / 'deploy' / 'versao-3.6.0' / 'publicacao.json'
# main de 24/12/2026 com o pacote da 3.6.0 (PR #44) e a issue #30 (PR #50), antes da issue #29.
MAIN_BEFORE_29 = 'fd4f749eea8fd0fdabac28575565e809ccc39b47'


def _commit():
    if os.environ.get('METAS_COMMIT_360'):
        return os.environ['METAS_COMMIT_360']
    if RECORD_360.is_file():
        recorded = json.loads(RECORD_360.read_text()).get('commit')
        if recorded:
            return recorded
    return MAIN_BEFORE_29


COMMIT_360 = _commit()


def read(name):
    return versao_350.git('show', f'{COMMIT_360}:{name}')


def names():
    """Arquivos do commit da 3.6.0 (caminhos do repositório)."""
    return versao_350.git('ls-tree', '-r', '--name-only', COMMIT_360).decode().splitlines()
