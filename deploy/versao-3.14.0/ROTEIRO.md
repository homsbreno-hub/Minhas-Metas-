# Roteiro de publicação da versão 3.14.0

Publica no PythonAnywhere a versão 3.14.0: **confetes e tela cheia de meta do mês batida** (#88, bloco B do Rei), pelo esboço aprovado e com as autorizações do dono de 28 e 29/12/2026. Nada desta versão foi publicado. Antes de qualquer passo na hospedagem falta a confirmação específica do dono (`AGENTS.md`, "Preservação de dados e regras").

A 3.14.0 **parte da 3.13.1 publicada** (merge `c0d5af5`, 29/12/2026, registrado em `deploy/versao-3.13.1/publicacao.json`). O Histórico (#76) não entra nesta versão.

- **O que muda:** quando a confirmação de um recebimento faz o recebido do mês alcançar a meta do mês (só dinheiro recebido; previsto nunca), o servidor responde com `celebrate` e o painel abre a tela cheia de conquista (recebido do mês, meta, frase do Rei e [Continuar]), com confetes (canvas-confetti 1.9.4) quando o movimento não está reduzido. Uma vez por meta e mês; com a meta do mês aumentada e batida de novo, comemora de novo. O aviso com "Desfazer" depois desse recebimento diz "Meta de <mês> batida." no lugar de "Faltam R$ 0,00 para fechar <mês>.".
- **Banco: só acréscimo, feito pelo uso do app.** Nenhuma tabela, coluna, índice, gatilho ou marca de esquema nova; nada muda em `data/access.sqlite3`, `data/owner-auth.json` nem `data/config.json`. A única escrita nova, autorizada pelo dono, é uma linha por meta e mês na tabela `meta` que já existe: `rei_celebrated:AAAA-MM:<meta em centavos>` (`INSERT OR IGNORE`), gravada só quando um recebimento bate a meta do mês. **O instalador não grava nada nos bancos** e a abertura da base também não: a primeira marca aparece no primeiro recebimento que bater uma meta do mês depois do Reload (dezembro, se já estiver batido antes do deploy, não comemora). O backup do instalador (passo 4) é de antes de qualquer marca e cobre a restauração.
- **Código:** a lista da 3.13.1 (46 arquivos) mais 4 novos (`NEW_FILES`): `rei_events.py`, `static/celebration.js`, `static/vendor/canvas-confetti-1.9.4.js` e `static/vendor/canvas-confetti-LICENSE.txt`; 50 no total, `LEFT_BEHIND` vazio. Mudam 7 da lista: `server.py`, `static/app.js`, `static/central.js`, `static/emotion.js`, `static/experience.css`, `static/experience.js` e `static/index.html`. Os três de `static/` novos são entregues só ao painel (nada novo para o visitante).
- **`mudancas_aprovadas.json`:** só as herdadas, iguais às da 3.13.1. O verificador compara `meta` só nas aberturas (onde a marca nunca aparece) e roda as sondas de gravação em cópias descartáveis; a explicação do arquivo registra a decisão do dono.
- **Reversão:** só do código. `reverter.py` devolve os 46 arquivos da 3.13.1 e remove os 4 novos (e a pasta `static/vendor`, vazia). As marcas `rei_celebrated:` já gravadas ficam em `meta` (a reversão não apaga dado) e a 3.13.1 não as lê.

## 1. Pré-requisitos

1. PR da 3.14.0 mesclado, com **CI verde** ("Testes" e "Homologação" com o rótulo `deploy`).
2. Janela de 15 minutos sem uso do painel. Anotar Recebido, Programado, a meta e o recebido do mês e "Esperando você".

## 2. Gerar o pacote (no computador)

```sh
git switch main && git pull
python3 deploy/versao-3.14.0/gerar_pacote.py --commit HEAD --commit-3131 c0d5af5 --saida dist
```

Conferir: `"arquivos": 50`, `"deixados_na_hospedagem": []`, `"alterados"` com os 7 alterados e os 4 novos acima. Rodar de novo gera o mesmo sha256. Guardar do mesmo commit `scripts/homologar.py` e `deploy/versao-3.14.0/mudancas_aprovadas.json`, com o sha256 de cada um.

## 3. Enviar, extrair e homologar (na hospedagem)

```sh
cd /home/Behoms/deploy-3.14.0
sha256sum minhas-metas-3.14.0-YYYYYYY.zip      # igual ao do passo 2
python3.13 -m zipfile -e minhas-metas-3.14.0-YYYYYYY.zip .
python3.13 scripts/homologar.py --dados /home/Behoms/metas/data --publicada /home/Behoms/metas --candidata /home/Behoms/deploy-3.14.0 \
  --mudancas-aprovadas scripts/mudancas_aprovadas.json; echo "saída: $?"
```

Precisa terminar em `RESULTADO: APROVADO` (saída 0).

## 4. Instalar, Reload e conferir

```sh
python3.13 scripts/instalar.py minhas-metas-3.14.0-YYYYYYY.zip
```

O instalador confere o código no ar (3.13.1), o esquema e o usuário 1 do acesso (só leitura), faz os backups (banco, código e acesso), ensaia numa cópia com acesso fictício e troca só os arquivos. Ele não grava nada nos bancos. O recibo traz `"arquivos_novos"` com os 4 novos e imprime o comando de volta. Depois, **Reload** na aba Web.

Conferir sem entrar: a página pública e `/entrar` respondem 200; a API sem sessão responde 401; `/celebration.js` e `/vendor/canvas-confetti-1.9.4.js` não são entregues ao visitante; `server.py`, `rei_events.py` e os arquivos de `static/` no ar com o sha256 do commit; nenhuma chave `rei_celebrated:` em `meta` logo depois do Reload (conferência só de leitura).

Conferir no aparelho do dono: entrar com e-mail e senha; os números anotados iguais. A comemoração só aparece no próximo recebimento que levar o recebido de um mês da meta para cima dela; não é preciso provocar uma. Registrar em `deploy/versao-3.14.0/publicacao.json`.

## 5. Voltar

O comando que o instalador imprime (`python3.13 /home/Behoms/backups/antes-3.14.0-<data>/scripts/reverter.py /home/Behoms/backups/antes-3.14.0-<data>`) e Reload. O código da 3.13.1 volta byte a byte e os 4 arquivos novos saem. Os bancos não mudam: as marcas `rei_celebrated:` gravadas até ali ficam em `meta`, sem efeito na 3.13.1. Voltar também os dados ao de antes da 3.14.0 só com decisão do dono, pelo backup do passo 4.
