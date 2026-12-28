"""Corrige o e-mail gravado no usuário 1 (o dono) em data/access.sqlite3 (issue #80, decisão do dono de 28/12/2026). Só
biblioteca padrão (Python 3.9+).

Uso, no console Bash da hospedagem, na pasta onde o pacote foi extraído:
    cd ~/deploy-3.10.0 && python3.13 scripts/corrigir_email_dono.py [--raiz /home/Behoms/metas]

Para quando a conferência de ponta a ponta de criar_usuario_dono.py (ou o aparelho novo depois do deploy) mostra que o
e-mail foi gravado errado. Vale com a 3.9.0 ou a 3.10.0 no ar: só ``users.email`` do id 1 muda, e nenhuma das duas versões
precisa de outra coisa para continuar entrando.

As regras de criar_usuario_dono.py, da mesma pasta, valem aqui (o módulo dele é carregado daqui, com o sha256 conferido contra
o manifesto dentro do pacote): terminal obrigatório e GetPassWarning como erro, entrada injetada só por
``main(argv, entrada=..., saida=...)`` e recusada na pasta da aplicação publicada, a mesma trava do instalador, e o
access_users.py conferido. Passos, com parada em qualquer falha:
 1. pré-condições, só leitura: as de criar_usuario_dono.py e mais users com exatamente o usuário 1, ativo e com a credencial
    de owner-auth.json;
 2. senha atual, conferida contra owner-auth.json;
 3. e-mail novo duas vezes, sem eco, pela regra do login; aparece só a máscara;
 4. numa única transação BEGIN IMMEDIATE: backup pela API do SQLite em data/backups/antes-correcao-email-<UTC>.sqlite3
    (conferido como o do criar_usuario_dono.py, sha256 em SHA256SUMS) e ``UPDATE users SET email=? WHERE id=1``; antes do
    COMMIT, confere que só esse campo mudou: as outras colunas de users e as tabelas sessions, devices, attempts, checking,
    session_users e device_users ficam idênticas;
 5. conferência estrutural, só leitura, e conferência de ponta a ponta (e-mail novo e senha, pelo caminho do /entrar);
 6. recibo em data/backups/recibo-correcao-email-<UTC>.json (600), só com números, caminhos, a máscara do e-mail novo e a
    impressão dele (HMAC-SHA256 com o sal de owner-auth.json). Como no criar_usuario_dono.py, o recibo nasce "pendente"
    ANTES do COMMIT do passo 4 e só vira o final depois do passo 5: um Ctrl+C entre o COMMIT e a conferência de ponta a ponta
    deixa o recibo mais recente pendente, e o instalador não aceita o recibo antigo (de outro e-mail) no lugar dele.
Nenhum código apaga backup. O e-mail completo (antigo ou novo) nunca é impresso.
"""
import hashlib
import json
import sys
import time
from contextlib import closing
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKUP_PREFIX = 'antes-correcao-email-'
RECEIPT_PREFIX = 'recibo-correcao-email-'
# Tabelas que a correção não pode tocar (conferidas linha a linha dentro da transação).
UNTOUCHED = ('sessions', 'devices', 'attempts', 'checking', 'session_users', 'device_users')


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


def estado(data, agora):
    credencial, sha_auth, abertos, usuarios = base.estado_inicial(data, agora)
    if len(usuarios) != 1 or usuarios[0][0] != base.OWNER_ID:
        raise Parada('O acesso não tem exatamente o usuário 1. Crie-o com scripts/criar_usuario_dono.py. Nada foi alterado.')
    if usuarios[0][6] != 'ativo' or not base.mesma_credencial(usuarios[0][3:6], credencial):
        raise Parada('O usuário 1 não está ativo ou a senha dele não é a de owner-auth.json. Nada foi alterado.')
    return credencial, sha_auth, abertos, usuarios[0][1]


def fotografia(db):
    """Tudo o que a correção não pode mudar: as tabelas de UNTOUCHED e as colunas de users fora do e-mail."""
    resumo = base.resumo(db)
    return ({tabela: resumo['tabelas'].get(tabela) for tabela in UNTOUCHED},
            db.execute('SELECT id,full_name,preferred_name,salt,iterations,password_hash,created,status FROM users ORDER BY id').fetchall(),
            resumo['esquema'])


def _passos(parser, argv, console, aqui=HERE):
    args, raiz = base.preparar(parser, argv, console, aqui)
    base.conferir_scripts(['criar_usuario_dono.py', 'corrigir_email_dono.py'], aqui)
    au = base.carregar_access_users(aqui)
    data = raiz / 'data'
    console.dizer('Minhas Metas ' + base.VERSION + ': correção do e-mail do usuário do dono (issue #80).')
    console.dizer('Aplicação: ' + str(raiz))
    with base.trava(raiz):
        with base.interrompido():
            credencial, sha_auth, abertos, atual = estado(data, time.time())
            console.dizer('E-mail gravado hoje: ' + base.mascara(atual))
            base.pedir_senha_atual(console, au, credencial)
            email = base.pedir_email(console, au, 'E-mail novo')
            pasta = base.pasta_de_backups(data)
            data_utc = base.carimbo()
            backup = pasta / (BACKUP_PREFIX + data_utc + '.sqlite3')
            acesso = data / 'access.sqlite3'
            with base.transacao(acesso) as db:
                sha_backup, linhas = base.backup_conferido(acesso, backup)
                console.dizer('Backup do acesso: ' + str(backup) + ' (%d linhas; sha256 em %s).' % (linhas, base.SUMS))
                antes = fotografia(db)
                gravado = db.execute('SELECT email FROM users WHERE id=?', (base.OWNER_ID,)).fetchone()
                mudou = gravado is None or gravado[0] != email
                if mudou:
                    try:
                        alteradas = db.execute('UPDATE users SET email=? WHERE id=?', (email, base.OWNER_ID)).rowcount
                    except base.sqlite3.IntegrityError:
                        raise Parada('Esse e-mail não pode ser gravado (já é de outro usuário ou foi recusado pelo banco). Nada '
                                     'foi alterado; o backup ficou em ' + str(backup) + '.') from None
                    if alteradas != 1:
                        raise Parada('O usuário 1 sumiu durante a correção. Nada foi alterado.')
                problemas = base.problemas_do_usuario(db, au, credencial)
                if fotografia(db) != antes:
                    problemas.append('outra coisa além do e-mail mudou')
                if db.execute('SELECT email FROM users WHERE id=?', (base.OWNER_ID,)).fetchone() != (email,):
                    problemas.append('o e-mail gravado não é o digitado')
                if problemas:
                    raise Parada('A correção não passou na conferência (' + '; '.join(problemas) + '). Nada foi alterado; o '
                                 'backup ficou em ' + str(backup) + '.')
                recibo = {'versao': base.VERSION, 'script': 'corrigir_email_dono.py', 'data_utc': data_utc, 'raiz': str(raiz),
                          'backup': str(backup), 'backup_sha256': sha_backup, 'email_alterado': mudou, 'usuarios': 1,
                          'email_mascara': base.mascara(email), 'email_impressao': base.impressao_email(credencial, email),
                          'sessoes_vigentes': abertos['sessions'], 'aparelhos_vigentes': abertos['devices']}
                # Antes do COMMIT: o recibo mais recente passa a ser este, pendente, e o antigo (do e-mail de antes) deixa de valer.
                caminho = base.gravar_recibo_pendente(pasta, RECEIPT_PREFIX, recibo, backup)
                db.execute('COMMIT')
        console.dizer('E-mail do usuário 1 ' + ('corrigido.' if mudou else 'já era esse: nada mudou.'))
        estrutural = conferencia(data, backup, au, credencial, sha_auth)
        console.dizer('Conferência estrutural: ' + ('ok' if not estrutural else 'REPROVADA (' + '; '.join(estrutural) + ')'))
        with base.interrompido('O e-mail ficou corrigido; a conferência de ponta a ponta não foi feita, o recibo ficou pendente '
                               'e o instalador recusa a troca sem ela. Rode este script de novo com o mesmo e-mail para conferir.'):
            try:
                ok = not estrutural and base.ponta_a_ponta(console, au, acesso, credencial)
            except base.getpass.GetPassWarning:
                raise Parada(base.SEM_ESCONDER + ' O e-mail ficou corrigido; a conferência de ponta a ponta não foi feita e o '
                             'recibo ficou pendente.') from None
            recibo.update(owner_auth_inalterado=base.sha256_arquivo(data / 'owner-auth.json') == sha_auth,
                          conferencia_estrutural='ok' if not estrutural else 'reprovada',
                          conferencia_ponta_a_ponta=base.END_TO_END_OK if ok else ('nao_feita' if estrutural else 'reprovada'),
                          data_ponta_a_ponta_utc=None if estrutural else base.carimbo())
            base.concluir_recibo(caminho, recibo)
        if ok:
            console.dizer('Conferência de ponta a ponta: ok')
            console.dizer('Recibo: ' + str(caminho))
            return 0
        console.dizer(('Conferência de ponta a ponta: REPROVADA. O e-mail e a senha digitados agora não entram. '
                       if not estrutural else 'A conferência estrutural reprovou. ')
                      + 'O e-mail ficou gravado como digitado na correção e nada mais foi alterado. Rode este script de novo '
                      'para corrigir ou conferir. Recibo: ' + str(caminho))
        return 1


def conferencia(data, backup, au, credencial, sha_auth):
    """A conferência estrutural do criar_usuario_dono.py, mais: tabelas antigas e vínculos com o mesmo esquema do backup."""
    problemas = base.conferencia_estrutural(data, backup, au, credencial, sha_auth)
    with closing(base.somente_leitura(data / 'access.sqlite3')) as db, closing(base.somente_leitura(backup)) as antes:
        if base.esquema(db) != base.esquema(antes):
            problemas.append('o esquema do acesso mudou')
    return problemas


def main(argv=None, entrada=None, saida=None):
    """Linha de comando: ``main()``. Testes e cópias: ``main([...,'--raiz', pasta], entrada=[respostas], saida=io.StringIO())``.

    Ordem das respostas injetadas: senha atual, e-mail novo, e-mail novo de novo, e-mail e senha da conferência de ponta a
    ponta."""
    return base.executar(_passos, argv, entrada, saida, 'Corrige o e-mail do usuário do dono (issue #80).')


if __name__ == '__main__':
    sys.exit(main())
