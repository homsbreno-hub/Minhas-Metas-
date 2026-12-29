# Homologação antes do deploy

Nenhuma versão vai para a produção sem passar pela homologação (issue #55). Ela tem duas partes:

1. **No CI**, em todo PR e na `main` (workflow "Homologação"): testes de navegador, base fictícia com a forma dos dados do dono, regras de negócio e ensaio de instalação com reversão.
2. **Na hospedagem**, antes do instalador: o verificador `scripts/homologar.py` roda a versão candidata e a publicada sobre uma cópia do banco real. A cópia nunca sai da hospedagem e a saída não mostra nenhum valor.

Os dois usam o mesmo verificador. Se qualquer um reprovar, **não instale**.

## 1. No CI

O workflow `.github/workflows/homologacao.yml` tem quatro partes. Ele roda quando o PR é aberto, atualizado ou marcado como pronto ("Ready for review"), no push para a `main` e por disparo manual (aba Actions, "Run workflow").

Para poupar minutos (decisão do dono de 26/12/2026), as partes pesadas, o navegador e o ensaio, rodam só quando valem a pena:

- **PR rascunho:** não rodam. Abra o PR como rascunho enquanto trabalha e marque como pronto quando quiser a homologação completa. O workflow "Testes" roda sempre.
- **Só arquivos `.md` mudaram:** não rodam, no PR e no push para a `main`.
- **Rótulo `deploy`:** rodam sempre, mesmo em rascunho ou só com `.md`.

Quando elas não rodam, o job final "Homologação" fica verde e o resumo diz o motivo.

Dois rótulos mudam a homologação. Pôr ou tirar um deles dispara a homologação de novo, pelo workflow `.github/workflows/homologacao-rotulos.yml`. Outros rótulos, como `urgente`, não disparam nada nem cancelam a rodada em andamento. O disparo pelos rótulos usa `workflow_dispatch`, que só passa a valer depois que o workflow estiver na `main`.

- **`muda-computador`:** o dono pediu mudança no computador. O `desktop-identical` deixa de comparar com a base do PR.
- **`deploy`:** o PR vai para a produção. A homologação roda também o job macOS. Ponha esse rótulo antes de gerar o pacote.

- **Navegador (Linux).** Cada arquivo de `tests/browser/*.cjs` roda num job próprio, com WebKit e Chromium, no celular e no computador (as larguras estão em cada teste). Um teste que falha é repetido uma vez antes de reprovar. No Linux, o Chromium é o do Playwright (`tests/browser/ci/chromium.cjs`) e a fonte sem serifa é a Liberation Sans, com as medidas da Arial. A SF, fonte do sistema da Apple usada no iPhone e no Mac do dono, não existe no Linux. A Liberation Sans é mais estreita que ela: cerca de 2,5% no texto corrido e de 9% a 12% nos valores em reais.
  - `desktop-identical.cjs` compara o computador com a base do PR: uma mudança feita para o celular não pode alterar o computador. Quando o dono pede mudança no computador, o PR leva o rótulo `muda-computador`. Com o rótulo, a comparação com a base é dispensada e o resumo do job registra isso, mas a ida e volta celular/computador continua conferida (base = o próprio commit). Na `main`, depois do merge, vale o mesmo: base = o próprio commit.
  - `mobile-layout.cjs` usa `MOBILE_LAYOUT_BASELINE_REF` para o modo de base (só capturas). Uma rodada sem nenhuma conferência reprova.
- **Navegador (macOS).** `mobile-layout.cjs` roda também no macOS, com a fonte do aparelho, no WebKit e no Google Chrome. O minuto de macOS custa 10 vezes o de Linux num repositório privado. Por isso esse job roda só em PR com o rótulo `deploy` e no disparo manual sem PR, com limite de 10 minutos. Desde 26/12/2026 ele não roda mais no push para a `main`.
- **Regras e instalação.** Primeiro rodam os testes do verificador (`tests/test_homologar.py`), com uma mutação para cada defeito que ele precisa pegar. Depois, `tests/homologacao/ensaio.py`:
  1. cria a base fictícia do dono (`tests/homologacao/base_dono.py`) sempre com o código da 3.5.0 (`versao_publicada.BASE_COMMIT`, 4caafd9), na forma que a produção tem. A versão publicada do momento abre essa base logo no primeiro passo do verificador, como no ar. Além da base padrão, há sete variações:
     - turno fixo sem vínculo com a agenda;
     - turno por hora na RT166, com comissão que arredonda;
     - pago antes do trabalho, com o turno aberto pelo botão geral;
     - pago antes do trabalho pela agenda;
     - pagamento de parte do trabalho lançado durante o turno por hora (decisão 1 da #58);
     - valor programado do mesmo trabalho lançado antes do turno por hora (decisão 5 da #58);
     - contador de projeto por hora aberto (o tipo de renda é projeto e fica fora da meta do mês);
  2. roda o verificador, publicada x candidata, com o painel em ontem, hoje e amanhã, e as variações no dia, usando as mudanças aprovadas declaradas da próxima versão (`deploy/versao-y/mudancas_aprovadas.json`);
  3. gera o pacote da próxima versão (`deploy/versao-y/` sem publicação) e o instala numa hospedagem fictícia. Antes disso, o verificador roda como na hospedagem, com o pacote extraído. Quando o pacote traz `scripts/criar_usuario_dono.py` (3.10.0, #80), o instalador sem esse passo tem de ser recusado sem mudar nada, e o script do pacote extraído cria o usuário fictício antes da instalação. Depois da instalação, a versão nova precisa responder `/health` e entrar. Por fim, a reversão devolve o código da publicada, que volta a responder e a entrar com a senha, com tabelas financeiras, turno aberto e esquema iguais aos de antes; com o script, a reinstalação (script de novo e instalador) também precisa passar.
- **Homologação.** É o resultado único: aprovado só com tudo verde.

Para rodar no computador (precisa do histórico do Git):

- `METAS_HOMOLOGACAO=1 python3 -m unittest tests.test_homologar`: os testes completos do verificador. Sem a variável, rodam só os rápidos, como na suíte geral;
- `python3 tests/homologacao/ensaio.py`;
- os testes de navegador, como em `docs/revisor.md`.

## 2. Na hospedagem, antes do instalador

Rode depois de extrair o pacote e **antes** do `scripts/instalar.py` (`ROTEIRO.md` da versão, seção 3). O instalador continua fazendo o backup dele. O verificador não usa esse backup: ele faz uma cópia própria do banco.

1. Envie dois arquivos do **mesmo commit do pacote** para a pasta `scripts/` do pacote extraído (aba **Files**, por exemplo `/home/Behoms/deploy-3.6.0/scripts/`):
   - `scripts/homologar.py`;
   - `deploy/versao-<versão>/mudancas_aprovadas.json`, quando a versão tiver mudanças aprovadas.

   Confira o sha256 de cada um com o do computador: `git show <commit>:<arquivo> | shasum -a 256`.
2. No console Bash, com o mesmo Python da aplicação:

```sh
cd ~/deploy-3.6.0
sha256sum scripts/homologar.py scripts/mudancas_aprovadas.json   # iguais aos do computador
python3.13 scripts/homologar.py --dados /home/Behoms/metas/data --publicada /home/Behoms/metas --candidata ~/deploy-3.6.0 \
  --mudancas-aprovadas scripts/mudancas_aprovadas.json
echo "saída: $?"                                       # 0 = aprovado; 1 = reprovado
```

O que ele faz:

- confere o espaço livre antes de começar: cerca de 4 vezes o tamanho do banco, mais 50 MB. Sem espaço, para com "Espaço livre insuficiente" e não testa nada. Faltar espaço no meio também tem mensagem própria e não é contado como defeito da candidata;
- copia o banco pela API de backup do SQLite, com a origem aberta **só para leitura**, para uma pasta temporária própria (permissão 0700);
- copia só o código (`*.py` e `static/`) das duas versões e uma configuração. A senha do painel, a chave da IA e as fotos não são copiadas: a cópia ganha uma senha fictícia, gerada na hora, e as versões entram com ela pelo login, como a tela faz. A aplicação sobe sem rede e sem IA, pela `wsgi.py` de cada versão, como no Reload;
- os processos filhos recebem os dados por um arquivo 0600, nunca pela linha de comando. Eles têm um grupo de processos próprio: o verificador os encerra e espera que terminem antes de seguir, e eles morrem sozinhos se o verificador morrer;
- sobe a publicada, depois a candidata sobre a **mesma** cópia e depois a publicada de novo (reversão);
- guarda uma cópia do banco de antes da candidata;
- roda as sondas, cada uma noutra cópia, descartável:
  - tentar o turno de cada trabalho no dia dele (só a candidata);
  - encerrar o turno aberto sem data de pagamento;
  - lançar um recebimento;
  - lançar e desfazer;
  - receber um a receber inteiro, pela lista;
  - receber um programado em parte, pelo chat;
  - exportar;
  - "Outro valor" menor numa linha de projeto (parcial da linha; o restante continua de projeto). Em todas as sondas, nenhum lançamento muda de tipo de renda (projeto nunca vira freelance);
  - criar ou ajustar a meta mensal pela tela (o mês mais adiante que a tela oferece) duas vezes: com a pasta de backups normal, a meta só muda depois de **um** backup novo, íntegro (`integrity_check`), com todos os lançamentos e feito **antes** (com a meta como estava); com a pasta de backups sem escrita, a meta é recusada e nada muda. Se a tela não oferece mês nenhum (meta geral vencida, antes de criar a seguinte), nem na publicada, a saída diz "SEM VERIFICAÇÃO" nessa sonda, sem reprovar;
  - lançar pelo **formulário** (Lançar trabalho, como a tela) e pelo **cartão do chat** (com o valor corrigido em "Editar") o mesmo trabalho do mesmo cliente e dia, depois de encerrar o turno aberto (o mesmo pedido da sonda de encerrar) e também sobre o último turno já encerrado da base. É a duplicidade da #58 na ordem inversa. Variações: o mesmo valor com "Sim" e com "Não"; valor R$ 10 menor com "Sim" (recebimento parcial); valor R$ 10 maior com "Sim"; e trabalho feito (a receber) sobre o programado mais recente de um trabalho já feito, com "Sim";
  - **cenários do trabalho ligado ao turno**, passo a passo, cada passo desfeito (Desfazer) e refeito antes do seguinte: encerrar, receber parte ("Recebi outro valor"), incluir uma comanda e cancelá-la; encerrar, receber tudo, comanda e cancelar; com um valor do mesmo trabalho lançado antes, receber parte dele, encerrar, comanda e cancelar; com esse valor (a base), encerrar, o dono cancelar a base e comanda (decisão 9: o valor da base sai da conta e nada é recriado, nem pela comanda), e cancelar a diferença e a base (a comanda é recusada); corrigir o valor da base; receber parte da base antes do turno e corrigir esse recebido depois (nada passa do turno); no contador de projeto por hora (base `projeto-aberto`), encerrar, "Recebi", cancelar o recebido, "Outro valor" menor e corrigir o valor, com o tipo de renda sempre projeto, a meta do mês (só freelance) sem mudar e nada chamado "Restante do turno"; receber parte e o dono cancelar o recebido (decisão 10: volta a receber na hora); e, no último turno da RT166 já encerrado (por uma versão anterior), comanda e cancelar, e receber parte, cancelar o restante e comanda.

  As gravações rodam três vezes: pela candidata sobre o banco depois dela; pela publicada sobre a cópia de antes da candidata, que é a referência; e pela publicada sobre o banco depois da candidata, que é a reversão e precisa continuar gravando igual;
- **apaga a cópia no fim**, inclusive em erro, Ctrl+C ou console fechado. Desde o primeiro sinal, ignora os seguintes. A linha "Cópia de trabalho apagada." só aparece quando a pasta sumiu de fato. Se uma execução anterior morreu e deixou uma cópia, a seguinte apaga essa cópia e avisa.

Opções:

- `--dia AAAA-MM-DD` e `--hora HH:MM` fixam o relógio do painel (o padrão é agora, em São Paulo);
- `--trabalho <pasta>` escolhe onde criar a cópia temporária (o padrão é `/tmp`);
- `--tempo-limite <segundos>` é o prazo para cada versão subir (padrão 300). Uma versão travada reprova nesse prazo.
- `--mudancas-aprovadas <arquivo>` traz as mudanças aprovadas da versão. O padrão é o `mudancas_aprovadas.json` do pacote extraído, se houver.
- `--versao x.y.z` é a versão da candidata quando ela é uma pasta de código. O pacote extraído traz a dele no `manifest.json`. O arquivo de mudanças precisa ser dessa versão: outra versão, arquivos de duas versões ou versão desconhecida interrompem.

## 3. Como ler o resultado

A saída tem uma linha por regra, `[OK]` ou `[REPROVADA]`, com contagens. Ela **nunca** mostra valores, nomes de clientes, textos de lançamentos ou mensagens de erro da aplicação. Por isso pode ser copiada para quem cuida do código.

| Regra | O que confere |
|---|---|
| `abertura` | `PRAGMA integrity_check` e chaves estrangeiras em cada leitura; cada execução sobe, termina no prazo e responde `/health`; a candidata não leva mais que 3 vezes o tempo da publicada mais 5 s para abrir |
| `acesso` | **Login:** o dono entra com a senha certa e a errada é recusada; a versão sem `access_users.py` (a 3.9.0) com `{password}`, a versão com ele (3.10.0, #80) com `{email, password}`. **Sem sessão:** `/api/state` responde 401 sem dados, um envio responde 401 e os arquivos do painel não são entregues. **E-mail (#80):** antes da primeira abertura de uma versão com e-mail (normalmente a candidata, depois das aberturas da publicada), o verificador cria o usuário fictício `pessoa@exemplo.invalid` no acesso da cópia, com o `access_users.py` dela; nessa versão, só a senha é recusada, senha errada e e-mail inexistente têm a mesma resposta, o e-mail com maiúsculas e espaços entra, não há limite por e-mail (decisão do dono de 28/12/2026; o limite volta na #79): erros de terceiros com o e-mail do dono, de um ou de vários endereços abaixo do global, não impedem o dono de entrar de outro endereço, e o aparelho conhecido fica isento do global cheio (conferidos numa cópia do acesso, para as tentativas não bloquearem as aberturas seguintes); com a publicada sem e-mail, isso só passa declarado (`acesso.entrada_com_email`). **Banco de acesso:** nenhuma tabela, coluna ou índice é removido ou alterado; tabela e índice novos só declarados (`acesso.tabela_nova`, `acesso.indice_novo`); nenhuma sessão ou aparelho vigente some entre as aberturas |
| `totais` | Recebido, programado, a receber, quanto falta e "Esperando você"; metas do mês e gerais com valor, situação, encerramento, início e prazo; o relatório do período ("Meus trabalhos e ganhos"), mês a mês e no período inteiro, por recebimento, com e sem os valores sem dia exato, e por dia do trabalho, só os valores com dia. Tudo igual na publicada, na candidata e na reversão |
| `lancamentos` | Nenhum lançamento muda de valor, data prevista, forma, tipo, situação, data de recebimento, dia do trabalho ou detalhe do turno (horas, comissão e total), nem aparece ou some. Nas tabelas financeiras, nenhum dado que existia muda |
| `outros_dados` | Notas, mensagens, propostas, metas gravadas, vínculo turno-agenda, fotos e histórico ficam como estavam. Nenhuma tabela, coluna, índice, chave estrangeira, gatilho ou visão é removido ou alterado: tipo, NOT NULL, chave, UNIQUE (também os automáticos de PRIMARY KEY e UNIQUE) e SQL. Gatilho, visão ou índice numa tabela financeira novos só passam declarados |
| `agenda` | Cada trabalho fica com a mesma situação e o mesmo vínculo nas duas versões |
| `regra_45` | **Valor fixo:** não tem turno; o servidor recusa o turno pela agenda, mesmo com valor informado. **Por hora:** tem turno no dia dele; o servidor aceita. **Tela:** recebe a forma de cada trabalho (`pay_mode`). A forma esperada é decidida pelos dados: condições gravadas do lançamento ou, sem elas, a forma do cliente quando o lançamento nasceu |
| `turnos_abertos` | Cada turno aberto continua igual (vínculo e comandas). A candidata o encerra sem data de pagamento, com a resposta "É o mesmo trabalho?" que a tela daria. **Com lançamento a reaproveitar:** nenhum lançamento novo; o reaproveitado vira "a receber", ou continua recebido; no fixo, valor, data prevista, forma e tipo ficam iguais. **Sem lançamento:** exatamente um novo. **Sempre:**
  - nenhum outro lançamento nem outro trabalho da agenda muda;
  - o trabalho da agenda vira concluído com esse lançamento;
  - o dia do trabalho é o do turno;
  - o turno fecha no horário pedido;
  - horas, comissão e total batem com o calculado da base (1 h × valor da hora + valor combinado + comandas ÷ divisor, arredondando meio para cima);
  - o resultado é igual ao do mesmo encerramento pela publicada.
  O lançamento novo (o do turno ou a diferença) tem a data prevista do fim do turno (sem data de pagamento), o tipo do reaproveitado (ou o do cliente), as condições do turno (forma e valor da hora, ou o combinado) e o dia do turno, sempre, também quando a publicada não serve de referência. A pergunta "É o mesmo trabalho?", a diferença a receber (conferida centavo a centavo: total calculado menos o lançamento que já era o mesmo trabalho) e a falta de referência da publicada só passam declaradas |
| `gravacao` | **Candidata:** as sondas de gravação dão o resultado esperado (valor lançado, valor recebido, situação, data, desfazer, exportação com todas as linhas) e o mesmo da publicada. **Meta mensal:** um backup novo e íntegro antes da meta; sem escrita nos backups, recusa sem mudar nada (a publicada faz o mesmo). **Formulário e cartão do chat:** com a mudança `formulario.pergunta_mesmo_trabalho` declarada (a 3.6.0), a candidata **tem de** perguntar "É o mesmo trabalho?", com o lançamento escolhido entre os candidatos. Depois:
  - "Sim", mesmo valor: o a receber vira recebido na data informada; valor, data prevista, tipo, forma e dia ficam iguais; nada novo; soma igual;
  - "Sim", valor menor (decisão 1): recebido com o valor que entrou e exatamente um restante a receber com a diferença, a mesma data prevista e o mesmo dia do trabalho;
  - "Sim", valor maior (decisão 4): recebido com o valor que entrou; nada novo;
  - "Sim", trabalho feito sobre o programado (decisão 2): a receber, com o mesmo valor e a mesma data prevista;
  - "Não": exatamente um lançamento novo, recebido na data informada, com o valor lançado, sem data prevista, freelance, no dia do trabalho e com a forma do cliente; o efeito é comparado com o da publicada, que grava o mesmo sem perguntar.
  Nenhum outro lançamento muda. Sem a declaração, a candidata faz o mesmo que a publicada. **Trabalho ligado ao turno:** com a mudança `turno.conta_unica` declarada, depois de cada passo (e de refazê-lo), com o turno encerrado, a soma dos lançamentos do trabalho (mesmo cliente e dia) é o total do turno calculado aqui (minutos × valor da hora + combinado + comissão das comandas que valem), nunca acima dele, salvo o que já foi recebido; o recebido não muda; nada cancelado volta; "Recebi outro valor" menor deixa o restante a receber (decisão 7); o Desfazer volta exatamente ao estado de antes (lançamentos e comandas); refazer dá o mesmo resultado; com total consolidado, a comanda é recusada; a soma do trabalho é max(total do turno, base, recebido) + as correções explícitas do dono num a receber que não é a base (valem nos dois sentidos; "nada passa do turno" vale para o que o sistema calcula sozinho) − o que o dono cancelou depois do encerramento e não estava recebido (a base a receber ou programada, ou a diferença: sai da conta e nada é recriado, decisão 9); um recebido cancelado, da base ou não, volta a receber na hora, com a previsão do próprio lançamento, ou, sem ela, a de outro lançamento do mesmo trabalho, ou, sem nenhuma, hoje (decisões 10 e 11); "Recebi" e "Outro valor" numa linha quitam a linha (o valor menor é parcial dela, com o restante nela; o maior quita a linha e o excesso vai para os outros a receber, do mais antigo ao mais novo); a diferença do encerramento com "Sim" fica com a previsão do lançamento que já existia ou, sem ela, a do diálogo. Os cenários rodam no dia seguinte ao turno, para "hoje" ser diferente do dia do turno. **Publicada depois da candidata (reversão):** as mesmas gravações, inclusive o encerramento, dão o mesmo que ela dá antes da candidata. Assim, uma coluna, um gatilho ou uma restrição trocada pela migração aparecem aqui |

**Migração.** Na troca para a candidata e na reversão, toda mudança de esquema precisa estar declarada em `mudancas_aprovadas.json`, com o nome exato:

- tabela nova (`esquema.tabela_nova`): tem de existir depois que a candidata abre e nascer vazia; uma linha nela logo depois da migração reprova;
- coluna nova numa tabela existente (`esquema.coluna_nova`, objeto `tabela.coluna`), com valor padrão;
- marca de esquema em `meta` (`esquema.marca`, objeto `chave=valor`): tem de existir com exatamente esse valor;
- backup automático da migração (`esquema.backup`, objeto com o começo do nome do arquivo): os arquivos novos em `data/backups` têm esse nome, são íntegros e são de antes da migração (mesmas tabelas e mesmo número de lançamentos da base); só com ele declarado o registro `auto_backup:*` em `meta` passa.

Tabela, coluna, índice, gatilho, visão ou chave em `meta` a mais, não declarados, reprovam. Só na criação das bases fictícias (da 3.5.0 para a publicada) a migração já publicada é aceita sem declaração.

Mudar ou apagar um dado que já existia reprova.

**Marca da comemoração do Rei em `meta` (3.14.0, #88, bloco B).** A versão grava `rei_celebrated:AAAA-MM:<meta>` em `meta` só numa escrita de recebimento (`/api/apply` e `/api/action`) que bate a meta do mês; a abertura nunca grava. Por isso não há tipo novo: na troca para a candidata e na reversão, uma chave dessas a mais continua reprovando `outros_dados` (seria comemorar só por abrir, o que a decisão do dono proíbe), e as sondas de gravação, que podem gravá-la, rodam em cópias descartáveis, sem comparar `meta`. Numa base que já tenha a marca (depois da 3.14.0 publicada), ela é um dado que já existia e não pode mudar nem sumir, como qualquer outra chave. A decisão do dono (autorização da escrita, 28 e 29/12/2026) vai na explicação do `mudancas_aprovadas.json` da versão.

**Turno aberto.** Ao encerrar, o lançamento reaproveitado pode ser um programado, um a receber ou um recebido antes do trabalho; este continua recebido. A comparação com a publicada só vale quando a própria publicada encerra certo. Por exemplo, a 3.5.0 conta duas vezes o trabalho pago antes, sem agenda. Esse caso precisa estar declarado como mudança aprovada.

### Mudanças aprovadas

Uma mudança de comportamento que o dono aprovou não pode reprovar a versão, e também não pode virar um afrouxamento permanente do verificador. Por isso ela é declarada, versão a versão, em `deploy/versao-x/mudancas_aprovadas.json`:

```json
{"versao": "3.6.0", "mudancas": [
  {"id": "58-programado-vira-a-receber", "tipo": "encerramento.programado_vira_a_receber", "regra": "turnos_abertos",
   "decisao": "#58, decisão 2 do dono em 25/12/2026", "o_que_muda": "O programado reaproveitado ... passa a a receber."}
]}
```

- **Campos:** `id`, `tipo`, `regra`, `decisao` (com a issue, `#n`) e `o_que_muda`. Nas de esquema, também `objeto`, com o nome do gatilho, da visão ou do índice.
- **Tipos aceitos:** só os que o verificador sabe conferir:

| Tipo | O que fica permitido |
|---|---|
| `relatorio.trabalho_valores_sem_dia` | Mudar onde o valor sem dia entra no relatório por dia do trabalho. Aceita só a diferença que os valores sem dia explicam: em cada período, cada total da visão com os sem dia muda exatamente o que muda a lista dos sem dia, e a visão sem eles fica igual. Valor COM dia que mude reprova |
| `relatorio.valores_sem_dia_pelo_mes` | A regra do dono da 3.6.0 (#59 e #29): o valor sem dia exato entra no relatório pelo mês dele (pela data do trabalho, o do recebimento ou, se não foi recebido, o da previsão); desmarcada a opção, fica fora; sem mês nenhum, só no aviso (`no_month`). O verificador conta o relatório inteiro à mão por essa regra (totais, sem dia, sem mês, `active_count` e a lista por cliente, por recebimento e por trabalho) e exige que a candidata bata chave a chave; só então as diferenças para a publicada passam. Qualquer outra diferença reprova |
| `encerramento.pergunta_mesmo_trabalho` | Perguntar "É o mesmo trabalho?" ao encerrar o turno |
| `encerramento.programado_vira_a_receber` | O programado reaproveitado passar a "a receber" |
| `encerramento.diferenca_a_receber` | Lançar a diferença a receber quando o pago durante o turno é menor que o turno |
| `encerramento.publicada_sem_referencia` | Encerrar sem comparação com a publicada, quando ela encerra errado |
| `formulario.pergunta_mesmo_trabalho` | O formulário e o cartão do chat perguntarem "É o mesmo trabalho?" antes de gravar o mesmo trabalho (a publicada não pergunta). **Exige** a pergunta e confere cada valor contra o esperado: sem ela, reprova |
| `turno.conta_unica` | O trabalho ligado ao turno com uma conta só (base, restante, diferença e comandas), conferida passo a passo contra o total calculado da base, sem comparação com a publicada |
| `esquema.gatilho`, `esquema.visao`, `esquema.indice_financeiro` | Criar o gatilho, a visão ou o índice nomeado em `objeto` |
| `esquema.tabela_nova`, `esquema.coluna_nova`, `esquema.marca`, `esquema.backup` | A migração da versão, objeto a objeto (ver **Migração** acima) |
| `relatorio.ganhos_por_trabalho` | A área "Meus trabalhos e ganhos" (#29, 3.7.0) conta por TRABALHO. O verificador refaz cada consulta de `/api/earnings`: o período inteiro e cada mês da meta, por recebimento e por dia do trabalho, com e sem os valores sem dia. Ele refaz também o total, cada cliente e cada serviço. A consulta só passa se todas as linhas de um trabalho tiverem o mesmo tempo e, com turno encerrado, esse tempo for o do turno. O tempo entra uma vez por trabalho e o dinheiro soma as linhas ativas. A média por hora tem de ser dinheiro ÷ tempo, com meio para cima, e os totais têm de bater com o relatório do período (#59) contado à mão. A planilha (`/api/earnings/xlsx`) do período inteiro e do período da meta também é conferida: o tempo do Resumo ("Horas informadas") e a soma da coluna de duração da aba Lançamentos têm de ser o tempo do relatório. A conferência roda na cópia e depois de cada encerramento e cenário de turno, onde há trabalhos com várias linhas e tempo. Sem a consulta, reprova |
| `tela.registros_sem_totais_por_empresa` | Registros deixa de mostrar os totais por empresa. Na página servida ao dono, a publicada e a reversão têm esses totais e a candidata não. A candidata tem a lista por cliente da área nova. `/api/report` continua comparado com a publicada |
| `acordo.previsao_combinada` | Acordo do cliente: o verificador grava o prazo habitual (30 dias) de um cliente de valor fixo e confere que o prazo ficou gravado e que nenhum lançamento mudou. Depois lança um trabalho com a data prevista combinada (daqui a 5 dias). Passa só se o lançamento ficar com essa data, e não com a do acordo |
| `relatorio.horas_medida_mais_recente` | Horas com "Sim" sem diferença (decisão 13). A sonda lança 10 h em valor num cliente por hora sem comissão e depois informa 3 h e 2 h com "Sim". Nada novo pode ser lançado e o valor não muda. O tempo do trabalho no relatório tem de ser 180 e depois 120 minutos, a medida mais recente |
| `conta.horas_abaixo_da_base` | Horas com "Sim" na conta do trabalho (decisões 13 e 9). A regra é a mesma com e sem turno: valor = max(max(W, base) + ajustes − cancelados, recebido). A base de cada medida é o que estava lançado no momento dela, com as diferenças, corrigido pela raiz. Um "Recebi" nunca muda o valor do trabalho. Sondas sem turno, com a base lançada em valor:<br>• 10 h, 3 h com "Sim", raiz corrigida para 1 h: 3 h;<br>• 10 h, 3 h com "Sim", raiz cancelada: zero;<br>• 2 h, 3 h com "Sim", raiz corrigida para 1 h: 3 h;<br>• 2 h, 5 h e 4 h com "Sim", raiz corrigida para 1,5 h: max(4, 5 − 0,5) = 4,5 h, e um "Recebi" inteiro não muda nada.<br>Sonda com turno: em cada turno aberto por hora sem comissão, o encerramento, 5 h e 4 h com "Sim" e um "Recebi": max(total do turno, 5 h), e o "Recebi" não muda nada. Não há comparação com a publicada, que tem o defeito |
| `texto.restante_sem_encadear` | O restante de um restante fica com o nome dele (#63). A sonda recebe R$ 10,00 de uma linha e depois R$ 10,00 do restante. Ela confere os valores (R$ 20,00 recebidos e um só a receber com o resto, a previsão, o dia e o tipo da linha) e que nenhum nome fica "Restante de Restante" |
| `acesso.tabela_nova`, `acesso.indice_novo` | Tabela ou índice novo em `data/access.sqlite3`, nomeado em `objeto` (#80, 3.10.0: `users`, `session_users`, `device_users` e `session_users_user`). Só pode aparecer depois das aberturas da publicada, quando o verificador cria o usuário fictício; tabela, coluna ou índice novo não declarado no acesso reprova |
| `meta.mensal_projetos_desde` | A meta do mês com projetos a partir do mês avaliado 2027-01 (#91, 3.11.0). Aceita só diferenças em `monthly_received_cents`, `monthly_pending_cents` e `monthly_gap_cents` do topo do estado quando o mês do painel é 2027-01 ou depois, e em `received_cents` e `pending_cents` dos ciclos mensais de 2027-01 em diante. Cada um desses valores da candidata (mesmo os que não mudaram) tem de bater com a recontagem feita pelo verificador, só com os lançamentos do estado: freelance e projeto do mês (recebido pelo mês do recebimento, até o dia do painel e o fim do mês; programado pelo mês da data prevista), nunca salário nem cancelado. Qualquer diferença em mês anterior a 2027-01 reprova. **Navegador:** em cada abertura, o verificador roda em Node a `presentation.js` e a `insights.js` da própria versão sobre o `/api/state` dela: o recálculo do Início (`recalculate`) tem de dar os mesmos `monthly_*` do servidor, e as Análises (média por trabalho, amostras, turnos que faltam, estimativa do mês, fechamento do mês anterior, recebido por tipo, primeiro mês batido e recorde) têm de ficar iguais às da publicada, salvo, com a mudança declarada, o recálculo em mês de 2027-01 em diante, o fechamento de um mês de 2027-01 em diante igual à recontagem e o primeiro mês batido quando os dois lados são de 2027-01 em diante. Sem o Node na máquina, a linha diz "SEM VERIFICAÇÃO" e não reprova (no CI ele existe). Mutações que reprovam (`tests/test_homologar_meta_mensal.py`): corte pela data de hoje, corte ausente no navegador, projeto de dez/2026 contando, diferença no topo com o mês 2026-12, média por trabalho com projetos e salário contando |
| `acesso.entrada_com_email` | A entrada com e-mail e senha (#80): a versão com `access_users.py` recusa só a senha e passa nas regras do e-mail (mensagem única, maiúsculas e espaços, ausência de limite por e-mail — decisão do dono de 28/12/2026, volta na #79 —, isenção do aparelho conhecido). Com a publicada sem e-mail, sem a declaração reprova |

- **O que a homologação da 3.7.0 não confere** (fica para os testes do PR #53 e para a revisão):
  - a tela em si: a data sugerida pelo acordo só quando o campo está vazio (`suggestJobDate`, em JavaScript); o verificador confere só que a data combinada informada nunca é trocada;
  - os textos 1, 2, 4, 5 e 6 da #63: a frase do cartão de cancelamento, o total da prévia do encerramento, a mensagem da comanda em turno fixo antigo, o total do "Registrar ganhos" com "Sim" e o selo "Recebido antes do trabalho". Só o nome do restante (item 3) fica gravado no banco e é conferido aqui;
  - na planilha, só o tempo (Resumo e soma da duração) é conferido; o resto dela e a impressão da área nova, não.
- **Validação:** arquivo que não é um objeto com a lista `mudancas`, sem `versao`, de outra versão que a candidata, chave repetida, tipo desconhecido, regra errada para o tipo, decisão sem issue (`#número`), id repetido ou o mesmo tipo em duas entradas interrompem a homologação, com a mensagem apontando o arquivo. No CI, um teste confere que cada issue citada existe.
- **Saída:** cada mudança declarada aparece no começo, com a decisão e quantas vezes ocorreu nesta base. Qualquer diferença que não bate com uma entrada reprova.
- **Entre versões e herdadas no CI:** o ensaio do CI e `tests/test_homologar.py` usam sempre as mudanças da última publicada, todas como herdadas (`versao_publicada.changes_for_tests`). Com uma próxima versão (`deploy/versao-y` com `instalar.py` e ainda sem `publicacao.json`), elas se somam às do `mudancas_aprovadas.json` dela; a entrada da próxima com o mesmo tipo e objeto prevalece. Sem a próxima, o código igual ao publicado é conferido pelas mesmas regras exatas, sobre o estado que a publicada já tem:
  - migração herdada (`esquema.*`): já foi feita pela publicada, na abertura dela. Na troca para a candidata e na reversão, nenhuma tabela, coluna, índice, gatilho, visão, marca ou backup dela pode aparecer de novo; as tabelas dela têm de existir com o mesmo conteúdo, linha a linha, e a marca, com o valor declarado;
  - `tela.registros_sem_totais_por_empresa` herdada: publicada, candidata e reversão sem os totais por empresa em Registros e com a lista por cliente em Meus trabalhos e ganhos;
  - as demais regras exatas (relatório, encerramento, formulário, área nova, acordo, horas, restante) já conferem a candidata contra a conta feita aqui e valem igual.
  Na hospedagem nada muda: o arquivo da próxima versão traz como herdadas só as entradas que ela mantém, e as que ela traz continuam exigindo a mudança. Por isso, um teste rápido do CI (`RuleTest.test_next_version_keeps_every_change_of_the_published`, com `versao_publicada.next_keeps_published`) exige que, havendo próxima versão com `mudancas_aprovadas.json`, cada (tipo, objeto) da última publicada esteja nele, herdado (com a versão que trouxe o comportamento) ou redeclarado.
- **Ciclo de vida:** o arquivo vale só para aquela versão. Quem traz a mudança declara a entrada no mesmo PR. Depois da publicação, o comportamento novo já é o da publicada e não conta como mudança. Quando a regra dele tem conferência exata (por exemplo, a conta do relatório da #59 ou a pergunta "É o mesmo trabalho?" da #58), a versão seguinte pode manter a entrada com `"herdada": "x.y.z"` (a versão publicada que trouxe o comportamento): a regra exata continua valendo e a saída mostra `[COMPORTAMENTO DA PUBLICADA x.y.z, conferido pela regra exata ...]`.

- **`RESULTADO: APROVADO`** (saída 0): siga para o instalador.
- **`RESULTADO: REPROVADO (...)`** (saída 1): **não instale**. Copie a saída inteira para quem cuida do código; ela não tem dados privados. Uma regra reprovada é um erro da candidata, ou da base, a corrigir antes do deploy.
- **`Homologação interrompida: ...`**: o verificador não chegou a comparar, por exemplo por uma pasta errada ou falta de espaço. Nada foi instalado. A mesma linha diz se a cópia foi apagada. Corrija a causa e rode de novo.

Na `main` de 24/12/2026, sem o PR #47, a regra `regra_45` reprova: o código no ar oferece turno para trabalho de valor fixo. Esse é o erro da #45 que está na produção. A regra passa a aprovar quando o #47 entrar. Na variação "pago antes do trabalho, sem agenda", a `main` também reprova `turnos_abertos`: ela conta duas vezes o mesmo trabalho, o erro tratado pela #58, que está no branch do #47. Com as mudanças da 3.6.0, a `main` reprova ainda `gravacao`: o formulário lança de novo o trabalho do turno encerrado, sem perguntar, e o trabalho ligado ao turno não segue as decisões da #58 (recebimento de outro valor, comanda depois do encerramento).

## 4. Depois

Não fica nada para apagar: a cópia some no fim de cada execução. Se aparecer "NÃO apagada", apague a pasta indicada (`homologar-*` em `/tmp` ou na pasta de `--trabalho`); ela tem dados privados. `scripts/homologar.py` sai junto com `~/deploy-<versão>` quando essa pasta for apagada, no fim do roteiro da versão.
