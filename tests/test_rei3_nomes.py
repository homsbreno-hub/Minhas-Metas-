"""Rei 3 (3.16.0), fatia S2: resolvedor de nomes (``rei_names``), contrato em docs/rei3/contratos.md, seção 6.2.

Só dados fictícios. Cobre A2 (nome parcial), A4 (erro de digitação, D9: Damerau OSA com 0/1/2 erros), A5 (apelido: o nome
exato vence o apelido; ``alias_ok``), C6 (tipo pelo histórico) e a paridade da chave com ``operations.place_key``,
``chat_rules._key`` e ``rei_initiatives._place_key``.
"""
import copy
import json
import unittest
from pathlib import Path

import chat_rules
import operations
import rei_initiatives
import rei_names

ROOT = Path(__file__).resolve().parents[1]


def wp(name, category='freelance', mode='fixed', cents=0, ident=None):
    return {'id': ident or rei_names.place_key(name).replace(' ', '-'), 'name': name, 'category': category, 'mode': mode,
            'amount_cents': cents, 'commission_divisor': None}


def row(source, category='freelance', status='received', day='2026-12-10'):
    return {'id': f'{source}-{day}-{status}', 'source': source, 'income_category': category, 'status': status,
            'amount_cents': 10000, 'work_on': day, 'received_on': day if status == 'received' else None}


STATE = {
    'date': '2026-12-30',
    'workplaces': [wp('Central Freela Exemplo'), wp('Café Central'), wp('Hospital Exemplo', 'project'), wp('RT166', mode='hourly', cents=2200),
                   wp('Clínica Sol'), wp('Clínica Lua'), wp('Studio 54'), wp('Bar Sal')],
    'ledger': [row('Empresa Salario', 'salary'), row('Empresa Salario', 'salary', day='2026-11-05'), row('Agência Teste'),
               row('Central Freela Exemplo')],
    'schedule': [{'place': 'Plantão Norte'}, {'place': 'Local a definir'}],
}


def resolve(term, state=STATE, aliases=()):
    return rei_names.resolve(term, rei_names.sources_from_state(state), list(aliases))


def names(found):
    return [c['name'] for c in found['candidates']]


class SourcesTest(unittest.TestCase):
    def test_shape_and_order(self):
        sources = rei_names.sources_from_state(STATE)
        for source in sources:
            self.assertEqual(set(source), {'name', 'key', 'category', 'origin'})
            self.assertIn(source['category'], ('freelance', 'project', 'salary'))
            self.assertIn(source['origin'], ('cadastro', 'historico'))
        keys = [s['key'] for s in sources]
        self.assertEqual(len(keys), len(set(keys)), 'cada nome aparece uma vez')
        by_name = {s['name']: s for s in sources}
        # O cadastro vence o histórico com o mesmo nome.
        self.assertEqual(by_name['Central Freela Exemplo']['origin'], 'cadastro')
        self.assertEqual(by_name['Hospital Exemplo']['category'], 'project')
        self.assertEqual(by_name['Agência Teste'], {'name': 'Agência Teste', 'key': 'agencia teste', 'category': 'freelance', 'origin': 'historico'})
        # Agenda antiga sem cadastro entra como freelance; "Local a definir" não é nome.
        self.assertEqual(by_name['Plantão Norte']['category'], 'freelance')
        self.assertNotIn('local a definir', keys)

    def test_empty_state(self):
        self.assertEqual(rei_names.sources_from_state({}), [])
        self.assertEqual(rei_names.sources_from_state(None), [])

    def test_salary_only_name_is_salary(self):
        # C6: nome que só existe como salário no histórico tem tipo salário, nunca freelance.
        by_name = {s['name']: s for s in rei_names.sources_from_state(STATE)}
        self.assertEqual(by_name['Empresa Salario']['category'], 'salary')

    def test_history_category_by_majority(self):
        state = {'ledger': [row('Loja Mista', 'salary'), row('Loja Mista', 'freelance', day='2026-12-01'), row('Loja Mista', 'freelance', day='2026-12-02'),
                            row('Loja Mista', 'project', status='cancelled'), row('Loja Mista', 'project', status='cancelled', day='2026-12-03'),
                            row('Loja Mista', 'project', status='cancelled', day='2026-12-04')]}
        self.assertEqual(rei_names.sources_from_state(state)[0]['category'], 'freelance', 'canceladas não votam')

    def test_history_tie_uses_most_recent_then_salary(self):
        tie = {'ledger': [row('Loja Par', 'freelance', day='2026-12-20'), row('Loja Par', 'salary', day='2026-11-05')]}
        self.assertEqual(rei_names.sources_from_state(tie)[0]['category'], 'freelance')
        tie = {'ledger': [row('Loja Par', 'freelance', day='2026-11-20'), row('Loja Par', 'salary', day='2026-12-05')]}
        self.assertEqual(rei_names.sources_from_state(tie)[0]['category'], 'salary')
        same_day = {'ledger': [row('Loja Par', 'freelance'), row('Loja Par', 'salary')]}
        self.assertEqual(rei_names.sources_from_state(same_day)[0]['category'], 'salary', 'empate total: o Rei pergunta (C6)')

    def test_only_cancelled_rows(self):
        state = {'ledger': [row('Loja Antiga', 'project', status='cancelled')]}
        self.assertEqual(rei_names.sources_from_state(state)[0]['category'], 'project')

    def test_legacy_row_without_category(self):
        state = {'ledger': [{'source': 'Loja Velha', 'status': 'received'}]}
        self.assertEqual(rei_names.sources_from_state(state)[0]['category'], 'freelance')

    def test_salary_sources_are_cadastro(self):
        state = {'salary_sources': [{'key': 'firma exemplo', 'name': 'Firma Exemplo', 'amount_cents': 300000, 'pay_day': 5}],
                 'ledger': [row('Firma Exemplo', 'freelance')]}
        self.assertEqual(rei_names.sources_from_state(state),
                         [{'name': 'Firma Exemplo', 'key': 'firma exemplo', 'category': 'salary', 'origin': 'cadastro'}])

    def test_does_not_change_state(self):
        before = copy.deepcopy(STATE)
        rei_names.sources_from_state(STATE)
        resolve('centrl freela')
        self.assertEqual(STATE, before)


class ResolveTest(unittest.TestCase):
    def test_contract_shape(self):
        for term in ('central', 'Central Freela Exemplo', 'centrl freela', 'nada parecido', ''):
            found = resolve(term)
            self.assertEqual(set(found), {'kind', 'match', 'candidates'})
            if found['kind'] in ('exact', 'alias', 'prefix', 'approx'):
                self.assertEqual(found['candidates'], [found['match']])
            else:
                self.assertIsNone(found['match'])

    def test_exact(self):
        found = resolve('central freela exemplo')
        self.assertEqual((found['kind'], found['match']['name'], found['match']['origin']), ('exact', 'Central Freela Exemplo', 'cadastro'))
        self.assertEqual(resolve('  CAFE   central ')['match']['name'], 'Café Central')
        self.assertEqual(resolve('da Café Central')['kind'], 'exact')
        # Colado: "rt 166" e "RT166" são o mesmo nome.
        self.assertEqual(resolve('rt 166')['kind'], 'exact')
        self.assertEqual(resolve('Empresa Salário')['match']['category'], 'salary')

    def test_partial_name_prefix(self):
        # A2: "da RT" resolve RT166 pelo prefixo.
        found = resolve('rt')
        self.assertEqual((found['kind'], found['match']['name']), ('prefix', 'RT166'))
        self.assertEqual(resolve('hospital')['match']['name'], 'Hospital Exemplo')
        self.assertEqual(resolve('central freela')['kind'], 'prefix')
        self.assertEqual(resolve('centralfreela')['match']['name'], 'Central Freela Exemplo')

    def test_two_with_the_same_word_asks(self):
        # "recebi 200 da central" com Café Central e Central Freela Exemplo: "Qual delas?"
        for term in ('central', 'da central'):
            found = resolve(term)
            self.assertEqual(found['kind'], 'ambiguous')
            self.assertEqual(names(found), ['Café Central', 'Central Freela Exemplo'])
        self.assertEqual(names(resolve('clinica')), ['Clínica Lua', 'Clínica Sol'])

    def test_typo_becomes_question(self):
        # T02 do corpus da Rei 2: "hospital exmplo" vira "Você quis dizer Hospital Exemplo?", nunca cartão direto.
        found = resolve('hospital exmplo')
        self.assertEqual((found['kind'], found['match']['name']), ('approx', 'Hospital Exemplo'))
        self.assertEqual(resolve('centrl freela')['match']['name'], 'Central Freela Exemplo')
        self.assertEqual(resolve('centrl freela')['kind'], 'approx')
        self.assertEqual(resolve('cafe centarl')['kind'], 'approx', 'troca de vizinhas conta 1 erro')

    def test_error_budget(self):
        self.assertEqual([rei_names.budget(t) for t in ('sol', 'abcd', 'abcde', 'abcdefgh', 'abcdefghi', 'rt 1660')], [0, 0, 1, 1, 2, 0])
        # Até 4 letras, nada aproxima ("sol" não vira "Bar Sal"; "HE" não é sigla de Hospital Exemplo).
        self.assertEqual(resolve('sel')['kind'], 'none')
        self.assertEqual(resolve('he')['kind'], 'none')
        self.assertEqual(resolve('bar sol')['kind'], 'approx', '6 letras: 1 erro')
        self.assertEqual(resolve('bar sul')['match']['name'], 'Bar Sal')
        self.assertEqual(resolve('hspitl exemplo')['kind'], 'approx', '13 letras: 2 erros')
        self.assertEqual(resolve('hspitl exmpl')['kind'], 'none', '3 erros nunca')

    def test_digits_are_never_approximated(self):
        self.assertEqual(resolve('studio 55')['kind'], 'none')
        self.assertEqual(resolve('studo 54')['match']['name'], 'Studio 54')
        self.assertEqual(resolve('rt 167')['kind'], 'none')

    def test_tie_between_typos_asks(self):
        state = {'workplaces': [wp('Bar Lima'), wp('Bar Lira')]}
        found = resolve('bar lixa', state)
        self.assertEqual((found['kind'], names(found)), ('ambiguous', ['Bar Lima', 'Bar Lira']))

    def test_reserved_and_empty(self):
        for term in ('', '  ', 'a', 'outra', 'outro', 'hoje', 'recebi', 'freela', 'da outra', 'empresa nova'):
            self.assertEqual(resolve(term)['kind'], 'none', term)

    def test_new_name_is_none(self):
        self.assertEqual(resolve('padaria nova')['kind'], 'none')
        self.assertEqual(resolve('bar exemplo centro', {'workplaces': [wp('Bar Exemplo')]})['kind'], 'none')

    def test_alias(self):
        aliases = [{'key': 'cfe', 'alias': 'cfe', 'target': 'Central Freela Exemplo', 'target_key': 'central freela exemplo',
                    'workplace_id': 'x', 'created_at': '2026-12-30T10:00:00-03:00'}]
        found = resolve('CFE', aliases=aliases)
        self.assertEqual((found['kind'], found['match']['name']), ('alias', 'Central Freela Exemplo'))
        # Apelido com alvo que não existe mais não vale.
        gone = [dict(aliases[0], target='Sumiu', target_key='sumiu')]
        self.assertEqual(resolve('cfe', aliases=gone)['kind'], 'none')
        # Apelido removido não vale.
        self.assertEqual(resolve('cfe', aliases=[dict(aliases[0], removed_at='2026-12-30T11:00:00-03:00')])['kind'], 'none')

    def test_exact_name_beats_alias(self):
        # "Café Central" é cadastro; um apelido "cafe central" para outra origem nunca vence o nome exato.
        aliases = [{'key': 'cafe central', 'alias': 'cafe central', 'target': 'Central Freela Exemplo', 'target_key': 'central freela exemplo'}]
        found = resolve('café central', aliases=aliases)
        self.assertEqual((found['kind'], found['match']['name']), ('exact', 'Café Central'))

    def test_alias_beats_prefix_and_typo(self):
        aliases = [{'key': 'hospital', 'alias': 'hospital', 'target': 'Clínica Lua', 'target_key': 'clinica lua'}]
        self.assertEqual(resolve('hospital', aliases=aliases)['match']['name'], 'Clínica Lua')

    def test_performance_with_many_sources(self):
        state = {'workplaces': [wp(f'Local Exemplo {i}') for i in range(300)], 'ledger': [row(f'Origem Antiga {i % 400}') for i in range(5000)]}
        sources = rei_names.sources_from_state(state)
        self.assertEqual(len(sources), 700)
        import time
        started = time.perf_counter()
        for term in ('origm antiga', 'local exemplo 1', 'xyzw qualquer'):
            rei_names.resolve(term, sources, [])
        self.assertLess(time.perf_counter() - started, 5.0)


class AliasRulesTest(unittest.TestCase):
    def test_alias_ok(self):
        for term in ('cfe', 'central', 'hospital exmplo', 'Clínica'):
            self.assertTrue(rei_names.alias_ok(term), term)
        for term in ('', 'rt', 'he', 'rt166', 'bar 2', 'outra', 'hoje', 'recebi', 'freela', 'da', 'de o', 'outra empresa', 'empresa nova'):
            self.assertFalse(rei_names.alias_ok(term), term)

    def test_learnable_only_when_the_changed_word_is_long(self):
        found = resolve('hospital exmplo')
        self.assertTrue(rei_names.learnable('hospital exmplo', found['match']))
        self.assertTrue(rei_names.learnable('centrl freela', resolve('centrl freela')['match']))
        # "clinica sel" pergunta por Clínica Sol, mas sem [Sim, sempre]: "Sel" pode ser outro lugar.
        found = resolve('clinica sel')
        self.assertEqual((found['kind'], found['match']['name']), ('approx', 'Clínica Sol'))
        self.assertFalse(rei_names.learnable('clinica sel', found['match']))
        self.assertFalse(rei_names.learnable('studo 54', resolve('studo 54')['match']), 'algarismo nunca vira apelido')
        self.assertFalse(rei_names.learnable('cfe', None))


class KeyParityTest(unittest.TestCase):
    NAMES = ['Central Freela Exemplo', '  Café   Central ', 'CLÍNICA SÃO JOÃO', 'Bar do Zé', 'Açaí & Cia', 'RT166', 'Studio 54',
             'Pousada Ária', 'Agência Teste', 'Plantão Norte', '', None, 'Ótica Ímpar Ünico', 'Escola Nº 1']

    def test_same_key_everywhere(self):
        for name in self.NAMES:
            key = rei_names.place_key(name)
            self.assertEqual(key, operations.place_key(name), name)
            self.assertEqual(key, chat_rules._key(name), name)
            self.assertEqual(key, rei_initiatives._place_key(name), name)

    def test_source_key_is_place_key(self):
        for source in rei_names.sources_from_state(STATE):
            self.assertEqual(source['key'], operations.place_key(source['name']))


class CorpusTest(unittest.TestCase):
    def test_rei2_corpus_names(self):
        corpus = json.loads((ROOT / 'tests' / 'fixtures' / 'rei2_corpus.json').read_text(encoding='utf-8'))
        state = {'workplaces': [wp(n) for n in corpus['fixture']['workplaces']]}
        self.assertEqual(resolve('hospital exmplo', state)['match']['name'], 'Hospital Exemplo')
        found = resolve('clinica sel', state)
        self.assertEqual((found['kind'], found['match']['name']), ('approx', 'Clínica Sol'))
        self.assertFalse(rei_names.learnable('clinica sel', found['match']))
        self.assertEqual(names(resolve('clinica', state)), ['Clínica Lua', 'Clínica Sol'])


if __name__ == '__main__':
    unittest.main()
