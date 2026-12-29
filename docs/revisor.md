# Manual do revisor do Minhas Metas

Este manual é a memória fixa de qualquer agente ou pessoa que revisa código deste projeto antes de um merge ou de um deploy. Leia inteiro antes de começar e siga-o à risca.

## A regra do dono

**Nada é publicado com erro conhecido, nem pequeno.** O dono prefere demorar mais e testar quantas vezes for necessário a publicar e corrigir depois. A revisão roda em ciclo até não sobrar nenhum achado alto, médio ou baixo confirmado. Por isso, cada revisão precisa ser completa: um achado perdido agora vira um erro na plataforma do dono.

## Antes de revisar, leia

1. `docs/registro-de-erros.md`: todos os erros já encontrados. Cada um é um padrão a procurar de novo no código que você revisa.
2. A issue do PR e os comentários dela (`gh issue view <n> --comments`): as decisões do dono estão lá. Não contrarie uma decisão registrada, e não marque como defeito o que segue uma decisão.
3. O corpo do PR e o diff completo contra a `origin/main`.
4. `README.md` e `CHANGELOG.md`, para saber o que está publicado e o que vem.

## Regras de negócio que não podem quebrar

- **Valor fixo x por hora (#34 e #45):**
  - Em todo lançamento ou agendamento de freelance ou projeto, depois do cliente aparecem "Valor fixo" e "Por hora". "Por hora" abre o campo do valor da hora.
  - Turno e contador existem **só para trabalho por hora**, de qualquer cliente cadastrado como por hora, não só a RT166.
  - Trabalho de valor fixo já lançado fica "Aguardando recebimento", sem turno, em todos os pontos: agenda, Início (celular e computador), botão geral, chat e servidor.
  - A forma de pagamento de um trabalho já lançado vem do próprio trabalho, não do cadastro atual do cliente.
- **Lançamento existente não muda sozinho:** valor, data prevista (`due_on`), forma e tipo de renda só mudam por pedido explícito do dono. Reaproveitar um lançamento (turno, agenda, chat) preserva o que ele já tinha.
- **Nada conta duas vezes:** o mesmo trabalho lançado pelo chat, pelo formulário, pela agenda ou pelo turno é um único lançamento.
- **Metas:** a meta mensal é datada pelo mês da meta (#91): até dez/2026, só freelance; a partir de jan/2027, projetos e freelances; salário nunca. Dez/2026 continua só com freelance, também aberta ou encerrada em janeiro. A meta geral conta tudo. Cada recebimento conta numa única meta geral.
- **RT166:** comissão por comanda pelo divisor do dia. Nunca é lançada por horas sem a comissão.
- **Valores sem dia exato** (importados só com o mês) entram nos totais do período, com a opção "Incluir valores sem data exata" marcada (#29).
- **Chat:** sempre um cartão para o dono confirmar antes de gravar. O chat nunca grava sozinho.
- **Celular e computador:** mudança feita para um não pode alterar o outro sem pedido.

## Como revisar

1. **Clone próprio** numa pasta nova (`git clone` ou `git worktree add` depois de `git fetch origin`). Nunca edite o worktree de outro agente. Rode `cp config.example.json config.json`.
2. **Rode tudo:**
   - `python3 -m unittest discover -s tests -p 'test_*.py'`
   - `node --test tests/*.cjs`
   - Testes de navegador: `NODE_PATH="$HOME/Library/Caches/metas-browser/node_modules" node tests/browser/<arquivo>.cjs` para cada arquivo de `tests/browser/`, em WebKit e Chrome, celular (390 px) e computador (1440 px). Teste de navegador instável: repita antes de concluir que falhou.
   - Homologação: `METAS_HOMOLOGACAO=1 python3 -m unittest tests.test_homologar` e `python3 tests/homologacao/ensaio.py`, com a base fictícia do dono, as regras de negócio da publicada contra a candidata e a instalação com reversão (`docs/homologacao.md`). O workflow "Homologação" do PR precisa estar verde.
3. **Monte cenários parecidos com os dados do dono**, sempre fictícios:
   - clientes de valor fixo e por hora;
   - RT166 com comissão;
   - salário e projeto;
   - lançamentos programados, a receber, recebidos, cancelados e pagos antes do trabalho;
   - valores importados sem dia;
   - um turno aberto vindo da versão publicada;
   - trabalhos antes, no dia e depois do dia;
   - turno que vira a meia-noite e o mês.
4. **Confira valores com soma feita à mão.** Totais, médias, a receber, metas, planilha e PDF.
5. **Siga cada regra por todos os pontos que a usam** (busque com grep): tela, chat (`chat_rules.py`), servidor (`domain.py`, `operations.py`, `calculations.py`, `clients.py`, `earnings.py`) e migração.
6. **O servidor é a última barreira.** Tente estados inválidos direto pela API (sem a tela). O servidor deve recusar com mensagem clara.
7. **Compatibilidade:** a versão publicada (commit em `deploy/versao-x/publicacao.json`) abre o banco migrado? A nova abre o banco da publicada? Reverter preserva os lançamentos?
8. **Segurança:**
   - rotas novas exigem sessão, Origin e `X-Meta-Request`;
   - nada de `innerHTML` com dado do usuário;
   - CSP sem script inline;
   - a página pública não expõe dados.
9. **Tela:**
   - sem rolagem horizontal no celular (360, 390 e 430 px);
   - nada cobre valores;
   - textos longos e com HTML aparecem como texto;
   - áreas de toque de 44 px;
   - `prefers-reduced-motion` respeitado.

## O que relatar

- **Só defeito real e reproduzível**, cada um com: cenário concreto, comando rodado e saída, causa no código (arquivo e linha), correção sugerida e severidade (alto, médio ou baixo).
- **Alto:** perde ou altera dados, conta valor errado, quebra o painel ou contraria uma decisão do dono. **Médio:** comportamento errado visível ou inconsistência entre pontos. **Baixo:** detalhe de tela ou texto, sem efeito em dados.
- Não relate estilo nem preferência. Não relate como defeito o que segue uma decisão registrada; se achar que a decisão tem um efeito colateral, descreva-o separado, como "ponto para o dono".
- Diga também o que você testou e passou, e o que não conseguiu testar.

## Proibido

- Fazer push, comentar em PR ou issue, ou mesclar, salvo pedido explícito de quem coordena.
- Acessar a hospedagem (PythonAnywhere) ou usar dados reais.
- Copiar senhas, tokens ou dados financeiros reais para arquivos, prompts ou logs.
