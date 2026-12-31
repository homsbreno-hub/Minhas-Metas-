# Ensaio local da 3.16.0 (31/12/2026, refeito depois da sexta revisão)

Ensaio feito no computador, na branch `feat/rei3`, só com a base fictícia do dono (`tests/homologacao/base_dono.py`, criada pelo código da 3.5.0, `4caafd9`). Nenhum acesso à hospedagem, nenhum dado real. **Nada foi publicado.** `<ensaio>` é uma pasta temporária de trabalho, fora do repositório.

Código ensaiado: commit `68b3c0f`, com a D14 (`d88263e`) e as correções da quarta, da quinta e da sexta revisão (rodadas 1, 2 e 3 da correção). O ensaio anterior, sobre `2e26d0d`, ficou para trás: a sexta revisão mudou só `chat_rules.py` (e testes e documentos) depois dele. Sobre `68b3c0f` foram refeitos o pacote (seção 2), as três homologações (seção 3) e o ensaio do CI (regras e instalação, com instalar, reverter e reinstalar). A instalação manual com a restauração do banco (seção 4) é a de `2e26d0d`: `instalar.py`, `reverter.py` e os bancos não mudaram desde então. Depois de `68b3c0f`, a branch só ganha o commit deste arquivo (fora do pacote). Qualquer commit de código novo pede um ensaio novo.

## 1. Versão publicada e base fictícia

```sh
# código da 3.15.0 publicada, tirado do Git (versao_publicada.extract)
python3 -c "import sys; sys.path.insert(0,'tests/homologacao'); import versao_publicada as v; v.extract('dd89b60031b37312405fed8b734e2bec5037a281', '<ensaio>/publicada')"
# base fictícia do dono ("hoje" em 24/12/2026) e uma segunda com "hoje" em 05/01/2027, o dia do deploy
python3 tests/homologacao/base_dono.py --codigo <ensaio>/codigo-da-base --dados <ensaio>/base-dono
python3 tests/homologacao/base_dono.py --codigo <ensaio>/codigo-da-base --dados <ensaio>/base-dono-0501 --hoje 2027-01-05
```

Resultado: publicada com 59 arquivos de código; cada base com 16 lançamentos, 9 trabalhos na agenda e 6 clientes.

## 2. Pacote gerado duas vezes

```sh
python3 deploy/versao-3.16.0/gerar_pacote.py --commit HEAD --commit-315 dd89b60 --saida <ensaio>/dist1
python3 deploy/versao-3.16.0/gerar_pacote.py --commit HEAD --commit-315 dd89b60 --saida <ensaio>/dist2
cmp <ensaio>/dist1/*.zip <ensaio>/dist2/*.zip
```

| | |
| --- | --- |
| Pacote | `minhas-metas-3.16.0-68b3c0f.zip` |
| sha256 (as duas vezes) | `d9bb188a068df8adb5b37654d04b4dd47930028703cbf32730c9fce38ceec492` |
| `cmp` | idênticos byte a byte |
| Arquivos | 61; `deixados_na_hospedagem` vazio |
| Alterados | 25: os 21 da lista da 3.15.0 do `ROTEIRO.md` e os 4 novos (`rei_cadastro.py`, `rei_names.py`, `rei_habits.py`, `rei_voice.py`) |
| Versão anterior | 3.15.0, commit `dd89b60`, 57 arquivos |
| `scripts/homologar.py` | sha256 `0b87d193…` (o mesmo da homologação da 3.15.0) |
| `mudancas_aprovadas.json` | sha256 `980ca4e3…` (a explicação passou a citar a D14), versão 3.16.0, 23 entradas, todas herdadas |

## 3. Homologação (publicada = export de `dd89b60`, candidata = pacote extraído)

Como na hospedagem: o pacote extraído em `<ensaio>/pacote`, com `homologar.py` e `mudancas_aprovadas.json` do mesmo commit em `scripts/`.

```sh
python3 <ensaio>/pacote/scripts/homologar.py --dados <ensaio>/base-dono --publicada <ensaio>/publicada --candidata <ensaio>/pacote \
  --dia 2026-12-24 --hora 12:00 --mudancas-aprovadas <ensaio>/pacote/scripts/mudancas_aprovadas.json   # e --hora 20:00
python3 <ensaio>/pacote/scripts/homologar.py --dados <ensaio>/base-dono-0501 --publicada <ensaio>/publicada --candidata <ensaio>/pacote \
  --dia 2027-01-05 --hora 20:00 --mudancas-aprovadas <ensaio>/pacote/scripts/mudancas_aprovadas.json
```

| Rodada | Resultado |
| --- | --- |
| Base de 24/12/2026, painel às 12:00 | `RESULTADO: APROVADO`, saída 0 |
| Base de 24/12/2026, painel às 20:00 (depois do último horário dos pagamentos do dia) | `RESULTADO: APROVADO`, saída 0 |
| Base de 05/01/2027, painel às 20:00 | `RESULTADO: APROVADO`, saída 0 |

Nas três (refeitas sobre `68b3c0f`, com as mesmas 9 conferências aprovadas; os números abaixo são os da rodada sobre `2e26d0d`, que a sexta revisão não muda porque não mexe em cálculo nem em gravação): abertura, acesso, totais (409 conferidos, 0 diferentes, publicada x candidata e publicada x reversão), lançamentos (16, nenhum mudou), outros_dados (em `meta`, 0 chave nova na troca para a candidata e na reversão), agenda, regra_45, turnos_abertos e gravacao (39 sondas da candidata e 40 da reversão, 0 diferentes) aprovadas. 23 mudanças declaradas, todas herdadas; nenhuma mudança nova foi preciso declarar para as gravações da Rei 3, porque nenhuma acontece em GET nem na abertura da base.

O ensaio do CI também passou, com saída 0:

- `python3 tests/homologacao/ensaio.py --etapas regras`: 10 rodadas às 12:00, todas `RESULTADO: APROVADO` (painel ontem, hoje e amanhã na base do dono e as 7 variações do turno aberto: `fixo-sem-vinculo`, `hora`, `pago-antes`, `pago-antes-agenda`, `hora-pago-parcial`, `hora-lancado-antes` e `projeto-aberto`).
- `python3 tests/homologacao/ensaio.py --etapas instalacao`: verificador como na hospedagem (pacote extraído) APROVADO com a base de origem intacta; instalar, versão nova com `/health` e entrada, reverter (código igual ao de antes, tabelas financeiras e turno aberto iguais, integridade ok) e reinstalar: OK.

## 4. Instalação, reversão e restauração do banco (hospedagem fictícia)

Hospedagem fictícia: o código da 3.15.0 (`<ensaio>/publicada`), a base fictícia aberta pela 3.15.0 e o usuário 1 fictício no acesso, como no ar.

```sh
python3 <ensaio>/pacote/scripts/instalar.py <ensaio>/dist1/minhas-metas-3.16.0-2e26d0d.zip --raiz <raiz> --backups <backups>
# uso do app simulado: 3 chaves da Rei 3 gravadas em meta (rei_payday:, rei_alias:, rei_place_off:), só na base fictícia
python3 <backups>/antes-3.16.0-<data>/scripts/reverter.py <backups>/antes-3.16.0-<data>
# restauração dos dados, que no ar só acontece com decisão do dono:
cp <backups>/antes-3.16.0-<data>/metas.sqlite3 <raiz>/data/metas.sqlite3
cp <backups>/antes-3.16.0-<data>/access.sqlite3 <raiz>/data/access.sqlite3
```

| Passo | Resultado |
| --- | --- |
| Antes | 22 tabelas, 135 linhas; a 3.15.0 entra com o e-mail e a senha fictícios |
| `instalar.py` | saída 0, `instalado_aguardando_reload`, 61 arquivos, 4 novos, `financeiro_igual` e `esquema_igual` verdadeiros |
| Banco depois do instalador | igual ao de antes em todas as tabelas (o instalador não grava nada) |
| 3.16.0 no ar | `/health` ok e entrada ok |
| Uso simulado | o banco passa a ter as 3 chaves da Rei 3 |
| `reverter.py` | saída 0, `codigo_anterior_restaurado`, 57 restaurados, os 4 novos removidos; código igual ao de antes, byte a byte |
| Depois da reversão do código | as 3 chaves continuam (a reversão não apaga dado); a 3.15.0 sobe e entra |
| Restauração do banco e do acesso pelo backup do instalador | conteúdo de todas as tabelas, esquema, acesso e `owner-auth.json` **idênticos aos de antes** |

## 5. Pendências do ensaio

- O ensaio usa só a base fictícia. A homologação sobre a cópia do banco real é feita na hospedagem, no dia do deploy (`ROTEIRO.md`, passo 3).
- O pacote do deploy é gerado do merge na `main`; o sha256 dele não é o deste ensaio (o commit vai no nome e no manifesto). Os 61 arquivos têm de ser os mesmos.
