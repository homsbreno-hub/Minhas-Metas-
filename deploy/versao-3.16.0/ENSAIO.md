# Ensaio local da 3.16.0 (31/12/2026, refeito sobre o código final)

Ensaio feito no computador, na branch `feat/rei3`, só com a base fictícia do dono (`tests/homologacao/base_dono.py`, criada pelo código da 3.5.0, `4caafd9`). Nenhum acesso à hospedagem, nenhum dado real. **Nada foi publicado.** `<ensaio>` é uma pasta temporária de trabalho, fora do repositório.

Código ensaiado: commit `ce6e4c3`, com a D14, as correções da terceira à sexta revisão e as da conferência final (até `c0b4c27`), mais os textos da divisão da entrega (a 3.16.0 sai sem a D15 e a D16, que ficam para a 3.16.1). Tudo foi refeito sobre `ce6e4c3`: pacote (seção 2), as três homologações e o ensaio do CI (seção 3), a instalação manual com a restauração do banco (seção 4) e o rascunho do chat deixado pela 3.15.0 (seção 5). Depois de `ce6e4c3`, a branch só ganha o commit deste arquivo (fora do pacote). Qualquer commit de código novo pede um ensaio novo.

## 1. Versão publicada e base fictícia

```sh
# código da 3.15.0 publicada, tirado do Git (versao_publicada.extract)
python3 -c "import sys; sys.path.insert(0,'tests/homologacao'); import versao_publicada as v; v.extract('dd89b60031b37312405fed8b734e2bec5037a281', '<ensaio>/publicada')"
# código da 3.5.0, que cria a base fictícia do dono
python3 -c "import sys; sys.path.insert(0,'tests/homologacao'); import versao_publicada as v; v.extract(v.BASE_COMMIT, '<ensaio>/codigo-da-base')"
# base fictícia do dono ("hoje" em 24/12/2026) e uma segunda com "hoje" em 05/01/2027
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
| Pacote | `minhas-metas-3.16.0-ce6e4c3.zip` |
| sha256 (as duas vezes) | `dc7622d354e709e3b69a84511dcb265b8d64d39a5a576d635171ae4af2a3d0a3` |
| `cmp` | idênticos byte a byte |
| Arquivos | 61; `deixados_na_hospedagem` vazio |
| Alterados | 25: os 21 da lista da 3.15.0 do `ROTEIRO.md` e os 4 novos (`rei_cadastro.py`, `rei_names.py`, `rei_habits.py`, `rei_voice.py`) |
| Conferência do zip | os 61 arquivos de `payload/` iguais byte a byte ao `git show ce6e4c3:<arquivo>`; sha256 e tamanho do `manifest.json` conferem; os 3 scripts (`arquivos.py`, `instalar.py`, `reverter.py`) iguais aos de `deploy/versao-3.16.0/`; `base_publicada` (57) igual ao `dd89b60` |
| Versão anterior | 3.15.0, commit `dd89b60`, 57 arquivos |
| `scripts/homologar.py` | sha256 `0b87d193…` (o mesmo da homologação da 3.15.0) |
| `mudancas_aprovadas.json` | sha256 `980ca4e3…`, versão 3.16.0, 23 entradas, todas herdadas; nenhuma mudança nova foi preciso declarar |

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

Nas três, as 9 conferências aprovadas: abertura, acesso, totais (409 conferidos, 0 diferentes, publicada x candidata e publicada x reversão; no navegador, 15 valores, 0 diferentes), lançamentos (16, nenhum mudou), outros_dados (em `meta`, 0 chave nova na troca para a candidata e na reversão), agenda, regra_45, turnos_abertos e gravacao (39 sondas da candidata e 40 da reversão, 0 diferentes). 23 mudanças declaradas, todas herdadas; nenhuma gravação da Rei 3 acontece em GET nem na abertura da base.

O ensaio do CI também passou, com saída 0:

- `python3 tests/homologacao/ensaio.py --etapas regras`: 10 rodadas às 12:00, todas `RESULTADO: APROVADO` (painel ontem, hoje e amanhã na base do dono e as 7 variações do turno aberto).
- `python3 tests/homologacao/ensaio.py --etapas instalacao`: pacote gerado de novo com o mesmo sha256 (`dc7622d3…`); verificador como na hospedagem (pacote extraído) APROVADO com a base de origem intacta; instalar, versão nova com `/health` e entrada, reverter (código igual ao de antes, tabelas financeiras e turno aberto iguais, integridade ok) e reinstalar: OK.

## 4. Instalação, reversão e restauração do banco (hospedagem fictícia)

Hospedagem fictícia: o código da 3.15.0 (`<ensaio>/publicada`), a base fictícia aberta pela 3.15.0 e o usuário 1 fictício no acesso, como no ar.

```sh
python3 <pacote extraído>/scripts/instalar.py <ensaio>/dist1/minhas-metas-3.16.0-ce6e4c3.zip --raiz <raiz> --backups <backups>
# uso do app simulado: 3 chaves da Rei 3 gravadas em meta (rei_payday:, rei_alias:, rei_place_off:), só na base fictícia
python3 <pacote extraído>/scripts/reverter.py <backups>/antes-3.16.0-<data>
# restauração dos dados, que no ar só acontece com decisão do dono (pela API de backup do SQLite, com a aplicação parada):
#   <backups>/antes-3.16.0-<data>/metas.sqlite3  -> <raiz>/data/metas.sqlite3
#   <backups>/antes-3.16.0-<data>/access.sqlite3 -> <raiz>/data/access.sqlite3
```

| Passo | Resultado |
| --- | --- |
| Antes | 22 tabelas, 135 linhas; a 3.15.0 entra com o e-mail e a senha fictícios |
| `instalar.py` | saída 0, `instalado_aguardando_reload`, 61 arquivos atualizados, 25 alterados, 4 novos, `financeiro_igual` e `esquema_igual` verdadeiros |
| Banco depois do instalador | igual ao de antes em todas as tabelas, no esquema, no acesso e no `owner-auth.json` (o instalador não grava nada) |
| 3.16.0 no ar | `/health` ok e entrada ok; banco igual ao de antes depois de subir |
| Uso simulado | o banco passa a ter as 3 chaves da Rei 3 |
| `reverter.py` | saída 0, `codigo_anterior_restaurado`, 57 restaurados, os 4 novos removidos, banco e acesso não alterados; código igual ao de antes, byte a byte |
| Depois da reversão do código | as 3 chaves continuam (a reversão não apaga dado); a 3.15.0 sobe e entra |
| Restauração do banco e do acesso pelo backup do instalador | conteúdo de todas as tabelas, esquema, acesso e `owner-auth.json` **idênticos aos de antes**; `integrity_check` ok, 0 problema de chave estrangeira; a 3.15.0 entra |

## 5. Rascunho do chat deixado pela 3.15.0

Pendência antiga do `ROTEIRO.md`: o que acontece com um passo a passo do chat em aberto no momento do deploy. Base fictícia criada pela 3.15.0 (`dd89b60`, servidor local, Bar Exemplo e Empresa Beta cadastrados); a conversa começa na 3.15.0 e continua na 3.16.0 sobre o mesmo banco (export de `c0b4c27`, com o código igual ao de `ce6e4c3`, que só muda documentos). A idade do rascunho é simulada mudando só `chat_draft_at` na base fictícia.

| Caso (3.15.0 → 3.16.0) | Resultado na 3.16.0 |
| --- | --- |
| "recebi 200 hoje" ("De qual empresa?") e, já na 3.16.0, "Bar Exemplo" | o painel abre com o rascunho ativo e os botões da pergunta; a resposta vira o cartão de recebimento de R$ 200,00 do Bar Exemplo, como na 3.15.0; nada lançado antes do Confirmar |
| "fiz um freela no bar exemplo" ("Qual o valor?") e "200" | mesma resposta da 3.15.0 ("Em que dia foi o trabalho?"), com os mesmos botões |
| Rascunho parado há 40 minutos | o painel mostra "Aquele lançamento de R$ 200,00 ficou pela metade. Quer terminar?"; [Terminar] retoma a pergunta (agora com [Outra empresa]) e a resposta vira o cartão; [Descartar] responde "Certo, deixei de lado. Nada foi lançado." e apaga só o rascunho |
| Rascunho do dia anterior | descartado na mensagem seguinte com o aviso de sempre ("Deixei de lado o registro incompleto parado há mais de 30 minutos."); nada lançado |

Conclusão: a 3.16.0 retoma o rascunho deixado pela 3.15.0 ou o descarta com aviso; em nenhum caso grava lançamento sem o Confirmar.

## 6. Pendências do ensaio

- O ensaio usa só a base fictícia. A homologação sobre a cópia do banco real é feita na hospedagem, no dia do deploy (`ROTEIRO.md`, passo 3).
- O pacote do deploy é gerado do merge na `main`; o sha256 dele não é o deste ensaio (o commit vai no nome e no manifesto). Os 61 arquivos têm de ser os mesmos.
