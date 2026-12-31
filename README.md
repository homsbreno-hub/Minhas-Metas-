# Minhas metas

Aplicação pessoal de metas: Python 3.13, WSGI, SQLite e HTML/CSS/JavaScript.

## Estado em 30/12/2026

No ar no PythonAnywhere: **versão 3.15.0** (merge `dd89b60`, PR #101), publicada em 30/12/2026 às 13h02 sobre a 3.14.0 (merge `81e1277`, publicada em 29/12/2026 às 16h25). Rei 2 (#88): selo com o número do que o Rei pergunta, tempo real entre abas e aparelhos, bom dia com um lembrete, tela do mês não batido, Lembretes do Rei e a linguagem do chat. Sem migração; 57 arquivos (21 alterados e 7 novos). Registro: `deploy/versao-3.15.0/publicacao.json`.

- Homologação na hospedagem aprovada; página pública 200, `/entrar` 200, API e `/api/version` sem sessão 401, `/health` ok, os arquivos novos do Rei respondem 303 ao visitante sem sessão e nenhum erro novo no log depois do Reload. Conferência do dono no app pendente.
- Para voltar: `reverter.py` da pasta `/home/Behoms/backups/antes-3.15.0-20261230T155841007578Z` e Reload (volta o código da 3.14.0; as chaves `rei_` gravadas depois ficam e a 3.14.0 não as lê).
- Conferências do dono da 3.11.0 e da 3.12.0 feitas em 29/12/2026.
- Em preparação: 3.16.0, Rei 3 (#88), na branch `feat/rei3`, com as decisões do dono D1 a D13 de 30/12/2026; contratos em `docs/rei3/contratos.md`. Pacote, roteiro e ensaio local em `deploy/versao-3.16.0/` (61 arquivos: os 57 da 3.15.0, 21 alterados, e 4 novos; sem migração; as gravações novas são só acréscimos em `meta`, pelo uso do app); mutações em `docs/rei3/mutacoes.md`. Sai sem a D15 e a D16, que ficam para a 3.16.1. Deploy previsto para a noite de 31/12/2026, com aprovação do dono. Nada publicado.

## Estado em 29/12/2026

No ar no PythonAnywhere: **versão 3.13.1** (merge `c0d5af5`, PR #98), publicada em 29/12/2026 às 12h16 sobre a 3.13.0 (merge `ddd210e`). Ajustes da landing pedidos pelo dono (#94): primeira dobra em uma tela, notebook no estilo MacBook e leão sem o anel dourado (também no cabeçalho do painel). Sem migração; o acesso não mudou; os mesmos 46 arquivos, 3 alterados e nenhum novo. Registro: `deploy/versao-3.13.1/publicacao.json`.

- Homologação na hospedagem aprovada (10 de 10); página pública 200, `/entrar` 200, API sem sessão 401, `/health` ok, landing e `display-mode.css` no ar iguais ao commit e nenhum erro novo no log depois do Reload. Conferência do dono no app pendente.
- Para voltar: `reverter.py` da pasta `/home/Behoms/backups/antes-3.13.1-20261229T151434984966Z` e Reload (volta o código da 3.13.0; os bancos não mudam).
- Antes, no mesmo dia: 3.10.1 (merge `721d32e`, PR #93) às 01h21, valores formatados (#89); 3.11.0 (merge `ac92db0`, PR #95) às 03h30, projetos na meta do mês desde jan/2027 (#91); 3.12.0 (merge `dca2de7`, PR #96) às 04h59, o chat vira o Rei (#88); 3.13.0 (merge `ddd210e`, PR #97) às 08h43, nova estética da área de quem usa (#49, parte 1), nova landing (#94) e o `static/rei.webp` novo. Registros em `deploy/versao-3.10.1/` a `deploy/versao-3.13.0/`.
- Em preparação: 3.14.0 (#88, bloco B do Rei: confetes e tela cheia de meta do mês batida), sobre a 3.13.1. Pacote e roteiro em `deploy/versao-3.14.0/` (50 arquivos: os 46 da 3.13.1, 7 alterados, e 4 novos); única escrita nova no banco, só pelo uso do app, a marca `rei_celebrated:` em `meta`; nada publicado. O Histórico (#76) ficou em espera e não entra.

## Estado em 28/12/2026

No ar no PythonAnywhere: **versão 3.10.0** (commit `fc55c8e`, merge `6b791a5`), publicada em 28/12/2026 às 17h15 sobre a 3.9.0 (commit `3fc7bf4`). Entrada com **e-mail e senha** (#80): o dono é o usuário 1, com a mesma senha de antes; o cadastro aberto continua desligado. O `access.sqlite3` ganhou só as tabelas `users`, `session_users` e `device_users` e um índice; `metas.sqlite3`, `config.json` e `owner-auth.json` não mudaram. Sem limite de tentativas por e-mail (volta na #79). Registro: `deploy/versao-3.10.0/publicacao.json`.

- Página pública 200, `/entrar` 200 com o campo de e-mail, API sem sessão 401, `/health` ok e nenhum erro novo no log depois do Reload.
- Para voltar: `reverter.py` da pasta `/home/Behoms/backups/antes-3.10.0-20261228T201452721956Z` e Reload (volta o código da 3.9.0, que entra só com a senha).

## Estado em 27/12/2026

No ar no PythonAnywhere: **versão 3.9.0** (commit `3fc7bf4`), publicada em 27/12/2026 às 18h33 sobre a 3.8.0 (commit `bfad269`). Limpeza da #16: Análises separadas por tipo de renda, "Salário a receber", "Ver histórico", textos genéricos, cantos de 8 px e saída da consulta pública e de código morto; o banco não muda. Homologação na hospedagem aprovada, backup do banco e do código, tabelas financeiras e esquema iguais. Os três arquivos da consulta pública ficam na hospedagem sem uso (303 para quem não entrou). Registro: `deploy/versao-3.9.0/publicacao.json`.

- Página pública 200, `/entrar` 200, API sem sessão 401, `/health` ok e nenhum erro novo no log depois do Reload.
- Para voltar: `reverter.py` da pasta `/home/Behoms/backups/antes-3.9.0-20261227T213322187523Z` e Reload (volta o código da 3.8.0).

## Estado em 26/12/2026, noite

No ar no PythonAnywhere: **versão 3.8.0** (commit `bfad269`), publicada em 26/12/2026 às 18h27 sobre a 3.7.0 (commit `5e406c4`). Chat da #46: cabeçalho só "Assistente por regras" e textos mais curtos; o banco não muda. Homologação na hospedagem aprovada (a 1ª rodada reprovou por um defeito do verificador, corrigido no PR #72), backup do banco e do código, tabelas financeiras e esquema iguais. Registro: `deploy/versao-3.8.0/publicacao.json`.

- Página pública 200, `/entrar` 200, API sem sessão 401, `/health` ok e nenhum erro novo no log depois do Reload.
- Para voltar: `reverter.py` da pasta `/home/Behoms/backups/antes-3.8.0-20261226T212724876178Z` e Reload (volta só o código).

## Estado em 26/12/2026

No ar no PythonAnywhere: **versão 3.7.0** (commit `5e406c4`), publicada em 26/12/2026 às 12h07 sobre a 3.6.0 (commit `72f4131`). Instalada pelo instalador de `deploy/versao-3.7.0/`, depois da homologação na hospedagem (`scripts/homologar.py` sobre uma cópia do banco real: aprovado), com backup manual, backup do instalador e backup automático da migração. A migração criou só as tabelas `entry_details` e `client_agreements`, vazias, e a marca `schema_trabalhos`; tabelas financeiras e esquema anterior iguais antes e depois. Registro: `deploy/versao-3.7.0/publicacao.json`. O que mudou: `CHANGELOG.md`.

- Página pública 200, `/entrar` 200, API sem sessão 401, `/health` ok e nenhum erro novo no log depois do Reload.
- Conferência só de leitura do banco (`conferir_depois_370.py`): OK, nenhum dado antigo mudado. O dono conferiu os números do painel (iguais aos de antes) e um lançamento novo pelo chat.
- Para voltar: `reverter.py` da pasta `/home/Behoms/backups/antes-3.7.0-20261226T150725851808Z` e Reload (volta só o código).

## Estado em 25/12/2026

No ar no PythonAnywhere: **versão 3.6.0** (commit `72f4131`), publicada em 25/12/2026 às 23h33 sobre a 3.5.0 (commit `4caafd9`). Instalada pelo instalador de `deploy/versao-3.6.0/`, depois da homologação na hospedagem (`scripts/homologar.py` sobre uma cópia do banco real: aprovado), com backup do banco e do código, ensaio numa cópia do banco e tabelas financeiras e esquema iguais antes e depois. Registro: `deploy/versao-3.6.0/publicacao.json`. O que mudou: `CHANGELOG.md`.

- Página pública 200, `/entrar` 200, API sem sessão 401, `/health` ok e nenhum erro novo no log depois do Reload.
- O dono conferiu os números do painel (iguais aos de antes), o endereço do limite de senha no computador e o "Sair".
- Pendente: textos da issue #63 (3.6.1); a 3.7.0 ("Meus trabalhos e ganhos") vem em seguida.

## Estado em 24/12/2026

No ar no PythonAnywhere: **versão 3.5.0** (commit `4caafd9`), publicada em 24/12/2026 logo depois da 3.4.0 (commit `b57b5fb`). As duas foram instaladas pelos instaladores de `deploy/versao-3.4.0/` e `deploy/versao-3.5.0/`, com backup do banco e do código, ensaio numa cópia do banco e tabelas financeiras iguais antes e depois. Registros: `deploy/versao-3.4.0/publicacao.json` e `deploy/versao-3.5.0/publicacao.json`. O que mudou: `CHANGELOG.md`.

- Página pública 200, `/entrar` 200, API sem sessão 401, `/health` ok e nenhum erro novo no log depois do Reload.
- A 3.5.0 foi comprovada no ar com a sessão do dono (a exportação traz a tabela `entry_terms`).
- Pendente com o dono: conferir os números do painel no computador e no celular, e o tipo de cada cliente em Empresas e ajustes.
- Toda mudança na hospedagem passa por pacote, instalador e registro. Antes da 3.4.0 havia arquivos trocados direto na hospedagem (01/12, 12/12 e 19/12) sem registro; um commit no GitHub não atualiza a hospedagem automaticamente.

## Estado em 20/11/2026

A revisão pós-login foi aprovada e instalada no PythonAnywhere em 20/11/2026, usando o pacote enviado pelo proprietário como `3.3.3..zip`. O Reload foi concluído. Os 33 arquivos de código foram conferidos contra a revisão aprovada; o banco após Reload corresponde integralmente ao backup e passou na integridade. A página pública respondeu 200, os recursos de apresentação ficaram idênticos e a API sem sessão respondeu 401. A conferência visual do painel com a senha pessoal depende do acesso do proprietário. Um commit no GitHub não atualiza a hospedagem automaticamente.

- Apresentação pública e formulário de senha preservados.
- Painel, Agenda, Registros, Análises e Empresas e ajustes com ajustes de hierarquia e leitura.
- Meta geral e dias menores em desktop e celular, preservando o destaque de “Recebido + programado” e do anel.
- Layout inicial adaptado à largura: celular e tablet abaixo de 1024 px; computador nas telas maiores. A escolha manual fica somente no navegador e tem prioridade.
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

## Tipos de renda e metas

Há três tipos de recebimento: Salário (`salary`), Projeto (`project`) e Freelance (`freelance`). A meta mensal é datada pelo mês da meta (#91): até dezembro de 2026, só Freelance participa dela; a partir de janeiro de 2027, Projeto e Freelance. Salário nunca participa. O mês de cada valor segue o critério de sempre (recebido pela data do recebimento, programado pela data prevista): um projeto trabalhado em dezembro de 2026 e recebido em janeiro de 2027 conta em janeiro. O retrato de uma meta encerrada não é recalculado. As três categorias continuam na meta geral, respeitando as datas e o prazo já registrados, sem duplicar recebimentos.

Os registros legados permanecem intactos. A leitura reconhece Felhen como salário e NetEasy como projeto, conforme regra confirmada pelo proprietário. Os demais registros legados conservam a classificação anterior de freelance; novas origens devem ter seu tipo escolhido no cadastro ou confirmado na proposta da IA. Uma classificação explícita de um novo registro é guardada em `meta`, sob `income_category:<id>`, na mesma transação do lançamento, sem mudar o esquema de `ledger`. Filtros e rótulos permitem distinguir os três tipos. Resumos de metas já encerradas continuam como retratos do momento do encerramento.

RT166 continua com remuneração por hora e, em novos turnos desde 13/11/2026, total vendido com serviço dividido por 11 e por 3. Turnos salvos mantêm seu divisor. Cancelamentos e confirmações preservam a categoria e o histórico.

## Publicação, backup e portabilidade

No ar: 3.5.0 (commit `4caafd9`, registro em `deploy/versao-3.5.0/publicacao.json`). Em preparo: 3.6.0 (Início no computador, #30), ainda não publicada, que parte da 3.5.0 publicada e não muda o banco. O pacote, o instalador, a reversão e o passo a passo estão em `deploy/versao-3.6.0/` (comece por `ROTEIRO.md`); o que entra está em `CHANGELOG.md`. As versões anteriores e os seus roteiros ficam em `deploy/versao-3.4.0/` e `deploy/versao-3.5.0/`.

Consulte `HOSPEDAGEM.md` para execução WSGI, backup e migração para outro provedor. Os scripts em `deploy/layout-pos-login/` conferem a base publicada, fazem backup transacional do SQLite e do código, substituem somente cinco arquivos e verificam que o banco permaneceu igual. A reversão restaura apenas o código; não restaura banco antigo nem apaga lançamentos posteriores.

O pacote aprovado é `Nova atualizacao de meta - desktop e celular.zip`, SHA-256 `65321924ab8af5e2efaf6873ab161856ec0be4b6469037ff71d9a644dbcb0ef6`. O nome local foi alterado para `3.3.3..zip` no envio; seu conteúdo e SHA-256 conferiram. Fazer upload sozinho não instala a versão. O backup desta instalação está em `/home/Behoms/backups/antes-layout-pos-login-20261120T133025441096Z`. Os scripts auxiliares estão em `/tmp/metas-layout-pos-login-5093t06z`; a cópia permanente fica neste repositório. Para reversão apenas do código, executar `python3 /tmp/metas-layout-pos-login-5093t06z/reverter_layout.py /home/Behoms/backups/antes-layout-pos-login-20261120T133025441096Z` e fazer Reload. Banco e lançamentos posteriores permanecem preservados.

## Privacidade

O repositório guarda código. Banco, histórico privado, anexos, sessões, senha, chaves e configurações efetivas ficam fora do Git. Os recursos de contexto e histórico aqui são placeholders sem registros pessoais; a cópia operacional privada prevalece. Nunca executar importação ou instalação inicial sobre o banco existente. Não usar a cópia local como substituta dos dados hospedados.

## Revisão mobile — Issue #7

Os controles de IA e de versão ficam no cabeçalho no modo celular, sem cobrir informações ao rolar. O total recebido + programado ocupa uma linha própria; anel, objetivo, dias e composição têm espaço separado. A alteração se restringe à apresentação autenticada (`display-mode.css` e `display-mode.js`).

A validação reproduzível está em `tests/browser/mobile-layout.cjs`. Ela cria um banco temporário com dados fictícios, serve o painel somente em localhost e bloqueia requisições de escrita. Requer Playwright instalado fora do projeto, WebKit e Chrome local:

```sh
npm install --prefix /tmp/metas-browser playwright
/tmp/metas-browser/node_modules/.bin/playwright install webkit
NODE_PATH=/tmp/metas-browser/node_modules node tests/browser/mobile-layout.cjs
```

Em 12/12/2026 passaram 40 testes Python, 17 JavaScript e 10 cenários de navegador (WebKit: 320, 375, 390, 430, 600, 768, 1024, 1440 px; Chrome: 390 e 1440 px), com 50 verificações de abas, 60 verificações de formulários e nenhuma requisição de escrita. O envio do chat também permaneceu acessível com altura de janela reduzida a 360 px; o painel acompanha o visualViewport quando o teclado muda a área visível. A comparação das capturas desktop de 1440 px antes/depois resultou em arquivos idênticos nos dois navegadores. Isso valida a cópia local, não comprova publicação nem substitui a conferência em um iPhone físico.

## Ciclos da meta geral (a partir de 2027)

A meta inicial continua em `config.json`. A partir do último dia do prazo, o proprietário encerra a meta pelo painel (fica um retrato do resultado em `meta`, sob `general_closed:<id>`). A próxima pode ser criada antes ou depois do encerramento (o painel oferece o botão no último mês do prazo), uma planejada por vez, escolhendo valor, início e duração (3, 6, 12 meses, outra quantidade de meses ou data final). As metas seguintes ficam em `general_goal:<id>`; os períodos não se sobrepõem, então cada recebimento conta em uma única meta geral. Na criação é possível planejar as metas mensais de freelance do novo período. Nenhum lançamento é alterado ou apagado, e há backup do SQLite em `data/backups/antes-meta-geral-<id>.sqlite3` antes de cada confirmação. Regras em `general_goals.py`; interface em `static/general.js`.

Enquanto a meta seguinte não for criada, recebimentos após 31/12/2026 não entram no objetivo geral e não é possível criar metas mensais de 2027.

Regra atual do a receber na virada (meta geral e mensal): agendado e a receber contam na meta cujo período contém a previsão de pagamento; recebido conta pela data em que entrou. Um valor que venceu no período anterior e ainda não foi pago continua em “Esperando você” e nas respostas do chat sobre o que falta receber (marcado como atrasado), mas não aparece no a receber nem no programado da meta vigente. Quando é recebido, passa a contar no recebido da meta vigente. O retrato de encerramento da meta anterior não muda. Mostrar esses vencidos à parte na meta vigente seria uma mudança de regra, a decidir pelo proprietário antes de implementar.

```sh
python3 -m unittest discover -s tests -p 'test_*.py'
node --test tests/*.cjs
```

Em 23/12/2026 passaram 59 testes Python e 20 JavaScript na cópia local, com dados fictícios. O fluxo de encerrar, criar e planejar meses foi conferido no navegador em uma prévia local com data simulada (31/12/2026 e 05/01/2027). Isso não comprova publicação: a hospedagem só muda após instalação e Reload.

## Apresentação pública (issue #27)

`/` mostra a apresentação (`static/landing.html`, `landing.css`, `landing.js`) e `/entrar` mostra só o formulário de entrada (`static/entrar.html`, `login.js`): a partir da 3.10.0, e-mail e senha (ver "Acesso por e-mail e senha"). O visitante sem senha recebe apenas os arquivos listados em `PUBLIC_ASSETS` de `cloud_app.py`; o resto continua redirecionando para `/entrar`. A página segue com `noindex`. A consulta pública avulsa (`public_server.py`, `static/public.js` e `static/public.css`), que ninguém alcançava na hospedagem, saiu na 3.9.0 (limpeza da #16, decisão do dono de 27/12/2026); em `cloud_app.py`, `VisitorRequest` continua como segunda barreira e recusa tudo sem abrir o banco. O botão "Assinar o plano mensal" só avisa que a assinatura ainda não está aberta: não há fluxo, preço nem cadastro.

As três imagens da demonstração (`static/demo/*.webp`) são capturas reais do painel com a base fictícia de `scripts/landing_demo/demo_state.py`. Para regerar quando o painel mudar:

```sh
NODE_PATH="$HOME/Library/Caches/metas-browser/node_modules" node scripts/landing_demo/capture.cjs
NODE_PATH="$HOME/Library/Caches/metas-browser/node_modules" node tests/browser/landing.cjs
```

Entrar e sair do painel, inclusive "Sair" com a sessão já vencida (issue #11), têm o teste `tests/browser/login-saida.cjs`, que sobe o `cloud_app.py` em 127.0.0.1 com base, e-mail (`pessoa@exemplo.invalid`) e senha fictícios (WebKit e Chrome, 390 e 1440 px):

```sh
NODE_PATH="$HOME/Library/Caches/metas-browser/node_modules" node tests/browser/login-saida.cjs
```

O gerador falha se o texto fotografado ou as páginas públicas tiverem nomes reais, se a landing não repetir os números da captura ou se `width`/`height` das imagens no HTML não acompanharem a captura. Abra as três imagens e confira a olho antes de publicar.

A trava de nomes usa duas listas, lidas pelo gerador e por `tests/test_landing.py`: `scripts/landing_demo/termos-proibidos.txt`, no Git, só com termos que já estão no código; e `scripts/landing_demo/termos-privados.txt`, fora do Git (`.gitignore`), com valores reais do proprietário, um por linha (ou o arquivo indicado em `LANDING_PRIVATE_TERMS`). Sem o arquivo privado, o gerador avisa e o teste correspondente aparece como pulado. O balão da abertura do dia na landing repete o texto que `chat_rules.day_opening` gera para a base fictícia; `tests/test_landing.py` confere.

## Acesso por e-mail e senha (issue #80, versão 3.10.0 em preparação)

O dono entra em `/entrar` com **e-mail e senha**. A senha continua a mesma: o usuário 1 copia o sal, as iterações e o hash de `data/owner-auth.json`, que não muda e passa a servir só de sal das contagens de tentativas. Nada disso foi publicado ainda; o roteiro é `deploy/versao-3.10.0/ROTEIRO.md`.

- **Onde fica:** em `data/access.sqlite3`, ao lado de `sessions`, `attempts`, `checking` e `devices`, que não mudam de esquema (a 3.9.0 grava nelas com INSERT posicional). São só acréscimos: `users` (e-mail, nome completo vazio, "como quer ser chamado", sal, iterações, hash e situação), `session_users` e `device_users` (o vínculo da sessão e do aparelho com o usuário) e o índice `session_users_user`. `data/metas.sqlite3` não muda: os dados financeiros continuam num banco só.
- **Como o usuário 1 nasce:** pelo `scripts/criar_usuario_dono.py` do pacote extraído, rodado pelo dono no console da hospedagem com a 3.9.0 no ar. O script exige terminal, pede a senha atual e o e-mail duas vezes sem eco, mostra só a máscara (`p***@exemplo.invalid`), faz backup do acesso antes (`data/backups/antes-usuarios-<UTC>.sqlite3`, 600), grava numa transação e refaz a entrada de ponta a ponta. O instalador da 3.10.0 recusa a troca sem o usuário 1 conforme, sem esse backup e sem o recibo com a conferência de ponta a ponta ok. E-mail gravado errado: `scripts/corrigir_email_dono.py`. Restaurar o acesso por um backup, só por ordem do dono e com a 3.9.0 no ar: `scripts/restaurar_acesso.py`. Nenhum código apaga backup do acesso (decisão do dono de 28/12/2026); eles contêm o e-mail e o hash da senha e ficam só na hospedagem.
- **E-mail:** sem espaços nas pontas e em minúsculas, pela gramática do campo `type=email` do navegador (WHATWG, só ASCII). Acento e domínio internacional ficam de fora. O e-mail não vai para cookie nem para `localStorage`; quem o lembra é o gerenciador de senhas (`autocomplete=username`).
- **Mensagens:** "E-mail ou senha não conferem." para senha errada, e-mail inexistente, usuário bloqueado e formato inválido; o cálculo PBKDF2 roda sempre, também sem usuário. "Sua sessão terminou. Entre novamente com seu e-mail e sua senha." e "Entre com seu e-mail e sua senha para acessar seus dados." para sessão vencida e visitante. Na tela, "Perdeu o acesso? Fale com o suporte.": não há cadastro nem "esqueci a senha" automático.
- **Limites:** os mesmos da 3.9.0: 5 falhas por endereço em 15 minutos (no aparelho conhecido, a contagem é a do próprio aparelho), global de 50 para quem não tem aparelho conhecido e 10 conferências ao mesmo tempo. O aparelho conhecido do dono fica isento do global, mesmo com o e-mail digitado errado. **Não há limite por e-mail na 3.10.0** (decisão do dono de 28/12/2026): com ele, quem soubesse o e-mail do dono, de um único endereço, o manteria fora de qualquer aparelho novo enquanto insistisse. O limite por e-mail volta na #79, com o cadastro aberto.
- **Sessões e aparelhos:** cookies e prazos não mudam. Sessão ou aparelho aberto pela 3.9.0 (antes do script, entre o script e a instalação, entre a instalação e o Reload ou numa volta) vale como do usuário 1 enquanto ele for o único usuário, e o vínculo é gravado na próxima requisição. Só o usuário 1 recebe sessão até a #77 (os dados financeiros são um banco só); usuário bloqueado perde a sessão na próxima requisição. Os pontos provisórios levam o comentário "remover antes da #77".
- **Saudação:** o "como quer ser chamado" aparece só no painel (cabeçalho "Vamos juntos, X!", herói, celebração, central, insights e impressão), também depois de cada ação. O chat ("Bom dia, X!") e a coluna Pessoa da planilha continuam com `config.json['owner']` (decisão do dono de 28/12/2026).
- **Volta:** `reverter.py` devolve o código da 3.9.0 e remove `access_users.py`; os bancos não mudam. A 3.9.0 ignora as tabelas novas e entra só com a senha.

Testes: `tests/test_usuarios_acesso.py`, `tests/test_login_limit.py`, `tests/test_criar_usuario_dono.py`, `tests/test_corrigir_email_dono.py`, `tests/test_restaurar_acesso.py`, `tests/test_deploy_3100.py`, `tests/test_login.cjs` e os de navegador `login-saida.cjs` e `landing.cjs`. A homologação (`scripts/homologar.py`) entra com `{password}` na publicada e com `{email, password}` na versão com `access_users.py`, depois de criar o usuário fictício no acesso da cópia.

## Forma de pagamento por cliente (issue #34)

O cadastro de locais vira o cadastro de clientes de freelance e de projeto. Na primeira abertura depois da publicação, o servidor faz uma cópia completa do SQLite pela API de backup em `data/backups/antes-clientes-<id>.sqlite3` (permissão 600), confere `integrity_check` e a quantidade de linhas de cada tabela e só então acrescenta a coluna `category` em `workplaces` (todos os locais atuais ficam como freelance) e cria a tabela `entry_terms`. Se o backup falhar, nada é alterado e o painel não sobe. A mudança roda dentro de `BEGIN IMMEDIATE`, com a conferência refeita depois do bloqueio: vários processos podem abrir juntos e só um faz o backup. Nenhum lançamento, turno, comanda ou agenda existente é lido para reescrita, recalculado ou alterado; `tests/test_clients_migration.py` compara as tabelas antes e depois em bases fictícias no formato da main e da cópia mais antiga recuperada. A leitura pública abre a base sem migrar e trata todo local como freelance. Regras em `clients.py`.

Reversão: depois da migração, voltar só o código (como em versões anteriores) não basta. O código anterior grava `workplaces` com INSERT de 5 valores e não sobe sobre a tabela de 6 colunas. Restaurar o backup `antes-clientes-*` perde tudo o que foi lançado depois da publicação. Para manter os lançamentos, use `scripts/reverter_clientes.py` com o painel desligado, antes de instalar o código anterior (passo a passo em `HOSPEDAGEM.md`). O script faz backup conferido, devolve `workplaces` às 5 colunas com as mesmas linhas, apaga `entry_terms` (o detalhe das horas; o valor de cada lançamento fica) e confere que as demais tabelas ficaram idênticas. Ele recusa se houver contador de projeto aberto.

Em Empresas e ajustes, "Novo cliente" pergunta o tipo (Freelance ou Projeto), o nome e "Como paga?" (Por hora ou Valor fixo, nenhum marcado). O campo de valor só aparece depois da escolha: "Valor da hora" ou "Valor combinado por turno/entrega", com a opção "Varia a cada trabalho". Cada cliente tem "Alterar forma de pagamento", que vale só para o que for lançado depois (registrada em `action_events`, entidade `workplace`, sem desfazer). O contador pergunta "Qual trabalho?" e lista freelance e projeto por hora, com a forma de pagamento logo abaixo; a agenda continua só com clientes de freelance. O teste de ponta a ponta `tests/browser/clients-payment.cjs` sobe `server.py` em 127.0.0.1 com base temporária e dados fictícios e percorre essas telas em 390 e 1440 px.

No lançamento manual de freelance ou projeto, o cliente vem da lista. Cliente por hora informa "Horas trabalhadas" (3:30, 3h30 ou 3,5, até 24 horas por lançamento) e vê a conta, por exemplo "3h30 × R$ 80,00 = R$ 280,00"; o servidor refaz a conta com o valor da hora do cadastro e recusa um valor diferente. Quem preferir pode informar o valor em reais. Cliente de valor fixo já vem com o valor combinado, editável; em projeto de valor fixo cada entrega é um lançamento e a descrição vira "Entrega". "+ Cliente novo" e os nomes antigos sem cadastro perguntam como o cliente paga e o cadastram junto com o lançamento. Desfazer o lançamento tira o cadastro criado junto, a não ser que ele já esteja em uso depois de criado (turno, agenda ou outro lançamento feito depois); nesse caso o aviso diz que o cliente continua. Lançamentos antigos do mesmo nome não impedem a remoção. "+ Cliente novo" com o nome de um cliente já cadastrado é avisado na tela; por horas, o servidor recusa se a forma de pagamento informada for diferente da cadastrada, para a conta não mudar em silêncio. Cada lançamento novo de freelance ou projeto guarda em `entry_terms` o cliente, a forma de pagamento, o valor da época e as horas. Um nome tem um tipo só: projeto com nome de um freelance cadastrado é recusado quando há cliente escolhido, horas ou cadastro novo.

No chat guiado, projeto faz as mesmas perguntas do freelance novo: "Paga por hora ou valor fixo por entrega?" e depois o valor. Projeto que já tem histórico mas ainda não tem cadastro também pergunta, uma vez. Para cliente por hora, a etapa do valor pergunta "Quantas horas?": número sozinho é hora (3:30, 3h30, 3,5); com "R$" ou "reais" é o valor; um número que não cabe em 24 horas segue como valor; um número com duas casas decimais ("20,00") pergunta se é hora ou valor. O cartão leva as horas, o Editar do cartão mostra o campo de horas, e o servidor refaz a conta. O contador de projeto por hora reaproveita o lançamento em aberto do mesmo cliente e dia, como o turno de freelance, para o trabalho não contar duas vezes. "Entrei 14h" sem o cliente pergunta "Em qual trabalho?" com os clientes que usam o contador. A resposta que vale é só o nome do cliente (tocado ou digitado, inclusive no meio do passo a passo); uma frase de lançamento que cita o cliente ("recebi 200 do bar") segue como lançamento. Trocar o cliente num cartão por horas recalcula o valor pelo valor da hora do novo cliente. Cliente com comissão (RT166) não é lançado por horas no formulário nem no chat guiado: horas × valor da hora deixariam a comissão de fora, então o valor vai em reais, com a comissão.

## Meus trabalhos e ganhos (issue #29)

Área própria para consultar o histórico dos trabalhos e exportar relatórios. No computador, o botão "Meus trabalhos e ganhos" fica na navegação, separado das cinco abas. No celular, a barra já tem as cinco abas e o "+": a entrada é o botão "Meus trabalhos e ganhos · totais e exportação", no topo de Registros. Registros ficou só com a lista de lançamentos (lançar, confirmar, editar, cancelar); os totais por empresa e período passaram para a área nova.

- **Filtros:** mês atual, mês anterior, período (de/até) e todo o histórico; cliente ou local; serviço ou projeto (inclusive "Sem classificação"); situação; tipo de renda; data usada (recebimento ou previsão, ou dia do trabalho). Fora de "Todo o histórico", lançamento sem a data usada fica fora do período e é avisado. A exceção são os valores sem data exata: com "Incluir valores sem data exata" marcado (o padrão, decisão do dono de 24/12/2026, igual ao da antiga aba Registros), eles entram no total de "Mês atual", "Mês anterior" e "Período" pelo mês deles, quando esse mês encosta no período, e a tela e a planilha dizem quantos são; desmarcado, ficam fora do total, na tela e na planilha, e são avisados. O mês de um valor sem dia exato: pela data de recebimento, o do recebido importado só com o mês; pela data do trabalho, sem o dia trabalhado, o do recebimento ou, se ainda não entrou, o da previsão. Valor sem mês nenhum não entra em período nenhum, só em "Todo o histórico". A mesma regra vale na consulta de Registros (`domain.report` e `presentation.js`).
- **Visões:** totais (recebido, a receber e agendado, total); tempo e rendimento; por cliente ou local; por serviço ou projeto; lista de lançamentos; acordos por cliente. Cancelados ficam fora dos totais e continuam na lista.
- **Média por hora:** recebido dos trabalhos com duração conhecida ÷ horas desses mesmos trabalhos. Previsto nunca conta como recebido: a média com o que falta receber aparece separada, como projeção. Sem tempo, o trabalho aparece como "Tempo não informado" e fica fora da conta; turno antigo com tempo zero ou com saída antes da chegada também. Salário entra nos valores, mas não no tempo, na contagem "sem tempo" nem na média; o lançamento de salário não pede duração.
- **Tempo, por trabalho** (o trabalho reúne a base, o restante de um parcial e a diferença do turno ou das horas; o dinheiro soma as linhas ativas e o tempo conta uma vez): o tempo do turno ligado; senão a medida de horas mais recente (horas lançadas, horas com "Sim" no formulário, no chat ou no "Registrar ganhos", mesmo sem diferença a lançar; decisão 13); senão a duração informada (campo novo e opcional). O encerramento do turno não grava duração na base: o tempo fica só no turno.
- **Serviço ou projeto:** campo novo e opcional no lançamento manual e ao registrar os ganhos de um trabalho da agenda. Os antigos aparecem como "Sem classificação"; nada é classificado por suposição.
- **Acordo por cliente:** forma de pagamento e valor continuam no cadastro (issue #34); o acordo acrescenta prazo habitual (dias depois do trabalho) e observações. No lançamento manual, o valor combinado e a data prevista (dia do trabalho + prazo) vêm preenchidos e a pessoa confere; ao registrar os ganhos de um trabalho da agenda ("Como foi o turno?"), o acordo sugere só a data prevista (o valor vem do trabalho). Em "Como foi o turno?", um trabalho que já tem previsão combinada (na agenda ou no lançamento agendado) mantém essa data como sugestão, e o acordo aparece só como referência. O contador e o chat ainda não usam o prazo: a previsão deles continua a de antes (fim do turno ou a data dita na conversa). Mudar o acordo não altera nada já lançado (registrado em `action_events`, entidade `agreement`, sem desfazer).
- **Exportação:** "Baixar planilha (Excel)" pede ao servidor um .xlsx com Resumo, Por cliente, Por serviço ou projeto e Lançamentos, montado só com a biblioteca padrão (zip e XML do Office Open XML, `xlsx.py`). Datas vão como data do Excel (dd/mm/aaaa), para ordenar e filtrar; valor sem dia exato fica como texto "MM/AAAA (sem dia)". Cliente ou serviço escolhido que deixou de existir (lançamento desfeito) dá consulta vazia e a tela volta a "Todos". "Imprimir ou salvar PDF" usa a impressão do navegador, com uma folha só da consulta, os filtros e a data. Tela e planilha saem da mesma consulta (`earnings.build_report`), com os filtros aplicados na tela; a exportação fica desligada enquanto a tela não mostra o resultado dos filtros escolhidos, e o servidor recusa exportar "mês atual" ou "mês anterior" se o mês virou desde a consulta.

Banco: na primeira abertura depois da publicação, o servidor faz backup completo conferido em `data/backups/antes-trabalhos-<id>.sqlite3` (permissão 600) e cria as tabelas `entry_details` (serviço e duração de lançamentos novos) e `client_agreements` (prazo e observações por cliente), com o mesmo cuidado da issue #34: `BEGIN IMMEDIATE` com conferência refeita, vários processos abrem juntos e só um faz a mudança; se o backup falhar, nada muda e o painel não sobe. Nenhuma linha existente é lida para reescrita ou alterada. As tabelas são ligadas por id de lançamento e de cadastro, sem nome de empresa nem dono no código (pensando na issue #28). O código anterior ignora as duas tabelas, então voltar a versão é só reinstalar o código. É publicação posterior à 3.5.0: o gerador do pacote 3.5.0 recusa um commit que já traga esta área, e a versão que a levar precisa de pacote, instalador e reversão próprios. Regras em `earnings.py`; tela em `static/earnings.js` e `static/earnings.css`.

Testes: `tests/test_work_earnings.py` (migração, totais, médias, períodos, valores sem data exata conferidos com soma manual, salário fora do tempo, acordos, planilha aberta e conferida contra a consulta, rotas), `tests/test_trabalhos_350.py` (base criada pelo código publicado da 3.5.0: migra uma vez, sem mudar tabelas financeiras, e a 3.5.0 ainda abre, lança e desfaz na base migrada; `scripts/reverter_clientes.py` continua funcionando), `tests/test_earnings.cjs` (sugestão de data e legenda igual à da planilha) e `tests/browser/work-earnings.cjs`, que sobe `server.py` em 127.0.0.1 com dados fictícios e percorre acordo, lançamento, filtros, planilha baixada (inclusive com o filtro trocado antes de ela chegar), impressão e a previsão sugerida ao registrar os ganhos da agenda em 390 e 1440 px, no WebKit e no Chrome (PDF gerado e aberto no Chrome).
