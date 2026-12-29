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

DAY = os.environ.get('DEMO_DATE', '2027-01-14')
OWNER = 'Rafa'
BAR = 'Bar (fim de semana)'
BUFFET = 'Buffet de casamento'
FORMATURA = 'Evento de formatura'
EMPRESA = 'Empresa (salário)'
PROJETO = 'Projeto de cardápio'

# A regra de "não pode estar no futuro" e a abertura do dia usam o relógio: a geração inteira acontece no dia simulado.
domain.today = lambda: DAY
domain.now = lambda: datetime.fromisoformat(DAY + 'T10:00:00').replace(tzinfo=domain.TZ)

CONFIG = json.loads((ROOT / 'config.example.json').read_text())
CONFIG.update(name='Minhas metas', owner=OWNER, seed=[], schedule=[], goal_cents=2000000,
              goal_start='2026-10-01', goal_start_estimated=False, goal_deadline='2027-06-30',
              monthly_goals={'2026-10': 300000, '2026-11': 300000, '2026-12': 300000, '2027-01': 300000})

# (situação, categoria, origem, valor, data do trabalho, data do recebimento ou da previsão)
ENTRIES = [
    # Outubro: salário R$ 1.500,00 + freelas R$ 1.300,00
    ('payment', 'salary', EMPRESA, '1500', None, '2026-10-05'),
    ('payment', 'freelance', BAR, '220', '2026-10-03', '2026-10-04'),
    ('payment', 'freelance', BUFFET, '450', '2026-10-10', '2026-10-14'),
    ('payment', 'freelance', BAR, '240', '2026-10-17', '2026-10-18'),
    ('payment', 'freelance', FORMATURA, '390', '2026-10-24', '2026-10-28'),
    # Novembro: salário R$ 1.500,00 + R$ 1.250,00 (com projeto)
    ('payment', 'salary', EMPRESA, '1500', None, '2026-11-05'),
    ('payment', 'freelance', BAR, '230', '2026-11-07', '2026-11-08'),
    ('payment', 'project', PROJETO, '400', None, '2026-11-18'),
    ('payment', 'freelance', BUFFET, '450', '2026-11-21', '2026-11-25'),
    ('payment', 'freelance', BAR, '170', '2026-11-28', '2026-11-29'),
    # Dezembro: salário R$ 1.500,00 + R$ 1.420,00 (com projeto)
    ('payment', 'salary', EMPRESA, '1500', None, '2026-12-05'),
    ('payment', 'freelance', BAR, '250', '2026-12-05', '2026-12-06'),
    ('payment', 'freelance', BUFFET, '450', '2026-12-12', '2026-12-16'),
    ('payment', 'project', PROJETO, '600', None, '2026-12-18'),
    ('payment', 'freelance', BAR, '120', '2026-12-19', '2026-12-20'),
    # Janeiro até o dia 14: salário R$ 1.500,00 + freelas R$ 1.980,00
    ('payment', 'freelance', BAR, '650', '2027-01-01', '2027-01-02'),
    ('payment', 'freelance', BUFFET, '450', '2027-01-03', '2027-01-06'),
    ('payment', 'salary', EMPRESA, '1500', None, '2027-01-05'),
    ('payment', 'freelance', FORMATURA, '620', '2027-01-08', '2027-01-12'),
    ('payment', 'freelance', BAR, '260', '2027-01-09', '2027-01-10'),
    # Vai cair: o buffet paga na sexta, 15/01
    ('pending', 'freelance', BUFFET, '450', '2027-01-10', '2027-01-15'),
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
                       label='Turno' if source == BAR else 'Trabalho combinado' if category == 'freelance' else 'Salário' if category == 'salary' else 'Projeto avulso',
                       request_key=f'demo:{index}')
        if work_on:
            payload['work_date'] = work_on
        store.apply(store.proposal(payload))
    agenda = [
        dict(date='2027-01-16', state='confirmed', workplace_id='demo-bar', start_time='18:00'),
        dict(date='2027-01-30', state='possible'),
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
