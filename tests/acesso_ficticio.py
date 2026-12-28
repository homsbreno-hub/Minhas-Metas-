"""Acesso fictício para os testes (issue #80): owner-auth.json e o usuário 1, com e-mail e senha fictícios.

Por padrão usa o PBKDF2 real, como a hospedagem; quem já troca o cálculo por um barato (test_login_limit) passa
``compute``. O usuário 1 é criado como na produção: por ``deploy/versao-3.10.0/criar_usuario_dono.main`` com as respostas
injetadas (senha atual, e-mail duas vezes, apelido e a conferência de ponta a ponta), que copia o sal, as iterações e o hash
de owner-auth.json. Usuários de outro id ou de outra situação (só testes da trava até a #77) são gravados direto por
``access_users.create_user``.

A pasta dada é a ``data/`` da aplicação (a de ``CloudApplication(pasta, ...)``). O script trabalha sobre uma raiz temporária
cuja ``data/`` aponta, arquivo por arquivo, para os dessa pasta: o access.sqlite3 alterado é o dela, e o backup e o recibo
do script ficam na raiz temporária, apagada no fim (nenhum arquivo a mais em ``pasta/backups``). Arquivo que falta na pasta
é criado na raiz temporária: owner-auth.json com a credencial dada, metas.sqlite3 vazio e o access.sqlite3 no formato da
3.9.0 (este na própria pasta).

Uso pela linha de comando (testes de navegador): ``python3 tests/acesso_ficticio.py <pasta> [senha] [email] [apelido]``.
"""
import hashlib
import importlib.util
import io
import json
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import access_users  # noqa: E402

EMAIL = 'pessoa@exemplo.invalid'
SENHA = 'senha-apenas-ficticia-123'
APELIDO = 'Pessoa fictícia'
SAL = bytes(range(16))
SCRIPT = ROOT / 'deploy' / 'versao-3.10.0' / 'criar_usuario_dono.py'
# Tabelas de access.sqlite3 como a 3.9.0 (e o CloudAuth) as cria.
ESQUEMA_390 = ('CREATE TABLE IF NOT EXISTS sessions(digest TEXT PRIMARY KEY,expires REAL NOT NULL); CREATE TABLE IF NOT EXISTS '
               'attempts(bucket TEXT PRIMARY KEY,count INTEGER NOT NULL,expires REAL NOT NULL); CREATE TABLE IF NOT EXISTS '
               'checking(id TEXT PRIMARY KEY,bucket TEXT NOT NULL,started REAL NOT NULL); CREATE TABLE IF NOT EXISTS '
               'devices(digest TEXT PRIMARY KEY,expires REAL NOT NULL,session TEXT);')
_script = None


def script():
    """O módulo criar_usuario_dono do repositório (carregado uma vez, sem sys.path)."""
    global _script
    if _script is None:
        spec = importlib.util.spec_from_file_location('criar_usuario_dono_testes', str(SCRIPT))
        _script = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_script)
    return _script


def credenciais(senha=SENHA, compute=hashlib.pbkdf2_hmac, sal=SAL, iteracoes=600000):
    return {'salt': sal.hex(), 'iterations': iteracoes, 'password_hash': compute('sha256', senha.encode(), sal, iteracoes).hex()}


def respostas(senha=SENHA, email=EMAIL, apelido=APELIDO):
    """Respostas do criar_usuario_dono.main, na ordem em que ele pergunta."""
    return [senha, email, email, apelido, email, senha]


def raiz_para(pasta, raiz, credenciais_dono=None):
    """Monta ``raiz/data`` com links para os arquivos de ``pasta``; cria o que falta (ver o docstring do módulo)."""
    pasta = Path(pasta)
    data = Path(raiz) / 'data'
    data.mkdir()
    acesso = pasta / 'access.sqlite3'
    if not acesso.exists():
        with closing(sqlite3.connect(acesso)) as db, db:
            db.executescript(ESQUEMA_390)
        acesso.chmod(0o600)
    for nome in ('access.sqlite3', 'owner-auth.json', 'metas.sqlite3', 'config.json'):
        if (pasta / nome).exists():
            (data / nome).symlink_to((pasta / nome).resolve())
    if not (data / 'owner-auth.json').exists():
        if credenciais_dono is None:
            raise ValueError('Sem owner-auth.json na pasta: informe a credencial.')
        (data / 'owner-auth.json').write_text(json.dumps(credenciais_dono))
    if not (data / 'metas.sqlite3').exists():
        (data / 'metas.sqlite3').write_bytes(b'')
    return data


def criar_usuario(pasta, credenciais_dono, email=EMAIL, apelido=APELIDO, user_id=1, status=access_users.ACTIVE, senha=SENHA):
    """Grava um usuário em <pasta>/access.sqlite3. O usuário 1 ativo vem do script do dono, com ``senha`` como a senha atual
    (a de ``credenciais_dono``); os outros, direto por access_users.create_user. Devolve o id."""
    pasta = Path(pasta)
    if user_id == access_users.OWNER_ID and status == access_users.ACTIVE:
        with tempfile.TemporaryDirectory(prefix='acesso-ficticio-') as raiz:
            raiz_para(pasta, raiz, credenciais_dono)
            saida = io.StringIO()
            codigo = script().main(['--raiz', raiz], entrada=respostas(senha, email, apelido), saida=saida)
            if codigo != 0:
                raise AssertionError('criar_usuario_dono falhou:\n' + saida.getvalue())
        return user_id
    caminho = pasta / 'access.sqlite3'
    with closing(sqlite3.connect(caminho)) as db:
        db.execute('BEGIN IMMEDIATE')
        access_users.ensure_schema(db)
        access_users.create_user(db, email, apelido, credenciais_dono['salt'], credenciais_dono['iterations'],
                                 credenciais_dono['password_hash'], user_id=user_id, status=status)
        db.commit()
    caminho.chmod(0o600)
    return user_id


def criar_acesso(pasta, email=EMAIL, senha=SENHA, apelido=APELIDO, compute=hashlib.pbkdf2_hmac, sal=SAL):
    """owner-auth.json e o usuário 1 em ``pasta`` (a pasta data/ da aplicação). Devolve as credenciais gravadas."""
    pasta = Path(pasta)
    dados = credenciais(senha, compute, sal)
    (pasta / 'owner-auth.json').write_text(json.dumps(dados))
    criar_usuario(pasta, dados, email, apelido, senha=senha)
    return dados


def corpo(senha=SENHA, email=EMAIL):
    """Corpo do POST /entrar."""
    return {'email': email, 'password': senha}


if __name__ == '__main__':
    argumentos = sys.argv[1:]
    if not 1 <= len(argumentos) <= 4:
        raise SystemExit('uso: acesso_ficticio.py <pasta> [senha] [email] [apelido]')
    pasta = argumentos[0]
    senha = argumentos[1] if len(argumentos) > 1 else SENHA
    email = argumentos[2] if len(argumentos) > 2 else EMAIL
    apelido = argumentos[3] if len(argumentos) > 3 else APELIDO
    criar_acesso(pasta, email, senha, apelido)
