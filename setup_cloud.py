"""Executar pelo proprietário no console da hospedagem; senha nunca aparece na tela."""
import argparse
import getpass
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import secrets
import sqlite3
import zipfile

ROOT=Path(__file__).resolve().parent
RESOURCE_FILES={'contexto.md','historico.json','historico.md','agent-rules.md'}

def import_data(archive,root=ROOT):
    root=Path(root)
    if (root/'data/metas.sqlite3').exists():
        raise ValueError('A base já existe. A importação foi interrompida para preservar os recebimentos.')
    with zipfile.ZipFile(archive) as z:
        names=z.namelist()
        if 'data/metas.sqlite3' not in names or 'data/config.json' not in names:
            raise ValueError('Pacote de migração incompleto.')
        for name in names:
            path=PurePosixPath(name)
            valid=name in {'data/metas.sqlite3','data/config.json'} or (len(path.parts)==3 and path.parts[:2]==('data','resources') and path.name in RESOURCE_FILES) or bool(re.fullmatch(r'data/photos/[a-f0-9]{32}\.(jpg|png|webp)',name))
            if not valid or '..' in path.parts or path.is_absolute():raise ValueError('Arquivo inesperado no pacote; importação cancelada.')
            if z.getinfo(name).file_size>12000000:raise ValueError('Arquivo excede o limite da migração.')
        (root/'data').mkdir(mode=0o700,parents=True)
        for name in names:
            dest=root/name;dest.parent.mkdir(mode=0o700,parents=True,exist_ok=True);dest.write_bytes(z.read(name));dest.chmod(0o600)
    with sqlite3.connect((root/'data/metas.sqlite3').as_uri()+'?mode=ro',uri=True) as db:
        if db.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise ValueError('A cópia precisa ser conferida antes de ativar o site.')

def configure(username,password,root=ROOT):
    if not re.fullmatch(r'[A-Za-z0-9_-]{2,50}',username):raise ValueError('Nome de usuário inválido.')
    if not isinstance(password,str) or len(password)<12 or len(password)>512:raise ValueError('Use uma senha de pelo menos 12 caracteres.')
    root=Path(root);folder=root/'data'
    if not (folder/'metas.sqlite3').is_file():raise ValueError('Importe os dados antes de configurar o acesso.')
    auth_file=folder/'owner-auth.json'
    if auth_file.exists():raise ValueError('O acesso já está configurado. Nenhuma senha foi substituída.')
    salt=secrets.token_bytes(24);iterations=600000
    value={'salt':salt.hex(),'iterations':iterations,'password_hash':hashlib.pbkdf2_hmac('sha256',password.encode(),salt,iterations).hex()}
    auth_file.write_text(json.dumps(value));auth_file.chmod(0o600)
    deployment=folder/'deployment.json';deployment.write_text(json.dumps({'origin':'https://'+username.lower()+'.pythonanywhere.com'}));deployment.chmod(0o600)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--username',required=True);p.add_argument('--data-archive',type=Path);args=p.parse_args()
    if args.data_archive:import_data(args.data_archive)
    password=getpass.getpass('Crie uma senha para o seu painel (mínimo 12 caracteres): ')
    confirmation=getpass.getpass('Confirme a senha: ')
    if password!=confirmation:raise SystemExit('As senhas não coincidem. Nenhuma senha foi gravada.')
    configure(args.username,password)
    print('Acesso configurado. Recarregue a aplicação na aba Web. A senha não foi exibida nem registrada nos logs.')
