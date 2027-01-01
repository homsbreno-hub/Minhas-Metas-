"""Rei 3 (3.16.0), D13 do dono (30/12/2026, 19h40): [Não sugerir mais esse local] no lembrete do local sem trabalho recente (A7).

Contrato em docs/rei3/contratos.md, seção 5.1, e docs/rei2/contratos.md, seção 6. Pelas rotas de verdade (base temporária, só
dados fictícios, relógio fixado), confere:
- o botão no bom dia, depois de [Ver mensagem pronta] e [Agora não];
- o toque grava só a chave nova ``rei_place_off:base:<chave>`` (tabela meta antes e depois; nenhuma outra linha muda, fora as
  temporárias do chat), sem cartão, e responde com texto curto e o lugar de desfazer;
- o local marcado nunca mais aparece no lembrete (também depois dos 7 dias das sugestões recentes);
- idempotência: o botão velho (outro aparelho) não duplica nem muda a marca;
- [Voltar a sugerir] (``POST /api/rei-place-off``) grava ``removed_at``, nunca DELETE; marcar de novo reativa, com ``history``;
- local desconhecido não grava nada; "esse local" escrito usa o local sugerido hoje; o rascunho em andamento não muda.
"""
import json
import sys
import unittest
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_rei3_dados import DAY, Rei3Case  # noqa: E402
from test_rei3_iniciativas import idle_state  # noqa: E402

import rei_initiatives  # noqa: E402
import rei_messages  # noqa: E402
import rei_state  # noqa: E402

KEY = rei_state.PLACE_OFF_PREFIX + 'clinica sol'
TAP = 'não sugerir mais Clínica Sol'
# Temporárias de controle do chat que toda mensagem já mexia (chat_options, chat_request:*, chat_draft...).
CHAT = ('chat_',)


class PureTest(unittest.TestCase):
    def test_places_off_never_come_back_in_the_reminder(self):
        state = idle_state()
        self.assertEqual([p['place_key'] for p in rei_initiatives.idle_places(state)], ['cafe exemplo', 'bar exemplo'])
        state['places_off'] = [{'key': 'cafe exemplo', 'place': 'Café Exemplo', 'created_at': None}]
        self.assertEqual([p['place_key'] for p in rei_initiatives.idle_places(state)], ['bar exemplo'])
        self.assertEqual(rei_initiatives.idle_place(state, ())['place_key'], 'bar exemplo')
        state['places_off'].append({'key': 'bar exemplo', 'place': 'Bar Exemplo', 'created_at': None})
        self.assertIsNone(rei_initiatives.idle_place(state, ()))
        day = rei_messages.compose_day(state, 8)
        self.assertNotIn('Faz ', day['reply'])

    def test_button_in_the_opening(self):
        day = rei_messages.compose_day(idle_state(), 8)
        self.assertEqual(day['options'], [{'label': 'Ver mensagem pronta', 'value': 'mensagem pronta para Café Exemplo'},
                                          {'label': 'Agora não', 'value': 'agora não'},
                                          {'label': 'Não sugerir mais esse local', 'value': 'não sugerir mais Café Exemplo'}])

    def test_request_parsing(self):
        self.assertEqual(rei_messages.place_off_request('não sugerir mais Café Exemplo'), 'Café Exemplo')
        self.assertEqual(rei_messages.place_off_request('Nao sugerir mais  café exemplo.'), 'café exemplo')
        self.assertEqual(rei_messages.place_off_request('Não sugerir mais esse local'), '')
        for text in ('não sugerir mais', 'agora não', 'mensagem pronta para Café Exemplo', 'pode sugerir mais Café Exemplo'):
            self.assertIsNone(rei_messages.place_off_request(text), text)

    def test_payday_carry_names_the_place(self):
        """Longe da frase do lembrete (mensagem dos pagamentos do dia que leva os botões do bom dia), o botão diz qual local."""
        state = idle_state()
        state['ledger'].append({'id': 'p1', 'source': 'Clínica Sol', 'amount_cents': 20000, 'status': 'pending', 'due_on': state['date'],
                                'income_category': 'freelance',
                                # D14: a receber de hoje desde as 08:00 (conta no horário das 13h).
                                'created_at': state['date'] + 'T08:00:00-03:00'})
        carry = rei_messages.compose_day(idle_state(), 8)['options']
        options = rei_messages.compose_payday(state, '13', carry)['options']
        self.assertIn({'label': 'Não sugerir mais · Café Exemplo', 'value': 'não sugerir mais Café Exemplo'}, options)
        self.assertNotIn('Não sugerir mais esse local', [o['label'] for o in options])
        self.assertTrue(all(len(o['label']) <= 40 for o in options))


class PlaceOffRouteTest(Rei3Case):
    def setUp(self):
        super().setUp()
        # Clínica Sol: trabalho a cada 3 dias, parado desde 16/12 (27 dias em 12/01).
        for day in ('2026-12-10', '2026-12-13', '2026-12-16'):
            self.launch('payment', 20000, day=day, work_date=day)
        self.at(7, 0)

    def chat(self, text):
        return self.ok('/api/chat', {'text': text, 'request_key': uuid.uuid4().hex})

    def last_reply(self, body):
        return [m for m in body['state']['messages'] if m['role'] == 'assistant'][-1]['text']

    def tables(self):
        return {name: self.table(name) for name in ('ledger', 'workplaces', 'agenda', 'client_agreements', 'proposals', 'payment_checks')}

    def changed(self, before, after):
        """Chaves novas e chaves que mudaram, fora as temporárias do chat."""
        return sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k) and not k.startswith(CHAT))

    def open_day(self):
        return self.ok('/api/day-open', {})

    def test_opening_offers_the_button(self):
        opened = self.open_day()
        self.assertIn('Faz 27 dias sem trabalho em Clínica Sol; você costuma ir a cada 3 dias.', opened['text'])
        self.assertEqual(opened['options'][-1], {'label': 'Não sugerir mais esse local', 'value': TAP})
        self.assertEqual(len(opened['options']), 3)

    def test_tap_writes_only_the_new_key_and_the_place_never_comes_back(self):
        self.open_day()
        before, tables = self.meta(), self.tables()
        body = self.chat(TAP)
        after = self.meta()
        # Só a chave nova; nenhuma outra linha mudou (as temporárias do chat são as de toda mensagem).
        self.assertEqual(self.changed(before, after), [KEY])
        self.assertEqual([k for k in before if k not in after and not k.startswith(CHAT)], [])
        value = json.loads(after[KEY])
        self.assertEqual(set(value), {'place', 'message_id', 'created_at', 'user', 'removed_at', 'history'})
        self.assertEqual((value['place'], value['user'], value['removed_at'], value['history']), ('Clínica Sol', None, None, []))
        self.assertEqual(self.tables(), tables)  # nenhum lançamento, cadastro, agenda ou cartão novo
        reply = self.last_reply(body)
        self.assertEqual(reply, 'Certo, não vou mais sugerir Clínica Sol. Para desfazer, vá em Empresas e ajustes, em '
                                '“Locais que o Rei não sugere mais”.')
        self.assertNotIn('options', body)
        self.assertEqual(body['state']['places_off'], [{'key': 'clinica sol', 'place': 'Clínica Sol', 'created_at': value['created_at']}])
        # Nove dias depois, fora da janela de 7 dias das sugestões recentes: o local continua fora do bom dia.
        self.at(7, 0, '2027-01-21')
        opened = self.open_day()
        self.assertNotIn('Clínica Sol', opened['text'])
        self.assertNotIn(TAP, [o['value'] for o in opened['options']])

    def test_without_the_mark_the_place_comes_back_after_seven_days(self):
        """Controle do teste acima: sem a marca, o mesmo local volta ao bom dia depois da janela de 7 dias."""
        self.open_day()
        self.at(7, 0, '2027-01-21')
        self.assertIn('Faz 36 dias sem trabalho em Clínica Sol', self.open_day()['text'])

    def test_old_button_on_another_device_does_not_duplicate(self):
        self.open_day()
        self.chat(TAP)
        first = self.meta()
        body = self.chat(TAP)  # o mesmo botão, ainda na tela de outro aparelho
        after = self.meta()
        self.assertEqual(self.changed(first, after), [])
        self.assertEqual(len([k for k in after if k.startswith(rei_state.PLACE_OFF_PREFIX)]), 1)
        self.assertEqual(self.last_reply(body), 'Clínica Sol já está fora das sugestões. Para desfazer, vá em Empresas e ajustes, em '
                                                '“Locais que o Rei não sugere mais”.')
        # Escrito de outro jeito (sem acento, minúsculas), a chave é a mesma.
        self.chat('nao sugerir mais clinica sol')
        self.assertEqual(self.changed(first, self.meta()), [])

    def test_restore_writes_removed_at_and_tapping_again_reactivates(self):
        self.open_day()
        self.chat(TAP)
        marked = self.meta()
        created = json.loads(marked[KEY])
        self.at(9, 0)
        restored = self.ok('/api/rei-place-off', {'key': 'clinica sol', 'request_key': uuid.uuid4().hex})
        after = self.meta()
        self.assertEqual(self.changed(marked, after), [KEY])
        value = json.loads(after[KEY])
        self.assertTrue(value['removed_at'])
        self.assertEqual({k: v for k, v in value.items() if k != 'removed_at'}, {k: v for k, v in created.items() if k != 'removed_at'})
        self.assertEqual(restored['state']['places_off'], [])
        # De novo: nada muda. Chave que não existe: nenhuma linha nova.
        self.ok('/api/rei-place-off', {'key': 'clinica sol', 'request_key': uuid.uuid4().hex})
        self.ok('/api/rei-place-off', {'key': 'nao existe', 'request_key': uuid.uuid4().hex})
        self.assertEqual(self.meta(), after)
        status, body = self.post('/api/rei-place-off', {'key': 'clinica sol'})
        self.assertEqual(status, 400, body)
        # Voltou a sugerir: depois da janela de 7 dias, o local volta ao bom dia.
        self.at(7, 0, '2027-01-21')
        opened = self.open_day()
        self.assertIn('Clínica Sol', opened['text'])
        # Marcar de novo reativa, com a marca anterior em history.
        before = self.meta()
        body = self.chat(TAP)
        self.assertEqual(self.changed(before, self.meta()), [KEY])
        again = self.meta_json(KEY)
        self.assertIsNone(again['removed_at'])
        self.assertEqual(again['history'], [{k: value[k] for k in ('place', 'message_id', 'created_at', 'removed_at')}])
        self.assertTrue(self.last_reply(body).startswith('Certo, não vou mais sugerir Clínica Sol.'))
        self.assertEqual([p['key'] for p in body['state']['places_off']], ['clinica sol'])

    def test_unknown_place_writes_nothing(self):
        self.open_day()
        before = self.meta()
        body = self.chat('não sugerir mais Lugar Inexistente')
        self.assertEqual(self.changed(before, self.meta()), [])
        self.assertEqual(self.last_reply(body), 'Não achei esse local nos seus trabalhos. Nada foi gravado.')

    def test_this_place_written_uses_today_suggestion(self):
        self.open_day()
        before = self.meta()
        body = self.chat('Não sugerir mais esse local')
        self.assertEqual(self.changed(before, self.meta()), [KEY])
        self.assertTrue(self.last_reply(body).startswith('Certo, não vou mais sugerir Clínica Sol.'))

    def test_this_place_without_suggestion_today_writes_nothing(self):
        before = self.meta()
        self.chat('Não sugerir mais esse local')
        self.assertEqual(self.changed(before, self.meta()), [])

    def test_draft_in_progress_is_kept(self):
        self.open_day()
        self.chat('recebi 200')  # o Rei pergunta de onde: rascunho vivo
        draft = self.meta().get('chat_draft')
        self.assertIsNotNone(draft)
        self.chat(TAP)
        self.assertEqual(self.meta().get('chat_draft'), draft)
        self.assertIn(KEY, self.meta())


if __name__ == '__main__':
    unittest.main()
