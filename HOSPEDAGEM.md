# Hospedagem, backup e mudança de provedor

## Ambiente atual

PythonAnywhere, Python 3.13. Código em `/home/Behoms/metas`; o adaptador `/var/www/behoms_pythonanywhere_com_wsgi.py` importa `application` de `wsgi`. Depois de instalar uma versão, recarregar a aplicação na aba Web e validar a página pública e as APIs sem sessão.

## Contrato de execução independente do provedor

O servidor precisa oferecer WSGI com HTTPS, sistema de arquivos persistente gravável e suporte a SQLite. A aplicação não depende de uma API do PythonAnywhere. `wsgi.py` lê `data/deployment.json` (campo `origin` com a URL HTTPS pública), `data/config.json`, `data/metas.sqlite3` e a configuração privada de autenticação. A integração de IA é opcional e usa configuração privada separada. Não publicar o servidor de desenvolvimento diretamente na internet.

`setup_cloud.py` foi criado para a instalação inicial no PythonAnywhere e monta o domínio desse provedor. Para outro provedor, adaptar essa configuração em uma cópia revisada; não executá-lo sobre uma instalação existente. Não gerar outra senha nem invalidar sessões sem decisão do proprietário.

## Backup e restauração

Manter backup privado e separado do Git: SQLite pelo mecanismo de backup do próprio SQLite, configuração efetiva, anexos, recursos privados e arquivos de código. Guardar credenciais no mecanismo seguro do proprietário, separado do pacote de código. Não copiar apenas o arquivo SQLite durante escritas ativas, pois pode haver dados no WAL.

Para restaurar: suspender escritas, guardar uma cópia do estado atual, restaurar a versão correspondente do código e o banco transacional junto dos anexos/configurações, preservar permissões restritas, conferir `PRAGMA integrity_check` e chaves estrangeiras, recarregar e validar autenticação, totais e registros. Uma restauração do banco pode remover alterações posteriores ao backup; exige revisão e confirmação do proprietário.

## Migração para outra hospedagem

1. Escolher um provedor compatível com WSGI, HTTPS e disco persistente; SQLite exige uma topologia que respeite seu bloqueio de arquivos.
2. Implantar um commit específico do repositório em ambiente isolado.
3. Em canal privado, transferir backup transacional e anexos/configurações necessários. Nunca enviá-los ao GitHub.
4. Configurar o novo `origin`, HTTPS e segredos pelo mecanismo seguro disponível. Revisar cookies e redirecionamentos.
5. Comparar contagens e conteúdo das tabelas, totais por mês e estados de recebimento; testar acesso anônimo bloqueado e login do proprietário.
6. Suspender escritas na origem durante a cópia final, repetir a comparação e só então mudar o endereço público. Manter a origem preservada até a aceitação.

A portabilidade está documentada; uma migração real para outro provedor ainda não foi executada nem validada.

## Ciclo mensal pelo painel

Os botões de meta ficam no painel autenticado. No último dia do mês (America/Sao_Paulo), o proprietário pode encerrar esse mês e cadastrar o seguinte. Após a virada, o mês anterior ainda pode ser encerrado; o novo mês passa a vigente. Nenhum mês é encerrado automaticamente.

Encerrar grava somente metadados em `meta`: alvo, recebido em freelances, programado separado, resultado e horário da confirmação. É um retrato do momento, identificado como “No encerramento”; alterações financeiras posteriores continuam consultáveis em Registros. A criação de uma meta não cria renda nem duplica a contribuição ao objetivo geral. Meses fora do período da meta geral são recusados, sem mudar seu prazo de 31/12.

Antes de confirmar criação, ajuste ou encerramento, o aplicativo faz backup consistente do SQLite em `data/backups/antes-meta-<id>.sqlite3`, com acesso restrito. A gravação é bloqueada se o backup falhar. Esses arquivos são privados e não devem ir para o GitHub. Para restaurar, guardar o estado atual, revisar as alterações posteriores e obter confirmação; preferir recuperar apenas os metadados da meta, sem substituir lançamentos mais recentes. O procedimento geral de restauração acima continua obrigatório.

### Limpeza dos backups automáticos

Para não esgotar o disco, o aplicativo mantém os 20 backups automáticos de metas mais recentes e o último de cada mês, e remove os demais. O nome do arquivo não decide nada: cada backup que o aplicativo cria (`antes-meta-<código>.sqlite3` ou `antes-meta-geral-<código>.sqlite3`) é anotado no próprio banco, na tabela `meta`, sob a chave `auto_backup:<nome do arquivo>`, com a data e a hora da criação no horário de São Paulo. A anotação é gravada junto com a alteração da meta, na mesma transação.

- A limpeza só remove arquivos que estão anotados e existem em `data/backups`. Ao remover um arquivo, remove também a anotação. Anotação de arquivo que não está mais na pasta é descartada.
- Nunca são removidos: cópias manuais (mesmo com o nome de um backup automático), backups automáticos criados antes de essa anotação existir, o backup de uma operação que falhou e foi desfeita, e qualquer outro arquivo da pasta. Esses arquivos ocupam disco até o proprietário decidir apagá-los manualmente.
- A ordem e o mês vêm da data anotada, contada no horário de São Paulo; a data de modificação do arquivo não é usada.
- O backup da operação em curso nunca é removido, e uma falha na limpeza não impede a alteração da meta.

Para guardar um backup automático por tempo indeterminado, copie-o para fora de `data/backups` ou dê outro nome à cópia. A anotação identifica o arquivo pelo nome, não pelo conteúdo: não troque o conteúdo de um arquivo que ainda está anotado mantendo o mesmo nome. Restaurar um banco antigo também restaura as anotações daquele momento: os backups criados depois dele deixam de estar anotados e passam a ser preservados.
