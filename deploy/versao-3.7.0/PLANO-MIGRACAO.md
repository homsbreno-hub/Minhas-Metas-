# Plano da migração de dados da 3.7.0

**Aprovado pelo dono em 25/12/2026 (issue #29)**, item por item da seção 9 (último comentário da issue).

Plano para sua aprovação. Nada foi feito na hospedagem nem no banco real.
Data: 25/12/2026. Provas: `evidencias.md` do ensaio (fora do repositório; resumo no PR #51). Conferido por dois revisores independentes (dados e restauração); as correções que eles provaram já estão aqui.

> **Nota de implementação (depois da aprovação, PR #51).** O texto aprovado segue abaixo sem mudança de decisão. Mudaram só os caminhos dos 2 scripts, que agora vêm dentro do pacote (item 3 da seção 9: sim): `scripts/backup_antes_370.py` e `scripts/conferir_depois_370.py`, em `~/deploy-3.7.0/` depois de extrair o pacote. Situação das pendências da seção 8:
> 1. **Corrigida.** O `ROTEIRO.md` manda guardar `~/deploy-3.7.0` (ou o `.zip`) e os backups até a próxima versão. Além disso, o instalador guarda uma cópia do `reverter.py` (com `arquivos.py` e `instalar.py`, que ele usa) em `<pasta A>/scripts/`: a volta funciona mesmo sem `~/deploy-3.7.0`.
> 2. **Corrigida.** O ensaio sobe com uma credencial fictícia: o `owner-auth.json` real (hash da senha) não vai mais para a pasta de ensaio, e o banco de sessões real nunca foi copiado. Como no instalador da 3.6.0 (#61), a pasta A só vira backup de retorno quando a troca começa (`troca-iniciada.json`): a de uma tentativa que falhou antes da troca é apagada na hora, e a de uma tentativa morta antes da troca (no backup, no ensaio ou logo depois dele) é apagada pela execução seguinte, antes de qualquer outra coisa; se não sair, a instalação para. A de uma tentativa que chegou ao marcador ou à troca nunca é apagada: a execução seguinte para e diz como retomar ou voltar. Uma instalação ou reversão por vez (trava na pasta da aplicação, usada também pelo `reverter.py`). A instrução da seção 4A (apagar `conferencia` à mão) fica só como reserva.
> 3. **Corrigida.** O backup do instalador é comparado com o banco em **todas** as tabelas (linhas e conteúdo), além do esquema e do resumo financeiro.
> 4. **Corrigida.** Os 2 scripts estão na lista do pacote, no gerador e nos testes; o instalador continua recusando qualquer script fora da lista.
> 5. e 6. **Pendentes**: dependem do #47 entrar na `main`.

## 1) Resumo

- A 3.7.0 ("Meus trabalhos e ganhos") cria **2 tabelas novas, vazias**, e grava **1 linha de marca** no banco. Faz um backup antes.
- **Nenhum lançamento, valor, data, texto, status ou meta existente muda.** Testado em duas bases fictícias com a forma dos seus dados: tudo igual, linha por linha.
- Muda a **tela** em dois pontos: Registros pela data do trabalho (sua regra de 24/12) e, se existir, valor a receber sem data prevista (seção 3).
- Se der problema, a volta é **só do código**: a 3.6.0 abre o banco migrado e mostra os mesmos totais. Restaurar backup só se você decidir.
- Antes do dia, o pacote do PR #51 precisa de correções (seção 8).

## 2) O que muda nos seus dados

O banco é o arquivo `metas.sqlite3`. A migração roda sozinha:
- **com o instalador** (o caminho deste plano): no banco real, durante o passo "Rodar o instalador", **antes** do Reload. O instalador primeiro ensaia numa cópia e depois sobe a 3.7.0 sobre o banco real. Entre o instalador e o Reload, a 3.6.0 continua no ar e abre o banco já migrado (testado);
- sem o instalador: na primeira abertura da 3.7.0.

Ela faz, nesta ordem:

1. **Backup automático** do banco inteiro em `data/backups/antes-trabalhos-<código>.sqlite3`. Só você pode ler o arquivo (permissão 600).
2. **Tabela nova "detalhes do lançamento"** (`entry_details`). Começa **vazia**.
   - Guarda o "Serviço ou projeto" e a "Duração" que você preencher **dali para frente**.
   - Exemplo fictício: lançamento "Turno" do Bar Fictício de 19/12 → serviço "Garçom", duração 5h30.
   - A migração **não cria linha** para lançamentos antigos. Na tela nova eles aparecem como "Sem classificação". O tempo vem das horas que já existem (contador ou horas lançadas); sem isso, "Tempo não informado". Nada é adivinhado.
   - Depois da migração, um agendado antigo que você **concluir na 3.7.0** (pelo contador ou pela conclusão da agenda) ganha uma linha com a duração real. Nenhuma linha existente muda (testado).
3. **Tabela nova "acordo do cliente"** (`client_agreements`). Começa **vazia**.
   - Guarda o prazo habitual de pagamento e as observações que você salvar para um cliente.
   - Exemplo fictício: Bar Fictício → paga em 7 dias, "Pix na semana seguinte".
   - Mudar um acordo não muda nada já lançado. Ele só sugere a previsão ao concluir um trabalho (e mantém a data já combinada, como você decidiu).
4. **Uma linha de marca** na tabela de configurações (`meta`): `schema_trabalhos = 1`. Serve para a migração não rodar de novo.
5. O SQLite cria sozinho **2 índices** das chaves das tabelas novas. Nenhum gatilho.

Quantas linhas são copiadas dos seus dados para as tabelas novas: **zero**.

Espaço: **de 16 a 24 KB a mais** no banco, mais o backup (do tamanho do banco).

## 3) O que NÃO muda (prova)

Duas bases fictícias, criadas pelo código da 3.5.0 que está no ar (commit `4caafd9`), usadas com a candidata da 3.6.0 e abertas com a 3.7.0 (`f8d0362`):
- **Base do plano**: RT166 com comandas, cliente por hora, cliente de valor fixo, projeto por hora e de valor fixo, salário, recebidos importados só com o mês, agenda, programado, a receber vencido, cancelado, observação, meta mensal e meta geral.
- **Base do revisor**: cobre o que a do plano deixou vazio: fotos, versões de proposta, agenda de turno, acertos de turno, comanda cancelada, turno iniciado pela agenda, cartão editado, remarcação, valores importados pelo config. Também uma variante com contador aberto.

Candidata da 3.6.0: PR #47. Testei em `2335728`; o revisor repetiu no head atual, `5b34fbb` (25/12, 12:27), com os mesmos resultados.

Comparação do banco antes e depois, **linha por linha, em todas as colunas**:

- **18 tabelas iguais** (e a interna `sqlite_sequence`): lançamentos (`ledger`, 63), turnos (38), comandas (296), clientes (7), agenda (5), condições (57), versões (23), datas de trabalho (18), observações (2), conferências de pagamento (23), histórico de ações (51), propostas e mensagens do chat (120 cada), e fotos, versões de proposta, agenda de turno, acertos de turno e cancelamentos de comanda (vazias na base do plano, **com linhas** na base do revisor).
- **`meta`**: nenhuma linha mudou ou sumiu. Entrou 1: `schema_trabalhos = 1`.
- **Esquema antigo** (tabelas, colunas, índices, gatilhos): nenhum objeto alterado ou removido.
- Integridade (`integrity_check`) ok e nenhuma chave estrangeira quebrada, antes e depois.

Números que você vê (base do plano, mesmos antes e depois; conferidos também com soma à mão em SQL):

- Recebido R$ 14.345,84 · A receber R$ 8.105,09 · Recebido + programado R$ 22.450,93 · Falta R$ 7.549,07.
- Meta do mês: recebido R$ 2.271,16, a receber R$ 2.205,09, falta R$ 523,75. Meta geral e metas mensais: iguais.
- "Esperando você": 21 vencidos, 0 propostas, 5 itens de agenda. Iguais.
- 63 lançamentos com valor, status, datas, tipo de renda e observação: iguais.
- Registros pela **data de pagamento**: iguais (com a ressalva abaixo).
- Exportação: igual, mais a linha de marca e as 2 tabelas novas vazias.

**Mudanças de tela, não de dado:**

1. **Registros pela data do trabalho.** Um valor sem dia de trabalho agora entra só no mês dele (recebimento, ou previsão se ainda não recebido). Na 3.6.0 ele entrava em qualquer período. É a sua decisão de 24/12 (#29). Por isso, **qualquer período** pela data do trabalho pode mostrar outro total. Na base do plano:
   - dezembro: R$ 15.939,49 → R$ 9.029,49. Saíram 1 salário de novembro, 2 recebidos importados (out e nov) e 2 entregas de projeto previstas para nov e jan (3.000 + 450 + 460 + 1.500 + 1.500 = 6.910,00);
   - outubro: R$ 15.889,57 → R$ 4.929,57 (22 → 16 itens).
2. **Valor a receber sem data prevista.** Pela data de pagamento, nada muda, **desde que nenhum valor a receber esteja sem data prevista**. Se houver (só é possível em lançamento importado pelo config), ele deixa de entrar nos períodos e aparece só em "Todo o histórico". Exemplo do revisor: um a receber de R$ 400,00 sem previsão saía em dezembro na 3.6.0 (total 400,00) e na 3.7.0 não entra (total 0). Segue a sua regra de 24/12 ("sem mês nenhum conhecido, só em Todo o histórico"), mas aplicada também à data de pagamento. Não sei se a sua base tem algum: a conta só leitura da seção 5 responde.
3. Já descritas no PR #53: os totais por empresa saem de Registros e vão para a área nova; a consulta pública deixa de mostrar totais por empresa.

Rodar de novo não muda nada: abri a 3.7.0 três vezes e o banco ficou idêntico, com **um só** backup. Com 4 aberturas ao mesmo tempo (como vários processos depois do Reload), em 3 rodadas: um backup, mesmo resultado, nenhum erro.

Falha no meio não deixa nada pela metade. Simulei 4 falhas:
- erro ao criar a 2ª tabela;
- processo morto antes de confirmar a gravação;
- processo morto logo depois do backup (caso do revisor);
- backup impossível (pasta sem permissão).

Em todas, o banco ficou igual ao de antes e a 3.6.0 mostrou os mesmos totais. Nas três primeiras sobra um arquivo de backup completo (inofensivo); na próxima abertura a migração roda inteira e faz outro. Se o backup falha, a 3.7.0 **não sobe** e avisa: "Nenhum dado foi alterado."

## 4) Backup antes

Três backups, de jeitos diferentes. Todos ficam na hospedagem, nunca no GitHub. A limpeza automática do app **não apaga** nenhum deles (ela só apaga os backups anotados como automáticos, `auto_backup:`).

**A. O do instalador** (já existe no pacote, PR #51). Pasta `/home/Behoms/backups/antes-3.7.0-<data e hora>/`, com:
- `metas.sqlite3`: cópia pela ferramenta de backup do SQLite, com as gravações pausadas durante a cópia;
- `codigo-anterior.zip`: o código no ar (3.6.0);
- `reversao.json` e `recibo.json`: o que o `reverter.py` usa para voltar.
- Conferido pelo instalador: `integrity_check` = ok; esquema igual; e contagem, somas e todas as colunas das **12 tabelas de dinheiro** (lançamentos, versões, datas de trabalho, conferências de pagamento, turnos, comandas, acertos de turno, cancelamentos de comanda, clientes, condições e as 2 novas). Metas, agenda, histórico, chat e observações passam só pelo `integrity_check`. O revisor conferiu que a cópia fica igual ao banco em **todas** as tabelas.
- Se o instalador for **interrompido** (queda, aba fechada), apague a subpasta `<pasta A>/conferencia`: ela guarda uma cópia de trabalho com o hash da sua senha. Ver pendência no item 8.

**B. Um backup manual extra**, proposto por mim, com o script `scripts/backup_antes_370.py`. Pasta `/home/Behoms/backups/manual-antes-3.7.0-<data>/`, com:
- `metas.sqlite3` e `access.sqlite3` (login e sessões), pela ferramenta de backup do SQLite;
- `config.json` da raiz, `data/config.json` e `data/deployment.json`;
- `codigo.zip` com o código no ar;
- `SHA256SUMS.txt` com a impressão digital (sha256) de cada arquivo.
- Conferido na hora: `integrity_check` = ok em cada banco e a mesma quantidade de linhas em cada tabela.
- **Para sem gravar nada** se faltar um dos 2 bancos ou um dos 3 arquivos de configuração (por exemplo, pasta digitada errado). Se algo falhar depois (cópia que não confere, código sem nenhum `.py`), apaga a pasta que ele mesmo criou e para com "ERRO". Só termina com **"OK"** na última linha quando tudo conferiu (testado: caso normal, pasta digitada errado, banco faltando, código sem `.py`, banco ilegível e pasta de destino já existente).
- **Fica de fora**: `owner-auth.json` e `openai-private.json`. São credenciais; ficam no seu cofre e a 3.7.0 não mexe neles. Também as fotos (`data/photos`): não são tocadas.
- Pasta só sua (700) e arquivos só seus (600). O script não mostra conteúdo nenhum.
- Para conferir este backup depois: `cd <pasta B> && sha256sum -c SHA256SUMS.txt` deve dizer OK em todos. (Só o B tem esse arquivo.)

**C. O automático da migração**: `data/backups/antes-trabalhos-<código>.sqlite3` (item 2.1). É feito dentro da mesma trava da migração, por isso é o mais próximo do momento da mudança.

Como conferir qualquer backup de banco: por linhas e `integrity_check`, **nunca** pelo sha256 do arquivo do banco. A cópia tem o mesmo conteúdo, mas o cabeçalho do arquivo difere em poucos bytes (contadores internos do SQLite).

Espaço: medido na base fictícia (banco de 434 KB, sem o B): 1,80 MB ao final e **3,86 MB no pico**, durante o ensaio do instalador. Com uma base de 2 anos (~2,2 MB), deixe **pelo menos 20 MB livres**.

## 5) Passo a passo no dia

Antes do dia (eu, salvo indicação):
1. Esperar a 3.6.0 publicada e conferida, com o registro `publicacao.json` na main.
2. Esperar o #53 juntado com o #47 na main (hoje eles conflitam em 6 arquivos).
3. Corrigir no PR #51 as pendências da seção 8.
4. Rodar de novo todo este ensaio no **commit final** da 3.7.0. Se algo mudar, eu volto a você antes.
5. Gerar o pacote e mandar o sha256 do pacote e dos 2 scripts.
6. **Você**, quando quiser, uma conta só leitura (mostra só um número; não grava nada):
   `python3.13 -c "import sqlite3; d=sqlite3.connect('file:/home/Behoms/metas/data/metas.sqlite3?mode=ro', uri=True); print(d.execute(\"SELECT COUNT(*) FROM ledger WHERE status IN ('pending','scheduled') AND due_on IS NULL\").fetchone()[0])"`
   Se der 0, a mudança 2 da seção 3 não afeta você. Se der mais que 0, me diga o número antes de marcar o dia.

No dia: janela de **30 minutos sem uso do painel e sem contador aberto**, do backup manual até a conferência (inclui o instalador, que é quando a migração roda).

Tudo é feito **por você**. Eu não entro na hospedagem e não vejo sua senha. Os 2 scripts vêm dentro do pacote (item 3 da seção 9): depois de extrair, ficam em `~/deploy-3.7.0/scripts/backup_antes_370.py` e `~/deploy-3.7.0/scripts/conferir_depois_370.py`.

| Passo | Comando ou ação | Tempo |
|---|---|---|
| 1. Anotar os números da tela | Recebido, A receber, Recebido + programado, Falta, meta do mês, "Esperando você" | 3 min |
| 2. Enviar o pacote para `~/deploy-3.7.0` e conferir | `cd ~/deploy-3.7.0 && sha256sum minhas-metas-3.7.0-YYYYYYY.zip` (igual ao que eu mandar) | 3 min |
| 3. Extrair o pacote e conferir os 2 scripts | `python3.13 -m zipfile -e minhas-metas-3.7.0-YYYYYYY.zip . && sha256sum scripts/backup_antes_370.py scripts/conferir_depois_370.py` (iguais aos que eu mandar) | 1 min |
| 4. Backup manual | `python3.13 scripts/backup_antes_370.py --raiz /home/Behoms/metas --destino /home/Behoms/backups/manual-antes-3.7.0-AAAAMMDD` e ver **"OK"** na última linha. Sem "OK", pare. | 1 min |
| 5. Rodar o instalador (a migração acontece aqui) | `python3.13 scripts/instalar.py minhas-metas-3.7.0-YYYYYYY.zip`. Esperado: `"instalado_aguardando_reload"` e `"financeiro_igual": true`. **Anote o caminho do backup da instalação** (`/home/Behoms/backups/antes-3.7.0-...`): ele é usado para voltar (seção 7). | 2 a 5 min |
| 6. Reload na aba Web | Só carrega o código novo | 1 min |
| 7. Conferência só leitura | Seção 6, passos 1 e 2 | 1 min |
| 8. Entrar com sua senha e comparar os números | Seção 6, passos 3 a 5 | 5 min |

A migração em si leva menos de 1 segundo (medido: 0,015 s numa base de 2 anos; na hospedagem, alguns segundos no máximo). O site só fica parado no Reload.

## 6) Como conferir depois (sem modificar nada)

1. Os 4 testes de endereço do roteiro da 3.6.0 (`curl`): página 200, entrar 200, `/api/state` 401, `/health` ok.
2. Conferência do banco, só leitura:
   `python3.13 ~/deploy-3.7.0/scripts/conferir_depois_370.py /home/Behoms/backups/manual-antes-3.7.0-AAAAMMDD/metas.sqlite3 /home/Behoms/metas/data/metas.sqlite3`
   - Abre os dois bancos em modo **somente leitura**. Não grava nada. Mostra só contagens.
   - Esperado: todas as tabelas antigas "igual"; `meta` com 1 nova (`schema_trabalhos`); as 2 tabelas novas com 0 linhas; `"migracao_feita": true`; `"esquema_antigo_alterado": []`; `"objetos_novos_inesperados": []`; integridade ok; 0 chaves quebradas; `"conferencia": "OK"`.
   - Também mostra `"a_receber_sem_previsao_antes"`: o mesmo número da conta do item 6 da seção 5.
   - Rode **antes** de lançar qualquer coisa. Depois de lançar, aparecem linhas novas, o que é normal.
   - Testado: "OK" só no caso normal. "ATENÇÃO" (e saída 1) em 7 casos: base não migrada, marca com outro valor, índices antigos apagados, gatilho e índice novos, linha numa tabela nova e valor de lançamento alterado (em duas bases). O script não muda o arquivo (sha256 igual antes e depois).
3. No painel (só você, sem salvar nada de teste): os números anotados têm de ser os mesmos. Exceções esperadas: Registros pela **data do trabalho** pode mudar em qualquer período; e, se a conta do item 6 da seção 5 deu mais que 0, os totais pela data de pagamento podem ficar menores (seção 3).
4. Abrir "Meus trabalhos e ganhos": lançamentos antigos como "Sem classificação"; planilha baixa.
5. Aba Web → Error log sem erro novo.

## 7) Como voltar atrás

Guarde a pasta `~/deploy-3.7.0` (ou o `.zip` do pacote) junto com os backups **até a próxima versão**. O `reverter.py` só existe nela; sem ela, a volta exige reenviar e extrair o pacote. (O roteiro do #51 hoje manda apagá-la; ver seção 8.) *Depois da aprovação: o roteiro foi corrigido e o instalador também guarda o `reverter.py` em `<pasta A>/scripts/`; ver a nota no início.*

**(a) Só o código. O banco fica como está.** É a volta padrão.

- Comando: `cd ~/deploy-3.7.0 && python3.13 scripts/reverter.py /home/Behoms/backups/antes-3.7.0-AAAAMMDDTHHMMSSZ` (a pasta A anotada no passo 5) e Reload.
- Esperado: `"esquema_anterior_igual": true` e as 2 tabelas listadas como as que ficam.
- O que acontece: volta a 3.6.0. As 2 tabelas novas e a marca **ficam** no banco, e a 3.6.0 as ignora. O `reverter.py` e o Reload não mudam nenhum byte do banco (testado).
- Testado:
  - logo depois de migrar, a 3.6.0 abre o banco sem mudar nada e mostra **os mesmos totais** de antes (com `2335728`: todos os blocos, Início, metas, "Esperando você", Registros; com `5b34fbb`: totais, lançamentos e clientes);
  - depois de usar a 3.7.0 (serviço, duração, 2 acordos, cliente novo), a 3.6.0 também abre igual, lança, recebe, desfaz e recebe de novo, com os valores certos na conta à mão;
  - a 3.6.0 desfaz até o lançamento que criou um cliente com acordo salvo;
  - ensaio completo, com a 3.6.0 do #47 instalada pelo instalador do próprio #47: 3.5.0 → 3.6.0 → 3.7.0 → volta → 3.7.0 de novo. Tudo passou.
- O que isso implica:
  - Some a área nova. Serviço, duração e acordos continuam guardados, mas não aparecem.
  - Registros volta à regra antiga do dia do trabalho.
  - Tudo o que você lançar na 3.6.0 fica. Se a 3.7.0 voltar, ela não migra de novo nem faz outro backup `antes-trabalhos`; o instalador faz o backup dele (uma nova pasta `antes-3.7.0-*`). O que estava nas tabelas novas reaparece.
  - Efeitos pequenos, só na área nova:
    - um cliente apagado pela 3.6.0 deixa o acordo dele guardado, sem aparecer em lugar nenhum (testado; integridade ok);
    - se um contador da 3.6.0 fechar um trabalho que tinha duração estimada na 3.7.0, a área nova mostra a estimada, não a real (conclusão só pela leitura do código).
  - Dinheiro, datas e status não são afetados.

**(b) Restaurar o backup do banco.** Só com uma decisão sua, caso a caso.

- Quando faria sentido: só se o banco estragar, o que não aconteceu em nenhum teste.
- O que se perde: **tudo** o que foi feito depois do backup: lançamentos, recebimentos, edições, cancelamentos, agenda, metas, conversa do chat, e também serviço, duração e acordos.
- Qual backup usar: o **C** (`antes-trabalhos-*`, o mais recente), que é o mais próximo da migração; se não houver, o **A** (`<pasta A>/metas.sqlite3`); por último, o **B**. Os três foram restaurados no teste e voltaram iguais ao original, linha por linha.
- Ordem (importa: com a 3.7.0 no ar, o banco restaurado seria migrado de novo, o que foi reproduzido):
  1. desligar o site (aba Web, **Disable**);
  2. definir os caminhos:
     `BANCO=/home/Behoms/metas/data/metas.sqlite3`
     `B=<arquivo do backup escolhido>`
     `ATUAL=/home/Behoms/backups/atual-antes-restaurar-AAAAMMDD`
  3. guardar uma cópia do banco atual, só sua:
     `mkdir -m 700 "$ATUAL"`
     `python3.13 -c "import sqlite3,sys; s=sqlite3.connect('file:'+sys.argv[1]+'?mode=ro', uri=True); d=sqlite3.connect(sys.argv[2]); s.backup(d); d.close(); s.close()" "$BANCO" "$ATUAL/metas.sqlite3" && chmod 600 "$ATUAL/metas.sqlite3"`
  4. ver o que foi lançado depois do backup, para você decidir (só leitura; mostra, tabela por tabela, quantas linhas são novas ou mudaram):
     `python3.13 ~/deploy-3.7.0/scripts/conferir_depois_370.py "$B" "$ATUAL/metas.sqlite3"`
  5. pôr o código da 3.6.0, se ainda não estiver: `cd ~/deploy-3.7.0 && python3.13 scripts/reverter.py <pasta A>`;
  6. copiar o backup de volta, pela ferramenta de backup do SQLite:
     `python3.13 -c "import sqlite3,sys; s=sqlite3.connect('file:'+sys.argv[1]+'?mode=ro', uri=True); d=sqlite3.connect(sys.argv[2]); s.backup(d); d.close(); s.close()" "$B" "$BANCO"`
  7. conferir integridade e chaves estrangeiras (deve mostrar `ok 0`):
     `python3.13 -c "import sqlite3,sys; d=sqlite3.connect('file:'+sys.argv[1]+'?mode=ro', uri=True); print(d.execute('PRAGMA integrity_check').fetchone()[0], len(d.execute('PRAGMA foreign_key_check').fetchall()))" "$BANCO"`
  8. religar (**Enable** e Reload), os 4 `curl` e conferir os números.
- Os comandos dos passos 3, 4, 6 e 7 foram testados em cópias fictícias (Python 3.9). A cópia do passo 3 fica com permissão 600, como pede o `HOSPEDAGEM.md`.
- `access.sqlite3` não precisa voltar: a 3.7.0 não mexe nele.

## 8) Riscos, limites e pendências

**Pendências do PR #51 (pacote e instalador), a corrigir antes do dia.** Não mexi no instalador; o plano já descreve o que ele faz hoje.
1. **O roteiro manda apagar `~/deploy-3.7.0` depois de aceito** (ROTEIRO, seção 6), mas o `reverter.py` só existe ali. A pasta A do instalador não tem o script. Corrigir o roteiro para guardar a pasta (ou o `.zip`) até a próxima versão.
2. **Instalador interrompido deixa o hash da senha na pasta A.** Se o processo morre durante o ensaio, sobra `<pasta A>/conferencia/codigo/data/` com `owner-auth.json`, `access.sqlite3` e cópias do banco; a execução seguinte cria outra pasta e não limpa a antiga (`instalar.py:279-296`: a limpeza do `finally` não roda quando o processo morre). Corrigir: limpar `conferencia` antiga no início, ou não copiar `owner-auth.json` para o ensaio. Até lá, vale a instrução da seção 4A.
3. **A conferência do backup do instalador é mais estreita do que "totais e esquema iguais"**: compara só as 12 tabelas de dinheiro (`arquivos.py:60-61`) e o esquema. Metas, agenda, histórico, chat e observações passam só pelo `integrity_check`. A cópia em si é completa (conferido), mas convém comparar todas as tabelas.
4. **Os 2 scripts deste plano dentro do pacote** (se o item 3 da seção 9 for "sim"): o instalador recusa qualquer script fora da lista (`arquivos.py:42-47`, `SCRIPT_SOURCES`; `instalar.py:99-103`). É preciso acrescentá-los à lista, ao gerador e aos testes; os caminhos passam a ser `scripts/...`.
5. **O ensaio automático (`tests/test_deploy_370.py`) não roda com o #47 como 3.6.0**: com `METAS_COMMIT_360=5b34fbb`, para no início ("O script reverter.py não é o do pacote"), porque o #47 mudou o script de reversão da 3.6.0. Passa com a 3.6.0 de antes do #47. O ensaio manual do revisor com o #47 passou (seção 7a), mas o automático precisa ser atualizado quando o #47 entrar na main.
6. O head do #51 (`76973ab`) ainda não contém o #53. Os testes usaram a junção local dos dois (`a54ac92`).

**Riscos e limites:**
- **O código final da 3.7.0 ainda não existe.** O #53 conflita com o #47 (head `5b34fbb`) em 6 arquivos, na parte de lançar e confirmar (não na migração). Testei o #53 como está (`f8d0362`). Antes do dia, repito tudo no commit final.
- **A 3.6.0 testada é só o #47.** O #61 e o #62 ficaram de fora. A 3.7.0 não mexe em `access.sqlite3`, onde o #62 cria a tabela de aparelhos (pela leitura do código), mas não testei os dois juntos.
- **Bases fictícias, não a sua.** A forma é a mesma; o tamanho real e o config real eu não conheço (por isso a conta só leitura da seção 5, item 6). Estimei com 2 anos e volume alto (518 lançamentos, 2.672 comandas): 0,015 s e de 16 a 24 KB a mais.
- Testado em Python 3.9 local; a hospedagem usa 3.13. O CI do projeto roda em 3.13.
- Se o disco encher no backup, a 3.7.0 não sobe. O instalador ensaia numa cópia antes e devolve a 3.6.0 se a base real falhar.
- Os backups ocupam disco até você apagar.

## 9) O que preciso que você confirme

Responda sim ou não em cada item:

1. Autoriza criar no banco real as 2 tabelas novas, vazias, e a linha `schema_trabalhos = 1`, com o backup automático antes (durante o passo do instalador)?
2. Autoriza o backup manual extra (`metas.sqlite3`, `access.sqlite3`, 3 arquivos de configuração e código), em `/home/Behoms/backups/manual-antes-3.7.0-<data>`, **sem** as credenciais?
3. Posso acrescentar os 2 scripts (backup manual e conferência só leitura) ao pacote da 3.7.0, no PR #51 (pendência 4 da seção 8)? Se não, você os envia soltos.
4. Posso corrigir no PR #51 as pendências 1, 2, 3 e 5 da seção 8 antes de marcar o dia?
5. A volta padrão, se algo der errado, é **só do código**, com as tabelas novas ficando no banco?
6. Restaurar backup do banco só com nova decisão sua, depois de ver o que se perderia, usando o C (ou o A, ou o B) na ordem da seção 7(b)?
7. Está ciente de que Registros pela **data do trabalho** pode mostrar outros números em qualquer período (regra de 24/12), sem mudar nenhum dado?
8. Se existir valor a receber **sem data prevista**, aceita que ele saia dos períodos pela data de pagamento e apareça só em "Todo o histórico"? (Rode a conta da seção 5, item 6, e me diga o número.)
9. Ordem: 3.6.0 publicada e conferida primeiro, e eu repito este ensaio no commit final da 3.7.0 antes de marcar o dia?
10. Guardar os backups (instalador, manual e `antes-trabalhos`) e a pasta `~/deploy-3.7.0` até a próxima versão?
11. Qual dia e horário para a janela de 30 minutos sem uso do painel?
