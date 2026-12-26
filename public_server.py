"""Consulta pública isolada. Nenhuma rota de escrita ou ponte de IA é exposta."""
from __future__ import annotations
import argparse
from contextlib import contextmanager
import hashlib
import json
import mimetypes
import sqlite3
from pathlib import Path
from http.server import ThreadingHTTPServer
from urllib.parse import urlsplit
from domain import Store
from server import Handler, CONFIG, ROOT


class ReadOnlyStore(Store):
    def __init__(self, folder, config):
        self.folder = Path(folder).resolve()
        self.db_path = self.folder / 'metas.sqlite3'
        if not self.db_path.is_file():
            raise ValueError('A base existente precisa estar disponível. A consulta pública não importa dados.')
        self.config = config

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.db_path.as_uri() + '?mode=ro', uri=True, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA query_only=ON')
        try:
            yield db
        finally:
            db.close()


def public_state(store):
    raw = store.snapshot()
    keys = ('date','month','month_end','owner','goal_cents','goal_start','goal_start_estimated','deadline',
            'goal_days_remaining','goal_days_elapsed','received_cents','pending_cents','mapped_cents',
            'gap_cents','cash_gap_cents','monthly_received_cents','monthly_pending_cents',
            'monthly_target_cents','monthly_gap_cents','monthly_goals')
    result = {key: raw[key] for key in keys}
    rows = []
    for entry in raw['ledger']:
        if entry['status'] == 'cancelled':
            continue
        keys = ('source','amount_cents','status','received_on','received_date_exact','due_on','work_on','income_category')
        row = {key: entry.get(key) for key in keys}
        row['id'] = hashlib.sha256(entry['id'].encode()).hexdigest()[:20]
        # Preserve the semantics needed by averages, without publishing private descriptions.
        label = entry['label'].lower()
        row['label'] = ('Primeiro lote · posição importada' if 'primeiro lote' in label else
                        'Pagamento conjunto' if 'pagamento conjunto' in label else 'Trabalho registrado')
        row['created_at'] = row['work_on'] or row['received_on'] or row['due_on'] or ''
        row['shift_id'] = 'identified' if entry.get('shift_id') else None
        rows.append(row)
    result.update(ledger=rows, workplaces=[{'id': p['id'], 'name': p['name']} for p in raw['workplaces']],
                  schedule=[], due=[], messages=[], pending_proposals=[], active_shift=None,
                  access='public_readonly', ai_available=False, ai_status='offline')
    return result


FILES = {('/' + name): name for name in (
    'style.css','tokens.css','presentation.js','app.js','central.js','experience.js','experience.css',
    'insights.js','work.js','analysis.js','assistant.js','emotion.js','lion-real.png','public.js','public.css')}


class PublicHandler(Handler):
    server_version = 'MetasPublicas'

    def respond(self, data, status=200, content_type='application/json; charset=utf-8', extra=None):
        return super().respond(data, status, content_type, {'X-Robots-Tag':'noindex, nofollow, noarchive', **(extra or {})})

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == '/api/state':
            try:
                return self.respond(public_state(self.server.store))
            except Exception:
                return self.respond({'error':'As metas estão temporariamente indisponíveis. Tente atualizar.'},503)
        if path == '/health':
            return self.respond({'status':'ok','mode':'public_readonly'})
        if path == '/robots.txt':
            return self.respond(b'User-agent: *\nDisallow: /\n',content_type='text/plain; charset=utf-8')
        if path == '/':
            html = (ROOT/'static'/'index.html').read_text()
            html = html.replace('<body>', '<body class="public-access">')
            html = html.replace('</head>', '<link rel="stylesheet" href="/public.css"><script src="/public.js" defer></script></head>')
            # "Meus trabalhos e ganhos" (issue #29) é só do dono: a consulta pública não pede esses arquivos.
            html = html.replace('<link rel="stylesheet" href="/earnings.css">', '').replace('<script src="/earnings.js" defer></script>', '')
            return self.respond(html.encode(),content_type='text/html; charset=utf-8')
        if path in FILES:
            file = ROOT/'static'/FILES[path]
            return self.respond(file.read_bytes(),content_type=mimetypes.guess_type(file.name)[0] or 'application/octet-stream')
        self.respond({'error':'Este recurso não faz parte da consulta pública.'},404)

    def do_POST(self):
        self.respond({'error':'Acesso de consulta. Somente Breno pode alterar os registros no editor privado.'},403)

    do_PUT = do_POST
    do_PATCH = do_POST
    do_DELETE = do_POST
    do_OPTIONS = do_POST


def build_public_server(folder, port=8812):
    app = ThreadingHTTPServer(('127.0.0.1',port),PublicHandler)
    app.store = ReadOnlyStore(folder,CONFIG)
    return app


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--data',type=Path,default=ROOT/'data')
    parser.add_argument('--port',type=int,default=8812)
    args = parser.parse_args()
    app = build_public_server(args.data,args.port)
    print(f'Consulta pública preparada em http://127.0.0.1:{app.server_port}',flush=True)
    try:
        app.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        app.server_close()
