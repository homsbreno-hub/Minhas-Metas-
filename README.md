# Minhas metas

Site pessoal de acompanhamento de metas financeiras. Código recuperado em 20/11/2026 da hospedagem PythonAnywhere, conta Behoms.

## Arquitetura

- Python, WSGI e biblioteca padrão; ambiente publicado: Python 3.13.
- `wsgi.py` carrega `cloud_app.py`, que separa consulta pública e editor autenticado.
- `domain.py`, `operations.py` e `calculations.py` implementam persistência, estados e cálculos.
- Interface em HTML, CSS e JavaScript na pasta `static/`.
- SQLite, configurações efetivas, conversas e anexos ficam em `data/`, fora do Git.
- `server.py` e o adaptador local não devem ser publicados como servidores independentes. A produção entra exclusivamente pelo WSGI.

## Hospedagem existente

Diretório do código: `/home/Behoms/metas`. O arquivo `/var/www/behoms_pythonanywhere_com_wsgi.py` inclui esse diretório no caminho Python e importa `application` de `wsgi`.

O repositório contém código e um exemplo de configuração. Não inclui dados financeiros, histórico privado, credenciais, sessões ou configuração efetiva. `config.example.json` tem seed e agenda vazios; não é substituto da configuração de produção.

## Continuidade

Atualizações devem preservar integralmente `data/`. Não executar nova importação sobre o banco existente e não substituir o banco publicado pela cópia local. Confirmar pagamento muda o estado do mesmo lançamento, sem duplicar receita. Valores monetários são inteiros em centavos.

O histórico privado foi recuperado em pacote local separado. Resumos antigos não comprovam saldos atuais. Regras posteriores, como divisão da comissão, precisam ser confrontadas com a implementação antes de alterar cálculos.

## Validação desta recuperação

Sintaxe dos módulos Python conferida sem executar a aplicação. Banco baixado: `integrity_check=ok`, sem violações de chaves estrangeiras. HTML extraído do ZIP existente na hospedagem e comparado integralmente com o conteúdo do editor (comprimento e FNV-1a coincidentes).

Não foram realizados testes funcionais, login no editor financeiro nem chamadas pagas à IA. Nenhum arquivo da hospedagem foi modificado. Esta entrega recupera a base publicada; não constitui um novo deploy.
