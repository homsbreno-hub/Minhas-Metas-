"""Conferência depois da 3.7.0, só leitura: compara o banco no ar com o backup de antes, tabela por tabela e linha por linha.

Uso (logo depois do instalador e do Reload, antes de lançar qualquer coisa):
    python3.13 conferir_depois_370.py /home/Behoms/backups/manual-antes-3.7.0-AAAAMMDD/metas.sqlite3 /home/Behoms/metas/data/metas.sqlite3

Abre os dois arquivos em modo somente leitura (mode=ro). Não grava nada. Não imprime valores, só contagens e "igual/diferente".
Só responde "OK" quando:
  - a migração aconteceu: entry_details e client_agreements existem no depois e não existiam antes, e meta tem schema_trabalhos=1;
  - as tabelas novas estão vazias;
  - todas as tabelas antigas estão iguais, linha por linha (meta só pode ganhar a linha schema_trabalhos=1);
  - nenhum objeto antigo do esquema (tabela, índice, gatilho) sumiu ou mudou, e nenhum objeto novo além das 2 tabelas apareceu;
  - integrity_check = ok e nenhuma chave estrangeira quebrada.
Depois de lançar algo na 3.7.0, as linhas novas aparecem como diferença: isso é normal, e o script serve então para listar
quantas linhas são novas em cada tabela (por exemplo, antes de decidir uma restauração).
"""
import json
import sys
from contextlib import closing
import sqlite3

NEW_TABLES = ('entry_details', 'client_agreements')
MARK = json.dumps(['schema_trabalhos', '1'])


def read(path):
    with closing(sqlite3.connect('file:' + path + '?mode=ro', uri=True, timeout=30)) as db:
        tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        schema = {r[0]: r[1] for r in db.execute("SELECT name, sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'")}
        rows = {t: sorted(json.dumps(list(r), ensure_ascii=False) for r in db.execute(f'SELECT * FROM "{t}"')) for t in tables}
        undated = None
        if 'ledger' in tables:
            undated = db.execute("SELECT COUNT(*) FROM ledger WHERE status IN ('pending','scheduled') AND due_on IS NULL").fetchone()[0]
        return {'schema': schema, 'rows': rows, 'integrity': db.execute('PRAGMA integrity_check').fetchone()[0],
                'fk': len(db.execute('PRAGMA foreign_key_check').fetchall()), 'undated': undated}


before, after = read(sys.argv[1]), read(sys.argv[2])
result, ok = {}, True
for t in sorted(set(before['rows']) | set(after['rows'])):
    if t not in after['rows']:
        result[t] = 'SUMIU'; ok = False
    elif t not in before['rows']:
        result[t] = f'nova, {len(after["rows"][t])} linha(s)'
        ok &= t in NEW_TABLES and not after['rows'][t]
    elif before['rows'][t] == after['rows'][t] and before['schema'][t] == after['schema'][t]:
        result[t] = f'igual ({len(before["rows"][t])} linhas)'
    else:
        gone = set(before['rows'][t]) - set(after['rows'][t])
        new = set(after['rows'][t]) - set(before['rows'][t])
        extra = [json.loads(r)[0] for r in new]
        result[t] = f'DIFERENTE: {len(gone)} linha(s) antiga(s) mudaram ou sumiram, {len(new)} nova(s)' + (f' {extra}' if t == 'meta' else '')
        ok &= t == 'meta' and not gone and extra == ['schema_trabalhos'] and before['schema'][t] == after['schema'][t]
# Objeto antigo que sumiu também conta como alterado (after.get devolve None).
changed_schema = sorted(n for n in before['schema'] if after['schema'].get(n) != before['schema'][n])
new_objects = sorted(set(after['schema']) - set(before['schema']) - set(NEW_TABLES))
migrated = all(t in after['rows'] and t not in before['rows'] for t in NEW_TABLES) and MARK in after['rows'].get('meta', [])
ok &= migrated and not new_objects and not changed_schema and after['integrity'] == 'ok' and after['fk'] == 0
print(json.dumps({'tabelas': result, 'migracao_feita': migrated, 'esquema_antigo_alterado': changed_schema,
                  'objetos_novos_inesperados': new_objects, 'integrity_check': after['integrity'],
                  'chaves_estrangeiras_quebradas': after['fk'],
                  'a_receber_sem_previsao_antes': before['undated'],
                  'conferencia': 'OK' if ok else 'ATENÇÃO: diferença inesperada'},
                 ensure_ascii=False, indent=1))
sys.exit(0 if ok else 1)
