# Roteiro de publicação da versão 3.10.1

A 3.10.1 traz a #89: os campos de valor em reais aparecem formatados (`20.000,00`) enquanto se digita. É só troca de arquivos de tela (JavaScript e HTML), sobre a 3.10.0 publicada (commit `fc55c8e`). Não há migração: `data/metas.sqlite3`, `data/access.sqlite3` e `data/owner-auth.json` não mudam. O usuário do dono já existe desde a 3.10.0: **não rode `criar_usuario_dono.py` de novo**. Antes de qualquer passo na hospedagem falta a confirmação específica do dono.

## 1. Pré-requisitos

1. **3.10.0 publicada e conferida**, com o registro em `deploy/versao-3.10.0/publicacao.json` (commit `fc55c8e47c675bdcb26d12123588cfc3ef98cb23`). Sem esse registro no commit, o gerador para.
2. **PR da #89 mesclado** (ou o commit aprovado), com **CI verde** ("Testes" e "Homologação" com o rótulo `deploy`).
3. **10 minutos sem uso do painel** e alguns MB livres na hospedagem.
4. **Anotar os números de antes:** Recebido, Programado, Recebido + programado, quanto falta, a meta do mês e "Esperando você".

## 2. Gerar o pacote (no computador)

```sh
git switch main && git pull
python3 deploy/versao-3.10.1/gerar_pacote.py --commit HEAD --commit-3100 fc55c8e --saida dist
```

Confira na saída: `minhas-metas-3.10.1-<commit>.zip` e o `sha256`; `"arquivos": 45`; `"deixados_na_hospedagem": []`; `"versao_anterior"`: a 3.10.0, commit `fc55c8e4…`, 45 arquivos; `"alterados"`: `static/analysis.js`, `static/app.js`, `static/assistant.js`, `static/central.js`, `static/general.js`, `static/index.html`, `static/monthly.js`, `static/presentation.js` e `static/work.js` (nenhum `.py`). Rodar de novo gera o mesmo sha256.

O pacote leva os 45 arquivos em `payload/`, três scripts em `scripts/` (`arquivos.py`, `instalar.py`, `reverter.py`) e o `manifest.json`. Os scripts de console do acesso continuam em `~/deploy-3.10.0/scripts/`, se um dia forem necessários. Guarde também, do **mesmo commit**, `scripts/homologar.py` e `deploy/versao-3.10.1/mudancas_aprovadas.json`, com o sha256 de cada um.

## 3. Enviar e extrair

Crie `/home/Behoms/deploy-3.10.1/` na aba **Files**, envie o `.zip` e, no console **Bash**:

```sh
cd ~/deploy-3.10.1
sha256sum minhas-metas-3.10.1-YYYYYYY.zip      # igual ao do passo 2
python3.13 -m zipfile -e minhas-metas-3.10.1-YYYYYYY.zip .
```

## 4. Na hospedagem

### a) Homologação

Envie `homologar.py` e `mudancas_aprovadas.json` para `~/deploy-3.10.1/scripts/` e rode:

```sh
cd ~/deploy-3.10.1
sha256sum scripts/homologar.py scripts/mudancas_aprovadas.json   # iguais aos do computador
python3.13 scripts/homologar.py --dados /home/Behoms/metas/data --publicada /home/Behoms/metas --candidata ~/deploy-3.10.1 \
  --mudancas-aprovadas scripts/mudancas_aprovadas.json 2>&1 | tee ~/homologacao-3.10.1.log
echo "saída: ${PIPESTATUS[0]}"
```

Só siga com `RESULTADO: APROVADO` e saída 0. Não há mudança nova declarada: todas as entradas aparecem como comportamento herdado da publicada. Se reprovar, não siga e copie a saída para quem cuida do código.

### b) Instalação

```sh
cd ~/deploy-3.10.1
python3.13 scripts/instalar.py minhas-metas-3.10.1-YYYYYYY.zip 2>&1 | tee ~/instalar-3.10.1.log
```

O instalador confere o pacote, que o código no ar é o da 3.10.0, o esquema da base e, **só lendo**, o acesso (só o usuário 1, ativo, com a senha de `owner-auth.json`, e as tabelas da 3.10.0). Faz o backup do banco e do código, ensaia numa cópia com acesso fictício, troca os arquivos e confere a base real e o acesso de novo. Não pede recibo do script do dono e não grava nada no acesso. Se parar com `O acesso não está como a 3.10.0 publicada o deixa`, nada mudou: **não rode script do acesso por conta própria**; avise quem cuida do código.

### c) Reload e conferência

Aba **Web** → **Reload**. Depois, no aparelho de sempre: entra como antes; os números são os anotados; num lançamento, digitar `20000` mostra `20.000` e, ao sair do campo, `20.000,00`; no celular abre o teclado numérico. Confira o log de erros (sem erro novo depois do Reload). Se algo falhar, reverta (seção 5) e Reload.

## 5. Como reverter

```sh
python3.13 /home/Behoms/backups/antes-3.10.1-AAAAMMDDTHHMMSSZ/scripts/reverter.py /home/Behoms/backups/antes-3.10.1-AAAAMMDDTHHMMSSZ
```

É o comando que o instalador mostra em "Para voltar". Os 9 arquivos de tela voltam ao conteúdo da 3.10.0; os bancos não mudam (`"esquema_igual_ao_de_antes": true`). Depois: Reload.

## 6. Depois de aceito

Guarde `~/deploy-3.10.1` e `/home/Behoms/backups/antes-3.10.1-...` até a próxima versão. Registre a publicação em `deploy/versao-3.10.1/publicacao.json` (sem números financeiros nem e-mail) e atualize `CHANGELOG.md` e o "Estado" do README.

## Ensaio automático (dados fictícios)

`tests/test_deploy_3101.py` monta a hospedagem 3.10.0 publicada (com o pacote 3.10.0 gerado do commit registrado, mesmo sha256 do publicado, e o usuário 1 fictício), instala a 3.10.1 sem rodar o script do dono, confere que nada muda nos bancos nem em `owner-auth.json`, reverte e reinstala, e que o instalador recusa um acesso fora do formato da 3.10.0 sem mudar nada. `tests/homologacao/ensaio.py` (CI) faz o mesmo caminho com o verificador.
