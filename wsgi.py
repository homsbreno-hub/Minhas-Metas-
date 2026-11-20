"""Ponto de entrada da hospedagem. Nenhum servidor local ou login do Codex é iniciado."""
import json
import os
from pathlib import Path
from cloud_app import create_app

ROOT=Path(__file__).resolve().parent
DATA=ROOT/'data'
if (DATA/'deployment.json').is_file():
    deployment=json.loads((DATA/'deployment.json').read_text())
    ai_file=DATA/'openai-private.json'
    if ai_file.is_file():
        ai=json.loads(ai_file.read_text())
        os.environ['OPENAI_API_KEY']=ai['key']
        os.environ['OPENAI_MODEL']=ai['model']
    application=create_app(DATA,deployment['origin'])
else:
    def application(environ,start_response):
        body='A plataforma está sendo configurada. Volte em instantes.'.encode()
        start_response('503 Service Unavailable',[('Content-Type','text/plain; charset=utf-8'),('Content-Length',str(len(body))),('Cache-Control','no-store'),('X-Robots-Tag','noindex')])
        return [body]
