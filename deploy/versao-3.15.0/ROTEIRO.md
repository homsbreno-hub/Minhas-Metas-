# Roteiro de publicação da versão 3.15.0

Publica no PythonAnywhere a versão 3.15.0: **Rei 2** (#88): selo que conta o que o Rei pergunta, Rei em tempo real, bom dia com no máximo um lembrete, tela do mês não batido e Lembretes do Rei, pelo plano técnico da Rei 2 e com as decisões do dono D1 a D8. Nada desta versão foi publicado. Pela D8, o plano de deploy vai ao dono antes; antes de qualquer passo na hospedagem falta a confirmação específica do dono (`AGENTS.md`, "Preservação de dados e regras").

A 3.15.0 **parte da 3.14.0 publicada** (merge `81e1277`, 29/12/2026, registrado em `deploy/versao-3.14.0/publicacao.json`).

- **O que muda:** o selo do Rei mostra quantas perguntas esperam resposta; o painel acompanha em tempo real o que muda em outra aba ou aparelho (consulta leve de `/api/version` a cada 8 s); o bom dia traz no máximo um lembrete; do dia 1 ao 7, a tela do mês não batido (a partir do mês de janeiro de 2027, avaliada em fevereiro); "Lembretes do Rei" em Empresas e ajustes; o interpretador do chat entende respostas curtas, valores por extenso e "voltar"; o "Faltam" do aviso do Recebi e o "Próximo passo · mês" passam a meta menos recebido, com o a receber à parte (D5). Detalhes no `CHANGELOG.md`, seção 3.15.0.
- **Banco: só acréscimo em `meta`, feito pelo uso do app.** Nenhuma tabela, coluna, índice, gatilho ou marca de esquema nova; nada muda em `data/access.sqlite3`, `data/owner-auth.json` nem `data/config.json`. As escritas novas, autorizadas pelo dono (D2 e D3), são linhas na tabela `meta` que já existe: `rei_initiative:AAAA-MM-DD` (`INSERT OR IGNORE` no bom dia; depois, só o campo `seen_at`), `rei_missed_shown:AAAA-MM` (`INSERT OR IGNORE` ao fechar a tela do mês não batido) e `rei_reminders` (Lembretes do Rei). `chat_draft` e `chat_options` (controle temporário do chat) ganham campos. **O instalador não grava nada nos bancos** e a abertura da base também não: a primeira marca aparece no primeiro bom dia depois do Reload. O backup do instalador (passo 4) é de antes de qualquer marca e cobre a restauração.
- **Rascunho do chat em aberto no momento do deploy:** sem `asked_message_id`, ele é descartado com o aviso de sempre na próxima mensagem. Por isso, publicar à noite, sem conversa em andamento com o Rei.
- **Código:** a lista da 3.14.0 (50 arquivos) mais 7 novos (`NEW_FILES`): `rei_state.py`, `rei_messages.py`, `rei_initiatives.py`, `rei_language.py`, `static/rei-sync.js`, `static/rei-screens.js` e `static/rei-screens.css`; 57 no total, `LEFT_BEHIND` vazio. Mudam 14 da lista: `chat_rules.py`, `cloud_app.py`, `domain.py`, `rei_events.py`, `server.py`, `static/app.js`, `static/assistant.js`, `static/central.js`, `static/earnings.js`, `static/emotion.js`, `static/experience.css`, `static/general.js`, `static/index.html` e `static/monthly.js`. Os três de `static/` novos são entregues só ao painel (nada novo para o visitante).
- **`mudancas_aprovadas.json`:** só as herdadas, iguais às da 3.14.0. O verificador compara `meta` só nas aberturas (onde as marcas nunca aparecem) e roda as sondas de gravação em cópias descartáveis; a explicação do arquivo registra as decisões do dono.
- **Reversão:** só do código. `reverter.py` devolve os 50 arquivos da 3.14.0 e remove os 7 novos. As chaves `rei_initiative:`, `rei_missed_shown:` e `rei_reminders` já gravadas ficam em `meta` (a reversão não apaga dado) e a 3.14.0 não as lê.

## 1. Pré-requisitos

1. Plano de deploy conferido pelo dono (D8) e PR da 3.15.0 mesclado, com **CI verde** ("Testes" e "Homologação" com o rótulo `deploy`).
2. Janela de 15 minutos sem uso do painel, à noite, sem conversa em andamento com o Rei. Anotar Recebido, Programado, a meta e o recebido do mês e "Esperando você".

## 2. Gerar o pacote (no computador)

```sh
git switch main && git pull
python3 deploy/versao-3.15.0/gerar_pacote.py --commit HEAD --commit-314 81e1277 --saida dist
```

Conferir: `"arquivos": 57`, `"deixados_na_hospedagem": []`, `"alterados"` com os 14 alterados e os 7 novos acima. Rodar de novo gera o mesmo sha256. Guardar do mesmo commit `scripts/homologar.py` e `deploy/versao-3.15.0/mudancas_aprovadas.json`, com o sha256 de cada um.

## 3. Enviar, extrair e homologar (na hospedagem)

```sh
cd /home/Behoms/deploy-3.15.0
sha256sum minhas-metas-3.15.0-YYYYYYY.zip      # igual ao do passo 2
python3.13 -m zipfile -e minhas-metas-3.15.0-YYYYYYY.zip .
python3.13 scripts/homologar.py --dados /home/Behoms/metas/data --publicada /home/Behoms/metas --candidata /home/Behoms/deploy-3.15.0 \
  --mudancas-aprovadas scripts/mudancas_aprovadas.json; echo "saída: $?"
```

Precisa terminar em `RESULTADO: APROVADO` (saída 0).

## 4. Instalar, Reload e conferir

```sh
python3.13 scripts/instalar.py minhas-metas-3.15.0-YYYYYYY.zip
```

O instalador confere o código no ar (3.14.0), o esquema e o usuário 1 do acesso (só leitura), faz os backups (banco, código e acesso), ensaia numa cópia com acesso fictício e troca só os arquivos. Ele não grava nada nos bancos. O recibo traz `"arquivos_novos"` com os 7 novos e imprime o comando de volta. Depois, **Reload** na aba Web.

Conferir sem entrar: a página pública e `/entrar` respondem 200; a API sem sessão responde 401; `/rei-sync.js`, `/rei-screens.js` e `/rei-screens.css` não são entregues ao visitante; `server.py`, `domain.py`, os 4 módulos `rei_` novos e os arquivos de `static/` no ar com o sha256 do commit; nenhuma chave nova em `meta` desde o backup (`rei_initiative:`, `rei_missed_shown:` e `rei_reminders`; conferência só de leitura).

Conferir no aparelho do dono: entrar com e-mail e senha; os números anotados iguais; o selo do Rei e o bom dia do dia. A marca `rei_initiative:` do dia só aparece no primeiro bom dia depois do Reload; a tela do mês não batido só pode aparecer a partir de fevereiro de 2027, e não é preciso provocar uma. Registrar em `deploy/versao-3.15.0/publicacao.json`.

## 5. Voltar

O comando que o instalador imprime (`python3.13 /home/Behoms/backups/antes-3.15.0-<data>/scripts/reverter.py /home/Behoms/backups/antes-3.15.0-<data>`) e Reload. O código da 3.14.0 volta byte a byte e os 7 arquivos novos saem. Os bancos não mudam: as chaves `rei_` gravadas até ali ficam em `meta`, sem efeito na 3.14.0. Voltar também os dados ao de antes da 3.15.0 só com decisão do dono, pelo backup do passo 4.
