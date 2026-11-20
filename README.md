# Minhas metas

Aplicação pessoal de metas financeiras: Python 3.13, WSGI, SQLite e interface HTML/CSS/JavaScript, sem framework obrigatório.

## Estado da versão

Evolução de 20/11/2026 testada em ambiente isolado e publicada no PythonAnywhere. Página pública, abertura do formulário de senha e bloqueio da API sem sessão conferidos no endereço real. O login com a senha pessoal permanece para validação pelo proprietário. Um commit no GitHub não atualiza a hospedagem automaticamente.

- Apresentação pública em verde e dourado, com o leão da identidade original; números pessoais e APIs exigem senha.
- Meta mensal considera somente freelance. A meta geral continua acumulando entre meses.
- Novos turnos RT166 desde 13/11/2026 usam total vendido com serviço ÷ 11 ÷ 3, além da remuneração por hora. Turnos salvos mantêm o divisor registrado.
- Cancelamento de comandas preserva o registro original e adiciona metadados de cancelamento.
- Proteções contra duplicação de intenções manuais e apresentação mais clara de recebido e previsto.

## Código e validação

`wsgi.py` exporta `application`; `cloud_app.py` trata autenticação e HTTP. `domain.py`, `operations.py` e `calculations.py` concentram dados e regras; `static/` contém a interface.

Execute na raiz do projeto:

```sh
python3 -m unittest discover -s tests -p 'test_*.py'
node --test tests/test_presentation.cjs
```

Os testes usam dados fictícios. Consulte [HOSPEDAGEM.md](HOSPEDAGEM.md) para operação e migração. O repositório é a base versionada do código, não um backup do banco de produção.

## Privacidade e continuidade

Dados financeiros, histórico privado, anexos, sessões, senhas, chaves e configuração efetiva ficam fora do Git. `config.example.json` é somente exemplo, com agenda e seed vazios. Nunca substituir o banco publicado pela cópia de desenvolvimento nem executar importação sobre uma base existente.

Antes de alterar produção: revisar o diff, testar em cópia, obter backup transacional do SQLite e dos arquivos, conferir integridade e registrar a versão instalada. Mudanças em dados e regras financeiras exigem autorização do proprietário. Cada atualização de código deve ser versionada; publicação é uma etapa separada.

## Ajuste de apresentação publicado

Assistente de IA destacado na apresentação, com apoio conversacional às metas; painel destaca recebido + programado e amplia o objetivo geral, sem alterar registros ou regras de cálculo. Este ajuste foi instalado e recarregado no PythonAnywhere em 20/11/2026. A chamada pública e o bloqueio anônimo da API foram conferidos no endereço real; o proprietário deve conferir o painel após entrar.

O destaque do prazo mostra os dias incluindo hoje, com incentivo conforme o progresso projetado (90% ou mais: proximidade explicitamente ligada ao programado). Prazo encerrado e meta recebida têm mensagens próprias. Apenas apresentação; não altera o vencimento ou a regra de conclusão.

## Ajuste de texto publicado

O proprietário cancelou a proposta de novo layout. O CSS permanece idêntico ao publicado. A revisão remove somente as frases “Seus registros são pessoais. O painel só abre com sua senha.” e “Uma prévia das funções. Nenhum registro pessoal é exibido aqui.”, sem alterar autenticação ou dados. Remoção instalada e aplicação recarregada no PythonAnywhere em 20/11/2026. HTML e CSS publicados conferidos com os arquivos revisados, descontando os dois recursos injetados pelo servidor.

## Resumo compacto em revisão

Ajuste apenas de `experience.js` e `experience.css`: valor recebido + programado em destaque moderado, composição em duas colunas, meta geral e dias em texto discreto e detalhes complementares expansíveis. Nenhum valor financeiro, prazo ou cálculo foi alterado. A contagem do topo explicita a inclusão do dia atual. Prévia local com dados fictícios conferida em 320, 375 e 1280 pixels, sem rolagem lateral; 17 testes Python e 5 JavaScript aprovados. Publicação desta revisão no PythonAnywhere ainda pendente.
