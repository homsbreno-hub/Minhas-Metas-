# Roteiro de publicação da versão 3.9.0

Publica no PythonAnywhere a versão 3.9.0: limpeza da issue #16 (Análises por tipo de renda, "Salário a receber", "Ver histórico", textos sem nome fixo de cliente, cantos de 8 px, sem a barra `#sticky-command`, sem a consulta pública avulsa, código sem uso e `/lion.svg` fora da lista servida). Até agora, nada desta versão foi publicado.

A 3.9.0 **parte da 3.8.0 publicada** (commit `bfad269`, registrado em `deploy/versao-3.8.0/publicacao.json`) e **não muda o banco**: nenhuma migração, nenhuma tabela, coluna, índice, gatilho ou marca nova, nenhum backup automático ao abrir. Muda o código de 19 arquivos que já existem e nenhum arquivo é novo. Três arquivos da 3.8.0 saem do pacote: `public_server.py`, `static/public.js` e `static/public.css`. Eles **ficam na hospedagem, sem uso** (decisão 1 abaixo). A reversão é só do código, e o banco também não muda nela.

O passo a passo segue o da 3.8.0 (`deploy/versao-3.8.0/ROTEIRO.md`). O instalador continua fazendo o backup do banco e do código antes de qualquer troca.

## Decisões técnicas desta versão

### 1. Os três arquivos que saíram ficam na hospedagem, e a reversão devolve o código exato da 3.8.0

**Decisão:** o instalador não apaga nada na hospedagem. `public_server.py`, `static/public.js` e `static/public.css` ficam em `/home/Behoms/metas` com o conteúdo da 3.8.0, sem uso pela 3.9.0. Eles estão em `LEFT_BEHIND` (`deploy/versao-3.9.0/arquivos.py:48`).

Por que é seguro deixar os três lá:

- **Nada da 3.9.0 os importa.** A hospedagem carrega a aplicação por `wsgi.py`, que importa só `cloud_app` (`wsgi.py:5`). `cloud_app.py` deixou de importar `public_server`: a linha `from public_server import PublicHandler, ReadOnlyStore` saiu, e o único import de código do servidor é `from server import Handler, ROOT` (`cloud_app.py:26`). Nenhum módulo da lista importa algo por nome montado na hora (`importlib`, `__import__` ou `exec`). `tests/test_deploy_390.py` (`test_left_behind_are_neither_imported_nor_served_nor_referenced`) confere tudo isso nos 44 arquivos, e também que nenhum deles cita `public_server`, `PublicHandler`, `ReadOnlyStore`, `public.js` ou `public.css`. Ele confere ainda que o conjunto de módulos que `wsgi.py` carrega é exatamente a lista do pacote, sem `public_server`.
- **Nada da 3.9.0 os serve.** Só três listas fechadas entregam arquivos de `static/`, todas por nome:
  - para o visitante, `PUBLIC_ASSETS` (`cloud_app.py:36`), e qualquer outro caminho vai para `/entrar` (`cloud_app.py:40` e `cloud_app.py:413`);
  - para o dono, `CLOUD_ASSETS` (`cloud_app.py:32`) e `allowed_files` de `server.py` (`server.py:313`), e o resto responde 404 (`server.py:317`).

  `VisitorRequest` (`cloud_app.py:342`) continua como segunda barreira e não abre o banco. Nenhuma das três listas tem `public.js` ou `public.css`. A sonda do teste sobe a 3.9.0 instalada **com os três arquivos na pasta**, como no Reload, e pede `/public.js`, `/public.css`, `/static/public.js`, `/static/public.css`, `/public_server.py`, `/public` e `/consulta`. O visitante recebe 303 para `/entrar` e o dono recebe 404. Nenhuma resposta traz o conteúdo dos arquivos, e nenhum módulo com "public" no nome fica carregado.
- **Apagar seria um risco sem ganho.** Apagar exigiria um passo a mais na instalação e na reversão. Pior: a volta dependeria de recriar arquivos.

Como a reversão devolve exatamente o código da 3.8.0:

- O backup do código (`codigo-anterior.zip`) guarda todos os `.py` da raiz e todo `static/` (`deploy/versao-3.9.0/instalar.py:301`), inclusive os três. O instalador confere que o zip tem cada arquivo da lista e os três com o mesmo conteúdo do ar e para se não tiver (`instalar.py:554`). O `reversao.json` registra os três em `deixados_na_hospedagem`, com o sha256 de antes (`instalar.py:564`).
- O instalador só instala se os três estão com o sha256 da 3.8.0 publicada. Eles fazem parte de `base_publicada` no manifesto (`instalar.py:227`), e o pacote leva o sha256 de cada um em `deixados_na_hospedagem` (`gerar_pacote.py:161`, conferido em `instalar.py:126`).
- A reversão restaura os 44 arquivos trocados e confere os três (`reverter.py:57`, `reverter.py:68` e `reverter.py:99`):
  - continuam iguais: nada a fazer;
  - sumiram depois da instalação (alguém limpou a pasta): voltam do backup, em `"deixados_devolvidos"`;
  - mudaram de conteúdo: a reversão para e lista o arquivo, como qualquer arquivo mudado depois da instalação, e `--forcar` devolve o de antes.

  No fim, a árvore de código é a da 3.8.0 byte a byte. O teste confere isso na volta normal, com um deles apagado e com um deles mudado.

### 2. Arquivos novos

Não há. `NEW_FILES = ()` (`deploy/versao-3.9.0/arquivos.py:45`). O gerador exige que a lista da 3.9.0 seja exatamente a da 3.8.0 menos `LEFT_BEHIND`, mais `NEW_FILES`, que está vazia (`gerar_pacote.py:121`). Exige também que o commit da 3.9.0 não tenha mais os três (`gerar_pacote.py:139`). Assim, a reversão não remove nada (`"removidos": []`). Se uma versão futura trouxer um arquivo novo, o mecanismo herdado continua: ele entra em `NEW_FILES`, o `reversao.json` grava `existia: false` e a reversão apaga o arquivo.

### 3. Lista completa

São 44 arquivos: 13 `.py` e 31 de `static/`. `tests/test_deploy_390.py` (`test_list_covers_every_module_and_file_the_app_loads`) exige igualdade exata, sem a tolerância que os testes da 3.7.0 e da 3.8.0 ganharam depois da limpeza:

- os módulos carregados a partir de `wsgi.py`, seguindo os imports, são os 13 `.py` da lista;
- os arquivos citados nas listas de arquivos servidos (`allowed_files`, `PUBLIC_ASSETS`, `CLOUD_ASSETS` e as três páginas) são os 31 de `static/`;
- os arquivos que existem em `static/` também são esses 31.

`setup_cloud.py` e `configure_ai.py` ficam fora de propósito, como em todas as versões: são ferramentas da instalação inicial e não são carregados pela aplicação. `/lion.svg` saiu de `allowed_files`: o arquivo nunca existiu, e o pedido dava 500 na nuvem.

## 1. Pré-requisitos

1. **3.8.0 publicada e conferida**, com o registro em `deploy/versao-3.8.0/publicacao.json` (commit `bfad2697a058e3692bd5974b876bbc270d985621`). Sem esse registro, o gerador da 3.9.0 para.
2. **PR #74 (issue #16) mesclado** ou o commit aprovado do branch, com **CI verde** ("Testes" e "Homologação" com o rótulo `deploy`) no commit que vai ser publicado.
3. **Pelo menos 10 MB livres** na hospedagem, para o backup do instalador e a cópia do ensaio. O verificador pede cerca de 4 vezes o tamanho do banco mais 50 MB. Reserve também uma janela de **15 minutos sem uso do painel e sem contador aberto**.
4. **Anotar os números de antes:** Recebido, Programado, Recebido + programado, quanto falta, a meta do mês e "Esperando você". Em Análises, anotar também o total recebido de "De onde vem sua conquista" e o valor de "Felhen a receber".

## 2. Gerar o pacote (no computador)

```sh
git switch main            # ou o commit aprovado
git pull
python3 deploy/versao-3.9.0/gerar_pacote.py --commit HEAD --commit-380 bfad269 --saida dist
```

`--commit-380` é obrigatório. O gerador recusa:

- `--commit-380` ausente ou diferente do registrado em `deploy/versao-3.8.0/publicacao.json`, ou um commit sem esse registro;
- um `--commit-380` que já tenha `deploy/versao-3.9.0/arquivos.py`, ou que seja o próprio commit da 3.9.0;
- um commit da 3.9.0 que não contenha o da 3.8.0;
- um commit da 3.9.0 que ainda tenha `public_server.py`, `static/public.js` ou `static/public.css`;
- uma lista que não seja a da 3.8.0 menos esses três;
- um commit em que nenhum arquivo do pacote mude em relação à 3.8.0;
- uma `deploy/versao-3.9.0/arquivos.py` da pasta de trabalho diferente da do commit.

Confira na saída:

- `minhas-metas-3.9.0-<commit>.zip` e o `sha256`;
- `"arquivos": 44`;
- `"deixados_na_hospedagem"`: `public_server.py`, `static/public.css` e `static/public.js`;
- `"versao_anterior"`: a 3.8.0, commit `bfad2697…`, 47 arquivos;
- `"alterados"`, a lista que o gerador calcula comparando cada arquivo com o pacote 3.8.0 publicado. Para a #16 são 19: `ai_agent.py`, `clients.py`, `cloud_app.py`, `domain.py`, `server.py`, `static/analysis.js`, `static/app.js`, `static/cloud.css`, `static/cloud.js`, `static/display-mode.css`, `static/display-mode.js`, `static/earnings.js`, `static/experience.css`, `static/experience.js`, `static/index.html`, `static/insights.js`, `static/monthly.js`, `static/style.css` e `static/work.js`.

Confira essa lista antes de enviar. Rodar de novo gera exatamente o mesmo sha256.

O pacote leva os 44 arquivos de código, três scripts (`arquivos.py`, `instalar.py` e `reverter.py`) e um `manifest.json`. O manifesto tem o sha256 de cada arquivo, de cada arquivo da 3.8.0 publicada e dos três que ficam. O pacote não leva banco, configuração, senha, chave, fotos, testes nem `.github/`.

Junto do pacote, guarde do **mesmo commit** `scripts/homologar.py` e `deploy/versao-3.9.0/mudancas_aprovadas.json` (seção 3), com o sha256 de cada um: `git show <commit>:<arquivo> | shasum -a 256`.

## 3. Enviar, homologar e instalar

Na aba **Files**, crie `/home/Behoms/deploy-3.9.0/` e envie o `.zip`. No console **Bash**:

```sh
cd ~/deploy-3.9.0
sha256sum minhas-metas-3.9.0-YYYYYYY.zip      # igual ao sha256 do passo 2; se não for, envie de novo
python3.13 -m zipfile -e minhas-metas-3.9.0-YYYYYYY.zip .
```

**Homologação na hospedagem** (`docs/homologacao.md`, seção 2), antes do instalador. Envie `homologar.py` e `mudancas_aprovadas.json` para `/home/Behoms/deploy-3.9.0/scripts/` e rode:

```sh
cd ~/deploy-3.9.0
sha256sum scripts/homologar.py scripts/mudancas_aprovadas.json   # iguais aos do computador
python3.13 scripts/homologar.py --dados /home/Behoms/metas/data --publicada /home/Behoms/metas --candidata ~/deploy-3.9.0 \
  --mudancas-aprovadas scripts/mudancas_aprovadas.json 2>&1 | tee ~/homologacao-3.9.0.log
echo "saída: ${PIPESTATUS[0]}"                                  # 0 = aprovado; 1 = reprovado
```

Só siga com `RESULTADO: APROVADO` e saída 0. A versão é lida do `manifest.json` do pacote (3.9.0), e o arquivo de mudanças tem de ser da mesma versão. As 17 entradas dele são o comportamento da 3.8.0 publicada, herdado da 3.7.0 e da 3.6.0, todas com `herdada`; a saída as mostra como `[COMPORTAMENTO DA PUBLICADA …]`. Nenhuma mudança nova é declarada. O verificador não compara a tela de Análises, os rótulos nem os textos do chat: compara só dados gravados, totais e relatórios do servidor, esquema, acesso sem sessão e o efeito das sondas. Nada disso muda na 3.9.0. O `shift_detail` do retrato ganhou `workplace_id`, mas o verificador compara só os campos dele que já existiam.

Se reprovar, **não instale**. Copie a saída inteira, que não tem dados privados, para quem cuida do código.

**Instalação:**

```sh
cd ~/deploy-3.9.0
python3.13 scripts/instalar.py minhas-metas-3.9.0-YYYYYYY.zip 2>&1 | tee ~/instalar-3.9.0.log
```

É o instalador da 3.8.0, com a conferência dos três arquivos que ficam. Em ordem, ele:

1. confere o pacote e a pasta `/home/Behoms/metas`. No pacote, só a lista esperada, o sha256 de cada arquivo e dos scripts, os `.py` compilando neste Python e os três que ficam iguais aos da 3.8.0 no manifesto;
2. confere se o código no ar é o da 3.8.0 publicada: os 47 arquivos e seus sha256, **inclusive** `public_server.py`, `static/public.js` e `static/public.css`. Se a 3.9.0 já estiver instalada, para sem mudar nada;
3. confere se a base está no esquema da 3.8.0, que é o da 3.7.0: coluna `workplaces.category`, tabelas `entry_terms`, `entry_details` e `client_agreements` (com as colunas da 3.7.0) e as marcas `schema_clientes = 1` e `schema_trabalhos = 1`;
4. faz o backup do banco pela API do SQLite, com as gravações suspensas só durante a cópia. O backup é conferido com `PRAGMA integrity_check` e comparado com o banco em **todas** as tabelas (linhas e conteúdo), além do esquema e do resumo financeiro;
5. faz o backup do código atual (todos os `.py` da raiz e todo `static/`, inclusive os três que ficam), confere esse zip arquivo a arquivo e guarda o `reverter.py` (com `arquivos.py` e `instalar.py`) em `scripts/` na pasta do backup;
6. faz o **ensaio numa cópia do banco**, com uma credencial fictícia (o `owner-auth.json` real não vai para a cópia):
   - a aplicação nova sobe pelo `wsgi.py`, como no Reload, e `/health` responde;
   - as 12 tabelas financeiras ficam idênticas;
   - o esquema inteiro fica idêntico (tabelas, colunas, índices, gatilhos e visões, pelo SQL) e as marcas ficam iguais;
   - nenhum backup aparece em `data/backups`; só uma migração faria um.

   Se as etapas 4 a 6 falharem, nada mudou no ar e a pasta do backup desta tentativa sai, com a cópia do banco;
7. grava o marcador `instalacao-em-andamento.json`, depois `troca-iniciada.json`, troca os 44 arquivos e confere cada sha256. **Não apaga nem toca os três que ficam**;
8. sobe a aplicação nova sobre o banco real, refaz as conferências do passo 6 e só então tira o marcador.

Uma instalação ou reversão por vez (trava na pasta da aplicação). Se a etapa 7 ou 8 falhar, o código anterior volta sozinho, arquivo por arquivo. Se o console fechar no meio da etapa 8, rode o **mesmo comando**: ele refaz só a conferência final (`"conferencia_final_retomada": true`).

**Resultado esperado:**

- `"status": "instalado_aguardando_reload"`;
- `"financeiro_igual": true`, `"esquema_igual": true` e `"migracao": null`;
- `"arquivos_atualizados": 44` e `"arquivos_novos": []`;
- `"arquivos_alterados"` com os 19 arquivos do passo 2;
- `"deixados_na_hospedagem": ["public_server.py", "static/public.css", "static/public.js"]`;
- no resumo, a linha "deixados na pasta como estavam, sem uso pela 3.9.0".

**Anote o caminho do backup da instalação** (`/home/Behoms/backups/antes-3.9.0-...`).

Mensagens próprias da 3.9.0:

| Mensagem | O que fazer |
|---|---|
| `O código no ar não é o do pacote 3.8.0 ... Arquivos: ... static/public.css` (ou um dos outros dois) | Alguém mexeu ou apagou um dos três depois da 3.8.0. Não use `--aceitar-divergencia` sem falar com o dono. Nada mudou. |
| `Não consegui ler o pacote (TypeError)` | O manifesto não traz os três que ficam com o sha256 da 3.8.0. Gere o pacote de novo pelo passo 2. Nada mudou. |
| `O backup do código não tem estes arquivos iguais aos do ar: ...` | O zip do backup saiu incompleto. Nada mudou; a pasta desta tentativa saiu. Confira o espaço em disco e rode de novo. |
| `A base não está no esquema da 3.8.0 (...)` | Não siga; a base no ar não é a da 3.8.0 publicada. Nada mudou. Avise quem cuida do código. |
| `No ensaio, a abertura da base pela versão nova não passou nas conferências: ...` | Nada mudou; a pasta desta tentativa (com a cópia do banco) foi apagada. Avise quem cuida do código com a mensagem: a 3.9.0 não pode mexer no esquema nem fazer backup ao abrir. |
| `Na base real, a abertura pela versão nova não passou nas conferências: ...` | O código da 3.8.0 voltou sozinho. **Não faça Reload** antes de falar com quem cuida do código. |

As demais mensagens são as da tabela da seção 3 do roteiro da 3.7.0, trocando 3.6.0 por 3.8.0 e 3.7.0 por 3.9.0: pasta de tentativa interrompida, instalação interrompida, outra instalação ao mesmo tempo e backup que não corresponde ao banco.

## 4. Reload e conferências

Aba **Web** → **Reload**. No console:

```sh
curl -s -o /dev/null -w '%{http_code}\n' https://behoms.pythonanywhere.com/           # 200
curl -s -o /dev/null -w '%{http_code}\n' https://behoms.pythonanywhere.com/entrar     # 200
curl -s -o /dev/null -w '%{http_code}\n' https://behoms.pythonanywhere.com/api/state  # 401
curl -s https://behoms.pythonanywhere.com/health                                     # {"status": "ok", ...}
for p in /public.js /public.css /static/public.js /static/public.css; do
  curl -s -o /dev/null -w "$p %{http_code}\n" https://behoms.pythonanywhere.com$p     # 303 em todos (vai para /entrar)
done
curl -s -o /dev/null -w '%{http_code}\n' https://behoms.pythonanywhere.com/lion.svg   # 303 (o visitante vai para /entrar)
```

Um 200 num dos quatro caminhos de `public.*` só pode vir de um mapeamento de arquivos estáticos na aba **Web** do PythonAnywhere ("Static files"), que o código não controla. O `HOSPEDAGEM.md` não registra nenhum. Se aparecer um 200, **reverta** e avise quem cuida do código.

No navegador (só o dono, sem salvar nada de teste). Recarregue com Ctrl+Shift+R ou Cmd+Shift+R se aparecer a tela antiga, porque o navegador pode ter guardado o JS e o CSS da 3.8.0.

1. **Login e números:** iguais aos anotados.
2. **Prova da versão no ar:**
   - No cartão do alto de Análises, "Salário a receber" no lugar de "Felhen a receber", com o mesmo valor.
   - Em "De onde vem sua conquista", três cartões: "Salário recebido", "Projetos recebidos" e "Freelances recebidos". A soma deles é o total recebido anotado.
   - Em "Empresas e ajustes", o botão "Ver histórico" e sem a frase das 18 fotos.
3. **Chat:** abrir a conversa e ver a saudação; não confirme nenhum cartão de teste.
4. **Log de erros:** aba Web → "Error log", sem erro novo depois do Reload.

Se algo estiver errado, reverta.

## 5. Como reverter

```sh
python3.13 /home/Behoms/backups/antes-3.9.0-AAAAMMDDTHHMMSSZ/scripts/reverter.py /home/Behoms/backups/antes-3.9.0-AAAAMMDDTHHMMSSZ
```

É o comando que o instalador mostra em "Para voltar". A cópia do `reverter.py` fica na própria pasta do backup, então a volta não depende de `~/deploy-3.9.0`. Com a pasta do pacote guardada, `cd ~/deploy-3.9.0 && python3.13 scripts/reverter.py <pasta do backup>` faz o mesmo.

Os 44 arquivos voltam ao conteúdo da 3.8.0, conferido pelo sha256 do backup. Nenhum é removido, porque a 3.9.0 não cria arquivo novo. Os três que ficaram são conferidos (decisão 1): `"deixados_conferidos"` lista os três, e `"deixados_devolvidos"` diz quais tiveram de voltar do backup. Normalmente a lista vem vazia.

**O banco não muda:** a saída traz `"esquema_igual_ao_de_antes": true` e `"removidos": []`. Se algum arquivo mudou depois da instalação, inclusive um dos três, a reversão para e lista os arquivos (`--forcar` segue mesmo assim).

Depois: aba **Web** → **Reload** e as conferências da seção 4. Na 3.8.0, os caminhos `public.*` continuam respondendo 303 para o visitante, porque a 3.8.0 também não os servia na hospedagem. Análises volta a mostrar "Felhen recebido" e "Felhen a receber". Lançamentos feitos com a 3.9.0 continuam: a regra de negócio é a mesma da 3.8.0.

Se o script parar no meio (disco cheio, por exemplo), não faça Reload: resolva a causa e rode o mesmo comando de novo. Restaurar o **banco** por um backup é outra decisão, só do dono, pelo procedimento de `HOSPEDAGEM.md`: perde o que foi lançado depois.

## 6. Depois de aceito

**Guarde até a próxima versão:** `~/deploy-3.9.0` (ou o `.zip` do pacote) e `/home/Behoms/backups/antes-3.9.0-...`. Os backups da 3.8.0 continuam guardados enquanto o dono não decidir o contrário.

Registre a publicação em `deploy/versao-3.9.0/publicacao.json` (sem números financeiros) e atualize `CHANGELOG.md` e o "Estado" do README. Os três arquivos da consulta pública continuam na hospedagem. Apagá-los é uma limpeza separada, só depois de a 3.9.0 estar aceita e com o dono de acordo. Nesse caso, a volta para a 3.8.0 dependeria do backup do código da instalação, de onde o `reverter.py` desta versão os devolve.

## Ensaio automático (dados fictícios)

`tests/test_deploy_390.py` monta, numa pasta que imita `/home/Behoms/metas`, a hospedagem com a 3.8.0 publicada:

- a 3.5.0 publicada, com uma base criada por ela;
- a 3.6.0, a 3.7.0 e a 3.8.0 publicadas, cada uma instalada pelo instalador dela. Os pacotes saem dos commits registrados em `publicacao.json`, e o da 3.8.0 tem o mesmo sha256 do publicado.

Sobre essa hospedagem, o teste:

- instala a 3.9.0 pela linha de comando;
- confere financeiro e esquema iguais, `/health` e os três que ficam intactos;
- roda a sonda de que eles não são carregados nem servidos;
- reverte sem mudar um byte do banco, com a árvore de código igual à da 3.8.0;
- sobe a 3.8.0 de volta, que grava, e instala a 3.9.0 de novo.

O teste também cobre:

- as recusas do gerador, inclusive o commit que ainda tem a consulta pública e a lista que não é a da 3.8.0 menos os três;
- o manifesto com outra lista de arquivos que ficam;
- um dos três mudado ou apagado antes da instalação;
- um dos três apagado ou mudado depois dela, e a reversão nos dois casos;
- a base fora do esquema e a abertura que mexesse no esquema ou fizesse backup;
- a volta pelo `reverter.py` guardado no backup;
- uma instalação por vez;
- o instalador morto antes e depois da troca;
- a falha na base real, com o código de volta.

`tests/homologacao/ensaio.py` (CI) roda o verificador como na hospedagem sobre o pacote extraído, instala e reverte, e confere que o código da hospedagem fictícia volta a ser o de antes, com os três arquivos.

Isso não comprova a publicação. Valem as conferências feitas na hospedagem.
