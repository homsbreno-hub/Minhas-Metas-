"""Issue #49 (regra do dono, 29/12/2026): nenhum texto de tela ou do chat usa "~" ou "≈" para aproximar um número, nem a
abreviação "p/". Usa "uns", "cerca de" ou o número exato. A varredura lê o código da interface e das respostas do chat."""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
FILES = sorted([*ROOT.glob('static/*.js'), *ROOT.glob('static/*.html'), ROOT / 'chat_rules.py', ROOT / 'ai_agent.py',
                ROOT / 'calculations.py', ROOT / 'earnings.py', ROOT / 'monthly_goals.py', ROOT / 'general_goals.py'])
FORBIDDEN = [('≈', re.compile('≈')), ('~ antes de número', re.compile(r'~\s?(?:R\$|\d)')), ('p/', re.compile(r'(?<![\w/])p/ '))]


class TextosSemAproximacao(unittest.TestCase):
    def test_sem_til_aproximado_nem_abreviacao(self):
        achados = []
        for path in FILES:
            if not path.exists():
                continue
            for number, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
                for label, pattern in FORBIDDEN:
                    if pattern.search(line):
                        achados.append(f'{path.relative_to(ROOT)}:{number}: {label}')
        self.assertEqual(achados, [])


if __name__ == '__main__':
    unittest.main()
