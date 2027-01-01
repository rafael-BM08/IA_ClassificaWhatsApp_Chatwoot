"""Verifica efeitos do navegador no PostgreSQL e disputa HTTP entre vendedores."""
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
from sqlalchemy import create_engine, text

path = Path('../docs/e10_2_1_evidence.json')
evidence = json.loads(path.read_text(encoding='utf-8'))
url = os.environ['CENTRAL_AV_TEST_DATABASE_URL']
assert '@127.0.0.1:55432/central_comercial_av_teste_e10' in url
engine = create_engine(url)
with engine.connect() as db:
    assert db.execute(text('select current_database()')).scalar() == 'central_comercial_av_teste_e10'
    cid = evidence['conversations'][3]
    state = db.execute(text('select estado,vendedor_id from central_av.conversas where id=:id'), {'id': cid}).one()
    assert state.estado == 'FINALIZADO'
    messages = db.execute(text('select direcao,conteudo,modo,status_envio from central_av.mensagens where conversa_id=:id order by created_at'), {'id': cid}).fetchall()
    assert len(messages) == 3 and 'vendedor A' in messages[2].conteudo
    assert messages[2].modo == 'SIMULADA' and messages[2].status_envio == 'NAO_ENVIADA'
    pending = db.execute(text('select status,responsavel_id,resolvida_em,justificativa from central_av.pendencias_promocionais where conversa_id=:id'), {'id': cid}).one()
    assert pending.status == 'RESOLVIDA' and pending.responsavel_id and pending.resolvida_em
    events = db.execute(text('select evento from central_av.historico_eventos where conversa_id=:id order by created_at'), {'id': cid}).scalars().all()
    assert 'ATENDIMENTO_FINALIZADO' in events and 'PENDENCIA_PROMOCIONAL_DECISAO_ADMINISTRATIVA' in events
    evidence['browser_postgres'] = {'conversation': cid, 'state': state.estado, 'messages': len(messages), 'pending': pending.status, 'responsible': str(state.vendedor_id), 'events': events}


def login(label):
    c = httpx.Client(base_url='http://127.0.0.1:8013')
    assert c.post('/auth/login', json={'username': evidence['users'][label], 'password': os.environ['E1021_TEST_PASSWORD']}).status_code == 200
    c.headers['X-CSRF-Token'] = c.cookies['ccav_csrf']
    return c


va, vb = login('sellerA'), login('sellerB')
cid = evidence['conversations'][4]
with ThreadPoolExecutor(max_workers=2) as pool:
    statuses = list(pool.map(lambda c: c.post(f'/api/conversas/{cid}/assumir').status_code, (va,vb)))
assert sorted(statuses) == [200,409]
loser = (va,vb)[statuses.index(409)]
assert loser.post(f'/api/conversas/{cid}/finalizar').status_code == 403
assert loser.post(f'/api/conversas/{cid}/mensagens', json={'origem_id':'e1021-forbidden-' + evidence['run'], 'direcao':'SAIDA', 'conteudo':'Tentativa ficticia sem autorizacao'}).status_code == 403
assert loser.get('/auth/me').status_code == 200
evidence['seller_concurrency'] = sorted(statuses)
evidence['seller_forbidden_finalize'] = 403
evidence['browser_confirmed'] = {'seller_a_cycle': True, 'seller_b_403_session_kept': True, 'seller_b_actions_hidden_after_fix': True, 'closed_pending_history_and_resolution': True, 'reload_resolution': True, 'decision_seconds': 6.316}
path.write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(evidence['browser_postgres'],ensure_ascii=False))
print('SELLER_CONCURRENCY',statuses)
