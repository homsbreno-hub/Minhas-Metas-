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
| 23 e 24/12/2026 | Revisão final da 3.4.0 (#39 e skills) | Dupla contagem do pagamento antecipado ao encerrar o turno; lacuna entre metas gerais; concorrência entre meta mensal e meta geral; chave de ação reutilizada; tipo de renda gravado ao editar um cartão; data de trabalho inventada para salário e projeto; chat segurando o processo; injeção de cabeçalho no redirecionamento; painel levando 23 s; landing prometendo exemplos que o chat não entendia | Corrigidos antes da 3.4.0, com testes |
| 24/12/2026 | Meus trabalhos e ganhos (#29, PR #53) | A duração estimada no lançamento agendado prevalecia sobre o tempo real do contador (8h estimadas, 4h reais: a média por hora saía pela metade), também no projeto por hora e no pago antes | O fechamento que reaproveita o lançamento grava o tempo real em `entry_details`, com desfazer pela coluna `previous`; `RealShiftTimeTest` (soma à mão de horas e média) |
| 24/12/2026 | Meus trabalhos e ganhos (#29, PR #53) | Descrição ou serviço longo sem espaço criava rolagem lateral no celular na lista Lançamentos | `overflow-wrap:anywhere` e `min-width:0` em `static/earnings.css`; `tests/browser/work-earnings.cjs` (passo 7c, 360, 390 e 430 px) |
| 24/12/2026 | Meus trabalhos e ganhos (#29, PR #53) | Datas da planilha gravadas como texto: ordenar ou filtrar por data no Excel dava ordem errada | Datas como número de série do Excel com formato dd/mm/aaaa (`xlsx.Date`); "MM/AAAA (sem dia)" segue texto; `SpreadsheetDatesTest` (também com openpyxl) |
| 24/12/2026 | Meus trabalhos e ganhos (#29, PR #53) | Base criada por um commit anterior da branch (entry_details sem `previous`) não ganhava a coluna, e o desfazer quebrava com erro 500 | A migração confere `PRAGMA table_info` e acrescenta a coluna, com backup; `test_details_table_without_the_previous_column_gains_it_and_undo_works` |
| 24/12/2026 | Meus trabalhos e ganhos (#29, PR #53) | Desfazer o único lançamento do serviço filtrado travava a área em erro, com os números do lançamento desfeito na tela | Servidor trata cliente ou serviço que sumiu como consulta vazia; a tela refaz as opções, volta a "Todos" e nunca mantém números de uma consulta anterior; `test_client_without_work_and_filters` e `work-earnings.cjs` (passo 6b) |
| 24/12/2026 | Meus trabalhos e ganhos (#29, PR #53) | "Como foi o turno?" trocava a previsão já combinada do trabalho pela data calculada pelo acordo | Previsão combinada (agenda ou lançamento ligado) é a sugestão; o acordo aparece só como referência, e a data do acordo vale só sem previsão; `work-earnings.cjs` (passo 7b) |
| 24/12/2026 | Meus trabalhos e ganhos (#29, PR #53, code-review) | A resposta de uma consulta que chegava com outra já agendada religava a planilha com os filtros antigos | Exportação só religa sem consulta agendada; `work-earnings.cjs` (passo 6c) |
| 24/12/2026 | Meus trabalhos e ganhos (#29, PR #53, code-review) | Uma data fora do padrão numa importação antiga derrubava a exportação da planilha | A célula vira texto quando a data não é um dia válido; `test_a_date_outside_the_pattern_does_not_block_the_spreadsheet` |
| 24/12/2026 | Meus trabalhos e ganhos (#29, PR #53, code-review) | "Período" sem uma das datas deixava na tela os números da consulta anterior; com erro na consulta, os acordos sumiam | A tela limpa os números e mantém os acordos editáveis, sem valores do período; `work-earnings.cjs` (passo 6c) |
| 24/12/2026 | Registros e Meus trabalhos e ganhos (auditoria, issue #59) | Pela data do trabalho, com "Incluir valores sem data exata", o relatório de Registros somava lançamentos sem dia trabalhado de qualquer período; a área nova os deixava sempre fora, mesmo do mês deles | Regra única (`earnings.undated_month`, igual em `domain.report` e `presentation.js`): sem dia exato, entra pelo mês dele; sem mês nenhum, não entra em período nenhum e é avisado; `tests/test_export_consistency.py` (soma à mão) e `test_different_periods` |
| 24/12/2026 | Exportações (auditoria, issue #59) | Faltava conferir que tela, planilha, exportação JSON e PDF dão as mesmas somas com cancelado, desfeito, duplicado e cancelado, sem data exata e filtros | `tests/test_export_consistency.py` (tela, planilha, JSON e Registros) e `work-earnings.cjs` (totais na folha impressa) |
