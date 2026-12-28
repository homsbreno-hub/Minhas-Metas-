"""Gera o pacote de publicação da versão 3.10.0 a partir de um commit, sem tocar em dados nem na hospedagem.

Uso, na raiz do repositório:
    python3 deploy/versao-3.10.0/gerar_pacote.py --commit-390 <commit da 3.9.0 publicada> [--commit HEAD] [--saida dist]

``--commit-390`` é obrigatório: é o commit em que o pacote 3.9.0 publicado foi gerado (o do nome
``minhas-metas-3.9.0-<commit>.zip``, 3fc7bf4). Ele precisa ser o mesmo registrado em ``deploy/versao-3.9.0/publicacao.json``
no commit da 3.10.0; sem esse registro, o gerador para. Dele saem os sha256 do código que precisa estar no ar antes da
instalação; o instalador compara a hospedagem com eles antes de trocar qualquer arquivo.

O pacote (zip) contém só os arquivos de código da lista explícita em arquivos.py, tirados do commit com git archive, mais
os scripts de ``SCRIPT_SOURCES`` do mesmo commit (instalação, reversão e os três scripts de console do acesso, #80) e um
manifesto com o sha256 de cada arquivo. Se o commit informado como 3.9.0 já tiver ``deploy/versao-3.10.0/arquivos.py`` ou
``access_users.py``, ou nenhum arquivo da lista mudar em relação à 3.9.0, o gerador para. A lista da 3.10.0 é a da 3.9.0
mais ``NEW_FILES`` (access_users.py) e menos ``LEFT_BEHIND`` (vazio): o gerador exige que a diferença entre as duas listas
seja exatamente essa. O zip é reprodutível: os mesmos commits geram o mesmo sha256, que é impresso e gravado ao lado do
pacote.
"""
import argparse
import ast
import io
import json
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from arquivos import FILES, LEFT_BEHIND, NEW_FILES, PREVIOUS, SCRIPT_SOURCES, VERSION, safe_path, sha256  # noqa: E402

PREVIOUS_LIST = f'deploy/versao-{PREVIOUS}/arquivos.py'
PREVIOUS_RECORD = f'deploy/versao-{PREVIOUS}/publicacao.json'
OWN_LIST = f'deploy/versao-{VERSION}/arquivos.py'
# Data fixa nas entradas do zip: o conteúdo decide o sha256, não a hora em que o pacote foi gerado.
ZIP_TIME = (2026, 1, 1, 0, 0, 0)


def git(repo, *args, check=True):
    done = subprocess.run(('git', '-C', str(repo)) + args, capture_output=True)
    if done.returncode and check:
        raise SystemExit('git ' + ' '.join(args[:2]) + ' falhou: ' + done.stderr.decode(errors='replace').strip()[:300])
    return done


def tree(repo, commit):
    return set(git(repo, 'ls-tree', '-r', '--name-only', commit).stdout.decode().splitlines())


def read_commit(repo, commit, names):
    """Lê os arquivos pedidos do commit (git archive). Falta de qualquer um interrompe a geração."""
    absent = [name for name in names if name not in tree(repo, commit)]
    if absent:
        raise SystemExit('Arquivos ausentes no commit ' + commit[:7] + ': ' + ', '.join(absent))
    raw = git(repo, 'archive', '--format=tar', commit, '--', *names).stdout
    found = {}
    with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
        for member in archive.getmembers():
            if member.isfile():
                found[member.name] = archive.extractfile(member).read()
    missing = [name for name in names if name not in found]
    if missing:
        raise SystemExit('Arquivos ausentes no commit ' + commit[:7] + ': ' + ', '.join(missing))
    return found


def previous_list(source):
    """``VERSION`` e ``FILES`` do arquivos.py da versão anterior, lidos sem executar o arquivo."""
    values = {}
    for node in ast.parse(source).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            if name in ('VERSION', 'PYTHON_FILES'):
                values[name] = ast.literal_eval(node.value)
            elif name == 'STATIC_FILES':  # tuple('static/' + name for name in (...))
                values[name] = tuple('static/' + item for item in ast.literal_eval(node.value.args[0].generators[0].iter))
    if set(values) != {'VERSION', 'PYTHON_FILES', 'STATIC_FILES'}:
        raise SystemExit(f'Não consegui ler a lista da {PREVIOUS} em {PREVIOUS_LIST}.')
    return values['VERSION'], values['PYTHON_FILES'] + values['STATIC_FILES']


def published_record(repo, sha, sha_previous):
    """Confere o commit informado contra o registro da publicação anterior, que tem de existir no commit da 3.10.0."""
    if PREVIOUS_RECORD not in tree(repo, sha):
        raise SystemExit(f'O commit {sha[:7]} não tem {PREVIOUS_RECORD}: sem o registro da publicação da {PREVIOUS}, não há como '
                         'conferir o commit dela. Gere o pacote de uma main que já tenha esse registro.')
    try:
        record = json.loads(read_commit(repo, sha, [PREVIOUS_RECORD])[PREVIOUS_RECORD])
        registered, version = str(record.get('commit') or ''), str(record.get('version') or '')
    except (ValueError, AttributeError):
        raise SystemExit(f'{PREVIOUS_RECORD} não é um JSON legível.') from None
    if version != PREVIOUS:
        raise SystemExit(f'{PREVIOUS_RECORD} registra a versão {version or "(vazia)"}, não a {PREVIOUS}.')
    if len(registered) < 7 or not sha_previous.startswith(registered.lower()):
        raise SystemExit(f'{PREVIOUS_RECORD} registra o commit {registered[:12] or "(vazio)"} e foi informado {sha_previous[:12]}. '
                         f'Use o commit do pacote {PREVIOUS} publicado.')
    return {'versao': version, 'commit': registered, 'pacote_sha256': record.get('package_sha256')}


def published_baseline(repo, sha, sha_previous):
    """sha256 de cada arquivo do pacote 3.9.0 gerado do commit ``sha_previous``: o código que precisa estar no ar.

    O que separa o commit da 3.9.0 publicada do da 3.10.0 é a pasta ``deploy/versao-3.10.0`` com a lista (o commit publicado,
    3fc7bf4, não a tem), ``access_users.py`` (``NEW_FILES``) e o registro em ``deploy/versao-3.9.0/publicacao.json``. A lista
    da 3.10.0 tem de ser a da 3.9.0 mais ``NEW_FILES`` e menos ``LEFT_BEHIND``."""
    present = tree(repo, sha_previous)
    if sha_previous == sha:
        raise SystemExit(f'--commit-390 e --commit são o mesmo commit ({sha[:7]}). Use o commit do pacote {PREVIOUS} publicado.')
    if OWN_LIST in present:
        raise SystemExit(f'O commit {sha_previous[:7]} já tem {OWN_LIST}: não é o da {PREVIOUS}. Use o commit do pacote {PREVIOUS} publicado.')
    if any(name in present for name in NEW_FILES):
        raise SystemExit(f'O commit {sha_previous[:7]} já tem {", ".join(NEW_FILES)}: não é o da {PREVIOUS}. Use o commit do pacote {PREVIOUS} publicado.')
    if PREVIOUS_LIST not in present:
        raise SystemExit(f'O commit {sha_previous[:7]} não tem {PREVIOUS_LIST}: não é o da {PREVIOUS}.')
    version, names = previous_list(read_commit(repo, sha_previous, [PREVIOUS_LIST])[PREVIOUS_LIST].decode())
    if version != PREVIOUS:
        raise SystemExit(f'A lista do commit {sha_previous[:7]} é da versão {version}, não da {PREVIOUS}.')
    if git(repo, 'merge-base', '--is-ancestor', sha_previous, sha, check=False).returncode:
        raise SystemExit(f'O commit {sha[:7]} não contém o commit da {PREVIOUS} ({sha_previous[:7]}). A {VERSION} precisa partir da {PREVIOUS} publicada.')
    record = published_record(repo, sha, sha_previous)
    if set(names) - set(FILES) != set(LEFT_BEHIND) or set(FILES) - set(names) != set(NEW_FILES):
        raise SystemExit(f'A lista da {VERSION} não é a da {PREVIOUS} mais {", ".join(NEW_FILES) or "nada"} e menos '
                         f'{", ".join(LEFT_BEHIND) or "nada"}: fora da {VERSION}: '
                         + (', '.join(sorted(set(names) - set(FILES))) or 'nada') + '; novos: '
                         + (', '.join(sorted(set(FILES) - set(names))) or 'nada') + '. Corrija LEFT_BEHIND ou NEW_FILES em arquivos.py.')
    code = read_commit(repo, sha_previous, list(names))
    return dict(sorted((name, sha256(code[name])) for name in names)), record


def build(repo, commit, commit_previous):
    """Devolve (nome do pacote, bytes do zip, manifesto)."""
    sha = git(repo, 'rev-parse', '--verify', commit + '^{commit}').stdout.decode().strip()
    sha_previous = git(repo, 'rev-parse', '--verify', commit_previous + '^{commit}').stdout.decode().strip()
    when = git(repo, 'show', '-s', '--format=%cI', sha).stdout.decode().strip()
    if not all(safe_path(name) for name in FILES):
        raise SystemExit('A lista do pacote tem um caminho proibido.')
    absent = [name for name in NEW_FILES if name not in tree(repo, sha)]
    if absent:
        raise SystemExit(f'O commit {sha[:7]} não tem {", ".join(absent)}. Gere o pacote de um commit com a versão inteira.')
    still = [name for name in LEFT_BEHIND if name in tree(repo, sha)]
    if still:
        raise SystemExit(f'O commit {sha[:7]} ainda tem {", ".join(still)}, que a {VERSION} deixa de levar. Gere o pacote de um '
                         'commit com a versão inteira.')
    # A lista usada aqui (FILES) vem do arquivos.py desta pasta; o que vai no pacote, com instalador e reversão, é o do commit.
    # Os dois têm de ser o mesmo arquivo, senão o pacote sairia com uma lista e o instalador conferiria outra.
    if read_commit(repo, sha, [OWN_LIST])[OWN_LIST] != (Path(__file__).resolve().parent / 'arquivos.py').read_bytes():
        raise SystemExit(f'{OWN_LIST} da pasta de trabalho é diferente do commit {sha[:7]}. Gere o pacote com a pasta no mesmo commit '
                         f'(git switch --detach {sha[:7]}) ou faça commit da lista antes.')
    baseline, record = published_baseline(repo, sha, sha_previous)
    code = read_commit(repo, sha, list(FILES))
    scripts = read_commit(repo, sha, list(SCRIPT_SOURCES.values()))
    changed = sorted(name for name in FILES if baseline.get(name) != sha256(code[name]))
    if not changed:
        raise SystemExit(f'Nenhum arquivo do pacote muda em relação à {PREVIOUS} no commit {sha[:7]}. '
                         'A mudança da versão (entrada com e-mail e senha, issue #80) já está neste commit?')
    manifest = {'versao': VERSION, 'commit': sha, 'data_do_commit': when,
                'arquivos': {name: {'sha256': sha256(code[name]), 'bytes': len(code[name])} for name in FILES},
                'scripts': {name: sha256(scripts[source]) for name, source in SCRIPT_SOURCES.items()},
                'versao_anterior': {'versao': PREVIOUS, 'commit': sha_previous, 'arquivos': len(baseline),
                                    'registro': PREVIOUS_RECORD, 'pacote_sha256': record['pacote_sha256']},
                'alterados': changed,
                'deixados_na_hospedagem': {name: baseline[name] for name in LEFT_BEHIND},
                'base_publicada': baseline}
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as package:
        entries = [('manifest.json', (json.dumps(manifest, indent=2, ensure_ascii=False) + '\n').encode())]
        entries += [('payload/' + name, code[name]) for name in FILES]
        entries += [('scripts/' + name, scripts[source]) for name, source in SCRIPT_SOURCES.items()]
        for name, data in sorted(entries):
            info = zipfile.ZipInfo(name, ZIP_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            package.writestr(info, data)
    return f'minhas-metas-{VERSION}-{sha[:7]}.zip', output.getvalue(), manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description='Gera o pacote da versão ' + VERSION + ' a partir de um commit.')
    parser.add_argument('--commit-390', required=True, dest='commit390',
                        help='commit em que o pacote 3.9.0 publicado foi gerado (obrigatório; o de deploy/versao-3.9.0/publicacao.json)')
    parser.add_argument('--commit', default='HEAD', help='commit, branch ou tag da 3.10.0 (padrão: HEAD)')
    parser.add_argument('--saida', type=Path, default=Path('dist'), help='pasta do pacote (padrão: dist, fora do Git)')
    parser.add_argument('--repo', type=Path, default=Path(__file__).resolve().parents[2], help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    name, data, manifest = build(args.repo, args.commit, args.commit390)
    args.saida.mkdir(parents=True, exist_ok=True)
    target = args.saida / name
    target.write_bytes(data)
    digest = sha256(data)
    (args.saida / (name + '.sha256')).write_text(f'{digest}  {name}\n')
    previous = {k: v for k, v in manifest['versao_anterior'].items() if k != 'pacote_sha256'}
    print(json.dumps({'pacote': str(target), 'sha256': digest, 'commit': manifest['commit'], 'arquivos': len(manifest['arquivos']),
                      'alterados': manifest['alterados'], 'deixados_na_hospedagem': sorted(manifest['deixados_na_hospedagem']),
                      'versao_anterior': previous}, ensure_ascii=False))
    return target


if __name__ == '__main__':
    main()
