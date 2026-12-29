"""Arquivos de static/ novos na 3.13.0 (em preparação), que ainda não têm pacote de deploy.

O pacote da 3.13.0 será feito depois, sobre a Rei 1 (3.12.0) publicada; até lá, as listas das versões anteriores
não os incluem, e os testes de lista dessas versões os deixam de fora. Quando a lista da 3.13.0 existir, o teste
dela deve cobrir estes arquivos e este conjunto volta a ficar vazio.
"""
# rei.webp: retrato pequeno e público do Rei na apresentação (#94).
NOVOS_313 = frozenset({'rei.webp'})

# Arquivos que já existem na 3.12.0 e que a 3.13.0 (#49 e #94) altera. O teste do pacote da 3.12.0 monta o pacote com esta
# árvore; enquanto a 3.13.0 não tiver pacote próprio, a lista de alterados dele aceita estes arquivos além dos da #88 (e só
# estes: qualquer outro arquivo alterado continua reprovando).
ALTERADOS_313 = frozenset({
    'cloud_app.py', 'server.py', 'static/analysis.js', 'static/demo/agenda.webp', 'static/demo/inicio.webp',
    'static/demo/registros.webp', 'static/display-mode.css', 'static/display-mode.js', 'static/experience.js',
    'static/general.js', 'static/landing.css', 'static/landing.html', 'static/tokens.css',
})
