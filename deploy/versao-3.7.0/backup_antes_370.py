"""Backup manual antes da 3.7.0, além do que o instalador já faz. Só lê a aplicação; grava apenas na pasta de destino.

Uso (com o painel sem uso e nenhum contador aberto):
    python3.13 backup_antes_370.py --raiz /home/Behoms/metas --destino /home/Behoms/backups/manual-antes-3.7.0-AAAAMMDD

Copia:
  - data/metas.sqlite3 e data/access.sqlite3 pela API de backup do SQLite (cópia consistente, mesmo com o diário);
  - config.json da raiz, data/config.json e data/deployment.json (configuração, sem segredo);
  - o código no ar (arquivos .py da raiz e static/) num zip.
Não copia: data/owner-auth.json e data/openai-private.json (credenciais ficam no cofre do dono e não são tocadas pela 3.7.0),
nem data/photos (anexos; não são tocados).
Confere: PRAGMA integrity_check em cada cópia, mesma quantidade de linhas por tabela, e grava SHA256SUMS.txt.
Para sem gravar nada se faltar um dos 2 bancos ou um dos 3 arquivos de configuração (por exemplo, --raiz digitada errado).
Se algo falhar depois de criar a pasta de destino (cópia que não confere, zip sem nenhum .py), apaga a pasta que ele mesmo
criou e para com ERRO. Só imprime "OK" na última linha quando tudo conferiu.
Não imprime conteúdo de nenhum arquivo. Pasta e arquivos com permissão só do dono (700/600).
"""
import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import sys
import zipfile
from contextlib import closing
from pathlib import Path


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def copy_db(source, dest):
    with closing(sqlite3.connect('file:' + str(source) + '?mode=ro', uri=True, timeout=30)) as src, closing(sqlite3.connect(str(dest))) as dst:
        src.backup(dst)
        integrity = dst.execute('PRAGMA integrity_check').fetchone()[0]
        tables = [r[0] for r in src.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        counts = {t: src.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in tables}
        copied = {t: dst.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in tables}
    dest.chmod(0o600)
    if integrity != 'ok' or counts != copied:
        raise SystemExit(f'ERRO: a cópia de {source.name} não conferiu (integrity_check={integrity}). Não siga com a publicação.')
    return {'integrity_check': integrity, 'tabelas': len(tables), 'linhas': sum(counts.values())}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--raiz', required=True)
    ap.add_argument('--destino', required=True)
    a = ap.parse_args()
    root, dest = Path(a.raiz), Path(a.destino)
    if dest.exists():
        raise SystemExit(f'ERRO: {dest} já existe. Use outra pasta; nada foi gravado.')
    if (root / 'data' / 'metas.sqlite3-journal').exists():
        raise SystemExit('ERRO: há uma gravação em andamento ou interrompida (metas.sqlite3-journal). Feche o painel e tente de novo.')
    dbs = ('metas.sqlite3', 'access.sqlite3')
    configs = (('config.json', 'config-raiz.json'), ('data/config.json', 'data-config.json'), ('data/deployment.json', 'data-deployment.json'))
    missing = [f'data/{n}' for n in dbs if not (root / 'data' / n).is_file()] + [rel for rel, _ in configs if not (root / rel).is_file()]
    if missing:
        raise SystemExit(f'ERRO: não encontrei {", ".join(missing)} em {root}. Confira a --raiz. Nada foi gravado. Não siga com a publicação.')
    dest.mkdir(parents=True, mode=0o700)
    try:
        report = {}
        for name in dbs:
            report[name] = copy_db(root / 'data' / name, dest / name)
        for rel, target in configs:
            shutil.copy2(root / rel, dest / target)
            (dest / target).chmod(0o600)
            report[rel] = 'copiado'
        code = sorted(p for p in root.glob('*.py') if p.is_file()) + sorted(p for p in (root / 'static').rglob('*') if p.is_file())
        if not any(p.suffix == '.py' for p in code):
            raise SystemExit(f'ERRO: nenhum arquivo .py em {root}. Não siga com a publicação.')
        with zipfile.ZipFile(dest / 'codigo.zip', 'w', zipfile.ZIP_DEFLATED) as z:
            for p in code:
                z.write(p, str(p.relative_to(root)))
        (dest / 'codigo.zip').chmod(0o600)
        report['codigo.zip'] = f'{len(code)} arquivos'
        sums = [f'{sha256(p)}  {p.name}' for p in sorted(dest.iterdir()) if p.is_file()]
        (dest / 'SHA256SUMS.txt').write_text('\n'.join(sums) + '\n')
        (dest / 'SHA256SUMS.txt').chmod(0o600)
    except BaseException as exc:
        shutil.rmtree(dest, ignore_errors=True)
        if isinstance(exc, SystemExit):
            raise SystemExit(f'{exc} A pasta {dest} foi apagada (era só deste backup incompleto).')
        raise SystemExit(f'ERRO: {type(exc).__name__}. A pasta {dest} foi apagada (era só deste backup incompleto). Não siga com a publicação.')
    print(json.dumps({'destino': str(dest), 'conferencia': report}, ensure_ascii=False, indent=1))
    print('SHA256SUMS.txt gravado. Para conferir depois: cd', dest, '&& sha256sum -c SHA256SUMS.txt')
    print('OK')


if __name__ == '__main__':
    main()
