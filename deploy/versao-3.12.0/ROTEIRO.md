# Roteiro de publicação da versão 3.12.0

Publica no PythonAnywhere a versão 3.12.0: **o chat vira o Rei** (#88, Rei 1, só o bloco A). Nada desta versão foi publicado. Antes de qualquer passo na hospedagem falta a confirmação específica do dono (`AGENTS.md`, "Preservação de dados e regras").

A 3.12.0 **parte da 3.11.0 publicada** (merge `ac92db0`, 29/12/2026, registrado em `deploy/versao-3.11.0/publicacao.json`). A regra da meta do mês com projetos desde janeiro de 2027 (#91) é da 3.11.0 e não muda aqui.

- **Nenhum dado muda:** nem `data/metas.sqlite3` (sem migração), nem `data/access.sqlite3`, nem `data/owner-auth.json`, nem `data/config.json`. O selo "1" fica só no navegador.
- **Código:** a mesma lista de 45 arquivos da 3.11.0, que é a da 3.10.0 (`NEW_FILES` e `LEFT_BEHIND` vazios). Mudam 11: `chat_rules.py`, `static/app.js`, `static/assistant.js`, `static/central.js`, `static/display-mode.js`, `static/experience.css`, `static/experience.js`, `static/index.html`, `static/landing.css`, `static/landing.html` e `static/tokens.css`.
- **Mudança de número exibido (aprovada na #88):** o bom dia, o "quanto falta?" (linha de incentivo) e o incentivo contam só o recebido; o previsto aparece à parte ("R$ Y a receber"). Nenhum total do servidor muda. O verificador não compara respostas do chat, então `mudancas_aprovadas.json` só repete as herdadas da 3.11.0, inclusive `meta.mensal_projetos_desde`, marcada "herdada" 3.11.0.
- **Reversão:** só do código. `reverter.py` devolve os 45 arquivos da 3.11.0.

## 1. Pré-requisitos

1. PR da #88 mesclado, com **CI verde** ("Testes" e "Homologação" com o rótulo `deploy`; `desktop-identical` com o rótulo `muda-computador`, porque o cabeçalho e o chat do computador mudam de propósito).
2. Janela de 15 minutos sem uso do painel. Anotar Recebido, Programado e "Esperando você".

## 2. Gerar o pacote (no computador)

```sh
git switch main && git pull
python3 deploy/versao-3.12.0/gerar_pacote.py --commit HEAD --commit-3110 ac92db0 --saida dist
```

Conferir: `"arquivos": 45`, `"deixados_na_hospedagem": []`, `"alterados"` com os 11 arquivos acima. Rodar de novo gera o mesmo sha256. Guardar do mesmo commit `scripts/homologar.py` e `deploy/versao-3.12.0/mudancas_aprovadas.json`, com o sha256 de cada um.

## 3. Enviar, extrair e homologar (na hospedagem)

```sh
cd ~/deploy-3.12.0
sha256sum minhas-metas-3.12.0-YYYYYYY.zip      # igual ao do passo 2
python3.13 -m zipfile -e minhas-metas-3.12.0-YYYYYYY.zip .
python3.13 scripts/homologar.py --dados /home/Behoms/metas/data --publicada /home/Behoms/metas --candidata ~/deploy-3.12.0 \
  --mudancas-aprovadas scripts/mudancas_aprovadas.json; echo "saída: $?"
```

Precisa terminar em `RESULTADO: APROVADO` (saída 0).

## 4. Instalar, Reload e conferir

```sh
python3.13 scripts/instalar.py minhas-metas-3.12.0-YYYYYYY.zip
```

O instalador confere o código no ar (3.11.0), o esquema e o usuário 1 do acesso (só leitura), faz os backups, ensaia numa cópia com acesso fictício e troca só os arquivos. Ele imprime o comando de volta. Depois, **Reload** na aba Web.

Conferir no aparelho do dono: entrar com e-mail e senha; os números anotados iguais; o botão "Rei" e o cabeçalho "Rei · parceiro de metas"; o bom dia do dia seguinte com "R$ X recebidos de R$ Y" e o previsto à parte. Registrar em `deploy/versao-3.12.0/publicacao.json`.

## 5. Voltar

O comando que o instalador imprime (`python3.13 /home/Behoms/backups/antes-3.12.0-<data>/scripts/reverter.py /home/Behoms/backups/antes-3.12.0-<data>`) e Reload. Os bancos não mudam.
