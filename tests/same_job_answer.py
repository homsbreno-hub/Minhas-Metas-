"""Ajudantes dos testes para a pergunta "É o mesmo trabalho?" (issue #58) e para o turno de valor fixo de versões anteriores.

A resposta só vale com a prova da pergunta (``same_job_token``), como a tela faz: o pedido vai primeiro sem resposta; se o servidor
pergunta, o mesmo pedido volta com a resposta e a prova. Sem pergunta (nenhum lançamento no dia), o primeiro envio já grava.
"""
import uuid

from calculations import commission_divisor
from domain import SameJobQuestion, local_time


def answer(store, proposal_id, same_job=None, same_job_entry=None, **kw):
    """Confirma a proposta como a tela: com a pergunta, responde ``same_job`` (e ``same_job_entry``, ou o primeiro lançamento)."""
    if same_job is None:
        return store.apply(proposal_id, **kw)
    try:
        return store.apply(proposal_id, **kw)
    except SameJobQuestion as asked:
        entry = (same_job_entry or asked.question['entry_id']) if same_job else None
        return store.apply(proposal_id, same_job=same_job, same_job_entry=entry, same_job_token=asked.question['token'], **kw)


def question(call):
    """Faz o pedido sem resposta e devolve a pergunta (falha se o servidor não perguntar)."""
    try:
        call()
    except SameJobQuestion as asked:
        return asked.question
    raise AssertionError('O servidor não perguntou "É o mesmo trabalho?".')


def command(store, a):
    """``store.command`` como a tela: ``same_job``/``same_job_entry`` no pedido viram a resposta da pergunta, com a prova."""
    a = dict(a)
    same_job, entry = a.pop('same_job', None), a.pop('same_job_entry', None)
    if same_job is None:
        return store.command(a)
    try:
        return store.command(a)
    except SameJobQuestion as asked:
        chosen = (entry or asked.question['entry_id']) if same_job else None
        return store.command({**a, 'same_job': same_job, 'same_job_entry': chosen, 'same_job_token': asked.question['token']})


def legacy_fixed_shift(store, place_id, day, time, fixed_cents, agenda_id=None):
    """Turno de valor fixo aberto por uma versão anterior à regra "turno só por hora" (issue #45): hoje o início é recusado, mas um
    turno assim que ficou aberto continua podendo ser encerrado. Gravado direto na base, como a versão anterior gravava."""
    with store.connection() as db:
        place = db.execute('SELECT * FROM workplaces WHERE id=?', (place_id,)).fetchone()
        ident = uuid.uuid4().hex
        db.execute("INSERT INTO shifts VALUES(?,?,NULL,'open',?,?,0,?,?,NULL)",
                   (ident, local_time(day, time).isoformat(), place['id'], place['name'], fixed_cents, commission_divisor(place['id'], day, place['commission_divisor'])))
        if agenda_id:
            db.execute('INSERT INTO shift_agenda VALUES(?,?)', (ident, agenda_id))
    return ident
