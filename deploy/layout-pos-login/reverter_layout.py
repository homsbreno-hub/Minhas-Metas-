"""Restaura somente os arquivos de interface; nunca restaura ou altera o banco."""
import json
import os
import sys
import zipfile
from pathlib import Path
from instalar_revisao import ALLOWED, atomic_write

root = Path(os.environ.get('METAS_DEPLOY_ROOT', '/home/Behoms/metas')).resolve()
backup = Path(sys.argv[1]).resolve()
previous = json.loads((backup / 'reversao.json').read_text())
if set(previous) != ALLOWED:
    raise SystemExit('Lista de reversao invalida.')
with zipfile.ZipFile(backup / 'arquivos-anteriores.zip') as source:
    # Le tudo antes da primeira alteracao para detectar backup incompleto.
    payload = {name: source.read(name) for name, existed in previous.items() if existed}
for name, existed in previous.items():
    if existed:
        atomic_write(root / name, payload[name])
    else:
        (root / name).unlink(missing_ok=True)
print('Codigo anterior restaurado. Banco, historicos e credenciais preservados. Fazer Reload na aba Web.')
