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
| 24/12/2026 | Acesso do dono (#11), achado na 3.5.0 no ar | `client_address` usava `REMOTE_ADDR`, que no PythonAnywhere é o balanceador: cinco senhas erradas de qualquer visitante bloqueavam o dono por 15 minutos, e as cinco vagas de conferência simultânea eram divididas por todos | Endereço real por `X-Real-IP` conferido com o último salto de `X-Forwarded-For`, só quando a conexão vem da rede interna; cabeçalho ausente, malformado ou contraditório numa contagem única; IPv6 por /64; limite global (50 erros, 10 conferências simultâneas) e cookie de aparelho conhecido para o dono não ser bloqueado. Testes em `tests/test_login_limit.py` (visitantes atrás do mesmo balanceador, mesmo IP real, cabeçalho forjado, vagas por IP real, modo local) |
| 24/12/2026 | Acesso do dono (#11), achado na 3.5.0 no ar | "Sair" com a sessão já vencida falhava para sempre: o servidor respondia 401 e o painel mostrava "Não foi possível sair", sem levar à tela de senha | `/sair` sem sessão válida responde ok, limpa o cookie e manda para `/entrar`; o painel também trata o 401 do servidor antigo. Testes em `tests/test_login_limit.py`, `tests/test_cloud_exit.cjs` e `tests/browser/login-saida.cjs` |
| 24/12/2026 | Acesso do dono (PR #62), bateria independente | Quem tem uma conexão IPv6 /56 (dez redes /64, cinco erros cada) atingia o limite global e trancava o dono num aparelho sem o cookie, inclusive o de sempre logo depois de "Sair", que apagava o aparelho | IPv6 contado por /56; "Sair" mantém o aparelho e "Sair e esquecer este aparelho" fica à parte; sessões abertas ganham o cookie ao carregar o painel. Testes em `tests/test_login_limit.py`, `tests/test_cloud_exit.cjs` e `tests/browser/login-saida.cjs` |
| 24/12/2026 | Acesso do dono (PR #62), bateria independente | `/sair` sem sessão lia e interpretava até 14 MB de qualquer visitante | Teto de 8 KB para todo envio sem sessão; teste com 9000 bytes |
| 24/12/2026 | Acesso do dono (PR #62), bateria independente | `X-Forwarded-For` com mais de 2048 caracteres mandava o visitante para a contagem única: dez tentativas por endereço real em vez de cinco | Só o fim da lista é examinado (até 32 saltos, cada um com tamanho limitado); teste com `'9.9.9.9,'*300` antes do endereço |
| 24/12/2026 | Acesso do dono (PR #62), bateria independente | A tabela `attempts` nunca era limpa: cada endereço que errou deixava uma linha para sempre | Contagens vencidas apagadas na transação de cada tentativa conferida; teste de crescimento em três janelas |
| 24/12/2026 | Acesso do dono (PR #62), bateria independente | Roteiro, CHANGELOG e `arquivos.py` da 3.6.0 diziam que o banco não muda, mas `access.sqlite3` ganha a tabela `devices` | Textos corrigidos: `metas.sqlite3` não muda; `access.sqlite3` ganha `devices` (só sha256), ignorada pela 3.5.0 |
| 25/12/2026 | Acesso do dono (PR #62), segunda rodada | O limite global era atingido com só duas redes alternando, com as falhas defasadas (cerca de 76 minutos), porque cada falha renovava o prazo da soma; o texto dizia "dez redes" | Soma global numa janela fixa de 15 minutos aberta na primeira falha, sem renovar até a 50ª, que inicia o bloqueio. Testes com duas redes defasadas e da janela fixa |
| 25/12/2026 | Acesso do dono (PR #62), segunda rodada | "Sair e esquecer" podia terminar com o aparelho conhecido de novo: outra aba carregando o estado gravava um aparelho sem conferir se a sessão ainda existia | Gravação condicionada à sessão na mesma instrução (`INSERT ... WHERE EXISTS`), sem cookie quando nada é gravado. Testes com gancho entre `valid()` e a gravação e com a outra aba em laço |
| 25/12/2026 | Acesso do dono (PR #62), segunda rodada | No celular, "Computador emprestado?" aparecia no meio de Ajustes, porque `display-mode.css` dá `order` 1 e 2 às outras seções | `order:3` no celular, em `cloud.css`; `tests/browser/login-saida.cjs` confere que o bloco é o último de Ajustes em 360, 390 e 1440 px |
| 25/12/2026 | Acesso do dono (PR #62), terceira rodada | "Sair e esquecer" ainda podia terminar com o aparelho conhecido quando a sessão não tinha aparelho (aberta na 3.5.0, ou carregamento que caiu em erro do banco): outra aba gravava o aparelho da sessão e o "esquecer" apagava só o do próprio cookie (51 de 200 rodadas) | Aparelho ligado à sessão que o gravou (`devices.session`, sha256 da sessão); "Sair e esquecer" apaga também os aparelhos daquela sessão, na mesma transação. Base de teste com `devices` sem a coluna ganha a coluna ao abrir. Testes: E3 direto e com gancho, laço de 200 rodadas e base antiga |
| 25/12/2026 | Acesso do dono (PR #62), quarta rodada | Base `access.sqlite3` de commit intermediário (nunca publicada), com `devices` sem a coluna `session`, aberta por vários processos ao mesmo tempo: a conferência e o `ALTER TABLE` rodavam fora de transação e o segundo processo falhava com "duplicate column name" | Conferência e acréscimo da coluna dentro de `BEGIN IMMEDIATE`. Teste com 6 processos abrindo a base antiga juntos, 8 rodadas; script do revisor: 0 erros em 30 rodadas (antes, 143 de 180 aberturas) |
| 24/12/2026 | Início no computador (#30) | Em tela de notebook, "Próximos agendados" não cabia e o botão "Versão celular" cobria valores; a próxima ação sumia sem pagamento vencido | Regras para janela baixa e classe `has-due`; testes em 1366×657, 1536×730, 1280×720 e 1024×660 |
| 24/12/2026 | Pagamento por cliente (3.5.0, #34) | Nove achados da revisão, entre eles: "Em qual trabalho?" capturava a mensagem seguinte e transformava um recebimento em início de turno; trocar o cliente num cartão por horas gravava valor diferente do mostrado; RT166 lançada por horas sem comissão | Corrigidos antes da publicação, com um teste de regressão para cada |
| 24/12/2026 | Meus trabalhos e ganhos (#29) | Desfazer um lançamento com acordo salvo falhava na 3.5.0 ("FOREIGN KEY constraint failed"); desfazer a conclusão deixava o serviço e a duração; a planilha mostrava 01/MM para valor sem dia; a exportação era recusada a cada virada de dia; filtro não achava cliente com espaço sobrando no nome | Corrigidos no PR #53, com testes |
| 23 e 24/12/2026 | Revisão final da 3.4.0 (#39 e skills) | Dupla contagem do pagamento antecipado ao encerrar o turno; lacuna entre metas gerais; concorrência entre meta mensal e meta geral; chave de ação reutilizada; tipo de renda gravado ao editar um cartão; data de trabalho inventada para salário e projeto; chat segurando o processo; injeção de cabeçalho no redirecionamento; painel levando 23 s; landing prometendo exemplos que o chat não entendia | Corrigidos antes da 3.4.0, com testes |
