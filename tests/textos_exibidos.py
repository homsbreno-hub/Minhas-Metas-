"""Textos que o app pode mostrar: os literais de texto do Rei, do servidor e das telas (sem docstrings nem comentários).

Usado por ``tests/test_linguagem_neutra.py`` e ``tests/test_rei3_textos.py``. A extração é conservadora: em Python, toda constante
de texto que não é docstring (as partes fixas das f-strings entram); em JavaScript e HTML, os literais entre aspas, crases e o
texto entre tags. Um literal que não é exibido (uma expressão regular, um nome de chave) também entra: as regras dos testes só
procuram trechos que nunca aparecem em código.
"""
import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Módulos com texto exibido: o Rei inteiro, o servidor e as telas. Ficam de fora os de acesso e nuvem, que têm expressões
# regulares de e-mail e de URL com "~" e nenhum texto do Rei.
PYTHON = ("chat_rules.py", "rei_cadastro.py", "rei_events.py", "rei_habits.py", "rei_initiatives.py", "rei_language.py",
          "rei_messages.py", "rei_names.py", "rei_state.py", "rei_voice.py", "domain.py", "server.py", "calculations.py",
          "clients.py", "earnings.py", "operations.py", "monthly_goals.py", "general_goals.py", "ai_agent.py")


def _docstrings(tree):
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                found.add(id(first.value))
    return found


def python_texts(name):
    """[(linha, texto)] das constantes de texto de um módulo, sem as docstrings."""
    tree = ast.parse((ROOT / name).read_text(encoding="utf-8"))
    skip = _docstrings(tree)
    return [(node.lineno, node.value) for node in ast.walk(tree)
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in skip and node.value.strip()]


_JS_STRING = re.compile(r"'(?:[^'\\\n]|\\.)*'|\"(?:[^\"\\\n]|\\.)*\"|`(?:[^`\\]|\\.)*`")
_JS_COMMENT = re.compile(r"/\*.*?\*/|(?<![:\\'\"])//[^\n]*", re.S)
_HTML_TEXT = re.compile(r">([^<>]+)<")


def static_texts():
    """[(arquivo, linha, texto)] dos literais dos scripts e do texto entre tags das páginas de ``static/``."""
    out = []
    for path in sorted((ROOT / "static").glob("*.js")):
        source = _JS_COMMENT.sub(lambda m: re.sub(r"[^\n]", " ", m.group()), path.read_text(encoding="utf-8"))
        out += [(path.name, source.count("\n", 0, m.start()) + 1, m.group()[1:-1]) for m in _JS_STRING.finditer(source)]
    for path in sorted((ROOT / "static").glob("*.html")):
        source = re.sub(r"<script.*?</script>|<style.*?</style>", "", path.read_text(encoding="utf-8"), flags=re.S)
        out += [(path.name, source.count("\n", 0, m.start()) + 1, m.group(1)) for m in _HTML_TEXT.finditer(source) if m.group(1).strip()]
    return out


def all_texts():
    """[(arquivo, linha, texto)] de tudo o que os testes de texto conferem."""
    out = [(name, line, text) for name in PYTHON if (ROOT / name).exists() for line, text in python_texts(name)]
    return out + static_texts()
