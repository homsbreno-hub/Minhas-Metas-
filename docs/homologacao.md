# Homologação antes do deploy

Nenhuma versão vai para a produção sem passar pela homologação (issue #55). Ela tem duas partes:

1. **No CI**, em todo PR e na `main` (workflow "Homologação"): testes de navegador, base fictícia com a forma dos dados do dono, regras de negócio e ensaio de instalação com reversão.
2. **Na hospedagem**, antes do instalador: o verificador `scripts/homologar.py` roda a versão candidata e a publicada sobre uma cópia do banco real. A cópia nunca sai da hospedagem e a saída não mostra nenhum valor.

Os dois usam o mesmo verificador. Se qualquer um reprovar, **não instale**.

## 1. No CI

O workflow `.github/workflows/homologacao.yml` tem três partes:

- **Navegador.** Cada arquivo de `tests/browser/*.cjs` roda num job próprio, com WebKit e Chromium, no celular e no computador (as larguras estão em cada teste). Um teste que falha é repetido uma vez antes de reprovar. `desktop-identical.cjs` compara o computador com a base do PR: uma mudança feita para o celular não pode alterar o computador. Quando o dono pede mudança no computador, o PR leva o rótulo `muda-computador` e essa comparação não se aplica. No runner Linux, o Chromium é o do Playwright (`tests/browser/ci/chromium.cjs`) e a fonte sem serifa é a Liberation Sans, com as medidas da Arial e cerca de 2,5% mais estreita que a SF. A SF, fonte do sistema da Apple usada no iPhone e no Mac do dono, não existe no Linux. Por isso, os testes de navegador rodados no Mac continuam sendo a conferência com a fonte do aparelho.
- **Regras e instalação.** Primeiro rodam os testes do verificador (`tests/test_homologar.py`). Depois, `tests/homologacao/ensaio.py`:
  1. cria a base fictícia do dono (`tests/homologacao/base_dono.py`) com o código da versão publicada (o commit de `deploy/versao-x/publicacao.json` mais recente);
  2. roda o verificador, publicada x candidata, com o painel em ontem, hoje e amanhã;
  3. gera o pacote da próxima versão (`deploy/versao-y/` sem publicação) e o instala numa hospedagem fictícia. Antes disso, o verificador roda como na hospedagem, com o pacote extraído. Depois da instalação, a versão nova precisa responder `/health`. Por fim, a reversão devolve o código da publicada, que volta a responder, com tabelas financeiras, turno aberto e esquema iguais aos de antes.
- **Homologação.** É o resultado único: aprovado só com tudo verde.

Para rodar no computador: `python3 tests/homologacao/ensaio.py` (precisa do histórico do Git) e os testes de navegador como em `docs/revisor.md`.

## 2. Na hospedagem, antes do instalador

Rode depois de extrair o pacote e **antes** do `scripts/instalar.py` (`ROTEIRO.md` da versão, seção 3). O instalador continua fazendo o backup dele. O verificador não usa esse backup: ele faz uma cópia própria do banco.

1. Envie `scripts/homologar.py`, do **mesmo commit do pacote**, para a pasta `scripts/` do pacote extraído (aba **Files**, por exemplo `/home/Behoms/deploy-3.6.0/scripts/`). Confira o sha256 com o do computador: `git show <commit>:scripts/homologar.py | shasum -a 256`.
2. No console Bash, com o mesmo Python da aplicação:

```sh
cd ~/deploy-3.6.0
sha256sum scripts/homologar.py                         # igual ao do computador
python3.13 scripts/homologar.py --dados /home/Behoms/metas/data --publicada /home/Behoms/metas --candidata ~/deploy-3.6.0
echo "saída: $?"                                       # 0 = aprovado; 1 = reprovado
```

O que ele faz:

- copia o banco pela API de backup do SQLite, com a origem aberta **só para leitura**, para uma pasta temporária própria (permissão 0700);
- copia só o código (`*.py` e `static/`) das duas versões e uma configuração. A senha do painel, a chave da IA e as fotos não são copiadas. A aplicação sobe sem rede e sem IA, pela `wsgi.py` de cada versão, como no Reload;
- sobe a publicada, depois a candidata sobre a **mesma** cópia e depois a publicada de novo (reversão). Cada sonda (tentar o turno de um trabalho, encerrar o turno aberto) usa outra cópia, descartável;
- **apaga a cópia no fim**, inclusive em erro, Ctrl+C ou console fechado. A última linha antes do resultado diz "Cópia de trabalho apagada.".

Opções: `--dia AAAA-MM-DD` e `--hora HH:MM` fixam o relógio do painel (o padrão é agora, em São Paulo). `--trabalho <pasta>` escolhe onde criar a cópia temporária (o padrão é `/tmp`).

## 3. Como ler o resultado

A saída tem uma linha por regra, `[OK]` ou `[REPROVADA]`, com contagens. Ela **nunca** mostra valores, nomes de clientes, textos de lançamentos ou mensagens de erro da aplicação. Por isso pode ser copiada para quem cuida do código.

| Regra | O que confere |
|---|---|
| `integridade` | `PRAGMA integrity_check` e chaves estrangeiras em cada leitura; as três aberturas sobem e respondem `/health` |
| `totais` | Recebido, programado, a receber, quanto falta, meta do mês, meta geral e "Esperando você": iguais na publicada, na candidata e na reversão |
| `lancamentos` | Nenhum lançamento muda de valor, data prevista, forma, tipo, situação, data de recebimento ou dia do trabalho, nem aparece ou some. As tabelas financeiras ficam idênticas |
| `agenda` | Cada trabalho fica com a mesma situação e o mesmo vínculo nas duas versões |
| `regra_45` | Trabalho de valor fixo não tem turno: o servidor recusa o turno pela agenda e a tela recebe a forma do trabalho (`pay_mode`). Trabalho por hora tem turno no dia do painel. A forma esperada é decidida pelos dados: condições gravadas do lançamento ou, sem elas, a forma do cliente quando o lançamento nasceu |
| `turnos_abertos` | Cada turno aberto continua igual (vínculo e comandas). A candidata consegue encerrá-lo sem mudar o valor, a data prevista, a forma ou o tipo do lançamento reaproveitado, e sem duplicar o lançamento |

- **`RESULTADO: APROVADO`** (saída 0): siga para o instalador.
- **`RESULTADO: REPROVADO (...)`** (saída 1): **não instale**. Copie a saída inteira para quem cuida do código; ela não tem dados privados. Uma regra reprovada é um erro da candidata, ou da base, a corrigir antes do deploy.
- **`Homologação interrompida: ...`**: o verificador não chegou a comparar, por exemplo por uma pasta errada. Nada foi instalado e a cópia foi apagada. Corrija o comando e rode de novo.

Na `main` de 24/12/2026, sem o PR #47, a regra `regra_45` reprova: o código no ar oferece turno para trabalho de valor fixo. Esse é o erro da #45 que está na produção. A regra passa a aprovar quando o #47 entrar.

## 4. Depois

Não fica nada para apagar: a cópia some no fim de cada execução. Se a linha "Cópia de trabalho NÃO apagada" aparecer, apague a pasta `homologar-*` em `/tmp` (ou na pasta de `--trabalho`); ela tem dados privados. `scripts/homologar.py` sai junto com `~/deploy-<versão>` quando essa pasta for apagada, no fim do roteiro da versão.
