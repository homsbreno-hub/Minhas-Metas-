# Roteiro de publicação da versão 3.16.0

Publica no PythonAnywhere a versão 3.16.0: **Rei 3**, pelo plano técnico da Rei 3 e com as decisões do dono D1 a D13 (30/12/2026) e D14 (31/12/2026): cadastro de freelance, projeto e salário pelo Rei, nomes que o Rei conhece, pagamentos do dia às 9h, 13h e 19h, Visão atual, local sem trabalho recente com [Não sugerir mais esse local], recorde do mês e o resto do que a D11 manteve. Nada desta versão foi publicado. A D15 e a D16 ficam para a 3.16.1 (divisão da entrega, decisão do dono de 31/12/2026). O deploy foi antecipado pelo dono para a noite de 31/12/2026 e, antes de qualquer passo na hospedagem, falta a confirmação específica do dono (`AGENTS.md`, "Preservação de dados e regras").

A 3.16.0 **parte da 3.15.0 publicada** (merge `dd89b60`, 30/12/2026, registrado em `deploy/versao-3.15.0/publicacao.json`).

- **O que muda:** detalhes no `CHANGELOG.md`, seção 3.16.0.
- **Banco: só acréscimo, feito pelo uso do app.** Nenhuma tabela, coluna, índice, gatilho ou marca de esquema nova; nada muda em `data/access.sqlite3`, `data/owner-auth.json` nem `data/config.json`. As escritas novas, autorizadas pelo dono (D1 e D13), são linhas na tabela `meta` que já existe: `rei_payday:base:AAAA-MM-DD:HH` (`INSERT OR IGNORE` pelo `/api/rei-payday` ou pelo `/api/day-open` a partir das 19h; depois, só o campo `seen_at`), `rei_alias:base:`, `salary_source:base:`, `rei_record:base:AAAA-MM`, `created_workplace_card:base:` e `rei_place_off:base:`. Remover grava `removed_at`, nunca DELETE. A `rei_initiative:` da Rei 2 ganha o campo `place_key` só na criação. Nas tabelas que já existem, também só pelo uso: proposta do tipo `workplace`, linha de `workplaces` e de `client_agreements` no Confirmar do cadastro pelo Rei e as entidades `workplace_new` e `salary_new` em `action_events` (o Desfazer de 10 s do cadastro apaga a empresa e o acordo que aquele cartão acabou de criar, se nada os usa: exceção autorizada na D1). **O instalador não grava nada nos bancos** e a abertura da base também não: nada disso é gravado em GET. O backup do instalador (passo 4) é de antes de qualquer marca e cobre a restauração.
- **Rascunho do chat em aberto no momento do deploy:** conferido no ensaio (`ENSAIO.md`, seção 5): a 3.16.0 retoma o rascunho deixado pela 3.15.0 (a resposta seguinte continua a pergunta e o cartão sai igual ao da 3.15.0); parado há mais de 30 minutos, vira o aviso "ficou pela metade" com [Terminar] e [Descartar]; de outro dia, é descartado com o aviso de sempre. Mesmo assim, publicar à noite, sem conversa em andamento com o Rei.
- **Pagamentos do dia:** depois das 19h, o primeiro acesso do dia mostra o bom dia e, logo depois, a mensagem dos pagamentos de hoje (D7). Publicar à noite não muda isso: a marca `rei_payday:` só aparece se o dono abrir o painel e houver pagamento "a receber" com data de hoje que já era "a receber" às 19h (D14: o lançado depois das 19h fica para o bom dia seguinte).
- **Código:** a lista da 3.15.0 (57 arquivos) mais 4 novos (`NEW_FILES`): `rei_cadastro.py`, `rei_names.py`, `rei_habits.py` e `rei_voice.py`; 61 no total, `LEFT_BEHIND` vazio, nenhum arquivo novo em `static/`. Mudam 21 da lista: `chat_rules.py`, `domain.py`, `operations.py`, `rei_events.py`, `rei_initiatives.py`, `rei_messages.py`, `rei_state.py`, `server.py`, `static/app.js`, `static/assistant.js`, `static/celebration.js`, `static/display-mode.css`, `static/emotion.js`, `static/experience.js`, `static/index.html`, `static/landing.html`, `static/presentation.js`, `static/rei-screens.css`, `static/rei-screens.js`, `static/rei-sync.js` e `static/style.css`. A página pública (`static/landing.html`) só troca os rótulos do cartão de exemplo ([Corrigir] e [Descartar], como no app).
- **`mudancas_aprovadas.json`:** só as 23 herdadas, iguais às da 3.15.0. O verificador compara `meta` só nas aberturas (onde as marcas nunca aparecem) e roda as sondas de gravação em cópias descartáveis; a explicação do arquivo registra as decisões do dono.
- **Reversão:** só do código. `reverter.py` devolve os 57 arquivos da 3.15.0 e remove os 4 novos. As chaves novas já gravadas ficam em `meta` (a reversão não apaga dado) e a 3.15.0 não as lê; empresas e acordos cadastrados pelo Rei são linhas comuns, que a 3.15.0 mostra como as outras.

## 1. Pré-requisitos

1. Confirmação do dono para o deploy e PR da 3.16.0 mesclado, com **CI verde** ("Testes" e "Homologação" com o rótulo `deploy`).
2. Janela de 15 minutos sem uso do painel, à noite, sem conversa em andamento com o Rei. Anotar Recebido, Programado, a meta e o recebido do mês e "Esperando você".

## 2. Gerar o pacote (no computador)

```sh
git switch main && git pull
python3 deploy/versao-3.16.0/gerar_pacote.py --commit HEAD --commit-315 dd89b60 --saida dist
```

Conferir: `"arquivos": 61`, `"deixados_na_hospedagem": []`, `"alterados"` com os 21 alterados e os 4 novos acima. Rodar de novo gera o mesmo sha256. Guardar do mesmo commit `scripts/homologar.py` e `deploy/versao-3.16.0/mudancas_aprovadas.json`, com o sha256 de cada um.

## 3. Enviar, extrair e homologar (na hospedagem)

```sh
cd /home/Behoms/deploy-3.16.0
sha256sum minhas-metas-3.16.0-YYYYYYY.zip      # igual ao do passo 2
python3.13 -m zipfile -e minhas-metas-3.16.0-YYYYYYY.zip .
python3.13 scripts/homologar.py --dados /home/Behoms/metas/data --publicada /home/Behoms/metas --candidata /home/Behoms/deploy-3.16.0 \
  --mudancas-aprovadas scripts/mudancas_aprovadas.json; echo "saída: $?"
```

Precisa terminar em `RESULTADO: APROVADO` (saída 0).

## 4. Instalar, Reload e conferir

```sh
python3.13 scripts/instalar.py minhas-metas-3.16.0-YYYYYYY.zip
```

O instalador confere o código no ar (3.15.0), o esquema e o usuário 1 do acesso (só leitura), faz os backups (banco, código e acesso), ensaia numa cópia com acesso fictício e troca só os arquivos. Ele não grava nada nos bancos. O recibo traz `"arquivos_novos"` com os 4 novos e imprime o comando de volta. Depois, **Reload** na aba Web.

Conferir sem entrar: a página pública e `/entrar` respondem 200; a API sem sessão responde 401; `/rei-sync.js`, `/rei-screens.js` e `/rei-screens.css` continuam não entregues ao visitante; `server.py`, `domain.py`, `chat_rules.py`, os 4 módulos `rei_` novos e os arquivos de `static/` no ar com o sha256 do commit; nenhuma chave nova em `meta` desde o backup (`rei_payday:`, `rei_alias:`, `salary_source:`, `rei_record:`, `created_workplace_card:` e `rei_place_off:`; conferência só de leitura).

Conferir no aparelho do dono: entrar com e-mail e senha; os números anotados iguais; o selo do Rei e o bom dia do dia; Empresas e ajustes com "Nomes que o Rei conhece" e "Lembretes do Rei". Nenhuma marca nova é provocada para conferir: elas só aparecem pelo uso do app. Registrar em `deploy/versao-3.16.0/publicacao.json`.

## 5. Voltar

O comando que o instalador imprime (`python3.13 /home/Behoms/backups/antes-3.16.0-<data>/scripts/reverter.py /home/Behoms/backups/antes-3.16.0-<data>`) e Reload. O código da 3.15.0 volta byte a byte e os 4 arquivos novos saem. Os bancos não mudam: o que a 3.16.0 gravou até ali fica, sem efeito na 3.15.0. Voltar também os dados ao de antes da 3.16.0 só com decisão do dono, pelo backup do passo 4 (o ensaio dessa restauração está em `ENSAIO.md`).
