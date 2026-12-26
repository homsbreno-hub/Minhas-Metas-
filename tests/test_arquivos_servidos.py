"""Todo arquivo de static/ que o painel, a hospedagem ou a consulta pública listam para servir existe (limpeza da #16).

Um nome listado sem arquivo, como era "/lion.svg" em server.py, fazia o pedido dar erro 500 na nuvem em vez de 404.
"""
import ast
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / 'static'


def panel_files():
    """Os arquivos do dicionário allowed_files de server.py (lido do código, sem abrir o servidor)."""
    for node in ast.walk(ast.parse((ROOT / 'server.py').read_text(encoding='utf-8'))):
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'allowed_files' for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError('allowed_files não encontrado em server.py')


class ServedFilesExistTest(unittest.TestCase):
    def test_every_file_listed_by_the_panel_exists(self):
        files = panel_files()
        self.assertIn('/app.js', files)
        missing = sorted(path for path, name in files.items() if not (STATIC / name).is_file())
        self.assertEqual(missing, [], 'listados em server.py sem arquivo em static/')

    def test_every_file_listed_by_the_cloud_and_the_public_page_exists(self):
        script = ('import json, sys; sys.path.insert(0, "."); import cloud_app, public_server; '
                  'print(json.dumps({"publico": {p: n for p, (n, _) in cloud_app.PUBLIC_ASSETS.items()}, '
                  '"nuvem": cloud_app.CLOUD_ASSETS, "consulta": public_server.FILES}))')
        listed = subprocess.run([sys.executable, '-c', script], cwd=str(ROOT), capture_output=True, text=True, timeout=120)
        self.assertEqual(listed.returncode, 0, listed.stderr)
        for group, files in json.loads(listed.stdout).items():
            with self.subTest(group=group):
                self.assertTrue(files)
                self.assertEqual(sorted(p for p, n in files.items() if not (STATIC / n).is_file()), [])


if __name__ == '__main__':
    unittest.main()
