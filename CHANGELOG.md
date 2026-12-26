# Histórico de versões

## 3.7.0 (não publicada)

Parte da 3.6.0 publicada e traz uma migração pequena. Como publicar e como voltar atrás: `deploy/versao-3.7.0/ROTEIRO.md`. Pré-requisitos: a 3.6.0 no ar, com o registro em `deploy/versao-3.6.0/publicacao.json`, e a issue #29 na `main`.

- **#29 Meus trabalhos e ganhos.** Descrição da funcionalidade na entrada da própria issue (vem com o merge dela). Na primeira abertura, o banco ganha as tabelas `entry_details` e `client_agreements`, vazias, e a marca `schema_trabalhos`, com backup conferido antes (`data/backups/antes-trabalhos-*`). Nenhuma linha existente muda.
- **Publicação:** pacote próprio em `deploy/versao-3.7.0/` (47 arquivos; novos: `earnings.py`, `xlsx.py`, `static/earnings.css` e `static/earnings.js`). O gerador exige `--commit-360` igual ao de `deploy/versao-3.6.0/publicacao.json` e recusa uma `main` sem os arquivos da #29. O instalador herda o da 3.6.0 (base no esquema anterior, ensaio numa cópia do banco, volta automática do código, marcador de instalação em andamento, retomada da conferência final) e confere a migração: só as duas tabelas novas e a marca, todo o resto do esquema e as tabelas financeiras idênticos, exatamente um backup `antes-trabalhos-*` conferido (nenhum numa base já migrada). A reversão é só do código: o código da 3.6.0 abre a base migrada e ignora as tabelas novas, que ficam para uma nova instalação.
- **Plano da migração** aprovado pelo dono em 25/12/2026 (issue #29): `deploy/versao-3.7.0/PLANO-MIGRACAO.md`. O pacote leva os 2 scripts dele (`scripts/backup_antes_370.py`, backup manual sem credenciais, e `scripts/conferir_depois_370.py`, conferência só leitura). O instalador compara o backup com o banco em todas as tabelas, ensaia com uma credencial fictícia (o hash da senha não vai para a cópia), apaga a pasta inteira de uma tentativa que parou antes da troca dos arquivos (na hora ou, se morreu, na execução seguinte) e nunca a de uma que chegou à troca (`troca-iniciada.json`), roda uma instalação ou reversão por vez e guarda o `reverter.py` na pasta do backup.
- **Testes:** `tests/test_deploy_370.py`, com o ensaio 3.6.0 → 3.7.0 → reversão → 3.7.0 de novo numa pasta que imita `/home/Behoms/metas` (a 3.6.0 instalada pelo próprio instalador dela sobre a 3.5.0 publicada). As partes que dependem do código da #29 são puladas enquanto ela não estiver na árvore.

## 3.6.0 (publicada em 25/12/2026)

Publicada às 23h33 (Brasília), commit `72f4131`. Registro em `deploy/versao-3.6.0/publicacao.json`. Textos pendentes, sem efeito em valores: issue #63 (3.6.1).

Parte da 3.5.0 publicada (commit `4caafd9`) e não muda o banco de dados (`metas.sqlite3`). Com a #11, o banco de acesso (`access.sqlite3`, sessões e tentativas de senha) ganha a tabela `devices`, só com o sha256 dos aparelhos conhecidos e da sessão que gravou cada um, que a 3.5.0 ignora numa reversão. Como publicar e como voltar atrás: `deploy/versao-3.6.0/ROTEIRO.md`. Pré-requisito: a issue #30 na `main`.

- **#30 Início do computador.** Na primeira tela, a meta geral à esquerda, com o prazo e quanto falta, e à direita "A receber agora", a meta do mês e os próximos agendados. Cabe numa janela de notebook comum (a partir de 650 px de altura com 1280 px de largura, e de 740 px entre 1024 e 1279 px), sem nada embaixo do botão "Versão celular". Mais baixa que isso numa tela estreita (1024 x 660), a meta geral ainda cabe inteira e cada bloco da direita mostra o título e a primeira linha; o resto segue rolando. Sem pagamento vencido, a próxima ação continua no herói, como antes. "Sair" e "Descartar" pedem confirmação também no computador. O celular não muda (capturas comparadas, idênticas). Muda só `static/display-mode.css` e `static/display-mode.js`, sem migração.
- **#11 Acesso do dono.** O limite de senha conta o endereço real do visitante, que o balanceador do PythonAnywhere informa em `X-Real-IP` (conferido com o fim de `X-Forwarded-For`), e não mais o do balanceador: tentativas de terceiros não bloqueiam o dono. Cabeçalho forjado ou estranho cai numa contagem única; IPv6 conta por /56; há um limite global (50 erros numa janela fixa de 15 minutos, 10 conferências simultâneas) e o navegador em que o dono já entrou fica conhecido (cookie de aparelho), com contagem própria e fora do limite global. "Sair" mantém o aparelho; "Sair e esquecer este aparelho", em "Empresas e ajustes", é para computador emprestado. Sair com a sessão vencida leva à tela de senha em vez de "Não foi possível sair". Envios sem sessão aceitam no máximo 8 KB. `/api/acesso/endereco` (só o dono) serve para conferir na hospedagem. Muda `cloud_app.py`, `static/cloud.js` e `static/cloud.css`.
- **Correções da auditoria de 24/12 (#59), se mescladas antes de gerar o pacote.** Adiar o início da meta geral não esconde mais uma meta mensal cadastrada (o ajuste é recusado com mensagem). Uma falha no meio da resposta do chat não deixa o cartão fora da conversa: tudo é gravado junto ou nada. No tema escuro, o valor do rodapé "SEU OBJETIVO" fica legível. Um backup de meta que falha não deixa arquivo parcial. Na versão computador, o botão "Versão celular" deixa de flutuar e fica no fim do cabeçalho em todas as telas, o Início inclusive, em computador, tablet e celular, com 44 pt de toque ou mais (só o ícone em janela de menos de 1280 px, inclusive na página reduzida de tablet e celular), e não cobre mais valores; no celular, a pré-mensagem da abertura do dia tem área de toque de 44 px. Em Registros, pela data do trabalho com "Incluir valores sem data exata", um lançamento sem dia trabalhado entra pelo mês do recebimento (ou, se não recebido, da previsão), não mais em qualquer período; sem mês nenhum, fica fora e é avisado à parte (erro presente na versão no ar). O instalador apaga a cópia do banco de uma tentativa que parou antes da troca dos arquivos e recusa duas instalações ao mesmo tempo. Muda `domain.py`, `server.py`, `calculations.py`, `general_goals.py`, `monthly_goals.py`, `static/style.css`, `static/display-mode.css`, `static/presentation.js`, `static/app.js` e `deploy/versao-3.6.0/instalar.py`, sem migração.
- **#45 Turno só para trabalho por hora.** Na agenda, "Iniciar turno" aparece só para cliente por hora (como a RT166). Trabalho de valor fixo nunca mostra turno: com lançamento programado ou a receber, fica "Aguardando recebimento · R$ X previsto para DD/MM", com Editar horário, Editar e, a partir do dia, "Não trabalhei"; depois do dia não pede "Registrar ganhos" nem "Como foi o turno?" (o recebimento segue por "Esperando você" na data prevista). Turno e contador são só para trabalho por hora (regra do dono): o servidor recusa o início de valor fixo pela agenda, pelo botão geral e pelo chat ("<cliente> é de valor fixo: trabalho de valor fixo não tem turno e fica aguardando o recebimento"), e o botão geral lista só clientes por hora. Um turno de valor fixo aberto por uma versão anterior continua podendo ser encerrado: mostra "Valor combinado (fixo)" e o tempo registrado, sem estimativa por minuto, e encerra com "Saída registrada: R$ X pelo valor combinado a receber." Textos de valor fixo dizem "por trabalho", não "por turno".
- **#45 "Por hora" ou "Valor fixo" em todo lançamento e agendamento.** Em "Registrar freelance", "Incluir projeto" e "Agendar freelance", depois de escolher o cliente aparecem as duas opções; no cliente cadastrado vem marcada a forma do cadastro (no por hora, com o valor da hora preenchido). Trocar a forma (ou o valor da hora) avisa que muda a forma de pagamento do cliente dali em diante; a troca vai junto com o pedido (`workplace_change`) e o servidor grava os dois numa transação só, sem reescrever lançamentos antigos: recusado o lançamento, o cadastro fica como estava, e desfazer o lançamento ou o agendamento desfaz a troca. No agendamento, por hora pede o valor da hora e não cria valor programado (o valor sai do turno); valor fixo pede o valor fechado. "Editar" e "Definir local e valor" da agenda também perguntam a forma (trabalho com lançamento mantém a dele). O passo a passo do chat sempre pergunta "Valor fixo ou por hora?" depois do cliente, com a forma do cadastro primeiro; a troca vai no cartão e é gravada na confirmação.
- **#45 Revisão independente:**
  - o botão geral "Iniciar turno" só sugere e liga trabalho por hora; o servidor recusa ligar o turno a trabalho ou cliente de valor fixo;
  - o trabalho já lançado segue a forma com que foi lançado (`pay_mode` no retrato, pela história das mudanças do cliente): trocar a forma do cliente não o transforma, e o encerramento nunca troca o valor de um lançamento existente;
  - o chat oferece no "Em qual trabalho?" só clientes por hora e não fala em turno no pagamento antecipado de trabalho de valor fixo;
  - regra única da forma do trabalho: `_job_pay_mode` no servidor (condições gravadas do lançamento ligado, ou a forma do cliente quando ele nasceu) e `MetaPresentation.jobPayMode` na tela, usadas na agenda, no Início, no botão geral do turno, no editor da agenda, no chat e no início e encerramento do turno;
  - o servidor recusa, sem mudar nada, o turno pela agenda para trabalho ou cliente de valor fixo ("Registrar ganhos" com a forma trocada pede o valor em reais);
  - trabalho registrado pela agenda ("Registrar ganhos") e turno do mesmo local e dia pelo botão geral não contam duas vezes (ver #58); "Registrar ganhos" depois do turno é recusado mostrando o lançamento existente;
  - "Editar" da agenda mostra como o cliente paga e não pede valor combinado para cliente por hora; depois do dia, o trabalho sem turno pede "Registre o valor do trabalho"; "Ver turno" só no trabalho do cliente do turno aberto; a frase do Início só fala em turno com trabalho por hora; em Ajustes, "R$ X · valor fixo".
- **#58 Nada conta duas vezes: "É o mesmo trabalho?".** Com lançamento do mesmo cliente para o mesmo dia de trabalho (recebido, a receber ou programado, com ou sem agenda), todo registro pergunta "Já existe R$ X da <cliente> para DD/MM. É o mesmo trabalho?": encerramento do turno, formulário, "Registrar ganhos", Agendar e Editar/Confirmar com valor e o cartão do chat (o chat não decide mais sozinho: o cartão avisa o que já existe). Com mais de um lançamento no dia, a pergunta mostra todos, cada um com o que "Sim" faz, e o dono escolhe qual ou "nenhum". "Sim" usa o lançamento existente (decisões do dono de 25/12): recebimento menor que o previsto é parcial (o que falta continua a receber, num lançamento ligado, com a mesma previsão); o programado passa a a receber quando o trabalho feito é registrado, nunca a recebido; recebimento maior vale o que entrou; no turno por hora, o valor já lançado (antes ou durante o turno) fica como está e a diferença das horas e da comissão entra a receber, sem o total passar do valor do turno (lançado maior que o turno: nada a receber); comanda da RT166 incluída depois do encerramento muda só o que falta receber, sem mudar o que já foi recebido, e o "Desfazer" da comanda volta tudo. Tudo isso segue uma conta só do trabalho: a soma dos lançamentos ativos é o maior entre o valor do turno, o que o lançado antes valia e o que já entrou, menos o que o dono cancelou a receber; cada mudança refaz só o a receber que equilibra, e nada cancelado pelo dono volta. "Registrar ganhos" por hora e o formulário com horas também lançam a diferença das horas. "Recebi outro valor" com valor menor é parcial (decisão 7). O chat pergunta de qual trabalho é um recebimento sem data quando há um só trabalho em aberto do cliente. "Não" lança um trabalho novo. O servidor exige a resposta com a prova da pergunta (`same_job_token`): sem ela, com o dia mudado depois da pergunta (outro aparelho) ou embutida na proposta, a pergunta é refeita e nada é gravado. "Voltar" não grava nada e não mostra erro. Com troca da forma do cliente no mesmo pedido, "Sim" é recusado. "Registrar ganhos" e "Não trabalhei" são recusados com o turno ligado aberto; o botão geral do turno deixa escolher qualquer cliente e data; recusas da central mostram a mensagem real; o encerramento do turno pode ser desfeito em 10 segundos.
- **Publicação:** pacote próprio em `deploy/versao-3.6.0/` (43 arquivos, nenhum novo). O gerador exige o commit da 3.5.0 igual ao de `deploy/versao-3.5.0/publicacao.json` e recusa uma `main` em que nenhum arquivo mude. O instalador confere que o código no ar é o do pacote 3.5.0 e que a base está no esquema dela, ensaia a versão nova numa cópia do banco e exige tabelas financeiras e esquema idênticos, sem backup novo (sinal de migração). Se a volta automática do código falhar (disco cheio), ele lista os arquivos que ficaram na versão nova e indica o `reverter.py`; morto antes da conferência final, ele a refaz na execução seguinte (marcador `instalacao-em-andamento.json`). O gerador recusa uma lista da pasta de trabalho diferente da do commit. A reversão é só do código.
- **Testes:** `tests/test_deploy_360.py`, com o código da 3.5.0 lido do commit publicado (`tests/versao_350.py`), inclui o ensaio 3.5.0 → 3.6.0 → reversão numa pasta que imita `/home/Behoms/metas`. Os testes de navegador `clients-payment` e `fixed-value-matrix` rodam com o relógio fixado no servidor e no navegador (`tests/browser/fixed_clock.py`; `BROWSER_CLOCK` escolhe a hora), sem depender da hora em que rodam; a matriz inclui o turno que atravessa a meia-noite e a virada do mês.

## 3.5.0 (publicada em 24/12/2026)

Publicada às 15h31 (Brasília), commit `4caafd9`. Registro em `deploy/versao-3.5.0/publicacao.json`.

Parte da 3.4.0 publicada e traz uma migração de banco. Como publicar e como voltar atrás: `deploy/versao-3.5.0/ROTEIRO.md`. Pré-requisito: a 3.4.0 no ar e conferida.

- **#34 Forma de pagamento por cliente.** Cada cliente de freelance ou projeto tem tipo e forma de pagamento (por hora ou valor fixo). O contador vale para projeto por hora, o lançamento manual aceita horas e cadastra o cliente novo junto, e o chat guiado pergunta como o projeto paga. Na primeira abertura, o banco ganha a coluna `category` em `workplaces` (todo cliente existente fica como freelance) e a tabela `entry_terms` (vazia; só lançamentos novos ganham linha), com backup conferido antes (`data/backups/antes-clientes-*`). Nenhum lançamento existente muda.
- **Revisão das skills sobre a 3.5.0:**
  - depois de "entrei 18h10" sem o cliente, só o nome do cliente vira o cartão de início; "recebi 200 do bar", "o bar me pagou 200" e "vou receber 300 do bar amanhã" seguem como lançamentos;
  - no passo a passo, o nome do cliente digitado depois de "entrei 18h10" gera o cartão de início e o registro continua de onde parou;
  - trocar o cliente num cartão por horas recalcula o valor com o valor da hora do novo cliente (o cartão mostra o que a confirmação grava); cliente que não cobra por hora pede o valor corrigido;
  - cliente com comissão (RT166) não é lançado por horas no formulário, no chat guiado nem no servidor: horas × valor da hora deixariam a comissão de fora, então o valor vai em reais, com a comissão;
  - o gerador do pacote 3.4.0 recusa um commit que já traz a 3.5.0, e a lista da 3.4.0 voltou a não ter `clients.py`.
- **Publicação:** pacote próprio em `deploy/versao-3.5.0/` (43 arquivos, com `clients.py`). O instalador confere que o código no ar é o do pacote 3.4.0 (pelo commit em que ele foi gerado), ensaia a migração numa cópia do banco e compara as tabelas financeiras tratando a coluna e a tabela novas. O pacote leva `scripts/reverter_clientes.py`: numa reversão, o código da 3.4.0 não abre a base migrada (grava `workplaces` sem nomear as colunas), então o roteiro de volta desfaz o esquema depois de restaurar o código, mantendo todos os lançamentos.
- **Testes:** os pacotes 3.4.0 e 3.5.0 são testados com o código da 3.4.0 lido do commit da `main` (`tests/versao_340.py`). O CI passa a buscar o histórico inteiro do Git.

## 3.4.0 (publicada em 24/12/2026)

Publicada às 15h25 (Brasília), commit `b57b5fb`. Registro em `deploy/versao-3.4.0/publicacao.json`. O código no ar antes dela tinha publicações feitas direto na hospedagem em 01/12, 12/12 e 19/12, sem registro; todos os arquivos correspondiam a commits já contidos na 3.4.0.

Reúne tudo o que entrou na `main` depois da última publicação, de 20/11/2026. Como publicar e como voltar atrás: `deploy/versao-3.4.0/ROTEIRO.md`. Nenhum lançamento é alterado pela instalação. A migração só cria tabelas e índices que faltam e reconcilia a agenda.

### Metas

- **#4 Ciclo da meta mensal pelo painel.** No último dia do mês, o dono encerra a meta do mês e cadastra a do mês seguinte, sem mexer em arquivos. Há backup do banco antes de cada confirmação. A fila "Esperando você" deixa de pedir de novo o que já foi recebido ou cancelado.
- **#6 Salário, projeto e freelance separados.** A meta mensal conta só freelance. Salário (como Felhen) e projetos (como NetEasy) contam na meta geral. Os registros mostram o tipo e permitem filtrar por ele.
- **#10 Ciclos da meta geral (2027 em diante).** A meta de 2026 pode ser encerrada a partir do último dia do prazo, com um retrato do resultado. A próxima é criada pelo painel, com valor, início e duração. Cada recebimento conta numa única meta.
- **#17 Limpeza dos backups automáticos de metas.** Ficam os 20 mais recentes e o último de cada mês, para não esgotar o disco da conta gratuita. Cópias manuais nunca são apagadas.
- **#37 Meta geral de 1, 2 e 3 meses.** As durações curtas ficam a um toque, e logo depois vem o passo "Agora a meta deste mês".

### Agenda, turnos e registros

- **#3 Cancelamento de trabalhos antigos.** O botão "Não trabalhei" volta a funcionar com agendas antigas, e o motivo das recusas aparece na tela.
- **#23 Agenda acompanha o lançamento.** Cancelar o lançamento cancela a agenda. Receber conclui a agenda. Agendas que ficaram presas são corrigidas ao abrir o banco.

### Chat

- **#35 Chat por regras.** Lançar, cancelar e consultar por mensagem ("recebi 200 do bar ontem", "quanto falta?"), sempre com um cartão para confirmar. Há passo a passo guiado e uma saudação na primeira abertura de cada dia. Funciona sem IA. A IA, se configurada, só entra quando as regras não entendem.

### Celular e aparência

- **#8 e #9 Painel no celular.** Os controles saem de cima do total, e o texto do anel de progresso cabe no celular.
- **#36 Layout do celular revisado tela por tela**, sem mudar o computador (capturas de 1440 px comparadas, idênticas).
- **#32 Landing sem promessa de "comissão"**, e os estilos do painel fechados a quem não está logado.
- **#38 Landing nova.** `/` mostra para quem é o painel, com demonstração de dados fictícios. A senha fica em `/entrar`. O PR dizia que dependia da aprovação do dono: confirmar antes de publicar.

### Acesso e segurança

- **#33 Login sem bloqueio longo.** A senha é conferida fora da transação do banco de sessões. O bloqueio é fixo: 15 minutos depois da quinta senha errada.
- **#39 Revisão final da `main`:**
  - o mesmo trabalho não conta duas vezes quando é lançado pelo chat ou pelo formulário e depois registrado com o turno;
  - editar a agenda não desfaz a edição feita pela lista;
  - o chat não gera dois cartões quando a mesma mensagem chega por dois processos;
  - o painel continua rápido com muitos registros (índice no histórico de ações);
  - o redirecionamento para HTTPS não aceita quebra de linha no endereço;
  - uma comanda esquecida ainda entra num turno da RT166 já fechado.
- **Revisão das skills sobre a 3.4.0:**
  - editar só o valor de um cartão de salário ou projeto não inventa uma data de trabalho, e a edição envia só o que a pessoa mudou (trocar só a origem não grava o tipo adivinhado pela origem antiga);
  - os atalhos que enviam ("Quanto falta?", "A receber"...) não apagam o que a pessoa estava digitando;
  - quando a IA responde mas falta um dado (data, origem), a pergunta dela chega à conversa e a IA não aparece como falha;
  - a mensagem reenviada enquanto ainda é respondida recebe resposta na hora, sem prender o chat por até 130 s;
  - recebimento adiantado pelo chat para um trabalho da agenda fica ligado a ele ("pago antes"), e o dia dito errado perto de um agendado gera aviso;
  - a tela de senha mostra o motivo do servidor (muitas tentativas ao mesmo tempo, bloqueio);
  - banco de sessões ocupado responde "tente novamente" em vez de mandar o dono para a tela de senha;
  - "Tentar de novo" numa aba aberta durante a publicação vale como repetição da ação já aplicada;
  - o resumo do cartão em "Esperando você" reconhece o local escrito sem acento.

### Manutenção

- **#19 Testes automáticos** em cada PR e na `main` (GitHub Actions, Python 3.13).
- **Pacote e roteiro de publicação da 3.4.0** (`deploy/versao-3.4.0/`): pacote reprodutível com 42 arquivos, instalador com backup e conferência das tabelas financeiras, e reversão só do código.

## 3.3.3 (publicada em 20/11/2026)

Revisão pós-login (painel, abas, meta geral, layout por largura) e texto de "quanto falta" considerando o programado. Registro em `deploy/layout-pos-login/publicacao.json` e `deploy/texto-meta-20261120/publicacao.json`. Código correspondente: commit `1b04026`.
