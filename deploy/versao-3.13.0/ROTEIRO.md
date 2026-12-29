# Roteiro de publicação da versão 3.13.0

Publica no PythonAnywhere a versão 3.13.0: **nova estética da área de quem usa** (#49, parte 1) e **nova landing** (#94). Nada desta versão foi publicado. Antes de qualquer passo na hospedagem falta a confirmação específica do dono (`AGENTS.md`, "Preservação de dados e regras").

A 3.13.0 **parte da 3.12.0 publicada** (merge `dca2de7`, 29/12/2026, registrado em `deploy/versao-3.12.0/publicacao.json`). O Rei 1 (#88) e a regra da meta do mês com projetos desde janeiro de 2027 (#91) não mudam aqui.

- **Nenhum dado muda:** nem `data/metas.sqlite3` (sem migração), nem `data/access.sqlite3`, nem `data/owner-auth.json`, nem `data/config.json`.
- **Código:** a lista de 45 arquivos da 3.12.0 mais `static/rei.webp` (`NEW_FILES`), 46 no total; `LEFT_BEHIND` vazio. Mudam 13: `cloud_app.py`, `server.py`, `static/analysis.js`, `static/demo/agenda.webp`, `static/demo/inicio.webp`, `static/demo/registros.webp`, `static/display-mode.css`, `static/display-mode.js`, `static/experience.js`, `static/general.js`, `static/landing.css`, `static/landing.html` e `static/tokens.css`. Novo: `static/rei.webp` (160x160, 3,6 KB, público em `/rei.webp`; o `lion-real.png` continua fechado para o visitante).
- **Sem mudança de número:** só acabamento, posição dos blocos do Início no computador, a página pública e textos ("cerca de", "uns N trabalhos na sua média de", "média de", "1 pendente"). Nenhum total do servidor muda. O verificador não compara esses textos, então `mudancas_aprovadas.json` só repete as herdadas da 3.12.0 (que já eram todas herdadas, inclusive `meta.mensal_projetos_desde`, da 3.11.0).
- **Reversão:** só do código. `reverter.py` devolve os 45 arquivos da 3.12.0 e remove o `static/rei.webp`.

## 1. Pré-requisitos

1. PR da #49 e da #94 mesclado, com **CI verde** ("Testes" e "Homologação" com o rótulo `deploy`; `desktop-identical` com o rótulo `muda-computador`, porque o Início e o acabamento do computador mudam de propósito).
2. Janela de 15 minutos sem uso do painel. Anotar Recebido, Programado e "Esperando você".

## 2. Gerar o pacote (no computador)

```sh
git switch main && git pull
python3 deploy/versao-3.13.0/gerar_pacote.py --commit HEAD --commit-3120 dca2de7 --saida dist
```

Conferir: `"arquivos": 46`, `"deixados_na_hospedagem": []`, `"alterados"` com os 13 arquivos acima mais `static/rei.webp` (o gerador lista o novo junto). Rodar de novo gera o mesmo sha256. Guardar do mesmo commit `scripts/homologar.py` e `deploy/versao-3.13.0/mudancas_aprovadas.json`, com o sha256 de cada um.

## 3. Enviar, extrair e homologar (na hospedagem)

```sh
cd /home/Behoms/deploy-3.13.0
sha256sum minhas-metas-3.13.0-YYYYYYY.zip      # igual ao do passo 2
python3.13 -m zipfile -e minhas-metas-3.13.0-YYYYYYY.zip .
python3.13 scripts/homologar.py --dados /home/Behoms/metas/data --publicada /home/Behoms/metas --candidata /home/Behoms/deploy-3.13.0 \
  --mudancas-aprovadas scripts/mudancas_aprovadas.json; echo "saída: $?"
```

Precisa terminar em `RESULTADO: APROVADO` (saída 0).

## 4. Instalar, Reload e conferir

```sh
python3.13 scripts/instalar.py minhas-metas-3.13.0-YYYYYYY.zip
```

O instalador confere o código no ar (3.12.0) e que `static/rei.webp` ainda não existe, o esquema e o usuário 1 do acesso (só leitura), faz os backups, ensaia numa cópia com acesso fictício e troca só os arquivos (grava o `static/rei.webp` novo). O recibo traz `"arquivos_novos": ["static/rei.webp"]`. Ele imprime o comando de volta. Depois, **Reload** na aba Web.

Conferir sem entrar: a página pública responde 200 com "Sua renda inteira." e "Sua meta à vista." no título (no HTML, a segunda frase vem dentro de `<em>`); `/rei.webp` responde 200 (`image/webp`); `/lion-real.png` continua fechado para o visitante; `/entrar` responde 200; a API sem sessão responde 401.

Conferir no aparelho do dono: entrar com e-mail e senha; os números anotados iguais; no computador, o Início sem vão (meta do mês embaixo do herói, meta geral fechando a coluna da direita e os três números logo abaixo); no celular, "1 pendente" no singular quando houver um só. Registrar em `deploy/versao-3.13.0/publicacao.json`.

## 5. Voltar

O comando que o instalador imprime (`python3.13 /home/Behoms/backups/antes-3.13.0-<data>/scripts/reverter.py /home/Behoms/backups/antes-3.13.0-<data>`) e Reload. Os bancos não mudam; `static/rei.webp` sai e a página pública da 3.12.0 volta (ela não usa esse arquivo).
