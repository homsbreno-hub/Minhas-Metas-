"""Base fictícia da demonstração da landing. Imprime em JSON o estado que o painel recebe em /api/state.

Uso (normalmente chamado por scripts/landing_demo/capture.cjs):
    python3 scripts/landing_demo/demo_state.py

Cria um banco em pasta temporária, apaga a pasta ao terminar e nunca lê nem grava em data/.
Persona e números seguem a proposta da issue #27: uma pessoa que vive de freela em bar e evento, com meta de
R$ 6.000,00 em três meses. Os nomes são descritivos ("Bar (fim de semana)"), não nomes de empresas.
A data simulada é fixa (DEMO_DATE, padrão 2026-12-18) para as imagens não mudarem a cada geração.
"""
from __future__ import annotations

import copy
import json
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import domain  # noqa: E402
from domain import Store  # noqa: E402

DAY = os.environ.get('DEMO_DATE', '2026-12-18')
OWNER = 'Rafa'
BAR = 'Bar (fim de semana)'
BUFFET = 'Buffet de casamento'
FORMATURA = 'Evento de formatura'
PROJETO = 'Projeto de cardápio'

# A regra de "não pode estar no futuro" e a abertura do dia usam o relógio: a geração inteira acontece no dia simulado.
domain.today = lambda: DAY
domain.now = lambda: datetime.fromisoformat(DAY + 'T10:00:00').replace(tzinfo=domain.TZ)

CONFIG = json.loads((ROOT / 'config.example.json').read_text())
CONFIG.update(name='Minhas metas', owner=OWNER, seed=[], schedule=[], goal_cents=600000,
              goal_start='2026-10-01', goal_start_estimated=False, goal_deadline='2026-12-31',
              monthly_goals={'2026-10': 150000, '2026-11': 160000, '2026-12': 180000})

# (situação, categoria, origem, valor, data do trabalho, data do recebimento ou da previsão)
ENTRIES = [
    # Outubro: tudo recebido (R$ 1.540,00)
    ('payment', 'freelance', BAR, '180', '2026-10-02', '2026-10-03'),
    ('payment', 'freelance', BAR, '180', '2026-10-09', '2026-10-10'),
    ('payment', 'freelance', BUFFET, '260', '2026-10-11', '2026-10-14'),
    ('payment', 'freelance', BAR, '200', '2026-10-16', '2026-10-17'),
    ('payment', 'freelance', FORMATURA, '250', '2026-10-17', '2026-10-21'),
    ('payment', 'freelance', BAR, '220', '2026-10-23', '2026-10-24'),
    ('payment', 'freelance', BUFFET, '250', '2026-10-25', '2026-10-28'),
    # Novembro: tudo recebido (R$ 1.740,00), meta de freela do mês não batida
    ('payment', 'freelance', BAR, '180', '2026-11-06', '2026-11-07'),
    ('payment', 'freelance', BUFFET, '260', '2026-11-08', '2026-11-11'),
    ('payment', 'freelance', BAR, '200', '2026-11-13', '2026-11-14'),
    ('payment', 'project', PROJETO, '400', None, '2026-11-18'),
    ('payment', 'freelance', BAR, '200', '2026-11-20', '2026-11-21'),
    ('payment', 'freelance', BUFFET, '280', '2026-11-22', '2026-11-25'),
    ('payment', 'freelance', BAR, '220', '2026-11-27', '2026-11-28'),
    # Dezembro até o dia 18: recebido (R$ 870,00)
    ('payment', 'freelance', BAR, '180', '2026-12-04', '2026-12-05'),
    ('payment', 'freelance', BAR, '200', '2026-12-05', '2026-12-06'),
    ('payment', 'freelance', BUFFET, '270', '2026-12-06', '2026-12-09'),
    ('payment', 'freelance', BAR, '220', '2026-12-11', '2026-12-12'),
    # A receber: o buffet passou da data prometida (único atrasado); o bar paga no dia 19
    ('pending', 'freelance', BUFFET, '280', '2026-12-13', '2026-12-15'),
    ('pending', 'freelance', BAR, '210', '2026-12-12', '2026-12-19'),
]


def build(folder):
    store = Store(folder, copy.deepcopy(CONFIG))
    with store.connection() as db:
        # Todo banco novo nasce com dois locais do proprietário; a demonstração usa só locais fictícios.
        db.execute('DELETE FROM workplaces')
        db.executemany('INSERT INTO workplaces(id,name,mode,amount_cents,commission_divisor) VALUES(?,?,?,?,NULL)', [
            ('demo-bar', BAR, 'hourly', 2500),
            ('demo-buffet', BUFFET, 'fixed', 27000),
            ('demo-formatura', FORMATURA, 'fixed', 30000),
        ])
    for index, (kind, category, source, amount, work_on, day) in enumerate(ENTRIES):
        payload = dict(kind=kind, income_category=category, source=source, amounts=[amount], date=day,
                       label='Turno' if source == BAR else 'Trabalho combinado' if category == 'freelance' else 'Projeto avulso',
                       request_key=f'demo:{index}')
        if work_on:
            payload['work_date'] = work_on
        store.apply(store.proposal(payload))
    agenda = [
        dict(date='2026-12-19', state='confirmed', workplace_id='demo-bar', start_time='18:00'),
        dict(date='2026-12-21', state='confirmed', workplace_id='demo-formatura', start_time='19:00', amount='300', payment_date='2026-12-24'),
        dict(date='2026-12-27', state='possible'),
    ]
    for index, item in enumerate(agenda):
        store.command({'entity': 'agenda', 'action': 'create', 'request_key': f'demo-agenda:{index}', **item})
    with store.connection() as db:
        # Os lançamentos deixam mensagens de confirmação no chat; a demonstração não mostra a conversa.
        db.execute('DELETE FROM messages')
    state = store.snapshot(DAY)
    state.update(ai_available=False, ai_connected=False, ai_backend='rules', ai_status='offline')
    return state


def main():
    with tempfile.TemporaryDirectory(prefix='metas-demo-') as folder:
        state = build(folder)
    json.dump(state, sys.stdout, ensure_ascii=False)


if __name__ == '__main__':
    main()
