"""Volta o código da versão 3.9.0 para o da 3.8.0, a partir do backup da instalação. Nunca altera o banco.

Uso (no console da hospedagem):
    python3.13 scripts/reverter.py /home/Behoms/backups/antes-3.9.0-<data> [--raiz /home/Behoms/metas] [--forcar]

Os arquivos que a instalação trocou voltam ao conteúdo de antes (conferido pelo sha256 gravado no backup). A 3.9.0 não
cria arquivo novo (``NEW_FILES`` vazio), então nada é removido. Os três arquivos da consulta pública que a 3.9.0 deixa de
levar (``LEFT_BEHIND``) não foram tocados pela instalação: a reversão confere que continuam com o conteúdo de antes e, se
algum tiver sumido (apagado à mão depois da instalação), devolve-o do backup do código; assim o código no ar volta a ser
exatamente o da 3.8.0. Se algum arquivo mudou depois da instalação (correção feita direto na hospedagem), a reversão para e
lista os arquivos; --forcar segue mesmo assim. Serve também para desfazer uma instalação interrompida (código misturado ou
sem a conferência final).

O banco fica como está: a 3.9.0 não tem migração, e o código da 3.8.0 abre a base como ela está. Depois deste script, basta o
Reload. O script só lê o esquema, sem alterar nada, para confirmar que ele continua exatamente o de antes da instalação. Usa a
mesma trava da instalação: nunca roda ao mesmo tempo que uma instalação ou outra reversão.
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
