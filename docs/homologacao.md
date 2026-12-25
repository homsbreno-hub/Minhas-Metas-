# Homologação antes do deploy

Nenhuma versão vai para a produção sem passar pela homologação (issue #55). Ela tem duas partes:

1. **No CI**, em todo PR e na `main` (workflow "Homologação"): testes de navegador, base fictícia com a forma dos dados do dono, regras de negócio e ensaio de instalação com reversão.
2. **Na hospedagem**, antes do instalador: o verificador `scripts/homologar.py` roda a versão candidata e a publicada sobre uma cópia do banco real. A cópia nunca sai da hospedagem e a saída não mostra nenhum valor.

Os dois usam o mesmo verificador. Se qualquer um reprovar, **não instale**.

## 1. No CI

O workflow `.github/workflows/homologacao.yml` tem quatro partes. Ele roda quando o PR é aberto ou atualizado e também quando o rótulo `muda-computador` é posto ou tirado.

- **Navegador (Linux).** Cada arquivo de `tests/browser/*.cjs` roda num job próprio, com WebKit e Chromium, no celular e no computador (as larguras estão em cada teste). Um teste que falha é repetido uma vez antes de reprovar. No Linux, o Chromium é o do Playwright (`tests/browser/ci/chromium.cjs`) e a fonte sem serifa é a Liberation Sans, com as medidas da Arial. A SF, fonte do sistema da Apple usada no iPhone e no Mac do dono, não existe no Linux. A Liberation Sans é mais estreita que ela: cerca de 2,5% no texto corrido e de 9% a 12% nos valores em reais.
  - `desktop-identical.cjs` compara o computador com a base do PR: uma mudança feita para o celular não pode alterar o computador. Quando o dono pede mudança no computador, o PR leva o rótulo `muda-computador`. Com o rótulo, a comparação com a base é dispensada e o resumo do job registra isso, mas a ida e volta celular/computador continua conferida (base = o próprio commit). Na `main`, depois do merge, vale o mesmo: base = o próprio commit.
  - `mobile-layout.cjs` usa `MOBILE_LAYOUT_BASELINE_REF` para o modo de base (só capturas). Uma rodada sem nenhuma conferência reprova.
- **Navegador (macOS).** `mobile-layout.cjs` roda também no macOS, com a fonte do aparelho, no WebKit e no Google Chrome.
- **Regras e instalação.** Primeiro rodam os testes do verificador (`tests/test_homologar.py`), com uma mutação para cada defeito que ele precisa pegar. Depois, `tests/homologacao/ensaio.py`:
  1. cria a base fictícia do dono (`tests/homologacao/base_dono.py`) sempre com o código da 3.5.0 (`versao_publicada.BASE_COMMIT`, 4caafd9), na forma que a produção tem. A versão publicada do momento abre essa base logo no primeiro passo do verificador, como no ar. Há duas variações da base: turno fixo sem vínculo com a agenda e turno por hora na RT166;
  2. roda o verificador, publicada x candidata, com o painel em ontem, hoje e amanhã, e as variações no dia;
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

- confere o espaço livre antes de começar: cerca de 3 vezes o tamanho do banco, mais 50 MB. Sem espaço, para com "Espaço livre insuficiente" e não testa nada. Faltar espaço no meio também tem mensagem própria e não é contado como defeito da candidata;
- copia o banco pela API de backup do SQLite, com a origem aberta **só para leitura**, para uma pasta temporária própria (permissão 0700);
- copia só o código (`*.py` e `static/`) das duas versões e uma configuração. A senha do painel, a chave da IA e as fotos não são copiadas. A aplicação sobe sem rede e sem IA, pela `wsgi.py` de cada versão, como no Reload. Os processos filhos recebem os dados por um arquivo 0600, nunca pela linha de comando, e morrem junto com o verificador;
- sobe a publicada, depois a candidata sobre a **mesma** cópia e depois a publicada de novo (reversão). Cada sonda usa outra cópia, descartável. As sondas são duas: tentar o turno de cada trabalho no dia dele e encerrar o turno aberto, pela candidata e pela publicada, sem data de pagamento;
- **apaga a cópia no fim**, inclusive em erro, Ctrl+C ou console fechado. Enquanto apaga, ignora novos sinais. A linha "Cópia de trabalho apagada." só aparece quando a pasta sumiu de fato. Se uma execução anterior morreu e deixou uma cópia, a seguinte apaga essa cópia e avisa.

Opções:

- `--dia AAAA-MM-DD` e `--hora HH:MM` fixam o relógio do painel (o padrão é agora, em São Paulo);
- `--trabalho <pasta>` escolhe onde criar a cópia temporária (o padrão é `/tmp`);
- `--tempo-limite <segundos>` é o prazo para cada versão subir (padrão 300). Uma versão travada reprova nesse prazo.

## 3. Como ler o resultado

A saída tem uma linha por regra, `[OK]` ou `[REPROVADA]`, com contagens. Ela **nunca** mostra valores, nomes de clientes, textos de lançamentos ou mensagens de erro da aplicação. Por isso pode ser copiada para quem cuida do código.

| Regra | O que confere |
|---|---|
| `abertura` | `PRAGMA integrity_check` e chaves estrangeiras em cada leitura; cada execução sobe, termina no prazo e responde `/health`; a candidata não leva mais que 3 vezes o tempo da publicada mais 5 s para abrir |
| `acesso` | Sem sessão, `/api/state` responde 401 sem dados e um envio responde 401 |
| `totais` | Recebido, programado, a receber, quanto falta e "Esperando você"; metas do mês e gerais com valor, situação, encerramento, início e prazo. Tudo igual na publicada, na candidata e na reversão |
| `lancamentos` | Nenhum lançamento muda de valor, data prevista, forma, tipo, situação, data de recebimento ou dia do trabalho, nem aparece ou some. As tabelas financeiras ficam idênticas |
| `outros_dados` | Notas, mensagens, propostas, metas gravadas, vínculo turno-agenda, fotos e histórico ficam idênticos; nenhuma tabela, coluna ou índice é removido |
| `agenda` | Cada trabalho fica com a mesma situação e o mesmo vínculo nas duas versões |
| `regra_45` | **Valor fixo:** não tem turno; o servidor recusa o turno pela agenda, mesmo com valor informado. **Por hora:** tem turno no dia dele; o servidor aceita. **Tela:** recebe a forma de cada trabalho (`pay_mode`). A forma esperada é decidida pelos dados: condições gravadas do lançamento ou, sem elas, a forma do cliente quando o lançamento nasceu |
| `turnos_abertos` | Cada turno aberto continua igual (vínculo e comandas). A candidata o encerra sem data de pagamento, com a resposta "É o mesmo trabalho?" que a tela daria. **Com lançamento a reaproveitar:** nenhum lançamento novo; o reaproveitado vira "a receber", ou continua recebido; no fixo, valor, data prevista, forma e tipo ficam iguais. **Sem lançamento:** exatamente um novo. **Sempre:** nenhum outro lançamento muda; o trabalho da agenda vira concluído com esse lançamento; e o resultado é igual ao do mesmo encerramento pela publicada (valor, situação, previsão, tipo, horas, comissão e agenda) |

- **`RESULTADO: APROVADO`** (saída 0): siga para o instalador.
- **`RESULTADO: REPROVADO (...)`** (saída 1): **não instale**. Copie a saída inteira para quem cuida do código; ela não tem dados privados. Uma regra reprovada é um erro da candidata, ou da base, a corrigir antes do deploy.
- **`Homologação interrompida: ...`**: o verificador não chegou a comparar, por exemplo por uma pasta errada ou falta de espaço. Nada foi instalado. A mesma linha diz se a cópia foi apagada. Corrija a causa e rode de novo.

Na `main` de 24/12/2026, sem o PR #47, a regra `regra_45` reprova: o código no ar oferece turno para trabalho de valor fixo. Esse é o erro da #45 que está na produção. A regra passa a aprovar quando o #47 entrar.

## 4. Depois

Não fica nada para apagar: a cópia some no fim de cada execução. Se aparecer "NÃO apagada", apague a pasta indicada (`homologar-*` em `/tmp` ou na pasta de `--trabalho`); ela tem dados privados. `scripts/homologar.py` sai junto com `~/deploy-<versão>` quando essa pasta for apagada, no fim do roteiro da versão.
