# Histórico de versões

## Próxima versão, depois da 3.4.0 (não publicada)

- **#34 Forma de pagamento por cliente.** Cada cliente de freelance ou projeto tem tipo e forma de pagamento (por hora ou valor fixo). O contador vale para projeto por hora, o lançamento manual aceita horas e cadastra o cliente novo junto, e o chat guiado pergunta como o projeto paga. Na primeira abertura, o banco ganha a coluna `category` em `workplaces` e a tabela `entry_terms`, com backup conferido antes (`data/backups/antes-clientes-*`). Nenhum lançamento existente muda. Para voltar à versão anterior sem perder lançamentos: `scripts/reverter_clientes.py` (passo a passo em `HOSPEDAGEM.md`).
- **Publicação:** precisa de pacote e roteiro próprios. O instalador da 3.4.0 recusa esta versão no ensaio sobre uma base ainda não migrada, porque compara `workplaces` inteira e a coluna nova muda o hash. A lista de `deploy/versao-3.4.0/arquivos.py` inclui `clients.py` só para continuar cobrindo todo módulo que a aplicação carrega; a 3.4.0 deve ser gerada de um commit da `main` anterior a esta mudança.

## 3.4.0 (não publicada)

Reúne tudo o que entrou na `main` depois da última publicação, de 20/11/2026. Como publicar e como voltar atrás: `deploy/versao-3.4.0/ROTEIRO.md`. Nenhum lançamento é alterado pela instalação. A migração só cria tabelas e índices que faltam e reconcilia a agenda.

### Metas

- **#4 Ciclo da meta mensal pelo painel.** No último dia do mês, o dono encerra a meta do mês e cadastra a do mês seguinte, sem mexer em arquivos. Há backup do banco antes de cada confirmação. A fila "Esperando você" deixa de pedir de novo o que já foi recebido ou cancelado.
- **#6 Salário, projeto e freelance separados.** A meta mensal conta só freelance. Salário (como Felhen) e projetos (como NetEasy) contam na meta geral. Os registros mostram o tipo e permitem filtrar por ele.
- **#10 Ciclos da meta geral (2027 em diante).** A meta de 2026 pode ser encerrada a partir do último dia do prazo, com um retrato do resultado. A próxima é criada pelo painel, com valor, início e duração. Cada recebimento conta numa única meta.
- **#17 Limpeza dos backups automáticos de metas.** Ficam os 20 mais recentes e o último de cada mês, para não esgotar o disco da conta gratuita. Cópias manuais nunca são apagadas.
- **#37 Meta geral de 1, 2 e 3 meses.** As durações curtas ficam a um toque, e logo depois vem o passo "Agora a meta deste mês".

### Agenda, turnos e registros

- **#3 Cancelamento de trabalhos antigos.** O botão "Não trabalhei" volta a funcionar com agendas antigas, e o motivo das recusas aparece na tela.
- **#23 Agenda acompanha o lançamento.** Cancelar o lançamento cancela a agenda. Receber conclui a agenda. Agendas que ficaram presas são corrigidas ao abrir o banco.

### Chat

- **#35 Chat por regras.** Lançar, cancelar e consultar por mensagem ("recebi 200 do bar ontem", "quanto falta?"), sempre com um cartão para confirmar. Há passo a passo guiado e uma saudação na primeira abertura de cada dia. Funciona sem IA. A IA, se configurada, só entra quando as regras não entendem.

### Celular e aparência

- **#8 e #9 Painel no celular.** Os controles saem de cima do total, e o texto do anel de progresso cabe no celular.
- **#36 Layout do celular revisado tela por tela**, sem mudar o computador (capturas de 1440 px comparadas, idênticas).
- **#32 Landing sem promessa de "comissão"**, e os estilos do painel fechados a quem não está logado.
- **#38 Landing nova.** `/` mostra para quem é o painel, com demonstração de dados fictícios. A senha fica em `/entrar`. O PR dizia que dependia da aprovação do dono: confirmar antes de publicar.

### Acesso e segurança

- **#33 Login sem bloqueio longo.** A senha é conferida fora da transação do banco de sessões. O bloqueio é fixo: 15 minutos depois da quinta senha errada.
- **#39 Revisão final da `main`:**
  - o mesmo trabalho não conta duas vezes quando é lançado pelo chat ou pelo formulário e depois registrado com o turno;
  - editar a agenda não desfaz a edição feita pela lista;
  - o chat não gera dois cartões quando a mesma mensagem chega por dois processos;
  - o painel continua rápido com muitos registros (índice no histórico de ações);
  - o redirecionamento para HTTPS não aceita quebra de linha no endereço;
  - uma comanda esquecida ainda entra num turno da RT166 já fechado.
- **Revisão das skills sobre a 3.4.0:**
  - editar só o valor de um cartão de salário ou projeto não inventa uma data de trabalho, e a edição envia só o que a pessoa mudou (trocar só a origem não grava o tipo adivinhado pela origem antiga);
  - os atalhos que enviam ("Quanto falta?", "A receber"...) não apagam o que a pessoa estava digitando;
  - quando a IA responde mas falta um dado (data, origem), a pergunta dela chega à conversa e a IA não aparece como falha;
  - a mensagem reenviada enquanto ainda é respondida recebe resposta na hora, sem prender o chat por até 130 s;
  - recebimento adiantado pelo chat para um trabalho da agenda fica ligado a ele ("pago antes"), e o dia dito errado perto de um agendado gera aviso;
  - a tela de senha mostra o motivo do servidor (muitas tentativas ao mesmo tempo, bloqueio);
  - banco de sessões ocupado responde "tente novamente" em vez de mandar o dono para a tela de senha;
  - "Tentar de novo" numa aba aberta durante a publicação vale como repetição da ação já aplicada;
  - o resumo do cartão em "Esperando você" reconhece o local escrito sem acento.

### Manutenção

- **#19 Testes automáticos** em cada PR e na `main` (GitHub Actions, Python 3.13).
- **Pacote e roteiro de publicação da 3.4.0** (`deploy/versao-3.4.0/`): pacote reprodutível com 42 arquivos, instalador com backup e conferência das tabelas financeiras, e reversão só do código.

## 3.3.3 (publicada em 20/11/2026)

Revisão pós-login (painel, abas, meta geral, layout por largura) e texto de "quanto falta" considerando o programado. Registro em `deploy/layout-pos-login/publicacao.json` e `deploy/texto-meta-20261120/publicacao.json`. Código correspondente: commit `1b04026`.
