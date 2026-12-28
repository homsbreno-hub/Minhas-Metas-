"""Acesso fictício para os testes (issue #80): owner-auth.json e o usuário 1, com e-mail e senha fictícios.

Por padrão usa o PBKDF2 real, como a hospedagem; quem já troca o cálculo por um barato (test_login_limit) passa
``compute``. O usuário 1 recebe o MESMO sal, as iterações e o hash de owner-auth.json, como na produção.

Provisório (etapa 1 da #80): o usuário é criado direto por access_users.create_user; a etapa 2 troca para o script
criar_usuario_dono.main com entrada injetada.

Uso pela linha de comando (testes de navegador): ``python3 tests/acesso_ficticio.py <pasta> [senha] [email] [apelido]``.
"""
import hashlib
import json
import sqlite3
import sys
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


def credenciais(senha=SENHA, compute=hashlib.pbkdf2_hmac, sal=SAL, iteracoes=600000):
    return {'salt': sal.hex(), 'iterations': iteracoes, 'password_hash': compute('sha256', senha.encode(), sal, iteracoes).hex()}


def criar_usuario(pasta, credenciais_dono, email=EMAIL, apelido=APELIDO, user_id=1, status=access_users.ACTIVE):
    """Grava um usuário em <pasta>/access.sqlite3 (cria as tabelas novas, se faltarem) com o sal e o hash dados."""
    caminho = Path(pasta) / 'access.sqlite3'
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
    criar_usuario(pasta, dados, email, apelido)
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
