# Roteiro de publicação da versão 3.11.0

Publica no PythonAnywhere a versão 3.11.0: **projetos na meta do mês a partir de janeiro de 2027** (#91, fatia A). Nada desta versão foi publicado. Antes de qualquer passo na hospedagem falta a confirmação específica do dono (`AGENTS.md`, "Preservação de dados e regras").

A 3.11.0 **parte da 3.10.1 publicada** (merge `721d32e`, 29/12/2026, registrado em `deploy/versao-3.10.1/publicacao.json`). As mudanças de tela da 3.10.1 (#89, valores formatados) já estão no ar e são a base.

- **Nenhum dado muda:** nem `data/metas.sqlite3` (sem migração), nem `data/access.sqlite3`, nem `data/owner-auth.json`, nem `data/config.json`.
- **Código:** a mesma lista de 45 arquivos da 3.10.1, que é a da 3.10.0 (`NEW_FILES` e `LEFT_BEHIND` vazios). Mudam 11 em relação à 3.10.1: `calculations.py`, `chat_rules.py`, `server.py` (regra do prompt da IA), `static/presentation.js`, `static/insights.js`, `static/app.js`, `static/monthly.js`, `static/general.js`, `static/experience.js`, `static/work.js` e `static/landing.html` (página pública sem a regra da meta do mês).
- **Reversão:** só do código. `reverter.py` devolve os 45 arquivos da 3.10.1.

## Decisões do dono que valem aqui (#91)

- Projetos e freelances contam na meta do mês a partir do **mês avaliado** 2027-01 (constante única `PROJETOS_NA_META_DO_MES_DESDE`). Salário nunca conta na mensal. A meta geral não muda.
- Meses anteriores a 2027-01 ficam idênticos, também abertos ou encerrados em janeiro. O retrato de uma meta encerrada (`monthly_closed:`) nunca é recalculado.
- O mês de cada valor segue o critério de sempre: recebido pela data do recebimento, programado pela data prevista. Um projeto trabalhado em dezembro e recebido ou previsto em janeiro conta em janeiro.
- Textos datados no painel e no chat: dezembro e antes com os textos de hoje; a partir de janeiro, "Meta do mês (projetos e freelances)".
- Média por trabalho, turnos que faltam e o recorde **não mudam** nesta versão (pergunta 13 da #91).

## Prazo

A 3.11.0 pode entrar depois de 01/01/2027 sem gravar nada errado: janeiro aberto é recalculado ao vivo. **Ela precisa estar no ar antes do encerramento de janeiro** (o "Encerrar meta" aparece a partir de 31/01/2027, e o retrato gravado não é corrigido depois). Se em 29/01/2027 ela não estiver publicada, avisar o dono para **não encerrar janeiro** até a publicação.

**Janela de reversão:** depois que janeiro for encerrado com a 3.11.0, o retrato dele já tem projetos; voltar para a 3.10.1 continua possível (ela só exibe o retrato), mas os números de janeiro ao vivo voltariam a ser só de freelances. Reverter depois disso só com decisão do dono.

## 1. Pré-requisitos

1. **3.10.1 publicada**, com o registro em `deploy/versao-3.10.1/publicacao.json` (commit `721d32ed1893782d6ed9dd1fb8281c542eefa46b`, pacote sha256 `e95bddc8…`) no commit da 3.11.0. Sem esse registro, o gerador para.
2. **PR da #91 (fatia A) mesclado**, com **CI verde** ("Testes" e "Homologação" com o rótulo `deploy`) no commit que vai ser publicado.
3. Pelo menos 10 MB livres e uma janela de 15 minutos sem uso do painel e sem contador aberto.
4. **Anotar os números de antes:** Recebido, Programado, quanto falta, a meta do mês e "Esperando você".

## 2. Gerar o pacote (no computador)

```sh
git switch main && git pull
python3 deploy/versao-3.11.0/gerar_pacote.py --commit HEAD --commit-3101 721d32e --saida dist
```

Confira na saída: `minhas-metas-3.11.0-<commit>.zip` e o `sha256`; `"arquivos": 45`; `"deixados_na_hospedagem": []`; `"versao_anterior"`: a 3.10.1, commit `721d32ed…`, 45 arquivos; `"alterados"`: os 11 arquivos acima. Rodar de novo gera o mesmo sha256. O pacote leva três scripts (`arquivos.py`, `instalar.py`, `reverter.py`) e o `manifest.json`; nenhum banco, configuração, senha, chave, teste ou `.github/`.

Guarde do **mesmo commit** `scripts/homologar.py` e `deploy/versao-3.11.0/mudancas_aprovadas.json`, com o sha256 de cada um: `git show <commit>:<arquivo> | shasum -a 256`.

## 3. Enviar, extrair e homologar (na hospedagem)

Na aba **Files**, crie `/home/Behoms/deploy-3.11.0/` e envie o `.zip`, depois `homologar.py` e `mudancas_aprovadas.json` em `scripts/`. No console **Bash**:

```sh
cd ~/deploy-3.11.0
sha256sum minhas-metas-3.11.0-YYYYYYY.zip      # igual ao do passo 2
python3.13 -m zipfile -e minhas-metas-3.11.0-YYYYYYY.zip .
sha256sum scripts/homologar.py scripts/mudancas_aprovadas.json   # iguais aos do computador
for DIA in 2026-12-28 2026-12-31 2027-01-01 2027-01-02; do
  python3.13 scripts/homologar.py --dados /home/Behoms/metas/data --publicada /home/Behoms/metas --candidata ~/deploy-3.11.0 \
    --mudancas-aprovadas scripts/mudancas_aprovadas.json --dia $DIA --hora 12:00; echo "saída $DIA: $?"
done
python3.13 scripts/homologar.py --dados /home/Behoms/metas/data --publicada /home/Behoms/metas --candidata ~/deploy-3.11.0 \
  --mudancas-aprovadas scripts/mudancas_aprovadas.json --dia 2026-12-31 --hora 23:59; echo "saída: $?"
```

Todas precisam terminar em `RESULTADO: APROVADO` (saída 0). Em dezembro, a mudança `91-projetos-na-meta-do-mes` ocorre 0 vez (salvo um ciclo de janeiro já planejado); em janeiro, só nos `monthly_*` do topo e dos ciclos de 2027-01, recontados pelo verificador. A linha "navegador (recálculo e Análises em Node)" precisa dizer "recálculo do Início igual ao servidor: sim". Se disser "SEM VERIFICAÇÃO, sem o Node", anote: a paridade do navegador ficou conferida só no CI.

## 4. Instalar, Reload e conferir

```sh
python3.13 scripts/instalar.py minhas-metas-3.11.0-YYYYYYY.zip
```

O instalador confere o código no ar (3.10.1), o esquema, o usuário 1 do acesso (só leitura), faz o backup do banco, do código e do acesso, ensaia numa cópia com acesso fictício e troca só os arquivos. Ele imprime o comando de volta. Depois, **Reload** na aba Web.

Conferir no aparelho do dono: entrar com e-mail e senha. Depois, conforme o mês do painel:

- **Em dezembro:** os números anotados iguais; o título "Meta de freelance · dezembro"; o chat respondendo "quanto falta?" com "Meta de dezembro (só freelances)".
- **Em janeiro:** Recebido e Programado da meta geral iguais aos anotados; a meta do mês passa a somar freelances e projetos de janeiro (recebidos pela data do recebimento, programados pela data prevista), então o recebido, o programado e quanto falta da meta do mês podem mudar, e isso é esperado; o título "Meta do mês (projetos e freelances)"; o chat respondendo "quanto falta?" com "Meta do mês (projetos e freelances) de ...". Salário continua fora da meta do mês. Não reverter só por essa diferença.

Registrar em `deploy/versao-3.11.0/publicacao.json`.

## 5. Voltar

O comando que o instalador imprime (`python3.13 /home/Behoms/backups/antes-3.11.0-<data>/scripts/reverter.py /home/Behoms/backups/antes-3.11.0-<data>`) e Reload. Os bancos não mudam. Ver a janela de reversão acima.
