"""Gera o pacote de publicação da versão 3.4.0 a partir de um commit, sem tocar em dados nem na hospedagem.

Uso, na raiz do repositório:
    python3 deploy/versao-3.4.0/gerar_pacote.py [--commit main] [--saida pasta]

O pacote (zip) contém só os arquivos de código da lista explícita em arquivos.py, tirados do commit com git archive,
mais os scripts de instalação e reversão do mesmo commit e um manifesto com o sha256 de cada arquivo. O zip é
reprodutível: o mesmo commit gera o mesmo sha256, que é impresso e gravado ao lado do pacote.
"""
import argparse
import io
import json
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from arquivos import FILES, SCRIPTS, VERSION, safe_path, sha256  # noqa: E402

HERE = 'deploy/versao-3.4.0/'
# Arquivos que só existem a partir da 3.5.0. Um commit com eles não gera o pacote da 3.4.0.
NEWER = ('clients.py',)
# Data fixa nas entradas do zip: o conteúdo decide o sha256, não a hora em que o pacote foi gerado.
ZIP_TIME = (2026, 1, 1, 0, 0, 0)


def git(repo, *args):
    done = subprocess.run(('git', '-C', str(repo)) + args, capture_output=True)
    if done.returncode:
        raise SystemExit('git ' + ' '.join(args[:2]) + ' falhou: ' + done.stderr.decode(errors='replace').strip()[:300])
    return done.stdout


def read_commit(repo, commit, names):
    """Lê os arquivos pedidos do commit (git archive). Falta de qualquer um interrompe a geração."""
    present = set(git(repo, 'ls-tree', '-r', '--name-only', commit).decode().splitlines())
    absent = [name for name in names if name not in present]
    if absent:
        raise SystemExit('Arquivos ausentes no commit: ' + ', '.join(absent))
    raw = git(repo, 'archive', '--format=tar', commit, '--', *names)
    found = {}
    with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
        for member in archive.getmembers():
            if member.isfile():
                found[member.name] = archive.extractfile(member).read()
    missing = [name for name in names if name not in found]
    if missing:
        raise SystemExit('Arquivos ausentes no commit: ' + ', '.join(missing))
    return found


def published_baseline(repo, commit):
    """sha256 do código publicado em 20/11/2026 (revisão pós-login e troca de texto), conforme os registros do repositório.

    O instalador compara a hospedagem com esta base antes de trocar qualquer arquivo.
    """
    records = read_commit(repo, commit, ['deploy/layout-pos-login/manifest.json', 'deploy/texto-meta-20261120/publicacao.json'])
    layout = json.loads(records['deploy/layout-pos-login/manifest.json'])
    text = json.loads(records['deploy/texto-meta-20261120/publicacao.json'])
    baseline = dict(layout['baseline'])
    baseline.update({name: item['after'] for name, item in layout['files'].items()})
    baseline[text['file']] = text['sha256']
    return dict(sorted(baseline.items()))


def build(repo, commit):
    """Devolve (nome do pacote, bytes do zip, manifesto)."""
    sha = git(repo, 'rev-parse', '--verify', commit + '^{commit}').decode().strip()
    when = git(repo, 'show', '-s', '--format=%cI', sha).decode().strip()
    if any(name in NEWER for name in git(repo, 'ls-tree', '--name-only', sha).decode().splitlines()):
        # A 3.5.0 (cadastro de clientes) migra o banco: o pacote da 3.4.0 feito com ela falharia no ensaio de toda base não migrada.
        raise SystemExit('Este commit já traz a versão 3.5.0 (clients.py, migração do cadastro de clientes). Gere a 3.4.0 do commit '
                         'da main em que ela foi gerada (veja deploy/versao-3.4.0/ROTEIRO.md); para a 3.5.0, use deploy/versao-3.5.0.')
    if not all(safe_path(name) for name in FILES):
        raise SystemExit('A lista do pacote tem um caminho proibido.')
    code = read_commit(repo, sha, list(FILES))
    scripts = read_commit(repo, sha, [HERE + name for name in SCRIPTS])
    manifest = {'versao': VERSION, 'commit': sha, 'data_do_commit': when,
                'arquivos': {name: {'sha256': sha256(code[name]), 'bytes': len(code[name])} for name in FILES},
                'scripts': {name: sha256(scripts[HERE + name]) for name in SCRIPTS},
                'base_publicada': published_baseline(repo, sha)}
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as package:
        entries = [('manifest.json', (json.dumps(manifest, indent=2, ensure_ascii=False) + '\n').encode())]
        entries += [('payload/' + name, code[name]) for name in FILES]
        entries += [('scripts/' + name, scripts[HERE + name]) for name in SCRIPTS]
        for name, data in sorted(entries):
            info = zipfile.ZipInfo(name, ZIP_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            package.writestr(info, data)
    return f'minhas-metas-{VERSION}-{sha[:7]}.zip', output.getvalue(), manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description='Gera o pacote da versão ' + VERSION + ' a partir de um commit.')
    parser.add_argument('--commit', default='HEAD', help='commit, branch ou tag (padrão: HEAD)')
    parser.add_argument('--saida', type=Path, default=Path('dist'), help='pasta do pacote (padrão: dist, fora do Git)')
    parser.add_argument('--repo', type=Path, default=Path(__file__).resolve().parents[2], help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    name, data, manifest = build(args.repo, args.commit)
    args.saida.mkdir(parents=True, exist_ok=True)
    target = args.saida / name
    target.write_bytes(data)
    digest = sha256(data)
    (args.saida / (name + '.sha256')).write_text(f'{digest}  {name}\n')
    print(json.dumps({'pacote': str(target), 'sha256': digest, 'commit': manifest['commit'], 'arquivos': len(manifest['arquivos'])}, ensure_ascii=False))
    return target


if __name__ == '__main__':
    main()
