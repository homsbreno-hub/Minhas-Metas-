"""Base comum dos testes dos scripts de console da 3.10.0 (issue #80): criar_usuario_dono.py, corrigir_email_dono.py e
restaurar_acesso.py.

Hospedagem fictícia no formato da 3.9.0 numa pasta temporária: ``data/metas.sqlite3``, ``data/config.json``,
``data/owner-auth.json`` (senha fictícia) e ``data/access.sqlite3`` com as quatro tabelas da 3.9.0 e sessões, aparelhos,
tentativas e conferências fictícias, vigentes e vencidas. Só dados fictícios (pessoa@exemplo.invalid).
"""
import hashlib
import importlib.util
import io
import json
import os
import sqlite3
import subprocess
import tarfile
from contextlib import closing
from pathlib import Path

import acesso_ficticio

REPO = Path(__file__).resolve().parents[1]
PASTA = REPO / 'deploy' / 'versao-3.10.0'
EMAIL = acesso_ficticio.EMAIL
SENHA = acesso_ficticio.SENHA
APELIDO = acesso_ficticio.APELIDO
OUTRO_EMAIL = 'pessoa.outra@exemplo.invalid'
AGORA = 1.9e9  # prazos fictícios bem no futuro (2030) e bem no passado, para não depender do relógio
FUTURO, PASSADO = 4.0e9, 1.0
SESSOES = {'sessao-vigente-a': FUTURO, 'sessao-vigente-b': FUTURO, 'sessao-vencida': PASSADO}
APARELHOS = {'aparelho-vigente-a': FUTURO, 'aparelho-vigente-b': FUTURO, 'aparelho-vencido': PASSADO}
PUBLICADA = json.loads((REPO / 'deploy' / 'versao-3.9.0' / 'publicacao.json').read_text())['commit']


def quick_hash(name, password, salt, iterations, dklen=None):
    """Substituto barato do PBKDF2 (os testes que usam o PBKDF2 real rodam em subprocesso ou dizem que usam)."""
    return hashlib.sha256(salt + password).digest()


def carregar(nome, pasta=PASTA):
    """Script da pasta dada, carregado por caminho (cada chamada, um módulo novo)."""
    caminho = Path(pasta) / nome
    spec = importlib.util.spec_from_file_location('teste_' + caminho.stem + '_%d' % id(caminho), str(caminho))
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def hospedagem(raiz, senha=SENHA, compute=hashlib.pbkdf2_hmac, dono='Pessoa fictícia'):
    """Pasta da aplicação fictícia no formato da 3.9.0. Devolve a pasta data/."""
    data = Path(raiz) / 'data'
    data.mkdir(parents=True)
    with closing(sqlite3.connect(data / 'metas.sqlite3')) as db, db:
        db.execute('CREATE TABLE ledger(id TEXT PRIMARY KEY,amount_cents INTEGER)')
        db.execute("INSERT INTO ledger VALUES('lancamento-ficticio',12345)")
    (data / 'config.json').write_text(json.dumps({'owner': dono}))
    (data / 'owner-auth.json').write_text(json.dumps(acesso_ficticio.credenciais(senha, compute)))
    with closing(sqlite3.connect(data / 'access.sqlite3')) as db, db:
        db.executescript(acesso_ficticio.ESQUEMA_390)
        db.executemany('INSERT INTO sessions VALUES(?,?)', [(digest(nome), prazo) for nome, prazo in SESSOES.items()])
        db.executemany('INSERT INTO devices VALUES(?,?,?)', [(digest(nome), prazo, None) for nome, prazo in APARELHOS.items()])
        db.execute("INSERT INTO attempts VALUES('bucket-ficticio',3,?)", (FUTURO,))
        db.execute("INSERT INTO checking VALUES('conferencia-ficticia','bucket-ficticio',?)", (AGORA,))
    os.chmod(data / 'access.sqlite3', 0o600)
    return data


def digest(nome):
    return hashlib.sha256(nome.encode()).hexdigest()


def respostas(senha=SENHA, email=EMAIL, repetido=None, apelido='', final_email=None, final_senha=None):
    """Respostas do criar_usuario_dono, na ordem dele."""
    return [senha, email, email if repetido is None else repetido, apelido,
            email if final_email is None else final_email, senha if final_senha is None else final_senha]


def rodar(modulo, raiz, entrada, *argumentos):
    saida = io.StringIO()
    codigo = modulo.main(list(argumentos) + ['--raiz', str(raiz)], entrada=entrada, saida=saida)
    return codigo, saida.getvalue()


def linhas(caminho, sql, *args):
    with closing(sqlite3.connect('file:' + str(caminho) + '?mode=ro', uri=True)) as db:
        return db.execute(sql, args).fetchall()


def tabelas(caminho):
    return {row[0] for row in linhas(caminho, "SELECT name FROM sqlite_master WHERE type='table'")}


def conteudo(caminho, tabela):
    return sorted(linhas(caminho, 'SELECT * FROM "' + tabela + '"'))


def esquema(caminho, tabelas_=None):
    rows = linhas(caminho, "SELECT type,name,tbl_name,COALESCE(sql,'') FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY type,name")
    return [row for row in rows if tabelas_ is None or row[2] in tabelas_]


def sha256_arquivo(caminho):
    return hashlib.sha256(Path(caminho).read_bytes()).hexdigest()


def backups(data, prefixo=''):
    pasta = Path(data) / 'backups'
    return sorted(p for p in pasta.iterdir() if p.name.startswith(prefixo)) if pasta.is_dir() else []


def textos_gravados(data):
    """Tudo o que os scripts gravaram em texto em data/backups (recibos e SHA256SUMS)."""
    return ''.join(p.read_text() for p in backups(data) if p.suffix in ('.json', '') and p.is_file())


def codigo_publicado(destino, commit=PUBLICADA):
    """Árvore do commit (git archive) em ``destino``: o código da 3.9.0 publicada."""
    feito = subprocess.run(['git', '-C', str(REPO), 'archive', '--format=tar', commit], capture_output=True, check=True)
    with tarfile.open(fileobj=io.BytesIO(feito.stdout)) as arquivo:
        arquivo.extractall(str(destino))
    return Path(destino)


def pacote_extraido(destino, adulterar=None):
    """Pasta no formato do pacote extraído da 3.10.0 (manifest.json, payload/ e scripts/), com os sha256 do repositório e o
    sha256 do cloud_app.py da 3.9.0 publicada em ``base_publicada``. ``adulterar``: caminho relativo cujo conteúdo muda
    depois do manifesto."""
    destino = Path(destino)
    (destino / 'payload').mkdir(parents=True)
    (destino / 'scripts').mkdir()
    payload = {'access_users.py': (REPO / 'access_users.py').read_bytes()}
    scripts = {nome: (PASTA / nome).read_bytes() for nome in ('criar_usuario_dono.py', 'corrigir_email_dono.py', 'restaurar_acesso.py')}
    publicado = subprocess.run(['git', '-C', str(REPO), 'show', PUBLICADA + ':cloud_app.py'], capture_output=True, check=True).stdout
    manifest = {'versao': '3.10.0', 'arquivos': {n: {'sha256': hashlib.sha256(d).hexdigest(), 'bytes': len(d)} for n, d in payload.items()},
                'scripts': {n: hashlib.sha256(d).hexdigest() for n, d in scripts.items()},
                'base_publicada': {'cloud_app.py': hashlib.sha256(publicado).hexdigest()}}
    (destino / 'manifest.json').write_text(json.dumps(manifest))
    for nome, dados in payload.items():
        (destino / 'payload' / nome).write_bytes(dados)
    for nome, dados in scripts.items():
        (destino / 'scripts' / nome).write_bytes(dados)
    if adulterar:
        with open(destino / adulterar, 'ab') as arquivo:
            arquivo.write(b'\n# adulterado\n')
    return destino
