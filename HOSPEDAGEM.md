# Hospedagem, backup e mudança de provedor

## Ambiente atual

PythonAnywhere, Python 3.13. Código em `/home/Behoms/metas`; o adaptador `/var/www/behoms_pythonanywhere_com_wsgi.py` importa `application` de `wsgi`. Depois de instalar uma versão, recarregar a aplicação na aba Web e validar a página pública e as APIs sem sessão.

## Contrato de execução independente do provedor

O servidor precisa oferecer WSGI com HTTPS, sistema de arquivos persistente gravável e suporte a SQLite. A aplicação não depende de uma API do PythonAnywhere. `wsgi.py` lê `data/deployment.json` (campo `origin` com a URL HTTPS pública), `data/config.json`, `data/metas.sqlite3` e a configuração privada de autenticação. A integração de IA é opcional e usa configuração privada separada. Não publicar o servidor de desenvolvimento diretamente na internet.

`setup_cloud.py` foi criado para a instalação inicial no PythonAnywhere e monta o domínio desse provedor. Para outro provedor, adaptar essa configuração em uma cópia revisada; não executá-lo sobre uma instalação existente. Não gerar outra senha nem invalidar sessões sem decisão do proprietário.

## Instalação inicial (ambiente novo)

Desde a 3.10.0 a entrada pede e-mail e senha. O `setup_cloud.py` grava só a senha (`data/owner-auth.json`); quem entra é o usuário 1 de `data/access.sqlite3`, e sem ele ninguém entra no painel. Numa instalação nova, numa reinstalação ou numa migração sem o `data/access.sqlite3`, depois do `setup_cloud.py`:

1. **Reload** na aba Web. A primeira abertura cria `data/access.sqlite3`, ainda sem usuário.
2. Gerar, enviar e extrair o pacote da versão instalada como no roteiro dela (`deploy/versao-3.10.0/ROTEIRO.md`, seções 2 e 3). O script do dono vem em `scripts/` do pacote, que confere o próprio sha256 e o do código do login contra o `manifest.json`. O script da pasta `deploy/` do repositório é recusado na pasta da hospedagem.
3. No console **Bash**, na pasta do pacote extraído: `python3.13 scripts/criar_usuario_dono.py` (fora de `/home/Behoms/metas`, acrescente `--raiz <pasta da aplicação>`). Ele pede a senha gravada no `setup_cloud.py`, o e-mail duas vezes sem eco e o "como quer ser chamado", faz o backup do acesso e cria o usuário 1 com a mesma senha. Siga até "Conferência de ponta a ponta: ok".
4. Entrar em `/entrar` com o e-mail e a senha.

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
3. Em canal privado, transferir backup transacional e anexos/configurações necessários, inclusive `data/access.sqlite3` (pelo backup do SQLite), que guarda o usuário do dono. Nunca enviá-los ao GitHub. Sem o `data/access.sqlite3`, criar o usuário 1 com `scripts/criar_usuario_dono.py` do pacote, como na "Instalação inicial", antes de mudar o endereço público.
4. Configurar o novo `origin`, HTTPS e segredos pelo mecanismo seguro disponível. Revisar cookies e redirecionamentos.
5. Comparar contagens e conteúdo das tabelas, totais por mês e estados de recebimento; testar acesso anônimo bloqueado e login do proprietário.
6. Suspender escritas na origem durante a cópia final, repetir a comparação e só então mudar o endereço público. Manter a origem preservada até a aceitação.

A portabilidade está documentada; uma migração real para outro provedor ainda não foi executada nem validada.

## Limite de tentativas de senha

Cinco senhas erradas vindas do mesmo endereço bloqueiam novas tentativas desse endereço por 15 minutos, contados da quinta falha. Tentativas feitas durante o bloqueio são recusadas sem conferir a senha e não mudam o prazo; passado o prazo, a senha correta volta a funcionar e a contagem recomeça. Sessões já abertas não são afetadas. O cálculo da senha acontece fora de qualquer transação de gravação do `access.sqlite3`; a gravação do resultado é curta e confere o limite de novo, para que tentativas simultâneas não passem de cinco.

Sair com a sessão já vencida também funciona: o servidor limpa o cookie e o painel vai para a tela de senha (`/entrar`), em vez de mostrar "Não foi possível sair". Envios sem sessão (a senha e o sair) aceitam no máximo 8 KB. As contagens de tentativas vencidas são apagadas a cada tentativa conferida, para a tabela `attempts` não crescer sem fim.

### De onde vem o endereço (issue #11)

O endereço vem de uma única função, `client_address` em `cloud_app.py`. No PythonAnywhere, `REMOTE_ADDR` é o endereço interno do balanceador, igual para todos os visitantes: usado sozinho, cinco erros de qualquer pessoa bloqueavam o dono. A documentação da hospedagem ("How do I get the IP address of a visitor?", help.pythonanywhere.com, página WebAppClientIPAddresses) diz que o balanceador põe o endereço de onde recebeu a requisição em `X-Real-IP` e que, de `X-Forwarded-For`, só o último item é garantido; o resto da lista pode ter sido escrito por qualquer um.

Regra aplicada:

1. Os cabeçalhos só são lidos quando a conexão vem de uma rede interna (10/8, 172.16/12, 192.168/16, 127/8, 169.254/16, ::1, fc00::/7, fe80::/10; a rede de operadora 100.64/10 fica de fora de propósito), ou seja, do balanceador. Quem chega por um endereço público continua contado pelo `REMOTE_ADDR`, escreva o que escrever nos cabeçalhos.
2. Vale `X-Real-IP`, se for um único endereço bem formado. Se `X-Forwarded-For` também veio, o último salto dele que não é da hospedagem precisa ser o mesmo endereço. Sem `X-Real-IP`, vale esse salto. Só o fim de `X-Forwarded-For` é examinado (até 32 saltos): o começo, escrito pelo visitante, pode ter qualquer tamanho sem mudar o resultado.
3. Cabeçalho ausente, com lista, espaço, porta ou zona IPv6, ou os dois discordando: a tentativa vai para uma contagem única de "encaminhado sem endereço confiável". Quem forja cai sempre nela: não abre contagens novas e não atinge o dono.
4. IPv6 conta pela rede /56: uma conexão doméstica comum recebe uma /56 inteira (256 redes /64), e contar por /64 deixaria a mesma pessoa gastar sozinha o limite global.
5. No servidor local (`allow_insecure_local`) os cabeçalhos nunca são lidos. Para desligá-los na hospedagem sem mudar código, acrescente `"trust_proxy_headers": false` em `data/deployment.json` e faça Reload: tudo volta a ser contado pelo `REMOTE_ADDR`. Qualquer valor que não seja `true` ou `false` sem aspas também desliga os cabeçalhos (o site continua no ar) e deixa um aviso no "Error log".

Proteção para o caso de o cabeçalho poder ser forjado (ou de alguém usar muitos endereços de verdade):

- **Limite global:** 50 senhas erradas somadas de todos os endereços, numa janela fixa de 15 minutos aberta na primeira falha, bloqueiam por 15 minutos (contados da 50ª) as entradas sem aparelho conhecido. A janela não é renovada a cada falha: passados os 15 minutos sem chegar a 50, a soma recomeça do zero. No máximo 10 conferências de senha ao mesmo tempo entre todos os endereços. Com o cálculo PBKDF2 de 600 mil rodadas e senha de 12 caracteres ou mais, isso mantém a adivinhação inviável mesmo trocando de endereço a cada tentativa.
- **Aparelho conhecido:** cada entrada correta grava no navegador o cookie `__Host-metas-device` (número aleatório, `HttpOnly`, `Secure`, `SameSite=Strict`, 400 dias; no banco fica só o sha256). Ele não dá acesso a nada: só faz a contagem daquele navegador ser própria (cinco erros dele bloqueiam só ele) e o deixa fora do limite global. Assim, nem o limite global nem um endereço bloqueado por outra pessoa impedem o dono de entrar no aparelho de sempre. "Sair" encerra só a sessão e mantém o aparelho conhecido. Para computador emprestado, o fim de "Empresas e ajustes" (no celular e no computador) tem "Sair e esquecer este aparelho" (com confirmação), que também apaga o cookie e o registro. O aparelho só é gravado enquanto a sessão existe e fica ligado a ela (no banco, o sha256 da sessão que o gravou): "Sair e esquecer" apaga o aparelho do cookie e qualquer outro gravado para a mesma sessão, então uma outra aba carregando o painel no mesmo instante não o traz de volta.
- **Sessões abertas antes desta versão:** quem já está no painel ganha o cookie de aparelho no primeiro carregamento do painel ou do estado (`/` e `/api/state`), sem precisar entrar de novo.
- **Sessão válida:** nunca passa pela senha, então nenhum bloqueio afeta quem já está no painel.
- O que sobra: num aparelho que nunca entrou (ou com os cookies apagados, ou depois de "Sair e esquecer"), o limite global vale como para qualquer visitante. Como cada endereço só erra cinco vezes antes de ficar bloqueado por 15 minutos, chegar a 50 dentro de uma janela de 15 minutos exige errar de pelo menos dez endereços diferentes ao mesmo tempo (dez IPv4 ou dez redes IPv6 /56). Duas redes alternando (Wi-Fi e 4G) não chegam: a soma recomeça a cada janela. Quem tem dez ou mais (uma conexão IPv4 e IPv6 já conta como duas; provedores que entregam uma rede /48 dão 256 redes /56 a uma pessoa; Tor e servidores alugados dão muitos IPv4) pode manter o limite atingido enquanto continuar tentando. Nesse caso, entre pelo celular ou computador de sempre, que não é afetado. Numa operadora móvel que dá uma /64 por assinante, pessoas diferentes podem cair na mesma /56 e dividir a contagem por endereço; isso também só afeta aparelho que nunca entrou. Antes desta correção, cinco erros de qualquer pessoa bloqueavam o dono em todos os aparelhos.
- Desde a 3.10.0 a entrada pede e-mail e senha, e os limites continuam os descritos acima: não há limite por e-mail (decisão do dono de 28/12/2026). Com ele, quem soubesse o e-mail do dono, de um único endereço, o manteria fora de qualquer aparelho novo enquanto insistisse. O limite por e-mail volta na #79, com o cadastro aberto.

### Como conferir na hospedagem qual endereço chega

Não anote endereços IP reais em arquivos do repositório, issues ou PRs: registre só "confere" ou "não confere".

1. Depois do Reload, entre no painel pelo computador e abra `https://<seu domínio>/api/acesso/endereco` (só o dono vê; sem sessão, responde 401).
2. O esperado: `"conexao": "interna (balanceador)"`, `"confia_no_proxy": true`, `"x_real_ip": "valido"`, `"x_forwarded_for": "valido"` e, em `"endereco_da_contagem"`, o endereço público da sua conexão (compare com o que o roteador ou um site de "qual é meu IP" mostra, sem copiar o número para lugar nenhum).
3. Repita pelo celular fora do Wi-Fi (4G/5G): `"endereco_da_contagem"` muda para o endereço da rede móvel. Se aparecer `encaminhado-sem-endereco-confiavel`, os cabeçalhos não chegaram como a documentação descreve: as entradas continuam seguras (contagem única + limite global + aparelho conhecido), mas avise quem cuida do código.
4. Teste de cabeçalho forjado, no console do navegador (F12) com o painel aberto:

   ```js
   fetch('/api/acesso/endereco',{headers:{'X-Real-IP':'192.0.2.1','X-Forwarded-For':'192.0.2.1'}}).then(r=>r.json()).then(console.log)
   ```

   O esperado é `"endereco_da_contagem"` igual ao do passo 2 (o balanceador substituiu `X-Real-IP` e acrescentou o endereço real ao fim de `X-Forwarded-For`; `"saltos_x_forwarded_for"` vira 2). Se mostrar `192.0.2.1`, o cabeçalho pode ser forjado: ponha `"trust_proxy_headers": false` em `data/deployment.json`, faça Reload e avise quem cuida do código. Se mostrar `encaminhado-sem-endereco-confiavel`, a forja foi detectada e isolada; registre como "isolado".

## Ciclo mensal pelo painel

Os botões de meta ficam no painel autenticado. No último dia do mês (America/Sao_Paulo), o proprietário pode encerrar esse mês e cadastrar o seguinte. Após a virada, o mês anterior ainda pode ser encerrado; o novo mês passa a vigente. Nenhum mês é encerrado automaticamente.

Encerrar grava somente metadados em `meta`: alvo, recebido que conta na meta do mês (até dez/2026 só freelances; a partir de jan/2027 projetos e freelances), programado separado, resultado e horário da confirmação. É um retrato do momento, identificado como “No encerramento”; alterações financeiras posteriores continuam consultáveis em Registros. A criação de uma meta não cria renda nem duplica a contribuição ao objetivo geral. Meses fora do período da meta geral são recusados, sem mudar seu prazo de 31/12.

Antes de confirmar criação, ajuste ou encerramento, o aplicativo faz backup consistente do SQLite em `data/backups/antes-meta-<id>.sqlite3`, com acesso restrito. A gravação é bloqueada se o backup falhar. Esses arquivos são privados e não devem ir para o GitHub. Para restaurar, guardar o estado atual, revisar as alterações posteriores e obter confirmação; preferir recuperar apenas os metadados da meta, sem substituir lançamentos mais recentes. O procedimento geral de restauração acima continua obrigatório.

### Limpeza dos backups automáticos

Para não esgotar o disco, o aplicativo mantém os 20 backups automáticos de metas criados por último e o último de cada mês, e remove os demais. O nome do arquivo não decide nada: cada backup que o aplicativo cria (`antes-meta-<código>.sqlite3` ou `antes-meta-geral-<código>.sqlite3`) é anotado no próprio banco, na tabela `meta`, sob a chave `auto_backup:<nome do arquivo>`, com a data e a hora da criação no horário de São Paulo, a ordem de criação (um contador), o tamanho e o sha256 do arquivo. A anotação é gravada junto com a alteração da meta, na mesma transação.

- A limpeza só remove um arquivo que está anotado, existe em `data/backups` e ainda é o arquivo que o aplicativo gravou (mesmo tamanho e sha256). Ao remover um arquivo, remove também a anotação e registra o nome em `data/backups/backups-removidos.txt`. Anotação de arquivo que não está mais na pasta é descartada.
- Nunca são removidos: cópias manuais (mesmo com o nome de um backup automático), backups automáticos criados antes de essa anotação existir ou anotados no formato anterior (só a data), o backup de uma operação que falhou e foi desfeita, um arquivo cujo conteúdo foi trocado mantendo o nome anotado, um arquivo recolocado com o nome de um backup que a limpeza já removeu, e qualquer outro arquivo da pasta. Nos dois últimos casos só a anotação é descartada. Esses arquivos ocupam disco até o proprietário decidir apagá-los manualmente.
- "Criados por último" segue a ordem de criação anotada, não o relógio: se o relógio do servidor atrasar ou for corrigido, os backups realmente mais novos continuam entre os 20. O mês de cada backup vem da data anotada, contada no horário de São Paulo; a data de modificação do arquivo não é usada.
- O backup da operação em curso nunca é removido, e uma falha na limpeza não impede a alteração da meta.

`backups-removidos.txt` é uma lista de nomes, um por linha, sem dados financeiros. Ele fica fora do banco de propósito e não deve ser apagado nem restaurado junto com um banco antigo: é o que impede a limpeza de apagar de novo um arquivo que o proprietário recolocou.

Para guardar um backup automático por tempo indeterminado, copie-o para fora de `data/backups` ou dê outro nome à cópia. Restaurar um banco antigo também restaura as anotações daquele momento: os backups criados depois dele deixam de estar anotados e passam a ser preservados, e os que estavam anotados naquele momento e continuam na pasta voltam a ser geridos pela limpeza. Uma cópia recolocada com o nome original de um backup que a limpeza já tinha removido é preservada. Limite conhecido: uma cópia idêntica recolocada com o nome de um backup ainda anotado que foi apagado à mão (e não pela limpeza) é tratada como o backup original; para guardá-la, use outro nome.
