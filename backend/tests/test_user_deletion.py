import uuid

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.api.security import (
    SessionContext,
    _sessions,
    create_session,
    revoke_user_sessions,
)
from app.models import Base, Usuario
from app.services.users import UserDeletionError, delete_user, find_by_username


def test_exclusion_preserves_user_record_and_blocks_login() -> None:
    engine = create_engine("sqlite://", execution_options={"schema_translate_map": {"central_av": None}})
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        actor = Usuario(nome="Admin", email="admin@example.test", nome_usuario="admin", tipo_usuario="ADMINISTRADOR", ativo=True)
        target = Usuario(nome="Vendedor", email="vendedor@example.test", nome_usuario="vendedor", tipo_usuario="VENDEDOR", ativo=True)
        session.add_all([actor, target])
        session.commit()
        session.refresh(actor)
        session.refresh(target)
        target_id = target.id
        actor_id = actor.id
        delete_user(session, target_id, actor_id)
        stored = session.get(Usuario, target_id)
        assert stored is not None
        assert stored.ativo is False
        assert stored.excluido_em is not None
        assert stored.excluido_por_id == actor_id
        assert find_by_username(session, "vendedor") is None
        assert list(session.scalars(select(Usuario).where(Usuario.excluido_em.is_(None)))) == [actor]
        with pytest.raises(UserDeletionError, match="usuário não encontrado"):
            delete_user(session, target_id, actor_id)


def test_cannot_delete_self_or_last_active_administrator() -> None:
    engine = create_engine("sqlite://", execution_options={"schema_translate_map": {"central_av": None}})
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        actor = Usuario(nome="Admin", email="admin@example.test", nome_usuario="admin", tipo_usuario="ADMINISTRADOR", ativo=True)
        other = Usuario(nome="Outro", email="outro@example.test", nome_usuario="outro", tipo_usuario="ADMINISTRADOR", ativo=False)
        session.add_all([actor, other])
        session.commit()
        with pytest.raises(UserDeletionError, match="própria conta"):
            delete_user(session, actor.id, actor.id)
        with pytest.raises(UserDeletionError, match="último administrador"):
            delete_user(session, actor.id, other.id)


def test_revokes_open_sessions_for_excluded_user() -> None:
    target_id = str(uuid.uuid4())
    session_id, _ = create_session(SessionContext(user_id=target_id, username="vendedor", name="Vendedor", role="VENDEDOR"))
    assert session_id in _sessions
    revoke_user_sessions(target_id)
    assert session_id not in _sessions
