"""Rei 3 (3.16.0), integração: o que só existe com as fatias juntas. Contrato em docs/rei3/contratos.md.

- Ordem de import: ``rei_initiatives`` (S5) usa ``operations.place_key`` e ``rei_state`` (S4) usa ``rei_initiatives.REMINDER_KINDS``;
  qualquer módulo pode ser o primeiro a ser carregado.
- A7: [Ver mensagem pronta] e [Agora não] do lembrete do local sem trabalho recente (S5) têm resposta no interpretador (S1),
  sem cartão e sem rascunho; o app não envia nada.
- C1: o [Abrir formulário] da ajuda é link de painel (seção 9.3), não mensagem.

Só dados fictícios.
"""
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import chat_rules  # noqa: E402
import rei_messages  # noqa: E402

DAY = '2027-01-12'


def state(**extra):
    base = {'date': DAY, 'month': DAY[:7], 'workplaces': [{'id': 'w1', 'name': 'Bar Exemplo', 'category': 'freelance'}],
            'ledger': [], 'messages': [], 'schedule': []}
    base.update(extra)
    return base


class ImportOrderTest(unittest.TestCase):
    def test_every_module_can_be_imported_first(self):
        for module in ('rei_initiatives', 'rei_state', 'operations', 'rei_messages', 'rei_events', 'chat_rules', 'domain', 'server'):
            with self.subTest(module=module):
                run = subprocess.run([sys.executable, '-c', f'import {module}'], cwd=ROOT, capture_output=True, text=True)
                self.assertEqual(run.returncode, 0, run.stderr)


class IdlePlaceButtonsTest(unittest.TestCase):
    def test_ready_message_is_shown_and_nothing_is_proposed(self):
        reply = chat_rules.interpret(rei_messages.place_value('Bar Exemplo'), state())
        self.assertTrue(reply['understood'])
        self.assertIsNone(reply['proposal'])
        self.assertIsNone(reply['draft'])
        self.assertIn('“' + rei_messages.place_message('Bar Exemplo') + '”', reply['reply'])
        self.assertIn('O app não envia nada a ninguém. Nada foi gravado.', reply['reply'])
        self.assertLessEqual(len(reply['reply']), chat_rules.REPLY_LIMIT)

    def test_not_now_records_nothing(self):
        reply = chat_rules.interpret(rei_messages.IDLE_LATER_VALUE, state())
        self.assertEqual((reply['reply'], reply['proposal'], reply['draft']), (chat_rules.IDLE_LATER_REPLY, None, None))

    def test_not_now_inside_a_flow_does_not_answer_the_reminder(self):
        draft = chat_rules.interpret('lança 200', state())['draft']
        reply = chat_rules.interpret('agora não', state(), draft)
        self.assertNotEqual(reply['reply'], chat_rules.IDLE_LATER_REPLY)


class FormLinkTest(unittest.TestCase):
    def test_help_form_button_is_a_panel_link(self):
        run = subprocess.run(['node', '-e', "const p=require('./static/presentation.js');process.stdout.write(String(p.panelLink(process.argv[1])))",
                              chat_rules.FORM_LINK], cwd=ROOT, capture_output=True, text=True)
        if run.returncode and 'not found' in run.stderr:
            self.skipTest('node ausente')
        self.assertEqual(run.stdout, 'new-entry', run.stderr)


if __name__ == '__main__':
    unittest.main()
