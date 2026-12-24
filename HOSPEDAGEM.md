# Hospedagem, backup e mudança de provedor

## Ambiente atual

PythonAnywhere, Python 3.13. Código em `/home/Behoms/metas`; o adaptador `/var/www/behoms_pythonanywhere_com_wsgi.py` importa `application` de `wsgi`. Depois de instalar uma versão, recarregar a aplicação na aba Web e validar a página pública e as APIs sem sessão.

## Contrato de execução independente do provedor

O servidor precisa oferecer WSGI com HTTPS, sistema de arquivos persistente gravável e suporte a SQLite. A aplicação não depende de uma API do PythonAnywhere. `wsgi.py` lê `data/deployment.json` (campo `origin` com a URL HTTPS pública), `data/config.json`, `data/metas.sqlite3` e a configuração privada de autenticação. A integração de IA é opcional e usa configuração privada separada. Não publicar o servidor de desenvolvimento diretamente na internet.

`setup_cloud.py` foi criado para a instalação inicial no PythonAnywhere e monta o domínio desse provedor. Para outro provedor, adaptar essa configuração em uma cópia revisada; não executá-lo sobre uma instalação existente. Não gerar outra senha nem invalidar sessões sem decisão do proprietário.

## Backup e restauração

Manter backup privado e separado do Git: SQLite pelo mecanismo de backup do próprio SQLite, configuração efetiva, anexos, recursos privados e arquivos de código. Guardar credenciais no mecanismo seguro do proprietário, separado do pacote de código. Não copiar apenas o arquivo SQLite durante escritas ativas, pois pode haver dados no WAL.

Para restaurar: suspender escritas, guardar uma cópia do estado atual, restaurar a versão correspondente do código e o banco transacional junto dos anexos/configurações, preservar permissões restritas, conferir `PRAGMA integrity_check` e chaves estrangeiras, recarregar e validar autenticação, totais e registros. Uma restauração do banco pode remover alterações posteriores ao backup; exige revisão e confirmação do proprietário.

## Reverter a versão do cadastro de clientes (issue #34)

A primeira abertura da versão com cadastro de clientes muda o esquema (coluna `category` em `workplaces` e tabela `entry_terms`), com backup `data/backups/antes-clientes-<id>.sqlite3` antes. Depois disso, o código anterior não sobe sobre a base: ele grava `workplaces` com INSERT de 5 valores. Reverter só o código não basta, e restaurar o backup `antes-clientes` apaga o que foi lançado depois da publicação. Para voltar mantendo os lançamentos:

1. Desligar o painel (PythonAnywhere: aba Web, "Disable"), para nenhum processo gravar no meio.
2. Encerrar no painel um contador de projeto que esteja aberto, antes de desligar; o script recusa se houver um.
3. Conferir o que vai mudar: `python3 scripts/reverter_clientes.py /home/Behoms/metas/data`. Nada é alterado sem `--confirmar`.
4. Reverter: `python3 scripts/reverter_clientes.py /home/Behoms/metas/data --confirmar`. O script faz backup em `data/backups/antes-reverter-clientes-<id>.sqlite3` (conferido por `integrity_check` e contagem de linhas), devolve `workplaces` às 5 colunas com as mesmas linhas, apaga `entry_terms` e a marca `schema_clientes`, e confere dentro da transação que as demais tabelas ficaram idênticas. Se algo falhar, nada muda. O script usa só a biblioteca padrão e pode rodar com o código novo ou com o anterior.
5. Instalar o código anterior e religar (Enable e Reload). Se o código novo subir de novo sobre a base, ele migra outra vez, com outro backup.

O que se perde: o detalhe de horas e valor da hora de cada lançamento novo (`entry_terms`). O valor de cada lançamento continua em `ledger` e o tipo de renda em `meta`. Clientes de projeto continuam cadastrados e, no código anterior, aparecem como locais de freelance; o script lista quais são.

## Versão com Meus trabalhos e ganhos (issue #29)

A primeira abertura cria as tabelas `entry_details` e `client_agreements`, com backup `data/backups/antes-trabalhos-<id>.sqlite3` antes; nenhuma tabela existente muda. Para voltar à versão anterior basta reinstalar o código anterior e fazer Reload: ele não lê essas tabelas, e não há script de reversão de esquema. Isso é testado com o código publicado da 3.5.0 (`tests/test_trabalhos_350.py`): ele abre a base migrada, mostra os mesmos totais, lança e desfaz. Por isso `client_agreements` não tem chave estrangeira para `workplaces`: com ela, a 3.5.0 não conseguiria desfazer o lançamento que criou um cliente que ganhou acordo. Serviço, duração e acordos gravados continuam nelas e reaparecem se esta versão voltar. O script da issue #34 (`scripts/reverter_clientes.py`) continua funcionando com essas tabelas presentes.

## Migração para outra hospedagem

1. Escolher um provedor compatível com WSGI, HTTPS e disco persistente; SQLite exige uma topologia que respeite seu bloqueio de arquivos.
2. Implantar um commit específico do repositório em ambiente isolado.
3. Em canal privado, transferir backup transacional e anexos/configurações necessários. Nunca enviá-los ao GitHub.
4. Configurar o novo `origin`, HTTPS e segredos pelo mecanismo seguro disponível. Revisar cookies e redirecionamentos.
5. Comparar contagens e conteúdo das tabelas, totais por mês e estados de recebimento; testar acesso anônimo bloqueado e login do proprietário.
6. Suspender escritas na origem durante a cópia final, repetir a comparação e só então mudar o endereço público. Manter a origem preservada até a aceitação.

A portabilidade está documentada; uma migração real para outro provedor ainda não foi executada nem validada.

## Limite de tentativas de senha

Cinco senhas erradas vindas do mesmo endereço bloqueiam novas tentativas desse endereço por 15 minutos, contados da quinta falha. Tentativas feitas durante o bloqueio são recusadas sem conferir a senha e não mudam o prazo; passado o prazo, a senha correta volta a funcionar e a contagem recomeça. Sessões já abertas não são afetadas. O cálculo da senha acontece fora de qualquer transação de gravação do `access.sqlite3`; a gravação do resultado é curta e confere o limite de novo, para que tentativas simultâneas não passem de cinco.

O endereço vem de uma única função, `client_address` em `cloud_app.py`, que hoje devolve `REMOTE_ADDR`. Pendência a conferir na hospedagem em uso, ainda não verificada:

1. O que chega em `REMOTE_ADDR` nas requisições reais: o endereço do visitante ou o do proxy/balanceador da hospedagem. Se for o do proxy, todos os visitantes dividem a mesma contagem e cinco erros de qualquer pessoa bloqueiam a entrada do proprietário por 15 minutos, podendo ser repetidos a cada novo prazo.
2. Nesse caso, qual cabeçalho o proxy preenche com o endereço real, se ele substitui ou apenas acrescenta ao valor enviado pelo visitante (e qual posição da lista é a confiável) e se a aplicação pode ser alcançada sem passar pelo proxy.

Só depois dessa conferência trocar a origem do endereço, e somente em `client_address`. Não usar `X-Forwarded-For`, `X-Real-IP` ou `Forwarded` sem essa confirmação: um cabeçalho controlado pelo visitante permite escapar do limite a cada tentativa ou bloquear o endereço de outra pessoa.

## Ciclo mensal pelo painel

Os botões de meta ficam no painel autenticado. No último dia do mês (America/Sao_Paulo), o proprietário pode encerrar esse mês e cadastrar o seguinte. Após a virada, o mês anterior ainda pode ser encerrado; o novo mês passa a vigente. Nenhum mês é encerrado automaticamente.

Encerrar grava somente metadados em `meta`: alvo, recebido em freelances, programado separado, resultado e horário da confirmação. É um retrato do momento, identificado como “No encerramento”; alterações financeiras posteriores continuam consultáveis em Registros. A criação de uma meta não cria renda nem duplica a contribuição ao objetivo geral. Meses fora do período da meta geral são recusados, sem mudar seu prazo de 31/12.

Antes de confirmar criação, ajuste ou encerramento, o aplicativo faz backup consistente do SQLite em `data/backups/antes-meta-<id>.sqlite3`, com acesso restrito. A gravação é bloqueada se o backup falhar. Esses arquivos são privados e não devem ir para o GitHub. Para restaurar, guardar o estado atual, revisar as alterações posteriores e obter confirmação; preferir recuperar apenas os metadados da meta, sem substituir lançamentos mais recentes. O procedimento geral de restauração acima continua obrigatório.

### Limpeza dos backups automáticos

Para não esgotar o disco, o aplicativo mantém os 20 backups automáticos de metas criados por último e o último de cada mês, e remove os demais. O nome do arquivo não decide nada: cada backup que o aplicativo cria (`antes-meta-<código>.sqlite3` ou `antes-meta-geral-<código>.sqlite3`) é anotado no próprio banco, na tabela `meta`, sob a chave `auto_backup:<nome do arquivo>`, com a data e a hora da criação no horário de São Paulo, a ordem de criação (um contador), o tamanho e o sha256 do arquivo. A anotação é gravada junto com a alteração da meta, na mesma transação.

- A limpeza só remove um arquivo que está anotado, existe em `data/backups` e ainda é o arquivo que o aplicativo gravou (mesmo tamanho e sha256). Ao remover um arquivo, remove também a anotação e registra o nome em `data/backups/backups-removidos.txt`. Anotação de arquivo que não está mais na pasta é descartada.
- Nunca são removidos: cópias manuais (mesmo com o nome de um backup automático), backups automáticos criados antes de essa anotação existir ou anotados no formato anterior (só a data), o backup de uma operação que falhou e foi desfeita, um arquivo cujo conteúdo foi trocado mantendo o nome anotado, um arquivo recolocado com o nome de um backup que a limpeza já removeu, e qualquer outro arquivo da pasta. Nos dois últimos casos só a anotação é descartada. Esses arquivos ocupam disco até o proprietário decidir apagá-los manualmente.
- "Criados por último" segue a ordem de criação anotada, não o relógio: se o relógio do servidor atrasar ou for corrigido, os backups realmente mais novos continuam entre os 20. O mês de cada backup vem da data anotada, contada no horário de São Paulo; a data de modificação do arquivo não é usada.
- O backup da operação em curso nunca é removido, e uma falha na limpeza não impede a alteração da meta.

`backups-removidos.txt` é uma lista de nomes, um por linha, sem dados financeiros. Ele fica fora do banco de propósito e não deve ser apagado nem restaurado junto com um banco antigo: é o que impede a limpeza de apagar de novo um arquivo que o proprietário recolocou.

Para guardar um backup automático por tempo indeterminado, copie-o para fora de `data/backups` ou dê outro nome à cópia. Restaurar um banco antigo também restaura as anotações daquele momento: os backups criados depois dele deixam de estar anotados e passam a ser preservados, e os que estavam anotados naquele momento e continuam na pasta voltam a ser geridos pela limpeza. Uma cópia recolocada com o nome original de um backup que a limpeza já tinha removido é preservada. Limite conhecido: uma cópia idêntica recolocada com o nome de um backup ainda anotado que foi apagado à mão (e não pela limpeza) é tratada como o backup original; para guardá-la, use outro nome.
