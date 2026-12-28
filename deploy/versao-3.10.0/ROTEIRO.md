# Roteiro de publicação da versão 3.10.0

Publica no PythonAnywhere a versão 3.10.0: **entrada com e-mail e senha** (issue #80). Até agora, nada desta versão foi publicado. Este roteiro é a proposta de execução; antes de qualquer passo na hospedagem falta a confirmação específica do dono (`AGENTS.md`, "Preservação de dados e regras").

A 3.10.0 **parte da 3.9.0 publicada** (commit `3fc7bf4`, registrado em `deploy/versao-3.9.0/publicacao.json`).

- **`data/metas.sqlite3` não muda:** nenhuma migração, tabela, coluna, índice, gatilho ou marca nova, nenhum backup automático ao abrir.
- **`data/access.sqlite3` ganha só acréscimos:** as tabelas `users`, `session_users` e `device_users` e o índice `session_users_user`, mais a linha do usuário 1. As quatro tabelas da 3.9.0 (`sessions`, `attempts`, `checking`, `devices`) não mudam de esquema. Quem grava é o `scripts/criar_usuario_dono.py`, rodado pelo dono **antes** do instalador, com a 3.9.0 no ar. O instalador não cria usuário: confere e liga os vínculos que faltam.
- **`data/owner-auth.json` e `data/config.json` não mudam.** O usuário 1 copia o mesmo sal, as mesmas iterações e o mesmo hash de `owner-auth.json`: a senha é a mesma de hoje.
- **Código:** muda 7 arquivos (`access_users.py`, novo, `cloud_app.py`, `static/app.js`, `static/display-mode.js`, `static/entrar.html`, `static/landing.css` e `static/login.js`). A lista do pacote é a da 3.9.0 mais `access_users.py` (`NEW_FILES`); nenhum arquivo sai (`LEFT_BEHIND` vazio). Os três arquivos da consulta pública que a 3.9.0 deixou na hospedagem continuam lá, sem uso, e nada desta versão os toca.
- **Reversão:** só do código. `reverter.py` devolve os 44 arquivos da 3.9.0 e remove `access_users.py`. A 3.9.0 ignora as tabelas novas do acesso e entra com a mesma senha.

## Decisões do dono que valem aqui (28/12/2026)

- Saudação "como quer ser chamado" **só no painel** (cabeçalho "Vamos juntos, X!", herói, celebração, central, insights e impressão). O chat ("Bom dia, X!") e a planilha (coluna Pessoa) continuam com `config.json['owner']`.
- E-mail ASCII pela gramática do campo `type=email` (WHATWG); nome completo vazio; "como quer ser chamado" sugerido de `config.json['owner']` (Enter aceita).
- E-mail gravado errado: `scripts/corrigir_email_dono.py` (backup antes, terminal obrigatório, senha atual, e-mail novo duas vezes sem eco, altera só `users.email` do id 1, conferência de ponta a ponta, recibo só com a máscara).
- **Backups do acesso: guardar todos.** Nenhum código apaga backup do acesso; arquivos com 600 e pastas com 700. Eles contêm o e-mail e o hash PBKDF2 da senha: ficam só na hospedagem, nunca no pacote nem no GitHub.
- Usuário bloqueado perde a sessão na próxima requisição (não há comando de bloquear nesta versão).
- Textos: "Digite seu e-mail e sua senha para continuar.", "E-mail ou senha não conferem.", "Sua sessão terminou. Entre novamente com seu e-mail e sua senha.", "Entre com seu e-mail e sua senha para acessar seus dados." e, na tela, "Perdeu o acesso? Fale com o suporte.".
- Ensaio na hospedagem só com acesso fictício.

## 1. Pré-requisitos

1. **3.9.0 publicada e conferida**, com o registro em `deploy/versao-3.9.0/publicacao.json` (commit `3fc7bf420c9978dad22a705b96ab40ab374cadfb`). Sem esse registro, o gerador da 3.10.0 para.
2. **PR da #80 mesclado**, ou o commit aprovado do branch, com **CI verde** ("Testes" e "Homologação" com o rótulo `deploy`) no commit que vai ser publicado.
3. **Pelo menos 10 MB livres** na hospedagem e uma janela de **20 minutos sem uso do painel e sem contador aberto**.
4. **Anotar os números de antes:** Recebido, Programado, Recebido + programado, quanto falta, a meta do mês e "Esperando você".
5. **Senha atual do painel à mão** (o script e a primeira entrada pedem) e o **e-mail** que o dono quer usar para entrar. O e-mail só é digitado no console da hospedagem, sem eco: não vai para chat, GitHub nem pacote.
6. Um **segundo aparelho** (ou uma janela anônima) para a conferência obrigatória "aparelho novo" da seção 6.

## 2. Gerar o pacote (no computador)

```sh
git switch main            # ou o commit aprovado
git pull
python3 deploy/versao-3.10.0/gerar_pacote.py --commit HEAD --commit-390 3fc7bf4 --saida dist
```

`--commit-390` é obrigatório. O gerador recusa:

- `--commit-390` ausente ou diferente do registrado em `deploy/versao-3.9.0/publicacao.json`, ou um commit sem esse registro;
- um `--commit-390` que já tenha `deploy/versao-3.10.0/arquivos.py` ou `access_users.py`, ou que seja o próprio commit da 3.10.0;
- um commit da 3.10.0 que não contenha o da 3.9.0 ou que não tenha `access_users.py`;
- uma lista que não seja a da 3.9.0 mais `access_users.py`;
- um commit em que nenhum arquivo do pacote mude em relação à 3.9.0;
- uma `deploy/versao-3.10.0/arquivos.py` da pasta de trabalho diferente da do commit.

Confira na saída:

- `minhas-metas-3.10.0-<commit>.zip` e o `sha256`;
- `"arquivos": 45`;
- `"deixados_na_hospedagem": []`;
- `"versao_anterior"`: a 3.9.0, commit `3fc7bf42…`, 44 arquivos;
- `"alterados"`: `access_users.py`, `cloud_app.py`, `static/app.js`, `static/display-mode.js`, `static/entrar.html`, `static/landing.css` e `static/login.js`.

Rodar de novo gera exatamente o mesmo sha256.

O pacote leva os 45 arquivos de código em `payload/`, seis scripts em `scripts/` (`arquivos.py`, `instalar.py`, `reverter.py`, `criar_usuario_dono.py`, `corrigir_email_dono.py` e `restaurar_acesso.py`) e um `manifest.json` com o sha256 de cada arquivo, de cada script e de cada arquivo da 3.9.0 publicada. O pacote não leva banco, configuração, senha, e-mail, chave, fotos, testes nem `.github/`.

Junto do pacote, guarde do **mesmo commit** `scripts/homologar.py` e `deploy/versao-3.10.0/mudancas_aprovadas.json`, com o sha256 de cada um: `git show <commit>:<arquivo> | shasum -a 256`.

## 3. Enviar e extrair

Na aba **Files**, crie `/home/Behoms/deploy-3.10.0/` e envie o `.zip`. No console **Bash**:

```sh
cd ~/deploy-3.10.0
sha256sum minhas-metas-3.10.0-YYYYYYY.zip      # igual ao sha256 do passo 2; se não for, envie de novo
python3.13 -m zipfile -e minhas-metas-3.10.0-YYYYYYY.zip .
```

Antes do script, o dono pode ler no console, só lendo, o esquema real do acesso e as contagens (o script também mostra as contagens antes de gravar):

```sh
python3.13 -c "import sqlite3; d=sqlite3.connect('file:/home/Behoms/metas/data/access.sqlite3?mode=ro', uri=True); print([r[0] for r in d.execute(\"SELECT name FROM sqlite_master WHERE type='table' ORDER BY name\")])"
```

O esperado é `['attempts', 'checking', 'devices', 'sessions']`.

## 4. A ordem na hospedagem (a até e)

### a) Homologação da candidata

Envie `homologar.py` e `mudancas_aprovadas.json` para `/home/Behoms/deploy-3.10.0/scripts/` e rode:

```sh
cd ~/deploy-3.10.0
sha256sum scripts/homologar.py scripts/mudancas_aprovadas.json   # iguais aos do computador
python3.13 scripts/homologar.py --dados /home/Behoms/metas/data --publicada /home/Behoms/metas --candidata ~/deploy-3.10.0 \
  --mudancas-aprovadas scripts/mudancas_aprovadas.json 2>&1 | tee ~/homologacao-3.10.0.log
echo "saída: ${PIPESTATUS[0]}"                                  # 0 = aprovado; 1 = reprovado
```

Só siga com `RESULTADO: APROVADO` e saída 0. O verificador não lê o `access.sqlite3` real nem o `owner-auth.json` real: a cópia tem um acesso fictício com senha gerada na hora. A publicada (3.9.0) entra com a senha; antes das aberturas da candidata, o verificador cria na cópia o usuário fictício `pessoa@exemplo.invalid`, e a candidata entra com e-mail e senha. A regra `acesso` aceita só os objetos declarados (as três tabelas e o índice), confere a mensagem única, o e-mail com maiúsculas e espaços, que NÃO há limite por e-mail (decisão do dono de 28/12/2026; volta na #79), a isenção do aparelho conhecido e que nenhuma sessão ou aparelho vigente some na sequência publicada, candidata, publicada. As cinco entradas `80-*` aparecem como `[MUDANÇA APROVADA #80 ...]`; as outras 17 são o comportamento herdado da 3.9.0.

Se reprovar, **não siga**. Copie a saída inteira, que não tem dados privados, para quem cuida do código.

### b) O dono cria o usuário 1, com a 3.9.0 no ar

```sh
cd ~/deploy-3.10.0 && python3.13 scripts/criar_usuario_dono.py
```

O script exige um terminal de verdade (o console Bash) e para antes de pedir qualquer dado se a entrada ou a saída estiverem redirecionadas, ou se o console não conseguir esconder o que é digitado. Ele:

1. confere o próprio sha256 e o de `payload/access_users.py` contra o `manifest.json` (o login e o script usam as mesmas funções);
2. trava a pasta da aplicação (a mesma trava do instalador) e confere `metas.sqlite3`, `owner-auth.json` e `access.sqlite3`, só lendo; mostra quantas sessões e aparelhos estão abertos;
3. pede a **senha atual** (sem eco) e confere com `owner-auth.json`;
4. pede o **e-mail duas vezes** (sem eco) e mostra só a máscara, por exemplo `p***@exemplo.invalid`. E-mail com acento ou domínio internacional é recusado sem gravar;
5. pergunta **como quer ser chamado**, com o nome de hoje como sugestão (Enter aceita);
6. numa única transação: backup `data/backups/antes-usuarios-<UTC>.sqlite3` (600, pasta 700, conferido, sha256 em `SHA256SUMS`), as tabelas novas, o usuário 1 com o sal e o hash de `owner-auth.json` e os vínculos das sessões e aparelhos abertos;
7. conferência estrutural e **conferência de ponta a ponta**: pede de novo e-mail e senha e faz o mesmo caminho do `/entrar`;
8. recibo `data/backups/recibo-usuarios-<UTC>.json` (600), só com números, caminhos, a máscara e a impressão do e-mail (HMAC-SHA256 com o sal de `owner-auth.json`, que não revela o e-mail). O recibo nasce **pendente** antes de gravar (passo 6) e só vira o final depois da conferência de ponta a ponta: se o console cair ou alguém apertar Ctrl+C no meio, o recibo mais recente fica pendente e o instalador recusa até o script rodar de novo.

Só siga com **`Conferência de ponta a ponta: ok`**. Se reprovar:

- e-mail gravado errado: `cd ~/deploy-3.10.0 && python3.13 scripts/corrigir_email_dono.py` (decisão do dono de 28/12/2026). Ele faz backup antes (`antes-correcao-email-<UTC>.sqlite3`), pede a senha atual e o e-mail novo duas vezes, altera só `users.email` do usuário 1 e repete a conferência de ponta a ponta;
- digitação errada só na conferência final: rode `criar_usuario_dono.py` de novo com os mesmos dados (não muda `users`; gera outro backup e outro recibo).

Rodar de novo é seguro: com os mesmos dados, `users` não muda e só as sessões e aparelhos abertos depois ganham vínculo; com dados diferentes, para sem gravar. Cada execução gera um backup novo, e nenhum é apagado.

### c) Instalação

```sh
cd ~/deploy-3.10.0
python3.13 scripts/instalar.py minhas-metas-3.10.0-YYYYYYY.zip 2>&1 | tee ~/instalar-3.10.0.log
```

Em ordem, o instalador:

1. confere o pacote (lista com `access_users.py`, sha256 de cada arquivo e dos scripts, `.py` compilando neste Python) e a pasta `/home/Behoms/metas`, agora também com `data/access.sqlite3`;
2. confere se o código no ar é o da 3.9.0 publicada (os 44 arquivos e `access_users.py` ausente). Se a 3.10.0 já estiver instalada, para sem mudar nada;
3. confere se a base está no esquema da 3.9.0, que é o da 3.7.0;
4. **TRAVA do acesso**, só lendo: `users` com exatamente o usuário 1, ativo, com o sal, as iterações e o hash de `owner-auth.json`; um `antes-usuarios-*.sqlite3` íntegro (sha256 do `SHA256SUMS` e `integrity_check`); e o recibo **mais recente** do `criar_usuario_dono.py` (ou do `corrigir_email_dono.py`) da 3.10.0, desta pasta, com a conferência estrutural e a de ponta a ponta ok (pendente não vale), a máscara do e-mail gravado e a impressão do e-mail igual à do `users.email` gravado (recibo sem impressão, de um script antigo, é recusado). Sem isso, para com "rode cd ~/deploy-3.10.0 && python3.13 scripts/criar_usuario_dono.py" e **nada muda**;
5. faz o backup do `metas.sqlite3` pela API do SQLite, conferido em todas as tabelas, e o do código atual;
6. faz o **ensaio numa cópia**, com **acesso fictício**: `owner-auth.json` com senha gerada na hora e `access.sqlite3` no formato da 3.9.0 com uma sessão e um aparelho fictícios; o `criar_usuario_dono.main` do pacote cria o usuário fictício `pessoa@exemplo.invalid`; a versão nova sobe, entra com o e-mail (em maiúsculas e com espaços) e a senha, recusa a senha errada e o e-mail inexistente com a mesma mensagem, e a sessão e o aparelho fictícios continuam valendo; o `metas.sqlite3` da cópia fica com o esquema e o financeiro iguais. O hash da senha do dono e o acesso real não vão para a cópia, que sai no fim;
7. grava `troca-iniciada.json` (a partir daqui a pasta do backup é permanente), faz o **backup do acesso** em `<backup>/access.sqlite3` (600, conferido, sha256 em `<backup>/SHA256SUMS`, o que o `restaurar_acesso.py` exige), confere de novo o usuário 1 e **liga a ele as sessões e aparelhos abertos desde o passo b**; troca os 45 arquivos e confere cada sha256;
8. sobe a versão nova sobre a base real e confere: `metas.sqlite3` com esquema e financeiro iguais; no acesso, **só** esquema, acréscimos declarados, `users` igual ao da trava e todo vínculo no usuário 1; `owner-auth.json` com o mesmo sha256. Não compara as linhas de sessões, aparelhos e tentativas, que a 3.9.0 continua mudando até o Reload. Por fim, deixa as pastas de backup com 700 e os arquivos com 600, também as antigas.

Se o passo 7 ou 8 falhar, o código da 3.9.0 volta sozinho; os vínculos gravados ficam (a 3.9.0 os ignora). Se o console fechar no passo 8, rode o **mesmo comando**: ele refaz a conferência final, inclusive a do acesso (`"conferencia_final_retomada": true`).

**Resultado esperado:**

- `"status": "instalado_aguardando_reload"`, `"financeiro_igual": true`, `"esquema_igual": true` e `"migracao": null`;
- `"arquivos_atualizados": 45`, `"arquivos_novos": ["access_users.py"]` e `"arquivos_alterados"` com os 6 do passo 2;
- `"acesso"` com `"vinculos_ligados"` (sessões e aparelhos abertos depois do script), o caminho do backup do acesso, o `antes-usuarios-*` e o recibo do script;
- no resumo, a linha "Para voltar" com o comando exato.

**Anote o caminho do backup da instalação** (`/home/Behoms/backups/antes-3.10.0-...`) e o comando de volta.

| Mensagem | O que fazer |
|---|---|
| `O usuário do dono ainda não está pronto para a entrada com e-mail e senha (...)` | Rode o passo b até "Conferência de ponta a ponta: ok" e o instalador de novo. Nada mudou. |
| `... o recibo mais recente não tem a conferência de ponta a ponta ok` | A última execução do script (ou da correção) reprovou. Rode de novo até ok. Nada mudou. |
| `... o recibo mais recente está pendente` | A última execução do script (ou da correção) parou depois de gravar e antes da conferência de ponta a ponta (Ctrl+C ou console fechado). Rode o mesmo script de novo, com o e-mail gravado, até ok. Nada mudou. |
| `... não tem a impressão do e-mail` | O recibo é de uma versão anterior do script. Rode `criar_usuario_dono.py` de novo (com os mesmos dados, `users` não muda) até ok. Nada mudou. |
| `... a impressão do e-mail do recibo mais recente não é a do e-mail do usuário 1 gravado` | O e-mail em `users` não é o conferido pelo último script. Não siga. Avise quem cuida do código. Nada mudou. |
| `... users tem 2 linha(s)` ou `a senha do usuário 1 não é a de owner-auth.json` | Não siga. Avise quem cuida do código. Nada mudou. |
| `No ensaio, a abertura da base pela versão nova não passou nas conferências: ...` | Nada mudou; a pasta desta tentativa saiu. Avise quem cuida do código com a mensagem. |
| `No acesso real, a conferência depois da troca não passou: ...` | O código da 3.9.0 voltou sozinho. **Não faça Reload** antes de falar com quem cuida do código. O acesso de antes da troca está em `<backup>/access.sqlite3`. |

As demais mensagens são as do roteiro da 3.9.0, trocando 3.8.0 por 3.9.0 e 3.9.0 por 3.10.0.

### d) Reload

Aba **Web** → **Reload**. O que a 3.9.0 gravou entre o passo c e o Reload (sessão ou aparelho sem vínculo) vale como do usuário 1 no código novo enquanto ele for o único usuário: não é preciso rodar o script de novo.

### e) Conferência com o aparelho conhecido e com um aparelho novo

No console:

```sh
curl -s -o /dev/null -w '%{http_code}\n' https://behoms.pythonanywhere.com/           # 200
curl -s -o /dev/null -w '%{http_code}\n' https://behoms.pythonanywhere.com/entrar     # 200
curl -s -o /dev/null -w '%{http_code}\n' https://behoms.pythonanywhere.com/api/state  # 401
curl -s https://behoms.pythonanywhere.com/health                                     # {"status": "ok", ...}
```

**Aparelho conhecido** (o de sempre):

1. abre o painel sem pedir login;
2. a saudação mostra o nome escolhido ("Vamos juntos, X!"), também depois de um lançamento de teste desfeito ou de uma ação que não grava;
3. "Sair" e entrar de novo com e-mail e senha;
4. o gerenciador de senhas pode oferecer "atualizar" ou "salvar nova" na primeira entrada (a credencial salva hoje não tem usuário).

**Aparelho novo** (outro aparelho ou janela anônima), **obrigatório e bloqueante**:

1. a tela `/entrar` mostra os dois campos, "Seu e-mail" e a senha, e "Perdeu o acesso? Fale com o suporte.";
2. senha errada mostra "E-mail ou senha não conferem.";
3. e-mail errado mostra a mesma mensagem;
4. e-mail e senha certos entram;
5. "Sair e esquecer este aparelho" funciona.

Confira também os números anotados, o chat e o log de erros (aba Web → "Error log", sem erro novo depois do Reload). **Sem o item 4 do aparelho novo, o deploy não está concluído.** Se qualquer item falhar, rode o comando de volta (seção 5) e Reload.

## 5. Como reverter

```sh
python3.13 /home/Behoms/backups/antes-3.10.0-AAAAMMDDTHHMMSSZ/scripts/reverter.py /home/Behoms/backups/antes-3.10.0-AAAAMMDDTHHMMSSZ
```

É o comando que o instalador mostra em "Para voltar" e grava no `recibo.json` (`"reverter"`). O argumento é obrigatório. A cópia do `reverter.py` fica na própria pasta do backup, então a volta não depende de `~/deploy-3.10.0`.

Os 44 arquivos voltam ao conteúdo da 3.9.0, conferido pelo sha256 do backup, e `access_users.py` é removido (`"removidos": ["access_users.py"]`). **Os bancos não mudam:** `"esquema_igual_ao_de_antes": true`, e o `access.sqlite3` fica com as tabelas novas, que a 3.9.0 ignora. A 3.9.0 entra com a mesma senha (só a senha). Sessões abertas pela 3.10.0 continuam valendo. Depois: Reload e as conferências de antes (seção 4 do roteiro da 3.9.0).

**Reinstalar depois de uma volta:** rode `criar_usuario_dono.py` de novo (idempotente) e o instalador.

**Restaurar o `access.sqlite3`** é outra decisão, só por ordem explícita do dono, e só depois de `reverter.py` e do Reload (com a 3.10.0 no ar, o script recusa):

```sh
cd ~/deploy-3.10.0 && python3.13 scripts/restaurar_acesso.py /home/Behoms/metas/data/backups/antes-usuarios-<UTC>.sqlite3
```

O backup pode ser um `antes-usuarios-<UTC>.sqlite3` de `data/backups` ou o `<backup>/access.sqlite3` do instalador (o sha256 dele fica em `<backup>/SHA256SUMS`). Ele confere o sha256 e a integridade do backup, guarda o acesso atual (`antes-restauracao-acesso-<UTC>.sqlite3`), pede a confirmação digitada `RESTAURAR` e mantém só as sessões e aparelhos que existem nos dois, com as tentativas vigentes. Saem as tabelas novas e o que foi aberto depois do backup. `metas.sqlite3`, `config.json` e `owner-auth.json` não são tocados.

## 6. Depois de aceito

**Guarde até a próxima versão:** `~/deploy-3.10.0` (ou o `.zip`), `/home/Behoms/backups/antes-3.10.0-...` e todos os backups do acesso em `/home/Behoms/metas/data/backups` (decisão do dono: guardar todos).

Registre a publicação em `deploy/versao-3.10.0/publicacao.json` (sem números financeiros nem e-mail) e atualize `CHANGELOG.md` e o "Estado" do README.

## Ensaio automático (dados fictícios)

`tests/test_deploy_3100.py` monta, numa pasta que imita `/home/Behoms/metas`, a hospedagem com a 3.9.0 publicada (3.5.0 e os instaladores da 3.6.0 à 3.9.0, com os pacotes dos commits registrados; o da 3.9.0 com o mesmo sha256 do publicado), troca `owner-auth.json` por uma senha fictícia conhecida e põe no acesso uma sessão e um aparelho fictícios. Sobre ela, o teste:

- roda o `criar_usuario_dono.py` do **pacote extraído**, abre uma sessão "da 3.9.0" entre o script e o instalador e instala pela linha de comando;
- confere financeiro, esquema e `owner-auth.json` iguais, o backup do acesso, os vínculos, as permissões e que nenhum backup sumiu;
- abre outra sessão "da 3.9.0" entre o instalador e o Reload e confere que ela vale no código novo; entra com e-mail e senha e recusa só a senha;
- reverte (`access_users.py` removido, bancos intactos, código igual ao da 3.9.0), entra na 3.9.0 só com a senha, com a sessão aberta pela 3.10.0 valendo, e reinstala depois de rodar o script de novo.

Cobre também as recusas da trava (sem script, hash diferente, dois usuários, sem `antes-usuarios-*` ou adulterado, ponta a ponta reprovada, recibo de outra pasta, correção interrompida antes da ponta a ponta, e-mail trocado com a mesma máscara e recibo sem a impressão do e-mail), a restauração pelo `<backup>/access.sqlite3` do instalador com a 3.9.0 de volta, o tráfego da 3.9.0 entre a troca e a conferência final, um problema real no acesso depois da troca (com a volta do código), o ensaio que não deixa cópia, a versão que aceitaria senha errada, a retomada depois do console fechado, a volta pelo `reverter.py` guardado no backup e as permissões das pastas antigas.

`tests/homologacao/ensaio.py` (CI) roda o verificador como na hospedagem sobre o pacote extraído, confere que o instalador sem o script é recusado sem mudar nada, roda o script do pacote extraído, instala, reverte (a publicada volta a entrar com a senha) e reinstala. `tests/test_homologar.py` (`EmailAccessTest`) confere a sequência publicada, candidata, publicada sobre o mesmo acesso.

Isso não comprova a publicação. Valem as conferências feitas na hospedagem.
