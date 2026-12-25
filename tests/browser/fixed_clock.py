"""Relógio fixado para os testes de navegador: o resultado não depende da hora em que o teste roda.

``install('2026-12-24T23:50')`` faz o relógio do servidor começar nessa hora de São Paulo e andar junto com o relógio real. Precisa
rodar antes de importar o código do projeto: todo ``from datetime import datetime`` feito depois recebe o relógio fixado.

Como servidor da prévia: ``python3 tests/browser/fixed_clock.py 2026-12-24T23:50 --port 0 --data <pasta> --agent rules``.
"""
import datetime as datetime_module
import runpy
import sys
import time
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
TZ = ZoneInfo('America/Sao_Paulo')
REAL = datetime_module.datetime


def install(moment):
    start = REAL.fromisoformat(moment).replace(tzinfo=TZ)
    began = time.monotonic()

    class Clock(REAL):
        @classmethod
        def now(cls, tz=None):
            current = start + datetime_module.timedelta(seconds=time.monotonic() - began)
            return current.astimezone(tz) if tz else current.astimezone(TZ).replace(tzinfo=None)

    datetime_module.datetime = Clock
    return Clock


if __name__ == '__main__':
    install(sys.argv.pop(1))
    # A fila padrão de conexões (5) transborda quando o navegador pede os scripts todos de uma vez numa máquina
    # carregada: o servidor recusa a conexão, um script não carrega e a página fica sem "$". Só na prévia dos testes.
    import http.server
    http.server.ThreadingHTTPServer.request_queue_size = 128
    sys.path.insert(0, str(ROOT))
    sys.argv[0] = str(ROOT / 'server.py')
    runpy.run_path(str(ROOT / 'server.py'), run_name='__main__')
