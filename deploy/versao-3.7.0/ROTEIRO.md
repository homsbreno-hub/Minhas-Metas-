# Roteiro de publicação da versão 3.7.0

Publica no PythonAnywhere a versão 3.7.0: Meus trabalhos e ganhos (issue #29). Até agora, nada desta versão foi publicado.

A 3.7.0 **parte da 3.6.0 publicada**. Ela tem uma **migração pequena**: na primeira abertura, o banco ganha as tabelas `entry_details` e `client_agreements` (vazias) e a marca `schema_trabalhos`, com o backup `data/backups/antes-trabalhos-*.sqlite3` antes. Nenhuma linha existente muda. A reversão é **só do código**: o código da 3.6.0 abre a base migrada e ignora as duas tabelas.

O passo a passo de console, as mensagens de parada e as conferências seguem o roteiro da 3.6.0 (`deploy/versao-3.6.0/ROTEIRO.md`). Abaixo, só o que muda. O plano da migração, aprovado pelo dono em 25/12/2026 (issue #29), está em `PLANO-MIGRACAO.md`, nesta pasta: backups, passo a passo do dia, conferência e volta.

## 1. Pré-requisitos

1. **3.6.0 publicada e conferida**, com o registro em `deploy/versao-3.6.0/publicacao.json` na `main` (no padrão do da 3.5.0, com `"version": "3.6.0"`, `"commit"` e `"package_sha256"`). Sem esse registro, o gerador da 3.7.0 para.
2. **Issue #29 mesclada na `main`** e **CI verde** no commit que vai ser publicado.
3. **Plano da migração aprovado** (`PLANO-MIGRACAO.md`, aprovado em 25/12/2026 na issue #29), **pelo menos 20 MB livres** (backup manual, backup da instalação, cópia do ensaio e backup `antes-trabalhos-*` da migração) e uma janela de **30 minutos sem uso do painel e sem contador aberto**.
4. **Anotar os números de antes:** Recebido, Programado, Recebido + programado, quanto falta, a meta do mês e "Esperando você".

## 2. Gerar o pacote (no computador)

Troque `CCCCCCC` pelo commit da 3.6.0 publicada (o de `deploy/versao-3.6.0/publicacao.json`, o mesmo do nome `minhas-metas-3.6.0-CCCCCCC.zip`):

```sh
git switch main
git pull
python3 deploy/versao-3.7.0/gerar_pacote.py --commit main --commit-360 CCCCCCC --saida dist
```

O gerador recusa: `--commit-360` ausente ou diferente do registrado; uma `main` sem o registro da 3.6.0; uma `main` sem `earnings.py`, `xlsx.py`, `static/earnings.css` ou `static/earnings.js` (a #29 ainda não entrou); um `--commit-360` que já tenha esses arquivos ou seja o próprio commit da 3.7.0; uma `deploy/versao-3.7.0/arquivos.py` da pasta de trabalho diferente da do commit.

A saída mostra `minhas-metas-3.7.0-<commit>.zip`, o `sha256`, `"arquivos": 47`, `"versao_anterior"` com a 3.6.0 e 43 arquivos, e `"alterados"`: a lista que o gerador calcula comparando cada arquivo com o pacote 3.6.0 publicado. Ela traz sempre os 4 arquivos novos e o que a #29 mudou; o que já tiver entrado na 3.6.0 publicada (por exemplo, o PR #47) não aparece. Confira essa lista antes de enviar.

## 3. Enviar e instalar

Como na 3.6.0, trocando a pasta por `~/deploy-3.7.0` e o pacote pelo da 3.7.0:

```sh
cd ~/deploy-3.7.0
sha256sum minhas-metas-3.7.0-YYYYYYY.zip
python3.13 -m zipfile -e minhas-metas-3.7.0-YYYYYYY.zip .
sha256sum scripts/backup_antes_370.py scripts/conferir_depois_370.py
python3.13 scripts/backup_antes_370.py --raiz /home/Behoms/metas --destino /home/Behoms/backups/manual-antes-3.7.0-AAAAMMDD
python3.13 scripts/instalar.py minhas-metas-3.7.0-YYYYYYY.zip
```

O backup manual (`scripts/backup_antes_370.py`, plano seção 4B) tem de terminar com **`OK`** na última linha; sem `OK`, pare. Ele copia `metas.sqlite3`, `access.sqlite3`, as 3 configurações e o código, **sem** `owner-auth.json` e `openai-private.json`.

O que o instalador confere a mais que o da 3.6.0:

- **antes de tudo:** a base está no esquema da 3.6.0 (`workplaces.category`, `entry_terms`, `schema_clientes = 1`). Se ela já tiver as tabelas da 3.7.0 (instalação anterior revertida só no código), elas precisam estar inteiras e com a marca; migração pela metade para a instalação;
- **no backup:** a cópia do banco é comparada com o banco em **todas** as tabelas (linhas e conteúdo), além do esquema e do resumo financeiro; a pasta do backup também guarda o `reverter.py` (em `scripts/`, com `arquivos.py` e `instalar.py`);
- **no ensaio:** a aplicação nova sobe com uma credencial fictícia; o `owner-auth.json` real (hash da senha) não vai para a cópia. Até a troca dos arquivos, a pasta do backup é descartável: se a instalação falha antes da troca, ela sai na hora; se o console morre antes da troca (no backup, no ensaio ou logo depois), a execução seguinte a apaga inteira, antes de qualquer outra coisa. A partir de `troca-iniciada.json` (gravado logo antes do primeiro arquivo trocado), a pasta é backup de retorno e nunca é apagada;
- **no ensaio e na base real:** a migração só cria `entry_details` (`entry_id`, `service`, `minutes`, `request_key`, `created_at`, `previous`) e `client_agreements` (`workplace_id`, `payment_days`, `notes`, `updated_at`), vazias, e a marca `schema_trabalhos = 1`; todo objeto que já existia no esquema (tabelas, índices, gatilhos) fica com o mesmo SQL; as tabelas financeiras ficam idênticas; aparece **exatamente um** backup `antes-trabalhos-*`, que passa no `PRAGMA integrity_check` e tem o financeiro e o esquema de antes (numa base já migrada, nenhum); nenhum outro backup novo.

**Resultado esperado:** `"status": "instalado_aguardando_reload"`, `"financeiro_igual": true`, `"arquivos_atualizados": 47`, `"arquivos_novos"` com os 4 arquivos novos e `"migracao"` com `"tabelas_criadas": ["entry_details", "client_agreements"]`, `"schema_trabalhos": "1"` e o caminho do `"backup_antes_trabalhos"`. **Anote o caminho do backup da instalação** (`/home/Behoms/backups/antes-3.7.0-...`).

Mensagens próprias da 3.7.0:

| Mensagem | O que fazer |
|---|---|
| `A base não está no esquema da 3.6.0 (... migração da 3.7.0 pela metade ...)` | Não siga; avise quem cuida do código. Nada mudou. |
| `No ensaio, a migração não passou nas conferências` | Nada mudou; a pasta desta tentativa (com a cópia do banco) foi apagada. Avise quem cuida do código com a mensagem. |
| `... A base real já tinha sido migrada e ficou com as tabelas entry_details e client_agreements ...` | O código da 3.6.0 voltou e abre essa base: o site segue na 3.6.0. Uma nova instalação reaproveita a migração. Avise quem cuida do código antes de tentar de novo. |
| `Tentativa interrompida antes da troca dos arquivos apagada ...` | Só um aviso: sobra de uma instalação morta antes de trocar qualquer arquivo, já apagada. A instalação segue. |
| `Não consegui apagar a pasta de uma tentativa interrompida antes da troca dos arquivos: ...` | Nada mudou. Apague à mão só a pasta indicada (`antes-3.7.0-...` sem `troca-iniciada.json`) e rode de novo. |
| `... Não consegui apagar a pasta ... desta tentativa ...: apague-a à mão.` | Nada mudou no ar. Apague à mão a pasta indicada e rode de novo. |
| `Há uma instalação da 3.7.0 interrompida em ...` | A tentativa chegou à troca: a pasta dela é o backup de retorno e fica. Não faça Reload; rode o `reverter.py` indicado (o da própria pasta) e instale de novo. |
| `Outra instalação ou reversão está rodando agora para esta aplicação ...` | Nada mudou. Espere a outra terminar (outro console?) e leia a mensagem dela. |
| `O backup não corresponde ao banco atual (tabelas: ...)` | Nada mudou. Confira se o painel está fechado e rode de novo; se repetir, avise quem cuida do código. |

As demais mensagens são as da tabela da seção 3 do roteiro da 3.6.0, trocando 3.5.0 por 3.6.0 e 3.6.0 por 3.7.0.

## 4. Reload e conferências

Aba **Web** → **Reload**, os quatro `curl` do roteiro da 3.6.0, a conferência só leitura do plano (seção 6, **antes de lançar qualquer coisa**):

```sh
python3.13 ~/deploy-3.7.0/scripts/conferir_depois_370.py /home/Behoms/backups/manual-antes-3.7.0-AAAAMMDD/metas.sqlite3 /home/Behoms/metas/data/metas.sqlite3
```

(esperado: `"conferencia": "OK"`, `"migracao_feita": true` e as tabelas antigas "igual") e, no navegador (só o dono, sem salvar nada de teste):

1. **Login e números:** iguais aos anotados.
2. **Meus trabalhos e ganhos:** abre no computador (botão ao lado das abas) e no celular (entrada em Registros); lançamentos antigos aparecem como "Sem classificação" e "Tempo não informado"; a planilha baixa.
3. **Log de erros** sem erro novo.

## 5. Como reverter

```sh
python3.13 /home/Behoms/backups/antes-3.7.0-AAAAMMDDTHHMMSSZ/scripts/reverter.py /home/Behoms/backups/antes-3.7.0-AAAAMMDDTHHMMSSZ
```

É o comando que o instalador mostra em "Para voltar". A cópia do `reverter.py` fica na própria pasta do backup, então a volta não depende de `~/deploy-3.7.0`. Com a pasta do pacote guardada, `cd ~/deploy-3.7.0 && python3.13 scripts/reverter.py <pasta do backup>` faz o mesmo.

Os 43 arquivos da 3.6.0 voltam e os 4 novos saem. **O banco não muda:** as tabelas `entry_details` e `client_agreements` e a marca ficam, com o que foi gravado nelas (serviço, duração, acordos); a 3.6.0 as ignora e uma nova instalação da 3.7.0 as reaproveita, sem nova migração. A saída traz `"esquema_anterior_igual": true` e `"tabelas_da_versao_que_ficam": ["client_agreements", "entry_details"]`. Depois: **Reload** e as conferências da seção 4 do roteiro da 3.6.0.

Restaurar o **banco** por um backup (o da instalação ou o `antes-trabalhos-*`) é outra decisão, só do dono, pelo procedimento de `HOSPEDAGEM.md`: perde o que foi lançado depois.

## 6. Depois de aceito

**Guarde até a próxima versão** (decisão do dono, item 10 do plano): `~/deploy-3.7.0` (ou o `.zip` do pacote), `/home/Behoms/backups/antes-3.7.0-...`, o backup manual `/home/Behoms/backups/manual-antes-3.7.0-...` e o `data/backups/antes-trabalhos-*`. Não apague nenhum deles agora. Registre em `deploy/versao-3.7.0/publicacao.json` (sem números financeiros) e atualize `CHANGELOG.md` e o "Estado" do README.

## Ensaio automático (dados fictícios)

`tests/test_deploy_370.py` monta, numa pasta que imita `/home/Behoms/metas`, a 3.5.0 publicada com uma base criada por ela e instala a 3.6.0 com o próprio instalador da 3.6.0. A 3.6.0 sai de `METAS_COMMIT_360`, do commit em `deploy/versao-3.6.0/publicacao.json` ou, antes do registro, da `main` de antes da #29 (`fd4f749`). O ensaio instala a 3.7.0 pela linha de comando, confere a migração, usa a área nova (acordo e serviço com duração), reverte sem mudar um byte do banco, sobe a 3.6.0 sobre a base migrada, lança, desfaz, lança de novo e exporta com ela, e instala a 3.7.0 de novo sem nova migração. Também cobre: as recusas do gerador; as paradas sem mudar nada; a falha na base real depois da migração (código de volta, 3.6.0 subindo); o instalador morto depois de migrar a base real e a conferência retomada; o instalador morto (SIGKILL) antes da troca (no backup, no ensaio e logo depois dele), com a pasta apagada pela execução seguinte, e depois do marcador e no meio da troca, com a pasta mantida e a volta pelo `reverter.py` dela; a reversão esperando a trava da instalação; a volta pelo `reverter.py` guardado no backup, sem a pasta do pacote; a conferência do backup em todas as tabelas; o ensaio sem a credencial real; uma instalação por vez; e os 2 scripts do plano (backup manual e conferência só leitura). A conferência de que a 3.6.0 abre a base migrada, a do backup, a do ensaio sem credencial e os 2 scripts rodam sempre; o resto só com a #29 na árvore.

Isso não comprova a publicação. Valem as conferências feitas na hospedagem.
