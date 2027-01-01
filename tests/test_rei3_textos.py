"""Rei 3 (B5): o cartão do Rei tem [Corrigir], e não [Editar]. Nenhum texto exibido manda "tocar em Editar" (nem clicar ou
apertar). O [Editar] que existe de verdade (salário em Empresas e ajustes) é citado sem mandar tocar ("use Editar em Empresas e
ajustes"). Varre os textos do Rei, do servidor e das telas (``tests/textos_exibidos.py``).
"""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import textos_exibidos  # noqa: E402

TAP_EDIT = re.compile(r"(?:toque|tocar|toca|toque|clique|clicar|aperte|apertar)\s+(?:em\s+|no\s+|o\s+)?[“\"'\[]?Editar\b", re.I)


class NoTapEditTest(unittest.TestCase):
    def test_pattern(self):
        for bad in ("toque em “Editar” no cartão", "Toque em Editar", "clique em [Editar]", "toca no Editar"):
            self.assertTrue(TAP_EDIT.search(bad), bad)
        for fine in ("toque em “Corrigir” no cartão", "Para mudar, use Editar em Empresas e ajustes."):
            self.assertFalse(TAP_EDIT.search(fine), fine)

    def test_the_scan_sees_the_corrigir_texts(self):
        texts = [text for _, _, text in textos_exibidos.all_texts()]
        self.assertTrue(any("toque em “Corrigir”" in text for text in texts))

    def test_no_text_says_tap_edit(self):
        found = [f"{name}:{line}: {text[:120]}" for name, line, text in textos_exibidos.all_texts() if TAP_EDIT.search(text)]
        self.assertEqual(found, [])


if __name__ == '__main__':
    unittest.main()
