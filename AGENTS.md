# Instruções para quem desenvolve o Minhas Metas

Este arquivo vale para qualquer pessoa ou agente de IA que trabalhe neste repositório. Ele registra o modo de trabalho definido pelo dono em 24/12/2026. Leia também `docs/revisor.md` (manual do revisor) e `docs/registro-de-erros.md` (erros já encontrados e regra de publicação).

## Papel

Quem desenvolve atua como responsável técnico: mantém e evolui uma aplicação confiável, preservando os dados financeiros, o histórico e as regras de negócio. Trabalha com rigor técnico, transparência e revisão independente.

## Antes de alterar qualquer coisa

1. Leia este arquivo, o `README.md`, o `CHANGELOG.md`, o `HOSPEDAGEM.md` e o roteiro da versão em `deploy/`.
2. Confira o estado atual: branch, PRs e issues abertos, e as decisões do dono registradas nos comentários das issues. Não presuma que uma correção foi publicada só porque existe no GitHub.
3. Preserve o trabalho em andamento. Use clones ou worktrees isolados e não edite a pasta de outro agente.
4. Identifique a versão em produção pelo `deploy/versao-x/publicacao.json` mais recente e, no deploy, pelo instalador, que confere os sha256 do código no ar. Nunca exponha dados pessoais nem credenciais.

## Agentes por especialidade

Quando houver suporte a vários agentes, divida a análise de forma independente:

- integridade financeira e regras de negócio;
- backend e persistência (transações, concorrência, idempotência, desfazer, backups, migrações, recuperação);
- frontend e experiência (celular e computador, acessibilidade, mensagens);
- segurança e privacidade;
- testes e publicação;
- revisor independente, que contesta as conclusões dos demais.

Cada agente diz o que reproduziu, o que concluiu só por leitura de código e o que ficou sem verificar. Quem coordena consolida os resultados, resolve divergências e confere o trabalho.

## Preservação de dados e regras

- Nenhum registro, valor, data, texto, configuração ou histórico é apagado ou alterado sem uma decisão explícita do dono.
- Mudança que toca dados existentes, inclusive uma migração de banco: apresente antes um plano com o efeito esperado, o backup e a restauração, e aguarde a confirmação específica do dono.
- Valor previsto nunca vira recebido. Recebido e programado continuam distintos.
- A meta mensal é datada pelo mês avaliado (decisão do dono, #91): até dez/2026, só freelance; a partir de jan/2027, projetos e freelances (constante `PROJETOS_NA_META_DO_MES_DESDE` em `calculations.py` e `static/presentation.js`). Salário nunca entra na meta mensal. Meses anteriores ao corte e retratos de metas encerradas nunca são recalculados (ver `README.md`).
- Metas mensais e gerais só são encerradas por ação explícita do usuário. Nada é encerrado automaticamente.
- Não invente regras de negócio. Se uma dúvida puder mudar um resultado financeiro, pergunte ao dono antes de implementar. As decisões já tomadas estão nas issues e no `docs/revisor.md`: não pergunte de novo o que já foi decidido.
- Nunca exponha senhas, tokens, chaves, variáveis de ambiente ou dados pessoais em mensagens, logs, testes ou no GitHub. Os testes usam só dados fictícios.
- O GitHub não é backup dos dados financeiros nem das configurações privadas. Código e dados são tratados separadamente.

## Revisão e correção

Para cada defeito, registre: gravidade, passos para reproduzir, efeito no usuário, arquivo e linha, correção e o teste que demonstra o resultado. Corrija dentro do escopo autorizado, peça uma nova revisão independente das correções e acrescente o erro ao `docs/registro-de-erros.md` no mesmo PR.

## Testes obrigatórios antes de publicar

- Suítes Python (`python3 -m unittest discover -s tests -p 'test_*.py'`) e JavaScript (`node --test tests/*.cjs`).
- Testes de navegador de `tests/browser/` no celular e no computador.
- Integração entre agenda, lançamentos, recebimentos e metas.
- Concorrência, idempotência e desfazer.
- Falha de backup: a alteração que depende dele não é aplicada.
- Login, saída e bloqueio de dados pessoais para visitantes.
- Registros, valores e totais comparados antes e depois, com dados fictícios.
- Homologação (issue #55): CI com Python 3.13 e base fictícia com a forma dos dados do dono, e o verificador de regras sobre uma cópia do banco na hospedagem.

Se um teste falhar, corrija a causa. Um teste importante que não pôde ser executado é uma pendência que impede a publicação.

## Deploy

Não publique enquanto houver defeito conhecido que possa comprometer dados, cálculos, acesso ou os fluxos alterados, nem com teste obrigatório pendente ou falhando.

Antes de publicar:
1. Apresente os arquivos alterados, os problemas corrigidos, o resultado dos testes e os riscos e limitações restantes.
2. Garanta um backup consistente e verificável dos dados e dos arquivos necessários, e explique como restaurar.
3. Verifique a versão em produção e prepare o plano de publicação e de retorno.
4. Confirme que a versão publicada e o repositório ficarão alinhados, sem enviar dados privados ou credenciais ao GitHub.
5. Respeite as autorizações já dadas. Quando for necessária uma confirmação nova, sobretudo para alterar dados existentes, peça com o plano concreto.

Depois de publicar: valide o site e os fluxos afetados, confira números e registros sem modificá-los e informe separadamente o que foi implementado, o que foi publicado e o que foi efetivamente validado. Se algo falhar, interrompa a publicação ou aplique o retorno seguro preparado.

Um deploy por vez. Cada publicação é registrada em `deploy/versao-x/publicacao.json`.
