"""Versão publicada e versão candidata, lidas do Git, para a homologação. Só biblioteca padrão.

A versão publicada é a do registro ``deploy/versao-x/publicacao.json`` mais recente (pelo número da versão). A candidata é a
pasta ``deploy/versao-y/`` mais recente que ainda não tem ``publicacao.json`` e tem instalador (``instalar.py``).
"""
import io
import json
import re
import subprocess
import tarfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
# Código que cria a base fictícia do dono: a 3.5.0 publicada em 24/12/2026. Fica fixo de propósito: é ele que grava a base na
# forma que a produção tem (inclusive o turno de valor fixo aberto pela agenda, que versões com o PR #47 recusam). A versão
# publicada do momento abre essa base depois, como faria no ar.
BASE_COMMIT = '4caafd940b07ee0b96f754e54bd2f3cc91a7376e'


def _number(folder):
    found = re.fullmatch(r'versao-(\d+)\.(\d+)\.(\d+)', folder.name)
    return tuple(int(part) for part in found.groups()) if found else None


def versions(repo=REPO):
    return sorted((folder for folder in (Path(repo) / 'deploy').iterdir() if folder.is_dir() and _number(folder)), key=_number)


def published(repo=REPO):
    """(versão, commit) da publicação mais recente registrada."""
    records = [folder for folder in versions(repo) if (folder / 'publicacao.json').is_file()]
    if not records:
        raise SystemExit('Nenhum deploy/versao-x/publicacao.json encontrado: não há versão publicada registrada.')
    record = json.loads((records[-1] / 'publicacao.json').read_text())
    if record.get('version') != records[-1].name.split('-', 1)[1] or not re.fullmatch(r'[0-9a-f]{40}', str(record.get('commit'))):
        raise SystemExit(f'{records[-1].name}/publicacao.json não registra a versão e o commit completo.')
    return record['version'], record['commit']


def candidate(repo=REPO):
    """Pasta da próxima versão (sem publicacao.json, com instalar.py), ou None quando não há versão a publicar."""
    pending = [folder for folder in versions(repo) if not (folder / 'publicacao.json').is_file() and (folder / 'instalar.py').is_file()]
    newest_published = max((_number(f) for f in versions(repo) if (f / 'publicacao.json').is_file()), default=None)
    pending = [folder for folder in pending if newest_published is None or _number(folder) > newest_published]
    return pending[-1] if pending else None


def last_published(repo=REPO):
    """Pasta da última versão publicada (com publicacao.json), ou None."""
    records = [folder for folder in versions(repo) if (folder / 'publicacao.json').is_file()]
    return records[-1] if records else None


def changes_for_tests(target, repo=REPO):
    """(arquivo de mudanças para conferir esta árvore, só as herdadas dele), para o ensaio e os testes do verificador.

    As entradas da última publicada entram SEMPRE, todas marcadas "herdada" (com a versão que trouxe cada uma): o comportamento
    dela continua conferido pela regra exata, sem contar como mudança (migração, backup e telas incluídos).
    - Com a próxima versão (``candidate``): as entradas do mudancas_aprovadas.json dela (se houver) mais as da publicada que ela
      não declara; o mesmo tipo e objeto (ou o mesmo id) declarado pela próxima prevalece. O arquivo leva a versão da próxima.
    - Entre versões (sem a próxima): só as da publicada, com a versão dela.
    Grava o arquivo em ``target`` e o das herdadas ao lado (``*-so-herdadas.json``)."""
    target = Path(target)
    published = last_published(repo)
    inherited = []
    if published is not None and (published / 'mudancas_aprovadas.json').is_file():
        version = published.name.split('-', 1)[1]
        inherited = [dict(m, herdada=m.get('herdada') or version)
                     for m in json.loads((published / 'mudancas_aprovadas.json').read_text()).get('mudancas', [])]
    folder = candidate(repo)
    own, version = [], (folder or published).name.split('-', 1)[1]
    if folder is not None and (folder / 'mudancas_aprovadas.json').is_file():
        data = json.loads((folder / 'mudancas_aprovadas.json').read_text())
        own, version = data.get('mudancas', []), data.get('versao', version)
    taken = {(m.get('tipo'), m.get('objeto')) for m in own}
    ids = {m.get('id') for m in own}
    entries = own + [m for m in inherited if (m.get('tipo'), m.get('objeto')) not in taken and m.get('id') not in ids]
    target.write_text(json.dumps({'versao': version, 'mudancas': entries}, ensure_ascii=False))
    only = target.with_name(target.stem + '-so-herdadas.json')
    only.write_text(json.dumps({'versao': version, 'mudancas': [m for m in entries if m.get('herdada')]}, ensure_ascii=False))
    return target, only


def next_keeps_published(repo=REPO):
    """Problemas do mudancas_aprovadas.json da próxima versão em relação ao da última publicada; lista vazia quando está certo.

    Na hospedagem só vai o arquivo da próxima versão: uma entrada da publicada que ele não repita deixa de ser conferida pela
    regra exata (o CI soma as herdadas, a hospedagem não). Por isso, havendo próxima versão com arquivo, cada (tipo, objeto)
    da última publicada tem de estar nele, herdado ou redeclarado. Herdada, a entrada precisa da versão que trouxe o
    comportamento: a "herdada" que ela já tinha na publicada ou, sem ela, a versão da publicada. Sem próxima versão, sem
    arquivo nela ou sem arquivo na publicada, não há o que conferir."""
    published, folder = last_published(repo), candidate(repo)
    if published is None or folder is None:
        return []
    old_file, new_file = published / 'mudancas_aprovadas.json', folder / 'mudancas_aprovadas.json'
    if not old_file.is_file() or not new_file.is_file():
        return []
    version = published.name.split('-', 1)[1]
    old = json.loads(old_file.read_text()).get('mudancas', [])
    new = {(m.get('tipo'), m.get('objeto')): m for m in json.loads(new_file.read_text()).get('mudancas', [])}
    problems = []
    for entry in old:
        key = (entry.get('tipo'), entry.get('objeto'))
        label = entry.get('tipo') + (f' ({entry["objeto"]})' if entry.get('objeto') else '')
        found = new.get(key)
        if found is None:
            problems.append(f'{folder.name}/mudancas_aprovadas.json não traz {label} da {version} publicada ({entry.get("id")})')
        elif found.get('herdada') and found['herdada'] != (entry.get('herdada') or version):
            problems.append(f'{label} herdada como {found["herdada"]}, e quem trouxe foi a {entry.get("herdada") or version}')
    return problems


def extract(commit, target, repo=REPO):
    """Grava em ``target`` o código da aplicação do commit: arquivos .py da raiz e a pasta static/. Devolve a quantidade."""
    names = subprocess.run(['git', '-C', str(repo), 'ls-tree', '--name-only', commit], capture_output=True, text=True, check=True).stdout.split()
    wanted = [name for name in names if name.endswith('.py')] + (['static'] if 'static' in names else [])
    raw = subprocess.run(['git', '-C', str(repo), 'archive', '--format=tar', commit, '--', *wanted], capture_output=True, check=True).stdout
    target = Path(target)
    target.mkdir(parents=True, exist_ok=True)
    count = 0
    with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
        for member in archive.getmembers():
            if member.isfile() and '..' not in Path(member.name).parts:
                path = target / member.name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(archive.extractfile(member).read())
                count += 1
    return count
