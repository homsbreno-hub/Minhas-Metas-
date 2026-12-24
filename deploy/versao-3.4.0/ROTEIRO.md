# Roteiro de publicação da versão 3.4.0

Este roteiro é para o dono da conta e para quem estiver operando junto com ele. Ele publica no PythonAnywhere tudo o que entrou na `main` depois da publicação de 20/11/2026 (veja `CHANGELOG.md` na raiz). Até agora, nada desta versão foi publicado.

Resumo: gerar o pacote no computador, enviar ao PythonAnywhere, rodar o instalador no console, fazer Reload e conferir. O instalador faz backup do banco e do código antes de qualquer troca. Se algo der errado, ele para sem deixar nada pela metade. Para voltar atrás, o reverter restaura só o código e não mexe no banco.

## Quem faz o quê

| Etapa | Quem |
|---|---|
| Aprovar a publicação e a landing nova | Dono |
| Gerar o pacote e conferir o sha256 | Quem opera (pode ser o dono) |
| Entrar no PythonAnywhere, enviar o pacote, rodar o console, fazer Reload | Dono, ou quem opera na sessão do dono, com ele acompanhando |
| Entrar no painel com a senha pessoal e conferir os números | Só o dono |

A senha do painel e a da conta PythonAnywhere não passam para ninguém, nem por mensagem nem por tela compartilhada gravada.

## 1. Pré-requisitos (antes do dia)

1. **Aprovação do dono** para publicar a 3.4.0. Em especial, para a landing nova (PR #38). A descrição do PR dizia que ela dependia da aprovação do dono e não devia ser publicada antes disso. Ela já está na `main`, então sai junto com esta versão.
2. **CI verde na `main`** no commit que vai ser publicado (aba Actions do GitHub, workflow "Testes").
3. **Conta PythonAnywhere ativa.** A conta gratuita precisa ser renovada todo mês. Confira em Account que ela não expira nos próximos dias.
4. **Espaço em disco.** O backup ocupa o tamanho do banco mais cerca de 1 MB de código. No console: `du -sh ~/metas/data/metas.sqlite3 ~`. O limite e o uso da conta aparecem na aba Files ou em Account.
5. **Um horário sem uso do painel**, de 15 a 20 minutos. As gravações ficam suspensas só durante a cópia do banco, poucos segundos numa base pequena. Um lançamento feito durante a instalação faz a conferência final acusar diferença (veja a seção 4). Se o painel estiver gravando na hora da cópia, o instalador para com "O banco está ocupado" sem mudar nada.
6. **Anotar os números de antes.** Com o painel aberto, tire uma captura de tela ou anote: Recebido, Programado, Recebido + programado, quanto falta, a meta do mês e a quantidade de itens em "Esperando você". Depois do Reload, eles têm de ser os mesmos.

## 2. Gerar o pacote (no computador, na pasta do repositório)

```sh
git switch main
git pull
python3 deploy/versao-3.4.0/gerar_pacote.py --commit main --saida dist
```

A saída mostra o nome do pacote (`minhas-metas-3.4.0-<commit>.zip`), o `sha256` e `"arquivos": 42`. O arquivo `dist/<pacote>.zip.sha256` guarda o mesmo valor. Rodar de novo no mesmo commit gera exatamente o mesmo sha256. A pasta `dist/` fica fora do Git.

O pacote leva só os 42 arquivos de código da lista no fim deste roteiro, os três scripts (`arquivos.py`, `instalar.py`, `reverter.py`) e um `manifest.json` com o sha256 de cada arquivo. Não leva banco, `config.json`, senha, chave, fotos, testes nem `.github/`.

## 3. No navegador do PythonAnywhere

1. Entre em pythonanywhere.com com a conta do dono.
2. Aba **Files**: crie a pasta `/home/Behoms/deploy-3.4.0` (campo "Enter new directory name"). Entre nela e use **Upload a file** para enviar o `.zip` gerado no passo 2. Não envie a pasta `dist` inteira nem outros arquivos.
3. Aba **Consoles**: abra um **Bash** novo. Se um console antigo responder com erro (já aconteceu HTTP 412), feche-o e abra outro.

## 4. Comandos no console

Troque `XXXXXXX` pelo trecho do commit que aparece no nome do pacote. Use `python3.13`, a mesma versão da aplicação web (aba Web, "Python version"). Assim o instalador confere o código e abre o banco com o mesmo Python do site.

```sh
cd ~/deploy-3.4.0
sha256sum minhas-metas-3.4.0-XXXXXXX.zip
```

O valor tem de ser igual ao `sha256` do passo 2. Se for diferente, pare e envie o arquivo de novo.

```sh
python3.13 -m zipfile -e minhas-metas-3.4.0-XXXXXXX.zip .
python3.13 scripts/instalar.py minhas-metas-3.4.0-XXXXXXX.zip
```

O instalador segue esta ordem e para na primeira falha:

1. Confere o pacote: só a lista esperada, o sha256 de cada arquivo, os próprios scripts e se os `.py` compilam no Python deste console (por isso `python3.13`).
2. Confere a pasta `/home/Behoms/metas`: `wsgi.py`, `config.json`, `data/metas.sqlite3`, `data/config.json`, `data/deployment.json` e `data/owner-auth.json`.
3. Confere se o código publicado é o registrado em 20/11/2026: os 33 arquivos e seus sha256, que correspondem ao commit `1b04026` do repositório.
4. Faz o backup do banco pela API de backup do SQLite, com as gravações suspensas só durante a cópia. O backup é conferido com `PRAGMA integrity_check` e com o resumo financeiro lido na mesma trava.
5. Faz o backup do código atual.
6. Ensaio: a aplicação nova sobe (pelo `wsgi.py`, como no Reload) sobre uma **cópia** do backup, roda a migração e precisa responder `/health`. Contagens, somas e o hash das tabelas financeiras têm de ficar iguais. A cópia é apagada no fim; só o backup fica.
7. Troca só os 42 arquivos do pacote e confere cada sha256.
8. A aplicação nova sobe uma vez sobre o banco real (a migração) e compara as tabelas financeiras com as de antes.

Tabelas financeiras conferidas: `ledger` (também por situação: recebido, a receber, agendado, cancelado), `entry_versions`, `job_dates`, `payment_checks`, `shifts`, `tickets`, `shift_settlements`, `ticket_cancellations` e `workplaces`.

**Resultado esperado:** uma linha JSON com `"status": "instalado_aguardando_reload"`, `"financeiro_igual": true`, `"integridade": "ok"` e `"arquivos_atualizados": 42`. Em seguida vêm os próximos passos e o caminho do backup, por exemplo `/home/Behoms/backups/antes-3.4.0-20261226T120000Z`. **Anote esse caminho.** Ele também fica em `recibo.json`, dentro da pasta do backup.

Se o instalador parar:

| Mensagem | O que fazer |
|---|---|
| `O código publicado não é o registrado na última publicação` | Alguém mudou arquivos direto na hospedagem depois de 20/11. Não siga. Mande a lista de arquivos para quem cuida do código. Só rode de novo com `--aceitar-divergencia` depois de confirmar que essas mudanças podem ser substituídas. O backup guarda todos esses arquivos. |
| `Conteúdo inválido no pacote` ou `O script ... não é o do pacote` | O envio corrompeu o arquivo ou a pasta já tinha outros arquivos. Apague `~/deploy-3.4.0`, envie de novo e extraia numa pasta vazia. |
| `não parece a pasta da aplicação` | Caminho errado. Confira na aba Web o "Source code" (esperado: `/home/Behoms/metas`). Use `--raiz <pasta>` se for outro. |
| `O banco está ocupado` | O painel estava gravando. Feche o painel nos aparelhos e rode de novo. Nada mudou. |
| `A aplicação nova não subiu sobre a cópia da base` ou `No ensaio, a migração mudou tabelas financeiras` | Nada mudou na aplicação. Guarde a pasta do backup e avise quem cuida do código. Não faça Reload. |
| `A aplicação nova não subiu sobre a base real` | O código anterior já foi restaurado e o site segue na versão anterior. Avise quem cuida do código. |
| `Instalação interrompida por erro do sistema` | Disco cheio ou permissão, por exemplo. Se algum arquivo já tinha sido trocado, o código anterior foi restaurado. Resolva a causa e rode de novo. |
| Status `instalado_conferir_divergencia` (saída 2) | O código foi instalado, mas as tabelas financeiras mudaram entre o backup e a conferência final. Como o ensaio não mudou nada, o mais provável é um lançamento feito durante a instalação. Compare `recibo.json` com o painel depois do Reload. Na dúvida, reverta (seção 7). |

## 5. Reload

Aba **Web** → botão verde **Reload behoms.pythonanywhere.com**. Antes do Reload, o site continua rodando a versão anterior, que já está carregada na memória.

## 6. Conferências depois do Reload

No console:

```sh
curl -s -o /dev/null -w '%{http_code}\n' https://behoms.pythonanywhere.com/           # 200: landing nova
curl -s -o /dev/null -w '%{http_code}\n' https://behoms.pythonanywhere.com/entrar     # 200: página de senha
curl -s -o /dev/null -w '%{http_code}\n' https://behoms.pythonanywhere.com/api/state  # 401: dados só com sessão
curl -s https://behoms.pythonanywhere.com/health                                     # {"status": "ok", ..., "owner_authenticated": false}
```

No navegador (só o dono):

1. **Página pública:** abra o endereço numa janela anônima. Aparece a landing nova, sem números pessoais.
2. **Login:** em `/entrar`, com a senha pessoal. Uma sessão já aberta deve continuar valendo. Se o site pedir a senha, entre de novo.
3. **Painel no computador:** os números anotados no passo 6 dos pré-requisitos têm de ser os mesmos. Confira também Registros e Análises.
4. **Painel no celular:** abra no telefone. Confira as abas e se nada cobre o total e o anel. O teste em iPhone físico ainda está pendente desde a revisão do celular.
5. **Chat:** pergunte "quanto falta?". A resposta tem de citar os mesmos números do painel. **Não confirme cartões de teste com dados reais.** Se um cartão aparecer, toque em Descartar.
6. **Metas:** a meta geral (prazo 31/12/2026) e a meta do mês aparecem como antes.
7. **Agenda:** os trabalhos futuros aparecem. Os que já tinham lançamento recebido ou cancelado aparecem concluídos ou cancelados (veja a seção 8).
8. **Log de erros:** aba Web → "Error log". Não deve haver erro novo depois do horário do Reload.

Se o painel não abrir, mostrar números diferentes ou o log tiver erros, reverta (seção 7).

## 7. Como reverter (só o código)

```sh
cd ~/deploy-3.4.0
python3.13 scripts/reverter.py /home/Behoms/backups/antes-3.4.0-AAAAMMDDTHHMMSSZ
```

Depois: aba Web → **Reload**.

- Os 31 arquivos que a instalação trocou voltam ao conteúdo de antes, conferido pelo sha256 gravado no backup. Os 11 arquivos novos da 3.4.0 são removidos.
- O reverter **não abre nem altera o banco.** Lançamentos feitos depois da instalação continuam lá. As tabelas e o índice criados pela migração ficam e não atrapalham a versão anterior. No ensaio com o código de 20/11 (commit `1b04026`), a versão anterior abriu o banco migrado e mostrou os mesmos totais.
- Se algum arquivo mudou depois da instalação, o reverter para e lista os arquivos. `--forcar` segue mesmo assim.
- Se o reverter parar no meio (disco cheio, por exemplo), o código fica misturado: não faça Reload, resolva a causa e rode o mesmo comando de novo.
- Restaurar o **banco** é outra decisão, só do dono, pelo procedimento de `HOSPEDAGEM.md` ("Backup e restauração"). Ela apaga o que foi lançado depois do backup. O backup do banco fica em `.../antes-3.4.0-.../metas.sqlite3`.

## 8. O que esperar na primeira abertura

- **Migração:** o instalador já subiu a aplicação nova uma vez sobre o banco. Ele criou o que faltava (por exemplo, o índice `action_events_entity`) e reconciliou a agenda. Por isso a primeira abertura depois do Reload tem a velocidade normal. Nenhum lançamento é criado, alterado ou apagado. Novas metas gerais ficam em `meta` só quando o dono criá-las.
- **Reconciliação da agenda:** uma agenda que ficou "confirmada" com o lançamento já recebido passa a concluída. Uma com o lançamento cancelado passa a cancelada. Cada correção fica no histórico (`action_events`, chave `reconcile:...`). O recibo mostra as contagens de `agenda` e `action_events` antes, no ensaio e depois.
- **Primeira abertura do dia no chat:** no primeiro acesso de cada dia (data de São Paulo), o chat grava uma saudação com botões de resposta rápida. Ela aparece por 10 horas e só uma vez por dia, mesmo em outro aparelho ou aba.
- **Landing e login:** `/` mostra a apresentação nova para quem não está logado. A senha fica em `/entrar`. O dono logado continua indo direto ao painel.
- **Fim da meta de 2026:** no último dia do prazo (31/12/2026), o painel oferece encerrar a meta e criar a próxima. Nada é encerrado automaticamente. Um valor que venceu em 2026 e não foi pago continua em "Esperando você", mas não entra no a receber da meta de 2027 (regra no README).

## 9. Depois de aceito

- Apague a pasta `~/deploy-3.4.0` (pacote e scripts extraídos). **Mantenha** `/home/Behoms/backups/antes-3.4.0-...` até a próxima versão. Ela tem dados privados: não baixe para compartilhar.
- Registre a publicação no repositório, no mesmo padrão das anteriores: `deploy/versao-3.4.0/publicacao.json` com data, nome e sha256 do pacote, commit, caminho do backup e resultados das conferências (sem números financeiros), e o "Estado" no README.
- Pendências que continuam depois da publicação: conferir em iPhone físico; conferir na hospedagem qual endereço chega em `REMOTE_ADDR` para o limite de tentativas de senha (issue #11, `HOSPEDAGEM.md`); conferir na aba Web se "Force HTTPS" está ativo.

## Arquivos do pacote (42)

Código Python (11): `wsgi.py`, `cloud_app.py`, `server.py`, `public_server.py`, `domain.py`, `operations.py`, `calculations.py`, `chat_rules.py`, `general_goals.py`, `monthly_goals.py`, `ai_agent.py`.

Interface (`static/`, 31): `analysis.js`, `app.js`, `assistant.js`, `central.js`, `cloud.css`, `cloud.js`, `display-mode.css`, `display-mode.js`, `emotion.js`, `entrar.html`, `experience.css`, `experience.js`, `general.js`, `index.html`, `insights.js`, `landing.css`, `landing.html`, `landing.js`, `lion-mark.webp`, `lion-real.png`, `login.js`, `monthly.js`, `presentation.js`, `public.css`, `public.js`, `style.css`, `tokens.css`, `work.js`, `demo/agenda.webp`, `demo/inicio.webp`, `demo/registros.webp`.

Novos em relação a 20/11 (11): `chat_rules.py`, `general_goals.py`, `monthly_goals.py`, `static/entrar.html`, `static/general.js`, `static/landing.js`, `static/lion-mark.webp`, `static/monthly.js` e as três imagens de `static/demo/`.

Ficam como estão na hospedagem, fora do pacote: `config.json`, `data/` (banco, configuração, `deployment.json`, senha, chave da IA, fotos, recursos, backups automáticos, `access.sqlite3`), `resources/`, `setup_cloud.py` e `configure_ai.py`.

A lista é a de `deploy/versao-3.4.0/arquivos.py`. O teste `tests/test_deploy_340.py` confere que ela cobre todos os módulos importados a partir de `wsgi.py` e todos os arquivos que o servidor entrega.

## Ensaio feito antes deste roteiro (24/12/2026, dados fictícios)

O ensaio usou uma árvore com o código publicado em 20/11 (commit `1b04026`, os 33 sha256 registrados) e uma base criada por esse mesmo código. O pacote foi gerado do commit da branch deste roteiro.

- O instalador rodou sem `--aceitar-divergencia`: `instalado_aguardando_reload`, financeiro igual, integridade ok, 42 arquivos e 33 no backup de código.
- A aplicação nova, chamada pelo `wsgi.py`: página pública 200, `/api/state` sem sessão 401, `/health` 200, login 200, painel 200 com os mesmos totais, abertura do dia 200 e chat 200.
- `reverter.py`: 31 arquivos restaurados e 11 removidos. Todos os arquivos ficaram idênticos ao commit `1b04026`, e a versão anterior abriu o banco migrado com os mesmos totais.

Isso não comprova a publicação. Valem as conferências da seção 6, feitas na hospedagem.
