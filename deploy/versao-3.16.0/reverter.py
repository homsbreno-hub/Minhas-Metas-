"""Volta o código da versão 3.16.0 para o da 3.15.0, a partir do backup da instalação. Nunca altera os bancos.

Uso (no console da hospedagem), com o comando exato que o instalador imprime em "Para voltar":
    python3.13 /home/Behoms/backups/antes-3.16.0-<data>/scripts/reverter.py /home/Behoms/backups/antes-3.16.0-<data> \
        [--raiz /home/Behoms/metas] [--forcar]
O argumento (a pasta do backup) é obrigatório. Depois, Reload na aba Web.

Os arquivos que a instalação trocou voltam ao conteúdo de antes (conferido pelo sha256 gravado no backup). Os 4 arquivos
novos da 3.16.0 (``NEW_FILES``: ``rei_cadastro.py``, ``rei_names.py``, ``rei_habits.py`` e ``rei_voice.py``) são removidos;
nenhum arquivo fica de fora (``LEFT_BEHIND`` vazio). Se algum arquivo mudou depois da
instalação (correção feita direto na hospedagem), a reversão para e lista os arquivos; --forcar segue mesmo assim. Serve
também para desfazer uma instalação interrompida (código misturado ou sem a conferência final).

Os bancos ficam como estão: o esquema de data/metas.sqlite3 e o de data/access.sqlite3 não mudam na 3.16.0, e nada que
a 3.16.0 grava (lançamentos, metas, encerramentos) muda de forma: a 3.15.0 lê tudo como está. As chaves
da Rei 3 que a 3.16.0 tiver gravado em ``meta`` (``rei_payday:``, ``rei_alias:``, ``salary_source:``, ``rei_record:``,
``created_workplace_card:`` e ``rei_place_off:``), o campo ``place_key`` de ``rei_initiative:``, as empresas e acordos
cadastrados pelo Rei e as propostas e ações novas ficam (a reversão não apaga dado); a 3.15.0 não lê as chaves novas, e
as empresas e acordos cadastrados pelo Rei são linhas comuns de ``workplaces`` e ``client_agreements``. Os campos novos de ``chat_draft`` e ``chat_options`` (controle
temporário do chat) também ficam; a 3.15.0 continua lendo dessas chaves só os campos que já conhecia. O script só lê o esquema, sem alterar nada, para confirmar que ele continua exatamente o de antes da instalação. Usa a mesma
trava da instalação: nunca roda ao mesmo tempo que uma instalação ou outra reversão.
"""
import argparse
import json
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from arquivos import FILES, LEFT_BEHIND, NEW_FILES, PREVIOUS, VERSION, safe_path, schema_summary, sha256  # noqa: E402
from instalar import INSTALL_MARKER, AppBusy, app_lock, atomic_write  # noqa: E402


class RevertError(RuntimeError):
    """Motivo da parada. A reversão confere tudo antes de trocar o primeiro arquivo."""


def revert(backup, root=None, force=False, out=print):
    """Reversão com a mesma trava da instalação (como na 3.6.0, #61): nunca ao mesmo tempo que uma instalação ou outra
    reversão."""
    try:
        target = Path(root or json.loads((Path(backup).resolve() / 'reversao.json').read_text())['raiz']).resolve()
    except (OSError, ValueError, KeyError, TypeError):
        target = None
    if target is None or not target.is_dir():
        return revert_unlocked(backup, root, force, out)  # ela mesma diz o que falta no backup ou na pasta
    try:
        with app_lock(target, out):
            return revert_unlocked(backup, root, force, out)
    except AppBusy:
        raise RevertError('Uma instalação ou outra reversão está rodando agora para esta aplicação (outro console?). Espere ela '
                          'terminar e rode de novo. Nada foi alterado.') from None


def revert_unlocked(backup, root=None, force=False, out=print):
    backup = Path(backup).resolve()
    try:
        record = json.loads((backup / 'reversao.json').read_text())
    except (OSError, ValueError):
        raise RevertError(f'{backup} não tem um reversao.json legível. Use a pasta antes-{VERSION}-<data> criada pela instalação.') from None
    files = record.get('arquivos') or {}
    left = record.get('deixados_na_hospedagem')
    if record.get('versao') != VERSION or set(files) != set(FILES) or not all(safe_path(name) for name in files) \
            or not isinstance(left, dict) or set(left) != set(LEFT_BEHIND):
        raise RevertError('A lista de reversão não corresponde à versão ' + VERSION + '. Nada foi alterado.')
    root = Path(root or record['raiz']).resolve()
    if not (root / 'wsgi.py').is_file() or not (root / 'data' / 'metas.sqlite3').is_file():
        raise RevertError(f'{root} não parece a pasta da aplicação publicada. Nada foi alterado.')
    # Lê e confere todo o backup antes da primeira troca.
    try:
        with zipfile.ZipFile(backup / 'codigo-anterior.zip') as source:
            restore = {name: source.read(name) for name, item in files.items() if item['existia']}
            kept = {name: source.read(name) for name, item in left.items() if item['existia']}
    except (OSError, KeyError, zipfile.BadZipFile):
        raise RevertError('O backup do código está incompleto ou ilegível. Nada foi alterado.') from None
    for name, data in restore.items():
        if sha256(data) != files[name]['sha256_antes']:
            raise RevertError('O backup do código não confere com o registro: ' + name + '. Nada foi alterado.')
    for name, data in kept.items():
        if sha256(data) != left[name]['sha256_antes']:
            raise RevertError('O backup do código não confere com o registro: ' + name + '. Nada foi alterado.')

    def current(name):
        return sha256((root / name).read_bytes()) if (root / name).is_file() else None

    # Já de volta ao anterior (reversão interrompida e repetida) não conta como mudança feita depois da instalação.
    changed = sorted(name for name, item in files.items() if current(name) not in (item['sha256_instalado'], item['sha256_antes']))
    # Os que a instalação não tocou: sumir (apagados depois) não é mudança, a reversão os devolve; outro conteúdo é, e só com
    # --forcar volta ao de antes. Um que não existia antes da instalação e apareceu depois também conta como mudança.
    changed += sorted(name for name, item in left.items() if current(name) not in (item['sha256_antes'], None)
                      or (not item['existia'] and current(name) is not None))
    changed = sorted(changed)
    if changed and not force:
        raise RevertError('Estes arquivos mudaram depois da instalação e a reversão apagaria a mudança: ' + ', '.join(changed)
                          + '. Confira com o responsável; para seguir mesmo assim, rode de novo com --forcar. Nada foi alterado.')
    removed, returned = [], []
    try:
        for name, item in files.items():
            if item['existia']:
                atomic_write(root / name, restore[name])
            elif (root / name).exists():
                (root / name).unlink()
                removed.append(name)
        for name, data in kept.items():
            if current(name) != left[name]['sha256_antes']:
                atomic_write(root / name, data)  # sumiu ou mudou depois da instalação (este, só com --forcar)
                returned.append(name)
        for name, item in left.items():
            if not item['existia'] and (root / name).exists():
                (root / name).unlink()  # não existia antes da instalação (só com --forcar): sai, como os NEW_FILES
                removed.append(name)
        # A pasta que só a instalação criou (como static/vendor na 3.14.0) e ficou vazia sai também. Só pasta vazia, nunca static/.
        for name in removed:
            folder = (root / name).parent
            while folder not in (root, root / 'static') and folder.is_dir() and not any(folder.iterdir()):
                folder.rmdir()
                folder = folder.parent
    except OSError as error:
        raise RevertError(f'A reversão parou no meio ({type(error).__name__}: {str(error)[:200]}). O código está misturado entre as '
                          'duas versões: não faça Reload. Resolva o erro (por exemplo, espaço em disco) e rode a reversão de novo.') from None
    wrong = [name for name, data in {**restore, **kept}.items() if not (root / name).is_file() or (root / name).read_bytes() != data]
    if wrong:
        raise RevertError('Arquivos não ficaram iguais ao backup: ' + ', '.join(wrong) + '. Rode a reversão de novo.')
    try:
        (backup / INSTALL_MARKER).unlink(missing_ok=True)  # instalação interrompida: a conferência final não vai mais acontecer
    except OSError:
        pass
    try:
        # Sem migração: o esquema inteiro (tabelas, índices, gatilhos e visões, pelo SQL) igual ao de antes da instalação.
        now = schema_summary(root / 'data' / 'metas.sqlite3')
        earlier = record.get('esquema_antes') or {}
        same_schema = bool(earlier.get('objetos')) and now['objetos'] == earlier['objetos'] and now['hash'] == earlier.get('hash')
    except Exception:  # leitura só informativa: a reversão do código já terminou
        same_schema = None
    accepted = sorted(record.get('divergencias_aceitas') or [])
    result = {'status': 'codigo_anterior_restaurado', 'restaurados': len(restore), 'removidos': removed,
              'deixados_conferidos': sorted(kept), 'deixados_devolvidos': sorted(returned),
              'alterados_depois_da_instalacao': changed, 'banco': 'não foi alterado', 'esquema_igual_ao_de_antes': same_schema,
              'acesso': 'não foi alterado',
              'codigo_restaurado': f'o da {PREVIOUS}' if not accepted else 'o de antes da instalação, com divergências: ' + ', '.join(accepted)}
    out(json.dumps(result, ensure_ascii=False))
    # Instalação feita com --aceitar-divergencia: o código de antes não era o do pacote anterior, e é ele que volta.
    label = (f'Código da {PREVIOUS} restaurado' if not accepted else
             f'Código de antes da instalação restaurado (não era o do pacote {PREVIOUS}; diferentes: {", ".join(accepted)})')
    if same_schema:
        out(f'{label}; o esquema do banco continua igual ao de antes da instalação. Faça Reload na aba Web.')
    else:
        out(f'{label}, mas o esquema do banco não confere com o de antes da instalação. '
            'Não faça Reload antes de falar com o responsável.')
    for name in NEW_FILES:
        if (root / name).exists():
            out(f'ATENÇÃO: {name} continua na pasta.')
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=f'Volta o código da versão {VERSION} para o da {PREVIOUS}.')
    parser.add_argument('backup', type=Path)
    parser.add_argument('--raiz', default=None, help='pasta da aplicação (padrão: a registrada no backup)')
    parser.add_argument('--forcar', action='store_true')
    args = parser.parse_args(argv)
    try:
        revert(args.backup, args.raiz, args.forcar)
    except RevertError as error:
        raise SystemExit('Reversão interrompida: ' + str(error))
    return 0


if __name__ == '__main__':
    sys.exit(main())
