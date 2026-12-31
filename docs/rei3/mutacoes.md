# Mutações da Rei 3 (3.16.0)

Cada mutação é um defeito posto de propósito no código, um de cada vez; um teste tem de falhar com ele. Este arquivo junta as
mutações de cada fatia (S1a, S1b, S2, S3, S4, S5, S6 e S7), da integração, das correções da terceira revisão e da D13, com o
teste que derrubou cada uma, e o resultado de uma nova rodada contra a versão final da branch.

- **Origem das listas:** os scripts de mutação de cada fatia e da integração (fora do repositório, na pasta de trabalho dos
  agentes), lidos sem mudança; o trecho trocado e o substituto são exatamente os deles.
- **Coluna "Integração":** resultado da rodada de mutações da integração (30/12/2026, 18h33, código integrado de S1 a S7). A S1a
  não guardou log da rodada dela.
- **Coluna "S8 (31/12)":** nova rodada contra o commit `f1669c0` (o código da 3.16.0 naquele momento; depois vieram a D14 e as
  correções da quarta revisão, com seções próprias abaixo), numa cópia exportada do commit, com o arquivo original escrito de volta depois de cada mutação.
- **Testes que caíram:** o grupo de testes da rodada da S8 que falhou com a mutação (o mesmo grupo que a fatia usou).
- **Resumo:** das 131 mutações guardadas das fatias e da integração, 128 derrubaram na rodada da S8, 2 que não se aplicavam mais
  (o trecho mudou depois) derrubaram refeitas sobre o código atual e 1 sobreviveu por ser equivalente (S4, explicação na
  tabela). As 13 da D13 e as 2 extras derrubaram; das 10 correções da terceira revisão revertidas, 9 derrubaram e 1 não se
  aplicava mais e foi refeita como mutação (derrubou). A rodada das 19 mais importantes está na última seção.


## S1a: conversa (Outra empresa, consultas, simulação, D12)

| # | Mutação | Arquivo | Testes que caíram (S8) | Integração | S8 (31/12) |
| --- | --- | --- | --- | --- | --- |
| 1 | tirar "Outra" | `chat_rules.py` | `tests/test_rei3_conversa.py` | sem log | derrubou |
| 2 | filtro vira "freela primeiro" | `chat_rules.py` | `tests/test_rei3_conversa.py` | sem log | derrubou |
| 3 | "Central 200 amanhã" oferece "Já recebi" | `chat_rules.py` | `tests/test_rei3_conversa.py` | sem log | derrubou |
| 4 | "do bar" volta ao total | `chat_rules.py` | `tests/test_rei3_conversa.py` | sem log | derrubou |
| 5 | asks_progress aceita "lança 200" | `chat_rules.py` | `tests/test_rei3_conversa.py` | sem log | derrubou |
| 6 | nome de salário vira freelance | `chat_rules.py` | `tests/test_rei3_conversa.py` | sem log | derrubou |
| 7 | simulação com prazo volta a somar | `chat_rules.py` | `tests/test_rei3_conversa.py` | sem log | derrubou |
| 8 | D12 invertido | `chat_rules.py` | `tests/test_rei3_conversa.py` | sem log | derrubou |
| 9 | comissão não perguntada | `chat_rules.py` | `tests/test_rei3_conversa.py` | sem log | derrubou |
| 10 | empresa nova sem forma e valor | `chat_rules.py` | `tests/test_rei3_conversa.py` | sem log | derrubou |
| 11 | turnos sem ceil | `chat_rules.py` | `tests/test_rei3_conversa.py` | sem log | derrubou |
| 12 | "Outro local" some do contador | `chat_rules.py` | `tests/test_rei3_conversa.py` | sem log | derrubou |

## S1b: cadastro pelo Rei, nomes no chat, "igual ao de sexta"

| # | Mutação | Arquivo | Testes que caíram (S8) | Integração | S8 (31/12) |
| --- | --- | --- | --- | --- | --- |
| 1 | hora 0 aceita no cadastro | `chat_rules.py` | `tests/test_rei3_cadastro_chat.py`, `tests/test_rei3_conversa.py`, `tests/test_rei3_corpus.py` | derrubou | derrubou |
| 2 | aproximado vai direto ao cartão | `chat_rules.py` | `tests/test_rei3_cadastro_chat.py`, `tests/test_rei3_conversa.py`, `tests/test_rei3_corpus.py` | derrubou | derrubou, adaptada (o trecho mudou em e8ae87c e eed7431) |
| 3 | [Só dessa vez] também ensina o apelido | `chat_rules.py` | `tests/test_rei3_cadastro_chat.py`, `tests/test_rei3_conversa.py`, `tests/test_rei3_corpus.py` | derrubou | derrubou |
| 4 | [Sim, sempre] sem conferir alias_ok | `chat_rules.py` | `tests/test_rei3_cadastro_chat.py`, `tests/test_rei3_conversa.py`, `tests/test_rei3_corpus.py` | derrubou | derrubou |
| 5 | igual ao de sexta copia a situação | `chat_rules.py` | `tests/test_rei3_cadastro_chat.py`, `tests/test_rei3_conversa.py`, `tests/test_rei3_corpus.py` | derrubou | derrubou |
| 6 | igual ao de sexta não pergunta a data do recebido | `chat_rules.py` | `tests/test_rei3_cadastro_chat.py`, `tests/test_rei3_conversa.py`, `tests/test_rei3_corpus.py` | derrubou | derrubou |
| 7 | igual ao de sexta copia valor com comissão | `chat_rules.py` | `tests/test_rei3_cadastro_chat.py`, `tests/test_rei3_conversa.py`, `tests/test_rei3_corpus.py` | derrubou | derrubou |
| 8 | igual ao de sexta copia valor por hora | `chat_rules.py` | `tests/test_rei3_cadastro_chat.py`, `tests/test_rei3_conversa.py`, `tests/test_rei3_corpus.py` | derrubou | derrubou |
| 9 | ajuda não sobe de nível | `chat_rules.py` | `tests/test_rei3_cadastro_chat.py`, `tests/test_rei3_conversa.py`, `tests/test_rei3_corpus.py` | derrubou | derrubou |
| 10 | [Ainda não] promete horário sem pagamento pendente | `chat_rules.py` | `tests/test_rei3_cadastro_chat.py`, `tests/test_rei3_conversa.py`, `tests/test_rei3_corpus.py` | derrubou | derrubou |
| 11 | conflito de tipo do histórico ignorado no cadastro | `chat_rules.py` | `tests/test_rei3_cadastro_chat.py`, `tests/test_rei3_conversa.py`, `tests/test_rei3_corpus.py` | derrubou | derrubou |
| 12 | salário pergunta a forma | `chat_rules.py` | `tests/test_rei3_cadastro_chat.py`, `tests/test_rei3_conversa.py`, `tests/test_rei3_corpus.py` | derrubou | derrubou |
| 13 | atalho presume a forma pelo valor | `chat_rules.py` | `tests/test_rei3_cadastro_chat.py`, `tests/test_rei3_conversa.py`, `tests/test_rei3_corpus.py` | derrubou | derrubou |
| 14 | cadastro grava sem cartão (sem a etapa do prazo) | `chat_rules.py` | `tests/test_rei3_cadastro_chat.py`, `tests/test_rei3_conversa.py`, `tests/test_rei3_corpus.py` | derrubou | derrubou |
| 15 | retomada perde a pergunta | `chat_rules.py` | `tests/test_rei3_cadastro_chat.py`, `tests/test_rei3_conversa.py`, `tests/test_rei3_corpus.py` | derrubou | derrubou |
| 16 | valor de costume deixa de ser o primeiro botão | `chat_rules.py` | `tests/test_rei3_cadastro_chat.py`, `tests/test_rei3_conversa.py`, `tests/test_rei3_corpus.py` | derrubou | derrubou |
| 17 | prazo de costume sem nota no cartão | `chat_rules.py` | `tests/test_rei3_cadastro_chat.py`, `tests/test_rei3_conversa.py`, `tests/test_rei3_corpus.py` | derrubou | derrubou |
| 18 | 'cadastrar um freela de 200' vira cadastro | `chat_rules.py` | `tests/test_rei3_cadastro_chat.py`, `tests/test_rei3_conversa.py`, `tests/test_rei3_corpus.py` | derrubou | derrubou |
| 19 | 'empresa nova' no meio do lançamento abre cadastro | `chat_rules.py` | `tests/test_rei3_cadastro_chat.py`, `tests/test_rei3_conversa.py`, `tests/test_rei3_corpus.py` | derrubou | derrubou |
| 20 | consulta com erro de digitação volta ao 'não achei' | `chat_rules.py` | `tests/test_rei3_cadastro_chat.py`, `tests/test_rei3_conversa.py`, `tests/test_rei3_corpus.py` | derrubou | derrubou |

## S2: resolvedor de nomes e conferências do cadastro

| # | Mutação | Arquivo | Testes que caíram (S8) | Integração | S8 (31/12) |
| --- | --- | --- | --- | --- | --- |
| 1 | aproximado gera cartão | `rei_names.py` | `tests/test_rei3_nomes.py`, `tests/test_rei3_cadastro.py` | derrubou | derrubou |
| 2 | apelido vence nome exato | `rei_names.py` | `tests/test_rei3_nomes.py`, `tests/test_rei3_cadastro.py` | derrubou | derrubou |
| 3 | limite 1 em 3 letras | `rei_names.py` | `tests/test_rei3_nomes.py`, `tests/test_rei3_cadastro.py` | derrubou | derrubou |
| 4 | dígito aproximado | `rei_names.py` | `tests/test_rei3_nomes.py`, `tests/test_rei3_cadastro.py` | derrubou | derrubou |
| 5 | ambíguo vira o primeiro | `rei_names.py` | `tests/test_rei3_nomes.py`, `tests/test_rei3_cadastro.py` | derrubou | derrubou |
| 6 | canceladas votam no tipo | `rei_names.py` | `tests/test_rei3_nomes.py`, `tests/test_rei3_cadastro.py` | derrubou | derrubou |
| 7 | sempre oferecido com palavra curta trocada | `rei_names.py` | `tests/test_rei3_nomes.py`, `tests/test_rei3_cadastro.py` | derrubou | derrubou |
| 8 | apelido com dígito | `rei_names.py` | `tests/test_rei3_nomes.py`, `tests/test_rei3_cadastro.py` | derrubou | derrubou |
| 9 | hora 0 aceita | `rei_cadastro.py` | `tests/test_rei3_nomes.py`, `tests/test_rei3_cadastro.py` | derrubou | derrubou |
| 10 | conflito de tipo ignorado | `rei_cadastro.py` | `tests/test_rei3_nomes.py`, `tests/test_rei3_cadastro.py` | derrubou | derrubou |
| 11 | nome do histórico de outro tipo vira o tipo pedido (C6) | `rei_cadastro.py` | `tests/test_rei3_nomes.py`, `tests/test_rei3_cadastro.py` | derrubou | derrubou |
| 12 | salário pergunta forma | `rei_cadastro.py` | `tests/test_rei3_nomes.py`, `tests/test_rei3_cadastro.py` | derrubou | derrubou |
| 13 | prazo 366 aceito | `rei_cadastro.py` | `tests/test_rei3_nomes.py`, `tests/test_rei3_cadastro.py` | derrubou | derrubou |
| 14 | 101 caracteres aceitos | `rei_cadastro.py` | `tests/test_rei3_nomes.py`, `tests/test_rei3_cadastro.py` | derrubou | derrubou |
| 15 | parecido não pergunta | `rei_cadastro.py` | `tests/test_rei3_nomes.py`, `tests/test_rei3_cadastro.py` | derrubou | derrubou |

## S3: hábitos e voz do Rei

| # | Mutação | Arquivo | Testes que caíram (S8) | Integração | S8 (31/12) |
| --- | --- | --- | --- | --- | --- |
| 1 | contar linha em vez de trabalho | `rei_habits.py` | `tests/test_rei3_habitos.py`, `tests/test_rei3_voz.py`, `tests/test_rei3_contratos.py`, `tests/test_rei3_paridade_prazo.cjs` | derrubou | derrubou |
| 2 | aceitar 1 amostra | `rei_habits.py` | `tests/test_rei3_habitos.py`, `tests/test_rei3_voz.py`, `tests/test_rei3_contratos.py` | derrubou | derrubou |
| 3 | incluir data inexata | `rei_habits.py` | `tests/test_rei3_habitos.py`, `tests/test_rei3_voz.py`, `tests/test_rei3_contratos.py`, `tests/test_rei3_paridade_prazo.cjs` | derrubou | derrubou |
| 4 | média do prazo sem ceil | `rei_habits.py` | `tests/test_rei3_habitos.py`, `tests/test_rei3_voz.py`, `tests/test_rei3_contratos.py`, `tests/test_rei3_paridade_prazo.cjs` | derrubou | derrubou |
| 5 | turnos sem ceil | `rei_habits.py` | `tests/test_rei3_habitos.py`, `tests/test_rei3_voz.py`, `tests/test_rei3_contratos.py`, `tests/test_rei3_paridade_prazo.cjs` | derrubou | derrubou |
| 6 | ticket com round do Python | `rei_habits.py` | `tests/test_rei3_habitos.py`, `tests/test_rei3_voz.py`, `tests/test_rei3_contratos.py`, `tests/test_rei3_paridade_prazo.cjs` | derrubou | derrubou |
| 7 | histórico vence o acordo | `rei_habits.py` | `tests/test_rei3_habitos.py`, `tests/test_rei3_voz.py`, `tests/test_rei3_contratos.py` | derrubou | derrubou |
| 8 | acordo de 0 dia ignorado | `rei_habits.py` | `tests/test_rei3_habitos.py`, `tests/test_rei3_voz.py`, `tests/test_rei3_contratos.py` | derrubou | derrubou |
| 9 | hábito reordenar Já recebi | `rei_habits.py` | `tests/test_rei3_habitos.py`, `tests/test_rei3_voz.py`, `tests/test_rei3_contratos.py` | derrubou | derrubou |
| 10 | local por hora com valor de costume | `rei_habits.py` | `tests/test_rei3_habitos.py`, `tests/test_rei3_voz.py`, `tests/test_rei3_contratos.py` | derrubou | derrubou |
| 11 | igual ao de sexta copia valor de hora | `rei_habits.py` | `tests/test_rei3_habitos.py`, `tests/test_rei3_voz.py`, `tests/test_rei3_contratos.py` | derrubou | derrubou |
| 12 | igual ao de sexta com cancelado | `rei_habits.py` | `tests/test_rei3_habitos.py`, `tests/test_rei3_voz.py`, `tests/test_rei3_contratos.py` | derrubou | derrubou |
| 13 | sorteio pelo relógio | `rei_voice.py` | `tests/test_rei3_habitos.py`, `tests/test_rei3_voz.py`, `tests/test_rei3_contratos.py` | derrubou | derrubou |
| 14 | emoji sem pedir | `rei_voice.py` | `tests/test_rei3_habitos.py`, `tests/test_rei3_voz.py`, `tests/test_rei3_contratos.py` | derrubou | derrubou |
| 15 | dois emoji | `rei_voice.py` | `tests/test_rei3_habitos.py`, `tests/test_rei3_voz.py`, `tests/test_rei3_contratos.py` | derrubou | derrubou |
| 16 | quase lá com 80% | `rei_voice.py` | `tests/test_rei3_habitos.py`, `tests/test_rei3_voz.py`, `tests/test_rei3_contratos.py` | derrubou | derrubou |
| 17 | quase lá conta o previsto | `rei_voice.py` | `tests/test_rei3_habitos.py`, `tests/test_rei3_voz.py`, `tests/test_rei3_contratos.py` | derrubou | derrubou |
| 18 | quase lá com meta batida | `rei_voice.py` | `tests/test_rei3_habitos.py`, `tests/test_rei3_voz.py`, `tests/test_rei3_contratos.py` | derrubou | derrubou |
| 19 | frase com til | `rei_voice.py` | `tests/test_rei3_habitos.py`, `tests/test_rei3_voz.py`, `tests/test_rei3_contratos.py` | derrubou | derrubou |
| 20 | frase com flexão de gênero | `rei_voice.py` | `tests/test_rei3_habitos.py`, `tests/test_rei3_voz.py`, `tests/test_rei3_contratos.py` | derrubou | derrubou |
| 21 | só 6 frases | `rei_voice.py` | `tests/test_rei3_habitos.py`, `tests/test_rei3_voz.py`, `tests/test_rei3_contratos.py` | derrubou | derrubou |

## S4: servidor (gravações, payday, Visão atual, Desfazer)

| # | Mutação | Arquivo | Testes que caíram (S8) | Integração | S8 (31/12) |
| --- | --- | --- | --- | --- | --- |
| 1 | acordo fora da transação | `domain.py` | `tests/test_rei3_dados.py` | derrubou | derrubou |
| 2 | INSERT OR REPLACE no apelido | `domain.py` | `tests/test_rei3_dados.py` | derrubou | derrubou |
| 3 | Editar mantém o apelido | `domain.py` | `tests/test_rei3_dados.py` | derrubou | derrubou |
| 4 | payday no GET | `server.py` | `tests/test_rei3_payday_rota.py`, `tests/test_rei3_rotas_meta.py` | derrubou | derrubou |
| 5 | payday sem trava de horário | `domain.py` | `tests/test_rei3_payday_rota.py` | derrubou | derrubou |
| 6 | payday interrompe o passo a passo | `domain.py` | `tests/test_rei3_payday_rota.py` | derrubou | derrubou |
| 7 | Desfazer do cadastro usa a entidade 'workplace' | `domain.py` | `tests/test_rei3_dados.py` | derrubou | derrubou |
| 8 | Desfazer remove cadastro em uso | `operations.py` | `tests/test_rei3_dados.py` | derrubou | derrubou |
| 9 | overview_message_id numa pergunta | `rei_state.py` | `tests/test_rei3_dados.py` | derrubou | derrubou |
| 10 | ticket_delete fora da lista | `rei_state.py` | `tests/test_rei3_dados.py` | derrubou | derrubou |
| 11 | payday sem a marca do horário (duas chamadas gravam duas) | `domain.py` | equivalente: a mensagem tem `request_key` única (`payday:<dia>:<HH>`) e o `INSERT OR IGNORE` com `rowcount` já impede a segunda gravação; mensagens nunca são apagadas, então a conferência da marca antes da mensagem é só uma segunda trava | sobreviveu | sobreviveu |
| 12 | salário removido com DELETE | `domain.py` | `tests/test_rei3_dados.py` | derrubou | derrubou |

## S5: pagamentos do dia, local parado e frase extra

| # | Mutação | Arquivo | Testes que caíram (S8) | Integração | S8 (31/12) |
| --- | --- | --- | --- | --- | --- |
| 1 | agendado por hora entra no payday | `rei_initiatives.py` | `tests/test_rei3_pagamentos_dia.py`, `tests/test_rei3_iniciativas.py`, `tests/test_rei3_comemoracao.py`, `tests/test_rei2_iniciativas.py` | derrubou | derrubou |
| 2 | due_on < hoje no payday | `rei_initiatives.py` | `tests/test_rei3_pagamentos_dia.py`, `tests/test_rei3_iniciativas.py`, `tests/test_rei3_comemoracao.py`, `tests/test_rei2_iniciativas.py` | derrubou | derrubou |
| 3 | ignorar checked_today | `rei_initiatives.py` | `tests/test_rei3_pagamentos_dia.py`, `tests/test_rei3_iniciativas.py`, `tests/test_rei3_comemoracao.py`, `tests/test_rei2_iniciativas.py` | derrubou | derrubou |
| 4 | dois botões iguais (sem agrupar) | `rei_messages.py` | `tests/test_rei3_pagamentos_dia.py`, `tests/test_rei3_iniciativas.py`, `tests/test_rei3_comemoracao.py`, `tests/test_rei2_iniciativas.py` | derrubou | derrubou |
| 5 | dois botões iguais (sem conferir rótulo) | `rei_messages.py` | `tests/test_rei3_pagamentos_dia.py`, `tests/test_rei3_iniciativas.py`, `tests/test_rei3_comemoracao.py`, `tests/test_rei2_iniciativas.py` | derrubou | derrubou |
| 6 | mais de 8 botões | `rei_messages.py` | `tests/test_rei3_pagamentos_dia.py`, `tests/test_rei3_iniciativas.py`, `tests/test_rei3_comemoracao.py`, `tests/test_rei2_iniciativas.py` | derrubou | derrubou |
| 7 | forma curta nunca usada | `rei_messages.py` | `tests/test_rei3_pagamentos_dia.py`, `tests/test_rei3_iniciativas.py`, `tests/test_rei3_comemoracao.py`, `tests/test_rei2_iniciativas.py` | derrubou | derrubou |
| 8 | horário anterior ao bom dia vale | `rei_initiatives.py` | `tests/test_rei3_pagamentos_dia.py`, `tests/test_rei3_iniciativas.py`, `tests/test_rei3_comemoracao.py`, `tests/test_rei2_iniciativas.py` | derrubou | derrubou |
| 9 | primeiro acesso depois das 19h sem pagamentos | `rei_initiatives.py` | `tests/test_rei3_pagamentos_dia.py`, `tests/test_rei3_iniciativas.py`, `tests/test_rei3_comemoracao.py`, `tests/test_rei2_iniciativas.py` | derrubou | derrubou |
| 10 | horários perdidos geram mensagem | `rei_initiatives.py` | `tests/test_rei3_pagamentos_dia.py`, `tests/test_rei3_iniciativas.py`, `tests/test_rei3_comemoracao.py`, `tests/test_rei2_iniciativas.py` | derrubou | derrubou |
| 11 | Sem lembretes não desliga o payday | `rei_initiatives.py` | `tests/test_rei3_pagamentos_dia.py`, `tests/test_rei3_iniciativas.py`, `tests/test_rei3_comemoracao.py`, `tests/test_rei2_iniciativas.py` | derrubou | derrubou |
| 12 | botão de item recebido continua | `rei_messages.py` | `tests/test_rei3_pagamentos_dia.py`, `tests/test_rei3_iniciativas.py`, `tests/test_rei3_comemoracao.py`, `tests/test_rei2_iniciativas.py` | derrubou | derrubou |
| 13 | local parado antes de 08/01 | `rei_initiatives.py` | `tests/test_rei3_pagamentos_dia.py`, `tests/test_rei3_iniciativas.py`, `tests/test_rei3_comemoracao.py`, `tests/test_rei2_iniciativas.py` | derrubou | derrubou |
| 14 | local parado ignora sugestões recentes | `rei_initiatives.py` | `tests/test_rei3_pagamentos_dia.py`, `tests/test_rei3_iniciativas.py`, `tests/test_rei3_comemoracao.py`, `tests/test_rei2_iniciativas.py` | derrubou | derrubou |
| 15 | local parado com agenda futura | `rei_initiatives.py` | `tests/test_rei3_iniciativas.py` | derrubou | derrubou, adaptada (o trecho mudou na D13) |
| 16 | local parado sem mínimo de 14 dias | `rei_initiatives.py` | `tests/test_rei3_pagamentos_dia.py`, `tests/test_rei3_iniciativas.py`, `tests/test_rei3_comemoracao.py`, `tests/test_rei2_iniciativas.py` | derrubou | derrubou |
| 17 | itens de hoje no bom dia | `rei_initiatives.py` | `tests/test_rei3_pagamentos_dia.py`, `tests/test_rei3_iniciativas.py`, `tests/test_rei3_comemoracao.py`, `tests/test_rei2_iniciativas.py` | derrubou | derrubou |
| 18 | recorde com projeto ou salário | `rei_events.py` | `tests/test_rei3_pagamentos_dia.py`, `tests/test_rei3_iniciativas.py`, `tests/test_rei3_comemoracao.py`, `tests/test_rei2_iniciativas.py` | derrubou | derrubou |
| 19 | recorde com previsto | `rei_events.py` | `tests/test_rei3_pagamentos_dia.py`, `tests/test_rei3_iniciativas.py`, `tests/test_rei3_comemoracao.py`, `tests/test_rei2_iniciativas.py` | derrubou | derrubou |
| 20 | recorde sem antes <= maior anterior | `rei_events.py` | `tests/test_rei3_pagamentos_dia.py`, `tests/test_rei3_iniciativas.py`, `tests/test_rei3_comemoracao.py`, `tests/test_rei2_iniciativas.py` | derrubou | derrubou |
| 21 | recorde com 2 meses | `rei_events.py` | `tests/test_rei3_pagamentos_dia.py`, `tests/test_rei3_iniciativas.py`, `tests/test_rei3_comemoracao.py`, `tests/test_rei2_iniciativas.py` | derrubou | derrubou |
| 22 | repetição sem frase | `rei_events.py` | `tests/test_rei3_pagamentos_dia.py`, `tests/test_rei3_iniciativas.py`, `tests/test_rei3_comemoracao.py`, `tests/test_rei2_iniciativas.py` | derrubou | derrubou |
| 23 | repetição depois de desfazer | `rei_events.py` | `tests/test_rei3_pagamentos_dia.py`, `tests/test_rei3_iniciativas.py`, `tests/test_rei3_comemoracao.py`, `tests/test_rei2_iniciativas.py` | derrubou | derrubou |
| 24 | duas frases na mesma escrita (primeiro local vence o recorde) | `rei_events.py` | `tests/test_rei3_pagamentos_dia.py`, `tests/test_rei3_iniciativas.py`, `tests/test_rei3_comemoracao.py`, `tests/test_rei2_iniciativas.py` | derrubou | derrubou |
| 25 | volta com menos de 21 dias | `rei_events.py` | `tests/test_rei3_pagamentos_dia.py`, `tests/test_rei3_iniciativas.py`, `tests/test_rei3_comemoracao.py`, `tests/test_rei2_iniciativas.py` | derrubou | derrubou |
| 26 | primeiro local conta salário | `rei_events.py` | `tests/test_rei3_pagamentos_dia.py`, `tests/test_rei3_iniciativas.py`, `tests/test_rei3_comemoracao.py`, `tests/test_rei2_iniciativas.py` | derrubou | derrubou |
| 27 | frase extra quebra a escrita | `rei_events.py` | `tests/test_rei3_pagamentos_dia.py`, `tests/test_rei3_iniciativas.py`, `tests/test_rei3_comemoracao.py`, `tests/test_rei2_iniciativas.py` | derrubou | derrubou |

## S6: chat na tela

| # | Mutação | Arquivo | Testes que caíram (S8) | Integração | S8 (31/12) |
| --- | --- | --- | --- | --- | --- |
| 1 | Enter envia na composição | `static/presentation.js` | `tests/*.cjs` | derrubou | derrubou |
| 2 | Visão atual em toda última mensagem / em qualquer mensagem | `static/presentation.js` | `tests/*.cjs` | derrubou | derrubou |
| 3 | som com Sons desligado | `static/emotion.js` | `tests/*.cjs` | derrubou | derrubou |
| 4 | bolhas com movimento reduzido | `static/assistant.js` | `tests/*.cjs` | derrubou | derrubou |
| 5 | ReiSync sem chamada ao payday | `static/rei-sync.js` | `tests/*.cjs` | derrubou | derrubou |
| 6 | payday repetido no redesenho (chave liberada antes do estado) | `static/rei-sync.js` | `tests/*.cjs` | derrubou | derrubou |
| 7 | payday com Lembretes desligados | `static/rei-sync.js` | `tests/*.cjs` | derrubou | derrubou |
| 8 | Descartar volta a ser botão Cancelar | `static/assistant.js` | `tests/*.cjs` | derrubou | derrubou |
| 9 | link de painel enviado ao chat | `static/assistant.js` | `tests/*.cjs` | derrubou | derrubou |
| 10 | Corrigir do cadastro manda campos não mexidos | `static/assistant.js` | `tests/*.cjs` | derrubou | derrubou |

## S7: Empresas e ajustes, Lembretes e meta batida

| # | Mutação | Arquivo | Testes que caíram (S8) | Integração | S8 (31/12) |
| --- | --- | --- | --- | --- | --- |
| 1 | [Remover] sem confirmação | `static/rei-screens.js` | `tests/browser/rei3-ajustes.cjs` | derrubou | derrubou |
| 2 | lista com removed_at | `static/rei-screens.js` | `tests/test_rei3_ajustes.cjs`, `tests/test_celebration.cjs`, `tests/test_rei2_telas.cjs`; o teste unitário `tests/test_rei2_telas.cjs` derruba; no navegador com servidor real o servidor já tira os removidos do estado, então a mutação não muda a tela | sobreviveu | derrubou |
| 3 | falha de rede tira a linha | `static/rei-screens.js` | `tests/browser/rei3-ajustes.cjs` | derrubou | derrubou |
| 4 | texto dos Lembretes sem os horários do dia | `static/rei-screens.js` | `tests/test_rei3_ajustes.cjs`, `tests/test_celebration.cjs`, `tests/test_rei2_telas.cjs`, `tests/browser/rei3-ajustes.cjs` | derrubou | derrubou |
| 5 | Cadastrar pelo Rei com outro texto | `static/experience.js` | `tests/browser/rei3-ajustes.cjs` | derrubou | derrubou |
| 6 | [Subir meta] não abre o formulário | `static/celebration.js` | `tests/browser/rei3-meta-batida.cjs` | derrubou | derrubou |
| 7 | [Subir meta] na tela dos marcos gerais | `static/celebration.js` | `tests/browser/rei3-meta-batida.cjs` | derrubou | derrubou |
| 8 | [Continuar] no lugar de [Manter meta] | `static/celebration.js` | `tests/test_rei3_ajustes.cjs`, `tests/test_celebration.cjs`, `tests/test_rei2_telas.cjs`, `tests/browser/rei3-meta-batida.cjs` | derrubou | derrubou |

## Integração

| # | Mutação | Arquivo | Testes que caíram (S8) | Integração | S8 (31/12) |
| --- | --- | --- | --- | --- | --- |
| 1 | import de operations no topo de rei_initiatives (ciclo) | `rei_initiatives.py` | `tests/test_rei3_integracao.py` | derrubou | derrubou |
| 2 | [Ver mensagem pronta] sem resposta | `chat_rules.py` | `tests/test_rei3_integracao.py` | derrubou | derrubou |
| 3 | [Agora não] responde dentro de um lançamento | `chat_rules.py` | `tests/test_rei3_integracao.py` | derrubou | derrubou |
| 4 | #novo-lancamento deixa de ser link de painel | `static/presentation.js` | `tests/test_rei3_chat_tela.cjs` | derrubou | derrubou |
| 5 | resumo do cartão no cliente com o texto antigo | `static/presentation.js` | `tests/test_rei3_resumo.cjs` | derrubou | derrubou |
| 6 | hora do payday só com isinstance(datetime) | `rei_initiatives.py` | `tests/browser/rei3-meta-batida.cjs` | derrubou | derrubou |

## D13: [Não sugerir mais esse local]

Mutações do relatório da D13 (`rei_place_off:base:`), rodadas de novo na S8.

| # | Mutação | Arquivo | Testes rodados | S8 (31/12) |
| --- | --- | --- | --- | --- |
| M1 | idle_places ignora places_off | `rei_initiatives.py` | `tests/test_rei3_local_off.py`, `tests/test_rei3_rotas_meta.py` | derrubou |
| M2 | marca ativa sobrescrita | `domain.py` | `tests/test_rei3_local_off.py`, `tests/test_rei3_rotas_meta.py` | derrubou |
| M3 | Voltar a sugerir apaga a linha | `domain.py` | `tests/test_rei3_local_off.py`, `tests/test_rei3_rotas_meta.py` | derrubou |
| M4 | reativar sem history | `domain.py` | `tests/test_rei3_local_off.py`, `tests/test_rei3_rotas_meta.py` | derrubou |
| M5 | bom dia sem o botão | `rei_messages.py` | `tests/test_rei3_local_off.py`, `tests/test_rei3_rotas_meta.py` | derrubou |
| M6 | local desconhecido aceito | `domain.py` | `tests/test_rei3_local_off.py`, `tests/test_rei3_rotas_meta.py` | derrubou |
| M7 | só sem rascunho | `server.py` | `tests/test_rei3_local_off.py`, `tests/test_rei3_rotas_meta.py` | derrubou |
| M8 | marca sem a transação da resposta (nada gravado) | `server.py` | `tests/test_rei3_local_off.py`, `tests/test_rei3_rotas_meta.py` | derrubou |
| M9 | lista mostra removidos | `static/rei-screens.js` | `tests/test_rei3_ajustes.cjs` | derrubou |
| M10 | Voltar a sugerir sem request_key | `static/rei-screens.js` | `tests/browser/rei3-local-off.cjs` | derrubou |
| M11 | carry sem o nome | `rei_messages.py` | `tests/test_rei3_local_off.py`, `tests/test_rei3_rotas_meta.py` | derrubou |

## D14: cada horário conta só o que já era a receber nele (31/12)

Achado tempo-payday-fora-do-horario, decisão D14 do dono. Cada mutação aplicada sozinha, testes rodados e o código restaurado (script fora do repositório). Python 3.9.

| # | Mutação | Arquivo | Testes rodados | 31/12 |
| --- | --- | --- | --- | --- |
| M1 | payday_items ignora o horário (`at`) | `rei_initiatives.py` | `tests/test_rei3_pagamentos_dia.py`, `tests/test_rei3_payday_rota.py` | derrubou (12 testes) |
| M2 | estado conta os itens de agora no último horário | `rei_state.py` | `tests/test_rei3_pagamentos_dia.py`, `tests/test_rei3_payday_rota.py` | derrubou (7) |
| M3 | mensagem do horário lista os itens de agora | `rei_messages.py` | `tests/test_rei3_pagamentos_dia.py`, `tests/test_rei3_payday_rota.py` | derrubou (3) |
| M4 | primeiro acesso depois das 19h com os itens de agora | `domain.py` | `tests/test_rei3_pagamentos_dia.py`, `tests/test_rei3_payday_rota.py` | sobreviveu (equivalente, abaixo) |
| M5 | `pending_since` sem o `changed_at` | `rei_initiatives.py` | `tests/test_rei3_pagamentos_dia.py`, `tests/test_rei3_payday_rota.py` | derrubou (3) |
| M6 | horário ilegível conta sempre | `rei_initiatives.py` | `tests/test_rei3_pagamentos_dia.py`, `tests/test_rei3_payday_rota.py` | derrubou (2) |
| M7 | `payday_schedule` ignora `slot_has_items` | `rei_initiatives.py` | `tests/test_rei3_pagamentos_dia.py`, `tests/test_rei3_payday_rota.py` | derrubou (1) |
| M8 | trava de defesa do estado com os itens de agora | `rei_state.py` | `tests/test_rei3_pagamentos_dia.py`, `tests/test_rei3_payday_rota.py` | sobreviveu (equivalente, abaixo) |
| M9 | lançado no instante do horário (13:00:00) não conta nele | `rei_initiatives.py` | `tests/test_rei3_pagamentos_dia.py`, `tests/test_rei3_payday_rota.py` | derrubou (1) |

## Terceira revisão (30/12): correções revertidas

Para cada correção, o código do commit volta ao de antes (o patch aplicado ao contrário, só nos arquivos de código) e os testes do
commit rodam.

| Commit | Achado e o que volta | Testes | S8 (31/12) |
| --- | --- | --- | --- |
| `5783ce0` | dados-01: salário guardado volta a ser nome desconhecido | `tests/test_rei3_revisao.py` | derrubou |
| `633b549` | dados-02: "igual ao de sexta" decide a forma pelo turno | `tests/test_rei3_revisao.py` | derrubou |
| `72d6595` | conversa-03: "1,200" aceito como valor do cadastro | `tests/test_rei3_revisao.py` | derrubou |
| `81a2306` | conversa-08: simulação soma recebido e programado | `tests/test_rei3_revisao.py`, `tests/test_chat_rules.py` | o patch não volta sozinho (o mesmo trecho mudou em `6964c62`); refeita como mutação: "cobre a meta" com o programado em vez do recebido, derrubou |
| `5376da8` | conversa-06: "frela" vira nome aproximado ou apelido | `tests/test_rei3_revisao.py` | derrubou |
| `b87792e` | tempo-ainda-nao-bom-dia: [Ainda não] promete o próximo horário | `tests/test_rei3_revisao.py` | derrubou |
| `862cd29` | tempo-relogio-atrasado: vencimentos no relógio do aparelho | `tests/test_rei3_sync.cjs`, `tests/test_rei2_sync.cjs` | derrubou |
| `782e341` | tempo-retry-relogio-adiantado: nova tentativa no relógio do aparelho | `tests/test_rei3_sync.cjs` | derrubou |
| `d06c5ea` | tela-divisor-nova-com-chat-aberto | `tests/test_rei3_chat_tela.cjs` | derrubou |
| `eed7431` | apelido gravado normalizado, não como foi digitado | `tests/test_rei3_revisao.py` | derrubou |

As outras correções da terceira revisão (`f6764f8`, `71466e1`, `b5d831a`, `003e1ae`, `8cb10f6`, `2f86c09`, `6964c62`, `e8ae87c`, `b4aacfe`, `34951a6`, `572c5c5`) têm o teste do achado em `tests/test_rei3_revisao.py`, `tests/browser/rei3-salario.cjs`, `tests/test_rei3_resumo.cjs` ou `tests/test_rei3_chat_tela.cjs`, que passam na suíte inteira; não foram revertidas uma a uma nesta rodada.

## Rodada das mais importantes contra o HEAD

As que protegem dinheiro, gravação e as decisões do dono, rodadas primeiro e com os testes do contrato (`tests/test_rei3_rotas_meta.py` confere a tabela `meta` antes e depois em todas as rotas).

| Parte | Mutação | Testes | S8 (31/12) |
| --- | --- | --- | --- |
| S4 | payday gravado no GET /api/state | `tests/test_rei3_payday_rota.py`, `tests/test_rei3_rotas_meta.py` | derrubou |
| S4 | salário removido com DELETE | `tests/test_rei3_dados.py` | derrubou |
| S4 | apelido gravado por cima (INSERT OR REPLACE) | `tests/test_rei3_dados.py` | derrubou |
| S4 | Desfazer do cadastro apaga empresa em uso | `tests/test_rei3_dados.py` | derrubou |
| S4 | acordo do cadastro fora da transação | `tests/test_rei3_dados.py` | derrubou |
| S4 | payday sem a marca do horário (sobrevivente da integração) | `tests/test_rei3_payday_rota.py`, `tests/test_rei3_dados.py`, `tests/test_rei3_integracao.py` | sobreviveu (equivalente, ver S4) |
| S5 | agendado entra nos pagamentos do dia (D5) | `tests/test_rei3_pagamentos_dia.py`, `tests/test_rei3_iniciativas.py` | derrubou |
| S5 | recorde do mês conta o previsto | `tests/test_rei3_comemoracao.py` | derrubou |
| S5 | primeiro acesso depois das 19h sem os pagamentos (D7) | `tests/test_rei3_pagamentos_dia.py`, `tests/test_rei3_iniciativas.py` | derrubou |
| S2 | nome aproximado vai direto ao cartão (D9) | `tests/test_rei3_nomes.py`, `tests/test_rei3_cadastro.py` | derrubou |
| S1b | [Só dessa vez] também ensina o apelido (D9) | `tests/test_rei3_cadastro_chat.py`, `tests/test_rei3_conversa.py`, `tests/test_rei3_corpus.py` | derrubou |
| S1a | "quanto falta?" invertido (D12) | `tests/test_rei3_conversa.py` | derrubou |
| S6 | Enter envia durante a composição (D8) | `tests/test_rei3_chat_tela.cjs`, `tests/test_rei3_sync.cjs`, `tests/test_rei3_resumo.cjs` | derrubou |
| S6 | pagamentos do dia com Lembretes desligados | `tests/test_rei3_sync.cjs`, `tests/test_rei2_sync.cjs` | derrubou |
| integração | ciclo de import (operations no topo de rei_initiatives) | `tests/test_rei3_integracao.py` | derrubou |
| D13 | local fora das sugestões volta ao bom dia | `tests/test_rei3_local_off.py` | derrubou |
| D13 | marca ativa sobrescrita pelo botão velho | `tests/test_rei3_local_off.py` | derrubou |
| D13 | [Voltar a sugerir] apaga a linha (DELETE) | `tests/test_rei3_local_off.py` | derrubou |
| S7 | lista de apelidos mostra os removidos (sobrevivente no navegador) | `tests/browser/rei3-ajustes.cjs` | sobreviveu no navegador; no teste unitário `tests/test_rei3_ajustes.cjs` e `tests/test_rei2_telas.cjs`, derrubou |

## Quarta revisão (31/12): correções revertidas

Para cada correção, só o código do commit (`chat_rules.py` ou `static/app.js`) volta ao de antes, aplicado ao contrário sobre o
HEAD da rodada de correção, e o teste do achado roda; depois o arquivo é restaurado. Python 3.9.

| Commit | Achado e o que volta | Teste | 31/12 |
| --- | --- | --- | --- |
| `ea46479` | conversa-r1-03: "R$" solto volta a entrar no nome | `tests/test_rei3_revisao4.py` (`CadastroMoneySignEndsTheNameTest`) | o patch não volta sozinho (o trecho mudou em `5a6abb7`); refeita como mutação (tirar `word in ("r$", "$")`), derrubou |
| `dfb1945` | conversa-r1-05: "todo dia" e "mensal" voltam ao nome | `tests/test_rei3_revisao4.py` (`CadastroPeriodIsNotNameTest`) | o patch não volta sozinho (o trecho mudou em `5a6abb7`); refeita como mutação (sem as duas paradas em `_cad_period_at`), derrubou |
| `5a6abb7` | conversa-r1-04: "local" não diz freela e o tipo no meio corta o nome | `tests/test_rei3_revisao4.py` (`CadastroLocalNounTest`) | derrubou |
| `7178b16` | conversa-r1-09: desistência só com a frase exata | `tests/test_rei3_revisao4.py` (`CadastroQuitWithComplementTest`) | derrubou |
| `d4081a1` | conversa-r1-01: número do nome troca o valor | `tests/test_rei3_revisao4.py` (`OtherCompanyNameWithNumberTest`) | derrubou |
| `ed74465` | dados-r4-02: frase de lançamento sem valor vira nome do cadastro | `tests/test_rei3_revisao4.py` (`LaunchSentenceLeavesTheCadastroTest`) | derrubou |
| `53aac5d` | conversa-r1-02: nome novo com valor vira lançamento da única origem | `tests/test_rei3_revisao4.py` (`NewNameWithValueIsNotAnotherCompanyTest`) | derrubou |
| `07b12d5` | conversa-r1-06: "até 10 de janeiro" sem prazo | `tests/test_rei3_revisao4.py` (`SimulationWrittenMonthDeadlineTest`) | derrubou |
| `7ef0046` | conversa-r1-07: quantidade por extenso ignorada | `tests/test_rei3_revisao4.py` (`SimulationSpokenCountTest`) | derrubou |
| `31a5206` | conversa-r1-08: "igual ao de sexta com 250" usa sexta como data | `tests/test_rei3_revisao4.py` (`LikeWithSaidValueTest`) | derrubou |
| `d851375` | dados-r4-01: simulação abate da meta geral encerrada | `tests/test_rei3_revisao4.py` (`SimulationAfterTheGoalDeadlineTest`) | derrubou |
| `dd39504` | tempo-ainda-nao-promete-19h: promessa com o horário devido | `tests/test_rei3_revisao4.py` (`NotYetWhileTheSlotIsDueTest`) | derrubou |
| `fd890a9` | tela-salario-form-some-no-redesenho e dados-r4-04: redesenho fecha o [Editar] e o [Remover] | `tests/browser/rei3-salario.cjs` | derrubou (TimeoutError: o formulário some depois do estado novo) |

## Quinta revisão (31/12, rodada 2 da correção): correções revertidas

Como na quarta revisão: só o código do commit (`chat_rules.py` ou `static/app.js`) volta ao de antes, aplicado ao contrário sobre o
HEAD da rodada, e o teste do achado roda; depois o arquivo é restaurado. Python 3.9; navegador com o servidor real.

| Commit | Achado e o que volta | Teste | 31/12 |
| --- | --- | --- | --- |
| `727eb27` | dados-r2-01: valor e data do trabalho voltam ao nome | `tests/test_rei3_revisao5.py` (`CadastroWorkDateIsNotNameTest`) | o patch não volta sozinho (o trecho mudou depois); refeita como mutação (sem `_CAD_DATE_WORDS` na continuação do nome e sem `not msg.dates`), derrubou |
| `a4b4d4d` | conversa-r2-02: "diária", "gorjeta" e "extra" voltam a ser nome novo | `tests/test_rei3_revisao5.py` (`CadastroLaunchWordIsNotNameTest`) | derrubou |
| `226f584` | dados-r2-02 e conversa-r2-10: palavra comum depois de "salário" volta a ser nome | `tests/test_rei3_revisao5.py` (`SalaryAdjectiveKeepsTheSingleOriginTest`) | derrubou |
| `6278c14` | conversa-r2-01: ramo sem valor de `_leaves_cadastro` volta a valer em todas as etapas | `tests/test_rei3_revisao5.py` (`LaunchVerbInsideAnAnswerKeepsTheCadastroTest`) | o patch não volta sozinho (`08571b8` mexeu ao lado); refeita como mutação (a conferência da etapa vira `if False:`), derrubou |
| `34de156` | dados-r2-05: verbo de lançamento no começo volta a recusar o nome sempre | `tests/test_rei3_revisao5.py` (`CadastroNameStartingWithAVerbTest`) | o patch não volta sozinho (`08571b8` mexeu ao lado); refeita como mutação (a condição vira `if launch:`), derrubou |
| `dae67ef` | conversa-r2-03: número no começo do nome volta a trocar o valor | `tests/test_rei3_revisao5.py` (`OtherCompanyNameStartingWithANumberTest`) | derrubou |
| `a28cdf3` | conversa-r2-04: "outro local" volta ao nome e "Nova" sai depois do substantivo | `tests/test_rei3_revisao5.py` (`CadastroOtherAndNewPrefixTest`) | derrubou |
| `81a0d08` | conversa-r2-05: "3500 cai todo dia 5" volta ao nome | `tests/test_rei3_revisao5.py` (`CadastroPayVerbEndsTheNameTest`) | derrubou |
| `b29ee09` | conversa-r2-06: "até 20 de dezembro" volta a ser do ano seguinte | `tests/test_rei3_revisao5.py` (`SimulationWrittenDayDeadlineTest`) | derrubou |
| `93d3899` | dados-r2-04: dia certo do mês seguinte volta a abater da meta | `tests/test_rei3_revisao5.py` (`SimulationOnAnExactDayTest`) | derrubou |
| `3d5bd03` | conversa-r2-07: "vinte e dois" volta a contar dois; "10x 200" sem multiplicar | `tests/test_rei3_revisao5.py` (`SimulationCompoundCountTest`) | derrubou |
| `10b30f4` | conversa-r2-09: "de dois freelas" volta a ser nome | `tests/test_rei3_revisao5.py` (`SpokenCountIsNotACompanyTest`) | derrubou |
| `b1bede5` | conversa-r2-08: "igual ao de sexta com 10 a mais" volta a copiar R$ 10,00 | `tests/test_rei3_revisao5.py` (`LikeWithExtraOrCountTest`) | derrubou |
| `08571b8` | conversa-r2-11: desistência dita de outro jeito volta a virar nome | `tests/test_rei3_revisao5.py` (`CadastroQuitSaidOtherwiseTest`) | derrubou |
| `fd22433` | tempo-r2-01 e tela-r2-01: só o primeiro painel do salário volta | `tests/browser/rei3-salario.cjs` (dois salários) | derrubou (TimeoutError: o formulário de B some depois do estado novo) |
| `85e931e` | tela-r2-02: foco num botão da lista vai para o corpo da página | `tests/browser/rei3-salario.cjs` (foco na linha) | derrubou (6 falhas, Chrome e WebKit) |

## Sexta revisão (31/12, rodada 3 da correção): correções revertidas

Como na quinta revisão: só o `chat_rules.py` do commit volta ao de antes (`git apply -R` sobre o HEAD da rodada), o teste do achado
em `tests/test_rei3_revisao6.py` roda e o arquivo é restaurado. Quando o patch não volta sozinho (um commit seguinte mexeu ao lado),
a correção é refeita como mutação. Python 3.9.

| Commit | Achado e o que volta | Teste | 31/12 |
| --- | --- | --- | --- |
| `92800c3` | dados-r3-05: verbo no passado volta a levar "dia 20" para o mês seguinte | `SimulationPastVerbDayTest` | o patch não volta sozinho (`868de33` mexeu ao lado); refeita como mutação (a direção vira sempre `"future"`), derrubou |
| `868de33` | conversa-r3-01 e tela-r3-01: frase quebrada no dia deste mês depois do prazo da meta geral | `SimulationExactDayAfterTheGoalTest` | o patch não volta sozinho (`8093f89` mexeu ao lado); três mutações: (a) o dia deste mês volta ao ramo do dia certo, (b) sem a frase "fica fora da meta geral" na conta de sempre, (c) a meta do mês citada sem existir; as três derrubaram |
| `8093f89` | tempo-r3-03: dia do mês anterior volta a abater da meta deste mês | `SimulationDayOfThePreviousMonthTest` | derrubou |
| `1c406e8` | conversa-r3-04 e tempo-r3-02: "mês que vem", "semana que vem", "em jan" voltam a abater em 31/12 | `SimulationNextPeriodOnTheLastDayTest` | derrubou |
| `3077226` | tempo-r3-04: o ano volta a ser um segundo valor | `SimulationYearIsNotAValueTest` | derrubou |
| `0d8947f` | tempo-r3-01: "até 5 de dezembro" volta a pular para o ano seguinte em janeiro | `SimulationWrittenDayDeadlineAroundNewYearTest` | derrubou |
| `82406e7` | dados-r3-01: qualquer data volta a bloquear o cadastro com nome novo | `CadastroWithADeadlineInTheSentenceTest` | derrubou |
| `338c4a8` | dados-r3-02: "sim" volta a virar recebido de hoje com data futura | `YesToTheFutureIntentQuestionTest` | derrubou |
| `7b20213` | dados-r3-06 e conversa-r3-03: "dez a mais", "+ 50", "desconto" voltam a copiar um valor | `LikeWithAChangeSaidOtherwiseTest` | derrubou |
| `4de3703` | dados-r3-07 e conversa-r3-02: valor e data voltam ao nome do salário | `SalaryNameEndsAtTheValueTest` | derrubou |
| `ad835c7` | conversa-r3-06: "não quero cadastrar prazo" volta a apagar o cadastro | `CadastroRefusingAFieldKeepsTheCadastroTest` | o patch não volta sozinho (`a9b2c00` mexeu ao lado); refeita como mutação (sem a conferência do campo na desistência), derrubou |
| `a9b2c00` | conversa-r3-12: "não tem prazo" e "trinta dias" voltam a ser recusados | `CadastroNaturalTermAnswersTest` | derrubou |
| `e6b6ece` | conversa-r3-07 e conversa-r3-11: "sem desconto", "pela manhã", "na data certa" voltam a virar empresa | `SalaryPhraseIsNotACompanyTest` | derrubou |
| `6c03f7a` | tela-r3-02: o nome citado volta a ser cortado em 60 sem reticências | `CadastroQuotedNameIsNotCutTest` | derrubou |

Das 14 correções da sexta revisão revertidas, todas derrubaram o teste do achado (3 refeitas como mutação).

## Sobreviventes e o que fica

- **S4, payday sem a marca do horário:** sobreviveu na integração e de novo na S8. É equivalente: a mensagem dos pagamentos do
  dia tem `request_key` única e o `INSERT OR IGNORE` só grava uma; a marca é conferida antes só como segunda trava. Nenhum
  teste pela API consegue separar as duas versões sem apagar uma mensagem, o que o app nunca faz. Fica registrado, sem teste novo.
- **S7, lista com `removed_at`:** no navegador com servidor real a mutação não muda a tela, porque o servidor já entrega só os
  apelidos ativos; o teste unitário da tela derruba. Fica como está.
- **D14, M4 e M8:** equivalentes, segundas travas. M4: `compose_payday` já filtra pelo horário das 19:00, então os itens de agora no `_opening_payday` só decidem se há o que compor; sem item das 19:00 a mensagem volta None e nada é gravado. M8: `payday_schedule` já recebe `slot_has_items` e devolve `due` falso; a conferência repetida em `rei_state._payday` só protege contra um retorno estranho. Ficam registradas, sem teste novo.
- Nenhuma mutação de dinheiro, de gravação em `meta` ou de decisão do dono sobreviveu. Das 16 correções da quinta revisão revertidas, todas derrubaram (3 refeitas como mutação porque o trecho mudou depois).

