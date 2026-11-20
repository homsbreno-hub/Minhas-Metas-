"""Atualiza somente cinco arquivos de interface. Nenhuma migracao ou gravacao financeira."""
import ast
import hashlib
import json
import os
import sqlite3
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ALLOWED = {'server.py', 'static/index.html', 'static/app.js',
           'static/display-mode.css', 'static/display-mode.js'}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def database_digest(connection):
    # iterdump inclui esquema e todos os registros; somente o hash e retornado.
    result = hashlib.sha256()
    for line in connection.iterdump():
        result.update(line.encode('utf-8'))
        result.update(b'\n')
    return result.hexdigest()


def atomic_write(path, data):
    temporary = path.with_name(path.name + '.revisao-tmp')
    with temporary.open('wb') as output:
        output.write(data)
        output.flush()
        os.fsync(output.fileno())
    temporary.chmod(0o644)
    os.replace(temporary, path)


def install(archive, root):
    root = root.resolve()
    with zipfile.ZipFile(archive) as package:
        manifest = json.loads(package.read('manifest.json'))
        if set(manifest['files']) != ALLOWED:
            raise RuntimeError('O pacote deve conter exatamente os cinco arquivos autorizados.')
        payload = {name: package.read('payload/' + name) for name in ALLOWED}
    for name, expected in manifest['baseline'].items():
        target = root / name
        if not target.is_file() or digest(target.read_bytes()) != expected:
            raise RuntimeError('A versao publicada mudou. Reconciliar antes de instalar: ' + name)
    previous = {}
    for name, data in payload.items():
        target = root / name
        previous[name] = target.read_bytes() if target.exists() else None
        if digest(data) != manifest['files'][name]['after']:
            raise RuntimeError('Conteudo invalido no pacote: ' + name)
        actual = digest(previous[name]) if previous[name] is not None else None
        if actual != manifest['files'][name]['before']:
            raise RuntimeError('Arquivo divergiu da base: ' + name)
        if name.endswith('.py'):
            ast.parse(data.decode('utf-8'), filename=name)
    database = root / 'data/metas.sqlite3'
    if not database.is_file():
        raise RuntimeError('Banco existente nao encontrado; nenhuma alteracao realizada.')
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    backup = root.parent / 'backups' / ('antes-layout-pos-login-' + stamp)
    backup.mkdir(parents=True, mode=0o700)
    backup.chmod(0o700)
    connection = sqlite3.connect(database.as_uri() + '?mode=rw', uri=True, timeout=30)
    replaced = []
    try:
        # Bloqueia outras escritas somente durante o backup e a troca de codigo.
        # Nenhum INSERT, UPDATE, DELETE, CREATE ou migracao e executado.
        connection.execute('BEGIN IMMEDIATE')
        before = database_digest(connection)
        with sqlite3.connect(database.as_uri() + '?mode=ro', uri=True) as reader:
            with sqlite3.connect(backup / 'metas.sqlite3') as destination:
                reader.backup(destination)
                if destination.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                    raise RuntimeError('O backup do banco nao passou na integridade.')
                if database_digest(destination) != before:
                    raise RuntimeError('O backup nao corresponde ao banco atual.')
        # Codigo completo conhecido; configuracao, fotos e recursos ficam so no
        # backup privado. Senhas, chaves e sessoes nao sao lidas nem alteradas.
        names = set(manifest['baseline'])
        names.update(name for name in ALLOWED if previous[name] is not None)
        for name in ('data/config.json', 'data/deployment.json'):
            if (root / name).is_file():
                names.add(name)
        for directory in ('data/photos', 'data/resources', 'resources'):
            if (root / directory).is_dir():
                names.update(str(p.relative_to(root)) for p in (root / directory).rglob('*') if p.is_file())
        with zipfile.ZipFile(backup / 'arquivos-anteriores.zip', 'w', zipfile.ZIP_DEFLATED) as output:
            for name in sorted(names):
                output.write(root / name, name)
        (backup / 'reversao.json').write_text(json.dumps({name: data is not None for name, data in previous.items()}, indent=2) + '\n')
        for name, data in payload.items():
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            atomic_write(target, data)
            replaced.append(name)
        if database_digest(connection) != before:
            raise RuntimeError('O banco divergiu durante a atualizacao.')
        if connection.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise RuntimeError('Integridade do banco reprovada.')
        for name, data in payload.items():
            if (root / name).read_bytes() != data:
                raise RuntimeError('Arquivo nao corresponde ao pacote: ' + name)
        receipt = {'status': 'instalado_aguardando_reload', 'backup': str(backup),
                   'arquivos_atualizados': len(payload), 'banco_preservado': True,
                   'integridade': 'ok', 'pacote_sha256': digest(archive.read_bytes())}
        (backup / 'recibo.json').write_text(json.dumps(receipt, indent=2) + '\n')
        print(json.dumps(receipt, ensure_ascii=False))
        return receipt
    except Exception:
        for name in reversed(replaced):
            if previous[name] is None:
                (root / name).unlink(missing_ok=True)
            else:
                atomic_write(root / name, previous[name])
        raise
    finally:
        connection.rollback()
        connection.close()
        for path in backup.rglob('*'):
            path.chmod(0o700 if path.is_dir() else 0o600)


if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit('Uso: python3 instalar_revisao.py pacote.zip')
    install(Path(sys.argv[1]).resolve(), Path(os.environ.get('METAS_DEPLOY_ROOT', '/home/Behoms/metas')))
