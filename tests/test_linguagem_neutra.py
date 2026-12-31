"""Linguagem dos textos exibidos (regras do dono): neutra de gênero quando fala com a pessoa (o Rei pode falar de si no masculino)
e sem "~" nem "≈" (valor aproximado se diz por extenso). Varre os textos do Rei, do servidor e das telas (``tests/textos_exibidos.py``).
"""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import textos_exibidos  # noqa: E402

# Flexões de gênero dirigidas à pessoa: saudações e adjetivos sobre ela ("bem-vindo", "você está cansada", "obrigado(a)").
DIRECTED = re.compile(
    r"\b(?:bem[- ]vind[oa]s?|querid[oa]s?|campe(?:ão|ã)|guerreir[oa]s?|amig[oa]s?)\b"
    r"|\bvocê (?:está|esta|ficou|fica|anda|parece|é|foi|estava|estará|ficará) (?:muito |tão |bem |meio |mais )?"
    r"(?:cansad|ocupad|preocupad|animad|focad|motivad|atrasad|pront|sobrecarregad|esgotad|obrigad|lind|perdid|sozinh|tranquil)[oa]s?\b"
    r"|\bobrigad[oa] você\b|\b(?:fique|fica|esteja) (?:tranquil|despreocupad|atent)[oa]s?\b"
    r"|\b\w+[oa]\((?:a|o|as|os)\)", re.I)
SYMBOLS = re.compile(r"[~≈]")


class NeutralLanguageTest(unittest.TestCase):
    def test_the_scan_sees_the_texts(self):
        texts = [text for _, _, text in textos_exibidos.all_texts()]
        for known in ("Certo, nada foi lançado.", "Tudo bem. Nada foi cadastrado.", "Cadastro novo", "Nada é gravado até você confirmar."):
            with self.subTest(known=known):
                self.assertTrue(any(known in text for text in texts), known)

    def test_patterns(self):
        for bad in ("Bem-vindo de volta!", "Você está cansada?", "Fique tranquilo, nada foi lançado.", "Obrigado(a) por confirmar."):
            self.assertTrue(DIRECTED.search(bad), bad)
        for fine in ("Estou pronto para ajudar.", "Sou o Rei, parceiro das suas metas.", "Tudo pronto: confira o cartão.",
                     "Boas-vindas!", "Que bom ter você aqui."):
            self.assertFalse(DIRECTED.search(fine), fine)
        self.assertTrue(SYMBOLS.search("~R$ 200,00"))

    def test_no_gendered_inflection_addressed_to_the_person(self):
        found = [f"{name}:{line}: {text[:120]}" for name, line, text in textos_exibidos.all_texts() if DIRECTED.search(text)]
        self.assertEqual(found, [])

    def test_no_tilde_or_approx_sign(self):
        found = [f"{name}:{line}: {text[:120]}" for name, line, text in textos_exibidos.all_texts() if SYMBOLS.search(text)]
        self.assertEqual(found, [])


if __name__ == '__main__':
    unittest.main()
