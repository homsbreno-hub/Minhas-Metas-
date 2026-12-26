# Roteiro de publicação da versão 3.6.0

Este roteiro é para o dono da conta e para quem estiver operando junto com ele. Ele publica no PythonAnywhere a versão 3.6.0: Início no computador (issue #30, só `static/display-mode.css` e `static/display-mode.js`). Até agora, nada desta versão foi publicado.

A 3.6.0 **parte da 3.5.0 publicada** em 24/12/2026 (commit `4caafd9`, registro em `deploy/versao-3.5.0/publicacao.json`). Ela **não muda o banco de dados** (`data/metas.sqlite3`): não há migração, e a reversão é só do código. Se o pacote tiver a correção da issue #11, o banco de acesso `data/access.sqlite3` (sessões e tentativas de senha, sem dado financeiro) ganha a tabela `devices`, só com o sha256 dos aparelhos conhecidos e o sha256 da sessão que gravou cada um; a 3.5.0 ignora essa tabela numa reversão, e ela pode ficar.

Resumo: gerar o pacote no computador, enviar ao PythonAnywhere, rodar o instalador no console, fazer Reload e conferir. O instalador faz backup do banco e do código, ensaia a versão nova numa cópia do banco e só então troca os arquivos. Se algo der errado, ele para sem deixar nada pela metade.

## Quem faz o quê

| Etapa | Quem |
|---|---|
| Aprovar a publicação da 3.6.0 | Dono |
| Gerar o pacote e conferir o sha256 | Quem opera (pode ser o dono) |
| Entrar no PythonAnywhere, enviar o pacote, rodar o console, fazer Reload | Dono, ou quem opera na sessão do dono, com ele acompanhando |
| Entrar no painel com a senha pessoal e conferir | Só o dono |

A senha do painel e a da conta PythonAnywhere não passam para ninguém.

## 1. Pré-requisitos

1. **Issue #30 mesclada na `main`** e **CI verde** no commit que vai ser publicado (aba Actions, workflow "Testes"). Se entrar também um ajuste da issue #11, ele precisa estar na `main` antes de gerar o pacote; arquivo novo exige acrescentá-lo em `arquivos.py` (veja o fim deste roteiro).
2. **Aprovação do dono.**
3. **Conta PythonAnywhere ativa** e espaço livre para **duas** cópias do banco mais cerca de 5 MB. Durante o ensaio (etapa 6 do instalador) ficam no disco, ao mesmo tempo, o backup do banco, que fica, e a cópia do ensaio, apagada no fim; os 5 MB cobrem o pacote, a pasta extraída e o backup do código. Confira o tamanho do banco e o uso da conta com `du -sh ~/metas/data/metas.sqlite3 ~` e compare com a cota na aba **Files** (o espaço livre é a cota menos o uso). Os backups de versões anteriores em `~/backups` também ocupam espaço: só apague algum com a decisão do dono.
4. **Nenhum contador aberto** e **um horário sem uso do painel** de 10 a 15 minutos. Se o painel gravar durante a cópia do banco, o instalador para com "O banco está ocupado" sem mudar nada.
5. **Anotar os números de antes:** Recebido, Programado, Recebido + programado, quanto falta, a meta do mês e a quantidade de itens em "Esperando você".

## 2. Gerar o pacote (no computador, na pasta do repositório)

```sh
git switch main
git pull
python3 deploy/versao-3.6.0/gerar_pacote.py --commit main --commit-350 4caafd9 --saida dist
```

`--commit-350` é obrigatório. O gerador recusa:

- um commit que já tenha `deploy/versao-3.6.0/arquivos.py` (não é o da 3.5.0) ou que não tenha a lista da 3.5.0;
- um commit da 3.5.0 que não esteja na história da `main` usada;
- uma `main` sem `deploy/versao-3.5.0/publicacao.json`, ou um commit diferente do registrado nele (por exemplo, `f95ae35`, o do ensaio);
- uma `main` em que nenhum arquivo do pacote mude em relação à 3.5.0 (a #30 ainda não entrou);
- uma pasta de trabalho cuja `deploy/versao-3.6.0/arquivos.py` seja diferente da do commit usado (a lista do pacote e a do instalador têm de ser a mesma).

A saída mostra o nome do pacote (`minhas-metas-3.6.0-<commit>.zip`), o `sha256`, `"arquivos": 43`, `"alterados": ["static/display-mode.css", "static/display-mode.js"]` mais os arquivos de toda correção que já estiver na `main` quando o pacote for gerado (a #11; e, se as correções da auditoria #59 tiverem sido mescladas, `calculations.py`, `domain.py`, `general_goals.py`, `monthly_goals.py`, `server.py`, `static/app.js`, `static/presentation.js` e `static/style.css`). Confira essa lista com o que o dono aprovou para a 3.6.0 e `"versao_anterior"` com a 3.5.0, o commit `4caafd9…` e 43 arquivos. O mesmo sha256 fica em `dist/<pacote>.zip.sha256`. Rodar de novo gera exatamente o mesmo sha256. A pasta `dist/` fica fora do Git.

O pacote leva os 43 arquivos de código da lista, três scripts (`arquivos.py`, `instalar.py`, `reverter.py`) e um `manifest.json` com o sha256 de cada arquivo e de cada arquivo da 3.5.0 publicada. Não leva banco, configuração, senha, chave, fotos, testes nem `.github/`.

## 3. Enviar e instalar (PythonAnywhere)

1. Aba **Files**: crie `/home/Behoms/deploy-3.6.0` e envie só o `.zip` com **Upload a file**.
2. Aba **Consoles**: abra um **Bash** novo. Troque `YYYYYYY` pelo trecho do commit no nome do pacote.

```sh
cd ~/deploy-3.6.0
sha256sum minhas-metas-3.6.0-YYYYYYY.zip      # igual ao sha256 do passo 2; se não for, envie de novo
python3.13 -m zipfile -e minhas-metas-3.6.0-YYYYYYY.zip .
python3.13 scripts/instalar.py minhas-metas-3.6.0-YYYYYYY.zip
```

O instalador para na primeira falha. Em ordem, ele:

1. confere o pacote (só a lista esperada, sha256 de cada arquivo e dos scripts, `.py` compilando neste Python) e a pasta `/home/Behoms/metas`;
2. confere se o código no ar é o da 3.5.0 publicada (os 43 arquivos e seus sha256); se a 3.6.0 já estiver instalada, para sem mudar nada;
3. confere se a base está no esquema da 3.5.0 (coluna `workplaces.category`, tabela `entry_terms`, marca `schema_clientes = 1`);
4. faz o backup do banco pela API do SQLite, com as gravações suspensas só durante a cópia, conferido com `PRAGMA integrity_check` e com o resumo financeiro e o esquema lidos na mesma trava;
5. faz o backup do código atual;
6. **ensaio numa cópia do banco:** a aplicação nova sobe (pelo `wsgi.py`, como no Reload) e `/health` responde. Depois, confere que as tabelas financeiras ficaram idênticas (todas as colunas), que o esquema inteiro ficou idêntico (tabelas, colunas, índices e gatilhos) e que nenhum backup novo apareceu em `data/backups` (só uma migração faria um). A cópia do ensaio é apagada no fim. Se as etapas 4 a 6 falharem, nada mudou no ar e o instalador apaga a pasta do backup desta tentativa, com a cópia do banco, para não deixar uma cópia órfã ocupando o disco (a mensagem diz "A cópia do banco feita para esta tentativa foi apagada"). Se o console fechar no meio do backup, do ensaio ou logo depois dele, antes da troca, a próxima execução apaga a pasta daquela tentativa e avisa com "Tentativa interrompida antes da troca dos arquivos apagada" (", com a cópia do banco dela" quando havia uma). Só a pasta de uma tentativa que chegou à troca tem `troca-iniciada.json`, e essa fica: é o backup do retorno. Uma instalação ou reversão por vez: um segundo console que rode o instalador ou o `reverter.py` ao mesmo tempo para sem mudar nada;
7. grava o marcador `instalacao-em-andamento.json` na pasta do backup, troca os 43 arquivos e confere cada sha256;
8. a aplicação nova sobe sobre o banco real, as conferências do passo 6 são refeitas e só então o marcador sai.

Se a etapa 7 ou 8 falhar, o instalador devolve o código anterior arquivo por arquivo. Se o console fechar no meio da etapa 8, os arquivos ficam trocados sem a conferência final: rode o **mesmo comando** de novo. Ele encontra o marcador e refaz só a conferência sobre o banco real (a saída traz `"conferencia_final_retomada": true`), em vez de responder "já está instalada".

Tabelas financeiras conferidas: `ledger` (também por situação), `entry_versions`, `job_dates`, `payment_checks`, `shifts`, `tickets`, `shift_settlements`, `ticket_cancellations`, `workplaces` e `entry_terms`.

**Resultado esperado:** uma linha JSON com `"status": "instalado_aguardando_reload"`, `"financeiro_igual": true`, `"esquema_igual": true`, `"integridade": "ok"`, `"arquivos_atualizados": 43`, `"arquivos_novos": []` e `"arquivos_alterados"` com a mesma lista de `"alterados"` do passo 2. Depois vêm o bloco **Conferências** e o caminho do backup, por exemplo `/home/Behoms/backups/antes-3.6.0-20261224T200000Z`. **Anote esse caminho** (ele também fica em `recibo.json`).

Se o instalador parar:

| Mensagem | O que fazer |
|---|---|
| `O código no ar não é o do pacote 3.5.0` | Alguém mudou arquivos direto na hospedagem. Não siga. Mande a lista para quem cuida do código; só use `--aceitar-divergencia` depois de confirmar que essas mudanças podem ser substituídas. |
| `A base não está no esquema da 3.5.0` | A 3.5.0 não está no ar como registrado. Não siga; avise quem cuida do código. |
| `A versão 3.6.0 deste pacote já está instalada` | Nada a fazer: vá para a seção 4. |
| `Há uma instalação da 3.6.0 interrompida em <pasta>` | A última tentativa não terminou e o código no ar não é o deste pacote (por exemplo, outro pacote depois de uma instalação morta). Não faça Reload e **não** force com `--aceitar-divergencia`. Rode o `reverter.py` com a pasta indicada; ele devolve o código de antes daquela tentativa. Depois instale de novo. |
| `O código no ar está misturado: estes arquivos já são os da 3.6.0` | Sobra de uma instalação interrompida no meio da troca. Não faça Reload e **não** use `--aceitar-divergencia`. Rode o `reverter.py` com a pasta do backup que a mensagem indica (a da tentativa anterior), confira que ele termina e instale de novo. |
| `o código anterior NÃO pôde ser restaurado: o código no ar está misturado` | A troca falhou (por exemplo, disco cheio) e a volta automática também. A mensagem lista os arquivos que ficaram na 3.6.0. **Não faça Reload.** Libere espaço e rode o comando `reverter.py` da mensagem, com a pasta do backup desta tentativa. |
| `Erro do sistema depois da troca dos arquivos` | O código no ar já é o da 3.6.0, mas a conferência final não terminou (por exemplo, disco cheio ao gravar o recibo ou banco ocupado). **Não faça Reload.** Resolva a causa e rode o mesmo comando de novo, que refaz a conferência final; ou volte com o `reverter.py` indicado. |
| `Instalação interrompida por erro do sistema` | Aconteceu antes da troca dos arquivos (backup, ensaio). A cópia do banco desta tentativa já foi apagada. Resolva a causa (disco, permissão, banco ocupado) e rode o mesmo comando de novo: ele confere o código no ar antes de qualquer mudança. Com disco cheio, lembre que o ensaio precisa de espaço para duas cópias do banco (pré-requisito 3). |
| `Não consegui apagar a pasta ... desta tentativa` ou `... de uma tentativa interrompida antes da troca` | A tentativa parou antes da troca e nada mudou no ar por ela, mas a pasta indicada ficou no disco (com a cópia do banco, quando a mensagem diz). Apague essa pasta (só ela) e siga a orientação da outra parte da mensagem; no segundo caso, a instalação seguiu normalmente. |
| `Conteúdo inválido no pacote`, `O script ... não é o do pacote` ou `não corresponde à lista dela` | Apague `~/deploy-3.6.0`, envie de novo o pacote certo e extraia numa pasta vazia. |
| `Outra instalação ou reversão está rodando agora` | Há outro console rodando o instalador ou o `reverter.py`. Espere ele terminar e siga a mensagem dele. Nada mudou. (Se aparecer `Aviso: não consegui travar`, o disco não aceita a trava: a instalação segue, mas não rode nada em outro console enquanto ela não terminar.) |
| `O banco está ocupado` | Feche o painel nos aparelhos e rode de novo. Nada mudou. |
| `não subiu sobre a cópia da base` ou `No ensaio, ... não passou nas conferências` | Nada mudou, e a cópia do banco desta tentativa foi apagada. Mande a mensagem para quem cuida do código e não faça Reload. |
| `não subiu sobre a base real` | O código anterior foi restaurado e o site segue na 3.5.0. Avise quem cuida do código. Numa conferência retomada (marcador), o código no ar ainda é o da 3.6.0: não faça Reload e rode o `reverter.py` indicado. |
| `Na base real, ... não passou nas conferências` | O código anterior foi restaurado, mas a base pode ter mudado: **não faça Reload** e avise quem cuida do código. |
| Status `instalado_conferir_divergencia` (saída 2) | Instalado, mas as tabelas financeiras mudaram durante a instalação (provável uso do painel). Compare `recibo.json` com o painel depois do Reload; na dúvida, reverta (seção 5). |

## 4. Reload e conferências

Aba **Web** → **Reload behoms.pythonanywhere.com**. No console:

```sh
curl -s -o /dev/null -w '%{http_code}\n' https://behoms.pythonanywhere.com/           # 200
curl -s -o /dev/null -w '%{http_code}\n' https://behoms.pythonanywhere.com/entrar     # 200
curl -s -o /dev/null -w '%{http_code}\n' https://behoms.pythonanywhere.com/api/state  # 401
curl -s https://behoms.pythonanywhere.com/health                                     # {"status": "ok", ...}
```

No navegador (só o dono), sem salvar nada de teste:

1. **Login e números:** os números anotados no pré-requisito 5 têm de ser os mesmos.
2. **Início no computador:** com a janela larga (1024 px ou mais), confira a primeira tela do Início como descrita no PR da issue #30. Recarregue a página com Ctrl+Shift+R (ou Cmd+Shift+R) se ainda aparecer o layout antigo: o navegador pode ter guardado o CSS e o JS da 3.5.0.
3. **Celular:** o Início continua como na 3.5.0, sem rolagem para o lado e sem nada cobrindo o total e o anel.
4. **Log de erros:** aba Web → "Error log", sem erro novo depois do Reload.
5. **Endereço do limite de senha (issue #11), se o pacote tiver a correção:** siga "Como conferir na hospedagem qual endereço chega" em `HOSPEDAGEM.md` (computador, celular fora do Wi-Fi e o teste de cabeçalho forjado no console). Anote só "confere", "isolado" ou "não confere", nunca o número do IP. Se o cabeçalho forjado aparecer como endereço da contagem, ponha `"trust_proxy_headers": false` em `data/deployment.json`, faça Reload e avise quem cuida do código; não é preciso reverter a versão.
6. **Sair com a sessão vencida (issue #11), se o pacote tiver a correção:** "Sair" continua levando à apresentação. A sessão vencida não dá para provocar sem esperar 12 horas; ela está coberta pelos testes (`tests/test_login_limit.py`, `tests/test_cloud_exit.cjs` e `tests/browser/login-saida.cjs`).

Se algo estiver errado, reverta.

## 5. Como reverter

Só o código volta; o banco não muda. Com a correção da #11, a tabela `devices` de `data/access.sqlite3` fica, ignorada pela 3.5.0.

```sh
cd ~/deploy-3.6.0
python3.13 scripts/reverter.py /home/Behoms/backups/antes-3.6.0-AAAAMMDDTHHMMSSZ
```

O comando usa o `reverter.py` da pasta `~/deploy-3.6.0`; por isso ela só é apagada quando a 3.6.0 deixar de precisar de retorno (seção 6). Os 43 arquivos voltam ao conteúdo de antes (conferido pelo sha256 do backup). Se a instalação tiver sido feita com `--aceitar-divergencia`, o que volta é o código de antes dela, com as mudanças feitas na hospedagem; a saída diz "Código de antes da instalação restaurado" e lista esses arquivos, em vez de "Código da 3.5.0". O script não altera o banco; ele só confere, na linha `"esquema_igual_ao_de_antes": true`, que o esquema é o mesmo de antes da instalação. Se algum arquivo mudou depois da instalação, ele para e lista os arquivos (`--forcar` segue mesmo assim). Depois: aba **Web** → **Reload**, e as conferências da seção 4 (o layout volta ao da 3.5.0). Lançamentos feitos com a 3.6.0 continuam.

**Comandas depois de reverter.** A saída lista (só por leitura) os turnos encerrados pela 3.6.0 com a conta do trabalho (`turnos_com_conta_do_trabalho`: dia e cliente) e avisa: com a 3.5.0, não inclua nem cancele comanda nesses turnos. A 3.5.0 grava o total do turno no lançamento ligado a ele, que na 3.6.0 pode ser só a diferença; o trabalho contaria duas vezes o que foi lançado antes (por exemplo, R$ 80 lançados antes + R$ 30 de diferença, com uma comanda de R$ 330, viram 80 + 120 = R$ 200 em vez de R$ 120). Se for preciso mudar uma comanda nesses turnos, fale com o responsável antes.

Se o script parar no meio (disco cheio, por exemplo), não faça Reload: resolva a causa e rode o mesmo comando de novo. O mesmo comando desfaz uma instalação interrompida (código misturado ou sem a conferência final); ele também apaga o marcador `instalacao-em-andamento.json` daquele backup. Restaurar o **banco** por um backup é outra decisão, só do dono, pelo procedimento de `HOSPEDAGEM.md`.

## 6. Depois de aceito

- **Mantenha** `~/deploy-3.6.0` e `/home/Behoms/backups/antes-3.6.0-...` até a próxima versão ser publicada e aceita: a reversão da seção 5 precisa dos dois (o `reverter.py` está em `~/deploy-3.6.0/scripts`; o código de antes, no backup). A pasta `~/deploy-3.6.0` só tem código; o backup tem dados privados. Depois que a próxima versão for aceita, os dois podem ser apagados, com a decisão do dono.
- Em `~/backups`, as pastas `antes-3.6.0-...` de tentativas que pararam antes da troca dos arquivos são apagadas pelo instalador: na hora, ou na execução seguinte se o console fechou. Uma tentativa que parou depois da troca (com o código devolvido) deixa a sua pasta, que só sai com a decisão do dono.
- Registre a publicação em `deploy/versao-3.6.0/publicacao.json`, no padrão do da 3.5.0 (sem números financeiros), e atualize o `CHANGELOG.md` e o "Estado" do README.

## Arquivos do pacote (43)

Código Python (12): `wsgi.py`, `cloud_app.py`, `server.py`, `public_server.py`, `domain.py`, `operations.py`, `calculations.py`, `chat_rules.py`, `general_goals.py`, `monthly_goals.py`, `ai_agent.py`, `clients.py`.

Interface (`static/`, 31): `analysis.js`, `app.js`, `assistant.js`, `central.js`, `cloud.css`, `cloud.js`, `display-mode.css`, `display-mode.js`, `emotion.js`, `entrar.html`, `experience.css`, `experience.js`, `general.js`, `index.html`, `insights.js`, `landing.css`, `landing.html`, `landing.js`, `lion-mark.webp`, `lion-real.png`, `login.js`, `monthly.js`, `presentation.js`, `public.css`, `public.js`, `style.css`, `tokens.css`, `work.js`, `demo/agenda.webp`, `demo/inicio.webp`, `demo/registros.webp`.

Novos em relação à 3.5.0: nenhum. Ficam fora do pacote: `config.json`, `data/`, `resources/`, `setup_cloud.py` e `configure_ai.py`.

A lista é a de `deploy/versao-3.6.0/arquivos.py`. Para incluir um arquivo novo (por exemplo, da #11), acrescente-o em `PYTHON_FILES` ou `STATIC_FILES` e em `NEW_FILES`; arquivo existente que muda não exige nada. O teste `tests/test_deploy_360.py` falha se a lista deixar de cobrir algum módulo importado a partir de `wsgi.py` ou algum arquivo que o servidor entrega.

## Ensaio automático (dados fictícios)

`tests/test_deploy_360.py` monta, numa pasta temporária que imita `/home/Behoms/metas`, o código da 3.5.0 lido do commit publicado (`tests/versao_350.py`; troca com `METAS_COMMIT_350`) e uma base criada por ele. Ele confere: pacote reprodutível, só com a lista, e `base_publicada` igual ao manifesto que o gerador da 3.5.0 produz do commit publicado; as recusas do gerador; a instalação 3.5.0 → 3.6.0 com ensaio, esquema e financeiro iguais e a 3.6.0 abrindo a base com os mesmos totais; um lançamento feito com a 3.6.0; a reversão do código sem mudar um byte do banco, com a 3.5.0 abrindo a base com esse lançamento; as paradas sem mudar nada (código no ar diferente, base fora do esquema da 3.5.0, pacote repetido, de outra versão ou danificado, banco ocupado, abertura que mexe em dinheiro, no esquema ou faz backup); a volta do código quando a base real falha; disco cheio na troca (código misturado, mensagem com o `reverter.py` e nova execução apontando o backup); falha no backup ou no ensaio (inclusive disco cheio na segunda cópia do banco) sem deixar cópia do banco para trás, a tentativa morta antes da troca apagada pela execução seguinte e uma segunda instalação simultânea recusada; instalador morto na etapa 8 e a conferência final retomada; a lista da pasta de trabalho diferente da do commit; e os scripts rodando pela linha de comando a partir do pacote extraído.

Isso não comprova a publicação. Valem as conferências da seção 4, feitas na hospedagem.
