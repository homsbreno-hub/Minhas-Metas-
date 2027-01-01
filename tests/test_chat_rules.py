"""Chat por regras (issue #24): interpretador puro, sem banco, sem relógio e sem IA.

Dados fictícios. A data de referência é 2026-12-23, uma quarta-feira.
"""
import copy
import re
import unittest

import chat_rules


def interpret(text, state, draft=None, *args, **kwargs):
    """chat_rules.interpret com a pergunta "Esse recebimento é do trabalho de DD/MM?" respondida "Não, é outro". Ela vale para o recebimento
    sem o dia do trabalho de um cliente com um único dia de trabalho em aberto, com ou sem a data do recebimento (decisão 8 e bateria 3
    do PR #47). Estes testes tratam do texto do recebimento; a pergunta tem os próprios testes (test_conta_do_trabalho e
    test_bateria3_pr47)."""
    result = chat_rules.interpret(text, state, draft, *args, **kwargs)
    if (result.get('draft') or {}).get('intent') == 'receipt_job':
        return chat_rules.interpret('não', state, result['draft'])
    return result

TODAY = '2026-12-23'


def row(ident, source, cents, status, category='freelance', received_on=None, due_on=None, work_on=None, key=None, exact=True,
        created='2026-12-01T10:00:00-03:00'):
    return {'id': ident, 'source': source, 'label': 'Registro fictício', 'amount_cents': cents, 'status': status,
            'received_on': received_on, 'due_on': due_on, 'shift_id': None, 'created_at': created, 'request_key': key or 'k-' + ident,
            'income_category': category, 'work_on': work_on, 'revision': 0, 'notes': '', 'received_date_exact': exact}


def make_state():
    """Retrato no formato de Store.snapshot(), do lançamento mais recente para o mais antigo."""
    ledger = [
        row('e-bar-180', 'Bar Exemplo', 18000, 'received', received_on='2026-12-18', work_on='2026-12-18', created='2026-12-18T22:00:00-03:00'),
        row('e-bar-250', 'Bar Exemplo', 25000, 'pending', due_on='2027-01-05', work_on='2026-12-13', created='2026-12-17T10:00:00-03:00'),
        row('e-alfa-280', 'Evento Alfa', 28000, 'scheduled', due_on='2026-12-28', work_on='2026-12-25', created='2026-12-16T10:00:00-03:00'),
        row('e-gama-90', 'Buffet Gama', 9000, 'received', received_on='2026-12-22', created='2026-12-15T10:00:00-03:00'),
        row('e-alfa-300', 'Evento Alfa', 30000, 'received', received_on='2026-12-10', created='2026-12-10T10:00:00-03:00'),
        row('e-delta-220', 'Restaurante Delta', 22000, 'received', received_on='2026-11-28', created='2026-11-28T10:00:00-03:00'),
        row('e-beta-2500', 'Empresa Beta', 250000, 'received', 'salary', received_on='2026-12-05', created='2026-11-27T10:00:00-03:00'),
        row('e-sigma-1200', 'Agencia Sigma', 120000, 'received', 'project', received_on='2026-11-15', created='2026-11-15T10:00:00-03:00'),
        row('e-gama-cancel', 'Buffet Gama', 15000, 'cancelled', received_on='2026-12-12', created='2026-11-14T10:00:00-03:00'),
        row('e-seed', 'Evento Alfa', 50000, 'received', received_on='2026-10-20', key='seed:0', exact=False, created='2026-10-28T10:00:00-03:00'),
    ]
    return {'date': TODAY, 'month': '2026-12', 'month_end': '2026-12-31', 'owner': 'Pessoa fictícia', 'due': [],
            'workplaces': [{'id': 'bar-exemplo', 'name': 'Bar Exemplo', 'mode': 'fixed', 'amount_cents': 0, 'commission_divisor': None}],
            'schedule': [{'id': 'ag-1', 'revision': 0, 'date': '2026-12-25', 'place': 'Evento Alfa', 'workplace_id': None, 'state': 'confirmed',
                          'status': 'Confirmado por você', 'time_note': 'Horário a reconfirmar', 'agreed_cents': 28000,
                          'due_on': '2026-12-28', 'entry_id': 'e-alfa-280'}],
            'pending_proposals': [], 'goal_id': 'base', 'goal_cents': 3000000, 'goal_start': '2026-10-08', 'goal_start_estimated': False,
            'deadline': '2026-12-31', 'goal_days_remaining': 8, 'goal_days_elapsed': 76, 'received_cents': 499000, 'pending_cents': 28000,
            'mapped_cents': 527000, 'gap_cents': 2473000, 'cash_gap_cents': 2501000, 'monthly_received_cents': 57000,
            'monthly_pending_cents': 28000, 'monthly_gap_cents': 215000, 'monthly_target_cents': 300000, 'ledger': ledger,
            'active_shift': None, 'messages': [], 'monthly_goals': {'2026-12': 300000}}


def other_job(result, state=None):
    """Recebimento sem data de um cliente com um único trabalho em aberto: o chat pergunta se é desse trabalho (bateria 2 do PR #47).
    Estes testes tratam do texto do recebimento, não dessa pergunta: respondem "Não, é outro" e seguem com o cartão."""
    if (result.get('draft') or {}).get('intent') == 'receipt_job':
        return interpret('não', state or make_state(), result['draft'])
    return result


def with_shift(state, divisor=33):
    state['active_shift'] = {'id': 'turno-ficticio', 'workplace_id': 'local-ficticio', 'source': 'Bar Exemplo', 'commission_divisor': divisor}
    return state


def payment(amount, source, day, category='freelance'):
    return {'kind': 'payment', 'amounts': [amount], 'source': source, 'date': day, 'income_category': category}


def pending(amount, source, due, work=None, category='freelance'):
    return {'kind': 'pending', 'amounts': [amount], 'source': source, 'date': due, 'work_date': work, 'income_category': category}


def scheduled(amount, source, due, work=None, category='freelance'):
    return {'kind': 'scheduled', 'amounts': [amount], 'source': source, 'date': due, 'work_date': work, 'income_category': category}


def cancel(entry):
    return {'kind': 'cancel_entry', 'entry_id': entry}


# (número do caso, mensagem, intenção, campos esperados da proposta ou None, campos que faltam no rascunho ou None)
# Em "campos esperados", work_date=None significa que a proposta não pode trazer data do trabalho.
CASES = [
    # A. Recebimento já ocorrido
    (1, 'recebi 180 do Bar Exemplo ontem', 'register_received', payment('180.00', 'Bar Exemplo', '2026-12-22'), None),
    (2, 'Recebi R$ 180,00 do Bar Exemplo hoje', 'register_received', payment('180.00', 'Bar Exemplo', '2026-12-23'), None),
    (3, 'caiu 250 do evento alfa hj', 'register_received', payment('250.00', 'Evento Alfa', '2026-12-23'), None),
    (4, 'o bar exemplo me pagou 150 reais ontem', 'register_received', payment('150.00', 'Bar Exemplo', '2026-12-22'), None),
    (5, 'recebi 1.250,50 da Empresa Beta dia 20/12', 'register_received', payment('1250.50', 'Empresa Beta', '2026-12-20', 'salary'), None),
    (6, 'recebi 1250.50 da empresa beta em 20/12/2026', 'register_received', payment('1250.50', 'Empresa Beta', '2026-12-20', 'salary'), None),
    (7, 'entrou 2 mil da Empresa Beta hoje', 'register_received', payment('2000.00', 'Empresa Beta', '2026-12-23', 'salary'), None),
    (8, 'pix de 90 do Buffet Gama anteontem', 'register_received', payment('90.00', 'Buffet Gama', '2026-12-21'), None),
    (9, 'recebi R$180 do bar exemplo na sexta', 'register_received', payment('180.00', 'Bar Exemplo', '2026-12-18'), None),
    (10, 'ganhei 300 no evento alfa dia 19', 'register_received', payment('300.00', 'Evento Alfa', '2026-12-19'), None),
    (11, 'recebi 220 do Restaurante Delta', 'register_received', payment('220.00', 'Restaurante Delta', '2026-12-23'), None),
    (12, 'Recebi 400 da Casa de Shows Omega ontem', 'register_incomplete', None, ['category']),
    (13, 'me pagaram 175,50 no bar exemplo segunda', 'register_received', payment('175.50', 'Bar Exemplo', '2026-12-21'), None),
    (14, 'recebi 180 do bar exemplo amanha', 'register_incomplete', None, ['date']),
    (15, 'recebi do bar exemplo ontem 180 e 20 de gorjeta', 'register_incomplete', None, ['amount']),
    # B. Trabalho feito, a receber
    (16, 'fiz um freela de 250 no Bar Exemplo dia 20/12, pagam dia 05/01', 'register_pending', pending('250.00', 'Bar Exemplo', '2027-01-05', '2026-12-20'), None),
    (17, 'trabalhei ontem no evento alfa, 300, vao pagar sexta', 'register_pending', pending('300.00', 'Evento Alfa', '2026-12-25', '2026-12-22'), None),
    (18, 'fiz um extra de 150 no buffet gama sabado, ainda nao recebi', 'register_incomplete', None, ['date']),
    (19, 'o Restaurante Delta me deve 200 do turno de domingo', 'register_incomplete', None, ['date']),
    (20, 'freela de R$ 180,00 no bar exemplo hj, pagam semana que vem', 'register_incomplete', None, ['date']),
    (21, 'fiz 2 diarias no evento alfa dia 18 e 19, total 500, pagamento dia 10/01', 'register_pending', pending('500.00', 'Evento Alfa', '2027-01-10', '2026-12-19'), None),
    (22, 'tenho 350 pra receber da Empresa Beta dia 30', 'register_pending', pending('350.00', 'Empresa Beta', '2026-12-30', None, 'salary'), None),
    (23, 'trabalhei hj no bar exemplo, 160, pagam amanha', 'register_pending', pending('160.00', 'Bar Exemplo', '2026-12-24', '2026-12-23'), None),
    (24, 'fiz freela de 220 dia 15/12 no Buffet Gama e eles pagam em 15/01/2027', 'register_pending', pending('220.00', 'Buffet Gama', '2027-01-15', '2026-12-15'), None),
    # C. Trabalho futuro agendado
    (25, 'agendar 300 da Empresa Beta para 10/01', 'register_scheduled', scheduled('300.00', 'Empresa Beta', '2027-01-10', None, 'salary'), None),
    (26, 'vou trabalhar no Evento Alfa sabado, 280', 'register_scheduled', scheduled('280.00', 'Evento Alfa', '2026-12-26', '2026-12-26'), None),
    (27, 'tenho freela amanha no bar exemplo de 180', 'register_scheduled', scheduled('180.00', 'Bar Exemplo', '2026-12-24', '2026-12-24'), None),
    (28, 'marca ai: reveillon no Evento Alfa dia 31/12, 600 reais, pagam dia 05/01', 'register_scheduled', scheduled('600.00', 'Evento Alfa', '2027-01-05', '2026-12-31'), None),
    (29, 'semana que vem tenho um extra no buffet gama, 200', 'register_incomplete', None, ['work_date']),
    (30, 'agenda um freela de 250 no restaurante delta sabado', 'register_scheduled', scheduled('250.00', 'Restaurante Delta', '2026-12-26', '2026-12-26'), None),
    (31, 'agendar 1.500,00 do projeto da Agencia Sigma para 20/01/2027', 'register_scheduled', scheduled('1500.00', 'Agencia Sigma', '2027-01-20', None, 'project'), None),
    (32, 'dia 27 vou fazer evento alfa 350', 'register_scheduled', scheduled('350.00', 'Evento Alfa', '2026-12-27', '2026-12-27'), None),
    (33, 'agendar freela no bar exemplo', 'register_incomplete', None, ['amount', 'work_date']),
    (34, 'amanha trabalho no Bar Exemplo, R$200, pagam no dia', 'register_scheduled', scheduled('200.00', 'Bar Exemplo', '2026-12-24', '2026-12-24'), None),
    # D. Salário
    (35, 'caiu meu salario de 2.500 hoje', 'register_received', payment('2500.00', 'Empresa Beta', '2026-12-23', 'salary'), None),
    (36, 'recebi o salario da Empresa Beta, 3 mil, dia 20', 'register_received', payment('3000.00', 'Empresa Beta', '2026-12-20', 'salary'), None),
    (37, 'salario de janeiro 2.800,00 da empresa beta cai dia 05/01', 'register_scheduled', scheduled('2800.00', 'Empresa Beta', '2027-01-05', None, 'salary'), None),
    (38, 'recebi adiantamento de 800 da empresa beta ontem', 'register_received', payment('800.00', 'Empresa Beta', '2026-12-22', 'salary'), None),
    (39, 'caiu o 13 da Empresa Beta, 1.400', 'register_received', payment('1400.00', 'Empresa Beta', '2026-12-23', 'salary'), None),
    # E. Projeto
    (40, 'recebi 1.200 do projeto da Agencia Sigma hoje', 'register_received', payment('1200.00', 'Agencia Sigma', '2026-12-23', 'project'), None),
    (41, 'fechei um projeto de 4 mil com a Agencia Sigma, pagam dia 15/01', 'register_incomplete', None, ['done']),
    (42, 'entrou a segunda parcela do projeto da agencia sigma 750,00 ontem', 'register_received', payment('750.00', 'Agencia Sigma', '2026-12-22', 'project'), None),
    (43, 'agendar parcela de 900 do projeto Agencia Sigma pra 28/12', 'register_scheduled', scheduled('900.00', 'Agencia Sigma', '2026-12-28', None, 'project'), None),
    # F. Cancelamento
    # "o último", com ou sem empresa: o chat lista os três últimos lançamentos criados e a pessoa escolhe (com um só, vai direto ao cartão).
    (44, 'cancela o ultimo lancamento', 'cancel_pick', None, None),
    (45, 'gostaria de cancelar a última ação lançada no trabalho Bar Exemplo', 'cancel_pick', None, None),
    (46, 'gostaria de cancelar a ultima acao lancada, no trabalho evento alfa', 'cancel_pick', None, None),
    (47, 'lancei errado, desfaz o ultimo', 'cancel_pick', None, None),
    (48, 'apaga o lançamento do buffet gama de ontem', 'cancel', cancel('e-gama-90'), None),
    (49, 'cancelar ultimo lançamento da Empresa Beta', 'cancel', cancel('e-beta-2500'), None),
    (50, 'quero cancelar o que acabei de lançar', 'cancel_pick', None, None),
    (51, 'cancela o freela de sexta no evento alfa', 'cancel', cancel('e-alfa-280'), None),
    (52, 'cancela o ultimo lançamento da Padaria Zeta', 'cancel', None, None),
    (53, 'cancela', 'cancel_confirm', None, None),
    (54, 'remove o lançamento de 180 do bar exemplo', 'cancel', cancel('e-bar-180'), None),
    # G. Consultas
    (55, 'quanto falta pra bater a meta do mes?', 'q_month_gap', None, None),
    (56, 'qto falta esse mes', 'q_month_gap', None, None),
    (57, 'quanto falta pra meta geral', 'q_goal_gap', None, None),
    (58, 'quanto ja fiz esse mes?', 'q_received', None, None),
    (59, 'quanto recebi do Bar Exemplo?', 'q_received', None, None),
    (60, 'qto recebi do evento alfa em dezembro', 'q_received', None, None),
    (61, 'quanto recebi em dezembro?', 'q_received', None, None),
    (62, 'quanto recebi em novembro', 'q_received', None, None),
    (63, 'quanto ganhei essa semana', 'q_received', None, None),
    (64, 'quanto recebi de 01/12 a 15/12?', 'q_received', None, None),
    (65, 'o que tenho a receber?', 'q_receivable', None, None),
    (66, 'quem ta me devendo', 'q_receivable', None, None),
    (67, 'quanto o buffet gama ainda me deve?', 'q_receivable', None, None),
    (68, 'quais foram meus ultimos lancamentos', 'q_recent', None, None),
    (69, 'me mostra os 5 ultimos lançamentos', 'q_recent', None, None),
    (70, 'quais os proximos trabalhos?', 'q_upcoming', None, None),
    (71, 'o que tenho na agenda semana que vem', 'q_upcoming', None, None),
    (72, 'tenho trabalho amanha?', 'q_upcoming', None, None),
    (73, 'quanto recebi ontem', 'q_received', None, None),
    (74, 'ja recebi os 250 do bar exemplo?', 'q_receivable', None, None),
    # H. Incentivo
    (75, 'to desanimado, sera que consigo bater a meta?', 'incentive', None, None),
    (76, 'me da uma força ai', 'incentive', None, None),
    (77, 'como to indo?', 'incentive', None, None),
    (78, 'preciso de motivacao hj', 'incentive', None, None),
    (79, 'sera q vale a pena pegar mais um freela esse mes?', 'incentive', None, None),
    # I. Saudações e ajuda
    (80, 'oi', 'greeting', None, None),
    (81, 'bom dia', 'greeting', None, None),
    (82, 'e ai, blz?', 'greeting', None, None),
    (83, 'obrigado!', 'thanks', None, None),
    (84, 'o que vc sabe fazer?', 'help', None, None),
    (85, 'ajuda', 'help', None, None),
    (86, 'como eu lanço um freela?', 'help', None, None),
    (87, 'como cancelo um lançamento?', 'help', None, None),
    # J. Mensagens incompletas
    (88, 'recebi do bar exemplo ontem', 'register_incomplete', None, ['amount']),
    (89, 'recebi 180 ontem', 'register_incomplete', None, ['source']),
    (90, 'recebi 200', 'register_incomplete', None, ['source']),
    (91, 'fiz um freela ontem', 'register_incomplete', None, ['source', 'amount', 'date']),
    (92, 'trabalhei no evento alfa', 'register_incomplete', None, ['amount', 'work_date', 'date']),
    (93, 'quero lançar um trabalho', 'guided', None, None),
    (94, 'vou trabalhar no bar exemplo', 'register_incomplete', None, ['amount', 'work_date']),
    (95, 'recebi 300 de um lugar novo ontem', 'register_incomplete', None, ['source']),
    # K. Respostas curtas: sem rascunho aberto não viram lançamento
    (96, 'Bar Exemplo', 'unknown', None, None),
    (97, 'bar exemplo', 'unknown', None, None),
    (98, 'ontem', 'unknown', None, None),
    (99, 'hj', 'unknown', None, None),
    (100, '200', 'help', None, None),
    (101, 'R$ 200,00', 'help', None, None),
    (102, 'freelance', 'unknown', None, None),
    (103, 'salario', 'unknown', None, None),
    (104, 'projeto', 'unknown', None, None),
    (105, 'dia 20', 'unknown', None, None),
    (106, '20/12', 'unknown', None, None),
    (107, 'sexta', 'unknown', None, None),
    (108, 'foi 180, no evento alfa', 'unknown', None, None),
    (109, 'nao, era 250', 'unknown', None, None),
    (110, 'deixa pra la', 'no_launch', None, None),
    (111, 'amanha', 'unknown', None, None),
    # L. Não devem virar lançamento
    (112, 'se eu receber 500 do bar exemplo bato a meta?', 'simulate', None, None),
    (113, 'e se eu fizer mais 3 freelas de 200?', 'simulate', None, None),
    (114, 'quanto preciso ganhar por dia pra chegar em 5 mil?', 'simulate', None, None),
    (115, 'por exemplo: recebi 180 do bar exemplo ontem', 'no_launch', None, None),
    (116, 'posso escrever tipo "recebi 100 do Bar Exemplo"?', 'no_launch', None, None),
    (117, 'quanto da 180 mais 250?', 'unknown', None, None),
    (118, 'o bar exemplo paga 180 ou 200 a diaria?', 'unknown', None, None),
    (119, 'acho que vou receber uns 300 semana que vem', 'no_launch', None, None),
    (120, 'queria receber 10 mil esse mes kkk', 'no_launch', None, None),
    (121, 'minha meta é 5 mil', 'no_launch', None, None),
    (122, 'nao recebi os 250 do bar exemplo ainda', 'q_receivable', None, None),
    (123, 'ontem nao trabalhei', 'no_launch', None, None),
    (124, 'recebi 2 mensagens do bar exemplo', 'unknown', None, None),
    (125, 'o evento alfa tem 300 convidados sabado', 'unknown', None, None),
    # M. Turno e comandas
    (126, 'entrei 18h10', 'shift_start', None, None),  # sem o trabalho dito, o chat pergunta qual (issue #34)
    (127, 'cheguei no bar exemplo 18h', 'shift_start', None, None),  # Bar Exemplo é de valor fixo: sem turno (regra do dono)
    (128, 'começando o turno agora', 'shift_start', None, None),
    (129, 'sai 02h30', 'shift_close', {'kind': 'close', 'date': TODAY, 'end_time': '02:30'}, None),
    (130, 'encerrei o turno', 'shift_close', None, None),
    (131, 'entrei as 19:00 no bar exemplo e sai 01:15', 'shift_start', None, None),  # valor fixo: sem turno
    (132, 'comanda 152', 'tickets', None, None),
    (133, 'comandas 101, 102 e 110', 'tickets', None, None),
    (134, 'fechei a comanda 87 de 240', 'tickets', None, None),
    (135, 'atendi 12 mesas hoje', 'unknown', None, None),
]

# Outras frases que parecem lançamento e não podem gerar proposta nem rascunho.
FALSE_POSITIVES = [
    'recebi?', 'vou receber 500 do bar exemplo?', 'o bar exemplo ja me pagou?', 'nao recebi nada', 'recebi 3 ligacoes da empresa beta',
    'preciso receber 500 do bar exemplo', 'caiu a internet aqui', 'fiz um bolo ontem', 'marca um horario pra mim', 'gastei 50 no mercado',
    'paguei 200 da conta de luz', 'transferi 300 para a poupanca', 'apaga tudo', 'cancela o turno', 'cancela a comanda 12',
    'talvez eu receba 400 do evento alfa', 'suponha que eu receba 900 da empresa beta', 'simula 300 a mais', 'imagina receber 2 mil hoje',
    'meu numero é 11 99999 0000', 'hoje é dia 23', 'sao 18h10', 'kkkk', '?', 'quantos dias faltam pro natal?',
    'a meta de dezembro é 3 mil', 'recebi um convite do evento alfa', 'quanto vale 2 mil dividido por 9?', 'o buffet gama fica onde?',
]

# Frases da revisão: entram nas invariantes do contrato com todos os rascunhos e estados.
REVIEW_PHRASES = [
    'recebi 180 do bar exemplo dia 30/12', 'trabalhei no bar exemplo dia 10/12 por 250, pagam dia 15/12', 'recebi 280 evento alfa 28/12', 'recebi 180 do bar exemplo dia 31',
    'agendar 300 para 10/01', 'fiz um freela de 250 dia 20/12, pagam dia 05/01', 'trabalhei ontem no evento alfa', '10 jan', '30.', 'daqui 15', '20.12', 'Studio 54',
    'Casa Nova', 'pode ser', 'espera', 'ja recebi', 'ja pagaram', 'recebi 180 do Studio 54 ontem', 'recebi 300 da Casa Nova ontem', 'entrou 2 mil e 500 da Empresa Beta hoje',
    'recebi mil e 200 da empresa beta ontem', 'recebi 2 mil e 500 de gorjeta do bar exemplo', 'nunca recebi 180 do bar exemplo', 'o pix de 90 do buffet gama ainda nao foi pago',
    'deveria ter recebido 180 do bar exemplo ontem', 'sonhei que recebi 2 mil da empresa beta', 'nao vou trabalhar no bar exemplo sexta',
    'recebi 180 do bar exemplo pelo trabalho na sexta', 'trabalhei ontem no bar exemplo e ja recebi os 180', 'fiz um freela de 250 no bar exemplo sabado, me pagaram na hora',
    'recebi hoje 180 do freela de sabado no bar exemplo', 'recebi 250 do bar exemplo hoje, do freela do dia 20', 'cancela o último freela que fiz na Padoca Azul',
    'cancela o último lançamento do evento', 'cancela o ultimo agendamento', 'cancela o penultimo lançamento', 'cancela os 2 ultimos lançamentos',
    'nao quero cancelar o ultimo lançamento', 'posso cancelar um lançamento?', 'o bar exemplo cancelou comigo', 'quanto falta receber do bar exemplo?',
    'quanto recebi entre 01/12 e 15/12', 'quanto recebi desde segunda', 'quanto recebi no ano passado', 'quanto recebi nos ultimos 7 dias', 'quanto recebi de 20/12 a 05/01',
    'quanto fiz em novembro e dezembro', 'quanto recebi por semana?', 'lança 180 do bar exemplo ontem', 'recebi 180 do bar exemplo ontem, pode lançar?',
    'o bar exemplo pagou 180 ontem', 'vou receber 180 do bar exemplo amanha', 'amanha tem freela no bar exemplo, 200', 'amanha cai 2.800 da empresa beta',
    'recebi 180 do bar exemplo em 20.12', 'recebi 180 do bar exemplo em 20-12', 'recebi 180 do bar exemplo semana passada', 'recebi 180 do bar exemplo em novembro',
    'recebi 200 de ajuda de custo da empresa beta ontem', 'recebi 180 do bar exemplo ontem, quanto falta agora?', 'trabalhei sabado e domingo no bar exemplo, 150 cada, pagam sexta',
    'recebi 3 parcelas de 500 da agencia sigma hoje', 'recebi 300 de horas extras da Empresa Beta ontem', 'recebi adiantamento de 300 do Buffet Lima ontem',
    'agendar freela de 200 no bar exemplo para sexta', 'agendar freela de 200 no bar exemplo pra sabado, pagam segunda', 'qual o proximo trabalho?',
    'qual foi o ultimo lançamento?', 'quando o bar exemplo vai me pagar', 'o bar exemplo me deve 180?', 'quanto falta pra meta do mês e pra meta geral?',
    'fiz um freela de 250 no Bar Exemplo dia 20/12, entrei 18h e saí 23h, pagam dia 05/01', 'recebi 300 do Bar Exemplo hoje, caiu 14:30 quando saí do banco',
    '152,00\n98,50\n210', 'me ajuda a planejar janeiro', 'recebi uma proposta de 3000 da Firma Beta, vale a pena?', 'trabalhei no evento alfa dia 25/12 por 280, pagam dia 28/12',
]


def run(text, state=None, draft=None):
    return interpret(text, state or make_state(), draft)


def talk(*messages, state=None):
    """Conversa em sequência, levando o rascunho de uma mensagem para a seguinte."""
    result, draft = None, None
    for text in messages:
        result = interpret(text, state or make_state(), draft)
        draft = result['draft']
    return result


# Rei 3 (pedido 1 e D2): empresa nova de freelance ou projeto passa pela forma, pelo valor e pelo prazo antes do cartão.
NEW_TERMS = ('valor fixo', 'varia', 'pular')
NEW_PLACE = {'mode': 'fixed', 'amount': '0.00'}


def skip_terms(result, state=None):
    """Responde as etapas da empresa nova (valor fixo, varia, sem prazo) até o cartão."""
    for answer in NEW_TERMS:
        if (result.get('draft') or {}).get('asked') not in ('mode', 'rate', 'term'):
            break
        result = interpret(answer, state or make_state(), result['draft'])
    return result


class PhraseTableTest(unittest.TestCase):
    def test_every_phrase_gets_the_expected_intent_fields_and_missing_list(self):
        self.assertEqual([case[0] for case in CASES], list(range(1, 136)))
        for number, text, intent, fields, missing in CASES:
            with self.subTest(case=number, text=text):
                result = run(text)
                self.assertEqual(result['intent'], intent)
                if fields is None:
                    self.assertIsNone(result['proposal'])
                else:
                    self.assertIsNotNone(result['proposal'], result['reply'])
                    for key, value in fields.items():
                        if value is None:
                            self.assertNotIn(key, result['proposal'])
                        else:
                            self.assertEqual(result['proposal'].get(key), value, key)
                if missing is None:
                    if intent not in ('cancel_confirm', 'cancel_pick', 'guided', 'shift_start'):
                        self.assertIsNone(result['draft'])
                else:
                    self.assertEqual(result['draft']['missing'], missing)
                    self.assertEqual(result['draft']['asked'], missing[0])

    def test_messages_that_must_never_become_a_launch(self):
        never = [text for number, text, *_ in CASES if 96 <= number <= 125 or number == 135] + FALSE_POSITIVES
        for text in never:
            for state in (make_state(), with_shift(make_state())):
                with self.subTest(text=text, shift=bool(state['active_shift'])):
                    result = run(text, state)
                    if text in ('200', 'R$ 200,00') and state['active_shift']:
                        self.assertEqual(result['proposal']['kind'], 'tickets')  # comandas do turno aberto, comportamento preservado
                        continue
                    self.assertIsNone(result['proposal'], result['reply'])
                    self.assertIsNone(result['draft'], result['reply'])

    def test_questions_with_numbers_are_left_for_the_fallback(self):
        for text in ('quanto da 180 mais 250?', 'o bar exemplo paga 180 ou 200 a diaria?', 'recebi 2 mensagens do bar exemplo', 'atendi 12 mesas hoje'):
            with self.subTest(text=text):
                result = run(text)
                self.assertFalse(result['understood'])
                self.assertIn('Nada é gravado sem você confirmar', result['reply'])

    def test_everything_else_in_the_table_is_understood_by_the_rules(self):
        for number, text, intent, *_ in CASES:
            with self.subTest(case=number):
                # Um número solto (casos 100 e 101) ganha a dica das regras, mas segue para a IA quando ela existe.
                self.assertEqual(run(text)['understood'], intent != 'unknown' and number not in (100, 101))


class ReceivedTest(unittest.TestCase):
    def test_missing_date_assumes_today_and_says_so(self):
        for text in ('recebi 220 do Restaurante Delta', 'caiu o 13 da Empresa Beta, 1.400'):
            with self.subTest(text=text):
                result = run(text)
                self.assertEqual(result['proposal']['date'], TODAY)
                self.assertIn('Usei a data de hoje (23/12)', result['reply'])
        completed = other_job(talk('recebi 200', 'evento alfa'))
        self.assertEqual(completed['proposal']['date'], TODAY)
        self.assertIn('Usei a data de hoje', completed['reply'])

    def test_new_source_asks_the_income_type_and_remembers_the_rest(self):
        result = run('Recebi 400 da Casa de Shows Omega ontem')
        self.assertIn('Salário, Projeto ou Freelance', result['reply'])
        self.assertIn('Casa de Shows Omega', result['reply'])
        draft = result['draft']
        self.assertEqual((draft['source'], draft['source_known'], draft['amount'], draft['date']), ('Casa de Shows Omega', False, '400.00', '2026-12-22'))
        for answer, category in (('freelance', 'freelance'), ('salario', 'salary'), ('projeto', 'project'), ('Freela', 'freelance')):
            with self.subTest(answer=answer):
                done = skip_terms(interpret(answer, make_state(), draft))
                place = {} if category == 'salary' else {'new_workplace': NEW_PLACE}  # Rei 3 (D2): o cadastro vai no cartão
                self.assertEqual(done['proposal'], {'kind': 'payment', 'source': 'Casa de Shows Omega', 'amounts': ['400.00'],
                                                    'income_category': category, 'date': '2026-12-22', 'label': 'Recebimento informado no chat', **place})
                self.assertIsNone(done['draft'])

    def test_future_receipt_is_refused_and_can_become_a_scheduled_value(self):
        result = run('recebi 180 do bar exemplo amanha')
        self.assertIn('Recebimento não pode ter data futura (24/12)', result['reply'])
        self.assertEqual(result['draft']['rejected_date'], '2026-12-24')
        booked = interpret('agendar', make_state(), result['draft'])
        self.assertEqual(booked['proposal']['kind'], 'scheduled')
        self.assertEqual((booked['proposal']['date'], booked['proposal']['work_date']), ('2026-12-24', '2026-12-24'))
        self.assertIsNone(booked['draft'])
        fixed = interpret('ontem', make_state(), result['draft'])
        self.assertEqual((fixed['proposal']['kind'], fixed['proposal']['date']), ('payment', '2026-12-22'))
        again = interpret('amanha', make_state(), result['draft'])
        self.assertIsNone(again['proposal'])
        self.assertEqual(again['draft']['rejected_date'], '2026-12-24')

    def test_two_values_ask_which_one_instead_of_guessing(self):
        result = run('recebi do bar exemplo ontem 180 e 20 de gorjeta')
        for piece in ('R$ 180,00', 'R$ 20,00', 'R$ 200,00'):
            self.assertIn(piece, result['reply'])
        total = interpret('R$ 200,00', make_state(), result['draft'])
        self.assertEqual(total['proposal'], {'kind': 'payment', 'source': 'Bar Exemplo', 'amounts': ['200.00'], 'income_category': 'freelance',
                                             'date': '2026-12-22', 'label': 'Recebimento informado no chat'})

    def test_salary_without_company_uses_the_only_salary_source_and_says_so(self):
        result = run('caiu meu salario de 2.500 hoje')
        self.assertIn('Usei Empresa Beta, única origem de salário', result['reply'])
        state = make_state()
        state['ledger'].insert(0, row('e-outra', 'Empresa Kappa', 300000, 'received', 'salary', received_on='2026-12-01'))
        asked = run('caiu meu salario de 2.500 hoje', state)
        self.assertIsNone(asked['proposal'])
        self.assertEqual(asked['draft']['asked'], 'source')

    def test_receipt_matching_one_open_entry_confirms_it_instead_of_duplicating(self):
        result = run('recebi 250 do bar exemplo hoje')
        self.assertEqual(result['proposal'], {'kind': 'receive', 'entry_id': 'e-bar-250', 'date': TODAY})
        self.assertIn('sem duplicar.', result['reply'])
        state = make_state()
        state['ledger'].insert(0, row('e-bar-250b', 'Bar Exemplo', 25000, 'scheduled', due_on='2026-12-30'))
        many = run('recebi 250 do bar exemplo hoje', state)
        self.assertIsNone(many['proposal'])
        self.assertIn('Há mais de um pagamento com esse valor', many['reply'])

    def test_money_formats_and_numbers_that_are_not_money(self):
        table = [('recebi 180 do bar exemplo', '180.00'), ('recebi R$ 180 do bar exemplo', '180.00'), ('recebi 180 reais do bar exemplo', '180.00'),
                 ('recebi 1.250,50 do bar exemplo', '1250.50'), ('recebi 1250.50 do bar exemplo', '1250.50'), ('recebi 2 mil do bar exemplo', '2000.00'),
                 ('recebi 2,5 mil do bar exemplo', '2500.00'), ('recebi 2k do bar exemplo', '2000.00'), ('recebi 1.250 do bar exemplo', '1250.00'),
                 ('recebi 175,5 do bar exemplo', '175.50'), ('recebi 180 do bar exemplo dia 20', '180.00'), ('recebi 180 do bar exemplo em 20/12', '180.00'),
                 ('recebi 180 do bar exemplo hoje 18h10', '180.00'), ('recebi 180 do bar exemplo as 19:30', '180.00'),
                 ('recebi 180 do bar exemplo por 2 turnos', '180.00'), ('dia 20 recebi 180 reais do bar exemplo', '180.00')]
        for text, amount in table:
            with self.subTest(text=text):
                self.assertEqual(other_job(run(text))['proposal']['amounts'], [amount])
        for text in ('recebi 0 do bar exemplo', 'recebi 99999999999 do bar exemplo'):
            with self.subTest(text=text):
                self.assertIsNone(run(text)['proposal'])

    def test_impossible_date_is_reported_and_the_draft_is_kept(self):
        result = run('recebi 180 do bar exemplo em 31/02')
        self.assertIsNone(result['proposal'])
        self.assertIn('Não reconheci a data 31/02. Escreva como 20/12.', result['reply'])
        fixed = interpret('20/12', make_state(), result['draft'])
        self.assertEqual(fixed['proposal']['date'], '2026-12-20')


class PendingAndScheduledTest(unittest.TestCase):
    def test_pending_without_payment_date_keeps_the_work_date_and_asks(self):
        for text, work in (('fiz um extra de 150 no buffet gama sabado, ainda nao recebi', '2026-12-19'),
                           ('o Restaurante Delta me deve 200 do turno de domingo', '2026-12-20')):
            with self.subTest(text=text):
                result = run(text)
                self.assertEqual(result['draft']['work_date'], work)
                self.assertIn('Quando pagam?', result['reply'])
        unknown = talk('fiz um extra de 150 no buffet gama sabado, ainda nao recebi', 'não sei')
        self.assertEqual((unknown['proposal']['kind'], unknown['proposal']['date'], unknown['proposal']['work_date']), ('pending', TODAY, '2026-12-19'))
        self.assertIn('Sem previsão: deixei para hoje', unknown['reply'])
        friday = talk('fiz um extra de 150 no buffet gama sabado, ainda nao recebi', 'sexta')
        self.assertEqual(friday['proposal']['date'], '2026-12-25')

    def test_vague_dates_ask_for_the_exact_day(self):
        pay = run('freela de R$ 180,00 no bar exemplo hj, pagam semana que vem')
        self.assertIn('dia exato do pagamento', pay['reply'])
        self.assertEqual(pay['draft']['work_date'], TODAY)
        work = run('semana que vem tenho um extra no buffet gama, 200')
        self.assertIn('Qual o dia do trabalho?', work['reply'])
        self.assertIn('dia exato', work['reply'])
        done = interpret('dia 29', make_state(), work['draft'])
        self.assertEqual((done['proposal']['kind'], done['proposal']['work_date'], done['proposal']['date']), ('scheduled', '2026-12-29', '2026-12-29'))

    def test_two_days_use_the_last_one_and_say_so(self):
        result = run('fiz 2 diarias no evento alfa dia 18 e 19, total 500, pagamento dia 10/01')
        self.assertIn('Usei o último dia citado (19/12)', result['reply'])

    def test_scheduled_freelance_defaults_payment_to_the_work_day_and_says_so(self):
        result = run('vou trabalhar no Evento Alfa sabado, 280')
        self.assertIn('Coloquei o pagamento no dia do trabalho (26/12)', result['reply'])
        same_day = run('amanha trabalho no Bar Exemplo, R$200, pagam no dia')
        self.assertNotIn('Coloquei o pagamento', same_day['reply'])

    def test_incomplete_schedule_asks_value_first(self):
        result = run('agendar freela no bar exemplo')
        self.assertIn('Qual o valor?', result['reply'])
        then = interpret('200', make_state(), result['draft'])
        self.assertIn('Qual o dia do trabalho?', then['reply'])
        done = interpret('sabado', make_state(), then['draft'])
        self.assertEqual(done['proposal'], {'kind': 'scheduled', 'source': 'Bar Exemplo', 'amounts': ['200.00'], 'income_category': 'freelance',
                                            'date': '2026-12-26', 'label': 'Trabalho agendado pelo chat', 'work_date': '2026-12-26'})

    def test_closed_deal_asks_whether_the_work_was_done(self):
        result = run('fechei um projeto de 4 mil com a Agencia Sigma, pagam dia 15/01')
        self.assertIn('já foi feito ou ainda vai acontecer', result['reply'])
        done = interpret('ja foi feito', make_state(), result['draft'])
        self.assertEqual((done['proposal']['kind'], done['proposal']['date'], done['proposal']['income_category']), ('pending', '2027-01-15', 'project'))
        future = interpret('ainda vai acontecer', make_state(), result['draft'])
        self.assertEqual((future['proposal']['kind'], future['proposal']['date']), ('scheduled', '2027-01-15'))
        self.assertNotIn('work_date', future['proposal'])

    def test_dates_follow_the_intent_and_cross_the_year(self):
        table = [('recebi 100 do bar exemplo 05/01/2026', 'date', '2026-01-05'), ('agendar 100 da empresa beta para 05/01', 'date', '2027-01-05'),
                 ('agendar 100 da empresa beta para 23/12', 'date', '2026-12-23'), ('recebi 100 do bar exemplo quarta', 'date', '2026-12-16'),
                 ('vou trabalhar no bar exemplo quarta, 100', 'work_date', '2026-12-30'), ('recebi 100 do bar exemplo dia 5', 'date', '2026-12-05'),
                 ('recebi 100 do bar exemplo em 5 de dezembro', 'date', '2026-12-05'), ('recebi 100 do bar exemplo em 20/12/26', 'date', '2026-12-20'),
                 ('vou trabalhar no bar exemplo depois de amanha, 100', 'work_date', '2026-12-25'),
                 ('vou trabalhar no bar exemplo sexta que vem, 100', 'work_date', '2026-12-25')]
        for text, field, expected in table:
            with self.subTest(text=text):
                self.assertEqual(run(text)['proposal'][field], expected)

    def test_work_in_the_future_becomes_scheduled_and_in_the_past_becomes_pending(self):
        future = run('trabalhei no bar exemplo, 200, dia 30/12/2026, pagam dia 05/01')
        self.assertEqual(future['proposal']['kind'], 'scheduled')
        past = run('agendar freela de 200 no bar exemplo ontem, pagam dia 05/01')
        self.assertEqual((past['proposal']['kind'], past['proposal']['work_date']), ('pending', '2026-12-22'))


class DraftTest(unittest.TestCase):
    def test_answer_completes_what_was_missing(self):
        for answer in ('Bar Exemplo', 'bar exemplo', 'do Bar Exemplo', 'exemplo'):
            with self.subTest(answer=answer):
                result = talk('recebi 180 ontem', answer)
                self.assertEqual(result['proposal'], {'kind': 'payment', 'source': 'Bar Exemplo', 'amounts': ['180.00'], 'income_category': 'freelance',
                                                      'date': '2026-12-22', 'label': 'Recebimento informado no chat'})
                self.assertIsNone(result['draft'])
        for answer in ('200', 'R$ 200,00', 'foram 200 reais'):
            with self.subTest(answer=answer):
                result = talk('recebi do bar exemplo ontem', answer)
                self.assertEqual((result['proposal']['kind'], result['proposal']['amounts'], result['proposal']['date']), ('payment', ['200.00'], '2026-12-22'))

    def test_two_fields_at_once_and_corrections(self):
        both = other_job(talk('recebi 200', 'foi 180, no evento alfa'))
        self.assertEqual((both['proposal']['source'], both['proposal']['amounts']), ('Evento Alfa', ['180.00']))
        fixed = talk('recebi do bar exemplo ontem', 'nao, era 260')
        self.assertEqual((fixed['proposal']['kind'], fixed['proposal']['amounts']), ('payment', ['260.00']))
        # R$ 250,00 do Bar Exemplo já está a receber: a correção confirma esse pagamento em vez de duplicar.
        matched = talk('recebi do bar exemplo ontem', 'nao, era 250')
        self.assertEqual(matched['proposal'], {'kind': 'receive', 'entry_id': 'e-bar-250', 'date': '2026-12-22'})
        rewritten = talk('recebi 180 ontem', 'ops, 190', 'bar exemplo')
        self.assertEqual(rewritten['proposal']['amounts'], ['190.00'])

    def test_dates_in_answers_follow_the_draft(self):
        open_draft = run('recebi 200')['draft']
        for answer, expected in (('ontem', '2026-12-22'), ('hj', TODAY), ('dia 20', '2026-12-20'), ('20/12', '2026-12-20'), ('sexta', '2026-12-18')):
            with self.subTest(answer=answer):
                step = interpret(answer, make_state(), open_draft)
                self.assertIsNone(step['proposal'])
                self.assertEqual((step['draft']['date'], step['draft']['amount'], step['draft']['asked']), (expected, '200.00', 'source'))
        booked = talk('vou trabalhar no bar exemplo', '200', 'sexta')
        self.assertEqual(booked['proposal']['work_date'], '2026-12-25')
        tomorrow = talk('vou trabalhar no bar exemplo', '200', 'amanha')
        self.assertEqual(tomorrow['proposal']['work_date'], '2026-12-24')
        refused = talk('recebi 200', 'amanha')
        self.assertIsNone(refused['proposal'])
        self.assertEqual(refused['draft']['rejected_date'], '2026-12-24')
        day_only = talk('vou trabalhar no bar exemplo', '200', '28')
        self.assertEqual((day_only['proposal']['work_date'], day_only['proposal']['amounts']), ('2026-12-28', ['200.00']))

    def test_company_answer_can_be_new_but_small_talk_is_not_a_company(self):
        new = talk('recebi 180', 'Padaria Zeta ontem')
        self.assertEqual((new['draft']['source'], new['draft']['source_known'], new['draft']['date'], new['draft']['asked']), ('Padaria Zeta', False, '2026-12-22', 'category'))
        self.assertEqual(skip_terms(interpret('freela', make_state(), new['draft']))['proposal']['source'], 'Padaria Zeta')
        for answer in ('nao lembro', 'nao sei', 'sim', 'ok', 'hmm'):
            with self.subTest(answer=answer):
                result = talk('recebi 180 ontem', answer)
                self.assertIsNone(result['proposal'])
                self.assertIsNone(result['draft']['source'])
                self.assertIn('De qual empresa?', result['reply'])

    def test_giving_up_clears_the_draft_and_writes_nothing(self):
        for answer in ('deixa pra la', 'deixa pra lá', 'esquece', 'cancela', 'cancelar'):
            with self.subTest(answer=answer):
                result = talk('recebi do bar exemplo ontem', answer)
                self.assertEqual((result['intent'], result['draft'], result['proposal']), ('draft_cleared', None, None))
                self.assertIn('Nada foi lançado', result['reply'])

    def test_lone_number_needs_an_open_draft(self):
        self.assertIsNone(run('200')['proposal'])
        self.assertIn('Recebi só um número', run('200')['reply'])
        self.assertEqual(talk('recebi do bar exemplo ontem', '200')['proposal']['amounts'], ['200.00'])
        # Com turno aberto e rascunho aberto, o número responde ao rascunho, não vira comanda.
        self.assertEqual(talk('recebi do bar exemplo ontem', '200', state=with_shift(make_state()))['proposal']['kind'], 'payment')

    def test_stale_or_foreign_draft_is_ignored(self):
        draft = run('recebi 180 ontem')['draft']
        for broken in ({**draft, 'day': '2026-12-22'}, {**draft, 'v': 99}, {**draft, 'turns': 9}, {'qualquer': 'coisa'}, 'texto', 7, []):
            with self.subTest(draft=broken):
                result = interpret('Bar Exemplo', make_state(), broken)
                self.assertIsNone(result['proposal'])
                self.assertIsNone(result['draft'])

    def test_two_useless_answers_discard_the_draft(self):
        draft = run('recebi do bar exemplo ontem')['draft']
        first = interpret('hmm sei la', make_state(), draft)
        self.assertEqual(first['draft']['misses'], 1)
        self.assertIn('Qual o valor?', first['reply'])
        self.assertIn('deixa pra lá', first['reply'])
        second = interpret('pois é', make_state(), first['draft'])
        self.assertEqual((second['intent'], second['draft'], second['proposal']), ('draft_cleared', None, None))
        self.assertIn('descartei o rascunho', second['reply'])

    def test_questions_in_the_middle_keep_the_draft_and_remind_it(self):
        draft = run('recebi do bar exemplo ontem')['draft']
        for text, intent in (('quanto falta?', 'q_month_gap'), ('o que tenho a receber?', 'q_receivable'), ('ajuda', 'help'), ('como to indo?', 'incentive')):
            with self.subTest(text=text):
                result = interpret(text, make_state(), draft)
                self.assertEqual(result['intent'], intent)
                self.assertIn('Seu lançamento em aberto continua: falta o valor.', result['reply'])
                self.assertEqual({k: v for k, v in result['draft'].items() if k != 'turns'}, {k: v for k, v in draft.items() if k != 'turns'})
                self.assertEqual(interpret('200', make_state(), result['draft'])['proposal']['amounts'], ['200.00'])
        hello = interpret('obrigado', make_state(), draft)
        self.assertEqual(hello['reply'], 'Por nada!')
        self.assertEqual(hello['draft']['asked'], 'amount')

    def test_new_complete_launch_replaces_the_open_draft(self):
        result = talk('recebi do bar exemplo ontem', 'recebi 300 do evento alfa hoje')
        self.assertEqual((result['proposal']['source'], result['proposal']['amounts'], result['proposal']['date']), ('Evento Alfa', ['300.00'], TODAY))

    def test_draft_only_holds_structured_fields(self):
        draft = run('recebi 180 ontem, segredo ficticio 12345')['draft']
        self.assertNotIn('segredo', repr(draft))
        # Rei 2: os botões da pergunta (asked_options, até 8 com 40 caracteres) ficam à parte; o resto continua pequeno.
        self.assertLess(len(repr({k: v for k, v in draft.items() if k != 'asked_options'})), 600)
        self.assertEqual([o['value'] for o in draft['asked_options']], [o['value'] for o in run('recebi 180 ontem')['options']])

    def test_free_launch_asks_company_value_and_situation(self):
        # Com algum dado na frase, o lançamento continua pelo texto livre ("quero lançar", sem nada, abre o passo a passo).
        first = run('quero lançar um trabalho de 200')
        self.assertEqual(first['reply'], 'Anotei: R$ 200,00. De qual empresa?')
        # Rei 2: a pergunta da empresa traz como botões as empresas já usadas (lançamentos ativos e clientes cadastrados).
        self.assertEqual([o['label'] for o in first['options']],
                         ['Bar Exemplo', 'Evento Alfa', 'Buffet Gama', 'Restaurante Delta', 'Empresa Beta', 'Agencia Sigma', 'Outra empresa'])  # pedido 1 (Rei 3)
        second = interpret('Bar Exemplo', make_state(), first['draft'])
        self.assertIn('Você já recebeu, vai receber depois ou é um trabalho agendado?', second['reply'])
        self.assertEqual([o['label'] for o in second['options']], ['Já recebi', 'Vou receber depois', 'É um trabalho agendado'])
        done = other_job(interpret('ja recebi', make_state(), second['draft']))
        self.assertEqual((done['proposal']['kind'], done['proposal']['amounts'], done['proposal']['source']), ('payment', ['200.00'], 'Bar Exemplo'))
        self.assertNotIn('guided', done['proposal'])
        # Cada botão vale como a resposta digitada: recebido fecha o cartão; os outros dois seguem para a pergunta da data.
        received, later, planned = (interpret(option['value'], make_state(), second['draft']) for option in second['options'])
        received = other_job(received)
        self.assertEqual(received['proposal']['kind'], 'payment')
        self.assertEqual((later['proposal'], later['draft']['intent']), (None, 'pending'))
        self.assertEqual((planned['proposal'], planned['draft']['intent']), (None, 'scheduled'))

    def test_income_type_question_comes_with_buttons(self):
        asked = run('recebi 400 da Casa de Shows Omega ontem')
        self.assertEqual(asked['options'], [{'label': label, 'value': label} for label in ('Salário', 'Projeto', 'Freelance')])
        for option, category in zip(asked['options'], ('salary', 'project', 'freelance')):
            with self.subTest(button=option['label']):
                self.assertEqual(skip_terms(interpret(option['value'], make_state(), asked['draft']))['proposal']['income_category'], category)


class CancelTest(unittest.TestCase):
    def test_card_identifies_the_entry_and_never_carries_editable_values(self):
        result = talk('cancela o ultimo lancamento', '1')
        self.assertEqual(result['proposal'], {'kind': 'cancel_entry', 'entry_id': 'e-bar-180', 'entry_revision': 0, 'source': 'Bar Exemplo',
                                              'amount_cents': 18000, 'entry_date': '2026-12-18'})
        self.assertIn('Bar Exemplo · R$ 180,00 · recebido em 18/12', result['reply'])
        self.assertIn('ao cancelar, ele sai das metas', result['reply'])
        planned = talk('cancelar ultimo lançamento do evento alfa', '1')
        self.assertIn('previsto para 28/12', planned['reply'])
        self.assertNotIn('sai das metas', planned['reply'])

    def test_latest_shows_the_three_last_created_entries_as_buttons_and_the_card_comes_after_the_choice(self):
        listed = run('cancelar o último lançamento')
        self.assertEqual((listed['intent'], listed['proposal'], listed['understood']), ('cancel_pick', None, True))
        self.assertEqual(listed['reply'], 'Os 3 últimos lançamentos:\n1) 18/12 · Bar Exemplo · R$ 180,00 · recebido\n2) 05/01 · Bar Exemplo · R$ 250,00 · a receber\n'
                                          '3) 28/12 · Evento Alfa · R$ 280,00 · agendado\nQual deles? Responda com o número.')
        self.assertEqual(listed['options'], [{'label': '1) 18/12 · Bar Exemplo · R$ 180,00', 'value': '1'}, {'label': '2) 05/01 · Bar Exemplo · R$ 250,00', 'value': '2'},
                                             {'label': '3) 28/12 · Evento Alfa · R$ 280,00', 'value': '3'}])
        self.assertEqual(listed['draft']['candidates'], ['e-bar-180', 'e-bar-250', 'e-alfa-280'])
        # Recebido, a receber e agendado: qualquer situação pode ser cancelada, sempre pelo cartão de confirmação.
        for option, entry, moment in zip(listed['options'], ('e-bar-180', 'e-bar-250', 'e-alfa-280'), ('recebido em 18/12', 'previsto para 05/01', 'previsto para 28/12')):
            with self.subTest(button=option['label']):
                picked = interpret(option['value'], make_state(), listed['draft'])
                self.assertEqual((picked['intent'], picked['proposal']['kind'], picked['proposal']['entry_id'], picked['draft']), ('cancel', 'cancel_entry', entry, None))
                self.assertIn(moment, picked['reply'])
                self.assertIn('Para cancelar, confirme no cartão.', picked['reply'])
                self.assertEqual(picked['options'], [])
        self.assertIsNone(interpret('4', make_state(), listed['draft'])['proposal'])

    def test_latest_of_a_company_lists_only_that_company_and_a_single_entry_goes_straight_to_the_card(self):
        listed = run('cancela o último lançamento do Evento Alfa')
        self.assertEqual(listed['draft']['candidates'], ['e-alfa-280', 'e-alfa-300', 'e-seed'])
        self.assertTrue(listed['reply'].startswith('Os 3 últimos lançamentos de Evento Alfa:'))
        self.assertEqual([o['value'] for o in listed['options']], ['1', '2', '3'])
        two = run('cancela o último lançamento do bar exemplo')
        self.assertTrue(two['reply'].startswith('Os 2 últimos lançamentos de Bar Exemplo:'))
        self.assertEqual(len(two['options']), 2)
        single = run('cancelar ultimo lançamento da Empresa Beta')
        self.assertEqual((single['intent'], single['proposal']['entry_id'], single['draft'], single['options']), ('cancel', 'e-beta-2500', None, []))

    def test_user_wording_from_the_issue(self):
        for text in ('gostaria de cancelar a última açao lançada, no trabalho Bar Exemplo', 'Gostaria de cancelar a última ação lançada no trabalho bar exemplo.'):
            with self.subTest(text=text):
                listed = run(text)
                self.assertEqual((listed['intent'], listed['proposal']), ('cancel_pick', None))
                self.assertEqual(listed['draft']['candidates'], ['e-bar-180', 'e-bar-250'])
                self.assertEqual(interpret('1', make_state(), listed['draft'])['proposal']['entry_id'], 'e-bar-180')

    def test_company_named_in_the_request_but_absent_from_the_records_cancels_nothing(self):
        for text in ('gostaria de cancelar a última açao lançada, no trabalho Padaria Zeta....', 'cancela o lançamento da Padaria Zeta',
                     'gostaria de cancelar a ultima acao lancada no trabalho Padaria Zeta'):
            with self.subTest(text=text):
                result = run(text)
                self.assertIsNone(result['proposal'])
                self.assertEqual(result['reply'], 'Não encontrei lançamentos de “Padaria Zeta”. Nada foi alterado.')

    def test_short_requests(self):
        self.assertEqual(run('cancela o de 180')['proposal']['entry_id'], 'e-bar-180')
        self.assertEqual(run('desfazer último lançamento')['draft']['candidates'], ['e-bar-180', 'e-bar-250', 'e-alfa-280'])
        self.assertEqual(run('quero cancelar')['intent'], 'cancel_confirm')
        self.assertIn('Cancelo um por vez', run('apaga tudo')['reply'])

    def test_latest_skips_imported_and_cancelled_rows(self):
        state = make_state()
        state['ledger'] = [row('e-imp', 'Evento Alfa', 70000, 'received', received_on='2026-12-01', key='seed:1'),
                           row('e-x', 'Buffet Gama', 5000, 'cancelled', received_on='2026-12-21')] + state['ledger']
        self.assertEqual(run('cancela o ultimo lancamento', state)['draft']['candidates'], ['e-bar-180', 'e-bar-250', 'e-alfa-280'])
        # Com a empresa citada, o importado dela também pode ser escolhido.
        self.assertEqual(run('cancela o ultimo lancamento do evento alfa', state)['draft']['candidates'], ['e-imp', 'e-alfa-280', 'e-alfa-300'])
        only = make_state()
        only['ledger'] = [r for r in only['ledger'] if r['id'] in ('e-gama-90', 'e-gama-cancel', 'e-seed')]
        self.assertEqual(run('cancela o ultimo lancamento', only)['proposal']['entry_id'], 'e-gama-90')  # só um lançamento ativo: direto ao cartão
        empty = make_state()
        empty['ledger'] = []
        self.assertEqual(run('cancela o ultimo lancamento', empty)['reply'], 'Não encontrei lançamentos para cancelar.')

    def test_unknown_company_or_no_match_changes_nothing(self):
        missing = run('cancela o ultimo lançamento da Padaria Zeta')
        self.assertEqual(missing['reply'], 'Não encontrei lançamentos de “Padaria Zeta”. Nada foi alterado.')
        nothing = run('remove o lançamento de 999 do bar exemplo')
        self.assertIsNone(nothing['proposal'])
        self.assertIn('Não encontrei', nothing['reply'])

    def test_amount_and_date_are_filters_not_new_values(self):
        by_amount = run('remove o lançamento de 180 do bar exemplo')
        self.assertEqual(by_amount['proposal']['kind'], 'cancel_entry')
        self.assertNotIn('amounts', by_amount['proposal'])
        self.assertEqual(run('apaga o lançamento do buffet gama de ontem')['proposal']['entry_id'], 'e-gama-90')
        self.assertEqual(run('exclui o recebimento de 05/12')['proposal']['entry_id'], 'e-beta-2500')

    def test_several_candidates_are_listed_and_picked_by_number(self):
        state = make_state()
        state['ledger'].insert(3, row('e-alfa-sexta', 'Evento Alfa', 26000, 'received', received_on='2026-12-18', work_on='2026-12-18'))
        listed = run('cancela o freela de sexta no evento alfa', state)
        self.assertEqual((listed['intent'], listed['proposal']), ('cancel_pick', None))
        self.assertEqual(listed['draft']['candidates'], ['e-alfa-280', 'e-alfa-sexta'])
        self.assertIn('Qual deles? Responda com o número.', listed['reply'])
        picked = interpret('2', state, listed['draft'])
        self.assertEqual((picked['proposal']['entry_id'], picked['draft']), ('e-alfa-sexta', None))
        other = interpret('quanto falta?', state, listed['draft'])
        self.assertEqual((other['intent'], other['draft']), ('q_month_gap', None))

    def test_lone_cancel_asks_before_showing_the_card(self):
        asked = run('cancela')
        self.assertIn('Quer cancelar o último lançamento?', asked['reply'])
        self.assertIsNone(asked['proposal'])
        self.assertEqual([o['value'] for o in asked['options']], ['sim', 'não'])
        listed = interpret('sim', make_state(), asked['draft'])
        self.assertEqual((listed['intent'], listed['proposal'], listed['draft']['candidates']), ('cancel_pick', None, ['e-bar-180', 'e-bar-250', 'e-alfa-280']))
        kept = interpret('não', make_state(), asked['draft'])
        self.assertEqual((kept['proposal'], kept['draft']), (None, None))

    def test_open_cancel_card_is_not_duplicated(self):
        state = make_state()
        state['pending_proposals'] = [{'id': 'p1', 'kind': 'cancel_entry', 'entry_id': 'e-bar-180', 'entry_revision': 0, 'status': 'pending'}]
        result = talk('cancela o ultimo lancamento', '1', state=state)
        self.assertIsNone(result['proposal'])
        self.assertIn('Já existe um cartão de cancelamento aberto', result['reply'])

    def test_help_about_cancelling_never_opens_a_card(self):
        for text in ('como cancelo um lançamento?', 'apaga todos os lançamentos', 'por exemplo: cancela o ultimo lancamento'):
            with self.subTest(text=text):
                self.assertIsNone(run(text)['proposal'])

    def test_cancel_keeps_an_open_launch_draft(self):
        draft = run('recebi do bar exemplo ontem')['draft']
        result = interpret('cancela o ultimo lancamento da empresa beta', make_state(), draft)
        self.assertEqual(result['proposal']['kind'], 'cancel_entry')
        self.assertEqual(result['draft']['asked'], 'amount')


class QueryTest(unittest.TestCase):
    def test_month_gap(self):
        reply = run('quanto falta pra bater a meta do mes?')['reply']
        for piece in ('Meta de dezembro (só freelances): R$ 3.000,00.', 'Recebido R$ 570,00 · programado R$ 280,00.',
                      'Faltam R$ 2.430,00 só com o recebido, ou R$ 2.150,00 contando o programado.', 'Restam 9 dias: R$ 270,00 por dia só com o recebido.'):
            self.assertIn(piece, reply)
        both = run('quanto falta?')['reply']
        self.assertIn('Meta de dezembro', both)
        self.assertIn('Meta geral: faltam R$ 25.010,00 só com o recebido (R$ 24.730,00 contando o programado), até 31/12/2026.', both)  # D12 (Rei 3)

    def test_month_without_target_or_already_covered(self):
        state = make_state()
        state.update(monthly_target_cents=None, monthly_gap_cents=None)
        self.assertIn('Dezembro sem meta mensal. Freelances: R$ 570,00 recebidos e R$ 280,00 programados.', run('qto falta esse mes', state)['reply'])
        covered = make_state()
        covered.update(monthly_target_cents=80000, monthly_gap_cents=0)
        self.assertIn('Só com o recebido ainda faltam R$ 230,00; contando o programado, a meta do mês está coberta.', run('qto falta esse mes', covered)['reply'])

    def test_goal_gap(self):
        reply = run('quanto falta pra meta geral')['reply']
        self.assertIn('Meta geral: R$ 30.000,00 até 31/12/2026. Recebido R$ 4.990,00, programado R$ 280,00.', reply)
        self.assertIn('Faltam R$ 25.010,00 só com o recebido, ou R$ 24.730,00 contando o programado.', reply)  # D12 (Rei 3)
        self.assertIn('Restam 9 dias.', reply)  # contando hoje, como o painel

    def test_received_by_period_and_company(self):
        table = [('quanto recebi em dezembro?', 'Você recebeu R$ 3.070,00 em dezembro (4 lançamentos).'),
                 ('quanto ja fiz esse mes?', 'Freelances (contam na meta do mês): R$ 570,00.'),
                 ('quanto recebi em novembro', 'Você recebeu R$ 1.420,00 em novembro (2 lançamentos).'),
                 ('quanto recebi em outubro', 'Você recebeu R$ 500,00 em outubro (1 lançamento).'),
                 ('quanto ganhei essa semana', 'Você recebeu R$ 90,00 nesta semana, de 21/12 a 23/12 (1 lançamento).'),
                 ('quanto recebi ontem', 'Você recebeu R$ 90,00 ontem, 22/12 (1 lançamento).'),
                 ('quanto recebi de 01/12 a 15/12?', 'Você recebeu R$ 2.800,00 de 01/12 a 15/12 (2 lançamentos).'),
                 ('quanto recebi do Bar Exemplo?', 'De Bar Exemplo: R$ 180,00 recebidos no total (1 lançamento), R$ 180,00 em dezembro.'),
                 ('quanto recebi do Bar Exemplo?', 'A receber: R$ 250,00.'),
                 ('qto recebi do evento alfa em dezembro', 'De Evento Alfa você recebeu R$ 300,00 em dezembro (1 lançamento).'),
                 ('resumo da semana', 'nesta semana, de 21/12 a 23/12')]
        for text, expected in table:
            with self.subTest(text=text):
                self.assertIn(expected, run(text)['reply'])

    def test_similar_questions_go_to_the_right_answer(self):
        table = [('quanto já recebi?', 'q_received'), ('quanto recebi', 'q_received'), ('o que falta receber?', 'q_receivable'), ('falta quanto?', 'q_month_gap'),
                 ('quanto tenho a receber?', 'q_receivable'), ('me deve quanto o bar exemplo?', 'q_receivable'), ('agenda', 'q_upcoming'),
                 ('últimos lançamentos', 'q_recent'), ('o que tenho a receber?', 'q_receivable'), ('quanto falta?', 'q_month_gap')]
        for text, intent in table:
            with self.subTest(text=text):
                result = run(text)
                self.assertEqual((result['intent'], result['proposal'], result['draft']), (intent, None, None))

    def test_equal_gaps_are_said_once(self):
        state = make_state()
        state.update(monthly_pending_cents=0, monthly_gap_cents=243000)
        reply = run('qto falta esse mes', state)['reply']
        self.assertIn('Faltam R$ 2.430,00.', reply)
        self.assertNotIn('com o programado', reply)

    def test_cancelled_rows_never_count_and_inexact_imports_are_flagged(self):
        self.assertNotIn('150,00', run('quanto recebi do buffet gama?')['reply'])
        self.assertIn('De Buffet Gama: R$ 90,00 recebidos no total', run('quanto recebi do buffet gama?')['reply'])
        exact = run('quanto recebi de 01/10 a 31/10?')['reply']
        self.assertIn('Você recebeu R$ 0,00 de 01/10 a 31/10 (0 lançamentos).', exact)
        self.assertIn('1 recebimento importado sem dia exato ficou de fora.', exact)

    def test_receivable(self):
        reply = run('o que tenho a receber?')['reply']
        self.assertEqual(reply, 'A receber: R$ 530,00 em 2 lançamentos.\n28/12 · Evento Alfa · R$ 280,00\n05/01 · Bar Exemplo · R$ 250,00')
        self.assertEqual(run('quanto o buffet gama ainda me deve?')['reply'], 'Nada a receber de Buffet Gama no momento.')
        self.assertEqual(run('ja recebi os 250 do bar exemplo?')['reply'], 'Ainda não: R$ 250,00 de Bar Exemplo estão a receber, previstos para 05/01.')
        self.assertEqual(run('ja recebi os 180 do bar exemplo?')['reply'], 'Sim: R$ 180,00 de Bar Exemplo recebidos em 18/12.')
        self.assertEqual(run('ja recebi os 999 do bar exemplo?')['reply'], 'Não achei R$ 999,00 de Bar Exemplo nos registros.')
        late = make_state()
        late['ledger'][1]['due_on'] = '2026-12-20'
        self.assertIn('20/12 · Bar Exemplo · R$ 250,00 (atrasado)', run('quem ta me devendo', late)['reply'])

    def test_recent_entries(self):
        reply = run('quais foram meus ultimos lancamentos')['reply']
        self.assertEqual(reply.split('\n'), ['Últimos lançamentos:', '18/12 · Bar Exemplo · R$ 180,00 · recebido', '05/01 · Bar Exemplo · R$ 250,00 · a receber',
                                             '28/12 · Evento Alfa · R$ 280,00 · agendado', '22/12 · Buffet Gama · R$ 90,00 · recebido',
                                             '10/12 · Evento Alfa · R$ 300,00 · recebido'])
        self.assertEqual(len(run('me mostra os 2 ultimos lançamentos')['reply'].split('\n')), 3)
        self.assertNotIn('150,00', run('me mostra os 8 ultimos lançamentos')['reply'])

    def test_upcoming_work(self):
        self.assertEqual(run('quais os proximos trabalhos?')['reply'], 'Próximos trabalhos:\nsex 25/12 · Evento Alfa · R$ 280,00')
        self.assertEqual(run('tenho trabalho amanha?')['reply'], 'Amanhã (24/12) não há trabalho na agenda.')
        self.assertEqual(run('tenho trabalho sexta?')['reply'], 'Sim: sex 25/12 · Evento Alfa · R$ 280,00')
        self.assertEqual(run('o que tenho na agenda semana que vem')['reply'], 'Nada na agenda de 28/12 a 03/01.')
        state = make_state()
        state['schedule'].append({'id': 'ag-2', 'revision': 0, 'date': '2026-12-29', 'place': 'Local a definir', 'state': 'possible', 'workplace_id': None})
        self.assertIn('ter 29/12 · Local a definir (possível)', run('o que tenho na agenda semana que vem', state)['reply'])

    def test_help_uses_a_company_from_the_state(self):
        reply = run('ajuda')['reply']
        for piece in ('“recebi 180 de Bar Exemplo ontem”', '“cancela o último lançamento”', '“quanto falta?”', 'Nada é gravado sem você confirmar no cartão.'):
            self.assertIn(piece, reply)
        empty = make_state()
        empty.update(workplaces=[], ledger=[], schedule=[])
        self.assertIn('“recebi 180 de uma empresa ontem”', run('ajuda', empty)['reply'])

    def test_simulations_answer_with_the_math_and_no_proposal(self):
        self.assertEqual(run('se eu receber 500 do bar exemplo bato a meta?')['reply'],
                         'Simulação (nada lançado): com mais R$ 500,00, faltariam R$ 1.930,00 no mês só com o recebido (R$ 1.650,00 contando '
                         'o programado); faltariam R$ 24.510,00 na meta geral só com o recebido (R$ 24.230,00 contando o programado).')  # D12
        self.assertIn('com mais R$ 600,00', run('e se eu fizer mais 3 freelas de 200?')['reply'])
        self.assertIn('com mais R$ 3.000,00, você cobre a meta do mês', run('e se eu receber 3 mil?')['reply'])
        self.assertEqual(run('quanto preciso ganhar por dia pra chegar em 5 mil?')['reply'],
                         'Simulação (nada lançado): para R$ 5.000,00 em dezembro, faltam R$ 4.430,00 só com o recebido. Restam 9 dias: R$ 492,23 por dia.')


class IncentiveTest(unittest.TestCase):
    def test_uses_real_progress_and_last_receipt(self):
        reply = run('como to indo?')['reply']
        # #88: a faixa, o "você tem" e o "faltam" usam só o recebido (R$ 570); os R$ 280 programados vêm à parte.
        self.assertEqual(reply, 'Todo mês começa do zero. Você tem R$ 570,00 recebidos de R$ 3.000,00; faltam R$ 2.430,00 em 9 dias '
                                '(R$ 270,00 por dia). R$ 280,00 a receber.\n'
                                'Último recebimento: R$ 90,00 de Buffet Gama em 22/12.')

    def test_same_data_same_message_and_variant_changes_only_with_the_data(self):
        self.assertEqual(run('me da uma força ai')['reply'], run('me da uma força ai')['reply'])
        other = make_state()
        other['ledger'].append(row('e-extra', 'Buffet Gama', 1000, 'received', received_on='2026-09-01'))
        self.assertIn('O começo pesa mais:', run('me da uma força ai', other)['reply'])
        next_day = make_state()
        next_day['date'] = '2026-12-24'
        self.assertIn('O começo pesa mais:', run('me da uma força ai', next_day)['reply'])

    def test_each_progress_band_has_its_own_message(self):
        openings = {0: 'Todo mês começa do zero.', 30: '30% da meta recebidos', 60: 'Passou da metade', 90: 'Está perto: 90% da meta', 120: 'Meta batida'}
        for pct, opening in openings.items():
            with self.subTest(pct=pct):
                state = make_state()
                state.update(monthly_received_cents=3000 * pct, monthly_pending_cents=0, monthly_gap_cents=max(0, 300000 - 3000 * pct))
                self.assertIn(opening, run('preciso de motivacao hj', state)['reply'])

    def test_without_monthly_target_talks_about_the_general_goal(self):
        state = make_state()
        state.update(monthly_target_cents=None, monthly_gap_cents=None)
        reply = run('to desanimado', state)['reply']
        self.assertIn('Toda meta começa do zero. Você tem R$ 4.990,00 recebidos de R$ 30.000,00; faltam R$ 25.010,00 em 9 dias '
                      '(R$ 2.778,89 por dia). R$ 280,00 a receber.', reply)


class ShiftAndTicketsTest(unittest.TestCase):
    def test_shift_needs_a_written_time(self):
        self.assertIn('Que horas você entrou?', run('começando o turno agora')['reply'])
        self.assertIn('Que horas você saiu?', run('encerrei o turno')['reply'])
        hourly = make_state()
        hourly['workplaces'][0].update(mode='hourly', amount_cents=3000)
        both = run('entrei as 19:00 no Bar Exemplo e sai 01:15', hourly)
        self.assertIn('Depois de confirmar, envie a saída.', both['reply'])

    def test_start_without_the_job_asks_which_one_instead_of_assuming_a_place(self):
        state = make_state()
        state['workplaces'] += [{'id': 'proj-hora', 'name': 'Cliente Exemplo', 'mode': 'hourly', 'amount_cents': 8000, 'commission_divisor': None, 'category': 'project'},
                                {'id': 'proj-fixo', 'name': 'Estudio Fixo', 'mode': 'fixed', 'amount_cents': 50000, 'commission_divisor': None, 'category': 'project'}]
        asked = run('entrei 18h10', state)
        self.assertEqual((asked['intent'], asked['proposal']), ('shift_start', None))
        self.assertEqual(asked['reply'], 'Em qual trabalho você entrou às 18:10? Toque no cliente ou escreva o nome.')
        # Só cliente por hora usa o contador (issue #45): o Bar Exemplo (valor fixo) e o projeto de valor fixo não aparecem.
        self.assertEqual(asked['options'], [{'label': 'Cliente Exemplo', 'value': 'entrei 18:10 em Cliente Exemplo'}, {'label': 'Outro local', 'value': 'outro local'}])
        self.assertEqual((asked['draft']['intent'], asked['draft']['time']), ('shift_pick', '18:10'))
        for answer, place in (('Cliente Exemplo', 'proj-hora'), (asked['options'][0]['value'], 'proj-hora')):
            with self.subTest(answer=answer):
                picked = run(answer, state, asked['draft'])
                self.assertEqual((picked['intent'], picked['proposal'], picked['draft']),
                                 ('shift_start', {'kind': 'start', 'date': TODAY, 'start_time': '18:10', 'workplace_id': place}, None))
        # O nome de um cliente de valor fixo, digitado na resposta ou na frase, não abre turno (achado da revisão do PR #47).
        for typed in (run('bar exemplo', state, asked['draft']), run('entrei 18h10 no bar exemplo', state)):
            self.assertEqual((typed['proposal'], typed['reply']), (None, 'Bar Exemplo é de valor fixo: sem turno, o trabalho aguarda o '
                                                                         'recebimento. Para lançar, toque em “Fazer um registro”.'))
        fixed = run('Estudio Fixo', state, asked['draft'])
        self.assertEqual((fixed['proposal'], fixed['reply'].split(':')[0]), (None, 'Estudio Fixo é projeto de valor fixo'))
        self.assertIsNone(run('entrei 9h no estudio fixo', state)['proposal'])
        other = run('quanto falta?', state, asked['draft'])  # outra pergunta segue o caminho de sempre
        self.assertEqual((other['intent'], other['proposal']), ('q_month_gap', None))
        nobody = run('entrei 18h10', {**make_state(), 'workplaces': []})
        self.assertEqual((nobody['proposal'], nobody['options'], nobody['draft']), (None, [], None))
        self.assertIn('cadastre o cliente', nobody['reply'])

    def test_tickets_need_an_open_shift_with_commission(self):
        table = [('comanda 152', ['152.00'], []), ('comandas 101, 102 e 110', ['101.00', '102.00', '110.00'], []),
                 ('fechei a comanda 87 de 240', ['240.00'], ['87']), ('1.250,50\n300', ['1250.50', '300.00'], []), ('200', ['200.00'], [])]
        for text, amounts, refs in table:
            with self.subTest(text=text):
                result = run(text, with_shift(make_state()))
                self.assertEqual(result['proposal'], {'kind': 'tickets', 'amounts': amounts, 'photo_ids': [], 'ticket_refs': refs})
                self.assertIsNone(run(text)['proposal'])
                fixed = run(text, with_shift(make_state(), divisor=None))
                self.assertIsNone(fixed['proposal'])
                self.assertIn('sem comissão por comanda', fixed['reply'])


START = 'fazer um registro'
INCOME_BUTTONS = ['Salário', 'Projeto', 'Freelance']
SITUATION_BUTTONS = ['Já recebi', 'Trabalho feito, vão me pagar', 'Trabalho futuro combinado']
# Uma conversa do passo a passo parada em cada etapa (o rascunho devolvido é o da etapa indicada).
# Issue #45: depois do cliente, o passo a passo sempre pergunta "Valor fixo ou por hora?". O Restaurante Delta tem histórico e não tem
# cadastro: a resposta (valor fixo, varia) cadastra o cliente junto com o lançamento.
DELTA = ('Restaurante Delta', 'Valor fixo por trabalho', 'Varia a cada trabalho')
DELTA_PLACE = {'new_workplace': {'mode': 'fixed', 'amount': '0.00'}}
GUIDED_PATHS = {
    'category': (START,),
    'source': (START, 'Freelance'),
    'source_name': (START, 'Freelance', 'Outra empresa'),
    'mode': (START, 'Freelance', 'Outra empresa', 'Cantina Fictícia'),
    'rate': (START, 'Freelance', 'Outra empresa', 'Cantina Fictícia', 'Por hora'),
    'situation': (START, 'Freelance', *DELTA),
    'amount': (START, 'Freelance', *DELTA, 'Trabalho feito, vão me pagar'),
    'work_date': (START, 'Freelance', *DELTA, 'Trabalho feito, vão me pagar', '250'),
    'work_date_typed': (START, 'Freelance', *DELTA, 'Trabalho feito, vão me pagar', '250', 'Outra data'),
    'date': (START, 'Freelance', *DELTA, 'Trabalho feito, vão me pagar', '250', 'Ontem'),
    'label': (START, 'Freelance', *DELTA, 'Trabalho feito, vão me pagar', '250', 'Ontem', 'Amanhã'),
}


def labels(result):
    return [option['label'] for option in result['options']]


class GuidedFlowTest(unittest.TestCase):
    """Lançamento guiado: uma pergunta por vez, com botões e também aceitando digitação. Nada é gravado aqui."""

    def test_it_starts_from_the_shortcut_and_from_plain_requests_without_data(self):
        for text in (START, 'Fazer um registro', 'Lançar', 'lançar', 'quero lançar', 'quero lançar um trabalho', 'quero fazer um registro hoje',
                     'novo lançamento', 'registrar', 'pode lançar', 'bora registrar um recebimento.'):
            with self.subTest(text=text):
                first = run(text)
                self.assertEqual((first['intent'], first['proposal'], first['understood']), ('guided', None, True))
                self.assertEqual(first['reply'], 'Qual o tipo de renda?')
                self.assertEqual(first['options'], [{'label': label, 'value': label} for label in INCOME_BUTTONS])
                self.assertEqual((first['draft']['intent'], first['draft']['step'], first['draft']['day']), ('guided', 'category', TODAY))
        # Com valor, empresa ou data na frase, vale o texto livre de sempre.
        for text in ('lançar 200', 'lança 180 do bar exemplo ontem', 'quero lançar um trabalho no bar exemplo', 'registrar ontem'):
            with self.subTest(text=text):
                self.assertNotEqual(run(text)['intent'], 'guided')
        self.assertEqual(run('como eu lanço um freela?')['intent'], 'help')
        # O tipo de renda dito no pedido já responde a primeira pergunta.
        typed = run('quero lançar um freela')
        self.assertEqual((typed['draft']['category'], typed['draft']['step']), ('freelance', 'source'))
        replaced = talk('recebi 180 ontem', START)
        self.assertEqual(replaced['reply'], 'Deixei de lado o lançamento anterior, incompleto. Qual o tipo de renda?')
        self.assertEqual(replaced['draft']['intent'], 'guided')

    def test_step_1_income_type_by_button_or_typing(self):
        for answer, category in (('Salário', 'salary'), ('Projeto', 'project'), ('Freelance', 'freelance'), ('freela', 'freelance'), ('é projeto', 'project'),
                                 ('SALARIO', 'salary'), ('um extra', 'freelance')):
            with self.subTest(answer=answer):
                result = talk(START, answer)
                self.assertEqual((result['draft']['category'], result['draft']['step']), (category, 'source'))
        lost = talk(START, 'banana')
        self.assertEqual(lost['reply'], 'Não entendi. Qual o tipo de renda? Para sair, escreva “cancelar”.')
        self.assertEqual((labels(lost), lost['draft']['step'], lost['draft']['misses']), (INCOME_BUTTONS, 'category', 1))

    def test_project_asks_how_the_client_pays_and_hours_for_a_client_by_the_hour(self):
        """Issue #34: projeto faz as mesmas perguntas do freelance novo; cliente por hora informa horas."""
        mode = talk(START, 'Projeto', 'Outra empresa', 'Cliente Novo')
        self.assertEqual((mode['reply'], labels(mode), mode['draft']['step']),
                         ('“Cliente Novo” é nova: cadastro o cliente ao confirmar o lançamento. Paga por hora ou valor fixo por entrega?',
                          ['Por hora', 'Valor fixo por entrega'], 'mode'))
        fixed = interpret('Valor fixo por entrega', make_state(), mode['draft'])
        self.assertEqual((fixed['reply'], labels(fixed)), ('Qual o valor fixo por entrega?', ['Varia a cada entrega']))
        delivery = talk(START, 'Projeto', 'Outra empresa', 'Cliente Novo', 'Valor fixo por entrega', '1.500', 'Trabalho feito, vão me pagar')
        self.assertEqual((delivery['reply'], labels(delivery)), ('Qual o valor a receber?', ['R$ 1.500,00']))
        path = (START, 'Projeto', 'Outra empresa', 'Cliente Novo', 'Por hora', '80', 'Trabalho feito, vão me pagar')
        asked = talk(*path)
        self.assertEqual((asked['reply'], asked['options']), ('Quantas horas, a R$ 80,00 por hora? Como 3:30 ou 3,5, ou o valor com R$.', []))
        for answer, amount, minutes in (('3:30', '280.00', 210), ('3h30', '280.00', 210), ('3,5', '280.00', 210), ('3 horas', '240.00', 180),
                                        ('R$ 200', '200.00', None), ('200 reais', '200.00', None), ('250', '250.00', None)):
            with self.subTest(answer=answer):
                told = interpret(answer, make_state(), asked['draft'])
                self.assertEqual((told['draft']['amount'], told['draft']['minutes'], told['draft']['step']), (amount, minutes, 'date'))
                if minutes:
                    self.assertTrue(told['reply'].startswith(f'Anotei {minutes // 60}h{minutes % 60:02} × R$ 80,00 = R$ {amount[:-3]},00. '), told['reply'])
        done = talk(*path, '3:30', 'Amanhã', 'Sem descrição')
        self.assertEqual({k: done['proposal'].get(k) for k in ('kind', 'source', 'amounts', 'income_category', 'hours', 'new_workplace', 'guided')},
                         {'kind': 'pending', 'source': 'Cliente Novo', 'amounts': ['280.00'], 'income_category': 'project', 'hours': '3:30',
                          'new_workplace': {'mode': 'hourly', 'amount': '80.00'}, 'guided': True})
        self.assertEqual(done['reply'], 'Resumo: Projeto a receber · Cliente Novo · R$ 280,00 (3h30) · pagamento previsto para 24/12 · cliente novo: R$ 80,00 por hora.')
        typed_value = talk(*path, 'R$ 200', 'Amanhã', 'Sem descrição')['proposal']
        self.assertEqual((typed_value['amounts'], 'hours' in typed_value), (['200.00'], False))

    def test_registered_project_client_goes_straight_to_the_situation(self):
        state = make_state()
        state['workplaces'] += [{'id': 'p-hora', 'name': 'Cliente Exemplo', 'mode': 'hourly', 'amount_cents': 8000, 'commission_divisor': None, 'category': 'project'},
                                {'id': 'p-fixo', 'name': 'Estudio Fixo', 'mode': 'fixed', 'amount_cents': 150000, 'commission_divisor': None, 'category': 'project'}]
        asked = talk(START, 'Projeto', state=state)
        self.assertEqual(labels(asked), ['Agencia Sigma', 'Cliente Exemplo', 'Estudio Fixo', 'Outro cliente'])  # Rei 3 (pedido 1)
        self.assertNotIn('Cliente Exemplo', labels(talk(START, 'Freelance', state=state)), 'cliente de projeto não aparece em freelance')
        hourly = talk(START, 'Projeto', 'Cliente Exemplo', 'Por hora', 'R$ 80,00', 'Trabalho feito, vão me pagar', state=state)
        self.assertEqual((hourly['draft']['registered'], hourly['reply']), (True, 'Quantas horas, a R$ 80,00 por hora? Como 3:30 ou 3,5, ou o valor com R$.'))
        done = talk(START, 'Projeto', 'Cliente Exemplo', 'Por hora', 'R$ 80,00', 'Trabalho feito, vão me pagar', '2', 'Amanhã', 'Sem descrição', state=state)
        self.assertEqual((done['proposal']['amounts'], done['proposal']['hours'], 'new_workplace' in done['proposal']), (['160.00'], '2:00', False))
        fixed = talk(START, 'Projeto', 'Estudio Fixo', 'Valor fixo por entrega', 'Trabalho feito, vão me pagar', state=state)
        self.assertEqual((fixed['reply'], labels(fixed)), ('Qual o valor a receber?', ['R$ 1.500,00']))
        # Um tipo por nome: o cadastro de freelance não vira cliente de projeto.
        other = talk(START, 'Projeto', 'Outra empresa', 'Bar Exemplo', state=state)
        self.assertEqual((other['draft']['source'], other['draft']['step']), (None, 'source'))
        self.assertTrue(other['reply'].startswith('“Bar Exemplo” está cadastrado como freelance. Escolha outro cliente ou outro nome.'))

    def test_step_2_company_buttons_come_from_the_registry_and_the_history_of_that_income_type(self):
        table = (('Freelance', ['Bar Exemplo', 'Evento Alfa', 'Buffet Gama', 'Restaurante Delta']), ('Salário', ['Empresa Beta']), ('Projeto', ['Agencia Sigma']))
        for answer, names in table:
            with self.subTest(answer=answer):
                asked = talk(START, answer)
                other = 'Outro cliente' if answer == 'Projeto' else 'Outra empresa'  # Rei 3 (pedido 1): "Outro cliente" em projeto
                self.assertEqual(asked['reply'], 'De qual cliente? Toque em um ou em “Outro cliente”.' if answer == 'Projeto' else
                                 'De qual empresa? Toque em uma ou em “Outra empresa”.')
                self.assertEqual(asked['options'], [{'label': name, 'value': name} for name in names + [other]])
                picked = interpret(names[0], make_state(), asked['draft'])
                if answer == 'Projeto':
                    # Projeto com histórico, mas sem cadastro: pergunta como o cliente paga (issue #34).
                    self.assertEqual((picked['draft']['source'], picked['draft']['known'], picked['draft']['step']), (names[0], True, 'mode'))
                    self.assertEqual((picked['reply'], labels(picked)), ('“Agencia Sigma” ainda sem forma de pagamento: cadastro junto com o lançamento. '
                                                                         'Paga por hora ou valor fixo por entrega?', ['Por hora', 'Valor fixo por entrega']))
                    continue
                if answer == 'Salário':  # salário não tem forma de pagamento
                    self.assertEqual((picked['draft']['source'], picked['draft']['known'], picked['draft']['step'], picked['reply']), (names[0], True, 'situation', 'Qual a situação desse valor?'))
                    continue
                # Issue #45: depois do cliente, sempre "Valor fixo ou por hora?", com a forma do cadastro primeiro.
                self.assertEqual((picked['draft']['source'], picked['draft']['known'], picked['draft']['step']), (names[0], True, 'mode'))
                self.assertEqual((picked['reply'], labels(picked)), ('Valor fixo ou por hora? Cadastro de Bar Exemplo: valor fixo. Trocar muda o cadastro daqui em diante.',
                                                                     ['Valor fixo por trabalho', 'Por hora']))
        # As empresas são as da própria conta: outro cadastro e outro histórico dão outros botões; cancelado não conta.
        other = make_state()
        other['workplaces'] = [{'id': 'w1', 'name': 'Quiosque Fictício', 'mode': 'hourly', 'amount_cents': 2000, 'commission_divisor': None}]
        other['ledger'] = [row('x1', 'Firma Kappa', 100000, 'received', 'salary', received_on='2026-12-01'),
                           row('x2', 'Oficina Lambda', 5000, 'cancelled', received_on='2026-12-02')]
        other['schedule'] = []
        self.assertEqual(labels(talk(START, 'Freelance', state=other)), ['Quiosque Fictício', 'Outra empresa'])
        self.assertEqual(labels(talk(START, 'Salário', state=other)), ['Firma Kappa', 'Outra empresa'])
        empty = talk(START, 'Projeto', state=other)
        self.assertEqual((empty['reply'], empty['options']), ('Ainda não há empresa de projeto no histórico. Qual o nome dela?', []))
        self.assertEqual(interpret('Estúdio Fictício', other, empty['draft'])['draft']['source'], 'Estúdio Fictício')
        many = make_state()
        many['workplaces'] = [{'id': f'w{i}', 'name': f'Local Fictício {i}', 'mode': 'fixed', 'amount_cents': 0, 'commission_divisor': None} for i in range(12)]
        crowded = talk(START, 'Freelance', state=many)
        self.assertEqual((len(crowded['options']), crowded['options'][-1]['label']), (8, 'Outra empresa'))  # pedido 1 (Rei 3): até 7 nomes

    def test_step_2_typed_names_known_companies_and_questions(self):
        for answer in ('evento alfa', 'alfa', 'Evento Alfa.'):
            with self.subTest(answer=answer):
                known = talk(START, 'Freelance', answer)
                self.assertEqual((known['draft']['source'], known['draft']['known'], known['draft']['step']), ('Evento Alfa', True, 'mode'))
        asked = talk(*GUIDED_PATHS['source_name'])
        self.assertEqual((asked['reply'], asked['options'], asked['draft']['step']), ('Qual o nome da empresa?', [], 'source'))
        for answer in ('hoje', 'Bar', '250', 'sim'):
            with self.subTest(answer=answer):
                refused = interpret(answer, make_state(), asked['draft'])
                self.assertIsNone(refused['draft']['source'])
                self.assertEqual(refused['reply'], 'Não entendi. Qual o nome da empresa? Para sair, escreva “cancelar”.')
        numbered = interpret('Studio 54', make_state(), asked['draft'])
        self.assertEqual((numbered['draft']['source'], numbered['draft']['known']), ('Studio 54', False))

    def test_step_2_new_company_is_announced_and_freelance_asks_how_it_pays(self):
        new = talk(*GUIDED_PATHS['mode'])
        self.assertEqual(new['reply'], '“Cantina Fictícia” é nova: cadastro o local ao confirmar o lançamento. '
                                       'Paga por hora ou valor fixo por trabalho?')
        self.assertEqual((labels(new), new['draft']['step'], new['draft']['known'], new['proposal']), (['Por hora', 'Valor fixo por trabalho'], 'mode', False, None))
        hourly = interpret('Por hora', make_state(), new['draft'])
        self.assertEqual((hourly['reply'], hourly['options'], hourly['draft']['mode']), ('Qual o valor por hora?', [], 'hourly'))
        for answer, rate in (('25', '25.00'), ('R$ 22,50', '22.50'), ('22/h', '22.00'), ('30 por hora', '30.00')):
            with self.subTest(answer=answer):
                rated = interpret(answer, make_state(), hourly['draft'])
                self.assertEqual((rated['draft']['rate'], rated['draft']['step'], labels(rated)), (rate, 'situation', SITUATION_BUTTONS))
        self.assertEqual(interpret('varia', make_state(), hourly['draft'])['draft']['rate'], None)  # por hora precisa de um valor
        fixed = interpret('Valor fixo por trabalho', make_state(), new['draft'])
        self.assertEqual((fixed['reply'], labels(fixed), fixed['draft']['mode']), ('Qual o valor fixo por trabalho?', ['Varia a cada trabalho'], 'fixed'))
        self.assertEqual(interpret('Varia a cada trabalho', make_state(), fixed['draft'])['draft']['rate'], '0.00')
        self.assertEqual(interpret('200', make_state(), fixed['draft'])['draft']['rate'], '200.00')
        self.assertEqual(interpret('talvez', make_state(), new['draft'])['draft']['mode'], None)
        # Salário e projeto: a empresa nova é avisada, mas não há cadastro de local nem pergunta de pagamento por hora.
        salary = talk(START, 'Salário', 'Outra empresa', 'Firma Fictícia')
        self.assertEqual(salary['reply'], '“Firma Fictícia” é nova: fica registrada ao confirmar o lançamento. Qual a situação desse valor?')
        self.assertEqual((salary['draft']['step'], salary['draft']['mode']), ('situation', None))
        done = talk(START, 'Salário', 'Outra empresa', 'Firma Fictícia', 'Já recebi', '2.500', 'Hoje', 'Sem descrição')
        self.assertNotIn('new_workplace', done['proposal'])
        # Empresa já conhecida, mesmo digitada em "Outra empresa", não é tratada como nova.
        known = talk(START, 'Freelance', 'Outra empresa', 'bar exemplo')
        self.assertEqual((known['draft']['known'], known['draft']['registered'], known['draft']['step']), (True, True, 'mode'))

    def test_step_3_situation_decides_which_dates_are_asked(self):
        expected = {
            ('Freelance', 'Restaurante Delta', 0): ('received', 'Qual o valor recebido?', [('date', 'Em que dia o dinheiro entrou?', ['Hoje', 'Ontem', 'Outra data'])]),
            ('Freelance', 'Restaurante Delta', 1): ('pending', 'Qual o valor a receber?', [('work_date', 'Em que dia foi o trabalho?', ['Hoje', 'Ontem', 'Outra data']),
                                                                                        ('date', 'Qual a previsão de pagamento?', ['Hoje', 'Amanhã', 'Outra data'])]),
            ('Freelance', 'Restaurante Delta', 2): ('scheduled', 'Qual o valor combinado?', [('work_date', 'Qual o dia do trabalho?', ['Amanhã', 'Outra data']),
                                                                                          ('date', 'Qual a previsão de pagamento?', ['No dia do trabalho', 'Outra data'])]),
            ('Salário', 'Empresa Beta', 1): ('pending', 'Qual o valor a receber?', [('date', 'Qual a previsão de pagamento?', ['Hoje', 'Amanhã', 'Outra data'])]),
            ('Projeto', 'Agencia Sigma', 2): ('scheduled', 'Qual o valor combinado?', [('date', 'Qual a previsão de pagamento?', ['Hoje', 'Amanhã', 'Outra data'])]),
        }
        for (income, company, button), (situation, amount_question, dates) in expected.items():
            with self.subTest(income=income, button=SITUATION_BUTTONS[button]):
                # Projeto e freelance sem cadastro dizem como pagam (issue #34 e #45); salário não tem forma de pagamento.
                terms = {'Projeto': ('Valor fixo por entrega', 'Varia a cada entrega'), 'Freelance': ('Valor fixo por trabalho', 'Varia a cada trabalho')}.get(income, ())
                result = talk(START, income, company, *terms, SITUATION_BUTTONS[button])
                self.assertEqual((result['draft']['situation'], result['reply'], result['draft']['step']), (situation, amount_question, 'amount'))
                state, draft = make_state(), interpret('300', make_state(), result['draft'])
                for step, question, buttons in dates:
                    self.assertEqual((draft['draft']['step'], draft['reply'], labels(draft)), (step, question, buttons))
                    draft = interpret(buttons[0], state, draft['draft'])
                self.assertEqual(draft['draft']['step'], 'label')
        for answer, situation in (('já recebi', 'received'), ('ja me pagaram', 'received'), ('ainda não recebi', 'pending'), ('vão me pagar', 'pending'),
                                  ('trabalho feito', 'pending'), ('é futuro', 'scheduled'), ('agendado', 'scheduled'), ('vou trabalhar', 'scheduled')):
            with self.subTest(answer=answer):
                self.assertEqual(talk(*GUIDED_PATHS['situation'], answer)['draft']['situation'], situation)
        self.assertEqual(talk(*GUIDED_PATHS['situation'], 'depende')['draft']['situation'], None)

    def test_step_4_amount_in_reais_is_not_confused_with_dates_or_hours(self):
        for answer, amount in (('180', '180.00'), ('R$ 180', '180.00'), ('180 reais', '180.00'), ('1.250,50', '1250.50'), ('1250.50', '1250.50'), ('2 mil', '2000.00'),
                               ('foram 320', '320.00')):
            with self.subTest(answer=answer):
                result = talk(*GUIDED_PATHS['amount'], answer)
                self.assertEqual((result['draft']['amount'], result['draft']['step']), (amount, 'work_date'))
        for answer in ('dia 20', '20/12', '18h10', 'não sei', '0', 'comanda 152'):
            with self.subTest(answer=answer):
                result = talk(*GUIDED_PATHS['amount'], answer)
                self.assertEqual((result['draft']['amount'], result['draft']['step']), (None, 'amount'))
                self.assertIn('Qual o valor a receber?', result['reply'])
        two = talk(*GUIDED_PATHS['amount'], '100 e 20 de gorjeta')
        self.assertEqual((two['reply'], two['draft']['amount']), ('Vi mais de um valor (R$ 100,00 e R$ 20,00). Qual o valor a receber?', None))
        # Local de valor fixo: o valor combinado vira um botão (do cadastro ou da resposta desta conversa).
        fixed = make_state()
        fixed['workplaces'][0]['amount_cents'] = 15000
        usual = talk(START, 'Freelance', 'Bar Exemplo', 'Valor fixo por trabalho', 'Já recebi', state=fixed)
        self.assertEqual(usual['options'], [{'label': 'R$ 150,00', 'value': 'R$ 150,00'}])
        self.assertEqual(interpret(usual['options'][0]['value'], fixed, usual['draft'])['draft']['amount'], '150.00')
        self.assertEqual(talk(START, 'Freelance', 'Bar Exemplo', 'Valor fixo por trabalho', 'Já recebi')['options'], [])
        told = talk(START, 'Freelance', 'Outra empresa', 'Cantina Fictícia', 'Valor fixo por trabalho', '220', 'Já recebi')
        self.assertEqual(labels(told), ['R$ 220,00'])

    def test_step_5_date_shortcuts_other_date_and_limits(self):
        asked = talk(START, 'Freelance', *DELTA, 'Já recebi', '180')
        for answer, day in (('Hoje', TODAY), ('Ontem', '2026-12-22'), ('18/12', '2026-12-18'), ('dia 20', '2026-12-20'), ('segunda', '2026-12-21'), ('20', '2026-12-20')):
            with self.subTest(answer=answer):
                result = interpret(answer, make_state(), asked['draft'])
                self.assertEqual((result['draft']['date'], result['draft']['step']), (day, 'label'))
        other = interpret('Outra data', make_state(), asked['draft'])
        self.assertEqual((other['reply'], other['options'], other['draft']['step'], other['draft']['date']), ('Qual a data? Escreva como 28/12.', [], 'date', None))
        self.assertEqual(interpret('15/12', make_state(), other['draft'])['draft']['date'], '2026-12-15')
        # Recebimento não pode ter data futura: a pergunta volta, com os atalhos.
        for answer, shown in (('amanhã', '24/12'), ('30/12', '30/12'), ('05/01/2027', '05/01/2027')):
            with self.subTest(answer=answer):
                future = interpret(answer, make_state(), asked['draft'])
                self.assertEqual(future['reply'], f'Recebimento não pode ter data futura ({shown}). Em que dia o dinheiro entrou?')
                self.assertEqual((future['draft']['date'], future['draft']['step'], labels(future)), (None, 'date', ['Hoje', 'Ontem', 'Outra data']))
        self.assertEqual(interpret('semana passada', make_state(), asked['draft'])['reply'], 'Preciso do dia exato, como 28/12. Em que dia o dinheiro entrou?')
        self.assertEqual(interpret('31/02', make_state(), asked['draft'])['reply'], 'Não reconheci a data 31/02. Escreva como 20/12. Em que dia o dinheiro entrou?')
        self.assertEqual(interpret('talvez', make_state(), asked['draft'])['draft']['misses'], 1)
        # Trabalho feito e ainda não pago: duas perguntas, o dia do trabalho (nunca futuro) e a previsão de pagamento.
        work = talk(*GUIDED_PATHS['work_date'])
        self.assertEqual(interpret('amanhã', make_state(), work['draft'])['reply'], 'Trabalho já feito não pode ter data futura (24/12). Em que dia foi o trabalho?')
        typed = talk(*GUIDED_PATHS['work_date_typed'])
        self.assertEqual((typed['reply'], typed['options']), ('Qual o dia do trabalho? Escreva como 28/12.', []))
        forecast = interpret('20/12', make_state(), typed['draft'])
        self.assertEqual((forecast['draft']['work_date'], forecast['draft']['step'], forecast['reply']), ('2026-12-20', 'date', 'Qual a previsão de pagamento?'))
        for answer, day in (('Hoje', TODAY), ('Amanhã', '2026-12-24'), ('dia 5', '2027-01-05'), ('05/01', '2027-01-05'), ('não sei', TODAY), ('10/12', '2026-12-10')):
            with self.subTest(answer=answer):
                self.assertEqual(interpret(answer, make_state(), forecast['draft'])['draft']['date'], day)
        # Trabalho futuro: o dia do trabalho é de hoje em diante e a previsão pode ser o próprio dia do trabalho.
        future = talk(START, 'Freelance', *DELTA, 'Trabalho futuro combinado', '300')
        self.assertEqual(interpret('ontem', make_state(), future['draft'])['reply'], 'Trabalho futuro precisa ser de hoje em diante (22/12). Qual o dia do trabalho?')
        booked = interpret('sábado', make_state(), future['draft'])
        self.assertEqual((booked['draft']['work_date'], labels(booked)), ('2026-12-26', ['No dia do trabalho', 'Outra data']))
        self.assertEqual(interpret('No dia do trabalho', make_state(), booked['draft'])['draft']['date'], '2026-12-26')
        self.assertEqual(interpret('30/12', make_state(), booked['draft'])['draft']['date'], '2026-12-30')
        late = interpret('10/12/2026', make_state(), booked['draft'])
        self.assertEqual(late['reply'], 'A previsão de pagamento precisa ser de hoje em diante (10/12). Qual a previsão de pagamento?')

    def test_step_6_description_is_always_asked_and_can_be_skipped(self):
        asked = talk(*GUIDED_PATHS['label'])
        self.assertEqual((asked['reply'], labels(asked), asked['proposal']), ('Quer uma descrição? Escreva ou toque em “Sem descrição”.', ['Sem descrição'], None))
        for answer in ('Sem descrição', 'sem', 'não', 'não precisa', 'pular', 'nada'):
            with self.subTest(answer=answer):
                done = interpret(answer, make_state(), asked['draft'])
                self.assertEqual((done['intent'], done['proposal']['label'], done['draft']), ('guided_done', 'Freelance a receber', None))
                self.assertNotIn('“', done['reply'])
        written = interpret('  Evento de   sábado, turno da noite ', make_state(), asked['draft'])
        self.assertEqual(written['proposal']['label'], 'Evento de sábado, turno da noite')
        self.assertTrue(written['reply'].endswith(' · “Evento de sábado, turno da noite”.'))
        self.assertLessEqual(len(interpret('x' * 500, make_state(), asked['draft'])['proposal']['label']), 200)
        auto = {('Salário', 'Empresa Beta', 0): 'Salário recebido', ('Projeto', 'Agencia Sigma', 1): 'Projeto a receber', ('Salário', 'Empresa Beta', 2): 'Salário programado',
                ('Freelance', 'Restaurante Delta', 0): 'Freelance recebido'}
        for (income, company, button), label in auto.items():
            with self.subTest(label=label):
                terms = {'Projeto': ('Valor fixo por entrega', 'Varia a cada entrega'), 'Freelance': ('Valor fixo por trabalho', 'Varia a cada trabalho')}.get(income, ())
                done = talk(START, income, company, *terms, SITUATION_BUTTONS[button], '300', 'Hoje', 'Sem descrição')
                self.assertEqual(done['proposal']['label'], label)

    def test_the_end_is_one_summary_line_and_a_guided_proposal_for_the_card(self):
        table = [
            ((START, 'Freelance', *DELTA, 'Já recebi', '180', 'Ontem', 'Sem descrição'),
             {'kind': 'payment', 'source': 'Restaurante Delta', 'amounts': ['180.00'], 'income_category': 'freelance', 'date': '2026-12-22', 'label': 'Freelance recebido',
              'guided': True, **DELTA_PLACE}, 'Resumo: Freelance recebido · Restaurante Delta · R$ 180,00 · em 22/12 · local novo: valor a combinar.'),
            ((START, 'Freelance', *DELTA, 'Trabalho feito, vão me pagar', '250', 'Outra data', '20/12', 'Outra data', '05/01', 'Sem descrição'),
             {'kind': 'pending', 'source': 'Restaurante Delta', 'amounts': ['250.00'], 'income_category': 'freelance', 'date': '2027-01-05', 'work_date': '2026-12-20',
              'label': 'Freelance a receber', 'guided': True, **DELTA_PLACE},
             'Resumo: Freelance a receber · Restaurante Delta · R$ 250,00 · trabalho em 20/12 · pagamento previsto para 05/01/2027 · local novo: valor a combinar.'),
            ((START, 'Freelance', *DELTA, 'Trabalho futuro combinado', '300', 'Amanhã', 'No dia do trabalho', 'reveillon'),
             {'kind': 'scheduled', 'source': 'Restaurante Delta', 'amounts': ['300.00'], 'income_category': 'freelance', 'date': '2026-12-24', 'work_date': '2026-12-24',
              'label': 'reveillon', 'guided': True, **DELTA_PLACE},
             'Resumo: Freelance agendado · Restaurante Delta · R$ 300,00 · trabalho em 24/12 · pagamento previsto para 24/12 · local novo: valor a combinar · “reveillon”.'),
            ((START, 'Salário', 'Empresa Beta', 'Trabalho futuro combinado', '2.800,00', 'Outra data', '05/01', 'Sem descrição'),
             {'kind': 'scheduled', 'source': 'Empresa Beta', 'amounts': ['2800.00'], 'income_category': 'salary', 'date': '2027-01-05', 'label': 'Salário programado',
              'guided': True}, 'Resumo: Salário programado · Empresa Beta · R$ 2.800,00 · pagamento previsto para 05/01/2027.'),
            ((START, 'Freelance', 'Outra empresa', 'Cantina Fictícia', 'Por hora', '25', 'Trabalho feito, vão me pagar', '250', 'Ontem', 'Amanhã', 'Sem descrição'),
             {'kind': 'pending', 'source': 'Cantina Fictícia', 'amounts': ['250.00'], 'income_category': 'freelance', 'date': '2026-12-24', 'work_date': '2026-12-22',
              'label': 'Freelance a receber', 'guided': True, 'new_workplace': {'mode': 'hourly', 'amount': '25.00'}},
             'Resumo: Freelance a receber · Cantina Fictícia · R$ 250,00 · trabalho em 22/12 · pagamento previsto para 24/12 · local novo: R$ 25,00 por hora.'),
        ]
        for path, proposal, summary in table:
            with self.subTest(summary=summary):
                done = talk(*path)
                self.assertEqual((done['intent'], done['draft'], done['options'], done['close']), ('guided_done', None, [], False))
                self.assertEqual(done['proposal'], proposal)
                self.assertEqual(done['reply'], summary)
                self.assertNotIn('\n', done['reply'])
                self.assertEqual(chat_rules.proposal_summary(done['proposal'], TODAY), summary)
        # Antes da última resposta nenhuma etapa devolve proposta.
        for name, path in GUIDED_PATHS.items():
            with self.subTest(step=name):
                self.assertIsNone(talk(*path)['proposal'])

    def test_received_value_that_was_already_expected_settles_that_entry_and_duplicates_are_refused(self):
        settled = talk(START, 'Freelance', 'Bar Exemplo', 'Valor fixo por trabalho', 'Já recebi', '250', 'Hoje', 'Sem descrição')
        self.assertEqual(settled['proposal'], {'kind': 'receive', 'entry_id': 'e-bar-250', 'date': TODAY, 'guided': True})
        self.assertEqual(settled['reply'], 'Resumo: recebimento de R$ 250,00 de Bar Exemplo em 23/12, quitando o que já estava a receber.')
        # Já há trabalho do mesmo cliente e dia: o chat não decide sozinho (issue #58). O cartão segue com o aviso, e a confirmação
        # pergunta "É o mesmo trabalho?"; "Não" registra outro.
        twin = talk(START, 'Freelance', 'Evento Alfa', 'Valor fixo por trabalho', 'Varia a cada trabalho', 'Trabalho futuro combinado', '280', '25/12', 'No dia do trabalho', 'Sem descrição')
        self.assertEqual((twin['proposal']['kind'], twin['proposal']['work_date'], twin['draft']), ('scheduled', '2026-12-25', None))
        self.assertIn('Já existe R$ 280,00 de Evento Alfa (programado) no trabalho de 25/12. Na confirmação, o painel pergunta se é o mesmo trabalho; “Não” registra outro.', twin['reply'])
        repeated = talk(START, 'Freelance', 'Bar Exemplo', 'Valor fixo por trabalho', 'Já recebi', '180', '18/12', 'Sem descrição')
        self.assertEqual(repeated['reply'], 'Resumo: Freelance recebido · Bar Exemplo · R$ 180,00 · em 18/12.\n'
                                            'Atenção: há R$ 250,00 a receber de Bar Exemplo com trabalho em 13/12. Se for desse trabalho, '
                                            'descarte este cartão e escreva “recebi R$ 180,00 de Bar Exemplo pelo freela do dia 13/12”.\n'
                                            'Atenção: já há um recebimento igual em 18/12. Confirme só se for outro pagamento.')
        state = make_state()
        state['pending_proposals'] = [{'id': 'p1', 'kind': 'payment', 'source': 'Restaurante Delta', 'amounts': ['180.00'], 'date': '2026-12-22', 'status': 'pending'}]
        again = talk(START, 'Freelance', *DELTA, 'Já recebi', '180', 'Ontem', 'Sem descrição', state=state)
        self.assertEqual(again['proposal'], None)
        self.assertIn('Já existe um cartão aberto', again['reply'])

    def test_cancel_words_end_the_flow_at_any_step_without_a_proposal(self):
        for name, path in GUIDED_PATHS.items():
            for word in ('cancelar', 'Cancelar', 'deixa pra lá', 'esquece', 'desisto'):
                with self.subTest(step=name, word=word):
                    result = talk(*path, word)
                    self.assertEqual((result['intent'], result['draft'], result['proposal'], result['options']), ('draft_cleared', None, None, []))
                    self.assertEqual(result['reply'], 'Tudo bem. Nada foi lançado.')

    def test_questions_in_the_middle_are_answered_and_the_step_is_kept(self):
        for name in ('category', 'source', 'source_name', 'mode', 'rate', 'situation', 'amount', 'work_date', 'date'):
            before = talk(*GUIDED_PATHS[name])
            for text, intent in (('quanto falta?', 'q_month_gap'), ('ajuda', 'help'), ('o que tenho a receber?', 'q_receivable'), ('como to indo?', 'incentive')):
                with self.subTest(step=name, text=text):
                    result = interpret(text, make_state(), before['draft'])
                    self.assertEqual((result['intent'], result['proposal'], result['options']), (intent, None, before['options']))
                    self.assertEqual({k: v for k, v in result['draft'].items() if k != 'turns'}, {k: v for k, v in before['draft'].items() if k != 'turns'})
                    self.assertIn('\nSeu registro continua. ', result['reply'])
                    self.assertLessEqual(len(result['reply']), 400)
        asked = talk(*GUIDED_PATHS['source_name'])
        self.assertTrue(interpret('quanto falta?', make_state(), asked['draft'])['reply'].endswith('\nSeu registro continua. Qual o nome da empresa?'))
        # Na descrição, o texto é a descrição; só uma pergunta ou um pedido de ajuda é respondido à parte.
        label = talk(*GUIDED_PATHS['label'])
        self.assertEqual(interpret('freela que rendeu', make_state(), label['draft'])['proposal']['label'], 'freela que rendeu')
        self.assertEqual(interpret('quanto falta?', make_state(), label['draft'])['draft']['step'], 'label')
        # Um cancelamento pedido no meio mostra o cartão e mantém o registro em andamento.
        card = interpret('cancela o lançamento de 180 do bar exemplo', make_state(), talk(*GUIDED_PATHS['situation'])['draft'])
        self.assertEqual((card['proposal']['kind'], card['proposal']['entry_id'], card['draft']['step']), ('cancel_entry', 'e-bar-180', 'situation'))

    def test_three_useless_answers_end_the_flow_and_a_good_answer_resets_the_count(self):
        result = talk(START, 'banana', 'sei lá')
        self.assertEqual(result['draft']['misses'], 2)
        self.assertEqual(interpret('Freelance', make_state(), result['draft'])['draft']['misses'], 0)
        ended = interpret('hmm', make_state(), result['draft'])
        self.assertEqual((ended['intent'], ended['draft'], ended['proposal'], labels(ended)), ('draft_cleared', None, None, ['Fazer um registro']))
        self.assertIn('Nada foi gravado.', ended['reply'])

    def test_flow_state_lives_in_the_conversation_draft_and_expires(self):
        draft = talk(*GUIDED_PATHS['date'])['draft']
        self.assertEqual({k: draft[k] for k in ('v', 'intent', 'step', 'day', 'category', 'source', 'known', 'situation', 'amount', 'work_date', 'date')},
                         {'v': 1, 'intent': 'guided', 'step': 'date', 'day': TODAY, 'category': 'freelance', 'source': 'Restaurante Delta', 'known': True,
                          'situation': 'pending', 'amount': '250.00', 'work_date': '2026-12-22', 'date': None})
        self.assertLess(len(repr(draft)), 600)
        self.assertEqual(interpret('Amanhã', make_state(), {**draft, 'turns': 30})['draft']['step'], 'label')  # o passo a passo tem mais etapas que o texto livre
        for stale in ({**draft, 'day': '2026-12-22'}, {**draft, 'v': 99}, {**draft, 'turns': 41}, {**draft, 'step': 'outra'}, {**draft, 'misses': 'x'}):
            with self.subTest(draft={k: stale[k] for k in ('day', 'v', 'turns', 'step', 'misses')}):
                result = interpret('Amanhã', make_state(), stale)
                self.assertEqual((result['proposal'], result['draft'], result['intent']), (None, None, 'unknown'))
        tomorrow = make_state()
        tomorrow['date'] = '2026-12-24'
        self.assertIsNone(interpret('Amanhã', tomorrow, draft)['draft'])
        secret = talk(START, 'Freelance', 'Outra empresa', 'Cantina Fictícia', 'Por hora', '25', 'feito', '250', 'ontem', 'amanhã')['draft']
        self.assertNotIn('label', secret)

    def test_summary_follows_an_edited_proposal(self):
        base = {'kind': 'pending', 'source': 'Bar Exemplo', 'amounts': ['250,50'], 'income_category': 'freelance', 'date': '2027-01-05', 'work_date': '2026-12-20',
                'label': 'Freelance a receber', 'guided': True}
        self.assertEqual(chat_rules.proposal_summary(base, TODAY), 'Resumo: Freelance a receber · Bar Exemplo · R$ 250,50 · trabalho em 20/12 · pagamento previsto para 05/01/2027.')
        edited = {**base, 'amounts': ['R$ 1.300,00'], 'income_category': 'project', 'label': 'parcela final', 'work_date': None, 'date': '2026-12-30'}
        self.assertEqual(chat_rules.proposal_summary(edited, TODAY), 'Resumo: Projeto a receber · Bar Exemplo · R$ 1.300,00 · pagamento previsto para 30/12 · “parcela final”.')
        place = {**base, 'new_workplace': {'mode': 'fixed', 'amount': '0.00'}}
        self.assertTrue(chat_rules.proposal_summary(place, TODAY).endswith(' · local novo: valor a combinar.'))
        self.assertTrue(chat_rules.proposal_summary({**place, 'new_workplace': {'mode': 'fixed', 'amount': '200.00'}}, TODAY).endswith(' · local novo: valor fixo de R$ 200,00.'))
        receive = {'kind': 'receive', 'entry_id': 'e1', 'date': '2026-12-22', 'amounts': ['180.00'], 'guided': True}
        self.assertEqual(chat_rules.proposal_summary(receive, TODAY, {'source': 'Bar Exemplo', 'amount_cents': 20000}),
                         'Resumo: recebimento de R$ 180,00 de Bar Exemplo em 22/12, quitando o que já estava a receber.')
        self.assertLessEqual(len(chat_rules.proposal_summary({**base, 'label': 'x' * 600, 'source': 'y' * 100}, TODAY)), 400)


class GuidedReviewTest(unittest.TestCase):
    """Correções da revisão do passo a passo: o texto livre continua funcionando com um registro aberto e nenhum dado é trocado em silêncio."""

    STEPS = {**GUIDED_PATHS, 'received_amount': (START, 'Freelance', 'Bar Exemplo', 'Valor fixo por trabalho', 'Já recebi'), 'received_date': (START, 'Freelance', 'Bar Exemplo', 'Valor fixo por trabalho', 'Já recebi', '100'),
             'received_label': (START, 'Freelance', 'Bar Exemplo', 'Valor fixo por trabalho', 'Já recebi', '100', 'Ontem')}

    def card_state(self, proposal, later=()):
        """Retrato em que o resumo do passo a passo, com o cartão ainda pendente, é a última resposta do chat."""
        state = make_state()
        card = {**proposal, 'id': 'cartao-ficticio', 'status': 'pending', 'revision': 0}
        state['pending_proposals'] = [card]
        state['messages'] = [{'id': 1, 'role': 'user', 'text': 'Sem descrição', 'photo_ids': [], 'proposal': None},
                             {'id': 2, 'role': 'assistant', 'text': 'Resumo fictício.', 'photo_ids': [], 'proposal': card}]
        state['messages'] += [{'id': 3 + i, 'role': role, 'text': text, 'photo_ids': [], 'proposal': None} for i, (role, text) in enumerate(later)]
        return state

    def test_a_full_launch_written_out_leaves_the_step_by_step_and_says_so(self):
        for name, path in self.STEPS.items():
            with self.subTest(step=name):
                # Sem o dia do trabalho, com um único trabalho em aberto da empresa (o agendado de 25/12), o chat pergunta se é dele
                # (bateria 3 do PR #47: também com a data do recebimento dita); "Não, é outro" segue como outro recebimento.
                asked = chat_rules.interpret('recebi 180 do Evento Alfa ontem', make_state(), talk(*path)['draft'])
                self.assertEqual(asked['reply'], 'Deixei de lado o registro anterior, incompleto.\n'
                                                 'Esse recebimento de R$ 180,00 é do trabalho de 25/12 (R$ 280,00 programados de Evento Alfa)?')
                result = chat_rules.interpret('não', make_state(), asked['draft'])
                self.assertEqual((result['intent'], result['draft']), ('register_received', None))
                self.assertEqual(result['proposal'], {'kind': 'payment', 'source': 'Evento Alfa', 'amounts': ['180.00'], 'income_category': 'freelance', 'date': '2026-12-22',
                                                      'label': 'Recebimento informado no chat'})
                self.assertEqual(result['reply'], 'Confira o recebimento; as metas só mudam ao confirmar.')
        # Outra empresa, ou outra situação dita com verbo claro e dois dados, também é outro lançamento.
        other = interpret('agendar 300 do Buffet Gama para 10/01', make_state(), talk(*self.STEPS['received_date'])['draft'])
        self.assertEqual((other['proposal']['kind'], other['proposal']['source'], other['proposal']['amounts']), ('scheduled', 'Buffet Gama', ['300.00']))
        flipped = interpret('recebi 200 ontem', make_state(), talk(*GUIDED_PATHS['amount'])['draft'])  # a etapa era de um valor a receber
        self.assertEqual((flipped['intent'], flipped['draft']['intent'], flipped['draft']['amount'], flipped['draft']['date']), ('register_incomplete', 'received', '200.00', '2026-12-22'))
        self.assertTrue(flipped['reply'].startswith('Deixei de lado o registro anterior, incompleto.\n'))
        early = interpret('trabalhei no Buffet Gama ontem', make_state(), talk(*GUIDED_PATHS['source'])['draft'])
        self.assertEqual((early['draft']['intent'], early['draft']['source'], early['draft']['work_date']), ('pending', 'Buffet Gama', '2026-12-22'))

    def test_answers_of_the_step_are_still_answers(self):
        amount = interpret('recebi 180', make_state(), talk(*self.STEPS['received_amount'])['draft'])
        self.assertEqual((amount['draft']['amount'], amount['draft']['step'], amount['draft']['source']), ('180.00', 'date', 'Bar Exemplo'))
        for text in ('turno da noite', 'recebi 50 a mais de gorjeta', 'saí mais cedo', 'comandas da noite', 'evento cancelado, pagaram a diária',
                     'apagar as luzes no fim do trabalho'):
            with self.subTest(description=text):
                done = interpret(text, make_state(), talk(*self.STEPS['received_label'])['draft'])
                self.assertEqual((done['intent'], done['proposal']['label'], done['proposal']['source']), ('guided_done', text, 'Bar Exemplo'))
        # Na pergunta da situação, o valor e o dia ditos junto ficam anotados em vez de serem ignorados.
        told = talk(*GUIDED_PATHS['situation'], 'já recebi 200 ontem')
        self.assertEqual((told['draft']['situation'], told['draft']['amount'], told['draft']['date'], told['draft']['step']), ('received', '200.00', '2026-12-22', 'label'))
        future = talk(*GUIDED_PATHS['situation'], 'recebi 200 amanhã')  # recebimento não pode ser futuro: a data é perguntada
        self.assertEqual((future['draft']['amount'], future['draft']['date'], future['draft']['step']), ('200.00', None, 'date'))
        worked = talk(*GUIDED_PATHS['situation'], 'trabalhei ontem, pagam dia 05/01')
        self.assertEqual((worked['draft']['situation'], worked['draft']['step'], worked['draft']['source']), ('pending', 'amount', 'Restaurante Delta'))

    def test_shift_and_tickets_keep_working_with_a_step_open_and_the_record_continues(self):
        def hourly_state():
            # Só cliente por hora aparece em "Em qual trabalho?" (issue #45): aqui o Bar Exemplo cobra por hora.
            state = make_state()
            state['workplaces'][0].update(mode='hourly', amount_cents=3000)
            return state
        for name, path in self.STEPS.items():
            before = talk(*path)
            with self.subTest(step=name):
                # Sem o trabalho dito, a pergunta "Em qual trabalho?" traz os botões dos clientes; o registro continua.
                asked = interpret('entrei 18h10', hourly_state(), before['draft'])
                self.assertEqual((asked['intent'], asked['proposal']), ('shift_start', None))
                # O horário fica guardado no rascunho para o nome digitado na resposta seguinte (revisão das skills, 3.5.0).
                self.assertEqual(asked['draft']['shift_time'], '18:10')
                self.assertEqual({k: v for k, v in asked['draft'].items() if k not in ('turns', 'shift_time')}, {k: v for k, v in before['draft'].items() if k != 'turns'})
                self.assertTrue(asked['reply'].startswith('Em qual trabalho você entrou às 18:10? Toque no cliente ou escreva o nome.\nSeu registro continua. '))
                self.assertEqual(asked['options'], [{'label': 'Bar Exemplo', 'value': 'entrei 18:10 em Bar Exemplo'}, {'label': 'Outro local', 'value': 'outro local'}])
                started = interpret(asked['options'][0]['value'], hourly_state(), before['draft'])
                self.assertEqual((started['intent'], started['proposal']), ('shift_start', {'kind': 'start', 'date': TODAY, 'start_time': '18:10', 'workplace_id': 'bar-exemplo'}))
                self.assertEqual({k: v for k, v in started['draft'].items() if k != 'turns'}, {k: v for k, v in before['draft'].items() if k != 'turns'})
                self.assertTrue(started['reply'].startswith('Confira o início remunerado do turno.\nSeu registro continua. '))
                self.assertEqual(started['options'], before['options'])
                closed = interpret('saí 02h30', make_state(), before['draft'])
                self.assertEqual((closed['proposal'], closed['draft']['step']), ({'kind': 'close', 'date': TODAY, 'end_time': '02:30'}, before['draft']['step']))
                tickets = interpret('comanda 12 de 80,00', with_shift(make_state()), before['draft'])
                self.assertEqual((tickets['proposal']['kind'], tickets['proposal']['amounts'], tickets['draft']['step']), ('tickets', ['80.00'], before['draft']['step']))
                self.assertIn('\nSeu registro continua. ', tickets['reply'])
                self.assertLessEqual(len(tickets['reply']), 400)

    def test_the_fixed_shortcuts_never_become_a_company_name_or_a_description(self):
        for name, path in self.STEPS.items():
            before = talk(*path)
            with self.subTest(step=name):
                again = interpret('fazer um registro', make_state(), before['draft'])
                self.assertEqual((again['intent'], again['proposal'], again['draft']['step'], again['draft']['source'], again['draft']['category']), ('guided', None, 'category', None, None))
                self.assertEqual(again['reply'], ('' if name == 'category' else 'Recomecei o registro do início. ') + 'Qual o tipo de renda?')
                recent = interpret('últimos lançamentos', make_state(), before['draft'])
                self.assertEqual((recent['intent'], recent['proposal'], recent['draft']['step']), ('q_recent', None, before['draft']['step']))
                self.assertIn('\nSeu registro continua. ', recent['reply'])
                picked = interpret('cancela o último lançamento', make_state(), before['draft'])
                self.assertEqual((picked['intent'], picked['proposal'], picked['draft']['intent']), ('cancel_pick', None, 'cancel_pick'))
                self.assertTrue(picked['reply'].startswith('Deixei de lado o registro em andamento.\nOs 3 últimos lançamentos:\n'))
                self.assertEqual(len(picked['options']), 3)
        # Um cancelamento que aponta um só lançamento mostra o cartão e mantém o registro, também na descrição.
        card = interpret('cancela o lançamento de 180 do bar exemplo', make_state(), talk(*self.STEPS['received_label'])['draft'])
        self.assertEqual((card['proposal']['kind'], card['proposal']['entry_id'], card['draft']['step']), ('cancel_entry', 'e-bar-180', 'label'))
        typed = interpret('quero lançar um freela', make_state(), talk(*GUIDED_PATHS['label'])['draft'])
        self.assertEqual((typed['draft']['category'], typed['draft']['step'], typed['draft']['source']), ('freelance', 'source', None))

    def test_another_company_with_a_name_like_a_known_one_is_asked_never_swapped(self):
        for typed in ('Bar Exemplo Centro', 'Exemplo Eventos', 'Exemplo'):
            with self.subTest(typed=typed):
                asked = talk(START, 'Freelance', 'Outra empresa', typed)
                self.assertEqual(asked['reply'], f'Já existe “Bar Exemplo” no histórico. É ela ou uma empresa nova, “{typed}”?')
                self.assertEqual(asked['options'], [{'label': 'Bar Exemplo', 'value': 'Bar Exemplo'}, {'label': 'Empresa nova', 'value': 'empresa nova'}])
                self.assertEqual((asked['draft']['step'], asked['draft']['source'], asked['draft']['maybe']), ('source', None, {'known': 'Bar Exemplo', 'typed': typed}))
                for answer in ('Empresa nova', 'empresa nova', 'nova', 'é nova', 'não'):
                    new = interpret(answer, make_state(), asked['draft'])
                    self.assertEqual((new['draft']['source'], new['draft']['known'], new['draft']['step'], 'maybe' in new['draft']), (typed, False, 'mode', False))
                    self.assertTrue(new['reply'].startswith(f'“{typed}” é nova: cadastro o local ao confirmar o lançamento'))
                for answer in ('Bar Exemplo', 'é ela', 'sim'):
                    same = interpret(answer, make_state(), asked['draft'])
                    self.assertEqual((same['draft']['source'], same['draft']['known'], same['draft']['step'], 'maybe' in same['draft']), ('Bar Exemplo', True, 'mode', False))
                kept = interpret('quanto falta?', make_state(), asked['draft'])  # uma pergunta no meio não desfaz a dúvida
                self.assertTrue(kept['reply'].endswith(f'\nSeu registro continua. Já existe “Bar Exemplo” no histórico. É ela ou uma empresa nova, “{typed}”?'))
                self.assertEqual(kept['options'], asked['options'])
                other = interpret('Padaria Zeta', make_state(), asked['draft'])
                self.assertEqual((other['draft']['source'], other['draft']['known'], 'maybe' in other['draft']), ('Padaria Zeta', False, False))
        # O nome exato, mesmo depois de "Outra empresa", continua sendo a empresa conhecida.
        exact = talk(START, 'Freelance', 'Outra empresa', 'bar exemplo')
        self.assertEqual((exact['draft']['source'], exact['draft']['known']), ('Bar Exemplo', True))
        # Sem "Outra empresa": o apelido continua valendo, mas palavras a mais abrem a mesma dúvida.
        for typed in ('alfa', 'evento alfa', 'foi no evento alfa'):
            with self.subTest(nickname=typed):
                self.assertEqual(talk(START, 'Freelance', typed)['draft']['source'], 'Evento Alfa')
        longer = talk(START, 'Freelance', 'Evento Alfa Filial')
        self.assertEqual((longer['draft']['source'], longer['draft']['maybe']), (None, {'known': 'Evento Alfa', 'typed': 'Evento Alfa Filial'}))
        done = talk(START, 'Freelance', 'Outra empresa', 'Bar Exemplo Centro', 'Empresa nova', 'Por hora', '25', 'Já recebi', '100', 'Hoje', 'Sem descrição')
        self.assertEqual((done['proposal']['source'], done['proposal']['new_workplace']), ('Bar Exemplo Centro', {'mode': 'hourly', 'amount': '25.00'}))

    def test_button_labels_are_never_taken_as_a_company_name(self):
        reserved = ('Sem descrição', 'Outra data', 'Valor fixo por trabalho', 'Por hora', 'Trabalho futuro combinado', 'Trabalho feito, vão me pagar', 'Hoje', 'Amanhã',
                    'No dia do trabalho', 'Varia a cada trabalho', 'Confirmar lançamento', 'Editar', 'Desfazer', 'Freelance', 'Salário')
        for path in (GUIDED_PATHS['source'], GUIDED_PATHS['source_name']):
            asked = talk(*path)
            for text in reserved:
                with self.subTest(typing=asked['draft']['typing'], text=text):
                    refused = interpret(text, make_state(), asked['draft'])
                    self.assertEqual((refused['draft']['source'], refused['draft']['step'], refused['proposal']), (None, 'source', None))
                    self.assertTrue(refused['reply'].startswith('Não entendi. '))
        # "Outra empresa" digitado quando o chat já pede o nome (sem botões) não cria a empresa "Outra Empresa".
        empty = make_state()
        empty['ledger'] = [r for r in empty['ledger'] if r['income_category'] != 'salary']
        asked = talk(START, 'Salário', state=empty)
        self.assertEqual((asked['options'], asked['draft']['typing']), ([], True))
        again = interpret('outra empresa', empty, asked['draft'])
        self.assertEqual((again['reply'], again['draft']['source'], again['draft']['misses']), ('Certo, é outra empresa. Qual o nome da empresa?', None, 0))
        # Se uma empresa com esse nome já existir no cadastro, o botão "Outra empresa" continua abrindo a digitação.
        odd = make_state()
        odd['workplaces'].append({'id': 'w-outra', 'name': 'Outra Empresa', 'mode': 'fixed', 'amount_cents': 0, 'commission_divisor': None})
        buttons = talk(START, 'Freelance', state=odd)
        self.assertEqual(labels(buttons)[-2:], ['Outra Empresa', 'Outra empresa'])  # a empresa cadastrada e o botão de digitar outra
        typing = interpret('Outra empresa', odd, buttons['draft'])
        self.assertEqual((typing['reply'], typing['draft']['source'], typing['draft']['typing']), ('Qual o nome da empresa?', None, True))
        chosen = interpret('Outra empresa', odd, typing['draft'])  # digitado de novo, é o nome exato da que já existe
        self.assertEqual((chosen['draft']['source'], chosen['draft']['known']), ('Outra Empresa', True))

    def test_typed_words_about_the_waiting_card_discard_it_or_point_to_its_buttons(self):
        done = talk(START, 'Freelance', *DELTA, 'Já recebi', '100', 'Ontem', 'Sem descrição')
        state = self.card_state(done['proposal'])
        for text in ('cancelar', 'Cancelar', 'deixa pra lá', 'esquece', 'desfazer', 'descartar', 'pode cancelar'):
            with self.subTest(text=text):
                result = interpret(text, state, None)
                self.assertEqual((result['intent'], result['discard'], result['proposal'], result['draft'], result['options']), ('guided_discard', 'cartao-ficticio', None, None, []))
                self.assertEqual(result['reply'], 'Descartei o registro de R$ 100,00 de Restaurante Delta que esperava confirmação. Nada foi gravado.')
        for text in ('confirmar', 'confirma', 'sim', 'ok', 'pode confirmar', 'pode lançar', 'confirmar lançamento'):
            with self.subTest(text=text):
                result = interpret(text, state, None)
                self.assertEqual((result['intent'], result['discard'], result['proposal'], result['draft']), ('guided_card', None, None, None))
                self.assertIn('toque em “Confirmar lançamento” no cartão', result['reply'])
        for text in ('editar', 'quero editar', 'mudar o valor para 200', 'corrigir a data'):
            with self.subTest(text=text):
                result = interpret(text, state, None)
                self.assertEqual((result['intent'], result['discard'], result['proposal']), ('guided_card', None, None))
                self.assertIn('toque em “Corrigir” no cartão', result['reply'])
        # O resto continua como sempre, e nada disso vale quando não há cartão do passo a passo esperando.
        self.assertEqual(interpret('quanto falta?', state, None)['intent'], 'q_month_gap')
        self.assertEqual(interpret('fazer um registro', state, None)['intent'], 'guided')
        self.assertEqual(interpret('recebi 180 do bar exemplo ontem', state, None)['proposal']['kind'], 'payment')
        self.assertEqual(interpret('cancela o último lançamento', state, None)['intent'], 'cancel_pick')
        after_question = self.card_state(done['proposal'], later=[('user', 'quanto falta?'), ('assistant', 'Faltam R$ 2.150,00.')])
        self.assertEqual(interpret('cancelar', after_question, None)['discard'], 'cartao-ficticio')
        old = self.card_state(done['proposal'], later=[('user', 'oi'), ('assistant', 'Olá!')] * 4)  # cartão antigo: "cancelar" volta a ser sobre lançamentos
        self.assertEqual((interpret('cancelar', old, None)['intent'], interpret('cancelar', old, None)['discard']), ('cancel_confirm', None))
        for card in ({**done['proposal'], 'id': 'x', 'status': 'applied'}, {**done['proposal'], 'id': 'x', 'status': 'discarded'}):
            with self.subTest(card=card.get('status')):
                other = self.card_state(card)
                other['messages'][-1]['proposal'] = {**card, 'status': card.get('status', 'pending'), 'id': 'x'}
                self.assertEqual((interpret('cancelar', other, None)['intent'], interpret('cancelar', other, None)['discard']), ('cancel_confirm', None))
                self.assertEqual(interpret('confirmar', other, None)['intent'], 'unknown')
        # Rei 2 (K01): cartão de lançamento fora do passo a passo, na última mensagem do Rei e esperando: "cancelar" o descarta.
        loose = {k: v for k, v in done['proposal'].items() if k != 'guided'}
        other = self.card_state(loose)
        other['messages'][-1]['proposal'] = {**loose, 'status': 'pending', 'id': 'x'}
        self.assertEqual((interpret('cancelar', other, None)['intent'], interpret('cancelar', other, None)['discard']), ('card_discard', 'x'))
        self.assertEqual(interpret('confirmar', other, None)['intent'], 'unknown')
        self.assertEqual((run('cancelar')['intent'], run('deixa pra lá')['intent'], run('desfazer')['discard']), ('cancel_confirm', 'no_launch', None))
        # Com um rascunho aberto, "cancelar" encerra o rascunho e não toca no cartão.
        draft = talk(START, 'Freelance')['draft']
        self.assertEqual((interpret('cancelar', state, draft)['intent'], interpret('cancelar', state, draft)['discard']), ('draft_cleared', None))
        settled = talk(START, 'Freelance', 'Bar Exemplo', 'Valor fixo por trabalho', 'Já recebi', '250', 'Hoje', 'Sem descrição')  # cartão que quita um valor a receber
        self.assertEqual(interpret('cancelar', self.card_state(settled['proposal']), None)['reply'],
                         'Descartei o registro de R$ 250,00 de Bar Exemplo que esperava confirmação. Nada foi gravado.')

    def test_description_typed_for_a_value_that_was_already_expected_is_kept_as_a_note(self):
        settled = talk(START, 'Freelance', 'Bar Exemplo', 'Valor fixo por trabalho', 'Já recebi', '250', 'Hoje', 'pix do gerente')
        self.assertEqual(settled['proposal'], {'kind': 'receive', 'entry_id': 'e-bar-250', 'date': TODAY, 'guided': True, 'notes': 'pix do gerente'})
        self.assertEqual(settled['reply'], 'Resumo: recebimento de R$ 250,00 de Bar Exemplo em 23/12, quitando o que já estava a receber. Observação: “pix do gerente”.')
        self.assertEqual(chat_rules.proposal_summary(settled['proposal'], TODAY, {'source': 'Bar Exemplo', 'amount_cents': 25000}), settled['reply'])
        plain = talk(START, 'Freelance', 'Bar Exemplo', 'Valor fixo por trabalho', 'Já recebi', '250', 'Hoje', 'Sem descrição')
        self.assertNotIn('notes', plain['proposal'])
        self.assertLessEqual(len(chat_rules.proposal_summary({**settled['proposal'], 'notes': 'x' * 3000}, TODAY, {'source': 'y' * 100, 'amount_cents': 1})), 400)

    def test_a_description_is_only_a_give_up_when_it_is_the_whole_message(self):
        asked = talk(*self.STEPS['received_label'])
        for text in ('cliente disse que não precisa de nota', 'evento do esquece tudo bar', 'o gerente falou deixa pra lá a taxa'):
            with self.subTest(text=text):
                done = interpret(text, make_state(), asked['draft'])
                self.assertEqual((done['intent'], done['proposal']['label']), ('guided_done', text))
        for text in ('esquece', 'deixa pra lá', 'desisto', 'cancelar', 'ah deixa pra lá', 'Esquece isso.'):
            with self.subTest(text=text):
                ended = interpret(text, make_state(), asked['draft'])
                self.assertEqual((ended['intent'], ended['draft'], ended['proposal'], ended['reply']), ('draft_cleared', None, None, 'Tudo bem. Nada foi lançado.'))
        name = talk(*GUIDED_PATHS['source_name'])
        self.assertEqual(interpret('Bar Esquece Tudo', make_state(), name['draft'])['draft']['source'], 'Bar Esquece Tudo')
        self.assertEqual(interpret('esquece', make_state(), name['draft'])['intent'], 'draft_cleared')
        # Fora das etapas de texto livre, a desistência no meio da frase continua encerrando.
        self.assertEqual(interpret('ah, esquece isso por enquanto', make_state(), talk(*GUIDED_PATHS['situation'])['draft'])['intent'], 'draft_cleared')

    def test_the_situation_said_wins_over_the_order_of_the_words_and_future_work_today_stays_scheduled(self):
        for answer, situation in (('já fiz e já recebi', 'received'), ('trabalho feito, já me pagaram', 'received'), ('fiz ontem e caiu hoje', 'received'),
                                  ('fiz, vão me pagar', 'pending'), ('fiz mas ainda não recebi', 'pending'), ('feito, vou receber dia 5', 'pending'),
                                  ('recebi uma parte, o resto vão me pagar', 'pending')):
            with self.subTest(answer=answer):
                self.assertEqual(talk(*GUIDED_PATHS['situation'], answer)['draft']['situation'], situation)
        today = talk(START, 'Freelance', *DELTA, 'Trabalho futuro combinado', '100', 'hoje', 'No dia do trabalho', 'Sem descrição')
        self.assertEqual(today['proposal'], {'kind': 'scheduled', 'source': 'Restaurante Delta', 'amounts': ['100.00'], 'income_category': 'freelance', 'date': TODAY,
                                             'work_date': TODAY, 'label': 'Freelance agendado', 'guided': True, **DELTA_PLACE})
        self.assertEqual(today['reply'], 'Resumo: Freelance agendado · Restaurante Delta · R$ 100,00 · trabalho em 23/12 · pagamento previsto para 23/12 · local novo: valor a combinar.')
        # No texto livre nada muda: trabalho de hoje dito como agendado continua virando "a receber".
        self.assertEqual(run('agendar 300 do Restaurante Delta para hoje')['draft']['intent'], 'pending')

    def test_cancel_buttons_shorten_the_company_name_and_never_the_value(self):
        state = make_state()
        long_name = 'Restaurante Sabor da Serra Eventos e Gastronomia Regional Ltda'
        state['ledger'] = [row('l1', long_name, 125000, 'received', received_on='2026-12-22'), row('l2', long_name, 99000, 'received', received_on='2026-12-21')]
        picked = run('cancela o último lançamento', state)
        self.assertEqual([option['value'] for option in picked['options']], ['1', '2'])
        for option, value in zip(picked['options'], ('R$ 1.250,00', 'R$ 990,00')):
            self.assertTrue(option['label'].endswith(' · ' + value), option['label'])
            self.assertLessEqual(len(option['label']), 60)
            self.assertIn('Restaurante Sabor', option['label'])


class DayOpeningTest(unittest.TestCase):
    """Abertura do dia: saudação pelo horário, incentivo com números reais e três botões. A hora vem de fora, sem relógio."""

    def test_three_time_bands_of_the_greeting(self):
        for hour in range(24):
            expected = 'Bom dia' if hour < 12 else 'Boa tarde' if hour < 18 else 'Boa noite'
            with self.subTest(hour=hour):
                self.assertEqual(chat_rules.day_greeting(hour), expected)
                self.assertEqual(chat_rules.day_opening(make_state(), hour)['greeting'], expected + ', Pessoa fictícia!')
        self.assertEqual([chat_rules.day_greeting(hour) for hour in (0, 11, 12, 17, 18, 23)],
                         ['Bom dia', 'Bom dia', 'Boa tarde', 'Boa tarde', 'Boa noite', 'Boa noite'])

    def test_opening_has_the_owner_real_numbers_the_question_and_three_buttons(self):
        state = make_state()
        before = copy.deepcopy(state)
        opening = chat_rules.day_opening(state, 9)
        self.assertEqual(state, before)
        self.assertEqual(opening, chat_rules.day_opening(make_state(), 9))  # sem sorteio: mesmos dados, mesma frase
        self.assertEqual(opening['reply'], 'Bom dia, Pessoa fictícia!\nMeta de dezembro: R$ 570,00 recebidos de R$ 3.000,00. Cada recebimento '
                                           'conta. Faltam R$ 2.430,00. R$ 280,00 a receber.\nVamos fazer algum registro hoje ou veio só conferir?')
        self.assertEqual(opening['reply'].split('\n')[1], chat_rules._rei_progress_line(make_state()))
        self.assertEqual(opening['options'], [{'label': 'Fazer um registro', 'value': 'fazer um registro'}, {'label': 'Só vim conferir', 'value': 'só vim conferir'},
                                              {'label': 'Quanto falta?', 'value': 'quanto falta?'}])
        self.assertLessEqual(len(opening['reply']), 400)
        richer = make_state()
        richer.update(monthly_received_cents=250000, monthly_pending_cents=0)
        self.assertIn('\nMeta de dezembro: R$ 2.500,00 recebidos de R$ 3.000,00. Mais da metade já entrou! Faltam R$ 500,00.\n',
                      chat_rules.day_opening(richer, 15)['reply'])
        self.assertTrue(chat_rules.day_opening(richer, 15)['reply'].startswith('Boa tarde, Pessoa fictícia!\n'))
        anonymous = make_state()
        anonymous['owner'] = ''
        self.assertEqual(chat_rules.day_opening(anonymous, 20)['greeting'], 'Boa noite!')
        for broken in ({}, None, {'owner': 'Pessoa fictícia'}):
            with self.subTest(state=broken):
                fallback = chat_rules.day_opening(broken, 9)
                self.assertTrue(fallback['greeting'].startswith('Bom dia'))
                self.assertEqual(len(fallback['options']), 3)

    def test_each_button_of_the_opening_does_what_it_says(self):
        register, browse, gap = (run(option['value']) for option in chat_rules.day_opening(make_state(), 9)['options'])
        self.assertEqual((register['intent'], register['draft']['step'], register['close']), ('guided', 'category', False))
        self.assertEqual((browse['intent'], browse['close'], browse['proposal'], browse['draft'], browse['options']), ('day_browse', True, None, None, []))
        self.assertEqual(browse['reply'], 'Valeu por conferir, Pessoa fictícia! Para registrar algo, é só abrir o chat.')
        self.assertEqual((gap['intent'], gap['close']), ('q_month_gap', False))
        self.assertIn('Meta de dezembro (só freelances): R$ 3.000,00.', gap['reply'])
        self.assertIn('Meta geral: faltam R$ 25.010,00 só com o recebido (R$ 24.730,00 contando o programado)', gap['reply'])  # D12 (Rei 3)

    def test_browsing_is_recognized_in_other_words_and_keeps_an_open_draft(self):
        for text in ('Só vim conferir', 'so vim conferir', 'só conferir', 'vim só conferir', 'só olhando', 'só dar uma olhada', 'vim conferir', 'só vim ver os números'):
            with self.subTest(text=text):
                self.assertEqual((run(text)['intent'], run(text)['close']), ('day_browse', True))
        for text in ('conferir o lançamento do bar exemplo', 'quero ver quanto falta', 'só 180'):
            with self.subTest(text=text):
                self.assertFalse(run(text)['close'])
        draft = run('recebi 180 ontem')['draft']
        kept = interpret('só vim conferir', make_state(), draft)
        self.assertEqual((kept['close'], kept['draft']), (True, draft))
        self.assertEqual(run('oi')['options'], [{'label': 'Fazer um registro', 'value': 'fazer um registro'}, {'label': 'Quanto falta?', 'value': 'quanto falta?'}])


class ContractTest(unittest.TestCase):
    def everything(self):
        texts = [case[1] for case in CASES] + FALSE_POSITIVES + REVIEW_PHRASES + ['', '   ', '…', 'quanto falta?', 'recebi 250 do bar exemplo hoje', 'a' * 5000,
                                                                '💰💰💰', 'recebi\x00180', 'RECEBI 180 DO BAR EXEMPLO ONTEM', 'recebi 180 do <b>bar</b> ontem']
        drafts = [None, run('recebi 180 ontem')['draft'], run('recebi do bar exemplo ontem')['draft'], run('agendar freela no bar exemplo')['draft'],
                  run('recebi 180 do bar exemplo amanha')['draft'], run('quero lançar um trabalho')['draft'], run('cancela')['draft'],
                  run('fechei um projeto de 4 mil com a Empresa Beta, pagam dia 15/01')['draft'], run('fiz um extra de 150 no buffet gama sabado, ainda nao recebi')['draft'],
                  run('agendar 300 da Padaria Zeta para 10/01')['draft'], run('trabalhei sabado e domingo no bar exemplo, 150 cada, pagam sexta')['draft'],
                  run('lança 180 do bar exemplo ontem')['draft'], run('cancela o penultimo lançamento')['draft'], run('cancela o ultimo lancamento')['draft']]
        drafts += [talk(*path)['draft'] for path in GUIDED_PATHS.values()]
        drafts += [talk(START, 'Freelance', 'Outra empresa', 'Bar Exemplo Centro')['draft'], talk(START, 'Freelance', 'Bar Exemplo', 'Valor fixo por trabalho', 'Já recebi', '100', 'Ontem')['draft']]
        texts += ['fazer um registro', 'só vim conferir', 'Outra empresa', 'Outra data', 'Sem descrição', 'Por hora', 'Valor fixo por trabalho', 'Varia a cada trabalho',
                  'No dia do trabalho', 'Hoje', 'Amanhã', 'Cantina Fictícia', '1', '3', 'Empresa nova', 'Bar Exemplo Centro', 'cancelar', 'confirmar', 'editar', 'desfazer',
                  'entrei 18h10', 'comanda 12 de 80,00', 'cancela o último lançamento', 'últimos lançamentos'] + SITUATION_BUTTONS + INCOME_BUTTONS
        for text in texts:
            for draft in drafts:
                for state in (make_state(), with_shift(make_state())):
                    yield text, draft, state

    def test_invariants_hold_for_every_message_draft_and_state(self):
        for text, draft, state in self.everything():
            with self.subTest(text=text[:60], draft=(draft or {}).get('asked'), shift=bool(state['active_shift'])):
                before_state, before_draft = copy.deepcopy(state), copy.deepcopy(draft)
                result = chat_rules._interpret(text, state, draft)  # sem a rede de segurança: nenhuma exceção pode acontecer
                self.assertEqual(result, chat_rules.interpret(text, state, draft))
                self.assertEqual((state, draft), (before_state, before_draft))
                self.assertEqual(set(result), {'reply', 'proposal', 'draft', 'understood', 'intent', 'options', 'close', 'discard'})
                self.assertIsNone(result['discard'])  # sem cartão do passo a passo esperando, nada é descartado por mensagem
                self.assertLessEqual(len(result['options']), 8)
                for option in result['options']:
                    self.assertEqual(set(option), {'label', 'value'})
                    self.assertTrue(option['label'].strip() and option['value'].strip())
                    self.assertLessEqual(len(option['label']), 60)
                self.assertIs(result['close'], result['intent'] == 'day_browse')
                self.assertTrue(result['reply'].strip())
                self.assertLessEqual(len(result['reply']), 400)
                self.assertFalse(re.search(r'^\s*[-*]\s', result['reply'], re.M))
                proposal = result['proposal']
                if result['draft'] is not None:
                    self.assertEqual((result['draft']['v'], result['draft']['day']), (1, TODAY))
                    self.assertLess(len(repr(result['draft'])), 1500)
                if not proposal:
                    continue
                self.assertIn(proposal['kind'], chat_rules.PROPOSAL_KINDS)
                for key in ('date', 'work_date', 'entry_date'):
                    if proposal.get(key) is not None:
                        self.assertRegex(proposal[key], r'^\d{4}-\d{2}-\d{2}$')
                for value in proposal.get('amounts', []):
                    self.assertRegex(value, r'^\d+\.\d{2}$')
                if proposal['kind'] in ('payment', 'pending', 'scheduled'):
                    self.assertIn(proposal['income_category'], ('salary', 'project', 'freelance'))
                    self.assertTrue(proposal['source'].strip())
                    self.assertEqual(len(proposal['amounts']), 1)
                    self.assertTrue(proposal['date'])
                if proposal['kind'] in ('payment', 'receive'):
                    self.assertLessEqual(proposal['date'], TODAY)
                if proposal['kind'] == 'scheduled' and proposal['income_category'] == 'freelance':
                    self.assertTrue(proposal.get('work_date'))
                if proposal['kind'] == 'cancel_entry':
                    self.assertEqual(set(proposal), {'kind', 'entry_id', 'entry_revision', 'source', 'amount_cents', 'entry_date'})

    def test_strange_input_never_raises(self):
        for text in (None, 0, 12.5, ['recebi'], {'a': 1}, b'recebi 180'):
            with self.subTest(text=text):
                result = interpret(text, make_state())
                self.assertIsNone(result['proposal'])
                self.assertTrue(result['reply'])
        for state in ({'date': 'ontem'}, {}, None, 'estado', {'date': TODAY, 'ledger': 'x'}):
            with self.subTest(state=state):
                broken = interpret('recebi 180 do bar exemplo ontem', state)
                self.assertEqual((broken['proposal'], broken['draft'], broken['understood']), (None, None, False))
                self.assertIn('Nada foi gravado', broken['reply'])
        long_text = 'recebi 180 do bar exemplo ontem ' * 40
        self.assertEqual((interpret(long_text, make_state())['proposal'], interpret(long_text, make_state())['understood']), (None, False))
        slow = 'quanto preciso ' * 330
        self.assertIsNone(interpret(slow, make_state())['proposal'])

    def test_no_company_name_is_built_into_the_rules(self):
        empty = make_state()
        empty.update(workplaces=[], ledger=[], schedule=[])
        result = run('recebi 180 da A+ ontem', empty)
        self.assertIsNone(result['proposal'])
        self.assertIn('“A+”', result['reply'])
        self.assertIn('Salário, Projeto ou Freelance', result['reply'])
        done = skip_terms(interpret('freelance', empty, result['draft']), empty)
        self.assertEqual((done['proposal']['source'], done['proposal']['amounts'], done['proposal']['date']), ('A+', ['180.00'], '2026-12-22'))
        with open(chat_rules.__file__, encoding='utf-8') as handle:
            source = handle.read().lower()
        for name in ('rt166', 'gastronomia', 'felhen', 'neteasy', 'cervejaria'):
            self.assertNotIn(name, source)

    def test_known_companies_come_from_workplaces_ledger_and_agenda(self):
        state = make_state()
        state['workplaces'].append({'id': 'local-novo', 'name': 'Cantina Ômega', 'mode': 'fixed', 'amount_cents': 0, 'commission_divisor': None})
        by_name = run('recebi 90 da cantina omega hoje', state)
        self.assertEqual((by_name['proposal']['source'], by_name['proposal']['income_category']), ('Cantina Ômega', 'freelance'))
        by_word = run('recebi 90 do delta hoje', state)
        self.assertEqual(by_word['proposal']['source'], 'Restaurante Delta')
        two = make_state()
        two['ledger'].append(row('e-rest', 'Restaurante Exemplo', 1000, 'received', received_on='2026-12-01'))
        asked = run('recebi 90 do exemplo hoje', two)
        self.assertIsNone(asked['proposal'])
        self.assertEqual(asked['reply'][-len('Qual delas: Restaurante Exemplo ou Bar Exemplo?'):], 'Qual delas: Restaurante Exemplo ou Bar Exemplo?')
        self.assertEqual(interpret('bar exemplo', two, asked['draft'])['proposal']['source'], 'Bar Exemplo')

    def test_short_name_with_a_symbol_finds_the_registered_company(self):
        state = make_state()
        state['workplaces'].append({'id': 'local-b', 'name': 'B+ Cozinha', 'mode': 'fixed', 'amount_cents': 0, 'commission_divisor': None})
        result = run('recebi 180 da B+ ontem', state)
        self.assertEqual((result['proposal']['source'], result['proposal']['date']), ('B+ Cozinha', '2026-12-22'))
        self.assertEqual(run('quanto recebi da b+?', state)['intent'], 'q_received')

    def test_everyday_verbs_need_a_value_a_company_or_an_income_type(self):
        for text in ('caiu a internet aqui', 'fiz um bolo ontem', 'marca um horario pra mim', 'entrou uma mensagem', 'ganhei um presente'):
            with self.subTest(text=text):
                self.assertEqual((run(text)['proposal'], run(text)['draft']), (None, None))
        for text in ('caiu 300', 'fiz um freela ontem', 'meu salario caiu', 'ganhei 50 do bar exemplo'):
            with self.subTest(text=text):
                result = run(text)
                self.assertTrue(result['proposal'] or result['draft'])

    def test_category_comes_from_the_text_then_from_the_company_history(self):
        table = [('recebi 100 da empresa beta hoje', 'salary'), ('recebi 100 da agencia sigma hoje', 'project'), ('recebi 100 do bar exemplo hoje', 'freelance'),
                 ('recebi o salario de 100 da empresa beta hoje', 'salary'), ('recebi um freela de 100 do bar exemplo hoje', 'freelance'),
                 ('recebi a parcela de 100 da empresa beta hoje', 'salary')]
        for text, category in table:
            with self.subTest(text=text):
                self.assertEqual(run(text)['proposal']['income_category'], category)
        # Rei 3 (C6): o tipo dito que não é o do nome (cadastro ou histórico) nunca troca o tipo em silêncio: o Rei pergunta.
        for text, question, kind in (('recebi 100 do projeto do bar exemplo hoje', '“Bar Exemplo” está cadastrado como freelance. É a mesma?', 'freelance'),
                                     ('recebi o salario de 100 do bar exemplo hoje', '“Bar Exemplo” aparece como freelance. É a mesma?', 'freelance'),
                                     ('recebi um freela de 100 da empresa beta hoje', '“Empresa Beta” aparece como salário. É a mesma?', 'salary')):
            with self.subTest(conflict=text):
                asked = run(text)
                self.assertEqual((asked['proposal'], asked['reply'], asked['draft']['asked']), (None, question, 'type_conflict'))
                self.assertEqual(interpret('sim, é a mesma', make_state(), asked['draft'])['proposal']['income_category'], kind)


class ReviewDatesAndAmountsTest(unittest.TestCase):
    """Achados da revisão: datas sem ano, formatos de data e valores compostos."""

    def test_date_without_year_never_jumps_a_whole_year(self):
        for text, rejected in (('recebi 180 do bar exemplo dia 30/12', '2026-12-30'), ('recebi 180 do bar exemplo dia 24/12', '2026-12-24'),
                               ('recebi 280 evento alfa 28/12', '2026-12-28'), ('recebi 180 do bar exemplo dia 25', '2026-12-25'),
                               ('recebi 180 do bar exemplo dia 31', '2026-12-31'), ('recebi 100 do bar exemplo 05/01', '2027-01-05')):
            with self.subTest(text=text):
                result = run(text)
                self.assertIsNone(result['proposal'])
                self.assertEqual((result['draft']['rejected_date'], result['draft']['date'], result['draft']['asked']), (rejected, None, 'date'))
                self.assertIn('Recebimento não pode ter data futura', result['reply'])
        self.assertIn('(05/01/2027)', run('recebi 100 do bar exemplo 05/01')['reply'])  # outro ano aparece por extenso
        overdue = run('trabalhei no bar exemplo dia 10/12 por 250, pagam dia 15/12')
        self.assertEqual((overdue['proposal']['kind'], overdue['proposal']['date'], overdue['proposal']['work_date']), ('pending', '2026-12-15', '2026-12-10'))
        self.assertIn('A data de pagamento (15/12) já passou', overdue['reply'])
        self.assertEqual(run('fiz um freela de 250 no bar exemplo dia 20/12, era pra pagarem dia 22/12')['proposal']['date'], '2026-12-22')
        future_work = run('fiz um freela de 250 no bar exemplo dia 28/12, pagam dia 05/01')
        self.assertEqual((future_work['proposal']['kind'], future_work['proposal']['work_date'], future_work['proposal']['date']), ('scheduled', '2026-12-28', '2027-01-05'))

    def test_other_year_is_written_in_the_reply(self):
        self.assertIn('Confira o ano: pagamento em 05/01/2027.', run('fiz um freela de 250 no Bar Exemplo dia 20/12, pagam dia 05/01')['reply'])
        self.assertNotIn('Confira o ano', run('recebi 180 do bar exemplo ontem')['reply'])
        january = make_state()
        january.update(date='2027-01-03', month='2027-01', month_end='2027-01-31')
        for text in ('recebi 180 do bar exemplo dia 30/12', 'recebi 180 do bar exemplo dia 30'):
            with self.subTest(text=text):
                result = run(text, january)
                self.assertEqual(result['proposal']['date'], '2026-12-30')
                self.assertIn('Confira o ano: recebimento em 30/12/2026.', result['reply'])
        self.assertIn('pagamento em 05/01/2027', talk('recebi 180 ontem', 'fiz um freela de 250 dia 20/12, pagam dia 05/01')['reply'])

    def test_day_of_month_stays_in_the_current_month_when_it_already_happened(self):
        self.assertEqual(run('recebi 100 do bar exemplo dia 5')['proposal']['date'], '2026-12-05')
        early = make_state()
        early.update(date='2026-12-02')
        self.assertEqual(run('recebi 100 do bar exemplo dia 28', early)['proposal']['date'], '2026-11-28')
        self.assertEqual(run('tenho 350 pra receber da Empresa Beta dia 20')['proposal']['date'], '2027-01-20')

    def test_dates_with_dot_hyphen_short_month_and_relative_days(self):
        for text in ('recebi 180 do bar exemplo em 20.12', 'recebi 180 do bar exemplo em 20-12', 'recebi 180 do bar exemplo dia 20.12.2026', 'recebi 180 do bar exemplo 20 dez'):
            with self.subTest(text=text):
                proposal = run(text)['proposal']
                self.assertEqual((proposal['amounts'], proposal['date']), (['180.00'], '2026-12-20'))
        self.assertEqual(run('recebi 20.12 do bar exemplo hoje')['proposal']['amounts'], ['20.12'])  # sem "em/dia", continua sendo valor
        self.assertEqual(run('trabalhei ontem no bar exemplo, 200, pagam daqui a 15 dias')['proposal']['date'], '2027-01-07')

    def test_vague_past_period_asks_the_day_instead_of_assuming_today(self):
        for text in ('recebi 180 do bar exemplo semana passada', 'recebi 180 do bar exemplo mes passado', 'recebi 180 do bar exemplo em novembro',
                     'recebi 180 do bar exemplo no começo do mes'):
            with self.subTest(text=text):
                result = run(text)
                self.assertIsNone(result['proposal'])
                self.assertEqual(result['draft']['missing'], ['date'])
                self.assertEqual(result['reply'], 'Em que dia o dinheiro entrou? Preciso do dia exato, como 28/12.')
                self.assertEqual(interpret('dia 20/11', make_state(), result['draft'])['proposal']['date'], '2026-11-20')

    def test_scheduled_freelance_para_day_is_the_work_day(self):
        friday = run('agendar freela de 200 no bar exemplo para sexta')
        self.assertEqual((friday['proposal']['kind'], friday['proposal']['work_date'], friday['proposal']['date']), ('scheduled', '2026-12-25', '2026-12-25'))
        both = run('agendar freela de 200 no bar exemplo pra sabado, pagam segunda')
        self.assertEqual((both['proposal']['work_date'], both['proposal']['date']), ('2026-12-26', '2026-12-28'))
        salary = run('agendar 300 da Empresa Beta para 10/01')
        self.assertEqual(salary['proposal']['date'], '2027-01-10')
        self.assertNotIn('work_date', salary['proposal'])
        tomorrow = run('amanha cai 2.800 da empresa beta')
        self.assertEqual((tomorrow['proposal']['kind'], tomorrow['proposal']['date']), ('scheduled', '2026-12-24'))
        self.assertNotIn('work_date', tomorrow['proposal'])

    def test_thousands_with_a_complement_are_one_amount(self):
        table = [('entrou 2 mil e 500 da Empresa Beta hoje', '2500.00'), ('recebi 3 mil e 200 da empresa beta ontem', '3200.00'),
                 ('recebi mil e 200 da empresa beta ontem', '1200.00'), ('recebi mil da empresa beta ontem', '1000.00'),
                 ('recebi 2mil e 50 da empresa beta ontem', '2050.00'), ('recebi 2 mil da empresa beta ontem', '2000.00')]
        for text, amount in table:
            with self.subTest(text=text):
                self.assertEqual(other_job(run(text))['proposal']['amounts'], [amount])
        doubt = run('recebi 2 mil e 500 de gorjeta do bar exemplo')
        self.assertIsNone(doubt['proposal'])
        self.assertEqual(doubt['draft']['amount_options'], [200000, 50000])

    def test_unit_price_asks_the_total(self):
        table = [('trabalhei sabado e domingo no bar exemplo, 150 cada, pagam sexta', 'Se forem 2 × R$ 150,00, responda R$ 300,00.'),
                 ('recebi 3 parcelas de 500 da agencia sigma hoje', 'Se forem 3 × R$ 500,00, responda R$ 1.500,00.'),
                 ('trabalhei 6 horas no bar exemplo ontem, 30 por hora', 'Se forem 6 × R$ 30,00, responda R$ 180,00.')]
        for text, hint in table:
            with self.subTest(text=text):
                result = run(text)
                self.assertIsNone(result['proposal'])
                self.assertEqual((result['draft']['amount'], result['draft']['asked']), (None, 'amount'))
                self.assertIn('Qual o total?', result['reply'])
                self.assertIn(hint, result['reply'])
        done = talk('trabalhei sabado e domingo no bar exemplo, 150 cada, pagam sexta', '300')
        self.assertEqual((done['proposal']['amounts'], done['proposal']['work_date']), (['300.00'], '2026-12-20'))
        self.assertIn('Usei o último dia citado (20/12)', done['reply'])
        self.assertEqual(run('fiz 3 diarias de 150 no bar exemplo ontem, total 450, pagam sexta')['proposal']['amounts'], ['450.00'])

    def test_date_answer_never_replaces_the_amount(self):
        for answer, due in (('10 jan', '2027-01-10'), ('30.', '2026-12-30'), ('daqui 15', '2027-01-07'), ('30', '2026-12-30'), ('20.12', '2026-12-20')):
            with self.subTest(answer=answer):
                proposal = talk('fiz um freela de 250 no bar exemplo ontem', answer)['proposal']
                self.assertEqual((proposal['amounts'], proposal['date'], proposal['work_date']), (['250.00'], due, '2026-12-22'))
        unclear = talk('fiz um freela de 250 no bar exemplo ontem', 'uns 15 depois')
        self.assertIsNone(unclear['proposal'])
        self.assertEqual((unclear['draft']['amount'], unclear['draft']['asked']), ('250.00', 'date'))
        fixed = talk('fiz um freela de 250 no bar exemplo ontem', 'R$ 300', 'sexta')
        self.assertEqual(fixed['proposal']['amounts'], ['300.00'])  # valor com marca de dinheiro continua sendo correção


class ReviewIntentTest(unittest.TestCase):
    """Achados da revisão: situação do lançamento, negações e ordem das regras."""

    def test_receipt_verb_wins_over_the_work_verb_and_dates_are_split(self):
        table = [('recebi 180 do bar exemplo pelo trabalho na sexta', TODAY, '2026-12-18'), ('recebi 180 pelo trabalho no bar exemplo ontem', '2026-12-22', None),
                 ('recebi 180 referente ao trabalho no bar exemplo ontem', '2026-12-22', None), ('trabalhei ontem no bar exemplo e ja recebi os 180', TODAY, '2026-12-22'),
                 ('hoje recebi 180 do bar exemplo que trabalhei ontem', TODAY, '2026-12-22'), ('recebi hoje 180 do freela de sabado no bar exemplo', TODAY, '2026-12-19'),
                 ('recebi hoje o freela de sexta do bar exemplo, 180', TODAY, '2026-12-18'), ('fiz um freela de 190 no bar exemplo sabado, me pagaram na hora', '2026-12-19', '2026-12-19')]
        for text, day, work in table:
            with self.subTest(text=text):
                proposal = run(text)['proposal']
                self.assertEqual((proposal['kind'], proposal['date'], proposal.get('work_date')), ('payment', day, work))

    def test_receipt_of_an_open_entry_is_matched_and_keeps_the_receipt_day(self):
        state = make_state()
        state['ledger'][1]['work_on'] = '2026-12-20'
        for text in ('recebi 250 do bar exemplo pelo freela que fiz dia 20/12', 'recebi 250 do bar exemplo hoje, do freela do dia 20',
                     'caiu hoje os 250 do bar exemplo do trabalho de domingo', 'recebi hoje os 250 do freela que trabalhei domingo no bar exemplo'):
            with self.subTest(text=text):
                # Com o dia do trabalho, o cartão leva o dia e a confirmação pergunta "É o mesmo trabalho?" (issue #58): "Sim" quita o a receber.
                result = run(text, state)
                self.assertEqual(result['proposal'], {'kind': 'payment', 'source': 'Bar Exemplo', 'amounts': ['250.00'], 'income_category': 'freelance',
                                                      'date': TODAY, 'label': 'Recebimento informado no chat', 'work_date': '2026-12-20'})
                self.assertIn('Já existe R$ 250,00 de Bar Exemplo (a receber) no trabalho de 20/12. Na confirmação, o painel pergunta se é o mesmo trabalho; “Não” registra outro.', result['reply'])
        # Mesmo trabalho com valor diferente: o mesmo cartão; "Sim" na confirmação é um recebimento parcial (decisão do dono, 25/12).
        partial = run('recebi 230 do bar exemplo hoje, do freela do dia 20', state)
        self.assertEqual((partial['proposal']['kind'], partial['proposal']['amounts'], partial['proposal']['work_date']), ('payment', ['230.00'], '2026-12-20'))
        # Sem o dia do trabalho, o valor igual na lista identifica o lançamento: o cartão confirma esse recebimento.
        self.assertEqual(run('recebi 250 do bar exemplo hoje', state)['proposal'], {'kind': 'receive', 'entry_id': 'e-bar-250', 'date': TODAY})
        # Com o dia dito e o lançamento em aberto sem dia do trabalho (o painel não teria como perguntar): também o recebimento dele.
        undated = make_state()
        undated['ledger'][1]['work_on'] = None
        self.assertEqual(run('recebi 250 do bar exemplo pelo trabalho de 20/12', undated)['proposal'], {'kind': 'receive', 'entry_id': 'e-bar-250', 'date': TODAY})
        self.assertIn('Já existe R$ 250,00 de Bar Exemplo (a receber) no trabalho de 20/12.', partial['reply'])
        other = run('recebi 250 do bar exemplo hoje, do freela do dia 21', state)
        self.assertEqual((other['proposal']['kind'], other['proposal']['work_date']), ('payment', '2026-12-21'))
        # ...mas o chat avisa do a-receber de mesmo valor, para a pessoa não duplicar sem perceber.
        self.assertIn('Atenção: há R$ 250,00 a receber de Bar Exemplo (trabalho em 20/12). Se for esse, descarte este cartão', other['reply'])
        self.assertNotIn('Atenção: há', run('recebi 190 do bar exemplo hoje, do freela do dia 21', state)['reply'])

    def test_things_that_did_not_happen_never_become_a_launch(self):
        for text in ('nunca recebi 180 do bar exemplo', 'nem recebi os 180 do bar exemplo', 'o pix de 90 do buffet gama ainda nao foi pago', 'o pix de 90 do buffet gama nao veio',
                     'deveria ter recebido 180 do bar exemplo ontem', 'queria ter recebido 180 do bar exemplo ontem', 'quase recebi 180 do bar exemplo ontem',
                     'sonhei que recebi 2 mil da empresa beta', 'nao vou trabalhar no bar exemplo sexta', 'era pra ter caido 300 do evento alfa ontem'):
            with self.subTest(text=text):
                result = run(text)
                self.assertEqual((result['proposal'], result['draft']), (None, None), result['reply'])
                self.assertIn('ada foi lançado', result['reply'])
        self.assertEqual(run('nunca recebi 180 do bar exemplo')['reply'], 'Nada foi lançado. R$ 180,00 de Bar Exemplo já constam como recebidos em 18/12.')
        self.assertEqual(run('nao recebi os 250 do bar exemplo ainda')['reply'], 'Nada foi lançado. R$ 250,00 de Bar Exemplo continuam a receber, previstos para 05/01.')
        # Trabalho feito e ainda não pago continua sendo um lançamento a receber.
        self.assertEqual(run('fiz um freela de 200 no bar exemplo ontem e nem recebi ainda')['draft']['intent'], 'pending')
        # No meio de um rascunho, a negação não preenche nada.
        held = talk('recebi do bar exemplo ontem', 'nunca recebi 180 do bar exemplo')
        self.assertEqual((held['proposal'], held['draft']['amount'], held['draft']['asked']), (None, None, 'amount'))

    def test_a_negative_comment_does_not_block_a_real_launch(self):
        for text, kind in (('fiz um freela de 250 no bar exemplo ontem, nao foi facil, pagam sexta', 'pending'),
                           ('trabalhei ontem no bar exemplo, 200, nao vai dar pra pagar hoje, pagam sexta', 'pending'),
                           ('recebi 180 do bar exemplo ontem, nao vou mentir', 'payment'), ('recebi 180 do bar exemplo ontem, nunca atrasam', 'payment')):
            with self.subTest(text=text):
                self.assertEqual(run(text)['proposal']['kind'], kind)
        for text in ('o bar exemplo nao vai me pagar os 180', 'o bar exemplo nunca me pagou os 180', 'nunca trabalhei no bar exemplo',
                     'nao vou mais trabalhar no evento alfa sexta', 'o deposito de 90 do buffet gama nao foi feito'):
            with self.subTest(text=text):
                result = run(text)
                self.assertEqual((result['proposal'], result['draft']), (None, None), result['reply'])

    def test_payment_before_the_work_day_is_flagged_on_the_card(self):
        swapped = talk('fiz um freela de 250 no bar exemplo ontem', 'nao foi ontem, foi anteontem')
        self.assertEqual((swapped['proposal']['date'], swapped['proposal']['work_date']), ('2026-12-21', '2026-12-22'))
        self.assertIn('Atenção: o pagamento (21/12) ficou antes do trabalho (22/12). Se estiver trocado, toque em Corrigir.', swapped['reply'])
        self.assertNotIn('ficou antes do dia do trabalho', run('trabalhei hj no bar exemplo, 160, pagam amanha')['reply'])

    def test_more_ways_of_writing_a_launch(self):
        received = ['o bar exemplo pagou 180 ontem', 'o bar exemplo depositou 180 ontem', 'o bar exemplo transferiu 180 ontem', 'recebi 180 do bar exemplo ontem, pode lançar?',
                    'recebi 180 do bar exemplo ontem, lança pra mim?']
        for text in received:
            with self.subTest(text=text):
                proposal = run(text)['proposal']
                self.assertEqual((proposal['kind'], proposal['source'], proposal['amounts'], proposal['date']), ('payment', 'Bar Exemplo', ['180.00'], '2026-12-22'))
        self.assertEqual(other_job(run('acabei de receber 180 do bar exemplo'))['proposal']['date'], TODAY)
        for text in ('lança 180 do bar exemplo ontem', 'registra 180 do bar exemplo ontem', 'anota ai: 180 do bar exemplo ontem'):
            with self.subTest(text=text):
                asked = run(text)
                self.assertIsNone(asked['proposal'])
                self.assertEqual((asked['draft']['source'], asked['draft']['amount'], asked['draft']['missing']), ('Bar Exemplo', '180.00', ['intent']))
                done = interpret('ja recebi', make_state(), asked['draft'])
                self.assertEqual((done['proposal']['kind'], done['proposal']['date']), ('payment', '2026-12-22'))
        later = run('vou receber 180 do bar exemplo amanha')
        self.assertEqual((later['draft']['intent'], later['draft']['date'], later['draft']['asked']), ('pending', '2026-12-24', 'work_date'))
        for text, work in (('amanha tem freela no bar exemplo, 200', '2026-12-24'), ('peguei um freela no bar exemplo pra sexta, 200', '2026-12-25')):
            with self.subTest(text=text):
                proposal = run(text)['proposal']
                self.assertEqual((proposal['kind'], proposal['work_date'], proposal['amounts']), ('scheduled', work, ['200.00']))

    def test_launch_wins_over_help_incentive_and_hypothesis_words(self):
        custo = run('recebi 200 de ajuda de custo da empresa beta ontem')
        self.assertEqual((custo['proposal']['kind'], custo['proposal']['amounts'], custo['proposal']['income_category']), ('payment', ['200.00'], 'salary'))
        for text in ('recebi 180 do bar exemplo ontem, to cansado', 'recebi 180 do bar exemplo ontem, se eu nao me engano'):
            with self.subTest(text=text):
                self.assertEqual(run(text)['proposal']['amounts'], ['180.00'])
        asked = chat_rules.interpret('recebi 180 do bar exemplo ontem, quanto falta agora?', make_state())
        self.assertIn('Pergunte de novo depois de confirmar', asked['reply'])
        both = chat_rules.interpret('não', make_state(), asked['draft'])
        self.assertEqual((both['proposal']['kind'], both['proposal']['date']), ('payment', '2026-12-22'))
        self.assertEqual(run('se eu receber 500 do bar exemplo bato a meta?')['intent'], 'simulate')
        for text in ('me ajuda a planejar janeiro', 'recebi uma proposta de 3000 da Firma Beta, vale a pena?'):
            with self.subTest(text=text):
                self.assertEqual((run(text)['understood'], run(text)['proposal'], run(text)['draft']), (False, None, None))

    def test_launch_with_clock_times_is_not_a_shift(self):
        pending_job = run('fiz um freela de 250 no Bar Exemplo dia 20/12, entrei 18h e saí 23h, pagam dia 05/01')
        self.assertEqual((pending_job['proposal']['kind'], pending_job['proposal']['amounts'], pending_job['proposal']['work_date'], pending_job['proposal']['date']),
                         ('pending', ['250.00'], '2026-12-20', '2027-01-05'))
        yesterday = run('trabalhei no Bar Exemplo ontem, cheguei 18h, 250 reais, pagam dia 05/01')
        self.assertEqual((yesterday['proposal']['kind'], yesterday['proposal']['work_date']), ('pending', '2026-12-22'))
        receipt = run('recebi 300 do Bar Exemplo hoje, caiu 14:30 quando saí do banco')
        self.assertEqual((receipt['proposal']['kind'], receipt['proposal']['amounts']), ('payment', ['300.00']))
        hourly = make_state()
        hourly['workplaces'][0].update(mode='hourly', amount_cents=3000)  # turno só para cliente por hora
        self.assertEqual(run('cheguei no bar exemplo 18h', hourly)['proposal']['kind'], 'start')  # o turno de hoje continua igual
        self.assertEqual(run('trabalhei hoje no Bar Exemplo, entrei 18h', hourly)['proposal'], {'kind': 'start', 'date': TODAY, 'start_time': '18:00', 'workplace_id': 'bar-exemplo'})
        self.assertEqual((run('trabalhei hoje, entrei 18h')['proposal'], run('trabalhei hoje, entrei 18h')['intent']), (None, 'shift_start'))

    def test_ticket_lines_without_a_shift_explain_what_to_do(self):
        result = run('152,00\n98,50\n210')
        self.assertEqual((result['intent'], result['proposal'], result['understood']), ('tickets', None, True))
        self.assertIn('Registre a chegada antes', result['reply'])

    def test_lone_number_is_left_to_the_ai_when_there_is_one(self):
        result = run('250')
        self.assertEqual((result['understood'], result['proposal'], result['draft']), (False, None, None))
        self.assertIn('Recebi só um número', result['reply'])


class ReviewDraftTest(unittest.TestCase):
    """Achados da revisão: rascunho aberto e nome da empresa."""

    def test_another_kind_of_launch_replaces_the_open_draft(self):
        booked = talk('recebi 180 ontem', 'agendar 300 para 10/01')
        self.assertEqual((booked['draft']['intent'], booked['draft']['amount'], booked['draft']['prep_date'], booked['draft']['date']), ('scheduled', '300.00', '2027-01-10', None))
        self.assertIn('Deixei de lado o lançamento anterior', booked['reply'])
        done = talk('recebi 180 ontem', 'agendar 300 para 10/01', 'Empresa Fictícia', 'projeto', *NEW_TERMS)
        self.assertEqual((done['proposal']['kind'], done['proposal']['date'], done['proposal']['amounts']), ('scheduled', '2027-01-10', ['300.00']))
        short = talk('recebi 180 ontem', 'agendar 300')
        self.assertEqual((short['draft']['intent'], short['draft']['amount'], short['draft']['date']), ('scheduled', '300.00', None))
        same_kind = talk('recebi 180 ontem', 'recebi 190')  # mesma situação e sem empresa: é só a correção do valor
        self.assertEqual((same_kind['draft']['intent'], same_kind['draft']['amount'], same_kind['draft']['date']), ('received', '190.00', '2026-12-22'))
        worked = talk('recebi 180 ontem', 'fiz um freela de 250 dia 20/12, pagam dia 05/01', 'bar exemplo')
        self.assertEqual((worked['proposal']['kind'], worked['proposal']['amounts'], worked['proposal']['work_date'], worked['proposal']['date']),
                         ('pending', ['250.00'], '2026-12-20', '2027-01-05'))

    def test_launch_for_another_company_opens_a_new_draft(self):
        result = talk('fiz um extra de 150 no buffet gama sabado, ainda nao recebi', 'trabalhei ontem no evento alfa')
        self.assertIsNone(result['proposal'])
        self.assertEqual((result['draft']['source'], result['draft']['amount'], result['draft']['work_date'], result['draft']['asked']), ('Evento Alfa', None, '2026-12-22', 'amount'))
        fixed = talk('fiz um extra de 150 no buffet gama sabado, ainda nao recebi', 'foi no evento alfa', 'sexta')
        self.assertEqual((fixed['proposal']['source'], fixed['proposal']['amounts']), ('Evento Alfa', ['150.00']))  # correção sem verbo continua no mesmo rascunho

    def test_small_talk_and_sentences_are_not_company_names(self):
        for answer in ('fiz um freela ontem', 'pode ser', 'espera', 'calma ai', 'tanto faz', 'trabalhei la'):
            with self.subTest(answer=answer):
                result = talk('recebi 180 ontem', answer)
                self.assertIsNone(result['proposal'])
                self.assertIsNone(result['draft']['source'])
                self.assertIn('De qual empresa?', result['reply'])

    def test_company_names_with_numbers_or_only_common_words(self):
        studio = run('recebi 180 do Studio 54 ontem')
        self.assertEqual((studio['draft']['source'], studio['draft']['amount'], studio['draft']['asked']), ('Studio 54', '180.00', 'category'))
        answered = talk('recebi 180 ontem', 'Studio 54')
        self.assertEqual((answered['draft']['source'], answered['draft']['amount'], answered['draft']['asked']), ('Studio 54', '180.00', 'category'))
        self.assertEqual(talk('recebi 180 ontem', 'evento alfa 300')['proposal']['amounts'], ['300.00'])  # empresa conhecida + número continua sendo valor
        casa = run('recebi 300 da Casa Nova ontem')
        self.assertEqual((casa['draft']['source'], casa['draft']['asked']), ('Casa Nova', 'category'))
        done = talk('recebi 300 ontem', 'Casa Nova', 'freelance', *NEW_TERMS)
        self.assertEqual((done['proposal']['source'], done['proposal']['amounts']), ('Casa Nova', ['300.00']))
        self.assertEqual(run('recebi 180 do buffet ontem')['draft']['missing'], ['source'])  # uma palavra genérica sozinha não é nome

    def test_words_inside_a_new_company_name_do_not_decide_type_or_dates(self):
        named = run('recebi 300 do Restaurante Extra ontem')  # "Extra" é nome, não tipo de renda nem dia de trabalho
        self.assertIsNone(named['proposal'])
        self.assertEqual((named['draft']['source'], named['draft']['category'], named['draft']['date'], named['draft']['work_date'], named['draft']['asked']),
                         ('Restaurante Extra', None, '2026-12-22', None, 'category'))
        answered = talk('recebi 300 ontem', 'Restaurante Extra')
        self.assertEqual((answered['proposal'], answered['draft']['source'], answered['draft']['asked']), (None, 'Restaurante Extra', 'category'))
        self.assertEqual(run('recebi 300 do Bar do Freela ontem')['draft']['asked'], 'category')
        said = talk('fiz um extra de 200 no Restaurante Extra ontem, pagam sexta', *NEW_TERMS)  # o tipo dito fora do nome continua valendo
        self.assertEqual((said['proposal']['kind'], said['proposal']['income_category'], said['proposal']['work_date'], said['proposal']['date']),
                         ('pending', 'freelance', '2026-12-22', '2026-12-25'))

    def test_already_paid_answer_turns_the_draft_into_a_receipt(self):
        for answer in ('ja recebi', 'ja pagaram', 'ja caiu', 'recebi'):
            with self.subTest(answer=answer):
                result = talk('fiz um extra de 150 no buffet gama sabado, ainda nao recebi', answer)
                self.assertEqual((result['proposal']['kind'], result['proposal']['amounts'], result['proposal']['date'], result['proposal']['work_date']),
                                 ('payment', ['150.00'], TODAY, '2026-12-19'))
        yesterday = talk('fiz um extra de 150 no buffet gama sabado, ainda nao recebi', 'ja recebi ontem')
        self.assertEqual(yesterday['proposal']['date'], '2026-12-22')
        # "recebi 200" respondendo "Qual o valor?" de um trabalho a receber: mesmo lançamento, agora como recebimento.
        valued = talk('trabalhei no bar exemplo ontem', 'recebi 200')
        self.assertEqual((valued['proposal']['kind'], valued['proposal']['source'], valued['proposal']['amounts'], valued['proposal']['date'], valued['proposal']['work_date']),
                         ('payment', 'Bar Exemplo', ['200.00'], TODAY, '2026-12-22'))
        self.assertNotIn('Deixei de lado', valued['reply'])
        asked = chat_rules.interpret('recebi 200 do evento alfa hoje', make_state(), talk('trabalhei no bar exemplo ontem')['draft'])
        self.assertIn('Deixei de lado', asked['reply'])  # outra empresa: outro lançamento (o chat pergunta do trabalho em aberto dela)
        elsewhere = chat_rules.interpret('não', make_state(), asked['draft'])
        self.assertEqual((elsewhere['proposal']['source'], elsewhere['proposal'].get('work_date')), ('Evento Alfa', None))

    def test_income_type_is_asked_when_there_is_no_active_history(self):
        state = make_state()
        state['ledger'].insert(0, row('e-lambda', 'Hotel Lambda', 200000, 'cancelled', 'salary', received_on='2026-12-01'))
        asked = run('recebi 180 do Hotel Lambda ontem', state)
        self.assertIsNone(asked['proposal'])
        self.assertEqual(asked['draft']['missing'], ['category'])
        self.assertEqual(asked['reply'], 'Sem lançamento ativo de “Hotel Lambda” para saber o tipo de renda. O último, cancelado, era salário. É Salário, Projeto ou Freelance?')
        self.assertEqual(interpret('salário', state, asked['draft'])['proposal']['income_category'], 'salary')
        agenda_only = make_state()
        agenda_only['schedule'].append({'id': 'ag-9', 'revision': 0, 'date': '2026-12-29', 'place': 'Salão Kappa', 'state': 'confirmed', 'workplace_id': None})
        self.assertEqual(run('recebi 180 do salão kappa ontem', agenda_only)['draft']['missing'], ['category'])

    def test_weak_hints_never_decide_the_income_type_of_a_new_company(self):
        table = [('recebi adiantamento de 300 do Buffet Lima ontem', 'Parece salário.'), ('recebi a segunda parcela de 500 do Buffet Lima hoje', 'Parece projeto.'),
                 ('recebi 200 do Buffet Lima ontem, vale lembrar que foi em dinheiro', None)]
        for text, hint in table:
            with self.subTest(text=text):
                result = run(text)
                if result['draft']['missing'] == ['approx']:
                    # Rei 3 (D9, S2): "Buffet Lima" parece "Buffet Gama" (2 letras trocadas num nome de 10): o Rei pergunta antes; "Empresa
                    # nova" segue com o nome digitado, e a dica fraca continua sem decidir o tipo.
                    self.assertIn('Você quis dizer Buffet Gama?', result['reply'])
                    self.assertIsNone(result['proposal'])
                    result = interpret('empresa nova', make_state(), result['draft'])
                self.assertIsNone(result['proposal'])
                self.assertEqual(result['draft']['missing'], ['category'])
                self.assertIn('É Salário, Projeto ou Freelance?', result['reply'])
                self.assertEqual('Parece' in result['reply'], bool(hint))
                if hint:
                    self.assertIn(hint, result['reply'])
        self.assertEqual(run('recebi 300 de horas extras da Empresa Beta ontem')['proposal']['income_category'], 'salary')  # histórico vence "extras"

    def test_agenda_placeholder_is_not_a_company(self):
        state = make_state()
        state['schedule'].append({'id': 'ag-2', 'revision': 0, 'date': '2026-12-29', 'place': 'Local a definir', 'state': 'possible', 'workplace_id': None})
        for text in ('recebi 300 de um local ontem', 'fiz um freela de 250 num local novo dia 20/12, pagam dia 05/01'):
            with self.subTest(text=text):
                result = run(text, state)
                self.assertIsNone(result['proposal'])
                self.assertEqual((result['draft']['source'], result['draft']['asked']), (None, 'source'))


class ReviewDuplicateTest(unittest.TestCase):
    """Achados da revisão: o mesmo trabalho ou o mesmo cartão duas vezes."""

    def test_job_already_scheduled_or_pending_is_not_launched_again(self):
        # Issue #58 (decisão de 25/12): com o dia do trabalho, o chat não decide sozinho. O cartão segue com o aviso do que já existe e a
        # confirmação pergunta "É o mesmo trabalho?" (o servidor recusa sem a resposta; ver test_chat_flow).
        scheduled_twin = run('trabalhei no evento alfa dia 25/12 por 280, pagam dia 28/12')
        self.assertEqual((scheduled_twin['intent'], scheduled_twin['proposal']['work_date'], scheduled_twin['draft']), ('register_scheduled', '2026-12-25', None))
        self.assertIn('Já existe R$ 280,00 de Evento Alfa (programado) no trabalho de 25/12. Na confirmação, o painel pergunta se é o mesmo trabalho; “Não” registra outro.', scheduled_twin['reply'])
        again = run('agendar freela de 300 no evento alfa sexta')
        self.assertEqual((again['intent'], again['proposal']['amounts']), ('register_scheduled', ['300.00']))
        self.assertIn('Já existe R$ 280,00 de Evento Alfa (programado)', again['reply'])
        pending_twin = run('fiz um freela de 250 no bar exemplo dia 13/12, pagam dia 05/01')
        self.assertEqual((pending_twin['intent'], pending_twin['proposal']['work_date']), ('register_pending', '2026-12-13'))
        self.assertIn('Já existe R$ 250,00 de Bar Exemplo (a receber) no trabalho de 13/12.', pending_twin['reply'])
        salary = make_state()
        salary['ledger'].insert(0, row('e-beta-next', 'Empresa Beta', 280000, 'scheduled', 'salary', due_on='2027-01-05'))
        self.assertEqual(run('agendar 2.800 da empresa beta para 05/01', salary)['intent'], 'register_duplicate')
        self.assertEqual(run('agendar 2.800 da empresa beta para 05/02', salary)['proposal']['kind'], 'scheduled')
        other_day = run('fiz um freela de 250 no bar exemplo dia 14/12, pagam dia 05/01')
        self.assertEqual(other_day['proposal']['kind'], 'pending')

    def test_job_paid_before_and_awaiting_the_shift_is_not_launched_again(self):
        state = make_state()
        state['ledger'].insert(0, row('e-pago', 'Bar Exemplo', 20000, 'received', 'freelance', received_on='2026-12-19', work_on='2026-12-20'))
        state['schedule'].append({'id': 'ag-pago', 'revision': 1, 'date': '2026-12-20', 'place': 'Bar Exemplo', 'state': 'worked',
                                  'workplace_id': 'bar-exemplo', 'entry_id': 'e-pago', 'awaiting_shift': True})
        for text in ('trabalhei no bar exemplo dia 20/12 por 200, pagam dia 05/01', 'recebi 200 do bar exemplo hoje pelo freela do dia 20/12'):
            with self.subTest(text=text):
                # Issue #58: o chat não decide sozinho. O cartão leva o dia do trabalho e avisa o recebido; a confirmação pergunta.
                result = run(text, state)
                self.assertEqual((result['proposal']['work_date'], result['draft']), ('2026-12-20', None))
                self.assertIn('Já existe R$ 200,00 de Bar Exemplo (recebido) no trabalho de 20/12. Na confirmação, o painel pergunta se é o mesmo trabalho; “Não” registra outro.', result['reply'])
                self.assertNotIn('turno', result['reply'])
                # Lançamento ligado a essa agenda com outro dia de trabalho (editado depois): o servidor não perguntaria; o chat recusa.
                moved = copy.deepcopy(state)
                moved['ledger'][0]['work_on'] = '2026-12-21'
                refused = run(text, moved)
                self.assertEqual((refused['intent'], refused['proposal']), ('register_duplicate', None))
                self.assertEqual(refused['reply'], 'O trabalho de 20/12 da agenda de Bar Exemplo já tem lançamento (R$ 200,00, recebido, com o trabalho em 21/12). '
                                                   'Com dias diferentes não dá para perguntar se é o mesmo trabalho; não criei outro. '
                                                   'Mesmo trabalho: corrija o dia em Registros. Outro: use “Registrar freelance”.')
        # Outro dia, outra empresa e agenda que já teve o turno (awaiting_shift falso) seguem o caminho normal.
        self.assertEqual(run('trabalhei no bar exemplo dia 21/12 por 200, pagam dia 05/01', state)['proposal']['kind'], 'pending')
        self.assertEqual(run('trabalhei no evento alfa dia 20/12 por 200, pagam dia 05/01', state)['proposal']['kind'], 'pending')
        state['schedule'][-1]['awaiting_shift'] = False
        self.assertEqual(run('trabalhei no bar exemplo dia 20/12 por 200, pagam dia 05/01', state)['proposal']['kind'], 'pending')

    def test_counter_with_only_fixed_clients_says_there_is_no_shift(self):
        # Revisão da issue #45: com clientes cadastrados, todos de valor fixo, "entrei 18h10" não manda cadastrar cliente.
        asked = run('entrei 18h10')
        self.assertEqual((asked['proposal'], asked['draft']), (None, None))
        self.assertTrue(asked['reply'].startswith('Seus clientes são de valor fixo: sem turno'), asked['reply'])

    def test_payment_before_a_fixed_job_does_not_mention_the_shift(self):
        # Revisão da issue #45: o aviso do pagamento antecipado só fala em turno para trabalho por hora.
        state = make_state()
        state['schedule'].append({'id': 'ag-futuro', 'revision': 1, 'date': '2026-12-28', 'place': 'Bar Exemplo', 'state': 'confirmed', 'workplace_id': 'bar-exemplo'})
        text = 'recebi 120 do bar exemplo hoje pelo freela do dia 28/12'
        reply = run(text, state)['reply']
        self.assertIn('Fica ligado ao trabalho de 28/12 da agenda, como pago antes.', reply)
        self.assertNotIn('turno', reply)
        state['workplaces'][0].update(mode='hourly', amount_cents=3000)
        self.assertIn('como pago antes. No dia, inicie o turno pela agenda.', run(text, state)['reply'])
        # Lançado por hora (pay_mode) mas o cliente virou valor fixo: sem turno pela agenda, sem falar em turno.
        state['workplaces'][0].update(mode='fixed', amount_cents=0)
        state['schedule'][-1]['pay_mode'] = 'hourly'
        self.assertNotIn('turno', run(text, state)['reply'])

    def test_same_card_is_not_created_twice(self):
        state = make_state()
        state['pending_proposals'] = [{'id': 'p1', 'kind': 'payment', 'source': 'Bar Exemplo', 'amounts': ['180.00'], 'date': '2026-12-22',
                                       'income_category': 'freelance', 'status': 'pending', 'revision': 0}]
        twice = run('recebi 180 do bar exemplo ontem', state)
        self.assertEqual((twice['intent'], twice['proposal'], twice['draft']), ('register_duplicate', None, None))
        self.assertIn('Já existe um cartão aberto para esse recebimento', twice['reply'])
        self.assertEqual(run('recebi 190 do bar exemplo ontem', state)['proposal']['amounts'], ['190.00'])
        self.assertEqual(run('recebi 180 do bar exemplo hoje', state)['proposal']['date'], TODAY)
        state['pending_proposals'] = [{'id': 'p2', 'kind': 'receive', 'entry_id': 'e-bar-250', 'date': TODAY, 'status': 'pending', 'revision': 0}]
        self.assertEqual(run('recebi 250 do bar exemplo hoje', state)['intent'], 'register_duplicate')
        state['pending_proposals'] = [{'id': 'p3', 'kind': 'scheduled', 'source': 'Empresa Beta', 'amounts': ['300,00'], 'date': '2027-01-10', 'status': 'pending'}]
        self.assertEqual(run('agendar 300 da Empresa Beta para 10/01', state)['intent'], 'register_duplicate')

    def test_identical_receipt_already_in_the_ledger_is_flagged(self):
        result = run('recebi 180 do bar exemplo sexta')
        self.assertEqual(result['proposal']['date'], '2026-12-18')
        self.assertIn('Atenção: já há um recebimento igual em 18/12. Confirme só se for outro pagamento.', result['reply'])


class ReviewCancelTest(unittest.TestCase):
    """Achados da revisão: qual lançamento o pedido de cancelamento aponta."""

    def test_company_without_records_never_falls_back_to_the_latest_entry(self):
        for text in ('cancela o último freela que fiz na Padoca Azul', 'cancela o último lançamento com a Padoca Azul', 'cancela o lançamento que fiz pra Padoca Azul',
                     'apaga o que lancei da Padoca Azul', 'cancela o último lançamento da Padoca Azul'):
            with self.subTest(text=text):
                result = run(text)
                self.assertEqual((result['proposal'], result['draft']), (None, None))
                self.assertEqual(result['reply'], 'Não encontrei lançamentos de “Padoca Azul”. Nada foi alterado.')

    def test_generic_word_points_to_the_only_company_with_that_word(self):
        for text, entry in (('cancela o ultimo lançamento do buffet', 'e-gama-90'),
                            ('cancela o último lançamento do restaurante', 'e-delta-220'), ('cancela o ultimo lançamento da agencia', 'e-sigma-1200')):
            with self.subTest(text=text):
                self.assertEqual(run(text)['proposal']['entry_id'], entry)
        self.assertEqual(run('cancela o último lançamento do evento')['draft']['candidates'], ['e-alfa-280', 'e-alfa-300', 'e-seed'])
        two = make_state()
        two['ledger'].append(row('e-bar-central', 'Bar Central', 1000, 'received', received_on='2026-12-01'))
        asked = run('cancela o ultimo lançamento do bar', two)
        self.assertIsNone(asked['proposal'])
        self.assertEqual(asked['reply'], 'De qual empresa: Bar Central ou Bar Exemplo? Escreva de novo com o nome. Nada foi alterado.')

    def test_status_month_and_position_filters(self):
        self.assertEqual(run('cancela o ultimo agendamento')['proposal']['entry_id'], 'e-alfa-280')
        self.assertEqual(run('cancela o ultimo a receber')['proposal']['entry_id'], 'e-bar-250')
        self.assertEqual(run('cancela o lançamento de outubro do evento alfa')['proposal']['entry_id'], 'e-seed')
        for text in ('cancela o penultimo lançamento', 'cancela o primeiro lançamento', 'cancela os 2 ultimos lançamentos'):
            with self.subTest(text=text):
                listed = run(text)
                self.assertEqual((listed['intent'], listed['proposal']), ('cancel_pick', None))
                self.assertEqual(listed['draft']['candidates'][:2], ['e-bar-180', 'e-bar-250'])
                self.assertIn('Cancelo um lançamento por vez', listed['reply'])
                self.assertEqual(interpret('2', make_state(), listed['draft'])['proposal']['entry_id'], 'e-bar-250')

    def test_vague_period_lists_the_entries_instead_of_picking_the_latest(self):
        listed = run('cancela o lançamento da semana passada')
        self.assertEqual((listed['intent'], listed['proposal']), ('cancel_pick', None))
        self.assertIn('Preciso do dia exato para achar esse lançamento.', listed['reply'])
        self.assertEqual(interpret('4', make_state(), listed['draft'])['proposal']['entry_id'], 'e-gama-90')
        one_company = run('cancela o lançamento do mes passado do evento alfa')
        self.assertEqual(one_company['draft']['candidates'], ['e-alfa-280', 'e-alfa-300', 'e-seed'])
        self.assertEqual(run('cancela o lançamento da semana passada do restaurante delta')['proposal']['entry_id'], 'e-delta-220')  # só há um: vai direto
        self.assertEqual(run('cancela o lançamento de ontem')['proposal']['entry_id'], 'e-gama-90')  # dia exato continua filtrando

    def test_mentioning_a_cancellation_is_not_asking_for_one(self):
        self.assertEqual(run('quero que o ultimo lançamento seja cancelado')['draft']['candidates'][0], 'e-bar-180')
        for text in ('nao quero cancelar o ultimo lançamento', 'nao cancela o ultimo lançamento', 'posso cancelar um lançamento?', 'o bar exemplo cancelou comigo',
                     'o evento alfa foi cancelado'):
            with self.subTest(text=text):
                result = run(text)
                self.assertEqual((result['proposal'], result['draft']), (None, None), result['reply'])
        self.assertEqual(run('nao quero cancelar o ultimo lançamento')['reply'], 'Certo, nada foi cancelado.')
        self.assertIn('Escreva “cancela o último lançamento”', run('posso cancelar um lançamento?')['reply'])
        self.assertIn('Nada foi alterado', run('o bar exemplo cancelou comigo')['reply'])
        self.assertEqual(run('posso cancelar o ultimo lançamento?')['intent'], 'cancel_pick')  # pedido educado continua sendo pedido

    def test_latest_follows_the_order_of_creation_even_after_a_later_action_on_an_older_entry(self):
        state = make_state()
        for entry in state['ledger']:
            entry['changed_at'] = entry['created_at']
        # O a-receber antigo foi confirmado como recebido agora: a lista continua na ordem de criação, e a pessoa escolhe.
        state['ledger'][1].update(status='received', received_on=TODAY, revision=1, changed_at='2026-12-23T09:00:00-03:00')
        asked = run('cancela o ultimo lancamento', state)
        self.assertEqual((asked['intent'], asked['proposal']), ('cancel_pick', None))
        self.assertEqual(asked['draft']['candidates'], ['e-bar-180', 'e-bar-250', 'e-alfa-280'])
        picked = interpret('2', state, asked['draft'])
        self.assertEqual(picked['proposal']['entry_id'], 'e-bar-250')
        self.assertIn('cancelar tira o lançamento inteiro, não só a última alteração', picked['reply'])
        self.assertLessEqual(len(picked['reply']), 400)
        confirm = run('cancela', state)
        self.assertEqual(interpret('sim', state, confirm['draft'])['intent'], 'cancel_pick')

    def test_stale_cancel_card_gets_a_fresh_one(self):
        state = make_state()
        state['ledger'][0]['revision'] = 1
        state['pending_proposals'] = [{'id': 'p1', 'kind': 'cancel_entry', 'entry_id': 'e-bar-180', 'entry_revision': 0, 'status': 'pending'}]
        result = talk('cancela o ultimo lançamento do bar exemplo', '1', state=state)
        self.assertEqual((result['proposal']['entry_id'], result['proposal']['entry_revision']), ('e-bar-180', 1))
        self.assertIn('O cartão antigo desse lançamento ficou desatualizado: descarte-o.', result['reply'])
        state['pending_proposals'][0]['entry_revision'] = 1
        self.assertIn('Já existe um cartão de cancelamento aberto', talk('cancela o ultimo lançamento do bar exemplo', '1', state=state)['reply'])


class ReviewQueryTest(unittest.TestCase):
    """Achados da revisão: consultas que respondiam outra coisa."""

    def test_what_is_still_owed_is_not_the_goal_gap(self):
        self.assertEqual(run('quanto falta receber do bar exemplo?')['reply'], 'A receber de Bar Exemplo: R$ 250,00 em 1 lançamento.\n05/01 · Bar Exemplo · R$ 250,00')
        self.assertEqual(run('quanto falta o bar exemplo me pagar?')['intent'], 'q_receivable')
        for text in ('quanto falta receber?', 'quanto falta pra eu receber tudo?'):
            with self.subTest(text=text):
                self.assertIn('A receber: R$ 530,00 em 2 lançamentos.', run(text)['reply'])
        self.assertEqual(run('quanto falta?')['intent'], 'q_month_gap')

    def test_both_goals_in_the_same_question(self):
        reply = run('quanto falta pra meta do mês e pra meta geral?')['reply']
        self.assertIn('Meta de dezembro (só freelances): R$ 3.000,00.', reply)
        self.assertIn('Meta geral: faltam R$ 25.010,00 só com o recebido', reply)  # D12 (Rei 3)
        self.assertEqual(run('quanto falta pra meta geral')['intent'], 'q_goal_gap')

    def test_goal_days_count_today_like_the_panel(self):
        self.assertIn('Restam 9 dias.', run('quanto falta pra meta geral')['reply'])
        self.assertIn('Restam 9 dias:', run('quanto falta pra bater a meta do mes?')['reply'])
        last_day = make_state()
        last_day.update(date='2026-12-31', goal_days_remaining=0)
        self.assertIn('Restam 1 dia.', run('quanto falta pra meta geral', last_day)['reply'])

    def test_periods_written_in_other_ways(self):
        table = [('quanto recebi entre 01/12 e 15/12', 'Você recebeu R$ 2.800,00 de 01/12 a 15/12 (2 lançamentos).'),
                 ('quanto recebi do dia 1 ao dia 15', 'Você recebeu R$ 2.800,00 de 01/12 a 15/12 (2 lançamentos).'),
                 ('quanto recebi de 1 a 15 de dezembro', 'Você recebeu R$ 2.800,00 de 01/12 a 15/12 (2 lançamentos).'),
                 ('quanto recebi desde segunda', 'Você recebeu R$ 90,00 desde 21/12 (1 lançamento).'),
                 ('quanto recebi no ano passado', 'Você recebeu R$ 0,00 em 2025 (0 lançamentos).'),
                 ('quanto recebi ano passado', 'Você recebeu R$ 0,00 em 2025 (0 lançamentos).'),
                 ('quanto recebi em 2026', 'Você recebeu R$ 4.990,00 em 2026 (7 lançamentos).'),
                 ('quanto recebi nos ultimos 7 dias', 'Você recebeu R$ 270,00 nos últimos 7 dias, de 17/12 a 23/12 (2 lançamentos).'),
                 ('quanto recebi de 20/12 a 05/01', 'Você recebeu R$ 90,00 de 20/12 a 23/12 (até hoje) (1 lançamento).'),
                 ('quanto fiz em novembro e dezembro', 'Você recebeu R$ 4.490,00 de novembro a dezembro (6 lançamentos).'),
                 ('quanto recebi desde outubro', 'Você recebeu R$ 4.990,00 desde outubro (7 lançamentos).')]
        for text, expected in table:
            with self.subTest(text=text):
                self.assertIn(expected, run(text)['reply'])
        unknown = run('quanto recebi por semana?')
        self.assertEqual(unknown['intent'], 'q_received')
        self.assertIn('Não entendi o período.', unknown['reply'])
        self.assertNotIn('R$', unknown['reply'])

    def test_singular_questions_and_who_owes_what(self):
        self.assertEqual(run('qual o proximo trabalho?')['reply'], 'Próximos trabalhos:\nsex 25/12 · Evento Alfa · R$ 280,00')
        self.assertEqual(run('qual meu proximo freela')['intent'], 'q_upcoming')
        self.assertEqual(run('qual foi o ultimo lançamento?')['reply'], 'Último lançamento: 18/12 · Bar Exemplo · R$ 180,00 · recebido')
        self.assertEqual(run('qual foi meu ultimo recebimento')['reply'], 'Último recebimento: 22/12 · Buffet Gama · R$ 90,00 · recebido')
        self.assertIn('05/01 · Bar Exemplo · R$ 250,00', run('quando o bar exemplo vai me pagar')['reply'])
        self.assertEqual(run('o bar exemplo me deve 180?')['reply'], 'Não: R$ 180,00 de Bar Exemplo já constam como recebidos em 18/12.')
        self.assertEqual(run('o bar exemplo me deve 250?')['reply'], 'Sim: R$ 250,00 de Bar Exemplo estão a receber, previstos para 05/01.')
        for text in ('qual o proximo trabalho?', 'qual foi o ultimo lançamento?', 'quando o bar exemplo vai me pagar', 'o bar exemplo me deve 180?'):
            with self.subTest(text=text):
                self.assertEqual((run(text)['proposal'], run(text)['draft']), (None, None))

    def test_simulation_with_salary_or_project_does_not_touch_the_month(self):
        reply = run('suponha que eu receba 900 da empresa beta')['reply']
        self.assertEqual(reply, 'Simulação (nada lançado): com mais R$ 900,00 de salário, faltariam R$ 24.110,00 na meta geral só com o '
                                'recebido (R$ 23.830,00 contando o programado). A meta do mês só conta freelance e continuaria com R$ 2.430,00 '
                                'faltando só com o recebido (R$ 2.150,00 contando o programado).')  # D12 (Rei 3)
        self.assertIn('(R$ 1.650,00 contando o programado)', run('se eu receber 500 do bar exemplo bato a meta?')['reply'])




class GuidedTermsChangeTest(unittest.TestCase):
    """Issue #45: o passo a passo sempre pergunta "Valor fixo ou por hora?"; trocar a forma do cliente cadastrado vai no cartão."""

    def test_registered_fixed_client_answering_by_the_hour_changes_the_client_with_the_card(self):
        asked = talk(START, 'Freelance', 'Bar Exemplo')
        self.assertEqual(labels(asked), ['Valor fixo por trabalho', 'Por hora'])  # a forma do cadastro vem primeiro
        rate = talk(START, 'Freelance', 'Bar Exemplo', 'Por hora')
        self.assertEqual((rate['reply'], rate['draft']['step']), ('Qual o valor por hora?', 'rate'))
        hours = talk(START, 'Freelance', 'Bar Exemplo', 'Por hora', '30', 'Trabalho feito, vão me pagar')
        self.assertEqual(hours['reply'], 'Quantas horas, a R$ 30,00 por hora? Como 3:30 ou 3,5, ou o valor com R$.')
        done = talk(START, 'Freelance', 'Bar Exemplo', 'Por hora', '30', 'Trabalho feito, vão me pagar', '3', 'Ontem', 'Amanhã', 'Sem descrição')
        # 3h × R$ 30,00 = R$ 90,00; a forma do Bar Exemplo muda junto, na confirmação.
        self.assertEqual(done['proposal'], {'kind': 'pending', 'source': 'Bar Exemplo', 'amounts': ['90.00'], 'income_category': 'freelance', 'date': '2026-12-24',
                                            'label': 'Freelance a receber', 'work_date': '2026-12-22', 'guided': True, 'workplace_id': 'bar-exemplo', 'hours': '3:00',
                                            'workplace_change': {'id': 'bar-exemplo', 'mode': 'hourly', 'amount': '30.00', 'expected': {'mode': 'fixed', 'amount_cents': 0}}})
        self.assertEqual(done['reply'], 'Resumo: Freelance a receber · Bar Exemplo · R$ 90,00 (3h00) · trabalho em 22/12 · pagamento previsto para 24/12 · '
                                        'muda a forma de pagamento de Bar Exemplo para por hora (R$ 30,00/h) daqui em diante.')

    def test_same_form_keeps_the_client_and_the_hourly_rate_comes_as_a_button(self):
        same = talk(START, 'Freelance', 'Bar Exemplo', 'Valor fixo por trabalho', 'Já recebi', '180', 'Ontem', 'Sem descrição')
        self.assertNotIn('workplace_change', same['proposal'])
        state = make_state()
        state['workplaces'].append({'id': 'p-hora', 'name': 'Cliente Exemplo', 'mode': 'hourly', 'amount_cents': 8000, 'commission_divisor': None, 'category': 'project'})
        asked = talk(START, 'Projeto', 'Cliente Exemplo', state=state)
        self.assertEqual(labels(asked), ['Por hora', 'Valor fixo por entrega'])
        rate = talk(START, 'Projeto', 'Cliente Exemplo', 'Por hora', state=state)
        self.assertEqual((rate['reply'], labels(rate)), ('Qual o valor por hora?', ['R$ 80,00']))
        kept = talk(START, 'Projeto', 'Cliente Exemplo', 'Por hora', 'R$ 80,00', 'Trabalho feito, vão me pagar', '2', 'Amanhã', 'Sem descrição', state=state)
        self.assertNotIn('workplace_change', kept['proposal'])
        self.assertEqual((kept['proposal']['hours'], kept['proposal']['amounts']), ('2:00', ['160.00']))
        # Outro valor da hora também muda o cadastro, junto com o lançamento: 2h × R$ 90 = R$ 180.
        raised = talk(START, 'Projeto', 'Cliente Exemplo', 'Por hora', '90', 'Trabalho feito, vão me pagar', '2', 'Amanhã', 'Sem descrição', state=state)
        self.assertEqual((raised['proposal']['amounts'], raised['proposal']['workplace_change']['amount']), (['180.00'], '90.00'))
        self.assertIn('muda a forma de pagamento de Cliente Exemplo para por hora (R$ 90,00/h) daqui em diante', raised['reply'])


class ShortTextsIssue46Test(unittest.TestCase):
    """Issue #46: textos mais curtos sem perder valor, data, local, situação e próximo passo, e sem citar IA."""

    def test_browse_without_owner_name_has_no_dangling_comma(self):
        state = make_state()
        state['owner'] = ''
        reply = run('só vim conferir', state)['reply']
        self.assertEqual(reply, 'Valeu por conferir! Para registrar algo, é só abrir o chat.')
        self.assertNotIn(', !', reply)

    def test_cancel_texts_stay_as_in_main(self):
        """Decisão do dono (#46): os textos do fluxo de cancelamento ficam iguais aos da 3.7.0, inclusive a variante "sem data"."""
        listed = run('cancela o último a receber')
        self.assertTrue(listed['reply'].startswith('Encontrei: Bar Exemplo · R$ 250,00 · previsto para 05/01. Para cancelar, confirme no cartão. '
                                                   'O registro continua no histórico.'), listed['reply'])
        state = make_state()
        for r in state['ledger']:
            if r['id'] == 'e-bar-250':
                r['due_on'] = None
        undated = run('cancela o último a receber', state)
        self.assertEqual(undated['proposal']['entry_id'], 'e-bar-250')
        self.assertTrue(undated['reply'].startswith('Encontrei: Bar Exemplo · R$ 250,00 · sem data. Para cancelar, confirme no cartão. '
                                                    'O registro continua no histórico.'), undated['reply'])
        source = open(chat_rules.__file__, encoding='utf-8').read()
        for text in ('"O turno deste trabalho está aberto. Encerre o turno antes; se o trabalho não aconteceu, encerre e desfaça o encerramento "\n'
                     '                       "ou cancele o lançamento. Nada foi alterado."',
                     '"Já existe um cartão de cancelamento aberto para esse lançamento. Confirme ou toque em Manter."',
                     '"Esse valor consta como recebido. Ao cancelar (o dinheiro não entrou), ele volta a receber deste trabalho, com a mesma previsão."',
                     '"Esse valor consta como recebido; ao cancelar, ele sai das metas."',
                     '"O cartão antigo desse lançamento ficou desatualizado: descarte-o."',
                     '"Ele foi alterado depois de criado: cancelar tira o lançamento inteiro, não só a última alteração."'):
            self.assertIn(text, source)
        root = chat_rules.__file__.rsplit('/', 1)[0]
        operations = open(root + '/operations.py', encoding='utf-8').read()
        self.assertEqual(operations.count("'O turno deste trabalho está aberto. Encerre o turno antes; se o trabalho não aconteceu, encerre e desfaça "
                                          "o encerramento ou cancele o lançamento. Nada foi alterado.'"), 2)
        assistant = open(root + '/static/assistant.js', encoding='utf-8').read()
        self.assertIn("'Nada muda até você confirmar. O histórico é preservado.'", assistant)

    def test_day_opening_keeps_the_greeting_the_numbers_and_the_question(self):
        opening = chat_rules.day_opening(make_state(), 15)
        lines = opening['reply'].split('\n')
        self.assertEqual(lines[0], 'Boa tarde, Pessoa fictícia!')
        self.assertRegex(lines[1], r'R\$ [\d.]+,\d\d recebidos de R\$ 3\.000,00')
        self.assertEqual(lines[-1], 'Vamos fazer algum registro hoje ou veio só conferir?')

    def test_no_rule_reply_mentions_ai(self):
        for text in ('oi', 'ajuda', 'blablabla qualquer coisa', 'só vim conferir', 'quanto falta?'):
            with self.subTest(text=text):
                self.assertNotRegex(run(text)['reply'], r'\bIA\b|OpenAI')


class ReiProgressIssue88Test(unittest.TestCase):
    """#88: o bom dia, o "quanto falta?" e o incentivo contam só o recebido. O previsto vem numa frase à parte e nunca vira
    "garantido", "no bolso", "coberta" ou "bateu". Correção de número exibido, nos três pontos que usam a linha de progresso."""
    PROMISES = re.compile(r'garantid|bateu|coberta|no bolso|batida', re.I)

    def lines(self, state):
        """Linha de progresso de cada ponto de chamada: bom dia e incentivo (inteiros) e, com meta do mês, a linha de incentivo
        que o "quanto falta?" acrescenta (sem meta do mês, ele não a usa)."""
        found = {'bom dia': chat_rules.day_opening(state, 9)['reply'], 'incentivo': run('como to indo?', state)['reply']}
        if state.get('monthly_target_cents'):
            # A função do "quanto falta?" do mês (sem a linha da meta geral, para a linha de incentivo caber no limite).
            gap, extra = chat_rules._q_month_gap(state), chat_rules._incentive_line(state)
            self.assertIn(extra, gap)
            found['quanto falta'] = extra
        return found

    def states(self, received, pending, target):
        monthly = make_state()
        monthly.update(monthly_target_cents=target, monthly_received_cents=received, monthly_pending_cents=pending, monthly_gap_cents=None)
        general = make_state()
        general.update(monthly_target_cents=None, monthly_gap_cents=None, goal_cents=target, received_cents=received, pending_cents=pending,
                       mapped_cents=received + pending, gap_cents=max(0, target - received - pending), cash_gap_cents=max(0, target - received))
        return {'mensal': monthly, 'geral': general}

    def test_nothing_received_and_everything_forecast_promises_nothing(self):
        for kind, state in self.states(0, 100000, 100000).items():
            for point, text in self.lines(state).items():
                with self.subTest(kind=kind, point=point):
                    self.assertNotRegex(text, self.PROMISES)
            with self.subTest(kind=kind, point='bom dia, previsto à parte'):
                self.assertIn('R$ 1.000,00 a receber.', self.lines(state)['bom dia'])

    def test_received_600_forecast_500_target_1000_says_400_missing(self):
        # 60% já recebido: "no bolso" vale aqui ("Mais da metade já está no bolso: 60%"); o previsto nunca vira promessa. A
        # variante da frase depende do dia e da contagem de lançamentos, então os dias 23 e 24 cobrem as duas.
        promises = re.compile(r'garantid|bateu|coberta|batida', re.I)
        for day in ('2026-12-23', '2026-12-24'):
            for kind, state in self.states(60000, 50000, 100000).items():
                state['date'] = day
                for point, text in self.lines(state).items():
                    with self.subTest(day=day, kind=kind, point=point):
                        self.assertIn('faltam r$ 400,00', text.lower())
                        self.assertNotRegex(text, promises)
                        self.assertNotIn('1.100', text)  # recebido + previsto nunca aparece como progresso
                with self.subTest(day=day, kind=kind, point='previsto à parte'):
                    self.assertIn('R$ 500,00 a receber.', self.lines(state)['bom dia'])
        self.assertEqual({chat_rules._incentive_line(dict(self.states(60000, 50000, 100000)['mensal'], date=d)).split(':')[0]
                          for d in ('2026-12-23', '2026-12-24')}, {'Passou da metade', 'Mais da metade já está no bolso'})

    def test_good_morning_says_no_bolso_only_with_the_goal_received(self):
        for kind, state in self.states(100000, 20000, 100000).items():
            with self.subTest(kind=kind):
                line = chat_rules._rei_progress_line(state)
                self.assertIn('batida: R$ 1.000,00 no bolso', line)
                self.assertIn('R$ 200,00 a receber.', line)
        for kind, state in self.states(99999, 1, 100000).items():
            with self.subTest(kind=kind, quase=True):
                self.assertNotRegex(chat_rules._rei_progress_line(state), self.PROMISES)

    def test_good_morning_uses_the_monthly_goal_and_falls_back_to_the_general(self):
        state = make_state()
        self.assertTrue(chat_rules._rei_progress_line(state).startswith('Meta de dezembro: R$ 570,00 recebidos de R$ 3.000,00.'))
        state.update(monthly_target_cents=None)
        self.assertTrue(chat_rules._rei_progress_line(state).startswith('Meta geral: R$ 4.990,00 recebidos de R$ 30.000,00.'))
        state.update(goal_cents=0)
        self.assertEqual(chat_rules._rei_progress_line(state), 'Defina uma meta no painel e eu acompanho com você.')

    def test_good_morning_never_reads_the_forecast_gaps(self):
        state = make_state()
        state.update(monthly_gap_cents=1, gap_cents=1, mapped_cents=999999999)
        self.assertEqual(chat_rules._rei_progress_line(state), chat_rules._rei_progress_line(make_state()))


class NeutralLanguageIssue88Test(unittest.TestCase):
    """#88: as respostas do chat não tratam quem usa por gênero. As listas de palavras de entrada (``.split()``) e as
    expressões regulares, que reconhecem o que a pessoa escreve, ficam de fora."""

    def test_reply_strings_have_no_gendered_words_for_the_user(self):
        import ast
        with open(chat_rules.__file__, encoding='utf-8') as source:
            tree = ast.parse(source.read())
        skip = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ('compile', 'split'):
                skip.update(id(n) for n in ast.walk(node))
        pattern = re.compile(r'\b(obrigad[oa]s?|bem-vind[oa]s?|pront[oa]s?|cansad[oa]s?|animad[oa]s?)\b', re.I)
        found = [(n.lineno, n.value[:60]) for n in ast.walk(tree)
                 if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in skip and pattern.search(n.value)]
        self.assertEqual(found, [])


if __name__ == '__main__':
    unittest.main()
