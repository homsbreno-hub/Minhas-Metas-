"""Limpeza da #16, item B12 (decisão do dono de 27/12/2026): textos que o dono vê não trazem nome fixo de cliente ou empresa,
nem "nesta prévia" (que aparecia na nuvem quando não há IA configurada). Só texto: nada gravado muda. Dados fictícios."""
import re
import unittest
from pathlib import Path

import server

ROOT = Path(__file__).resolve().parents[1]
FIXED = re.compile(r'RT166|\bRT\b|Felhen|NetEasy|A\+|Gastronomia|prévia', re.IGNORECASE)


class OfflineRepliesTest(unittest.TestCase):
    """Respostas das regras quando há foto e nenhuma IA (o caso da hospedagem hoje)."""

    def reply(self, text, workplace_id, photos=('a' * 32,)):
        state = {'active_shift': {'workplace_id': workplace_id} if workplace_id else None, 'workplaces': [], 'ledger': []}
        return server.offline(text, state, list(photos))

    def test_photo_without_a_commission_client(self):
        reply, proposal = self.reply('', 'cliente-ficticio')
        self.assertIsNone(proposal)
        self.assertEqual(reply, 'Guardei a foto. Aqui vale só o pagamento combinado, sem comissão. Sem leitura automática de fotos: '
                                'registre o valor fechado no cadastro de freelance.')

    def test_photo_with_the_commission_client_or_no_shift(self):
        for workplace in ('rt166', None):
            with self.subTest(workplace=workplace):
                reply, proposal = self.reply('', workplace)
                self.assertIsNone(proposal)
                self.assertEqual(reply, 'Guardei a foto. Sem leitura automática de fotos: digite os totais das comandas, um por linha, '
                                        'para eu calcular a comissão.')

    def test_tickets_on_a_client_without_commission(self):
        reply, proposal = self.reply('comandas 120,00', 'cliente-ficticio')
        self.assertIsNone(proposal)
        self.assertEqual(reply, 'Aqui vale só o valor combinado (por hora ou por turno), sem comissão. Comandas com 10% só valem para o '
                                'cliente com comissão por comanda.')
        self.assertNotRegex(reply, FIXED)


class ScreenTextsTest(unittest.TestCase):
    def read(self, name):
        return (ROOT / 'static' / name).read_text(encoding='utf-8')

    def test_monthly_goal_note_says_what_stays_out(self):
        # A meta mensal conta só freelance (calculations.goal_totals usa is_freelance): salário e projetos ficam fora.
        text = self.read('monthly.js')
        self.assertIn('Recebimentos contam uma vez na meta geral; salário e projetos não entram na meta mensal.', text)
        self.assertNotIn('Felhen', text)

    def test_ticket_photo_message_and_origin_placeholder(self):
        self.assertIn("'Confira os totais finais destas comandas do turno e prepare o lançamento para eu confirmar.'", self.read('work.js'))
        self.assertIn('placeholder="Ex.: nome do cliente"', self.read('index.html'))
        self.assertNotIn('Ex.: A+ Gastronomia', self.read('index.html'))


if __name__ == '__main__':
    unittest.main()
