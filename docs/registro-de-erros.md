# Registro de erros

Regra do dono, definida em 24/12/2026: **nada é publicado com erro conhecido**. Cada versão é testada e revisada quantas vezes for necessário. A revisão independente roda em ciclo até não sobrar nenhum achado alto ou médio confirmado.

Todo erro encontrado entra aqui, venha ele do dono, de uma revisão ou do deploy. Cada registro diz o que aconteceu, como foi achado, a causa, a correção e o teste que impede o erro de voltar. Quem corrige um erro atualiza este arquivo no mesmo PR da correção.

## Antes de mesclar ou publicar

1. Testes automáticos verdes, local e no CI: Python, Node e navegador (celular 390 px e computador 1440 px, WebKit e Chrome).
2. Cenários parecidos com os dados reais do dono, sempre com dados fictícios: clientes de valor fixo e por hora, RT166 com comissão, salário, projeto, lançamentos programados e a receber, pagamento antes do trabalho e turno aberto vindo da versão anterior.
3. Valores conferidos com soma feita à mão nos testes.
4. Uma regra de negócio vale em todos os pontos que a usam: agenda, Início, formulários, chat e servidor. O servidor é a última barreira e recusa estados inválidos.
5. Revisão independente com verificação adversarial. Achado alto ou médio confirmado volta para correção e passa por nova revisão.
6. No deploy: pacote com sha256 conferido, backup, ensaio numa cópia do banco, comparação das tabelas financeiras, Reload e prova de que a versão nova está rodando.

## Erros encontrados

### Na produção, achados pelo dono

| Data | Erro | Causa | Correção e teste |
|---|---|---|---|
| 24/12/2026 | Trabalho de valor fixo, já lançado, aparecia com "Iniciar turno" na agenda e no "Ver agenda" do Início, em vez de "Aguardando recebimento" (#45) | A agenda tratava todo trabalho confirmado do dia como se dependesse de turno, sem olhar a forma de pagamento. A regra já estava decidida na #34, mas não foi aplicada de ponta a ponta. | PR #47: turno só para trabalho por hora, com a regra única decidida pelo próprio trabalho já lançado; testes da agenda nos estados antes, no dia e depois do dia |
| 24/12/2026 | Turno de valor fixo aberto mostrava "Horas: R$ …" e "Estimativa atualizada por minuto". O chat dizia "A estimativa já começou". O valor não mudava, mas parecia cobrança por minuto (#45) | Os textos eram os mesmos para turno por hora e de valor fixo | PR #47: "Valor combinado (fixo)" e "Chegada registrada"; testes de texto para os dois tipos |

### No deploy

| Data | Erro | Como foi achado | Correção |
|---|---|---|---|
| 24/12/2026 | O código no ar não era o registrado em 20/11: 19 arquivos tinham sido trocados direto na hospedagem em 01/12, 12/12 e 19/12, sem registro | O instalador da 3.4.0 conferiu os sha256 e parou antes de mudar qualquer coisa | Conferido arquivo a arquivo: todos já estavam na 3.4.0. Agora cada publicação tem `deploy/versao-x/publicacao.json` |
| 24/12/2026 | O Reload da 3.5.0 não apareceu no log do servidor | Conferência depois do Reload | A versão foi comprovada pelo painel do dono: a exportação trouxe a tabela nova. Toda publicação exige uma prova de versão em execução |

### Em revisão, antes de publicar

| Data | Onde | Erro | Correção |
|---|---|---|---|
| 24/12/2026 | Instalador da 3.6.0 (PR #44) | Com o disco cheio na troca de arquivos, a volta automática também falhava, mas a mensagem dizia "código restaurado" | Restauração arquivo a arquivo, mensagem só com o que aconteceu; teste de ENOSPC |
| 24/12/2026 | Instalador da 3.6.0 (PR #44) | Instalador morto na conferência final: na execução seguinte, respondia "já instalada" | Marcador de instalação em andamento e retomada da conferência; teste com SIGTERM |
| 24/12/2026 | Instalador da 3.6.0 (PR #44) | Mensagens contraditórias ("restaurado" e "não pôde ser restaurado"); erro do sistema depois da troca descrito como restauração; outro pacote aceito depois de uma instalação interrompida | Causa separada da frase de restauração; erros depois da troca dizem "não faça Reload"; outro pacote é recusado; testes de cada caso |
| 24/12/2026 | Gerador do pacote (PR #44) | Usava a lista de arquivos da pasta de trabalho, não a do commit | Recusa quando as duas são diferentes; teste |
| 24/12/2026 | Valor fixo x por hora (PR #47) | O botão geral "Iniciar turno" escolhia sozinho o trabalho de valor fixo e ligava o turno a ele | Em correção: a sugestão considera só trabalho por hora, e o servidor recusa agenda de trabalho fixo |
| 24/12/2026 | Valor fixo x por hora (PR #47) | Encerrar o turno fixo aberto trocava a data prevista do lançamento pela data de hoje | Em correção: mantém o due_on do lançamento reaproveitado |
| 24/12/2026 | Valor fixo x por hora (PR #47) | Trocar a forma de pagamento do cliente mudava trabalhos já lançados (R$ 200 virava R$ 100) | Em correção: a forma vem do trabalho já lançado; o servidor não sobrescreve valor fixo com valor por hora |
| 24/12/2026 | Valor fixo x por hora (PR #47) | Troca de forma não atômica; o chat oferecia turno para cliente fixo; o editor da agenda não perguntava "Por hora / Valor fixo" | Em correção |
| 24/12/2026 | Início no computador (#30) | Em tela de notebook, "Próximos agendados" não cabia e o botão "Versão celular" cobria valores; a próxima ação sumia sem pagamento vencido | Regras para janela baixa e classe `has-due`; testes em 1366×657, 1536×730, 1280×720 e 1024×660 |
| 24/12/2026 | Pagamento por cliente (3.5.0, #34) | Nove achados da revisão, entre eles: "Em qual trabalho?" capturava a mensagem seguinte e transformava um recebimento em início de turno; trocar o cliente num cartão por horas gravava valor diferente do mostrado; RT166 lançada por horas sem comissão | Corrigidos antes da publicação, com um teste de regressão para cada |
| 24/12/2026 | Meus trabalhos e ganhos (#29) | Desfazer um lançamento com acordo salvo falhava na 3.5.0 ("FOREIGN KEY constraint failed"); desfazer a conclusão deixava o serviço e a duração; a planilha mostrava 01/MM para valor sem dia; a exportação era recusada a cada virada de dia; filtro não achava cliente com espaço sobrando no nome | Corrigidos no PR #53, com testes |
| 24/12/2026 | Auditoria da main (#59) | Adiar o início da meta geral para depois de um mês com meta mensal escondia essa meta do painel e impedia encerrá-la: a regra de concorrência só protegia o lado do prazo | O ajuste do início é recusado, dentro do `BEGIN IMMEDIATE`, quando deixaria uma meta mensal (aberta ou encerrada) fora do período; testes em sequência, com a gravação no instante do bloqueio e com duas threads |
| 24/12/2026 | Auditoria da main (#59) | Uma falha no meio da resposta do chat gravava o cartão sem a mensagem; a repetição dizia que o cartão "já está na conversa", e ele não estava | Cartão, mensagens, botões e rascunho numa única transação: a falha não grava nada e a repetição traz o cartão; teste com a falha em cada gravação |
| 24/12/2026 | Auditoria da main (#59) | No tema escuro, o valor do rodapé "SEU OBJETIVO" ficava verde sobre verde (contraste 1,2:1) | O rodapé usa o texto claro nos dois temas; teste de navegador com `prefers-color-scheme: dark`, celular e computador, contraste de 4,5:1 em todo texto do rodapé e do cabeçalho (`tests/browser/theme-and-toggle.cjs`) |
| 24/12/2026 | Auditoria da main (#59) | `desktop-identical.cjs` falhava sempre na main: a base padrão era um commit de antes da #30 | A base padrão é o ponto em que a branch saiu da `origin/main` (na main, a própria `origin/main`); mudança proposital do computador declarada em `MOBILE_QA_EXPECTED` |
| 24/12/2026 | Auditoria da main (#59) | Backup de meta que falhava no meio deixava um arquivo parcial com nome de backup automático, nunca limpo | O backup é gravado com nome temporário, conferido e só então renomeado; o parcial é apagado na falha e a meta não muda; testes com disco cheio, cópia corrompida e falha ao renomear |
| 24/12/2026 | Auditoria da main (#59) | No computador, o botão "Versão celular" cobria valores ao abrir a Agenda, os Registros, a Análise e Empresas e ajustes; no celular, a pré-mensagem da abertura do dia tinha 42 px de altura | Fora do Início, o botão fica no cabeçalho; a pré-mensagem tem 44 px; testes de navegador em 1440x900, 1366x657, 1280x720 e 1024x660 e no celular |
| 24/12/2026 | Registros, no ar desde a 3.5.0 (#59) | Pela data do trabalho, com "Incluir valores sem data exata", o relatório de Registros (servidor e tela) somava os lançamentos sem dia trabalhado de qualquer período (no teste, outubro mostrava R$ 4.200,00 de novembro e dezembro) | Regra do dono: entra pelo mês do recebimento ou, se não recebido, da data prevista; mês de outro período não conta; sem mês nenhum, fica fora e é avisado à parte (`no_month`). `calculations.undated_month`, a mesma do PR #53, em `domain.report` e em `presentation.js`; `tests/test_records_undated_month.py` com soma à mão e a tela rodada no Node comparada com o servidor |
| 24/12/2026 | Roteiro e instalador da 3.6.0 (#59) | O roteiro pedia espaço para uma cópia do banco (o ensaio usa duas); uma falha no backup ou no ensaio deixava a cópia do banco órfã; o retorno dependia de `~/deploy-3.6.0`, que o roteiro mandava apagar; o README dizia que a próxima versão era a 3.4.0 | Roteiro com duas cópias e a pasta mantida até a próxima versão; o instalador apaga a pasta da tentativa que parou antes da troca, também quando o console fechou no meio (na execução seguinte), e recusa uma segunda instalação simultânea; README com a 3.5.0 no ar e a 3.6.0 em preparo; testes em `tests/test_deploy_360.py` |
| 24/12/2026 | Revisão independente do PR #61 (#59) | A mesma mensagem do chat, com a reserva vencida (resposta lenta) e respondida por outro processo, gerava um segundo cartão | Se a mensagem da pessoa já estava gravada, a transação é desfeita e a resposta é de repetição; teste com a outra resposta gravada no meio |
| 24/12/2026 | Revisão independente do PR #61 (#59) | Celular em "Versão computador": fora do Início, o botão "Versão celular" no cabeçalho encolhia para cerca de 58x17 pt | O botão só vai para o cabeçalho com mouse (`hover` e ponteiro fino); no toque continua flutuando, ajustado ao zoom; teste em 360, 390 e 430 px com toque, nas seis telas |
| 24/12/2026 | Revisão independente do PR #61 (#59) | Instalador da 3.6.0: falha ou console fechado entre o fim do ensaio e o marcador deixava uma cópia órfã do banco; a mensagem de limpeza falava de cópia mesmo quando não havia | Marcador e `troca-iniciada.json` gravados dentro da proteção de antes da troca; a execução seguinte apaga toda pasta sem `troca-iniciada.json` nem marcador, dizendo só o que existia; testes |
| 24/12/2026 | Revisão independente do PR #61 (#59) | O aviso de Registros contava lançamentos cancelados ("R$ 0,00 em 1 lançamento(s)…") | `active_count` no servidor e na tela; cada frase só aparece com lançamento não cancelado; teste com a tela rodada no Node |
| 23 e 24/12/2026 | Revisão final da 3.4.0 (#39 e skills) | Dupla contagem do pagamento antecipado ao encerrar o turno; lacuna entre metas gerais; concorrência entre meta mensal e meta geral; chave de ação reutilizada; tipo de renda gravado ao editar um cartão; data de trabalho inventada para salário e projeto; chat segurando o processo; injeção de cabeçalho no redirecionamento; painel levando 23 s; landing prometendo exemplos que o chat não entendia | Corrigidos antes da 3.4.0, com testes |
