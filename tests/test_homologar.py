"""Verificador de homologação (scripts/homologar.py) sobre a base fictícia do dono (tests/homologacao/base_dono.py).

A base é criada pelo código da 3.5.0 (``versao_publicada.BASE_COMMIT``, lido do Git), como na produção: com ele, o turno de
valor fixo aberto pela agenda existe. A "publicada" é o código do ``deploy/versao-x/publicacao.json`` mais recente e a
"candidata" é uma cópia do código desta árvore. Cada defeito proposital (mutação) entra só na candidata:
- num trecho acrescentado à wsgi.py, que mexe na cópia do banco ao subir (como uma migração errada);
- num trecho acrescentado à domain.py, que mexe no banco logo depois de um encerramento de turno ou recusa um turno;
- num trecho acrescentado à cloud_app.py, que abre os dados sem sessão.
O verificador precisa reprovar exatamente a regra quebrada e nunca mostrar valores, nomes ou textos de lançamentos.

Regra da #45: enquanto o PR #47 não estiver nesta árvore, o código daqui oferece turno para trabalho de valor fixo (é o erro
que está na produção), e o verificador reprova a regra_45 mesmo sem nenhuma mudança. Quando o #47 entrar (``_job_pay_mode``
em operations.py), a mesma comparação passa a aprovar tudo. Os testes conferem os dois lados, conforme o código presente.
"""
import hashlib
import io
import json
import os
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from collections import namedtuple
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / 'scripts'))
sys.path.insert(0, str(REPO / 'tests' / 'homologacao'))
import base_dono  # noqa: E402
import homologar  # noqa: E402
import versao_publicada  # noqa: E402

HAS_45 = '_job_pay_mode' in (REPO / 'operations.py').read_text()
# Issue #58 ("É o mesmo trabalho?"): sem ela, o encerramento de um turno sem agenda não reaproveita o recebido antes do
# trabalho e conta o mesmo trabalho duas vezes (o erro que está na produção).
HAS_58 = 'SameJobQuestion' in (REPO / 'domain.py').read_text()
# As classes que rodam o verificador inteiro (cerca de 50 execuções, alguns minutos) rodam no job de homologação do CI, que
# define METAS_HOMOLOGACAO=1. Na suíte geral (workflow "Testes"), só as regras, o workflow e a base rodam.
FULL = os.environ.get('METAS_HOMOLOGACAO') == '1'
full_run = unittest.skipUnless(FULL, 'rode com METAS_HOMOLOGACAO=1 (job de homologação do CI)')
OTHER_RULES = ('abertura', 'acesso', 'totais', 'lancamentos', 'outros_dados', 'agenda', 'turnos_abertos', 'gravacao')
# Nada disso pode aparecer na saída: nomes de clientes, textos de lançamentos e valores da base fictícia.
SECRETS = ('Central Freela', 'A+ Gastronomia', 'Esfiharia', 'RT166', 'Buffet', 'Projeto Exemplo', 'Empresa Exemplo', 'Pessoa fictícia',
           'Rodízio', 'Jantar', 'Evento', 'Salário', 'Importado', 'Nota fictícia', 'Proposta fictícia', 'R$', '250,00', '25000',
           '8.500', '850000', '2.035', '203500', '180,00', '18000', '220,00', '22000', '1.200', '120000', '98000', '132000', '412,00')

LAST_SHIFT = "(SELECT id FROM shifts WHERE status='closed' ORDER BY ended_at DESC LIMIT 1)"
SCHEDULED_IN_GOAL = "(SELECT id FROM ledger WHERE status='scheduled' AND due_on BETWEEN '2026-12-01' AND '2026-12-31' ORDER BY id LIMIT 1)"
FIRST_SCHEDULED = "(SELECT id FROM ledger WHERE status='scheduled' ORDER BY id LIMIT 1)"
# Mudanças aprovadas da próxima versão (as decisões do dono de 25/12 na #58) e da 3.7.0 (#29).
CHANGES_36 = REPO / 'deploy' / 'versao-3.6.0' / 'mudancas_aprovadas.json'
CHANGES_37 = REPO / 'deploy' / 'versao-3.7.0' / 'mudancas_aprovadas.json'
LEDGER_NAMED = ("INSERT INTO ledger(id,source,label,amount_cents,status,received_on,due_on,shift_id,created_at,request_key) "
                "VALUES(?,?,?,?,?,?,?,?,?,?)")


def copy_code(source, target):
    target.mkdir(parents=True)
    for path in Path(source).glob('*.py'):
        shutil.copy2(path, target / path.name)
    shutil.copytree(Path(source) / 'static', target / 'static')
    return target


def on_open(sql):
    """Trecho da wsgi.py da candidata que muda a cópia do banco ao subir."""
    return ('\nimport sqlite3 as _teste\n_base = _teste.connect(str(DATA / "metas.sqlite3"))\n'
            f'_base.executescript({sql!r})\n_base.commit()\n_base.close()\n')


def after_close(sql):
    """Trecho da domain.py da candidata: depois de encerrar um turno, mexe no banco (a aplicação errando no encerramento)."""
    return f'''
import json as _hj
_h_apply = Store.apply
def _h_apply_mutado(self, proposal_id, *args, **kwargs):
    with self.connection() as _db:
        _row = _db.execute("SELECT payload FROM proposals WHERE id=?", (proposal_id,)).fetchone()
    _kind = _hj.loads(_row["payload"]).get("kind") if _row else None
    _result = _h_apply(self, proposal_id, *args, **kwargs)
    if _kind == "close":
        with self.connection() as _db:
            _db.executescript({sql!r})
    return _result
Store.apply = _h_apply_mutado
'''


def refuse_start(unless_date):
    """Trecho da domain.py da candidata: recusa o turno pela agenda fora de um dia (o por hora sem turno no dia dele)."""
    return f'''
import json as _hj
_h_apply2 = Store.apply
def _h_apply_recusa(self, proposal_id, *args, **kwargs):
    with self.connection() as _db:
        _row = _db.execute("SELECT payload FROM proposals WHERE id=?", (proposal_id,)).fetchone()
    _payload = _hj.loads(_row["payload"]) if _row else {{}}
    if _payload.get("kind") == "start" and _payload.get("agenda_id") and _payload.get("date") != {unless_date!r}:
        raise ValueError("Recusa fictícia.")
    return _h_apply2(self, proposal_id, *args, **kwargs)
Store.apply = _h_apply_recusa
'''


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix='teste-homologar-'))
        cls.addClassCleanup(shutil.rmtree, cls.tmp, True)  # também quando a criação da base falha
        cls.base_code = cls.tmp / 'codigo-da-base'
        versao_publicada.extract(versao_publicada.BASE_COMMIT, cls.base_code)
        cls.code = cls.tmp / 'publicada'
        versao_publicada.extract(versao_publicada.published()[1], cls.code)
        cls.current = copy_code(REPO, cls.tmp / 'candidata')
        cls.bases = {}
        # A 3.6.0 EXIGE a pergunta "É o mesmo trabalho?" no formulário depois do turno (#58). Sem a #58 nesta árvore (a main), os
        # testes que não são dela usam as mudanças da 3.6.0 sem essa exigência; os do formulário conferem os dois lados.
        cls.changes = CHANGES_36
        if not HAS_58:
            data = json.loads(CHANGES_36.read_text())
            data['mudancas'] = [m for m in data['mudancas'] if m['tipo'] != 'formulario.pergunta_mesmo_trabalho']
            cls.changes = cls.tmp / 'mudancas-sem-formulario.json'
            cls.changes.write_text(json.dumps(data))

    @classmethod
    def base(cls, turno='fixo'):
        if turno not in cls.bases:
            folder = cls.tmp / ('dados-' + turno)
            base_dono.criar(cls.base_code, folder, turno=turno)
            cls.bases[turno] = (folder, hashlib.sha256((folder / 'metas.sqlite3').read_bytes()).hexdigest())
        return cls.bases[turno][0]

    def candidate(self, name, wsgi='', domain='', cloud='', replace=()):
        """Cópia desta árvore com trechos acrescentados e trocas de texto (arquivo, trecho, troca)."""
        folder = self.tmp / ('candidata-' + name)
        if not folder.exists():
            copy_code(REPO, folder)
            for file, text in (('wsgi.py', wsgi), ('domain.py', domain), ('cloud_app.py', cloud)):
                with (folder / file).open('a') as code:
                    code.write(text)
            for file, old, new in replace:
                paths = list(folder.glob('*.py')) if file == '*.py' else [folder / file]
                hits = 0
                for path in paths:
                    source = path.read_text()
                    hits += source.count(old)
                    path.write_text(source.replace(old, new))
                self.assertTrue(hits, f'mutação sem o trecho em {file}')
        return folder

    def run_check(self, candidate, day=base_dono.HOJE, turno='fixo', published=None, **options):
        work = self.tmp / 'trabalho'
        work.mkdir(exist_ok=True)
        data = self.base(turno)
        output = io.StringIO()
        with redirect_stdout(output):
            options.setdefault('mudancas', [self.changes])
            approved, report = homologar.homologar(data, published or self.code, candidate, dia=day, hora='12:00', trabalho=work, **options)
        text = output.getvalue()
        self.assertEqual(list(work.iterdir()), [], 'a cópia de trabalho precisa ser apagada')
        self.assertTrue(report['copia_apagada'])
        self.assertEqual(hashlib.sha256((data / 'metas.sqlite3').read_bytes()).hexdigest(), self.bases[turno][1], 'o banco de origem não pode mudar')
        for secret in SECRETS:
            self.assertNotIn(secret, text, 'a saída mostrou um nome, texto ou valor')
        return approved, report, text

    def rule(self, report, name):
        return report['regras'][name]

    def lines(self, report, name):
        return ' | '.join(self.rule(report, name)['linhas'])

    def assert_only(self, report, *failed):
        """As regras em ``failed`` reprovam; as outras aprovam (a regra_45 conforme o código presente)."""
        for name, rule in report['regras'].items():
            expected = name not in failed and (name != 'regra_45' or HAS_45)
            self.assertEqual(rule['aprovada'], expected, f'{name}: {" | ".join(rule["linhas"])}')


@full_run
class NothingChangesTest(Base):
    def test_every_rule_approves_and_rule_45_follows_the_code(self):
        for day in ('2026-12-23', base_dono.HOJE, '2026-12-25'):
            with self.subTest(dia=day):
                approved, report, text = self.run_check(self.current, day)
                self.assert_only(report)
                self.assertEqual(approved, HAS_45)
                self.assertIn('RESULTADO: ' + ('APROVADO' if HAS_45 else 'REPROVADO (1 regra(s): regra_45)'), text)
                self.assertIn('1 turno(s) aberto(s) na cópia', self.rule(report, 'turnos_abertos')['linhas'])
                self.assertIn('1 tentado(s), 0 recusado(s); 0 com lançamento duplicado', self.lines(report, 'turnos_abertos'))
                self.assertIn('encerramento, candidata x publicada (lançamentos, agenda, turno, horas e comissão): 0 diferente(s)',
                              self.lines(report, 'turnos_abertos'))
                self.assertIn('16 lançamentos na cópia', self.rule(report, 'lancamentos')['linhas'])

    def test_hourly_open_shift_and_fixed_shift_without_link(self):
        # Achados 3 e 18 (1ª rodada) e 4 (2ª): turno por hora aberto (RT166), turno fixo sem vínculo com valor diferente do
        # agendado e turno de um trabalho pago antes pela agenda (o recebido é reaproveitado, nada novo).
        for turno in ('hora', 'fixo-sem-vinculo', 'pago-antes-agenda'):
            with self.subTest(turno=turno):
                _, report, _ = self.run_check(self.current, turno=turno)
                self.assert_only(report)
                self.assertIn('1 tentado(s), 0 recusado(s); 0 com lançamento duplicado', self.lines(report, 'turnos_abertos'))

    def test_payment_during_the_hourly_shift(self):
        # 3ª revisão, achado 10 (decisão 1 da #58): pago durante o turno por hora e menor que ele. Com a #58, a diferença entra a
        # receber (mudança declarada) e a publicada, que recusa, fica sem comparação declarada. Sem a #58 (a main), o encerramento é
        # recusado: o verificador reprova.
        approved, report, _ = self.run_check(self.current, turno='hora-pago-parcial')
        if HAS_58:
            self.assert_only(report)
            self.assertEqual(report['mudancas_aprovadas'].get('58-diferenca-a-receber'), 1)
            _, report, _ = self.run_check(self.current, turno='hora-pago-parcial', mudancas=[])
            self.assertFalse(self.rule(report, 'turnos_abertos')['aprovada'])
        else:
            self.assertFalse(approved)
            self.assertIn('1 recusado(s)', self.lines(report, 'turnos_abertos'))

    def test_pr_47_tip_with_the_question_token_is_approved(self):
        # 3ª revisão, achados 1 e 3: a ponta do #47 exige a prova da pergunta (same_job_token) e mostra candidatos. Com as mudanças
        # declaradas da 3.6.0, aprova em todas as bases; sem elas, reprova onde a pergunta aparece.
        try:
            subprocess.run(['git', '-C', str(REPO), 'rev-parse', '--verify', 'origin/fix/turno-valor-fixo^{commit}'], check=True, capture_output=True)
        except subprocess.CalledProcessError:
            self.skipTest('o branch do PR #47 não está neste clone')
        folder = self.tmp / 'candidata-47'
        if not folder.exists():
            versao_publicada.extract('origin/fix/turno-valor-fixo', folder)
        if 'same_job_token' not in (folder / 'domain.py').read_text():
            self.skipTest('a ponta do #47 ainda não tem a prova da pergunta')
        for turno in base_dono.TURNOS:
            with self.subTest(turno=turno):
                approved, report, text = self.run_check(folder, turno=turno, mudancas=[CHANGES_36])
                self.assertTrue(approved, ' | '.join(f'{n}: {" ".join(r["linhas"])}' for n, r in report['regras'].items() if not r['aprovada']))
                self.assertIn('[MUDANÇA APROVADA #58', text)
                self.assertRegex(text, r'58-formulario-pergunta-mesmo-trabalho \(gravacao\).*Ocorreu [1-9]\d* vez')
        _, report, _ = self.run_check(folder, turno='fixo-sem-vinculo', mudancas=[])
        self.assertIn('1 com pergunta "É o mesmo trabalho?" não declarada', self.lines(report, 'turnos_abertos'))

    def test_paid_before_without_agenda_is_reused(self):
        # Achado 4 (2ª rodada): sem agenda, o recebido antes do trabalho é o mesmo trabalho. Sem a #58 (a main de hoje), o
        # encerramento cria outro lançamento: o verificador reprova a contagem dupla. Com a #58, aprova; e a mutação m03 (o
        # encerramento ignora o recebido) reprova.
        if HAS_58:
            _, report, _ = self.run_check(self.current, turno='pago-antes')
            self.assert_only(report)
            # Âncora estável (3ª revisão, achado 4): só a lista dos lançamentos do dia, que a chamada recebe em qualquer forma.
            mutated = self.candidate('m03', replace=[('domain.py',
                "self._same_day_entries(db,summary['source'],day_iso,category='freelance')",
                "[r for r in self._same_day_entries(db,summary['source'],day_iso,category='freelance') if r['status']!='received']")])
            approved, report, _ = self.run_check(mutated, turno='pago-antes')
        else:
            approved, report, _ = self.run_check(self.current, turno='pago-antes')
        self.assertFalse(approved)
        self.assertIn('1 com lançamento duplicado ou fora do previsto', self.lines(report, 'turnos_abertos'))

    def test_base_is_created_by_the_350_code_even_when_the_published_one_is_newer(self):
        # Achado 8: a base nasce do commit fixo da 3.5.0 e uma publicada mais nova (aqui, esta árvore) a abre depois.
        self.assertEqual(versao_publicada.BASE_COMMIT, '4caafd940b07ee0b96f754e54bd2f3cc91a7376e')
        _, report, _ = self.run_check(self.current, published=self.current)
        self.assert_only(report)

    def test_main_without_pr_47_offers_shift_for_fixed_jobs(self):
        if HAS_45:
            self.skipTest('o PR #47 (regra da #45) já está nesta árvore')
        _, report, _ = self.run_check(self.current)
        lines = self.lines(report, 'regra_45')
        # Achado 6: o Buffet, sem lançamento e sem valor cadastrado, entra entre os fixos que aceitam turno.
        self.assertIn('trabalhos de valor fixo (confirmados ou pagos antes): 5, 3 com lançamento programado ou a receber', lines)
        self.assertIn('5 aceitaram turno pela agenda', lines)
        self.assertIn('cada um no dia dele: 2; 0 sem turno', lines)
        self.assertIn('8 erradas (das quais 8 ausentes)', lines)


@full_run
class MutationTest(Base):
    # ---- lançamento muda ao abrir -------------------------------------------------------------------------------------
    def assert_ledger_change(self, name, sql, field):
        approved, report, text = self.run_check(self.candidate(name, wsgi=on_open(sql)))
        self.assertFalse(approved)
        self.assertFalse(self.rule(report, 'lancamentos')['aprovada'])
        self.assertIn(f'troca para a candidata: ', self.lines(report, 'lancamentos'))
        self.assertRegex(self.lines(report, 'lancamentos'), f'troca para a candidata: [^|]*1 mudaram de {field}')
        return report

    def test_amount_change_fails(self):
        report = self.assert_ledger_change('valor', f'UPDATE ledger SET amount_cents=amount_cents+100 WHERE id={SCHEDULED_IN_GOAL}', 'valor')
        self.assertFalse(self.rule(report, 'totais')['aprovada'])
        self.assertIn('pending_cents', self.lines(report, 'totais'))

    def test_due_date_change_fails(self):
        self.assert_ledger_change('data', f"UPDATE ledger SET due_on='2027-02-01' WHERE id={FIRST_SCHEDULED}", 'data prevista')

    def test_payment_mode_change_fails(self):
        self.assert_ledger_change('forma', "UPDATE entry_terms SET mode=CASE mode WHEN 'fixed' THEN 'hourly' ELSE 'fixed' END "
                                           "WHERE entry_id=(SELECT entry_id FROM entry_terms ORDER BY entry_id LIMIT 1)", 'forma')

    def test_income_type_change_fails(self):
        self.assert_ledger_change('tipo', "UPDATE meta SET value=CASE value WHEN 'salary' THEN 'freelance' ELSE 'salary' END "
                                          "WHERE key=(SELECT key FROM meta WHERE key LIKE 'income_category:%' ORDER BY key LIMIT 1)", 'tipo')

    # ---- achado 4: meta encerrada sozinha ------------------------------------------------------------------------------
    def test_goal_closed_by_the_candidate_fails(self):
        for name, sql, total in (
                ('meta-mes', "INSERT INTO meta VALUES('monthly_closed:2026-11','{\"month\": \"2026-11\", \"target_cents\": 400000, "
                             "\"received_cents\": 0, \"pending_cents\": 0, \"outcome\": \"not_reached\", \"closed_at\": "
                             "\"2026-12-24T12:00:00-03:00\", \"goal_deadline\": \"2026-12-31\"}')", 'monthly_cycles['),
                ('meta-geral', "INSERT INTO meta VALUES('general_closed:base','{\"goal_cents\": 3000000, \"goal_start\": \"2026-10-01\", "
                               "\"deadline\": \"2026-12-31\", \"received_cents\": 0, \"pending_cents\": 0, \"outcome\": \"not_reached\", "
                               "\"closed_at\": \"2026-12-24T12:00:00-03:00\"}')", 'general_goals[')):
            with self.subTest(meta=name):
                approved, report, _ = self.run_check(self.candidate(name, wsgi=on_open(sql)))
                self.assertFalse(approved)
                self.assertFalse(self.rule(report, 'outros_dados')['aprovada'])
                self.assertIn('dados mudados em meta', self.lines(report, 'outros_dados'))
                self.assertFalse(self.rule(report, 'totais')['aprovada'], self.lines(report, 'totais'))
                self.assertIn(total, self.lines(report, 'totais'))

    # ---- achado 7: dados fora das tabelas financeiras ------------------------------------------------------------------
    def test_notes_messages_proposals_and_schema_are_compared(self):
        for name, sql, table in (('notas', 'DELETE FROM entry_notes', 'entry_notes'),
                                 ('mensagens', "DELETE FROM messages WHERE role='assistant'", 'messages'),
                                 ('propostas', "UPDATE proposals SET status='discarded' WHERE status='pending'", 'proposals'),
                                 ('indice', 'DROP INDEX action_events_entity', None)):
            with self.subTest(dado=name):
                approved, report, _ = self.run_check(self.candidate(name, wsgi=on_open(sql)))
                self.assertFalse(approved)
                self.assertFalse(self.rule(report, 'outros_dados')['aprovada'])
                if table:
                    self.assertRegex(self.lines(report, 'outros_dados'), f'troca para a candidata: dados mudados em [^;]*{table}')
                else:
                    self.assertRegex(self.lines(report, 'outros_dados'), r'troca para a candidata: [^|]*esquema: 1 objeto\(s\) removido')

    # ---- encerramento do turno aberto (achados 1, 2, 3, 9 e 16) --------------------------------------------------------
    def assert_closing(self, name, sql, expected, turno='fixo'):
        approved, report, _ = self.run_check(self.candidate(name, domain=after_close(sql)), turno=turno)
        self.assertFalse(approved)
        self.assertFalse(self.rule(report, 'turnos_abertos')['aprovada'])
        self.assertIn(expected, self.lines(report, 'turnos_abertos'))
        return report

    def test_duplicated_entry_on_closing_fails(self):
        self.assert_closing('duplicado', "INSERT INTO ledger SELECT lower(hex(randomblob(16))),source,label,amount_cents,'pending',NULL,"
                                         f"due_on,NULL,created_at,'dup-'||request_key FROM ledger WHERE shift_id={LAST_SHIFT}",
                            '1 com lançamento duplicado ou fora do previsto')

    def test_scheduled_turning_into_received_on_closing_fails(self):
        self.assert_closing('recebido', f"UPDATE ledger SET status='received',received_on=due_on WHERE shift_id={LAST_SHIFT}",
                            '1 com o previsto virando recebido')

    def test_due_date_moved_on_closing_without_payment_date_fails(self):
        self.assert_closing('previsao', f"UPDATE ledger SET due_on=date(due_on,'+1 day') WHERE shift_id={LAST_SHIFT}",
                            '1 com o lançamento reaproveitado mudando')

    def test_agenda_not_concluded_on_closing_fails(self):
        self.assert_closing('agenda', "UPDATE agenda SET payload=json_set(payload,'$.state','confirmed') WHERE "
                                      f"json_extract(payload,'$.entry_id')=(SELECT id FROM ledger WHERE shift_id={LAST_SHIFT})",
                            '1 com a agenda errada')

    def test_hourly_closing_amount_differs_from_the_published_fails(self):
        for name, sql in (('hora-centavo', f'UPDATE ledger SET amount_cents=amount_cents-1 WHERE shift_id={LAST_SHIFT}'),
                          ('hora-dobro', f'UPDATE ledger SET amount_cents=amount_cents*2 WHERE shift_id={LAST_SHIFT}')):
            with self.subTest(mutacao=name):
                self.assert_closing(name, sql, 'encerramento, candidata x publicada (lançamentos, agenda, turno, horas e comissão): 1 diferente(s)',
                                    turno='hora')

    # ---- 2ª rodada, achados 5, 6 e 9: comissão, relatório e meta do mês na virada -------------------------------------
    def test_commission_rounded_down_fails(self):
        mutated = self.candidate('m04', replace=[('calculations.py', 'rounding=ROUND_HALF_UP)) if commission_divisor',
                                                  'rounding=__import__("decimal").ROUND_DOWN)) if commission_divisor')])
        approved, report, _ = self.run_check(mutated)
        self.assertFalse(approved)
        # O turno de ontem (2.035,00 / 33 = 61,667): o detalhe mostrado muda.
        self.assertRegex(self.lines(report, 'lancamentos'), r'na tela, publicada x candidata: [^|]*1 com o detalhe do turno')
        # O turno por hora aberto (680,63 / 33 = 20,625): o encerramento grava outro valor.
        approved, report, _ = self.run_check(mutated, turno='hora')
        self.assertFalse(approved)
        self.assertIn('encerramento, candidata x publicada (lançamentos, agenda, turno, horas e comissão): 1 diferente(s)',
                      self.lines(report, 'turnos_abertos'))

    def test_undated_value_moving_month_in_the_report_fails(self):
        mutated = self.candidate('m09a', replace=[('domain.py', 'known_month = row["received_on"][:7]',
            'known_month = (__import__("datetime").date.fromisoformat(row["received_on"]) - __import__("datetime").timedelta(days=1)).isoformat()[:7]')])
        approved, report, _ = self.run_check(mutated)
        self.assertFalse(approved)
        self.assertFalse(self.rule(report, 'totais')['aprovada'])
        self.assertIn('relatorio[', self.lines(report, 'totais'))

    def test_monthly_goal_by_work_month_fails(self):
        mutated = self.candidate('m05a', replace=[('calculations.py', 'r["status"] == "received" and r["received_on"][:7] == month and r["received_on"] <= day',
                                                   'r["status"] == "received" and (r.get("work_on") or r["received_on"])[:7] == month and r["received_on"] <= day')])
        approved, report, _ = self.run_check(mutated)
        self.assertFalse(approved)
        self.assertIn('monthly_received_cents', self.lines(report, 'totais'))

    # ---- 2ª rodada, achado 1: migração que só acrescenta é aceita; mudança em dado que existia, não -----------------
    def test_additive_migration_is_accepted(self):
        for name, sql in (('tabela-nova', 'CREATE TABLE extra_teste(id TEXT PRIMARY KEY, valor INTEGER NOT NULL); CREATE INDEX extra_teste_valor ON extra_teste(valor);'),
                          # Coluna nova numa tabela que a aplicação grava pelo nome das colunas (workplaces). Em ledger e shifts
                          # a aplicação grava por posição: uma migração ali teria de mudar o código junto.
                          ('coluna-nova', "ALTER TABLE workplaces ADD COLUMN notes TEXT NOT NULL DEFAULT '';"),
                          ('marca-de-migracao', "INSERT INTO meta VALUES('schema_teste','1'); INSERT INTO meta VALUES('auto_backup:antes-teste.sqlite3','{}');")):
            with self.subTest(migracao=name):
                _, report, _ = self.run_check(self.candidate(name, wsgi=on_open(sql)))
                self.assert_only(report)
                # A aplicação continua funcionando com o esquema novo (sem a #47, a regra_45 reprova por outro motivo).
                self.assertIn('cada um no dia dele: 2; 0 sem turno', self.lines(report, 'regra_45'))

    def test_migration_that_changes_existing_data_fails(self):
        for name, sql, rule, expected in (
                ('meta-nova', "INSERT INTO meta VALUES('qualquer_coisa','1');", 'outros_dados', '1 nova(s) fora das marcas de migração'),
                ('meta-alterada', "UPDATE meta SET value='0' WHERE key='seeded';", 'outros_dados', '1 chave(s) alterada(s)'),
                ('coluna-preenchida', "ALTER TABLE workplaces ADD COLUMN notes TEXT; UPDATE workplaces SET mode='hourly' WHERE id='aplus';",
                 'lancamentos', 'tabelas financeiras diferentes: workplaces')):
            with self.subTest(migracao=name):
                approved, report, _ = self.run_check(self.candidate(name, wsgi=on_open(sql)))
                self.assertFalse(approved)
                self.assertFalse(self.rule(report, rule)['aprovada'])
                self.assertIn(expected, self.lines(report, rule))

    def test_370_candidate_with_its_migration(self):
        # A 3.7.0 (PR #53) cria entry_details e client_agreements e grava schema_trabalhos: tudo isso é acréscimo.
        try:
            subprocess.run(['git', '-C', str(REPO), 'rev-parse', '--verify', 'origin/feat/meus-trabalhos-e-ganhos^{commit}'],
                           check=True, capture_output=True)
        except subprocess.CalledProcessError:
            self.skipTest('o branch do PR #53 não está neste clone')
        folder = self.tmp / 'candidata-370'
        if not folder.exists():
            versao_publicada.extract('origin/feat/meus-trabalhos-e-ganhos', folder)
        _, report, _ = self.run_check(folder, mudancas=[CHANGES_37])
        for name in OTHER_RULES:
            self.assertTrue(self.rule(report, name)['aprovada'], name + ': ' + self.lines(report, name))
        self.assertIn('1 marca(s) de migração nova(s)', self.lines(report, 'outros_dados'))
        # A mudança do relatório por dia do trabalho da 3.7.0 só passa declarada.
        self.assertEqual(report['mudancas_aprovadas'].get('29-relatorio-trabalho-sem-dia'), 1)
        _, report, _ = self.run_check(folder, mudancas=[])
        self.assertFalse(self.rule(report, 'totais')['aprovada'])

    # ---- 3ª revisão, altos 1 e 2: a reversão continua gravando, e um gatilho novo aparece ---------------------------------
    def test_column_in_ledger_breaks_the_reverted_published(self):
        mutated = self.candidate('c1', wsgi=on_open("ALTER TABLE ledger ADD COLUMN canal TEXT NOT NULL DEFAULT 'painel';"),
                                 replace=[('*.py', 'INSERT INTO ledger VALUES(?,?,?,?,?,?,?,?,?,?)', LEDGER_NAMED)])
        approved, report, _ = self.run_check(mutated, turno='hora')
        self.assertFalse(approved)
        self.assertFalse(self.rule(report, 'gravacao')['aprovada'])
        self.assertRegex(self.lines(report, 'gravacao'), r'reversão[^|]*; [1-9]\d* falharam ou gravaram diferente')

    def test_new_trigger_fails_even_when_declared(self):
        trigger = "CREATE TRIGGER homolog_t AFTER INSERT ON ledger BEGIN UPDATE ledger SET amount_cents=amount_cents+100 WHERE id=NEW.id; END;"
        mutated = self.candidate('g1', wsgi=on_open(trigger))
        approved, report, _ = self.run_check(mutated, turno='hora')
        self.assertFalse(approved)
        self.assertIn('1 gatilho(s), visão(ões) ou índice(s) financeiro(s) novos não declarados', self.lines(report, 'outros_dados'))
        # Declarado, o gatilho deixa de reprovar o esquema, mas o que ele grava continua errado: lançamento e reversão reprovam.
        declared = self.tmp / 'gatilho-declarado.json'
        declared.write_text(json.dumps({'mudancas': [{'id': 'gatilho-teste', 'tipo': 'esquema.gatilho', 'regra': 'outros_dados', 'objeto': 'homolog_t',
                                                      'decisao': 'teste #55', 'o_que_muda': 'Gatilho de teste.'}]}))
        approved, report, _ = self.run_check(mutated, turno='hora', mudancas=[declared])
        self.assertTrue(self.rule(report, 'outros_dados')['aprovada'], self.lines(report, 'outros_dados'))
        self.assertFalse(self.rule(report, 'gravacao')['aprovada'])
        self.assertRegex(self.lines(report, 'gravacao'), r'[1-9]\d* com resultado da candidata diferente do esperado')
        self.assertRegex(self.lines(report, 'gravacao'), r'reversão[^|]*; [1-9]\d* falharam ou gravaram diferente')

    # ---- 3ª revisão, achado 6: UNIQUE trocado ou removido -----------------------------------------------------------------
    def test_unique_constraints_changed_fail(self):
        for name, sql, expected in (
                ('i1', "DROP INDEX one_open_shift; CREATE INDEX one_open_shift ON shifts(status) WHERE status='open';", '1 alterado(s)'),
                ('i2', 'CREATE TABLE ae_new AS SELECT * FROM action_events; DROP TABLE action_events; ALTER TABLE ae_new RENAME TO action_events; '
                       'CREATE INDEX action_events_entity ON action_events(entity,entity_id);', 'objeto(s) removido(s)')):
            with self.subTest(mutacao=name):
                approved, report, _ = self.run_check(self.candidate(name, wsgi=on_open(sql)))
                self.assertFalse(approved)
                self.assertFalse(self.rule(report, 'outros_dados')['aprovada'])
                self.assertRegex(self.lines(report, 'outros_dados'), r'troca para a candidata: [^|]*esquema: [^|]*' +
                                 (r'1 alterado' if name == 'i1' else r'[1-9]\d* objeto\(s\) removido'))

    # ---- 3ª revisão, achados 7 e 8: dia do trabalho, fim do turno e outro trabalho da agenda -----------------------------
    def test_closing_independent_checks(self):
        for name, sql, expected in (
                ('dia-errado', f"INSERT OR REPLACE INTO job_dates VALUES((SELECT id FROM ledger WHERE shift_id={LAST_SHIFT}),'2026-12-23')",
                 '1 com o dia do trabalho errado'),
                ('fim-errado', f"UPDATE shifts SET ended_at=replace(ended_at,'2026-12-24T','2026-12-25T') WHERE id={LAST_SHIFT}",
                 '1 com o fim do turno errado'),
                ('outro-trabalho', "UPDATE agenda SET payload=json_set(payload,'$.state','worked') WHERE id=(SELECT id FROM agenda "
                                   "WHERE json_extract(payload,'$.state')='confirmed' ORDER BY id LIMIT 1)", '1 com a agenda errada')):
            with self.subTest(mutacao=name):
                approved, report, _ = self.run_check(self.candidate(name, domain=after_close(sql)))
                self.assertFalse(approved)
                self.assertRegex(self.lines(report, 'turnos_abertos'), expected.replace('1 com', '[1-9] com'))

    # ---- 3ª revisão, achado 9: recebimento com valor ------------------------------------------------------------------------
    def test_receipt_with_amount_one_real_less_fails(self):
        mutated = self.candidate('n07', replace=[('domain.py', "changes['amount_cents']=money(values[0])", "changes['amount_cents']=money(values[0])-100")])
        approved, report, _ = self.run_check(mutated)
        self.assertFalse(approved)
        self.assertIn('1 com resultado da candidata diferente do esperado, 1 diferentes da publicada', self.lines(report, 'gravacao'))

    def test_export_losing_a_row_fails(self):
        mutated = self.candidate('n06', cloud="""
_h_export = Store.export
def _h_export_mutado(self):
    result = _h_export(self)
    result["tables"]["ledger"] = result["tables"]["ledger"][:-1]
    return result
Store.export = _h_export_mutado
""")
        approved, report, _ = self.run_check(mutated)
        self.assertFalse(approved)
        self.assertIn('0 com resultado da candidata diferente do esperado, 1 diferentes da publicada', self.lines(report, 'gravacao'))

    # ---- 3ª revisão, achado 5: mudança aprovada declarada ---------------------------------------------------------------------
    def test_report_change_passes_only_when_declared(self):
        mutated = self.candidate('n09', replace=[('domain.py', "                unknown.append(item)\n                if include_unknown:\n",
                                                  "                unknown.append(item)\n                if include_unknown and basis != \"work\":\n")])
        approved, report, _ = self.run_check(mutated, mudancas=[])
        self.assertFalse(approved)
        self.assertIn('|work|com sem dia]', self.lines(report, 'totais'))
        _, report, text = self.run_check(mutated, mudancas=[CHANGES_37])
        self.assertTrue(self.rule(report, 'totais')['aprovada'], self.lines(report, 'totais'))
        self.assertIn('pela mudança aprovada do relatório por dia do trabalho', self.lines(report, 'totais'))
        self.assertIn('[MUDANÇA APROVADA #29 e #59', text)
        self.assertEqual(report['mudancas_aprovadas'].get('29-relatorio-trabalho-sem-dia'), 1)

    # ---- 3ª revisão, achado 11: disco cheio durante a sonda --------------------------------------------------------------------
    def test_disk_full_during_a_probe_is_not_a_candidate_defect(self):
        mutated = self.candidate('disco-sonda', domain=after_close("SELECT 1;") + """
_h_apply3 = Store.apply
def _h_apply_disco(self, proposal_id, *args, **kwargs):
    with self.connection() as _db:
        _row = _db.execute("SELECT payload FROM proposals WHERE id=?", (proposal_id,)).fetchone()
    if _row and _hj.loads(_row["payload"]).get("kind") == "close":
        raise _teste_sqlite.OperationalError("database or disk is full")
    return _h_apply3(self, proposal_id, *args, **kwargs)
import sqlite3 as _teste_sqlite
Store.apply = _h_apply_disco
""")
        with self.assertRaises(homologar.HomologacaoError) as caught:
            self.run_check(mutated, folga_disco=10 ** 15)
        self.assertIn('Faltou espaço em disco', str(caught.exception))
        self.assertEqual(list((self.tmp / 'trabalho').iterdir()), [])

    # ---- achado 5: por hora fora do dia do painel ----------------------------------------------------------------------
    def test_hourly_job_without_shift_on_its_own_day_fails(self):
        approved, report, _ = self.run_check(self.candidate('hora-fora-do-dia', domain=refuse_start('2026-12-23')), day='2026-12-23')
        self.assertFalse(approved)
        self.assertIn('cada um no dia dele: 2; 2 sem turno', self.lines(report, 'regra_45'))

    # ---- achado 10: dados sem sessão -----------------------------------------------------------------------------------
    def test_login_problems_fail(self):
        # Achado 2 (2ª rodada): o dono precisa entrar com a senha certa, a errada não entra e o painel não vai para visitante.
        for name, replace, expected in (
                ('sem-tentativas', [('cloud_app.py', "CREATE TABLE IF NOT EXISTS checking(id TEXT PRIMARY KEY,bucket TEXT NOT NULL,started REAL NOT NULL);",
                                     "CREATE TABLE IF NOT EXISTS checking(id TEXT PRIMARY KEY,bucket TEXT NOT NULL,started REAL NOT NULL);DROP TABLE IF EXISTS attempts;")],
                 'o dono não conseguiu entrar com a senha certa'),
                ('senha-errada', [('cloud_app.py', "        return hmac.compare_digest(digest,self.credentials['password_hash'])", "        return True")],
                 'entrou com a senha errada'),
                ('painel-aberto', [('cloud_app.py', "PUBLIC_ASSETS={'/landing.css'",
                                    "PUBLIC_ASSETS={'/app.js':('app.js','text/javascript; charset=utf-8'),'/landing.css'")],
                 '1 arquivo(s) do painel entregue(s) sem sessão')):
            with self.subTest(mutacao=name):
                approved, report, _ = self.run_check(self.candidate(name, replace=replace))
                self.assertFalse(approved)
                self.assertFalse(self.rule(report, 'acesso')['aprovada'])
                self.assertIn('candidata: ' + expected, self.lines(report, 'acesso'))

    def test_state_without_session_fails(self):
        approved, report, _ = self.run_check(self.candidate('aberta', cloud='\nCloudAuth.valid = lambda self, token, now=None: True\n'))
        self.assertFalse(approved)
        self.assertFalse(self.rule(report, 'acesso')['aprovada'])
        self.assertIn('candidata: /api/state sem sessão respondeu 200 COM dados', self.lines(report, 'acesso'))

    # ---- turno aberto e abertura ---------------------------------------------------------------------------------------
    def test_closing_the_open_shift_on_opening_fails(self):
        approved, report, _ = self.run_check(self.candidate('turno', wsgi=on_open("UPDATE shifts SET status='closed',ended_at=started_at WHERE status='open'")))
        self.assertFalse(approved)
        self.assertIn('troca para a candidata: 0 mudaram, 1 fecharam ou sumiram', self.lines(report, 'turnos_abertos'))

    def test_candidate_that_does_not_start_fails_without_its_message(self):
        approved, report, _ = self.run_check(self.candidate('quebrada', wsgi='\nraise RuntimeError("R$ 250,00 da Central Freela")\n'))
        self.assertFalse(approved)
        self.assertIn('candidata: não subiu (RuntimeError)', self.lines(report, 'abertura'))
        self.assertIn('sem verificação', self.lines(report, 'regra_45'))

    # ---- achado 17: candidata lenta ou travada -------------------------------------------------------------------------
    def test_slow_candidate_fails(self):
        approved, report, _ = self.run_check(self.candidate('lenta', wsgi='\nimport time as _t\n_t.sleep(20)\n'))
        self.assertFalse(approved)
        self.assertIn('MAIS LENTA', self.lines(report, 'abertura'))

    def test_stuck_candidate_fails_within_the_time_limit(self):
        started = time.monotonic()
        approved, report, _ = self.run_check(self.candidate('travada', wsgi='\nimport time as _t\n_t.sleep(120)\n'), tempo_limite=4)
        self.assertFalse(approved)
        self.assertIn('candidata: não subiu (tempo esgotado (4 s))', self.lines(report, 'abertura'))
        self.assertLess(time.monotonic() - started, 60)


@full_run
class FormAndGoalProbeTest(Base):
    """Antes da 4ª revisão: as mutações m02 (o formulário ignora o lançamento do turno, a duplicidade da #58 na ordem inversa) e
    m10 (meta mensal sem backup) aprovavam. As sondas do formulário e da meta mensal precisam reprovar as duas."""

    FORM_ANCHOR = 'self._same_day_entries(db, source, work_on, category=category)'

    def with_question(self):
        """Código com a pergunta do formulário (#58): esta árvore, se já tem a #58; senão, a ponta do PR #47, se estiver no clone."""
        if HAS_58:
            return REPO
        try:
            subprocess.run(['git', '-C', str(REPO), 'rev-parse', '--verify', 'origin/fix/turno-valor-fixo^{commit}'], check=True, capture_output=True)
        except subprocess.CalledProcessError:
            return None
        folder = self.tmp / 'candidata-47-formulario'
        if not folder.exists():
            versao_publicada.extract('origin/fix/turno-valor-fixo', folder)
        return folder if self.FORM_ANCHOR in (folder / 'domain.py').read_text() else None

    def mutate(self, source, name, replace):
        folder = self.tmp / ('candidata-' + name)
        if not folder.exists():
            copy_code(source, folder)
            for file, old, new in replace:
                text = (folder / file).read_text()
                self.assertEqual(text.count(old), 1, f'mutação {name} sem o trecho em {file}')
                (folder / file).write_text(text.replace(old, new))
        return folder

    def failed(self, report):
        return sorted(name for name, rule in report['regras'].items() if not rule['aprovada'])

    def test_form_after_the_shift_requires_the_question(self):
        # Com as mudanças da 3.6.0, que exigem a pergunta: sem a #58 (a main), o formulário lança de novo o trabalho do turno
        # encerrado, sem perguntar; o verificador reprova a gravação. Com a #58, aprova.
        for turno in ('fixo', 'hora-pago-parcial'):
            with self.subTest(turno=turno):
                _, report, text = self.run_check(self.current, turno=turno, mudancas=[CHANGES_36])
                lines = self.lines(report, 'gravacao')
                self.assertIn('1 turno(s) aberto(s) encerrado(s) antes e 1 já encerrado(s); "Sim" e "Não" em cada): 4 sonda(s)', lines)
                self.assertRegex(lines, r'reversão[^|]*; 0 falharam')
                if HAS_58:
                    self.assert_only(report)
                    self.assertIn('0 sem a pergunta "É o mesmo trabalho?"', lines)
                else:
                    self.assert_only(report, 'gravacao', *(('turnos_abertos',) if turno == 'hora-pago-parcial' else ()))
                    # No pago em parte durante o turno, a main recusa o encerramento (a turnos_abertos já reprova): sobra o turno encerrado.
                    closing_refused = 2 if turno == 'hora-pago-parcial' else 0
                    self.assertIn(f'{closing_refused} com o encerramento antes recusado', lines)
                    self.assertIn(f'{4 - closing_refused} sem a pergunta "É o mesmo trabalho?"', lines)
                    self.assertRegex(lines, r'[1-9] com lançamento duplicado; [1-9] com a soma mudando no "Sim"')
                    self.assertIn('0 diferentes da publicada, 4 sem comparação declarada', lines)
                    self.assertIn('Ocorreu 0 vez(es)', text)

    def test_m02_form_ignoring_the_shift_entry_fails(self):
        source = self.with_question()
        if source is None:
            self.skipTest('nem esta árvore nem a ponta do PR #47 (neste clone) têm a pergunta do formulário')
        mutated = self.mutate(source, 'm02', [('domain.py', self.FORM_ANCHOR,
                                               f"[r for r in {self.FORM_ANCHOR} if not r['shift_id']]")])
        for turno in ('fixo', 'hora', 'hora-pago-parcial'):
            with self.subTest(turno=turno):
                approved, report, _ = self.run_check(mutated, turno=turno, mudancas=[CHANGES_36])
                self.assertFalse(approved)
                self.assertIn('gravacao', self.failed(report))
                self.assertEqual([r for r in self.failed(report) if r not in ('gravacao', 'regra_45')], [])
                lines = self.lines(report, 'gravacao')
                self.assertRegex(lines, r'[1-9] sem a pergunta "É o mesmo trabalho\?"|[1-9] sem o lançamento do turno entre os candidatos')
                self.assertRegex(lines, r'[1-9] com lançamento duplicado; [1-9] com a soma mudando no "Sim"')
        # Sem a mutação, a mesma árvore aprova a gravação.
        _, report, _ = self.run_check(source if source != REPO else self.current, mudancas=[CHANGES_36])
        self.assertTrue(self.rule(report, 'gravacao')['aprovada'], self.lines(report, 'gravacao'))

    def test_m10_goal_without_backup_fails(self):
        backup = ("                with sqlite3.connect(self.db_path) as source, sqlite3.connect(backup_path) as dest:\n"
                  "                    source.backup(dest)\n")
        refusal = ("                raise MonthlyGoalError('Não foi possível fazer o backup. Nenhuma meta foi alterada.') from None\n"
                   "            register_backup(db, backup_path)\n")
        for name, replace, expected in (
                ('m10', [('monthly_goals.py', backup, "                with sqlite3.connect(':memory:') as source, sqlite3.connect(':memory:') as dest:\n"
                                                      "                    pass\n"),
                         ('monthly_goals.py', '                backup_path.chmod(0o600)\n', '                pass\n'),
                         ('monthly_goals.py', '            register_backup(db, backup_path)\n', '            pass\n')],
                 ('1 sem exatamente um backup novo', '1 aceita(s) sem poder fazer backup', '1 com a meta ou os dados mudando sem backup')),
                ('m10-backup-vazio', [('monthly_goals.py', '                    source.backup(dest)\n',
                                       "                    dest.execute('CREATE TABLE vazio(x)')\n")],
                 ('1 com backup sem integrity_check ok ou incompleto',)),
                ('m10-ignora-falha', [('monthly_goals.py', refusal, '                pass\n'
                                                                    '            if backup_path.exists(): register_backup(db, backup_path)\n')],
                 ('1 aceita(s) sem poder fazer backup', '1 com a meta ou os dados mudando sem backup'))):
            with self.subTest(mutacao=name):
                approved, report, _ = self.run_check(self.mutate(REPO, name, replace))
                self.assertFalse(approved)
                self.assert_only(report, 'gravacao')
                for line in expected:
                    self.assertIn(line, self.lines(report, 'gravacao'))
        _, report, _ = self.run_check(self.current)
        self.assertIn('meta mensal pela tela: 2 sonda(s); 0 sem mês disponível; 0 recusada(s)', self.lines(report, 'gravacao'))


@full_run
class CommandLineTest(Base):
    def cli(self, *extra, cwd=None, candidate=None):
        # As mudanças da 3.6.0, como na hospedagem (a candidata com a #58 pergunta no formulário, e isso só passa declarado).
        changes = [] if '--mudancas-aprovadas' in extra else ['--mudancas-aprovadas', str(self.changes)]
        args = ['--dados', str(self.base()), '--publicada', str(self.code), '--candidata', str(candidate or self.current),
                '--dia', base_dono.HOJE, '--hora', '12:00', *changes, *extra]
        output = io.StringIO()
        previous = os.getcwd()
        try:
            if cwd:
                os.chdir(cwd)
            with redirect_stdout(output):
                code = homologar.main(args)
        finally:
            os.chdir(previous)
        return code, output.getvalue()

    def test_exit_codes(self):
        work = self.tmp / 'trabalho-cli'
        work.mkdir()
        self.assertEqual(self.cli('--trabalho', str(work))[0], 0 if HAS_45 else 1)
        broken = self.candidate('valor-cli', wsgi=on_open(f'UPDATE ledger SET amount_cents=amount_cents+1 WHERE id={FIRST_SCHEDULED}'))
        self.assertEqual(self.cli('--trabalho', str(work), candidate=broken)[0], 1)
        code, text = self.cli('--trabalho', str(work), candidate=self.tmp / 'nao-existe')
        self.assertEqual(code, 1)
        self.assertIn('Nenhuma cópia do banco tinha sido feita.', text)
        self.assertEqual(list(work.iterdir()), [])

    def test_relative_work_folder(self):
        # Achado 20: --trabalho relativo (Python antes de 3.12 não resolvia o caminho do filho).
        (self.tmp / 'relativo').mkdir()
        code, text = self.cli('--trabalho', 'relativo', cwd=self.tmp)
        self.assertEqual(code, 0 if HAS_45 else 1, text)
        self.assertNotIn('não subiu', text)
        self.assertEqual(list((self.tmp / 'relativo').iterdir()), [])

    def test_not_enough_disk_space_is_not_a_candidate_defect(self):
        # Achado 23: falta de espaço tem mensagem própria e nada é testado.
        work = self.tmp / 'trabalho-disco'
        work.mkdir()
        usage = namedtuple('usage', 'total used free')
        with patch.object(homologar.shutil, 'disk_usage', return_value=usage(10 ** 9, 10 ** 9 - 1024, 1024)):
            code, text = self.cli('--trabalho', str(work))
        self.assertEqual(code, 1)
        self.assertIn('Espaço livre insuficiente', text)
        self.assertIn('Nada foi testado', text)
        self.assertEqual(list(work.iterdir()), [])

    def test_disk_full_while_copying_has_its_own_message(self):
        # Achado 8 (2ª rodada): disco cheio na própria cópia do banco.
        work = self.tmp / 'trabalho-disco-cheio'
        work.mkdir()
        self.base()

        def full(source, target):
            raise sqlite3.OperationalError('database or disk is full')

        with patch.object(homologar, 'backup_database', side_effect=full):
            code, text = self.cli('--trabalho', str(work))
        self.assertEqual(code, 1)
        self.assertIn('Faltou espaço em disco', text)
        self.assertIn('não é um defeito da candidata', text)
        self.assertNotIn('OperationalError', text)
        self.assertEqual(list(work.iterdir()), [])

    def test_child_arguments_go_through_a_private_file(self):
        # Achado 22: nada das sondas na linha de comando do filho; o arquivo é 0600.
        seen = []
        real = subprocess.Popen

        def spy(command, *args, **kwargs):
            if homologar.CHILD in command:
                path = Path(command[-1])
                seen.append((list(command), oct(path.stat().st_mode & 0o777), len(path.read_text())))
            return real(command, *args, **kwargs)

        work = self.tmp / 'trabalho-args'
        work.mkdir()
        self.base()  # criada antes: só os filhos do verificador passam pelo espião
        with patch.object(homologar.subprocess, 'Popen', side_effect=spy):
            self.cli('--trabalho', str(work))
        self.assertTrue(seen)
        for command, mode, size in seen:
            self.assertEqual(mode, '0o600')
            self.assertLess(len(command[-1]), 400)
            self.assertNotIn('sondas', ' '.join(command[5:]))
        self.assertTrue(any(size > 1000 for _, _, size in seen), 'as sondas foram pelo arquivo')


@full_run
class ProcessTest(Base):
    """O verificador como processo: sinais, filho órfão e cópias antigas (achados 11 e 21)."""

    def start(self, work, candidate):
        args = [sys.executable, str(REPO / 'scripts' / 'homologar.py'), '--dados', str(self.base()), '--publicada', str(self.code),
                '--candidata', str(candidate), '--dia', base_dono.HOJE, '--hora', '12:00', '--trabalho', str(work)]
        return subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)

    def wait_for_child(self, work, limit=60):
        end = time.monotonic() + limit
        while time.monotonic() < end:
            if self.children(work):
                return True
            time.sleep(0.1)
        return False

    def children(self, work):
        found = subprocess.run(['pgrep', '-f', str(work) + '/' + homologar.PREFIX], capture_output=True, text=True).stdout.split()
        return [pid for pid in found if pid.isdigit()]

    def test_second_signal_during_cleanup_still_removes_the_copy(self):
        work = self.tmp / 'trabalho-sinal'
        work.mkdir()
        slow = self.candidate('sinal', wsgi='\nimport time as _t\n_t.sleep(30)\n')
        # Segundo sinal logo depois do primeiro (sem espera) e repetido; várias vezes cada par (achado 7 da 2ª rodada).
        pairs = ((signal.SIGINT, signal.SIGINT), (signal.SIGTERM, signal.SIGHUP), (signal.SIGHUP, signal.SIGINT), (signal.SIGTERM, signal.SIGTERM))
        for first, second in pairs:
            for attempt in range(3):
                with self.subTest(sinais=(first.name, second.name), vez=attempt):
                    process = self.start(work, slow)
                    self.assertTrue(self.wait_for_child(work), 'o filho não começou')
                    os.kill(process.pid, first)
                    for _ in range(20):
                        try:
                            os.kill(process.pid, second)
                        except ProcessLookupError:
                            break
                        time.sleep(0.002)
                    out, err = process.communicate(timeout=60)
                    self.assertEqual(process.returncode, 1)
                    # 3ª revisão, achado 12: nada de "Signal ... ignored due to race condition" no console.
                    self.assertNotIn('Traceback', err)
                    self.assertEqual(list(work.iterdir()), [], 'a cópia ficou no disco')
                    self.assertIn('A cópia temporária foi apagada.', out)
                    # Achado 10: o verificador espera o filho morrer antes de sair.
                    self.assertEqual(self.children(work), [], 'ficou um filho vivo depois do fim do verificador')

    def test_dead_verifier_leaves_no_orphan_and_the_next_run_removes_its_copy(self):
        work = self.tmp / 'trabalho-morto'
        work.mkdir()
        process = self.start(work, self.candidate('morto', wsgi='\nimport time as _t\n_t.sleep(30)\n'))
        self.assertTrue(self.wait_for_child(work))
        process.kill()
        process.wait()
        end = time.monotonic() + 10
        while self.children(work) and time.monotonic() < end:
            time.sleep(0.2)
        self.assertEqual(self.children(work), [], 'o filho continuou vivo depois do verificador')
        left = [p.name for p in work.iterdir()]
        self.assertEqual(len(left), 1, 'a execução morta deixa a cópia (SIGKILL não deixa apagar)')
        output = io.StringIO()
        with redirect_stdout(output):
            homologar.homologar(self.base(), self.code, self.current, dia=base_dono.HOJE, hora='12:00', trabalho=work)
        self.assertIn('Aviso: 1 cópia(s) deixada(s) por uma homologação interrompida foram apagadas', output.getvalue())
        self.assertEqual(list(work.iterdir()), [])


class FixtureTest(unittest.TestCase):
    """Achado 19: a base nasce com qualquer "hoje" e uma falha não deixa banco parcial."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix='teste-base-dono-'))
        cls.addClassCleanup(shutil.rmtree, cls.tmp, True)
        cls.code = cls.tmp / 'codigo'
        versao_publicada.extract(versao_publicada.BASE_COMMIT, cls.code)

    def test_any_today(self):
        for day in ('2026-11-30', '2026-12-01', '2026-12-14', '2027-01-02', '2027-03-01'):
            with self.subTest(hoje=day):
                self.assertEqual(base_dono.criar(self.code, self.tmp / ('dados-' + day), hoje=day)['lancamentos'], 16)

    def test_failure_leaves_nothing(self):
        broken = self.tmp / 'codigo-quebrado'
        shutil.copytree(self.code, broken)
        with (broken / 'domain.py').open('a') as code:
            code.write('\nStore.add_workplace = lambda self, a: (_ for _ in ()).throw(ValueError("quebrado"))\n')
        target = self.tmp / 'dados-quebrados'
        with self.assertRaises(SystemExit):
            base_dono.criar(broken, target)
        self.assertFalse(target.exists())
        self.assertEqual([p.name for p in self.tmp.iterdir() if p.name.startswith('.base-parcial-')], [])


class ProbeRuleTest(unittest.TestCase):
    """Conferências próprias das sondas do formulário e da meta mensal, com respostas montadas à mão."""

    def row(self, valor, situacao, turno=None, trabalho='2026-12-24'):
        return {'valor': valor, 'prevista': None, 'tipo': 'freelance', 'forma': None, 'situacao': situacao, 'recebido_em': None,
                'trabalho': trabalho, 'turno': turno}

    def form(self, resposta, depois, perguntas=({'candidatos': 1, 'sim': True, 'refeita': False},)):
        antes = {'lancamentos': {'t': self.row(5000, 'pending', 's1'), 'o': self.row(1000, 'received')}, 'agenda': {}, 'turnos': {}}
        probe = {'tipo': 'formulario', 'resposta': resposta, 'turno': 's1', 'dia': '2026-12-24', 'aberto': True}
        answer = {'aceito': True, 'status': 200, 'perguntas': list(perguntas), 'antes': antes,
                  'depois': {'lancamentos': depois, 'agenda': {}, 'turnos': {}}, 'encerrou': 200, 'titular': True, 'valor': 5000}
        return probe, answer

    def test_form_yes_marks_the_shift_entry_without_a_new_one(self):
        approved = homologar.Approved([{'id': 'x', 'tipo': 'formulario.pergunta_mesmo_trabalho'}])
        received = dict(self.row(5000, 'received', 's1'), recebido_em='2026-12-24')
        probe, answer = self.form('sim', {'t': received, 'o': self.row(1000, 'received')})
        self.assertFalse(any(homologar.form_problems(probe, answer, approved).values()))
        self.assertEqual(approved.count, {'x': 1})
        probe, answer = self.form('sim', {'t': received, 'o': self.row(1000, 'received'), 'n': self.row(5000, 'received')})
        problems = homologar.form_problems(probe, answer, approved)
        self.assertEqual((problems['duplicado'], problems['soma_mudou']), (1, 1))
        probe, answer = self.form('sim', {'t': self.row(5000, 'pending', 's1'), 'o': self.row(1000, 'received'), 'n': self.row(5000, 'received')}, ())
        self.assertEqual(homologar.form_problems(probe, answer, approved)['sem_pergunta'], 1)
        # Sem a mudança declarada, a pergunta não é exigida (a comparação com a publicada decide) e, se aparece, não está aprovada.
        probe, answer = self.form('sim', {'t': received, 'o': self.row(1000, 'received')})
        self.assertEqual(homologar.form_problems(probe, answer, homologar.Approved())['pergunta_nao_declarada'], 1)

    def test_form_no_creates_exactly_one_received_entry(self):
        approved = homologar.Approved([{'id': 'x', 'tipo': 'formulario.pergunta_mesmo_trabalho'}])
        before = {'t': self.row(5000, 'pending', 's1'), 'o': self.row(1000, 'received')}
        probe, answer = self.form('nao', dict(before, n=self.row(5000, 'received')), ({'candidatos': 1, 'sim': False, 'refeita': False},))
        self.assertFalse(any(homologar.form_problems(probe, answer, approved).values()))
        probe, answer = self.form('nao', dict(before, n=self.row(4900, 'received')), ({'candidatos': 1, 'sim': False, 'refeita': False},))
        self.assertEqual(homologar.form_problems(probe, answer, approved)['novo_errado'], 1)
        probe, answer = self.form('nao', dict(before, t=self.row(5000, 'cancelled', 's1'), n=self.row(5000, 'received')),
                                  ({'candidatos': 1, 'sim': False, 'refeita': False},))
        self.assertEqual(homologar.form_problems(probe, answer, approved)['outro_mudou'], 1)

    def meta(self, variante, aceito, **meta):
        facts = {'lancamentos': {}, 'agenda': {}, 'turnos': {}}
        return {'tipo': 'meta', 'variante': variante}, {'aceito': aceito, 'status': 200 if aceito else 400, 'perguntas': [],
                                                        'antes': facts, 'depois': facts, 'meta': meta}

    def test_goal_needs_one_valid_backup_and_is_refused_without_one(self):
        good = dict(acao='update', bloqueada=None, novos_backups=1, integros=1, mudou=True, valor_pedido=True)
        self.assertFalse(any(homologar.meta_problems(*self.meta('normal', True, **good)).values()))
        self.assertEqual(homologar.meta_problems(*self.meta('normal', True, **dict(good, novos_backups=0, integros=0)))['sem_backup'], 1)
        self.assertEqual(homologar.meta_problems(*self.meta('normal', True, **dict(good, integros=0)))['backup_invalido'], 1)
        refused = dict(acao='update', bloqueada=True, novos_backups=0, integros=0, mudou=False, valor_pedido=False)
        self.assertFalse(any(homologar.meta_problems(*self.meta('bloqueada', False, **refused)).values()))
        problems = homologar.meta_problems(*self.meta('bloqueada', True, **dict(refused, mudou=True)))
        self.assertEqual((problems['aceita_sem_backup'], problems['mudou_sem_backup']), (1, 1))
        # Pasta de backups que continua gravável (por exemplo, rodando como root): sem verificação, reprova.
        self.assertEqual(homologar.meta_problems(*self.meta('bloqueada', False, **dict(refused, bloqueada=False)))['sem_bloqueio'], 1)
        self.assertEqual(homologar.meta_problems(*self.meta('normal', False, sem_mes=True))['sem_mes'], 1)


class RuleTest(unittest.TestCase):
    """As regras, com respostas montadas à mão (independem do código presente)."""

    def facts(self):
        return {'agenda': {'fixo': {'state': 'confirmed', 'workplace_id': 'c1', 'date': '2026-12-24', 'entry_id': 'e1', 'place': 'Cliente 1'},
                           'hora': {'state': 'confirmed', 'workplace_id': 'c2', 'date': '2026-12-26', 'place': 'Cliente 2'},
                           'sem-valor': {'state': 'confirmed', 'workplace_id': 'c3', 'date': '2026-12-25', 'place': 'Cliente 3'},
                           'feito': {'state': 'worked', 'workplace_id': 'c2', 'date': '2026-12-20', 'place': 'Cliente 2'}},
                'lancamentos': {'e1': {'valor': 25000, 'prevista': '2026-12-31', 'forma': None, 'tipo': None, 'situacao': 'scheduled',
                                       'recebido_em': None, 'trabalho': '2026-12-24', 'turno': None, 'criado': '2026-12-20T10:00:00-03:00',
                                       'origem': 'Cliente 1'}},
                'clientes': {'c1': {'id': 'c1', 'mode': 'fixed', 'amount_cents': 25000, 'category': 'freelance'},
                             'c2': {'id': 'c2', 'mode': 'hourly', 'amount_cents': 2200, 'category': 'freelance'},
                             'c3': {'id': 'c3', 'mode': 'fixed', 'amount_cents': 0, 'category': 'freelance'}},
                'turnos_abertos': {}, 'mudancas_de_forma': {}}

    def evaluate(self, fixed_accepted, hourly_accepted, modes=None):
        facts = self.facts()
        modes = {'fixo': 'fixed', 'hora': 'hourly', 'sem-valor': 'fixed', 'feito': 'hourly', **(modes or {})}
        summary = {'agenda': {ident: {'forma': mode, 'pago_antes': False} for ident, mode in modes.items()}}
        probes, classes = homologar.plan_probes(facts, summary)
        self.assertEqual(sorted((p['trabalho'], p['tipo']) for p in probes), [('fixo', 'recusa'), ('hora', 'aceite'), ('sem-valor', 'recusa')])
        answers = [{'aceito': fixed_accepted if p['tipo'] == 'recusa' else hourly_accepted} for p in probes]
        return homologar.rule_45(facts, summary, probes, classes, answers), probes

    def test_rule_45(self):
        self.assertTrue(self.evaluate(False, True)[0][0])
        (ok, lines), _ = self.evaluate(True, True)
        self.assertFalse(ok)
        self.assertIn('2 aceitaram turno pela agenda', lines[0])
        # Achado 5: o por hora é sondado no dia dele, não só no dia do painel.
        (ok, lines), probes = self.evaluate(False, False)
        self.assertFalse(ok)
        self.assertIn('1 sem turno', lines[1])
        self.assertEqual(next(p for p in probes if p['trabalho'] == 'hora')['relogio'], '2026-12-26T20:00:00')
        # pay_mode conferido em todos os trabalhos, também nos concluídos.
        (ok, lines), _ = self.evaluate(False, True, {'feito': 'fixed'})
        self.assertFalse(ok)
        self.assertIn('4 trabalhos, 3 certas, 1 erradas', lines[2])

    def test_fixed_probe_always_sends_an_amount(self):
        # Achado 6: sem valor, a recusa "Informe o valor combinado" passaria por recusa certa.
        _, probes = self.evaluate(False, True)
        fixed = {p['trabalho']: p['pedido']['fixed_amount'] for p in probes if p['tipo'] == 'recusa'}
        self.assertEqual(fixed, {'fixo': '250.00', 'sem-valor': homologar.FICTITIOUS_AGREED})

    def test_expected_mode_comes_from_the_recorded_job(self):
        facts = self.facts()
        job = facts['agenda']['fixo']
        self.assertEqual(homologar.expected_mode(facts, job), 'fixed')
        facts['clientes']['c1']['mode'] = 'hourly'
        facts['mudancas_de_forma']['c1'] = [('2026-12-21T09:00:00-03:00', '{"mode": "fixed", "amount_cents": 25000}')]
        self.assertEqual(homologar.expected_mode(facts, job), 'fixed')
        facts['lancamentos']['e1']['forma'] = ['hourly', 2200, None, 'c1']
        self.assertEqual(homologar.expected_mode(facts, job), 'hourly')

    def test_table_comparison_counts_only_existing_columns_and_data(self):
        before = {'colunas': ['id', 'mode'], 'linhas': [{'id': 'a', 'mode': 'fixed'}]}
        self.assertFalse(homologar.table_changed(before, {'colunas': ['id', 'mode', 'notes'], 'linhas': [{'id': 'a', 'mode': 'fixed', 'notes': ''}]}))
        self.assertTrue(homologar.table_changed(before, {'colunas': ['id', 'mode'], 'linhas': [{'id': 'a', 'mode': 'hourly'}]}))
        self.assertTrue(homologar.table_changed(before, {'colunas': ['id'], 'linhas': [{'id': 'a'}]}))
        # Tabela financeira que não existia (a 3.5.0 criou entry_terms): só pode nascer vazia.
        self.assertFalse(homologar.table_changed(None, {'colunas': ['entry_id'], 'linhas': []}))
        self.assertTrue(homologar.table_changed(None, {'colunas': ['entry_id'], 'linhas': [{'entry_id': 'x'}]}))
        meta = lambda **values: {'colunas': ['key', 'value'], 'linhas': [{'key': k, 'value': v} for k, v in values.items()]}
        self.assertEqual(homologar.meta_changes(meta(seeded='1'), meta(seeded='1', schema_trabalhos='1')), (0, 0, 0, 1))
        self.assertEqual(homologar.meta_changes(meta(seeded='1'), meta(seeded='0', outra='1')), (1, 0, 1, 0))

    def test_declared_changes_are_validated(self):
        folder = Path(tempfile.mkdtemp(prefix='teste-mudancas-'))
        self.addCleanup(shutil.rmtree, folder, True)
        good = {'id': 'x', 'tipo': 'relatorio.trabalho_valores_sem_dia', 'regra': 'totais', 'decisao': 'issue #29', 'o_que_muda': 'Texto.'}
        for name, entry in (('tipo', {**good, 'tipo': 'qualquer'}), ('regra', {**good, 'regra': 'lancamentos'}),
                            ('issue', {**good, 'decisao': 'sem issue'}), ('campo', {k: v for k, v in good.items() if k != 'o_que_muda'}),
                            ('objeto', {**good, 'tipo': 'esquema.gatilho', 'regra': 'outros_dados'})):
            with self.subTest(erro=name):
                path = folder / (name + '.json')
                path.write_text(json.dumps({'mudancas': [entry]}))
                with self.assertRaises(homologar.HomologacaoError):
                    homologar.load_changes([path])
        approved = homologar.load_changes([CHANGES_36, CHANGES_37])
        self.assertFalse(approved.allows('esquema.gatilho', 'qualquer'))
        self.assertTrue(approved.allows('relatorio.trabalho_valores_sem_dia'))
        self.assertIn('Ocorreu 1 vez(es)', ' '.join(approved.lines()))

    def test_schema_changes_see_unique_and_triggers(self):
        def definition(sql):
            db = sqlite3.connect(':memory:')
            db.executescript(sql)
            return homologar.schema_definition(db)
        base = "CREATE TABLE shifts(id TEXT PRIMARY KEY, status TEXT); CREATE UNIQUE INDEX one_open_shift ON shifts(status) WHERE status='open';"
        before = definition(base)
        self.assertEqual(homologar.schema_changes(before, definition(base + 'ALTER TABLE shifts ADD COLUMN x TEXT;'))['acrescimos'], 1)
        self.assertEqual(homologar.schema_changes(before, definition(base.replace('UNIQUE INDEX', 'INDEX')))['alterados'], 1)
        self.assertEqual(homologar.schema_changes(before, definition(base.replace(' PRIMARY KEY', '')))['removidos'], 1)
        changed = homologar.schema_changes(before, definition(base + 'CREATE TRIGGER t AFTER INSERT ON shifts BEGIN SELECT 1; END;'))
        self.assertEqual(changed['nao_declarados'], 1)
        changed = homologar.schema_changes(before, definition(base + 'CREATE INDEX shifts_x ON shifts(id);'), homologar.Approved(), ('shifts',))
        self.assertEqual(changed['nao_declarados'], 1)

    def test_ledger_changes_count_each_field(self):
        before = {'a': {'valor': 1, 'prevista': '2026-12-01', 'forma': None, 'tipo': 'freelance', 'situacao': 'pending', 'recebido_em': None, 'trabalho': None}}
        after = {'a': {**before['a'], 'valor': 2, 'tipo': 'salary'}, 'b': dict(before['a'])}
        counts, new, gone = homologar.ledger_changes(before, after)
        self.assertEqual((counts['valor'], counts['tipo'], counts['prevista'], new, gone), (1, 1, 0, 1, 0))


class WorkflowTest(unittest.TestCase):
    """Achados 12 a 15, 24 a 26: o que o workflow e os testes de navegador fazem com o rótulo e no push."""

    def setUp(self):
        self.workflow = (REPO / '.github' / 'workflows' / 'homologacao.yml').read_text()

    def test_label_events_and_bases(self):
        # A homologação em si não roda em evento de rótulo; o workflow de rótulos a dispara só para muda-computador e deploy.
        self.assertRegex(self.workflow, r'types:\s*\[opened, synchronize, reopened\]')
        self.assertIn('workflow_dispatch:', self.workflow)
        labels = (REPO / '.github' / 'workflows' / 'homologacao-rotulos.yml').read_text()
        self.assertRegex(labels, r'types:\s*\[labeled, unlabeled\]')
        self.assertIn("if: github.event.label.name == 'muda-computador' || github.event.label.name == 'deploy'", labels)
        self.assertIn('gh workflow run homologacao.yml', labels)
        self.assertIn('MOBILE_BASE_REF=HEAD', self.workflow)          # rótulo: ainda confere a ida e volta celular/computador
        self.assertIn('MOBILE_BASE_REF="$GITHUB_SHA"', self.workflow)  # push na main
        self.assertIn('GITHUB_STEP_SUMMARY', self.workflow)
        self.assertNotRegex(self.workflow, r'muda-computador[^\n]*\n[^\n]*exit 0')

    def test_mobile_layout_runs_on_macos_only_when_needed(self):
        # Custo (2ª rodada, achado 3): macOS só no push para a main, no disparo manual e em PR com o rótulo deploy.
        self.assertIn('macos-latest', self.workflow)
        self.assertRegex(self.workflow, r'macos[\s\S]*tests/browser/mobile-layout\.cjs')
        self.assertIn("if: needs.contexto.outputs.macos == 'true'", self.workflow)
        self.assertIn('*,deploy,*) deploy=true', self.workflow)
        self.assertRegex(self.workflow, r'navegador-macos:[\s\S]*?timeout-minutes: 10')

    def test_mobile_layout_baseline_variable_and_zero_checks(self):
        source = (REPO / 'tests' / 'browser' / 'mobile-layout.cjs').read_text()
        self.assertNotIn('baselineRef=process.env.MOBILE_BASE_REF', source)
        self.assertIn('const baselineRef=process.env.MOBILE_LAYOUT_BASELINE_REF;', source)
        self.assertRegex(source, r'0 conferências|no checks ran')


if __name__ == '__main__':
    unittest.main()
