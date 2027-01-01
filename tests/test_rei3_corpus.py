"""Rei 3 (3.16.0), fatia S1b: o corpus rei3-corpus-1 (casos R3-xx) contra ``chat_rules.interpret``.

Mesmo fixture fictício e mesma conferência do corpus da Rei 2 (``tests/test_rei2_corpus.py``). Casos com ``requer`` dependem
do código real da S2 (nomes) ou da S3 (hábitos) e pulam enquanto o stub estiver no lugar; depois da integração, rodam.
"""
import copy
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'tests'))

import chat_rules  # noqa: E402
from test_rei2_corpus import corpus_draft, corpus_state, problems  # noqa: E402

with open(os.path.join(ROOT, 'tests', 'fixtures', 'rei3_corpus.json'), encoding='utf-8') as handle:
    CORPUS = json.load(handle)


def ready(part):
    """O código real da fatia está no lugar (os stubs não acham nada)."""
    if part == 's2':
        return chat_rules._resolve_name('hospital exmplo', corpus_state())['kind'] == 'approx'
    if part == 's3':
        state = corpus_state()
        return bool(chat_rules.rei_habits.like_entries(state, '2026-12-20'))
    return True


def run_case(case):
    ctx = case.get('contexto') or {}
    state = corpus_state(case)
    state.update(copy.deepcopy(ctx.get('estado_extra') or {}))
    if ctx.get('mensagens'):
        state['messages'] = [{'id': i + 1, 'photo_ids': [], 'proposal': None, **m} for i, m in enumerate(ctx['mensagens'])]
    draft = corpus_draft(ctx.get('rascunho'), state)
    frozen = copy.deepcopy(state)
    result = None
    for text in case.get('conversa') or [case['entrada']]:
        before = copy.deepcopy(draft)
        result = chat_rules.interpret(text, state, draft)
        assert draft == before, 'interpret mudou o rascunho recebido'
        draft = result['draft']
    assert state == frozen, 'interpret mudou o retrato'
    return result, state


class Rei3CorpusTest(unittest.TestCase):
    def test_corpus_shape(self):
        self.assertEqual(CORPUS['versao'], 'rei3-corpus-1')
        ids = [c['id'] for c in CORPUS['casos']]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(all(i.startswith('R3-') for i in ids))
        self.assertGreaterEqual(len(ids), 20)
        text = json.dumps(CORPUS, ensure_ascii=False)
        self.assertNotRegex(text, '[~≈]')
        self.assertNotIn('@', text)

    def test_every_case(self):
        for case in CORPUS['casos']:
            with self.subTest(case=case['id']):
                if not ready(case.get('requer')):
                    continue  # stub da fatia: o caso roda depois da integração (test_cases_waiting_for_other_slices mostra quais)
                result, state = run_case(case)
                self.assertEqual(problems(case, case['esperado'], result, state), [])
                draft = result['draft'] or {}
                self.assertLessEqual(len(result['options']), chat_rules.MAX_OPTIONS)
                self.assertLessEqual(len(result['reply']), chat_rules.REPLY_LIMIT)
                self.assertNotIn(chat_rules._LINEAGE, draft)
                if draft:
                    self.assertLess(len(json.dumps(draft, ensure_ascii=False)), 1800)

    def test_cases_waiting_for_other_slices(self):
        waiting = [c['id'] for c in CORPUS['casos'] if not ready(c.get('requer'))]
        if waiting:
            self.skipTest('esperando o código real de outra fatia: ' + ', '.join(waiting))


if __name__ == '__main__':
    unittest.main()
