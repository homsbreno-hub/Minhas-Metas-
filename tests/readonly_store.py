"""Leitura do banco sem migrar e sem gravar, só para os testes que comparam totais antes e depois de uma migração.

Era a ``ReadOnlyStore`` de ``public_server.py``. A consulta pública saiu na limpeza da #16 (decisão do dono de 27/12/2026), e
estes testes são os únicos que ainda usam a leitura: o painel e a hospedagem não a usam.
"""
from contextlib import contextmanager
from pathlib import Path
import sqlite3

from domain import Store


class ReadOnlyStore(Store):
    def __init__(self, folder, config):
        self.folder = Path(folder).resolve()
        self.db_path = self.folder / 'metas.sqlite3'
        if not self.db_path.is_file():
            raise ValueError('A base existente precisa estar disponível. A leitura não importa dados.')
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
