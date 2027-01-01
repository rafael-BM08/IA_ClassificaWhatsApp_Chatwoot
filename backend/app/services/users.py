import uuid
from datetime import UTC, datetime

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..models import Usuario
from ..schemas.conversations import UsuarioCreate

password_hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2, hash_len=32, salt_len=16)


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    if not password_hash:
        return False
    try:
        return password_hasher.verify(password_hash, password)
    except (InvalidHashError, VerificationError, VerifyMismatchError):
        return False


def find_by_username(session: Session, username: str) -> Usuario | None:
    return session.scalar(select(Usuario).where(func.lower(Usuario.nome_usuario) == username.casefold(), Usuario.ativo.is_(True)))


def user_deletion_schema_ready(session: Session) -> bool:
    return bool(session.scalar(text("""
        SELECT count(*) = 2 FROM information_schema.columns
        WHERE table_schema = 'central_av' AND table_name = 'usuarios'
          AND column_name IN ('excluido_em', 'excluido_por_id')
    """)))


class UserDeletionError(ValueError):
    pass


def delete_user(session: Session, user_id: uuid.UUID, actor_id: uuid.UUID) -> None:
    if user_id == actor_id:
        raise UserDeletionError("não é possível excluir a própria conta")
    active_admins = list(session.scalars(select(Usuario).where(
        Usuario.tipo_usuario == "ADMINISTRADOR", Usuario.ativo.is_(True), Usuario.excluido_em.is_(None)
    ).order_by(Usuario.id).with_for_update()))
    user = session.scalar(select(Usuario).where(Usuario.id == user_id).with_for_update())
    if user is None or user.excluido_em is not None:
        raise UserDeletionError("usuário não encontrado")
    if user.tipo_usuario == "ADMINISTRADOR" and user.ativo and len(active_admins) <= 1:
        raise UserDeletionError("não é possível excluir o último administrador ativo")
    user.ativo = False
    user.excluido_em = datetime.now(UTC)
    user.excluido_por_id = actor_id
    session.commit()


def create_user(session: Session, payload: UsuarioCreate) -> Usuario:
    user = Usuario(
        nome=payload.nome,
        email=payload.email or None,
        nome_usuario=payload.nome_usuario,
        senha_hash=hash_password(payload.password),
        tipo_usuario=payload.tipo_usuario,
        ativo=True,
    )
    session.add(user)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise
    session.refresh(user)
    return user


def mark_login(user: Usuario, session: Session) -> None:
    user.ultimo_login_em = datetime.now(UTC)
    session.commit()


def change_password(user: Usuario, current_password: str, new_password: str, session: Session) -> None:
    if not verify_password(current_password, user.senha_hash):
        raise ValueError("senha atual inválida")
    user.senha_hash = hash_password(new_password)
    user.troca_senha_obrigatoria = False
    session.commit()


