# Minhas metas

Aplicação pessoal de metas: Python 3.13, WSGI, SQLite e HTML/CSS/JavaScript.

## Estado em 20/11/2026

A revisão pós-login foi aprovada pelo proprietário e está versionada neste repositório. A instalação desta revisão no PythonAnywhere aguarda o envio manual do pacote; não considerar este commit como prova de publicação. Um commit no GitHub não atualiza a hospedagem automaticamente.

- Apresentação pública e formulário de senha preservados.
- Painel, Agenda, Registros, Análises e Empresas e ajustes com ajustes de hierarquia e leitura.
- Meta geral e dias menores em desktop e celular, preservando o destaque de “Recebido + programado” e do anel.
- Botão de versão celular opcional; a escolha fica somente no navegador. Primeiro acesso em versão computador.
- Simulação atualiza também os indicadores avançados, sem gravar registros.
- Nenhuma migração de dados, recálculo de históricos ou mudança de regra financeira nesta revisão.

## Código e validação

`wsgi.py` exporta `application`; `cloud_app.py` trata autenticação e HTTP. `domain.py`, `operations.py` e `calculations.py` concentram dados e regras. `static/` contém a interface. `display-mode.css` e `display-mode.js` são carregados somente pelo painel autenticado.

Em uma cópia local isolada, criar `config.json` a partir do exemplo antes dos testes:

```sh
cp config.example.json config.json
python3 -m unittest discover -s tests -p 'test_*.py'
node --test tests/test_presentation.cjs tests/test_display_mode.cjs
```

Os 17 testes Python e 10 JavaScript passaram com dados fictícios. As cinco abas foram verificadas em 360, 390 e 430 px sem rolagem horizontal da página. Valores antes/depois iguais, simulação sem gravações e confirmação testada somente em registro fictício. Zoom e toque devem ser conferidos também em telefone físico após publicação.

## Regras preservadas

A meta mensal considera somente freelance; Felhen fica fora dela. A meta geral continua acumulando entre meses. Novos turnos RT166 desde 13/11/2026 usam total vendido incluindo serviço dividido por 11 e por 3, além da remuneração por hora. Turnos salvos mantêm o divisor registrado. Cancelamentos preservam os registros originais e seus metadados. Nenhuma dessas regras foi alterada nesta revisão visual.

## Publicação, backup e portabilidade

Consulte `HOSPEDAGEM.md` para execução WSGI, backup e migração para outro provedor. Os scripts em `deploy/layout-pos-login/` conferem a base publicada, fazem backup transacional do SQLite e do código, substituem somente cinco arquivos e verificam que o banco permaneceu igual. A reversão restaura apenas o código; não restaura banco antigo nem apaga lançamentos posteriores.

O pacote aprovado é `Nova atualizacao de meta - desktop e celular.zip`, SHA-256 `65321924ab8af5e2efaf6873ab161856ec0be4b6469037ff71d9a644dbcb0ef6`. Fazer upload sozinho não instala a versão. Depois da instalação, fazer Reload na aba Web e conferir acesso anônimo, senha, valores recebidos/programados, abas e simulação.

## Privacidade

O repositório guarda código. Banco, histórico privado, anexos, sessões, senha, chaves e configurações efetivas ficam fora do Git. Os recursos de contexto e histórico aqui são placeholders sem registros pessoais; a cópia operacional privada prevalece. Nunca executar importação ou instalação inicial sobre o banco existente. Não usar a cópia local como substituta dos dados hospedados.
