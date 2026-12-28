"""Restaura data/access.sqlite3 a partir de um backup do acesso (issue #80). Só por ordem explícita do dono e só com a 3.9.0
no ar. Só biblioteca padrão (Python 3.9+).

Uso, no console Bash da hospedagem, na pasta onde o pacote foi extraído, DEPOIS de reverter.py e do Reload:
    cd ~/deploy-3.10.0 && python3.13 scripts/restaurar_acesso.py <backup .sqlite3> [--raiz /home/Behoms/metas]

Por que só com a 3.9.0 no ar: com a 3.10.0 no ar e sem a tabela users, toda página daria 503, e com users vazia o dono ficaria
trancado. O script recusa quando ``access_users.py`` está na pasta da aplicação ou o ``cloud_app.py`` dela não é o da 3.9.0
publicada (sha256 do manifesto do pacote). Ordem obrigatória: reverter.py com o comando impresso pelo instalador, Reload e só
então este script.

As regras de criar_usuario_dono.py, da mesma pasta, valem aqui: terminal obrigatório, entrada injetada só por
``main(argv, entrada=..., saida=...)`` e recusada na pasta da aplicação publicada, e a mesma trava do instalador. Passos, com
parada em qualquer falha:
 1. o backup: sha256 igual ao registrado no SHA256SUMS da pasta dele, PRAGMA integrity_check e as tabelas da 3.9.0 com o
    mesmo esquema das atuais;
 2. o resumo do que vai mudar e a confirmação digitada (RESTAURAR);
 3. numa única transação BEGIN IMMEDIATE, com o backup anexado só para leitura:
    - o access atual guardado em data/backups/antes-restauracao-acesso-<UTC>.sqlite3 (API de backup do SQLite, conferido, 600,
      sha256 em SHA256SUMS); nenhum backup é apagado;
    - o esquema volta a ser o do backup: tabelas e índices que o backup não tem saem (as da 3.10.0, se o backup é de antes
      dela), e os que só ele tem voltam, com o conteúdo dele;
    - sessions e devices ficam só com o que existe nos DOIS (interseção), com os prazos do atual: sessão encerrada ("Sair") e
      aparelho esquecido ("Sair e esquecer") depois do backup não voltam a valer, e o que foi criado depois do backup sai;
    - attempts e checking ficam como estão no atual: os bloqueios vigentes continuam;
    - as outras tabelas do backup (users e os vínculos, se o backup for de depois da 3.10.0) voltam ao conteúdo dele, com os
      vínculos de sessões e aparelhos que não ficaram removidos;
    - tudo conferido antes do COMMIT;
 4. integrity_check e esquema igual ao do backup, depois do COMMIT;
 5. recibo em data/backups/recibo-restauracao-acesso-<UTC>.json (600), só com números e caminhos.
data/metas.sqlite3, data/config.json e data/owner-auth.json não são tocados.
"""
import hashlib
import json
import sys
from contextlib import closing
from pathlib import Path

HERE = Path(__file__).resolve().parent
SAFETY_PREFIX = 'antes-restauracao-acesso-'
RECEIPT_PREFIX = 'recibo-restauracao-acesso-'
CONFIRMATION = 'RESTAURAR'
# Ficam como estão no atual: contagens e bloqueios de tentativas vigentes, e conferências de senha em andamento.
KEPT_AS_IS = ('attempts', 'checking')
# Ficam só com a interseção entre o atual e o backup, com as linhas (e os prazos) do atual.
INTERSECTED = ('sessions', 'devices')
LINKS = {'session_users': ('session_digest', 'sessions'), 'device_users': ('device_digest', 'devices')}


def _base(aqui=HERE):
    """criar_usuario_dono.py desta pasta; no pacote, com o sha256 dele e o deste script conferidos antes de executá-lo."""
    caminho = aqui / 'criar_usuario_dono.py'
    dados = caminho.read_bytes()
    if aqui.name == 'scripts' and (aqui.parent / 'manifest.json').is_file():
        try:
            scripts = json.loads((aqui.parent / 'manifest.json').read_text())['scripts']
            proprio = (aqui / Path(__file__).name).read_bytes()
        except (OSError, ValueError, KeyError, TypeError):
            scripts, proprio = {}, b''
        for nome, conteudo in (('criar_usuario_dono.py', dados), (Path(__file__).name, proprio)):
            if hashlib.sha256(conteudo).hexdigest() != scripts.get(nome):
                raise SystemExit('O script ' + nome + ' não é o do pacote. Extraia o pacote de novo numa pasta vazia. Nada foi alterado.')
    import importlib.util
    spec = importlib.util.spec_from_file_location('_criar_usuario_dono_3_10_0', str(caminho))
    modulo = importlib.util.module_from_spec(spec)
    exec(compile(dados, str(caminho), 'exec'), modulo.__dict__)
    return modulo


base = _base()
Parada = base.Parada


def codigo_novo_no_ar(raiz, sha_cloud_app_390):
    """Motivos para dizer que o código na pasta da aplicação não é o da 3.9.0 (lista vazia: é a 3.9.0)."""
    motivos = []
    if (raiz / 'access_users.py').exists():
        motivos.append('access_users.py está na pasta da aplicação')
    if base.sha256_arquivo(raiz / 'cloud_app.py') != sha_cloud_app_390:
        motivos.append('o cloud_app.py não é o da ' + base.PREVIOUS)
    return motivos


def conferir_backup(caminho, acesso):
    """O backup escolhido: arquivo, não o próprio access atual, sha256 registrado, íntegro e com as tabelas da 3.9.0 com o
    mesmo esquema das atuais. Devolve o sha256."""
    if not caminho.is_file():
        raise Parada(str(caminho) + ' não é um arquivo. Nada foi alterado.')
    if acesso.exists() and caminho.samefile(acesso):
        raise Parada('Esse é o próprio data/access.sqlite3, não um backup. Nada foi alterado.')
    digest = base.sha256_arquivo(caminho)
    if digest is None or base.sha256_registrado(caminho) != digest:
        raise Parada('O sha256 do backup não confere com o registrado em ' + str(caminho.parent / base.SUMS) + ' (ou não está '
                     'registrado). Nada foi alterado.')
    if not base.integro(caminho):
        raise Parada('O backup não passou no PRAGMA integrity_check. Nada foi alterado.')
    with closing(base.somente_leitura(caminho)) as antes, closing(base.somente_leitura(acesso)) as atual:
        faltando = [tabela for tabela in base.OLD_TABLES if tabela not in base.nomes_tabelas(antes)]
        if faltando:
            raise Parada('O backup não tem as tabelas da ' + base.PREVIOUS + ' (' + ', '.join(faltando) + '). Nada foi alterado.')
        if base.esquema(antes, base.OLD_TABLES) != base.esquema(atual, base.OLD_TABLES):
            raise Parada('As tabelas da ' + base.PREVIOUS + ' no backup têm outro esquema que as atuais. Nada foi alterado.')
    return digest


def plano(db):
    """O que a restauração faz, lido com o backup anexado como ``b``. Devolve um dicionário só com nomes e números."""
    atual = {linha[1]: linha for linha in base.esquema(db)}
    antes = {linha[1]: linha for linha in base.esquema(db, banco='b')}
    for nome, linha in list(atual.items()) + list(antes.items()):
        if linha[0] not in ('table', 'index'):
            raise Parada('O acesso tem um objeto inesperado (' + linha[0] + '). Nada foi alterado.')
    comuns = set(atual) & set(antes)
    diferentes = sorted(nome for nome in comuns if atual[nome] != antes[nome] and nome not in base.OLD_TABLES)
    if diferentes:
        raise Parada('Tabelas ou índices com outro esquema no backup: ' + ', '.join(diferentes) + '. Nada foi alterado.')
    contagens = {}
    for tabela in INTERSECTED:
        total = db.execute('SELECT COUNT(*) FROM main.' + tabela).fetchone()[0]
        mantidas = db.execute('SELECT COUNT(*) FROM main.' + tabela + ' WHERE digest IN (SELECT digest FROM b.' + tabela + ')').fetchone()[0]
        contagens[tabela] = {'atual': total, 'mantidas': mantidas, 'removidas': total - mantidas}
    return {'tabelas_removidas': sorted(n for n in set(atual) - set(antes) if atual[n][0] == 'table'),
            'tabelas_criadas': sorted(n for n in set(antes) - set(atual) if antes[n][0] == 'table'),
            'indices_removidos': sorted(n for n in set(atual) - set(antes) if atual[n][0] == 'index'),
            'indices_criados': sorted(n for n in set(antes) - set(atual) if antes[n][0] == 'index'),
            'sessoes': contagens['sessions'], 'aparelhos': contagens['devices']}


def restaurar(db, feito):
    """Aplica ``feito`` (o plano) dentro da transação, com o backup anexado como ``b``."""
    antes = {linha[1]: linha for linha in base.esquema(db, banco='b')}
    # Vínculos antes de users (referência), índices saem com a tabela.
    for tabela in sorted(feito['tabelas_removidas'], key=lambda nome: (nome == 'users', nome)):
        db.execute('DROP TABLE main."' + tabela + '"')
    for indice in feito['indices_removidos']:
        if db.execute("SELECT 1 FROM main.sqlite_master WHERE type='index' AND name=?", (indice,)).fetchone():
            db.execute('DROP INDEX main."' + indice + '"')
    for tabela in feito['tabelas_criadas']:
        db.execute(antes[tabela][3])
    for indice in feito['indices_criados']:
        if antes[indice][3]:
            db.execute(antes[indice][3])
    for tabela in sorted(base.nomes_tabelas(db) - set(base.OLD_TABLES)):
        db.execute('DELETE FROM main."' + tabela + '"')
        db.execute('INSERT INTO main."' + tabela + '" SELECT * FROM b."' + tabela + '"')
    for tabela in INTERSECTED:
        db.execute('DELETE FROM main.' + tabela + ' WHERE digest NOT IN (SELECT digest FROM b.' + tabela + ')')
    for vinculos, (coluna, tabela) in LINKS.items():
        if vinculos in base.nomes_tabelas(db):
            db.execute('DELETE FROM main.' + vinculos + ' WHERE ' + coluna + ' NOT IN (SELECT digest FROM main.' + tabela + ')')


def problemas_depois(db, antes_atual):
    """Conferência antes do COMMIT. ``antes_atual``: resumo do access atual antes da restauração."""
    problemas = []
    if base.esquema(db) != base.esquema(db, banco='b'):
        problemas.append('o esquema não ficou igual ao do backup')
    agora = base.resumo(db)['tabelas']
    for tabela in KEPT_AS_IS:
        if agora.get(tabela) != antes_atual['tabelas'].get(tabela):
            problemas.append(tabela + ' mudou')
    for tabela in INTERSECTED:
        sobra = db.execute('SELECT COUNT(*) FROM main.' + tabela + ' WHERE digest NOT IN (SELECT digest FROM b.' + tabela + ')').fetchone()[0]
        if sobra:
            problemas.append(tabela + ' tem linhas que o backup não tem')
    for vinculos, (coluna, tabela) in LINKS.items():
        if vinculos in base.nomes_tabelas(db):
            soltos = db.execute('SELECT COUNT(*) FROM main.' + vinculos + ' WHERE ' + coluna + ' NOT IN (SELECT digest FROM main.'
                                + tabela + ')').fetchone()[0]
            if soltos:
                problemas.append(vinculos + ' tem vínculos sem ' + tabela)
    return problemas


def _passos(parser, argv, console, aqui=HERE):
    args, raiz = base.preparar(parser, argv, console, aqui)
    base.conferir_scripts(['criar_usuario_dono.py', 'restaurar_acesso.py'], aqui)
    sha_390 = base.sha256_cloud_app_anterior(aqui)
    data = raiz / 'data'
    acesso = data / 'access.sqlite3'
    backup = Path(args.backup).expanduser().resolve()
    console.dizer('Minhas Metas ' + base.VERSION + ': restauração do banco de acesso (issue #80).')
    console.dizer('Aplicação: ' + str(raiz))
    with base.trava(raiz):
        with base.interrompido():
            motivos = codigo_novo_no_ar(raiz, sha_390)
            if motivos:
                raise Parada('A ' + base.VERSION + ' ainda está na pasta da aplicação (' + '; '.join(motivos) + '). Ordem '
                             'obrigatória: reverter.py com o comando impresso pelo instalador, Reload e só então este script. '
                             'Nada foi alterado.')
            if not acesso.is_file() or not base.integro(acesso):
                raise Parada('data/access.sqlite3 não existe ou não passou no PRAGMA integrity_check. Nada foi alterado.')
            sha_backup = conferir_backup(backup, acesso)
            console.dizer('Backup escolhido: ' + str(backup) + ' (sha256 e integrity_check conferidos).')
            with closing(base.sqlite3.connect('file:' + str(acesso) + '?mode=ro', uri=True)) as leitura:
                leitura.execute('ATTACH DATABASE ? AS b', ('file:' + str(backup) + '?mode=ro',))
                previsto = plano(leitura)
            console.dizer('Sessões: %d hoje, %d continuam e %d saem (criadas depois do backup).'
                          % (previsto['sessoes']['atual'], previsto['sessoes']['mantidas'], previsto['sessoes']['removidas']))
            console.dizer('Aparelhos lembrados: %d hoje, %d continuam e %d saem.'
                          % (previsto['aparelhos']['atual'], previsto['aparelhos']['mantidas'], previsto['aparelhos']['removidas']))
            console.dizer('Tabelas que saem: ' + (', '.join(previsto['tabelas_removidas']) or 'nenhuma') + '; que voltam: '
                          + (', '.join(previsto['tabelas_criadas']) or 'nenhuma') + '. Tentativas e bloqueios vigentes continuam.')
            console.dizer('O access atual será guardado antes, em data/backups. Nenhum backup é apagado.')
            if console.pergunta('Para restaurar, digite ' + CONFIRMATION + ': ').strip() != CONFIRMATION:
                raise Parada('Restauração não confirmada. Nada foi alterado.')
            pasta = base.pasta_de_backups(data)
            data_utc = base.carimbo()
            guarda = pasta / (SAFETY_PREFIX + data_utc + '.sqlite3')
            with base.transacao(acesso, anexo=backup) as db:
                sha_guarda, linhas = base.backup_conferido(acesso, guarda)
                console.dizer('Access atual guardado em ' + str(guarda) + ' (%d linhas; sha256 em %s).' % (linhas, base.SUMS))
                antes_atual = base.resumo(db)
                feito = plano(db)
                restaurar(db, feito)
                problemas = problemas_depois(db, antes_atual)
                if problemas:
                    raise Parada('A restauração não passou na conferência (' + '; '.join(problemas) + '). Nada foi alterado; o '
                                 'access atual ficou guardado em ' + str(guarda) + '.')
                db.execute('COMMIT')
        problemas = [] if base.integro(acesso) else ['integrity_check']
        with closing(base.somente_leitura(acesso)) as db, closing(base.somente_leitura(backup)) as antes:
            if base.esquema(db) != base.esquema(antes):
                problemas.append('o esquema não ficou igual ao do backup')
        recibo = {'versao': base.VERSION, 'script': 'restaurar_acesso.py', 'data_utc': data_utc, 'raiz': str(raiz),
                  'backup_restaurado': str(backup), 'backup_restaurado_sha256': sha_backup, 'access_anterior_guardado': str(guarda),
                  'access_anterior_sha256': sha_guarda, 'tabelas_removidas': feito['tabelas_removidas'],
                  'tabelas_criadas': feito['tabelas_criadas'], 'sessoes': feito['sessoes'], 'aparelhos': feito['aparelhos'],
                  'conferencia': 'ok' if not problemas else 'reprovada'}
        try:
            caminho = base.gravar_recibo(pasta, RECEIPT_PREFIX, recibo)
        except OSError as erro:
            raise Parada('O acesso foi restaurado' + (' (conferência reprovada: ' + '; '.join(problemas) + ')' if problemas else '')
                         + ', mas não consegui gravar o recibo (' + str(erro.strerror or erro) + '). O access de antes está em '
                         + str(guarda) + '.') from None
        if problemas:
            console.dizer('Restaurado, mas a conferência reprovou (' + '; '.join(problemas) + '). O access de antes está em '
                          + str(guarda) + '. Recibo: ' + str(caminho))
            return 1
        console.dizer('Restaurado e conferido. Recibo: ' + str(caminho))
        return 0


def main(argv=None, entrada=None, saida=None):
    """Linha de comando: ``main()``. Testes e cópias: ``main([backup, '--raiz', pasta], entrada=['RESTAURAR'], saida=...)``."""
    return base.executar(_passos, argv, entrada, saida, 'Restaura o banco de acesso a partir de um backup (issue #80).',
                         argumentos=[('backup', {'help': 'backup do acesso (.sqlite3), com o sha256 no SHA256SUMS da pasta dele'})])


if __name__ == '__main__':
    sys.exit(main())
