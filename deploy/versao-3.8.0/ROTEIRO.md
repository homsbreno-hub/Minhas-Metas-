# Roteiro de publicação da versão 3.8.0

Publica no PythonAnywhere a versão 3.8.0: texto e cabeçalho do chat (issue #46). Até agora, nada desta versão foi publicado.

A 3.8.0 **parte da 3.7.0 publicada** (commit `5e406c4`, registrado em `deploy/versao-3.7.0/publicacao.json`) e **não muda o banco**: nenhuma migração, nenhuma tabela, coluna, índice, gatilho ou marca nova, nenhum backup automático ao abrir. Muda só o código de 13 arquivos já existentes (textos do chat e cabeçalho), nenhum arquivo novo. A reversão é só do código, e o banco também não muda nela.

O passo a passo segue o da 3.7.0 (`deploy/versao-3.7.0/ROTEIRO.md`), sem o plano de migração, o backup manual e a conferência da migração, que eram próprios dela. O instalador continua fazendo o backup do banco e do código antes de qualquer troca.

## 1. Pré-requisitos

1. **3.7.0 publicada e conferida**, com o registro em `deploy/versao-3.7.0/publicacao.json` (commit `5e406c4a11952b0f9980690b283fd27b12374c5c`). Sem esse registro, o gerador da 3.8.0 para.
2. **PR #69 (issue #46) mesclado** ou o commit aprovado do branch, com **CI verde** ("Testes" e "Homologação" com o rótulo `deploy`) no commit que vai ser publicado.
3. **Pelo menos 10 MB livres** na hospedagem (backup do instalador e cópia do ensaio; o verificador pede cerca de 4 vezes o tamanho do banco mais 50 MB) e uma janela de **15 minutos sem uso do painel e sem contador aberto**.
4. **Anotar os números de antes:** Recebido, Programado, Recebido + programado, quanto falta, a meta do mês e "Esperando você".

## 2. Gerar o pacote (no computador)

```sh
git switch main            # ou o commit aprovado
git pull
python3 deploy/versao-3.8.0/gerar_pacote.py --commit HEAD --commit-370 5e406c4 --saida dist
```

`--commit-370` é obrigatório. O gerador recusa: `--commit-370` ausente ou diferente do registrado em `deploy/versao-3.7.0/publicacao.json`; um commit sem esse registro; um `--commit-370` que já tenha `deploy/versao-3.8.0/arquivos.py` ou que seja o próprio commit da 3.8.0; um commit da 3.8.0 que não contenha o da 3.7.0; um commit em que nenhum arquivo do pacote mude em relação à 3.7.0; uma `deploy/versao-3.8.0/arquivos.py` da pasta de trabalho diferente da do commit.

A saída mostra `minhas-metas-3.8.0-<commit>.zip`, o `sha256`, `"arquivos": 47`, `"versao_anterior"` com a 3.7.0, o commit `5e406c4…` e 47 arquivos, e `"alterados"`, a lista que o gerador calcula comparando cada arquivo com o pacote 3.7.0 publicado. Para a #46 ela é: `chat_rules.py`, `domain.py`, `server.py`, `static/app.js`, `static/assistant.js`, `static/central.js`, `static/display-mode.css`, `static/display-mode.js`, `static/experience.css`, `static/experience.js`, `static/index.html`, `static/presentation.js` e `static/style.css` (13). Confira essa lista antes de enviar. Rodar de novo gera exatamente o mesmo sha256.

O pacote leva os 47 arquivos de código, três scripts (`arquivos.py`, `instalar.py`, `reverter.py`) e um `manifest.json` com o sha256 de cada arquivo e de cada arquivo da 3.7.0 publicada. Não leva banco, configuração, senha, chave, fotos, testes nem `.github/`.

Junto do pacote, guarde do **mesmo commit** `scripts/homologar.py` e `deploy/versao-3.8.0/mudancas_aprovadas.json` (seção 3), com o sha256 de cada um: `git show <commit>:<arquivo> | shasum -a 256`.

## 3. Enviar, homologar e instalar

Na aba **Files**, crie `/home/Behoms/deploy-3.8.0/` e envie o `.zip`. No console **Bash**:

```sh
cd ~/deploy-3.8.0
sha256sum minhas-metas-3.8.0-YYYYYYY.zip      # igual ao sha256 do passo 2; se não for, envie de novo
python3.13 -m zipfile -e minhas-metas-3.8.0-YYYYYYY.zip .
```

**Homologação na hospedagem** (`docs/homologacao.md`, seção 2), antes do instalador. Envie `homologar.py` e `mudancas_aprovadas.json` para `/home/Behoms/deploy-3.8.0/scripts/` e rode:

```sh
cd ~/deploy-3.8.0
sha256sum scripts/homologar.py scripts/mudancas_aprovadas.json   # iguais aos do computador
python3.13 scripts/homologar.py --dados /home/Behoms/metas/data --publicada /home/Behoms/metas --candidata ~/deploy-3.8.0 \
  --mudancas-aprovadas scripts/mudancas_aprovadas.json 2>&1 | tee ~/homologacao-3.8.0.log
echo "saída: ${PIPESTATUS[0]}"                                  # 0 = aprovado; 1 = reprovado
```

Só siga com `RESULTADO: APROVADO` e saída 0. A versão é lida do `manifest.json` do pacote (3.8.0) e o arquivo de mudanças tem de ser da mesma versão. As 17 entradas dele são o comportamento da 3.7.0 publicada (e o que ela herdou da 3.6.0), todas `herdada`: a saída as mostra como `[COMPORTAMENTO DA PUBLICADA …]`. Nenhuma mudança nova é declarada, porque a #46 só muda textos, e o verificador não compara textos do chat, só dados gravados, totais, esquema e o efeito das sondas. Reprovado: **não instale**; copie a saída inteira (não tem dados privados) para quem cuida do código.

**Instalação:**

```sh
cd ~/deploy-3.8.0
python3.13 scripts/instalar.py minhas-metas-3.8.0-YYYYYYY.zip 2>&1 | tee ~/instalar-3.8.0.log
```

O instalador é o da 3.7.0 sem a parte da migração. Em ordem, ele:

1. confere o pacote (só a lista esperada, sha256 de cada arquivo e dos scripts, `.py` compilando neste Python) e a pasta `/home/Behoms/metas`;
2. confere se o código no ar é o da 3.7.0 publicada (os 47 arquivos e seus sha256); se a 3.8.0 já estiver instalada, para sem mudar nada;
3. confere se a base está no esquema da 3.7.0: coluna `workplaces.category`, tabelas `entry_terms`, `entry_details` e `client_agreements` (com as colunas da 3.7.0) e as marcas `schema_clientes = 1` e `schema_trabalhos = 1`;
4. faz o backup do banco pela API do SQLite, com as gravações suspensas só durante a cópia, conferido com `PRAGMA integrity_check` e comparado com o banco em **todas** as tabelas (linhas e conteúdo), além do esquema e do resumo financeiro;
5. faz o backup do código atual e guarda o `reverter.py` (com `arquivos.py` e `instalar.py`) em `scripts/` na pasta do backup;
6. **ensaio numa cópia do banco**, com uma credencial fictícia (o `owner-auth.json` real não vai para a cópia): a aplicação nova sobe pelo `wsgi.py`, como no Reload, e `/health` responde; as tabelas financeiras (as 12 da 3.7.0) ficam idênticas, o esquema inteiro fica idêntico (tabelas, colunas, índices, gatilhos e visões, pelo SQL), as marcas ficam iguais e nenhum backup aparece em `data/backups` (só uma migração faria um). Se as etapas 4 a 6 falharem, nada mudou no ar e a pasta do backup desta tentativa sai, com a cópia do banco;
7. grava o marcador `instalacao-em-andamento.json`, depois `troca-iniciada.json`, troca os 47 arquivos e confere cada sha256;
8. a aplicação nova sobe sobre o banco real, as conferências do passo 6 são refeitas e só então o marcador sai.

Uma instalação ou reversão por vez (trava na pasta da aplicação). Se a etapa 7 ou 8 falhar, o código anterior volta sozinho, arquivo por arquivo. Se o console fechar no meio da etapa 8, rode o **mesmo comando**: ele refaz só a conferência final (`"conferencia_final_retomada": true`).

**Resultado esperado:** `"status": "instalado_aguardando_reload"`, `"financeiro_igual": true`, `"esquema_igual": true`, `"migracao": null`, `"arquivos_atualizados": 47`, `"arquivos_novos": []` e `"arquivos_alterados"` com os 13 arquivos do passo 2. **Anote o caminho do backup da instalação** (`/home/Behoms/backups/antes-3.8.0-...`).

Mensagens próprias da 3.8.0:

| Mensagem | O que fazer |
|---|---|
| `A base não está no esquema da 3.7.0 (...)` | Não siga; a base no ar não é a da 3.7.0 publicada. Nada mudou. Avise quem cuida do código. |
| `No ensaio, a abertura da base pela versão nova não passou nas conferências: ...` | Nada mudou; a pasta desta tentativa (com a cópia do banco) foi apagada. Avise quem cuida do código com a mensagem: a 3.8.0 não pode mexer no esquema nem fazer backup ao abrir. |
| `Na base real, a abertura pela versão nova não passou nas conferências: ...` | O código da 3.7.0 voltou sozinho. **Não faça Reload** antes de falar com quem cuida do código. |
| `O código no ar não é o do pacote 3.7.0 ...` | Alguém mudou arquivos na hospedagem depois da 3.7.0. Confira com o dono antes de qualquer `--aceitar-divergencia`. Nada mudou. |

As demais mensagens (pasta de tentativa interrompida, instalação interrompida, outra instalação ao mesmo tempo, backup que não corresponde ao banco) são as da tabela da seção 3 do roteiro da 3.7.0, trocando 3.6.0 por 3.7.0 e 3.7.0 por 3.8.0.

## 4. Reload e conferências

Aba **Web** → **Reload**. No console:

```sh
curl -s -o /dev/null -w '%{http_code}\n' https://behoms.pythonanywhere.com/           # 200
curl -s -o /dev/null -w '%{http_code}\n' https://behoms.pythonanywhere.com/entrar     # 200
curl -s -o /dev/null -w '%{http_code}\n' https://behoms.pythonanywhere.com/api/state  # 401
curl -s https://behoms.pythonanywhere.com/health                                     # {"status": "ok", ...}
```

No navegador (só o dono, sem salvar nada de teste; recarregue com Ctrl+Shift+R ou Cmd+Shift+R se aparecer o cabeçalho antigo, porque o navegador pode ter guardado o JS e o CSS da 3.7.0):

1. **Login e números:** iguais aos anotados.
2. **Prova da versão no ar:** o cabeçalho do chat mostra só "Assistente por regras", sem "· sem IA", sem a faixa "Funciona por regras…" e sem "Saiba mais". Em "Empresas e ajustes", nenhum bloco "Dados enviados à IA" (a IA está desligada).
3. **Chat:** abrir a conversa e ver a saudação; não confirme nenhum cartão de teste.
4. **Log de erros:** aba Web → "Error log", sem erro novo depois do Reload.

Se algo estiver errado, reverta.

## 5. Como reverter

```sh
python3.13 /home/Behoms/backups/antes-3.8.0-AAAAMMDDTHHMMSSZ/scripts/reverter.py /home/Behoms/backups/antes-3.8.0-AAAAMMDDTHHMMSSZ
```

É o comando que o instalador mostra em "Para voltar". A cópia do `reverter.py` fica na própria pasta do backup, então a volta não depende de `~/deploy-3.8.0`. Com a pasta do pacote guardada, `cd ~/deploy-3.8.0 && python3.13 scripts/reverter.py <pasta do backup>` faz o mesmo.

Os 47 arquivos voltam ao conteúdo da 3.7.0 (conferido pelo sha256 do backup); nenhum é removido, porque a 3.8.0 não cria arquivo novo. **O banco não muda:** a saída traz `"esquema_igual_ao_de_antes": true` e `"removidos": []`. Se algum arquivo mudou depois da instalação, ele para e lista os arquivos (`--forcar` segue mesmo assim). Depois: aba **Web** → **Reload** e as conferências da seção 4 (o cabeçalho do chat volta ao da 3.7.0). Lançamentos feitos com a 3.8.0 continuam: a regra de negócio é a mesma da 3.7.0.

Se o script parar no meio (disco cheio, por exemplo), não faça Reload: resolva a causa e rode o mesmo comando de novo. Restaurar o **banco** por um backup é outra decisão, só do dono, pelo procedimento de `HOSPEDAGEM.md`: perde o que foi lançado depois.

## 6. Depois de aceito

**Guarde até a próxima versão:** `~/deploy-3.8.0` (ou o `.zip` do pacote) e `/home/Behoms/backups/antes-3.8.0-...`. Os backups da 3.7.0 continuam guardados enquanto o dono não decidir o contrário. Registre em `deploy/versao-3.8.0/publicacao.json` (sem números financeiros) e atualize `CHANGELOG.md` e o "Estado" do README.

## Ensaio automático (dados fictícios)

`tests/test_deploy_380.py` monta, numa pasta que imita `/home/Behoms/metas`, a 3.5.0 publicada com uma base criada por ela, instala a 3.6.0 publicada com o instalador da 3.6.0 e a 3.7.0 publicada com o instalador da 3.7.0 (os pacotes saem dos commits registrados em `publicacao.json`). Sobre essa hospedagem, instala a 3.8.0 pela linha de comando, confere financeiro e esquema iguais, `/health`, reverte sem mudar um byte do banco, sobe a 3.7.0 de volta e instala a 3.8.0 de novo. Também cobre as recusas do gerador, a base fora do esquema da 3.7.0, a abertura que mexesse no esquema ou fizesse backup, a volta pelo `reverter.py` guardado no backup, uma instalação por vez, o instalador morto antes e depois da troca e a falha na base real com o código de volta. `tests/homologacao/ensaio.py` (CI) roda o verificador como na hospedagem sobre o pacote extraído, instala e reverte.

Isso não comprova a publicação. Valem as conferências feitas na hospedagem.
