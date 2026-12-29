# Roteiro de publicação da versão 3.13.1

Publica no PythonAnywhere a versão 3.13.1: **ajustes da landing pedidos pelo dono em 29/12/2026** (#94), com prioridade antes do Histórico. Nada desta versão foi publicado. Antes de qualquer passo na hospedagem falta a confirmação específica do dono (`AGENTS.md`, "Preservação de dados e regras").

A 3.13.1 **parte da 3.13.0 publicada** (merge `ddd210e`, 29/12/2026, registrado em `deploy/versao-3.13.0/publicacao.json`). O resto da landing e da área de quem usa não muda.

- **O que muda:** a primeira dobra da página pública cabe em uma tela (cabeçalho, título, texto, botão, "Gratuito na fase de testes" e o notebook inteiro, sem a seção seguinte começar no meio do aparelho); o painel de demonstração passa a ser desenhado num notebook no estilo MacBook (bordas pretas finas, entalhe da câmera no centro do topo da tela, base de alumínio com o recorte central), só com HTML e CSS; o leão da marca fica sem o anel dourado na página pública (cabeçalho, rodapé e `/entrar`) e no cabeçalho da área de quem usa.
- **Nenhum dado muda:** nem `data/metas.sqlite3` (sem migração), nem `data/access.sqlite3`, nem `data/owner-auth.json`, nem `data/config.json`.
- **Código:** a mesma lista de 46 arquivos da 3.13.0; `NEW_FILES` e `LEFT_BEHIND` vazios. Mudam 3: `static/display-mode.css`, `static/landing.css` e `static/landing.html`. Nenhum `.py`.
- **Sem mudança de número nem de texto do painel.** `mudancas_aprovadas.json` só repete as herdadas da 3.13.0 (que já eram todas herdadas, inclusive `meta.mensal_projetos_desde`, da 3.11.0).
- **Reversão:** só do código. `reverter.py` devolve os 46 arquivos da 3.13.0.

## 1. Pré-requisitos

1. PR da 3.13.1 mesclado, com **CI verde** ("Testes" e "Homologação" com o rótulo `deploy`; `desktop-identical` com o rótulo `muda-computador`, porque o leão do cabeçalho do computador perde o anel de propósito).
2. Janela de 15 minutos sem uso do painel. Anotar Recebido, Programado e "Esperando você".

## 2. Gerar o pacote (no computador)

```sh
git switch main && git pull
python3 deploy/versao-3.13.1/gerar_pacote.py --commit HEAD --commit-3130 ddd210e --saida dist
```

Conferir: `"arquivos": 46`, `"deixados_na_hospedagem": []`, `"alterados"` com os 3 arquivos acima. Rodar de novo gera o mesmo sha256. Guardar do mesmo commit `scripts/homologar.py` e `deploy/versao-3.13.1/mudancas_aprovadas.json`, com o sha256 de cada um.

## 3. Enviar, extrair e homologar (na hospedagem)

```sh
cd /home/Behoms/deploy-3.13.1
sha256sum minhas-metas-3.13.1-YYYYYYY.zip      # igual ao do passo 2
python3.13 -m zipfile -e minhas-metas-3.13.1-YYYYYYY.zip .
python3.13 scripts/homologar.py --dados /home/Behoms/metas/data --publicada /home/Behoms/metas --candidata /home/Behoms/deploy-3.13.1 \
  --mudancas-aprovadas scripts/mudancas_aprovadas.json; echo "saída: $?"
```

Precisa terminar em `RESULTADO: APROVADO` (saída 0).

## 4. Instalar, Reload e conferir

```sh
python3.13 scripts/instalar.py minhas-metas-3.13.1-YYYYYYY.zip
```

O instalador confere o código no ar (3.13.0), o esquema e o usuário 1 do acesso (só leitura), faz os backups, ensaia numa cópia com acesso fictício e troca só os arquivos. O recibo traz `"arquivos_novos": []`. Ele imprime o comando de volta. Depois, **Reload** na aba Web.

Conferir sem entrar: a página pública responde 200 com "Sua renda inteira." no título e o notebook (`class="laptop"`, com `laptop-notch`) no HTML; `/rei.webp` responde 200 (`image/webp`); `/lion-real.png` continua fechado para o visitante; `/entrar` responde 200; a API sem sessão responde 401; `landing.css`, `landing.html` e `display-mode.css` no ar com o sha256 do commit.

Conferir no aparelho do dono: a página pública no computador e no celular, com a primeira dobra em uma tela e o notebook inteiro antes da rolagem; o leão sem o anel dourado na página pública e no cabeçalho do painel; entrar com e-mail e senha; os números anotados iguais. Registrar em `deploy/versao-3.13.1/publicacao.json`.

## 5. Voltar

O comando que o instalador imprime (`python3.13 /home/Behoms/backups/antes-3.13.1-<data>/scripts/reverter.py /home/Behoms/backups/antes-3.13.1-<data>`) e Reload. Os bancos não mudam; a landing e o leão da 3.13.0 voltam.
