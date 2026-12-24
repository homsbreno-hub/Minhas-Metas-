"""Volta só o código da versão 3.5.0 para o da 3.4.0, a partir do backup da instalação. Nunca altera o banco.

Uso (no console da hospedagem, com a aplicação desligada na aba Web: "Disable"):
    python3 scripts/reverter.py /home/Behoms/backups/antes-3.5.0-<data> [--raiz /home/Behoms/metas] [--forcar]

Os arquivos que a instalação trocou voltam ao conteúdo de antes (conferido pelo sha256 gravado no backup). Os que ela
criou (clients.py) são removidos. Se algum arquivo mudou depois da instalação (correção feita direto na hospedagem), a
reversão para e lista os arquivos; --forcar segue mesmo assim.

O banco fica como está. A migração da 3.5.0 deixou nele a coluna ``workplaces.category`` e a tabela ``entry_terms``, e o
código da 3.4.0 não sobe com a coluna nova (grava ``workplaces`` sem nomear as colunas). Por isso, depois deste script e
ANTES de religar: ``python3 scripts/reverter_clientes.py <raiz>/data --confirmar``, que desfaz só o esquema e mantém
todos os lançamentos (ver ROTEIRO.md, seção 7). Este script só lê o esquema, sem alterar nada, para dizer se é preciso.
"""
import argparse
import json
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from arquivos import FILES, NEW_FILES, VERSION, migrated, safe_path, schema_summary, sha256  # noqa: E402
from instalar import atomic_write  # noqa: E402


class RevertError(RuntimeError):
    """Motivo da parada. A reversão confere tudo antes de trocar o primeiro arquivo."""


def revert(backup, root=None, force=False, out=print):
    backup = Path(backup).resolve()
    try:
        record = json.loads((backup / 'reversao.json').read_text())
    except (OSError, ValueError):
        raise RevertError(f'{backup} não tem um reversao.json legível. Use a pasta antes-{VERSION}-<data> criada pela instalação.') from None
    files = record.get('arquivos') or {}
    if record.get('versao') != VERSION or set(files) != set(FILES) or not all(safe_path(name) for name in files):
        raise RevertError('A lista de reversão não corresponde à versão ' + VERSION + '. Nada foi alterado.')
    root = Path(root or record['raiz']).resolve()
    if not (root / 'wsgi.py').is_file() or not (root / 'data' / 'metas.sqlite3').is_file():
        raise RevertError(f'{root} não parece a pasta da aplicação publicada. Nada foi alterado.')
    # Lê e confere todo o backup antes da primeira troca.
    try:
        with zipfile.ZipFile(backup / 'codigo-anterior.zip') as source:
            restore = {name: source.read(name) for name, item in files.items() if item['existia']}
    except (OSError, KeyError, zipfile.BadZipFile):
        raise RevertError('O backup do código está incompleto ou ilegível. Nada foi alterado.') from None
    for name, data in restore.items():
        if sha256(data) != files[name]['sha256_antes']:
            raise RevertError('O backup do código não confere com o registro: ' + name + '. Nada foi alterado.')

    def current(name):
        return sha256((root / name).read_bytes()) if (root / name).is_file() else None

    # Já de volta ao anterior (reversão interrompida e repetida) não conta como mudança feita depois da instalação.
    changed = sorted(name for name, item in files.items() if current(name) not in (item['sha256_instalado'], item['sha256_antes']))
    if changed and not force:
        raise RevertError('Estes arquivos mudaram depois da instalação e a reversão apagaria a mudança: ' + ', '.join(changed)
                          + '. Confira com o responsável; para seguir mesmo assim, rode de novo com --forcar. Nada foi alterado.')
    removed = []
    try:
        for name, item in files.items():
            if item['existia']:
                atomic_write(root / name, restore[name])
            elif (root / name).exists():
                (root / name).unlink()
                removed.append(name)
    except OSError as error:
        raise RevertError(f'A reversão parou no meio ({type(error).__name__}: {str(error)[:200]}). O código está misturado entre as '
                          'duas versões: não religue. Resolva o erro (por exemplo, espaço em disco) e rode a reversão de novo.') from None
    wrong = [name for name, data in restore.items() if (root / name).read_bytes() != data]
    if wrong:
        raise RevertError('Arquivos não ficaram iguais ao backup: ' + ', '.join(wrong) + '. Rode a reversão de novo.')
    data = root / 'data'
    try:
        schema_pending = migrated(schema_summary(data / 'metas.sqlite3')) and not migrated(record.get('esquema_antes') or
                                                                                           {'workplaces_category': None, 'entry_terms': None})
    except Exception:  # leitura só informativa: a reversão do código já terminou
        schema_pending = None
    result = {'status': 'codigo_anterior_restaurado', 'restaurados': len(restore), 'removidos': removed,
              'alterados_depois_da_instalacao': changed, 'banco': 'não foi alterado',
              'esquema_clientes_a_desfazer': schema_pending}
    out(json.dumps(result, ensure_ascii=False))
    script = Path(__file__).resolve().parent / 'reverter_clientes.py'
    if schema_pending is False:
        out('Código da 3.4.0 restaurado e a base já está sem o esquema de clientes. Religue (Enable) e faça Reload na aba Web.')
    else:
        out(f'Código da 3.4.0 restaurado. Antes de religar, desfaça o esquema de clientes (a 3.4.0 não abre a base migrada):\n'
            f'  python3 "{script}" "{data}"              # mostra o que faria\n'
            f'  python3 "{script}" "{data}" --confirmar  # backup e reversão do esquema, lançamentos mantidos\n'
            'Depois: Enable e Reload na aba Web.')
    for name in NEW_FILES:
        if (root / name).exists():
            out(f'ATENÇÃO: {name} continua na pasta.')
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=f'Volta só o código da versão {VERSION} para o anterior.')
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
