# Roteiro de publicação da versão 3.5.0

Este roteiro é para o dono da conta e para quem estiver operando junto com ele. Ele publica no PythonAnywhere a versão 3.5.0: forma de pagamento por cliente (issue #34, PR #41) e as correções da revisão das skills (veja `CHANGELOG.md`). Até agora, nada desta versão foi publicado.

A 3.5.0 **parte da 3.4.0 publicada**. Ela não pode ser instalada antes da 3.4.0 estar no ar e conferida, e o PR #41 só entra na `main` depois disso.

Resumo: gerar o pacote no computador, enviar ao PythonAnywhere, rodar o instalador no console, fazer Reload e conferir. O instalador faz backup do banco e do código, ensaia a migração numa cópia do banco e só então troca os arquivos. Se algo der errado, ele para sem deixar nada pela metade. Para voltar atrás, são dois passos: o `reverter.py` restaura o código e o `reverter_clientes.py` desfaz o esquema novo do banco, mantendo todos os lançamentos (seção 7).

## O que muda no banco

Na primeira abertura com o código novo (que o instalador já faz, seção 4), a aplicação:

1. faz uma cópia completa do banco em `data/backups/antes-clientes-<id>.sqlite3` (permissão 600), conferida por `integrity_check` e pela contagem de linhas de cada tabela. Se a cópia falhar, nada muda e o painel não sobe;
2. acrescenta a coluna `category` em `workplaces`. Todo cliente que já existe fica como `freelance`, que é o que ele já é hoje;
3. cria a tabela `entry_terms`, vazia. Ela guarda as condições (cliente, forma de pagamento, valor da hora e horas) só dos lançamentos feitos depois da publicação;
4. grava a marca `schema_clientes = 1` em `meta`.

Nenhum lançamento, turno, comanda ou agenda existente é alterado.

## Quem faz o quê

| Etapa | Quem |
|---|---|
| Aprovar a publicação da 3.5.0 | Dono |
| Conferir que a 3.4.0 está no ar e anotar o commit dela | Quem opera, com o dono |
| Gerar o pacote e conferir o sha256 | Quem opera (pode ser o dono) |
| Entrar no PythonAnywhere, enviar o pacote, rodar o console, fazer Reload | Dono, ou quem opera na sessão do dono, com ele acompanhando |
| Entrar no painel com a senha pessoal e conferir os números | Só o dono |

A senha do painel e a da conta PythonAnywhere não passam para ninguém, nem por mensagem nem por tela compartilhada gravada.

## 1. Pré-requisitos (antes do dia)

1. **3.4.0 no ar e conferida.** As conferências da seção 6 de `deploy/versao-3.4.0/ROTEIRO.md` foram feitas e aceitas pelo dono.
2. **Commit da 3.4.0 anotado.** É o trecho do nome do pacote publicado, `minhas-metas-3.4.0-XXXXXXX.zip`, e o `commit` de `deploy/versao-3.4.0/publicacao.json`, registrado depois da publicação. O instalador da 3.5.0 compara o código no ar com o pacote 3.4.0 gerado desse commit.
3. **PR #41 mesclado na `main`** depois da publicação da 3.4.0, e **CI verde na `main`** no commit que vai ser publicado (aba Actions do GitHub, workflow "Testes").
4. **Aprovação do dono** para publicar a 3.5.0.
5. **Conta PythonAnywhere ativa.** A conta gratuita precisa ser renovada todo mês. Confira em Account que ela não expira nos próximos dias.
6. **Espaço em disco.** Esta versão grava **duas** cópias do banco: o backup do instalador (`~/backups/antes-3.5.0-...`) e o backup da migração (`~/metas/data/backups/antes-clientes-...`). Reserve pelo menos 2 vezes o tamanho do banco, mais cerca de 1 MB de código. No console: `du -sh ~/metas/data/metas.sqlite3 ~`. O limite e o uso da conta aparecem na aba Files ou em Account.
7. **Nenhum contador aberto.** Se houver turno em andamento no painel, encerre antes.
8. **Um horário sem uso do painel**, de 15 a 20 minutos. As gravações ficam suspensas só durante a cópia do banco. Se o painel estiver gravando na hora da cópia, o instalador para com "O banco está ocupado" sem mudar nada.
9. **Anotar os números de antes.** Com o painel aberto, tire uma captura de tela ou anote: Recebido, Programado, Recebido + programado, quanto falta, a meta do mês, a quantidade de itens em "Esperando você" e a lista de locais em Empresas e ajustes. Depois do Reload, eles têm de ser os mesmos.

## 2. Gerar o pacote (no computador, na pasta do repositório)

Troque `XXXXXXX` pelo commit da 3.4.0 anotado no pré-requisito 2.

```sh
git switch main
git pull
python3 deploy/versao-3.5.0/gerar_pacote.py --commit main --commit-340 XXXXXXX --saida dist
```

`--commit-340` é obrigatório. O gerador recusa:

- um commit que já tenha `clients.py` (não é o da 3.4.0);
- um commit da 3.4.0 que não esteja na história da `main` usada;
- um commit diferente do registrado em `deploy/versao-3.4.0/publicacao.json`, quando o registro existe.

A saída mostra o nome do pacote (`minhas-metas-3.5.0-<commit>.zip`), o `sha256`, `"arquivos": 43` e `"versao_anterior"` com a versão 3.4.0, o commit dela e 42 arquivos. O arquivo `dist/<pacote>.zip.sha256` guarda o mesmo valor. Rodar de novo com os mesmos commits gera exatamente o mesmo sha256. A pasta `dist/` fica fora do Git.

O pacote leva só os 43 arquivos de código da lista no fim deste roteiro, quatro scripts (`arquivos.py`, `instalar.py`, `reverter.py` e `reverter_clientes.py`) e um `manifest.json` com o sha256 de cada arquivo e de cada arquivo da 3.4.0. Não leva banco, `config.json`, senha, chave, fotos, testes nem `.github/`.

## 3. No navegador do PythonAnywhere

1. Entre em pythonanywhere.com com a conta do dono.
2. Aba **Files**: crie a pasta `/home/Behoms/deploy-3.5.0`. Entre nela e use **Upload a file** para enviar o `.zip` gerado no passo 2. Não envie a pasta `dist` inteira nem outros arquivos.
3. Aba **Consoles**: abra um **Bash** novo. Se um console antigo responder com erro (já aconteceu HTTP 412), feche-o e abra outro.

## 4. Comandos no console

Troque `YYYYYYY` pelo trecho do commit que aparece no nome do pacote 3.5.0. Use `python3.13`, a mesma versão da aplicação web (aba Web, "Python version").

```sh
cd ~/deploy-3.5.0
sha256sum minhas-metas-3.5.0-YYYYYYY.zip
```

O valor tem de ser igual ao `sha256` do passo 2. Se for diferente, pare e envie o arquivo de novo.

```sh
python3.13 -m zipfile -e minhas-metas-3.5.0-YYYYYYY.zip .
python3.13 scripts/instalar.py minhas-metas-3.5.0-YYYYYYY.zip
```

O instalador segue esta ordem e para na primeira falha:

1. Confere o pacote: só a lista esperada, o sha256 de cada arquivo, os próprios scripts e se os `.py` compilam no Python deste console.
2. Confere a pasta `/home/Behoms/metas`: `wsgi.py`, `config.json`, `data/metas.sqlite3`, `data/config.json`, `data/deployment.json` e `data/owner-auth.json`.
3. Confere se o código no ar é o da 3.4.0: os 42 arquivos do pacote 3.4.0 e seus sha256, e nenhum `clients.py` na pasta. Se a 3.5.0 já estiver instalada, para sem mudar nada.
4. Faz o backup do banco pela API de backup do SQLite, com as gravações suspensas só durante a cópia, conferido com `PRAGMA integrity_check` e com o resumo financeiro lido na mesma trava.
5. Faz o backup do código atual.
6. **Ensaio numa cópia do banco:** a aplicação nova sobe (pelo `wsgi.py`, como no Reload) sobre a cópia, a migração roda nela e `/health` precisa responder. Depois, confere:
   - as tabelas financeiras iguais às de antes (contagens, somas e hash), com `workplaces` comparada pelas colunas que já existiam na 3.4.0 (`id`, `name`, `mode`, `amount_cents`, `commission_divisor`);
   - a coluna nova `workplaces.category` criada, com todos os clientes existentes como `freelance`;
   - a tabela nova `entry_terms` criada e vazia;
   - a marca `schema_clientes` em `meta`;
   - o backup `antes-clientes-*` feito pela migração, íntegro e igual à base de antes.
   A cópia é apagada no fim; só o backup do instalador fica.
7. Troca só os 43 arquivos do pacote (inclusive o novo `clients.py`) e confere cada sha256.
8. A aplicação nova sobe uma vez sobre o banco real (a migração) e as mesmas conferências do passo 6 são refeitas.

Tabelas financeiras conferidas: `ledger` (também por situação: recebido, a receber, agendado, cancelado), `entry_versions`, `job_dates`, `payment_checks`, `shifts`, `tickets`, `shift_settlements`, `ticket_cancellations`, `workplaces` (colunas da 3.4.0) e `entry_terms` (nova, vazia).

**Resultado esperado:** uma linha JSON com `"status": "instalado_aguardando_reload"`, `"financeiro_igual": true`, `"integridade": "ok"`, `"arquivos_atualizados": 43`, `"arquivos_novos": ["clients.py"]` e, em `"migracao"`, `"coluna_workplaces_category": {"freelance": N}` (N = número de locais cadastrados), `"entry_terms_linhas": 0` e `"schema_clientes": "1"`. Em seguida vem o bloco **Conferências**, com o commit da 3.4.0 conferido, o ensaio, a coluna e a tabela novas, o caminho do backup `antes-clientes-...` e o financeiro igual. Depois vêm os próximos passos e o caminho do backup do instalador, por exemplo `/home/Behoms/backups/antes-3.5.0-20270105T120000Z`. **Anote esse caminho.** Ele também fica em `recibo.json`, dentro da pasta do backup.

Se o instalador parar:

| Mensagem | O que fazer |
|---|---|
| `O código no ar não é o do pacote 3.4.0` | A 3.4.0 não está no ar, alguém mudou arquivos direto na hospedagem ou sobrou um `clients.py`. Não siga. Mande a lista de arquivos para quem cuida do código. Só rode de novo com `--aceitar-divergencia` depois de confirmar que essas mudanças podem ser substituídas. |
| `A versão 3.5.0 deste pacote já está instalada` | Nada a fazer: vá para a seção 5 ou 6. |
| `Conteúdo inválido no pacote` ou `O script ... não é o do pacote` | O envio corrompeu o arquivo ou a pasta já tinha outros arquivos. Apague `~/deploy-3.5.0`, envie de novo e extraia numa pasta vazia. |
| `Este instalador é da versão 3.5.0 e o pacote não corresponde` | Pacote de outra versão. Confira o nome do zip. |
| `não parece a pasta da aplicação` | Caminho errado. Confira na aba Web o "Source code" (esperado: `/home/Behoms/metas`). Use `--raiz <pasta>` se for outro. |
| `O banco está ocupado` | O painel estava gravando. Feche o painel nos aparelhos e rode de novo. Nada mudou. |
| `A aplicação nova não subiu sobre a cópia da base` ou `No ensaio, a migração não passou nas conferências` | Nada mudou na aplicação nem no banco real. Guarde a pasta do backup e avise quem cuida do código. Não faça Reload. |
| `A aplicação nova não subiu sobre a base real` ou `Na base real, a migração não passou nas conferências` | O código anterior já foi restaurado. A linha acima do erro diz o que aconteceu com o banco: `O esquema de clientes foi desfeito na base real` (o site segue na 3.4.0 e pode ter Reload) ou `NÃO faça Reload` (rode o comando indicado e avise quem cuida do código). |
| `Instalação interrompida por erro do sistema` | Disco cheio ou permissão, por exemplo. Se algum arquivo já tinha sido trocado, o código anterior foi restaurado; leia as linhas acima sobre o esquema. Resolva a causa e rode de novo. |
| Status `instalado_conferir_divergencia` (saída 2) | O código foi instalado e a migração passou, mas as tabelas financeiras mudaram entre o backup e a conferência final. Como o ensaio não mudou nada, o mais provável é um lançamento feito durante a instalação. Compare `recibo.json` com o painel depois do Reload. Na dúvida, reverta (seção 7). |

Entre o fim do instalador e o Reload, o site ainda roda a 3.4.0 na memória sobre o banco já migrado. Lançamentos funcionam, mas cadastrar um local novo daria erro. Faça o Reload logo em seguida.

## 5. Reload

Aba **Web** → botão verde **Reload behoms.pythonanywhere.com**.

## 6. Conferências depois do Reload

No console:

```sh
curl -s -o /dev/null -w '%{http_code}\n' https://behoms.pythonanywhere.com/           # 200: landing
curl -s -o /dev/null -w '%{http_code}\n' https://behoms.pythonanywhere.com/entrar     # 200: página de senha
curl -s -o /dev/null -w '%{http_code}\n' https://behoms.pythonanywhere.com/api/state  # 401: dados só com sessão
curl -s https://behoms.pythonanywhere.com/health                                     # {"status": "ok", ..., "owner_authenticated": false}
ls -l ~/metas/data/backups/antes-clientes-*                                           # um arquivo, permissão -rw-------
```

No navegador (só o dono). **Não confirme cartões nem cadastros de teste com dados reais.** Onde o roteiro pede para abrir um formulário, confira e feche sem salvar, a menos que haja um cliente ou lançamento real para registrar naquele momento.

1. **Login e números:** em `/entrar`, com a senha pessoal. Os números anotados no pré-requisito 9 têm de ser os mesmos. Confira também Registros e Análises.
2. **Cadastro de cliente:** Empresas e ajustes. Os locais de antes aparecem como **Freelance**, cada um com a mesma forma de pagamento de antes (RT166 por hora com comissão, A+ Gastronomia valor fixo). Toque em **Novo cliente**: o formulário pergunta o tipo (Freelance ou Projeto), o nome e "Como paga?" (Por hora ou Valor fixo, nenhum marcado). O campo de valor só aparece depois da escolha. Feche sem salvar se não houver cliente real a cadastrar.
3. **Contador de projeto:** Agenda → Iniciar turno. A lista "Qual trabalho?" mostra os grupos **Freelance** e **Projeto por hora** (este só com clientes de projeto por hora). Ao escolher um cliente, aparece a forma de pagamento logo abaixo. Na RT166, aparece a regra da comissão. Feche sem iniciar, a menos que um turno real esteja começando.
4. **Lançamento por horas:** botão de lançar → Projeto (ou Freelance) → escolha um cliente por hora. Aparece o campo **Horas** com a prévia "3h30 × R$ … = R$ …" ao digitar `3:30`. Na RT166, **não** aparece o campo de horas: o texto pede o valor em reais, com a comissão. Feche sem salvar.
5. **Chat guiado de projeto:** no chat, toque em "Fazer um registro" → Projeto → um cliente de projeto por hora → "Trabalho feito, vão me pagar". A pergunta é "Quantas horas, a R$ … por hora?". Escreva "cancelar". Nada é gravado. Depois, escreva "entrei 18h10": o chat pergunta "Em qual trabalho?" com os clientes do contador. Escreva "deixa pra lá" ou descarte o cartão.
6. **Chat com frase solta:** pergunte "quanto falta?". A resposta cita os mesmos números do painel.
7. **Computador e celular:** repita 1 a 5 no telefone. Confira as abas, que nada cobre o total e o anel e que os formulários de cliente e de lançamento cabem na tela sem rolar para o lado.
8. **Log de erros:** aba Web → "Error log". Não deve haver erro novo depois do horário do Reload.

Se o painel não abrir, mostrar números diferentes ou o log tiver erros, reverta (seção 7).

## 7. Como reverter

Voltar só o código **não basta** nesta versão. O código da 3.4.0 grava `workplaces` sem nomear as colunas e não sobe com a coluna nova (`table workplaces has 6 columns but 5 values were supplied`). Por isso, a reversão tem dois passos, com a aplicação desligada:

1. Aba **Web** → **Disable**. Assim, nada grava no banco e a 3.5.0 não migra a base de novo.
2. Código de volta para a 3.4.0:

   ```sh
   cd ~/deploy-3.5.0
   python3.13 scripts/reverter.py /home/Behoms/backups/antes-3.5.0-AAAAMMDDTHHMMSSZ
   ```

   Os 42 arquivos que a instalação trocou voltam ao conteúdo de antes, conferido pelo sha256 gravado no backup, e `clients.py` é removido. O script não altera o banco. Ele só lê o esquema e diz, na linha `"esquema_clientes_a_desfazer": true`, que falta o passo 3. Se algum arquivo mudou depois da instalação, ele para e lista os arquivos; `--forcar` segue mesmo assim.
3. Esquema de clientes de volta ao da 3.4.0, mantendo os lançamentos:

   ```sh
   python3.13 scripts/reverter_clientes.py /home/Behoms/metas/data              # mostra o que faria; nada muda
   python3.13 scripts/reverter_clientes.py /home/Behoms/metas/data --confirmar  # backup e reversão do esquema
   ```

   O script faz uma cópia em `data/backups/antes-reverter-clientes-<id>.sqlite3` (conferida) e, numa única transação:
   - **`workplaces.category`:** a tabela volta às 5 colunas da 3.4.0, com as mesmas linhas. Clientes de projeto cadastrados na 3.5.0 continuam na lista e, na 3.4.0, aparecem como locais (lá todo cadastro é freelance). O tipo de renda de cada lançamento não muda;
   - **`entry_terms`:** a tabela é apagada. O valor de cada lançamento continua em `ledger`; só o detalhe das condições (forma de pagamento da época, valor da hora e horas) se perde;
   - a marca `schema_clientes` sai de `meta`;
   - confere que todas as outras tabelas ficaram idênticas, e que a base passa em `integrity_check` e `foreign_key_check`. Se algo falhar, nada muda.

   Ele recusa se houver um contador aberto de cliente de projeto: encerre-o antes (o código anterior o encerraria como freelance).
4. Aba **Web** → **Enable** e **Reload**. Confira como na seção 6 do roteiro da 3.4.0: números iguais aos de antes da 3.5.0, mais o que foi lançado depois dela.

Se o `reverter.py` parar no meio (disco cheio, por exemplo), o código fica misturado: não religue, resolva a causa e rode o mesmo comando de novo. Se a 3.5.0 voltar a subir sobre a base revertida, ela migra de novo, com outro backup.

Restaurar o **banco** por um backup (`antes-clientes-...` ou o do instalador, `.../antes-3.5.0-.../metas.sqlite3`) é outra decisão, só do dono, pelo procedimento de `HOSPEDAGEM.md` ("Backup e restauração"). Ela apaga o que foi lançado depois do backup.

## 8. O que esperar na primeira abertura

- **Migração já feita:** o instalador subiu a aplicação nova uma vez sobre o banco. A primeira abertura depois do Reload tem a velocidade normal e não faz outro backup `antes-clientes`.
- **Locais viram clientes:** a lista de Empresas e ajustes passa a se chamar cadastro de clientes. Todos os locais de antes são Freelance, com a forma de pagamento de antes. Mudar a forma de pagamento vale só para o que for lançado depois.
- **Lançamentos antigos:** não ganham linha em `entry_terms` e não são recalculados. Só os lançamentos novos de freelance e projeto guardam as condições.
- **RT166:** o contador continua igual (hora + comissão das comandas). O lançamento manual e o chat guiado pedem o valor em reais, com a comissão, e não horas.

## 9. Depois de aceito

- Apague a pasta `~/deploy-3.5.0` (pacote e scripts extraídos). **Mantenha** `/home/Behoms/backups/antes-3.5.0-...` e `~/metas/data/backups/antes-clientes-...` até a próxima versão. Eles têm dados privados: não baixe para compartilhar.
- Registre a publicação no repositório, no mesmo padrão das anteriores: `deploy/versao-3.5.0/publicacao.json` com data, nome e sha256 do pacote, commit da 3.5.0, commit da 3.4.0 conferido, caminhos dos backups e resultados das conferências (sem números financeiros), e o "Estado" no README.

## Arquivos do pacote (43)

Código Python (12): `wsgi.py`, `cloud_app.py`, `server.py`, `public_server.py`, `domain.py`, `operations.py`, `calculations.py`, `chat_rules.py`, `general_goals.py`, `monthly_goals.py`, `ai_agent.py`, `clients.py`.

Interface (`static/`, 31): `analysis.js`, `app.js`, `assistant.js`, `central.js`, `cloud.css`, `cloud.js`, `display-mode.css`, `display-mode.js`, `emotion.js`, `entrar.html`, `experience.css`, `experience.js`, `general.js`, `index.html`, `insights.js`, `landing.css`, `landing.html`, `landing.js`, `lion-mark.webp`, `lion-real.png`, `login.js`, `monthly.js`, `presentation.js`, `public.css`, `public.js`, `style.css`, `tokens.css`, `work.js`, `demo/agenda.webp`, `demo/inicio.webp`, `demo/registros.webp`.

Novo em relação à 3.4.0 (1): `clients.py`.

Scripts (pasta `scripts/` do pacote, 4): `arquivos.py`, `instalar.py`, `reverter.py` (de `deploy/versao-3.5.0/`) e `reverter_clientes.py` (de `scripts/`).

Ficam como estão na hospedagem, fora do pacote: `config.json`, `data/` (banco, configuração, `deployment.json`, senha, chave da IA, fotos, recursos, backups, `access.sqlite3`), `resources/`, `setup_cloud.py` e `configure_ai.py`.

A lista é a de `deploy/versao-3.5.0/arquivos.py`. O teste `tests/test_deploy_350.py` confere que ela cobre todos os módulos importados a partir de `wsgi.py` e todos os arquivos que o servidor entrega.

## Ensaio automático (dados fictícios)

`tests/test_deploy_350.py` monta uma hospedagem fictícia com o código da 3.4.0, lido do commit da `main` (`tests/versao_340.py`; o commit pode ser trocado por `METAS_COMMIT_340`), e uma base criada por esse código. Ele confere:

- pacote reprodutível, só com a lista, e `base_publicada` igual ao manifesto do pacote 3.4.0 gerado pelo `gerar_pacote.py` da 3.4.0 no mesmo commit;
- instalação sem `--aceitar-divergencia`: ensaio, coluna `category` com todos os clientes como freelance, `entry_terms` vazia, backup `antes-clientes` igual à base de antes, financeiro igual e a 3.5.0 abrindo a base com os mesmos totais;
- parada sem mudar nada quando o código no ar não é o da 3.4.0, quando sobra `clients.py`, quando a 3.5.0 já está instalada, com pacote de outra versão ou danificado, com banco ocupado e quando a migração mexe em dinheiro, no tipo dos clientes, no valor de um cliente ou grava em `entry_terms`;
- falha depois da migração da base real: código anterior restaurado e esquema desfeito, com a 3.4.0 abrindo a base;
- reversão: `reverter.py` restaura o código e remove `clients.py` sem mudar um byte do banco; o código da 3.4.0 **não** abre a base migrada; depois de `reverter_clientes.py --confirmar`, abre, com os lançamentos de antes e o lançado com a 3.5.0;
- os três scripts rodando pela linha de comando a partir do pacote extraído.

Isso não comprova a publicação. Valem as conferências da seção 6, feitas na hospedagem.
