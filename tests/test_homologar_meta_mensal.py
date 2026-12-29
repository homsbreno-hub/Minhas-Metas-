"""Verificador, tipo 'meta.mensal_projetos_desde' (#91, 3.11.0): a regra 'totais' aceita só o que o corte explica e reprova as
mutações do esboço. Testes rápidos, com resumos fictícios montados aqui (como o filho do verificador os devolve).

Mutações que precisam REPROVAR: corte pela data de hoje; corte ausente no navegador; projeto de dez/2026 contando; diferença no
topo com month 2026-12; worked (média por trabalho) passando a incluir projetos.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import homologar  # noqa: E402

CUT = '2027-01'
LANC = {
    'f-dez': {'valor': 10000, 'situacao': 'received', 'tipo': 'freelance', 'recebido_em': '2026-12-31', 'prevista': None},
    'p-dez': {'valor': 20000, 'situacao': 'received', 'tipo': 'project', 'recebido_em': '2026-12-31', 'prevista': None},
    'p-jan': {'valor': 30000, 'situacao': 'received', 'tipo': 'project', 'recebido_em': '2027-01-01', 'prevista': None},
    'p-remarcado': {'valor': 50000, 'situacao': 'scheduled', 'tipo': 'project', 'recebido_em': None, 'prevista': '2027-01-10'},
    'p-cancelado': {'valor': 70000, 'situacao': 'cancelled', 'tipo': 'project', 'recebido_em': None, 'prevista': '2027-01-12'},
    's-jan': {'valor': 800000, 'situacao': 'received', 'tipo': 'salary', 'recebido_em': '2027-01-01', 'prevista': None},
}
GOALS = {'2026-12': 300000, '2027-01': 300000}


def counts(kind, month, day, mode):
    """Quem conta na meta do mês: o certo é pelo mês avaliado; as mutações cortam pela data de hoje, sempre ou nunca."""
    if kind == 'freelance':
        return True
    if kind != 'project':
        return mode == 'salario'
    return {'certo': month >= CUT, 'hoje': day[:7] >= CUT, 'sempre': True, 'antigo': False, 'salario': month >= CUT}[mode]


def sums(month, last, day, mode):
    received = sum(r['valor'] for r in LANC.values() if r['situacao'] == 'received' and (r['recebido_em'] or '')[:7] == month
                   and r['recebido_em'] <= last and counts(r['tipo'], month, day, mode))
    pending = sum(r['valor'] for r in LANC.values() if r['situacao'] in ('pending', 'scheduled') and (r['prevista'] or '')[:7] == month
                  and counts(r['tipo'], month, day, mode))
    return received, pending


def summary(day, server='certo', browser=None, worked_projects=False):
    """Resumo de uma versão no dia: ``server`` e ``browser`` dizem como cada lado conta (``browser`` igual ao servidor se None)."""
    month = day[:7]
    received, pending = sums(month, day, day, server)
    target = GOALS.get(month)
    totais = {'month': month, 'monthly_target_cents': target, 'monthly_received_cents': received, 'monthly_pending_cents': pending,
              'monthly_gap_cents': max(0, target - received - pending) if target else None, 'received_cents': 1, 'monthly_cycles.quantidade': 2}
    for i, (m, end) in enumerate((('2026-12', '2026-12-31'), ('2027-01', '2027-01-31'))):
        r, p = sums(m, min(day, end), day, server)
        totais.update({f'monthly_cycles[{i}].month': m, f'monthly_cycles[{i}].end': end, f'monthly_cycles[{i}].received_cents': r,
                       f'monthly_cycles[{i}].pending_cents': p, f'monthly_cycles[{i}].target_cents': GOALS[m]})
    nr, np_ = sums(month, day, day, browser or server)
    previous = '2026-12' if month == '2027-01' else '2026-11'
    closing, _ = sums(previous, day, day, server)
    navegador = {'recalculo.monthly_received_cents': nr, 'recalculo.monthly_pending_cents': np_,
                 'recalculo.monthly_gap_cents': max(0, target - nr - np_) if target else None,
                 'analises.average_cents': 25000 if worked_projects else 10000, 'analises.sample_count': 2 if worked_projects else 1,
                 'analises.closing.month': previous, 'analises.closing.freelance_cents': closing, 'conquistas.month_record': None}
    return {'totais': totais, 'esperando': [], 'lancamentos': LANC, 'dia': day, 'navegador': navegador}


def declared():
    return homologar.Approved([{'id': '91-projetos-na-meta-do-mes', 'tipo': 'meta.mensal_projetos_desde', 'regra': 'totais',
                                'decisao': '#91', 'o_que_muda': 'Teste.'}])


class MonthlyCutRuleTest(unittest.TestCase):
    def check(self, day, candidate, published=None, approved='sim'):
        published = published or summary(day, 'antigo')
        approved = declared() if approved == 'sim' else approved
        ok, lines = homologar.rule_totals(published, candidate, published, approved)
        return ok, ' | '.join(lines), approved

    def test_the_right_candidate_passes_with_only_the_january_differences(self):
        for day in ('2026-12-28', '2026-12-31'):
            with self.subTest(day=day):
                # Em dezembro, o topo e o ciclo de dez ficam iguais; só o ciclo planejado de jan/2027 já conta o projeto programado.
                candidate, published = summary(day), summary(day, 'antigo')
                changed = sorted(k for k in candidate['totais'] if candidate['totais'][k] != published['totais'][k])
                self.assertEqual(changed, ['monthly_cycles[1].pending_cents'])
                ok, text, approved = self.check(day, candidate, published)
                self.assertTrue(ok, text)
                self.assertIn('0 diferentes, 1 pela meta do mês com projetos', text)
        for day in ('2027-01-01', '2027-01-02'):
            with self.subTest(day=day):
                ok, text, approved = self.check(day, summary(day))
                self.assertTrue(ok, text)
                self.assertIn('pela meta do mês com projetos (recontados aqui)', text)
                self.assertGreater(approved.count['91-projetos-na-meta-do-mes'], 0)

    def test_without_the_declaration_january_fails(self):
        ok, text, _ = self.check('2027-01-02', summary('2027-01-02'), approved=homologar.Approved([]))
        self.assertFalse(ok)
        self.assertIn('monthly_received_cents', text)

    def test_cut_by_todays_date_fails(self):
        # Dezembro (ciclo) passa a contar o projeto quando o painel está em janeiro.
        ok, text, _ = self.check('2027-01-02', summary('2027-01-02', 'hoje'))
        self.assertFalse(ok)
        self.assertIn('monthly_cycles[0].received_cents', text)

    def test_december_project_counting_fails(self):
        for day in ('2026-12-31', '2027-01-01'):
            with self.subTest(day=day):
                ok, text, _ = self.check(day, summary(day, 'sempre'))
                self.assertFalse(ok)
                self.assertIn('monthly_cycles[0].received_cents', text)

    def test_difference_in_the_top_with_month_2026_12_fails(self):
        ok, text, _ = self.check('2026-12-31', summary('2026-12-31', 'sempre'))
        self.assertFalse(ok)
        self.assertIn('monthly_received_cents', text.split('diferentes:')[1])

    def test_cut_missing_in_the_browser_fails(self):
        ok, text, _ = self.check('2027-01-02', summary('2027-01-02', browser='antigo'))
        self.assertFalse(ok)
        self.assertIn('recálculo do navegador diferente do servidor', text)

    def test_worked_including_projects_fails(self):
        ok, text, _ = self.check('2027-01-02', summary('2027-01-02', worked_projects=True))
        self.assertFalse(ok)
        self.assertIn('analises.average_cents', text)

    def test_salary_or_cancelled_counting_fails_against_the_recount(self):
        ok, text, _ = self.check('2027-01-02', summary('2027-01-02', 'salario'))
        self.assertFalse(ok)
        self.assertIn('diferente da recontagem', text)

    def test_reverted_published_must_be_identical(self):
        day = '2027-01-02'
        ok, lines = homologar.rule_totals(summary(day, 'antigo'), summary(day), summary(day), declared())
        self.assertFalse(ok)
        self.assertIn('publicada x reversão', ' | '.join(lines))

    def test_without_node_the_browser_line_says_so(self):
        cand = summary('2027-01-02')
        cand['navegador'] = {'sem_node': True}
        ok, text, _ = self.check('2027-01-02', cand)
        self.assertTrue(ok, text)
        self.assertIn('SEM VERIFICAÇÃO', text)

    def with_first_month(self, value, goal=None, published=None):
        """Candidata de 02/01/2027 com o "Primeiro mês batido" das Análises; ``goal`` troca a meta de jan nas duas versões."""
        day = '2027-01-02'
        cand, pub = summary(day), summary(day, 'antigo')
        for s in (cand, pub):
            s['totais']['monthly_goals.2026-12'] = GOALS['2026-12']
            s['totais']['monthly_goals.2027-01'] = goal or GOALS['2027-01']
        cand['navegador']['conquistas.first_month'], pub['navegador']['conquistas.first_month'] = value, published
        return self.check(day, cand, pub)

    def test_first_month_passes_only_with_the_recount_reaching_the_goal(self):
        # Certo: só o projeto de jan (R$ 300,00) conta, e a meta de jan é R$ 200,00.
        ok, text, _ = self.with_first_month('2027-01:30000', goal=20000)
        self.assertTrue(ok, text)
        self.assertIn('pela meta do mês com projetos', text)
        # Mutação: o salário de jan contando no mês batido (R$ 300,00 + R$ 8.000,00).
        ok, text, _ = self.with_first_month('2027-01:830000')
        self.assertFalse(ok, text)
        self.assertIn('conquistas.first_month', text)
        # Total certo, mas abaixo da meta do mês: não foi batido.
        ok, text, _ = self.with_first_month('2027-01:30000')
        self.assertFalse(ok, text)
        # Sumir um mês batido que a publicada tinha também reprova.
        ok, text, _ = self.with_first_month(None, goal=20000, published='2027-01:0')
        self.assertFalse(ok, text)

    def test_browser_keys_new_in_the_candidate_are_not_a_difference(self):
        # Análise que a publicada (antiga) não calcula não é mudança; a que ela calcula continua tendo de ficar igual.
        day = '2027-01-02'
        cand, pub = summary(day), summary(day, 'antigo')
        cand['navegador']['analises.recebido_por_tipo.salary'] = 800000
        ok, text, _ = self.check(day, cand, pub)
        self.assertTrue(ok, text)
        pub['navegador']['analises.recebido_por_tipo.salary'] = 0
        ok, text, _ = self.check(day, cand, pub)
        self.assertFalse(ok, text)
        self.assertIn('analises.recebido_por_tipo.salary', text)
        del cand['navegador']['analises.recebido_por_tipo.salary']
        ok, text, _ = self.check(day, cand, pub)
        self.assertFalse(ok, text)

    def test_the_kind_is_known_and_tied_to_totals(self):
        self.assertEqual(homologar.CHANGE_KINDS['meta.mensal_projetos_desde'][0], 'totais')
        self.assertEqual(homologar.PROJECTS_IN_MONTHLY_FROM, CUT)


if __name__ == '__main__':
    unittest.main()
