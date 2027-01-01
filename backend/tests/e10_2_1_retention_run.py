"""Retenção específica não pode deixar conversa encerrada sem resolução."""
import json
import os
import uuid
from pathlib import Path

import httpx
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from app.models import (
    ClassificacaoIA,
    Cliente,
    Conversa,
    Mensagem,
    PendenciaPromocional,
)

url = os.environ['CENTRAL_AV_TEST_DATABASE_URL']
assert url == os.environ['CENTRAL_AV_DATABASE_URL'] and '@127.0.0.1:55432/central_comercial_av_teste_e10' in url
engine = create_engine(url)
with engine.connect() as db:
    assert db.execute(text('select current_database()')).scalar() == 'central_comercial_av_teste_e10'
with Session(engine, expire_on_commit=False) as db:
    suffix = uuid.uuid4().hex[:8]
    client = Cliente(nome=f'Retencao E1021 {suffix}', telefone_e164=f'+55119{int(suffix,16)%100000000:08d}', autorizado_mensagens_teste=True)
    db.add(client)
    db.flush()
    conv = Conversa(cliente_id=client.id, estado='FINALIZADO')
    db.add(conv)
    db.flush()
    messages = [Mensagem(conversa_id=conv.id, origem_id=f'e1021-hold-{suffix}-{i}', direcao='ENTRADA', conteudo=f'Mensagem ficticia retida {i}') for i in range(2)]
    db.add_all(messages)
    db.flush()
    classification = ClassificacaoIA(conversa_id=conv.id, mensagem_id=messages[1].id, categoria='INDEFINIDO')
    db.add(classification)
    db.flush()
    client.retencao_promocional = True
    client.retencao_classificacao_id = classification.id
    db.add_all([PendenciaPromocional(cliente_id=client.id, conversa_id=conv.id, mensagem_id=m.id) for m in messages])
    db.commit()
evidence = json.loads(Path('../docs/e10_2_1_evidence.json').read_text(encoding='utf-8'))
c = httpx.Client(base_url='http://127.0.0.1:8013')
assert c.post('/auth/login',json={'username':evidence['users']['adminA'],'password':os.environ['E1021_TEST_PASSWORD']}).status_code == 200
c.headers['X-CSRF-Token'] = c.cookies['ccav_csrf']
rows = [r for r in c.get('/api/conversas/pendencias-promocionais').json() if r['conversa_id'] == str(conv.id)]
for i,m in enumerate(messages):
    r = next(r for r in rows if r['mensagem_id'] == str(m.id))
    response = c.post(f"/api/pendencias-promocionais/{r['id']}/resolver",json={'decisao':'RESOLVER','justificativa':'Retencao ficticia conferida individualmente','versao_base':r['updated_at']})
    assert response.status_code == 200, response.text
    with Session(engine) as db:
        current = db.get(Cliente,client.id)
        assert current.retencao_promocional is (i == 0)
        assert db.get(Conversa,conv.id).estado == 'FINALIZADO'
        assert db.get(ClassificacaoIA,classification.id).categoria == 'INDEFINIDO'
        assert len(db.scalars(select(Mensagem).where(Mensagem.conversa_id == conv.id)).all()) == 2
evidence['retention_postgres'] = {'unrelated_retention_preserved':True,'same_message_retention_resolved':True,'closed_state_and_original_preserved':True,'conversation':str(conv.id)}
active_id = evidence['conversations'][4]
row = next(r for r in c.get('/api/conversas/pendencias-promocionais').json() if r['conversa_id'] == active_id)
with engine.connect() as db:
    before_active = db.execute(text('select estado,vendedor_id from central_av.conversas where id=:id'), {'id':active_id}).one()
assert c.post(f"/api/pendencias-promocionais/{row['id']}/resolver",json={'decisao':'RESOLVER','justificativa':'Pendencia comum independente do atendimento ativo','versao_base':row['updated_at']}).status_code == 200
with engine.connect() as db:
    assert before_active == db.execute(text('select estado,vendedor_id from central_av.conversas where id=:id'), {'id':active_id}).one()
evidence['active_pending_resolution_preserves_attendance'] = True
Path('../docs/e10_2_1_evidence.json').write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding='utf-8')
print(evidence['retention_postgres'])
