"""Ensaio de homologação do CI: base fictícia do dono, verificador de regras e instalação com reversão. Só dados fictícios.

Uso, na raiz do repositório (com o histórico inteiro do Git, para ler o commit publicado):
    python3 tests/homologacao/ensaio.py [--pasta /tmp/ensaio] [--etapas regras,instalacao]

1. Versão publicada: o commit do ``deploy/versao-x/publicacao.json`` mais recente. O código dela é extraído do Git.
2. Base: ``base_dono.py`` cria o banco com o código da 3.5.0 (``versao_publicada.BASE_COMMIT``), na forma que a produção tem,
   com "hoje" em 24/12/2026; a publicada do momento abre a base em seguida (primeiro passo do verificador). Além da base com
   o turno de valor fixo aberto pela agenda (como na produção), há duas variações: turno fixo sem vínculo com a agenda e
   turno por hora na RT166.
3. Regras (``scripts/homologar.py``): publicada x candidata (a árvore atual) sobre a mesma cópia, com o painel em ontem, hoje
   e amanhã em relação à base, e as variações no dia.
4. Instalação (se houver ``deploy/versao-y/`` sem publicação): o gerador monta o pacote do HEAD; uma hospedagem fictícia
   recebe o código da publicada e a base, aberta pela publicada (com a migração dela, como no ar); o verificador roda como
   na hospedagem (pacote extraído). Com a publicada já entrando por e-mail e sem o script no pacote (3.11.0 em diante), o usuário
   do dono fictício é criado antes pelo script da publicada, como está no ar. Se o pacote trouxer ``scripts/criar_usuario_dono.py`` (3.10.0, #80): o instalador sem
   esse passo é recusado sem mudar nada, e o script do pacote extraído cria o usuário fictício (pessoa@exemplo.invalid)
   antes da instalação. O instalador instala; a versão nova responde /health; o reverter devolve o código (sem
   access_users.py); a publicada volta a responder e a entrar com a senha; as tabelas financeiras e o esquema ficam iguais
   aos de antes da instalação; e a reinstalação (script de novo, instalador) passa. Publicada já com entrada por e-mail
   (3.10.0 em diante): a hospedagem fictícia ganha o usuário 1 fictício antes de tudo, como no ar, e o pacote sem o script
   instala, reverte e reinstala só com o instalador.
Sai com 0 só se tudo passar. A saída não tem valores (a base é fictícia, mas o formato é o da hospedagem).
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO / 'scripts'))
import base_dono  # noqa: E402
import homologar  # noqa: E402
import versao_publicada  # noqa: E402

HEALTH = r'''
import io, json, sys
from pathlib import Path
code = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(code))
import wsgi
host = json.loads((code / "data" / "deployment.json").read_text())["origin"].split("//", 1)[1]
answer = {}
body = b"".join(wsgi.application({"PATH_INFO": "/health", "REQUEST_METHOD": "GET", "HTTP_HOST": host, "wsgi.url_scheme": "https",
                                  "wsgi.input": io.BytesIO(b""), "REMOTE_ADDR": "127.0.0.1"}, lambda s, h: answer.update(status=s)))
print("ok" if answer.get("status", "").startswith("200") and json.loads(body).get("status") == "ok" else "falhou")
'''
# Entrada como a tela da versão no ar: com access_users.py (#80), {email, password}; sem ele (a publicada), só {password}. A
# senha e o e-mail fictícios chegam pela entrada padrão. Imprime o status da resposta.
ENTRADA = r'''
import io, json, sys
from pathlib import Path
code = Path(sys.argv[1]).resolve()
given = json.loads(sys.stdin.read())
sys.path.insert(0, str(code))
import wsgi
origin = json.loads((code / "data" / "deployment.json").read_text())["origin"]
body = {"password": given["senha"]} if not (code / "access_users.py").is_file() else {"email": given["email"], "password": given["senha"]}
raw = json.dumps(body).encode()
answer = {}
b"".join(wsgi.application({"PATH_INFO": "/entrar", "REQUEST_METHOD": "POST", "HTTP_HOST": origin.split("//", 1)[1], "wsgi.url_scheme": "https",
                           "wsgi.input": io.BytesIO(raw), "REMOTE_ADDR": "127.0.0.1", "CONTENT_TYPE": "application/json",
                           "CONTENT_LENGTH": str(len(raw)), "HTTP_ORIGIN": origin, "HTTP_X_META_REQUEST": "1"},
                          lambda s, h: answer.update(status=s)))
print(answer.get("status", "").split(" ")[0])
'''


class Etapas:
    def __init__(self):
        self.resultados = []

    def rodar(self, nome, funcao):
        inicio = time.monotonic()
        print(f'\n=== {nome}', flush=True)
        try:
            ok = funcao()
        except SystemExit as erro:
            print(f'parou: {erro}', flush=True)
            ok = False
        except Exception as erro:  # base fictícia: o erro completo ajuda a corrigir
            print(f'erro: {type(erro).__name__}: {erro}', flush=True)
            ok = False
        duracao = time.monotonic() - inicio
        self.resultados.append((nome, bool(ok), duracao))
        print(f'--- {nome}: {"OK" if ok else "FALHOU"} ({duracao:.1f} s)', flush=True)
        return ok


def run(*command, cwd=REPO, check_output=False):
    done = subprocess.run([str(c) for c in command], cwd=str(cwd), capture_output=True, text=True, timeout=1800)
    for line in (done.stdout + done.stderr).strip().splitlines()[-40:]:
        print('    ' + line, flush=True)
    return done


def health(code):
    done = subprocess.run([sys.executable, '-I', '-B', '-c', HEALTH, str(code)], cwd=str(code), capture_output=True, text=True, timeout=600)
    return done.returncode == 0 and done.stdout.strip().endswith('ok')


def entra(code):
    """A versão no ar em ``code`` entra com a senha fictícia da base (e o e-mail fictício, se for versão com e-mail)."""
    done = subprocess.run([sys.executable, '-I', '-B', '-c', ENTRADA, str(code)], cwd=str(code), capture_output=True, text=True, timeout=600,
                          input=json.dumps({'email': base_dono.EMAIL_FICTICIO, 'senha': base_dono.SENHA_FICTICIA}))
    return done.returncode == 0 and done.stdout.strip().endswith('200')


def tabelas_declaradas():
    """Tabelas novas da migração declaradas em mudancas_aprovadas.json (esquema.tabela_nova): as únicas que podem ficar no banco
    depois da reversão."""
    return {m.get('objeto') for arquivo in mudancas_da_versao() for m in json.loads(arquivo.read_text()).get('mudancas', [])
            if m.get('tipo') == 'esquema.tabela_nova'}


def reversao_certa(saida):
    """Resposta do reverter.py: código anterior restaurado e o esquema de antes igual. Sem migração (3.6.0), o esquema inteiro é o
    de antes ("esquema_igual_ao_de_antes"). Com migração (3.7.0), o que existia antes fica igual ("esquema_anterior_igual") e só
    as tabelas novas declaradas ficam ("tabelas_da_versao_que_ficam")."""
    linhas = [linha for linha in saida.splitlines() if linha.strip().startswith('{')]
    try:
        resposta = json.loads(linhas[0]) if linhas else {}
    except ValueError:
        return False
    if resposta.get('status') != 'codigo_anterior_restaurado':
        return False
    if resposta.get('esquema_igual_ao_de_antes') is True:
        return True
    return resposta.get('esquema_anterior_igual') is True and set(resposta.get('tabelas_da_versao_que_ficam') or []) <= tabelas_declaradas()


def mudancas_da_versao(trabalho=None):
    """Arquivo(s) de mudanças. Com ``trabalho`` (regras no CI): as da próxima versão somadas às da última publicada, estas como
    herdadas; entre versões, só as da publicada, herdadas. Sem ``trabalho`` (verificador como na hospedagem e reversão): o
    mudancas_aprovadas.json da próxima versão, como vai no pacote."""
    if trabalho:
        # Regras no CI: a mesma escolha dos testes do verificador (versao_publicada.changes_for_tests). As entradas da última
        # publicada entram sempre como herdadas; com a próxima versão, somadas às dela (a dela prevalece no mesmo tipo e objeto).
        arquivo, _ = versao_publicada.changes_for_tests(Path(trabalho) / 'mudancas-do-ensaio.json', REPO)
        return [arquivo]
    # Como na hospedagem (pacote da próxima versão): só o arquivo dela.
    pasta = versao_publicada.candidate()
    arquivo = pasta / 'mudancas_aprovadas.json' if pasta else None
    return [arquivo] if arquivo and arquivo.is_file() else []


def ultima_publicada():
    return versao_publicada.last_published(REPO)


def versao_da_candidata():
    """Versão da próxima versão (deploy/versao-y sem publicação): a candidata, que é o código desta árvore. Entre versões, a da
    última publicada (as mudanças dela valem como herdadas)."""
    pasta = versao_publicada.candidate() or ultima_publicada()
    return pasta.name.removeprefix('versao-') if pasta else None


def regras(pasta, publicada, dados, variacoes):
    hoje = date.fromisoformat(base_dono.HOJE)
    rodadas = [(f'base do dono, painel {nome}', dados, dia.isoformat()) for nome, dia in
               (('antes do dia (ontem)', hoje - timedelta(days=1)), ('no dia (hoje)', hoje), ('depois do dia (amanhã)', hoje + timedelta(days=1)))]
    rodadas += [(f'variação: turno {turno}, painel no dia', pasta_base, hoje.isoformat()) for turno, pasta_base in variacoes.items()]
    aprovado = True
    for nome, base, dia in rodadas:
        print(f'\n-- {nome}: {dia}', flush=True)
        ok, _ = homologar.homologar(base, publicada, REPO, dia=dia, hora='12:00', trabalho=pasta, mudancas=mudancas_da_versao(pasta), versao=versao_da_candidata(),
                                    out=lambda line: print('    ' + line, flush=True))
        aprovado = aprovado and ok
    return aprovado


def codigo(raiz):
    """Conteúdo do código da hospedagem fictícia, sem dados e sem os .pyc que o Python grava ao subir a aplicação."""
    return {p.relative_to(raiz): p.read_bytes() for p in raiz.rglob('*') if p.is_file() and 'data' not in p.relative_to(raiz).parts
            and '__pycache__' not in p.parts}


def usuario_da_publicada(raiz):
    """Publicada já com entrada por e-mail (3.10.0 em diante, #80): o usuário 1 fictício existe desde a publicação dela, como na
    hospedagem. É gravado como o criar_usuario_dono.py grava, pelo access_users.py da publicada: as tabelas dela e o usuário 1
    com o sal, as iterações e o hash de owner-auth.json. Só dados fictícios."""
    import importlib.util
    import sqlite3
    from contextlib import closing
    spec = importlib.util.spec_from_file_location('access_users_publicada', str(raiz / 'access_users.py'))
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    credencial = json.loads((raiz / 'data' / 'owner-auth.json').read_text())
    with closing(sqlite3.connect(str(raiz / 'data' / 'access.sqlite3'))) as db:
        db.execute('BEGIN IMMEDIATE')
        modulo.ensure_schema(db)
        modulo.create_user(db, base_dono.EMAIL_FICTICIO, base_dono.APELIDO_FICTICIO, credencial['salt'], credencial['iterations'],
                           credencial['password_hash'], user_id=modulo.OWNER_ID)
        db.commit()


def commit_flag(script):
    """Opção do gerador com o commit da versão anterior (por exemplo, --commit-350), lida do próprio gerador."""
    found = re.findall(r"add_argument\(\s*'(--commit-\d+)'", script.read_text())
    if len(found) != 1:
        raise SystemExit(f'Não achei a opção --commit-<versão anterior> em {script}.')
    return found[0]


def instalacao(pasta, publicada, commit_publicado, dados, verificador):
    pasta_versao = versao_publicada.candidate()
    if pasta_versao is None:
        print('Nenhuma deploy/versao-y/ sem publicacao.json: não há versão candidata para instalar. Nada a ensaiar.')
        return True
    print(f'versão candidata: {pasta_versao.name}; publicada: commit {commit_publicado[:7]}', flush=True)
    gerador = pasta_versao / 'gerar_pacote.py'
    dist = pasta / 'dist'
    feito = run(sys.executable, gerador, '--commit', 'HEAD', commit_flag(gerador), commit_publicado, '--saida', dist)
    pacotes = sorted(dist.glob('*.zip'))
    if feito.returncode or len(pacotes) != 1:
        print('o gerador não produziu o pacote')
        return False
    pacote = pacotes[0]
    # Hospedagem fictícia: código da publicada, configuração e a base do dono (com acesso e origem fictícios).
    raiz = pasta / 'home' / 'Behoms' / 'metas'
    shutil.copytree(publicada, raiz)
    shutil.copytree(dados, raiz / 'data')
    shutil.copy2(raiz / 'data' / 'config.json', raiz / 'config.json')
    # Como no ar: a publicada já abriu a base (Reload) e fez a migração dela, se tiver uma (a 3.7.0 criou entry_details e
    # client_agreements). Sem isso, a base criada pela 3.5.0 não estaria no esquema da publicada, e o instalador de uma versão
    # sem migração (3.8.0) recusaria a base, com razão.
    if not health(raiz):
        print('a publicada não abriu a base da hospedagem fictícia')
        return False
    if (raiz / 'access_users.py').is_file():
        usuario_da_publicada(raiz)
    backups = pasta / 'home' / 'Behoms' / 'backups'
    extraido = pasta / 'deploy'
    with zipfile.ZipFile(pacote) as zipado:
        zipado.extractall(extraido)
    publicada_ultima = ultima_publicada()
    script_publicado = publicada_ultima / 'criar_usuario_dono.py' if publicada_ultima else None
    if (raiz / 'access_users.py').is_file() and not (extraido / 'scripts' / 'criar_usuario_dono.py').is_file() \
            and script_publicado is not None and script_publicado.is_file():
        # Como no ar depois da 3.10.0 (#80): o usuário do dono já existe, criado pelo script da publicada antes da instalação
        # dela. A versão candidata (3.11.0 em diante) não traz o script e só confere o acesso.
        print(f'\n-- usuário do dono (fictício) pelo criar_usuario_dono.py da {publicada_ultima.name}, como no ar', flush=True)
        retorno, saida = base_dono.criar_usuario(script_publicado, raiz)
        if retorno:
            print('    ' + (saida.strip().splitlines() or ['sem saída'])[-1], flush=True)
            return False
    antes = homologar.read_facts(raiz / 'data' / 'metas.sqlite3')
    codigo_antes = codigo(raiz)

    print('\n-- verificador como na hospedagem: --publicada <raiz> --candidata <pacote extraído>', flush=True)
    # Como na hospedagem: o mudancas_aprovadas.json da versão vai junto do homologar.py, na pasta scripts/ do pacote extraído.
    for arquivo in mudancas_da_versao():
        shutil.copy2(arquivo, extraido / 'scripts' / 'mudancas_aprovadas.json')
    ok_regras, _ = homologar.homologar(raiz / 'data', raiz, extraido, dia=base_dono.HOJE, hora='12:00', trabalho=pasta,
                                       out=lambda line: print('    ' + line, flush=True))
    depois_regras = homologar.read_facts(raiz / 'data' / 'metas.sqlite3')
    intacta = depois_regras['financeiro'] == antes['financeiro'] and depois_regras['agenda'] == antes['agenda']
    print(f'    base de origem intacta depois do verificador: {"sim" if intacta else "NÃO"}', flush=True)

    script_do_dono = extraido / 'scripts' / 'criar_usuario_dono.py'
    sem_script_recusado, usuario_criado = True, True
    if script_do_dono.is_file():
        # 3.10.0 (#80): sem o usuário do dono, o instalador recusa sem mudar nada; depois, o script do pacote extraído o cria.
        print('\n-- instalador sem o criar_usuario_dono.py (tem de recusar)', flush=True)
        feito = run(sys.executable, extraido / 'scripts' / 'instalar.py', pacote, '--raiz', raiz, '--backups', backups, cwd=extraido)
        sem_script_recusado = feito.returncode != 0 and 'criar_usuario_dono.py' in feito.stdout + feito.stderr and codigo(raiz) == codigo_antes
        print(f'    recusado sem mudar o código: {"sim" if sem_script_recusado else "NÃO"}', flush=True)
        print('\n-- criar_usuario_dono.py do pacote extraído (usuário fictício)', flush=True)
        retorno, saida = base_dono.criar_usuario(script_do_dono, raiz)
        for linha in saida.strip().splitlines()[-6:]:
            print('    ' + linha, flush=True)
        usuario_criado = retorno == 0

    print('\n-- instalador', flush=True)
    feito = run(sys.executable, extraido / 'scripts' / 'instalar.py', pacote, '--raiz', raiz, '--backups', backups, cwd=extraido)
    instalado = feito.returncode == 0 and '"status": "instalado_aguardando_reload"' in feito.stdout
    nova_responde = instalado and health(raiz)
    nova_entra = nova_responde and entra(raiz)
    print(f'    instalado: {"sim" if instalado else "NÃO"}; versão nova responde /health: {"sim" if nova_responde else "NÃO"}; '
          f'entra: {"sim" if nova_entra else "NÃO"}', flush=True)

    print('\n-- reversão', flush=True)
    copias = sorted(backups.glob('antes-*')) if backups.is_dir() else []
    revertido = False
    if copias:
        feito = run(sys.executable, extraido / 'scripts' / 'reverter.py', copias[-1], cwd=extraido)
        revertido = feito.returncode == 0 and reversao_certa(feito.stdout)
    mesmo_codigo = codigo(raiz) == codigo_antes
    publicada_responde = revertido and health(raiz)
    publicada_entra = publicada_responde and entra(raiz)
    depois = homologar.read_facts(raiz / 'data' / 'metas.sqlite3')
    mesmo_financeiro = depois['financeiro'] == antes['financeiro'] and depois['turnos_abertos'] == antes['turnos_abertos']
    print(f'    revertido: {"sim" if revertido else "NÃO"}; código igual ao de antes: {"sim" if mesmo_codigo else "NÃO"}; '
          f'publicada responde /health: {"sim" if publicada_responde else "NÃO"}; publicada entra: {"sim" if publicada_entra else "NÃO"}; '
          f'tabelas financeiras e turno aberto iguais aos de antes: {"sim" if mesmo_financeiro else "NÃO"}; integridade: {depois["integridade"]}', flush=True)
    # Reinstalação depois de uma volta: o script de novo (idempotente), se o pacote o trouxer, e o instalador.
    print('\n-- reinstalação' + (' (script de novo e instalador)' if script_do_dono.is_file() else ' (só o instalador)'), flush=True)
    retorno = base_dono.criar_usuario(script_do_dono, raiz)[0] if script_do_dono.is_file() else 0
    feito = run(sys.executable, extraido / 'scripts' / 'instalar.py', pacote, '--raiz', raiz, '--backups', backups, cwd=extraido)
    reinstalado = (retorno == 0 and feito.returncode == 0 and '"status": "instalado_aguardando_reload"' in feito.stdout
                   and health(raiz) and entra(raiz))
    print(f'    reinstalado: {"sim" if reinstalado else "NÃO"}', flush=True)
    # O verificador reprovado vira uma etapa à parte no resumo: a instalação e a reversão são conferidas mesmo assim.
    verificador.append(ok_regras and intacta)
    return all((sem_script_recusado, usuario_criado, instalado, nova_responde, nova_entra, revertido, mesmo_codigo, publicada_responde,
                publicada_entra, mesmo_financeiro, depois['integridade'] == 'ok', reinstalado))


def main(argv=None):
    parser = argparse.ArgumentParser(description='Ensaio de homologação com a base fictícia do dono.')
    parser.add_argument('--pasta', type=Path, help='pasta de trabalho (padrão: temporária, apagada no fim)')
    parser.add_argument('--etapas', default='regras,instalacao', help='regras, instalacao ou as duas (padrão)')
    args = parser.parse_args(argv)
    etapas = set(args.etapas.split(','))
    pasta = args.pasta.resolve() if args.pasta else Path(tempfile.mkdtemp(prefix='ensaio-homologacao-'))
    pasta.mkdir(parents=True, exist_ok=True)
    resultado = Etapas()
    try:
        versao, commit = versao_publicada.published()
        print(f'versão publicada: {versao} (commit {commit[:7]}); base fictícia com "hoje" em {base_dono.HOJE}', flush=True)
        publicada = pasta / 'publicada'
        codigo_base = pasta / 'codigo-da-base'
        dados = pasta / 'base-dono'
        variacoes = {turno: pasta / ('base-dono-' + turno) for turno in base_dono.TURNOS if turno != 'fixo'}

        def preparar():
            versao_publicada.extract(commit, publicada)
            versao_publicada.extract(versao_publicada.BASE_COMMIT, codigo_base)
            print(f'    base criada pelo código de {versao_publicada.BASE_COMMIT[:7]}: '
                  + json.dumps(base_dono.criar(codigo_base, dados), ensure_ascii=False), flush=True)
            for turno, pasta_base in variacoes.items():
                print(f'    variação {turno}: ' + json.dumps(base_dono.criar(codigo_base, pasta_base, turno=turno), ensure_ascii=False), flush=True)
            return True

        resultado.rodar('código da publicada e base fictícia do dono', preparar)
        if 'regras' in etapas:
            resultado.rodar('regras de negócio: publicada x candidata (ontem, hoje, amanhã e variações do turno aberto)',
                            lambda: regras(pasta, publicada, dados, variacoes))
        if 'instalacao' in etapas:
            verificador = []
            resultado.rodar('ensaio de instalação e reversão da versão candidata',
                            lambda: instalacao(pasta, publicada, commit, dados, verificador))
            if verificador:
                resultado.resultados.append(('verificador como na hospedagem (pacote extraído), base de origem intacta', verificador[0], 0.0))
    finally:
        if not args.pasta:
            shutil.rmtree(pasta, ignore_errors=True)
    print('\nResumo do ensaio:')
    for nome, ok, duracao in resultado.resultados:
        print(f'  [{"OK" if ok else "FALHOU"}] {nome} ({duracao:.1f} s)')
    return 0 if resultado.resultados and all(ok for _, ok, _ in resultado.resultados) else 1


if __name__ == '__main__':
    sys.exit(main())
