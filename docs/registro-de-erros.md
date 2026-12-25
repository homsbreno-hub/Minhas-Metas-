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
| 25/12/2026 | Pacote da 3.7.0 (PR #51), achado no plano da migração | O roteiro mandava apagar `~/deploy-3.7.0` depois de aceito, mas o `reverter.py` só existia nessa pasta: sem ela, a volta exigia reenviar o pacote | O roteiro manda guardar a pasta (ou o `.zip`) e os backups até a próxima versão. O instalador guarda `reverter.py`, com `arquivos.py` e `instalar.py`, em `<pasta do backup>/scripts/`, e o "Para voltar" aponta para essa cópia. Teste: volta pela cópia, sem a pasta do pacote |
| 25/12/2026 | Pacote da 3.7.0 (PR #51), achado no plano da migração | Instalador morto no meio do ensaio deixava `<pasta do backup>/conferencia` com cópias do banco e o hash da senha do dono (`owner-auth.json`), e a execução seguinte não limpava | O ensaio sobe com uma credencial fictícia (o hash real não é mais copiado). Como no #61 da 3.6.0, a pasta inteira de uma tentativa que parou antes da troca sai: na hora, se falhou; na execução seguinte, antes de qualquer coisa, se morreu (e a instalação para se não conseguir). Só a pasta com `troca-iniciada.json` ou o marcador fica, e a execução seguinte manda retomar ou voltar. Uma instalação ou reversão por vez (trava, também no `reverter.py`). Testes: SIGKILL no backup, no ensaio, depois do ensaio, depois do marcador e no meio da troca; pasta sem permissão; limpeza do ensaio que falha; segunda instalação; reversão com a trava ocupada; ensaio sem a credencial real |
| 25/12/2026 | Pacote da 3.7.0 (PR #51), achado no plano da migração | A conferência do backup do instalador comparava só as 12 tabelas de dinheiro e o esquema; metas, agenda, histórico, chat e observações passavam só pelo `integrity_check` | A cópia é comparada com o banco em todas as tabelas (linhas e hash do conteúdo), inclusive `sqlite_sequence`. Teste: cópia com uma linha a menos (ou mudada) em cada tabela fora das de dinheiro é recusada |
| 25/12/2026 | Pacote da 3.7.0 (PR #51), achado no plano da migração | Os 2 scripts do plano aprovado (backup manual e conferência só leitura) ficavam fora do pacote, e o instalador recusa script fora da lista | Na lista `SCRIPT_SOURCES`, no gerador e nos testes do pacote; o instalador continua recusando script fora da lista. Testes dos 2 scripts sobre uma base da 3.6.0 |
| 25/12/2026 | Pacote da 3.7.0 (PR #51), achado no plano da migração | Pendentes até o #47 entrar na `main`: `tests/test_deploy_370.py` para no início com o #47 como 3.6.0 (`METAS_COMMIT_360=5b34fbb`: "O script reverter.py não é o do pacote"); o #51 ainda não contém o #53 | Pendente |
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
