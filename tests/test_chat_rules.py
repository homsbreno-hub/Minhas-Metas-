"""Chat por regras (issue #24): interpretador puro, sem banco, sem relógio e sem IA.

Dados fictícios. A data de referência é 2026-12-23, uma quarta-feira.
"""
import copy
import re
import unittest

import chat_rules
from chat_rules import interpret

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
    (31, 'agendar 1.500,00 do projeto da Empresa Beta para 20/01/2027', 'register_scheduled', scheduled('1500.00', 'Empresa Beta', '2027-01-20', None, 'project'), None),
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
    (41, 'fechei um projeto de 4 mil com a Empresa Beta, pagam dia 15/01', 'register_incomplete', None, ['done']),
    (42, 'entrou a segunda parcela do projeto da agencia sigma 750,00 ontem', 'register_received', payment('750.00', 'Agencia Sigma', '2026-12-22', 'project'), None),
    (43, 'agendar parcela de 900 do projeto Agencia Sigma pra 28/12', 'register_scheduled', scheduled('900.00', 'Agencia Sigma', '2026-12-28', None, 'project'), None),
    # F. Cancelamento
    (44, 'cancela o ultimo lancamento', 'cancel', cancel('e-bar-180'), None),
    (45, 'gostaria de cancelar a última ação lançada no trabalho Bar Exemplo', 'cancel', cancel('e-bar-180'), None),
    (46, 'gostaria de cancelar a ultima acao lancada, no trabalho evento alfa', 'cancel', cancel('e-alfa-280'), None),
    (47, 'lancei errado, desfaz o ultimo', 'cancel', cancel('e-bar-180'), None),
    (48, 'apaga o lançamento do buffet gama de ontem', 'cancel', cancel('e-gama-90'), None),
    (49, 'cancelar ultimo lançamento da Empresa Beta', 'cancel', cancel('e-beta-2500'), None),
    (50, 'quero cancelar o que acabei de lançar', 'cancel', cancel('e-bar-180'), None),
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
    (93, 'quero lançar um trabalho', 'register_incomplete', None, ['source', 'amount', 'intent']),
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
    (126, 'entrei 18h10', 'shift_start', {'kind': 'start', 'date': TODAY, 'start_time': '18:10', 'workplace_id': None}, None),
    (127, 'cheguei no bar exemplo 18h', 'shift_start', {'kind': 'start', 'date': TODAY, 'start_time': '18:00', 'workplace_id': 'bar-exemplo'}, None),
    (128, 'começando o turno agora', 'shift_start', None, None),
    (129, 'sai 02h30', 'shift_close', {'kind': 'close', 'date': TODAY, 'end_time': '02:30'}, None),
    (130, 'encerrei o turno', 'shift_close', None, None),
    (131, 'entrei as 19:00 e sai 01:15', 'shift_start', {'kind': 'start', 'date': TODAY, 'start_time': '19:00'}, None),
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
                    if intent != 'cancel_confirm':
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
                self.assertIn('Considerei a data de hoje (23/12)', result['reply'])
        completed = talk('recebi 200', 'evento alfa')
        self.assertEqual(completed['proposal']['date'], TODAY)
        self.assertIn('Considerei a data de hoje', completed['reply'])

    def test_new_source_asks_the_income_type_and_remembers_the_rest(self):
        result = run('Recebi 400 da Casa de Shows Omega ontem')
        self.assertIn('Salário, Projeto ou Freelance', result['reply'])
        self.assertIn('Casa de Shows Omega', result['reply'])
        draft = result['draft']
        self.assertEqual((draft['source'], draft['source_known'], draft['amount'], draft['date']), ('Casa de Shows Omega', False, '400.00', '2026-12-22'))
        for answer, category in (('freelance', 'freelance'), ('salario', 'salary'), ('projeto', 'project'), ('Freela', 'freelance')):
            with self.subTest(answer=answer):
                done = interpret(answer, make_state(), draft)
                self.assertEqual(done['proposal'], {'kind': 'payment', 'source': 'Casa de Shows Omega', 'amounts': ['400.00'],
                                                    'income_category': category, 'date': '2026-12-22', 'label': 'Recebimento informado no chat'})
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
        self.assertIn('Usei Empresa Beta, a única origem com salário', result['reply'])
        state = make_state()
        state['ledger'].insert(0, row('e-outra', 'Empresa Kappa', 300000, 'received', 'salary', received_on='2026-12-01'))
        asked = run('caiu meu salario de 2.500 hoje', state)
        self.assertIsNone(asked['proposal'])
        self.assertEqual(asked['draft']['asked'], 'source')

    def test_receipt_matching_one_open_entry_confirms_it_instead_of_duplicating(self):
        result = run('recebi 250 do bar exemplo hoje')
        self.assertEqual(result['proposal'], {'kind': 'receive', 'entry_id': 'e-bar-250', 'date': TODAY})
        self.assertIn('sem duplicar a receita', result['reply'])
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
                self.assertEqual(run(text)['proposal']['amounts'], [amount])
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
        self.assertIn('Coloquei o pagamento para o dia do trabalho (26/12)', result['reply'])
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
        result = run('fechei um projeto de 4 mil com a Empresa Beta, pagam dia 15/01')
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
        both = talk('recebi 200', 'foi 180, no evento alfa')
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
        self.assertEqual(interpret('freela', make_state(), new['draft'])['proposal']['source'], 'Padaria Zeta')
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
        self.assertLess(len(repr(draft)), 600)

    def test_free_launch_asks_company_value_and_situation(self):
        first = run('quero lançar um trabalho')
        self.assertEqual(first['reply'], 'De qual empresa?')
        second = interpret('Bar Exemplo', make_state(), first['draft'])
        self.assertIn('Qual o valor?', second['reply'])
        third = interpret('200', make_state(), second['draft'])
        self.assertIn('Você já recebeu, vai receber depois ou é um trabalho agendado?', third['reply'])
        done = interpret('ja recebi', make_state(), third['draft'])
        self.assertEqual((done['proposal']['kind'], done['proposal']['amounts'], done['proposal']['source']), ('payment', ['200.00'], 'Bar Exemplo'))


class CancelTest(unittest.TestCase):
    def test_card_identifies_the_entry_and_never_carries_editable_values(self):
        result = run('cancela o ultimo lancamento')
        self.assertEqual(result['proposal'], {'kind': 'cancel_entry', 'entry_id': 'e-bar-180', 'entry_revision': 0, 'source': 'Bar Exemplo',
                                              'amount_cents': 18000, 'entry_date': '2026-12-18'})
        self.assertIn('Bar Exemplo · R$ 180,00 · recebido em 18/12', result['reply'])
        self.assertIn('ao cancelar, ele sai das metas', result['reply'])
        planned = run('cancelar ultimo lançamento do evento alfa')
        self.assertIn('previsto para 28/12', planned['reply'])
        self.assertNotIn('sai das metas', planned['reply'])

    def test_user_wording_from_the_issue(self):
        for text in ('gostaria de cancelar a última açao lançada, no trabalho Bar Exemplo', 'Gostaria de cancelar a última ação lançada no trabalho bar exemplo.'):
            with self.subTest(text=text):
                self.assertEqual(run(text)['proposal']['entry_id'], 'e-bar-180')

    def test_company_named_in_the_request_but_absent_from_the_records_cancels_nothing(self):
        for text in ('gostaria de cancelar a última açao lançada, no trabalho Padaria Zeta....', 'cancela o lançamento da Padaria Zeta',
                     'gostaria de cancelar a ultima acao lancada no trabalho Padaria Zeta'):
            with self.subTest(text=text):
                result = run(text)
                self.assertIsNone(result['proposal'])
                self.assertEqual(result['reply'], 'Não encontrei lançamentos de “Padaria Zeta”. Nada foi alterado.')

    def test_short_requests(self):
        self.assertEqual(run('cancela o de 180')['proposal']['entry_id'], 'e-bar-180')
        self.assertEqual(run('desfazer último lançamento')['proposal']['entry_id'], 'e-bar-180')
        self.assertEqual(run('quero cancelar')['intent'], 'cancel_confirm')
        self.assertIn('Cancelo um lançamento por vez', run('apaga tudo')['reply'])

    def test_latest_skips_imported_and_cancelled_rows(self):
        state = make_state()
        state['ledger'] = [row('e-imp', 'Evento Alfa', 70000, 'received', received_on='2026-12-01', key='seed:1'),
                           row('e-x', 'Buffet Gama', 5000, 'cancelled', received_on='2026-12-21')] + state['ledger']
        self.assertEqual(run('cancela o ultimo lancamento', state)['proposal']['entry_id'], 'e-bar-180')
        self.assertEqual(run('cancela o ultimo lancamento do evento alfa', state)['proposal']['entry_id'], 'e-imp')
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
        self.assertEqual(interpret('sim', make_state(), asked['draft'])['proposal']['entry_id'], 'e-bar-180')
        kept = interpret('não', make_state(), asked['draft'])
        self.assertEqual((kept['proposal'], kept['draft']), (None, None))

    def test_open_cancel_card_is_not_duplicated(self):
        state = make_state()
        state['pending_proposals'] = [{'id': 'p1', 'kind': 'cancel_entry', 'entry_id': 'e-bar-180', 'entry_revision': 0, 'status': 'pending'}]
        result = run('cancela o ultimo lancamento', state)
        self.assertIsNone(result['proposal'])
        self.assertIn('Já existe um cartão de cancelamento aberto', result['reply'])

    def test_help_about_cancelling_never_opens_a_card(self):
        for text in ('como cancelo um lançamento?', 'apaga todos os lançamentos', 'por exemplo: cancela o ultimo lancamento'):
            with self.subTest(text=text):
                self.assertIsNone(run(text)['proposal'])

    def test_cancel_keeps_an_open_launch_draft(self):
        draft = run('recebi do bar exemplo ontem')['draft']
        result = interpret('cancela o ultimo lancamento', make_state(), draft)
        self.assertEqual(result['proposal']['kind'], 'cancel_entry')
        self.assertEqual(result['draft']['asked'], 'amount')


class QueryTest(unittest.TestCase):
    def test_month_gap(self):
        reply = run('quanto falta pra bater a meta do mes?')['reply']
        for piece in ('Meta de dezembro (só freelances): R$ 3.000,00.', 'Recebido R$ 570,00 · programado R$ 280,00.',
                      'Faltam R$ 2.150,00 contando o programado, ou R$ 2.430,00 só com o recebido.', 'Restam 9 dias: R$ 238,89 por dia.'):
            self.assertIn(piece, reply)
        both = run('quanto falta?')['reply']
        self.assertIn('Meta de dezembro', both)
        self.assertIn('Meta geral: faltam R$ 24.730,00 contando o programado (R$ 25.010,00 só com o recebido), até 31/12/2026.', both)

    def test_month_without_target_or_already_covered(self):
        state = make_state()
        state.update(monthly_target_cents=None, monthly_gap_cents=None)
        self.assertIn('Dezembro ainda não tem meta mensal. Você recebeu R$ 570,00 em freelances e tem R$ 280,00 programados.', run('qto falta esse mes', state)['reply'])
        covered = make_state()
        covered.update(monthly_target_cents=80000, monthly_gap_cents=0)
        self.assertIn('Meta do mês coberta pelo recebido e programado.', run('qto falta esse mes', covered)['reply'])

    def test_goal_gap(self):
        reply = run('quanto falta pra meta geral')['reply']
        self.assertIn('Meta geral de R$ 30.000,00 até 31/12/2026: recebido R$ 4.990,00, programado R$ 280,00.', reply)
        self.assertIn('Faltam R$ 24.730,00 contando o programado, ou R$ 25.010,00 só com o recebido.', reply)
        self.assertIn('Restam 9 dias.', reply)  # contando hoje, como o painel

    def test_received_by_period_and_company(self):
        table = [('quanto recebi em dezembro?', 'Você recebeu R$ 3.070,00 em dezembro (4 lançamentos).'),
                 ('quanto ja fiz esse mes?', 'Freelances, que contam na meta do mês: R$ 570,00.'),
                 ('quanto recebi em novembro', 'Você recebeu R$ 1.420,00 em novembro (2 lançamentos).'),
                 ('quanto recebi em outubro', 'Você recebeu R$ 500,00 em outubro (1 lançamento).'),
                 ('quanto ganhei essa semana', 'Você recebeu R$ 90,00 nesta semana, de 21/12 a 23/12 (1 lançamento).'),
                 ('quanto recebi ontem', 'Você recebeu R$ 90,00 ontem, 22/12 (1 lançamento).'),
                 ('quanto recebi de 01/12 a 15/12?', 'Você recebeu R$ 2.800,00 de 01/12 a 15/12 (2 lançamentos).'),
                 ('quanto recebi do Bar Exemplo?', 'De Bar Exemplo você recebeu R$ 180,00 no total (1 lançamento), sendo R$ 180,00 em dezembro.'),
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
        self.assertNotIn('contando o programado', reply)

    def test_cancelled_rows_never_count_and_inexact_imports_are_flagged(self):
        self.assertNotIn('150,00', run('quanto recebi do buffet gama?')['reply'])
        self.assertIn('De Buffet Gama você recebeu R$ 90,00 no total', run('quanto recebi do buffet gama?')['reply'])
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
                         'Simulação, nada foi lançado: com mais R$ 500,00, faltariam R$ 1.650,00 no mês e R$ 24.230,00 na meta geral.')
        self.assertIn('com mais R$ 600,00', run('e se eu fizer mais 3 freelas de 200?')['reply'])
        self.assertIn('Com mais R$ 3.000,00 você cobre a meta do mês', run('e se eu receber 3 mil?')['reply'])
        self.assertEqual(run('quanto preciso ganhar por dia pra chegar em 5 mil?')['reply'],
                         'Simulação, nada foi lançado: para chegar em R$ 5.000,00 em dezembro faltam R$ 4.430,00 só com o recebido. Restam 9 dias: R$ 492,23 por dia.')


class IncentiveTest(unittest.TestCase):
    def test_uses_real_progress_and_last_receipt(self):
        reply = run('como to indo?')['reply']
        self.assertEqual(reply, 'Você já garantiu 28% da meta: R$ 850,00 de R$ 3.000,00. Faltam R$ 2.150,00 em 9 dias.\n'
                                'Seu último recebimento foi R$ 90,00 de Buffet Gama em 22/12.')

    def test_same_data_same_message_and_variant_changes_only_with_the_data(self):
        self.assertEqual(run('me da uma força ai')['reply'], run('me da uma força ai')['reply'])
        other = make_state()
        other['ledger'].append(row('e-extra', 'Buffet Gama', 1000, 'received', received_on='2026-09-01'))
        self.assertIn('Um quarto do caminho já ficou para trás', run('me da uma força ai', other)['reply'])
        next_day = make_state()
        next_day['date'] = '2026-12-24'
        self.assertIn('Um quarto do caminho já ficou para trás', run('me da uma força ai', next_day)['reply'])

    def test_each_progress_band_has_its_own_message(self):
        openings = {0: 'Todo mês começa do zero.', 30: 'Você já garantiu 30% da meta', 60: 'Passou da metade', 90: 'Está perto: 90% da meta', 120: 'Meta coberta'}
        for pct, opening in openings.items():
            with self.subTest(pct=pct):
                state = make_state()
                state.update(monthly_received_cents=3000 * pct, monthly_pending_cents=0, monthly_gap_cents=max(0, 300000 - 3000 * pct))
                self.assertIn(opening, run('preciso de motivacao hj', state)['reply'])

    def test_without_monthly_target_talks_about_the_general_goal(self):
        state = make_state()
        state.update(monthly_target_cents=None, monthly_gap_cents=None)
        reply = run('to desanimado', state)['reply']
        self.assertIn('Toda meta começa do zero. Você tem R$ 5.270,00 de R$ 30.000,00; faltam R$ 24.730,00 em 9 dias, R$ 2.747,78 por dia.', reply)


class ShiftAndTicketsTest(unittest.TestCase):
    def test_shift_needs_a_written_time(self):
        self.assertIn('Que horas você entrou?', run('começando o turno agora')['reply'])
        self.assertIn('Que horas você saiu?', run('encerrei o turno')['reply'])
        both = run('entrei as 19:00 e sai 01:15')
        self.assertIn('Depois de confirmar, envie a saída.', both['reply'])
        self.assertNotIn('workplace_id', run('entrei 18h10')['proposal'])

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


class ContractTest(unittest.TestCase):
    def everything(self):
        texts = [case[1] for case in CASES] + FALSE_POSITIVES + REVIEW_PHRASES + ['', '   ', '…', 'quanto falta?', 'recebi 250 do bar exemplo hoje', 'a' * 5000,
                                                                '💰💰💰', 'recebi\x00180', 'RECEBI 180 DO BAR EXEMPLO ONTEM', 'recebi 180 do <b>bar</b> ontem']
        drafts = [None, run('recebi 180 ontem')['draft'], run('recebi do bar exemplo ontem')['draft'], run('agendar freela no bar exemplo')['draft'],
                  run('recebi 180 do bar exemplo amanha')['draft'], run('quero lançar um trabalho')['draft'], run('cancela')['draft'],
                  run('fechei um projeto de 4 mil com a Empresa Beta, pagam dia 15/01')['draft'], run('fiz um extra de 150 no buffet gama sabado, ainda nao recebi')['draft'],
                  run('agendar 300 da Padaria Zeta para 10/01')['draft'], run('trabalhei sabado e domingo no bar exemplo, 150 cada, pagam sexta')['draft'],
                  run('lança 180 do bar exemplo ontem')['draft'], run('cancela o penultimo lançamento')['draft']]
        for text in texts:
            for draft in drafts:
                for state in (make_state(), with_shift(make_state())):
                    yield text, draft, state

    def test_invariants_hold_for_every_message_draft_and_state(self):
        for text, draft, state in self.everything():
            with self.subTest(text=text[:60], draft=(draft or {}).get('asked'), shift=bool(state['active_shift'])):
                before_state, before_draft = copy.deepcopy(state), copy.deepcopy(draft)
                result = chat_rules._interpret(text, state, draft)  # sem a rede de segurança: nenhuma exceção pode acontecer
                self.assertEqual(result, interpret(text, state, draft))
                self.assertEqual((state, draft), (before_state, before_draft))
                self.assertEqual(set(result), {'reply', 'proposal', 'draft', 'understood', 'intent'})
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
        done = interpret('freelance', empty, result['draft'])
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
                 ('recebi 100 do projeto do bar exemplo hoje', 'project'), ('recebi o salario de 100 do bar exemplo hoje', 'salary'),
                 ('recebi um freela de 100 da empresa beta hoje', 'freelance'), ('recebi a parcela de 100 da empresa beta hoje', 'salary')]
        for text, category in table:
            with self.subTest(text=text):
                self.assertEqual(run(text)['proposal']['income_category'], category)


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
                self.assertEqual(run(text)['proposal']['amounts'], [amount])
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
                self.assertIn('Qual o valor total do lançamento?', result['reply'])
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
                self.assertEqual(run(text, state)['proposal'], {'kind': 'receive', 'entry_id': 'e-bar-250', 'date': TODAY})
        # O a-receber é de outro dia de trabalho: não é o mesmo serviço, então vira um recebimento novo.
        partial = run('recebi 230 do bar exemplo hoje, do freela do dia 20', state)  # mesmo trabalho, valor diferente do combinado
        self.assertEqual(partial['proposal'], {'kind': 'receive', 'entry_id': 'e-bar-250', 'date': TODAY, 'amounts': ['230.00']})
        self.assertIn('Esse trabalho estava lançado com R$ 250,00; o recebimento fica com R$ 230,00.', partial['reply'])
        other = run('recebi 250 do bar exemplo hoje, do freela do dia 21', state)
        self.assertEqual((other['proposal']['kind'], other['proposal']['work_date']), ('payment', '2026-12-21'))

    def test_things_that_did_not_happen_never_become_a_launch(self):
        for text in ('nunca recebi 180 do bar exemplo', 'nem recebi os 180 do bar exemplo', 'o pix de 90 do buffet gama ainda nao foi pago', 'o pix de 90 do buffet gama nao veio',
                     'deveria ter recebido 180 do bar exemplo ontem', 'queria ter recebido 180 do bar exemplo ontem', 'quase recebi 180 do bar exemplo ontem',
                     'sonhei que recebi 2 mil da empresa beta', 'nao vou trabalhar no bar exemplo sexta', 'era pra ter caido 300 do evento alfa ontem'):
            with self.subTest(text=text):
                result = run(text)
                self.assertEqual((result['proposal'], result['draft']), (None, None), result['reply'])
                self.assertIn('ada foi lançado', result['reply'])
        self.assertEqual(run('nunca recebi 180 do bar exemplo')['reply'], 'Nada foi lançado. Nos registros, R$ 180,00 de Bar Exemplo constam como recebidos em 18/12.')
        self.assertEqual(run('nao recebi os 250 do bar exemplo ainda')['reply'], 'Nada foi lançado. R$ 250,00 de Bar Exemplo continuam a receber, previstos para 05/01.')
        # Trabalho feito e ainda não pago continua sendo um lançamento a receber.
        self.assertEqual(run('fiz um freela de 200 no bar exemplo ontem e nem recebi ainda')['draft']['intent'], 'pending')
        # No meio de um rascunho, a negação não preenche nada.
        held = talk('recebi do bar exemplo ontem', 'nunca recebi 180 do bar exemplo')
        self.assertEqual((held['proposal'], held['draft']['amount'], held['draft']['asked']), (None, None, 'amount'))

    def test_more_ways_of_writing_a_launch(self):
        received = ['o bar exemplo pagou 180 ontem', 'o bar exemplo depositou 180 ontem', 'o bar exemplo transferiu 180 ontem', 'recebi 180 do bar exemplo ontem, pode lançar?',
                    'recebi 180 do bar exemplo ontem, lança pra mim?']
        for text in received:
            with self.subTest(text=text):
                proposal = run(text)['proposal']
                self.assertEqual((proposal['kind'], proposal['source'], proposal['amounts'], proposal['date']), ('payment', 'Bar Exemplo', ['180.00'], '2026-12-22'))
        self.assertEqual(run('acabei de receber 180 do bar exemplo')['proposal']['date'], TODAY)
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
        both = run('recebi 180 do bar exemplo ontem, quanto falta agora?')
        self.assertEqual((both['proposal']['kind'], both['proposal']['date']), ('payment', '2026-12-22'))
        self.assertIn('Faça a pergunta de novo depois de confirmar', both['reply'])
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
        self.assertEqual(run('cheguei no bar exemplo 18h')['proposal']['kind'], 'start')  # o turno de hoje continua igual
        self.assertEqual(run('trabalhei hoje, entrei 18h')['proposal'], {'kind': 'start', 'date': TODAY, 'start_time': '18:00'})

    def test_ticket_lines_without_a_shift_explain_what_to_do(self):
        result = run('152,00\n98,50\n210')
        self.assertEqual((result['intent'], result['proposal'], result['understood']), ('tickets', None, True))
        self.assertIn('Registre a chegada primeiro', result['reply'])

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
        done = talk('recebi 180 ontem', 'agendar 300 para 10/01', 'Empresa Fictícia', 'projeto')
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
        done = talk('recebi 300 ontem', 'Casa Nova', 'freelance')
        self.assertEqual((done['proposal']['source'], done['proposal']['amounts']), ('Casa Nova', ['300.00']))
        self.assertEqual(run('recebi 180 do buffet ontem')['draft']['missing'], ['source'])  # uma palavra genérica sozinha não é nome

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
        elsewhere = talk('trabalhei no bar exemplo ontem', 'recebi 200 do evento alfa hoje')
        self.assertEqual((elsewhere['proposal']['source'], elsewhere['proposal'].get('work_date')), ('Evento Alfa', None))  # outra empresa: outro lançamento
        self.assertIn('Deixei de lado', elsewhere['reply'])

    def test_income_type_is_asked_when_there_is_no_active_history(self):
        state = make_state()
        state['ledger'].insert(0, row('e-lambda', 'Hotel Lambda', 200000, 'cancelled', 'salary', received_on='2026-12-01'))
        asked = run('recebi 180 do Hotel Lambda ontem', state)
        self.assertIsNone(asked['proposal'])
        self.assertEqual(asked['draft']['missing'], ['category'])
        self.assertEqual(asked['reply'], 'Não tenho lançamento ativo de “Hotel Lambda” para saber o tipo de renda. O último, cancelado, era salário. Esse valor é Salário, Projeto ou Freelance?')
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
                self.assertIsNone(result['proposal'])
                self.assertEqual(result['draft']['missing'], ['category'])
                self.assertIn('Esse valor é Salário, Projeto ou Freelance?', result['reply'])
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
        scheduled_twin = run('trabalhei no evento alfa dia 25/12 por 280, pagam dia 28/12')
        self.assertEqual((scheduled_twin['intent'], scheduled_twin['proposal'], scheduled_twin['draft']), ('register_duplicate', None, None))
        self.assertIn('Esse trabalho já está agendado: Evento Alfa · R$ 280,00 · trabalho em 25/12 · pagamento em 28/12. Não criei outro', scheduled_twin['reply'])
        again = run('agendar freela de 300 no evento alfa sexta')
        self.assertEqual((again['intent'], again['proposal']), ('register_duplicate', None))
        pending_twin = run('fiz um freela de 250 no bar exemplo dia 13/12, pagam dia 05/01')
        self.assertEqual((pending_twin['intent'], pending_twin['proposal']), ('register_duplicate', None))
        self.assertIn('já está lançado como a receber', pending_twin['reply'])
        salary = make_state()
        salary['ledger'].insert(0, row('e-beta-next', 'Empresa Beta', 280000, 'scheduled', 'salary', due_on='2027-01-05'))
        self.assertEqual(run('agendar 2.800 da empresa beta para 05/01', salary)['intent'], 'register_duplicate')
        self.assertEqual(run('agendar 2.800 da empresa beta para 05/02', salary)['proposal']['kind'], 'scheduled')
        other_day = run('fiz um freela de 250 no bar exemplo dia 14/12, pagam dia 05/01')
        self.assertEqual(other_day['proposal']['kind'], 'pending')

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
        self.assertIn('Atenção: já existe um recebimento igual em 18/12. Confirme só se for outro pagamento.', result['reply'])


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
        for text, entry in (('cancela o último lançamento do evento', 'e-alfa-280'), ('cancela o ultimo lançamento do buffet', 'e-gama-90'),
                            ('cancela o último lançamento do restaurante', 'e-delta-220'), ('cancela o ultimo lançamento da agencia', 'e-sigma-1200')):
            with self.subTest(text=text):
                self.assertEqual(run(text)['proposal']['entry_id'], entry)
        two = make_state()
        two['ledger'].append(row('e-bar-central', 'Bar Central', 1000, 'received', received_on='2026-12-01'))
        asked = run('cancela o ultimo lançamento do bar', two)
        self.assertIsNone(asked['proposal'])
        self.assertEqual(asked['reply'], 'De qual empresa: Bar Central ou Bar Exemplo? Escreva o pedido de novo com o nome. Nada foi alterado.')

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

    def test_mentioning_a_cancellation_is_not_asking_for_one(self):
        self.assertEqual(run('quero que o ultimo lançamento seja cancelado')['proposal']['entry_id'], 'e-bar-180')
        for text in ('nao quero cancelar o ultimo lançamento', 'nao cancela o ultimo lançamento', 'posso cancelar um lançamento?', 'o bar exemplo cancelou comigo',
                     'o evento alfa foi cancelado'):
            with self.subTest(text=text):
                result = run(text)
                self.assertEqual((result['proposal'], result['draft']), (None, None), result['reply'])
        self.assertEqual(run('nao quero cancelar o ultimo lançamento')['reply'], 'Certo, nada foi cancelado.')
        self.assertIn('Escreva “cancela o último lançamento”', run('posso cancelar um lançamento?')['reply'])
        self.assertIn('Nada foi alterado', run('o bar exemplo cancelou comigo')['reply'])
        self.assertEqual(run('posso cancelar o ultimo lançamento?')['proposal']['entry_id'], 'e-bar-180')  # pedido educado continua sendo pedido

    def test_latest_means_the_last_action_and_asks_when_it_is_not_the_last_created(self):
        state = make_state()
        for entry in state['ledger']:
            entry['changed_at'] = entry['created_at']
        plain = run('cancela o ultimo lancamento', state)
        self.assertEqual(plain['proposal']['entry_id'], 'e-bar-180')
        self.assertNotIn('alterado depois', plain['reply'])
        # O a-receber antigo foi confirmado como recebido agora: a última ação é nele, não no último lançamento criado.
        state['ledger'][1].update(status='received', received_on=TODAY, revision=1, changed_at='2026-12-23T09:00:00-03:00')
        asked = run('cancela o ultimo lancamento', state)
        self.assertEqual((asked['intent'], asked['proposal']), ('cancel_pick', None))
        self.assertEqual(asked['draft']['candidates'], ['e-bar-250', 'e-bar-180'])
        self.assertIn('Sua última ação foi em um lançamento antigo, e o último criado é outro:', asked['reply'])
        picked = interpret('1', state, asked['draft'])
        self.assertEqual(picked['proposal']['entry_id'], 'e-bar-250')
        self.assertIn('cancelar tira o lançamento inteiro, não só a última alteração', picked['reply'])
        confirm = run('cancela', state)
        self.assertEqual(interpret('sim', state, confirm['draft'])['intent'], 'cancel_pick')
        # Quando a última ação foi no último criado, o cartão avisa que o cancelamento tira o lançamento inteiro.
        state['ledger'][0].update(revision=1, changed_at='2026-12-23T10:00:00-03:00')
        whole = run('cancela o ultimo lancamento', state)
        self.assertEqual(whole['proposal']['entry_id'], 'e-bar-180')
        self.assertIn('cancelar tira o lançamento inteiro, não só a última alteração', whole['reply'])
        self.assertLessEqual(len(whole['reply']), 400)

    def test_stale_cancel_card_gets_a_fresh_one(self):
        state = make_state()
        state['ledger'][0]['revision'] = 1
        state['pending_proposals'] = [{'id': 'p1', 'kind': 'cancel_entry', 'entry_id': 'e-bar-180', 'entry_revision': 0, 'status': 'pending'}]
        result = run('cancela o ultimo lançamento do bar exemplo', state)
        self.assertEqual((result['proposal']['entry_id'], result['proposal']['entry_revision']), ('e-bar-180', 1))
        self.assertIn('O cartão antigo desse lançamento ficou desatualizado: descarte-o.', result['reply'])
        state['pending_proposals'][0]['entry_revision'] = 1
        self.assertIn('Já existe um cartão de cancelamento aberto', run('cancela o ultimo lançamento do bar exemplo', state)['reply'])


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
        self.assertIn('Meta geral: faltam R$ 24.730,00 contando o programado', reply)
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
        self.assertEqual(run('o bar exemplo me deve 180?')['reply'], 'Não: nos registros, R$ 180,00 de Bar Exemplo constam como recebidos em 18/12.')
        self.assertEqual(run('o bar exemplo me deve 250?')['reply'], 'Sim: R$ 250,00 de Bar Exemplo estão a receber, previstos para 05/01.')
        for text in ('qual o proximo trabalho?', 'qual foi o ultimo lançamento?', 'quando o bar exemplo vai me pagar', 'o bar exemplo me deve 180?'):
            with self.subTest(text=text):
                self.assertEqual((run(text)['proposal'], run(text)['draft']), (None, None))

    def test_simulation_with_salary_or_project_does_not_touch_the_month(self):
        reply = run('suponha que eu receba 900 da empresa beta')['reply']
        self.assertEqual(reply, 'Simulação, nada foi lançado: com mais R$ 900,00 de salário, faltariam R$ 23.830,00 na meta geral. '
                                'A meta do mês só conta freelances e continuaria com R$ 2.150,00 faltando.')
        self.assertIn('faltariam R$ 1.650,00 no mês', run('se eu receber 500 do bar exemplo bato a meta?')['reply'])


if __name__ == '__main__':
    unittest.main()
