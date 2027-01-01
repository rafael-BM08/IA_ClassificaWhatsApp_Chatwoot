"""Cria o primeiro administrador, inclusive por senha temporária local."""

import os
from getpass import getpass

from sqlalchemy.exc import IntegrityError

from app.db.session import SessionLocal
from app.models import Usuario
from app.schemas.conversations import UsuarioCreate
from app.services.users import create_user, hash_password


def main() -> None:
    print("Cadastro seguro de administrador da Central Comercial AV")
    username = os.environ.get("CENTRAL_AV_BOOTSTRAP_USERNAME") or input("Nome de usuário: ").strip()
    name = os.environ.get("CENTRAL_AV_BOOTSTRAP_NAME") or input("Nome completo: ").strip()
    email = os.environ.get("CENTRAL_AV_BOOTSTRAP_EMAIL") or input("E-mail: ").strip()
    password = os.environ.get("CENTRAL_AV_BOOTSTRAP_TEMPORARY_PASSWORD") or getpass("Senha (mínimo 12 caracteres): ")
    confirmation = password if os.environ.get("CENTRAL_AV_BOOTSTRAP_TEMPORARY_PASSWORD") else getpass("Confirme a senha: ")
    if password != confirmation:
        raise SystemExit("As senhas não conferem.")
    temporary_password = bool(os.environ.get("CENTRAL_AV_BOOTSTRAP_TEMPORARY_PASSWORD"))
    if temporary_password and len(password) < 5:
        raise SystemExit("A senha temporária deve possuir ao menos 5 caracteres.")
    if not temporary_password:
        payload = UsuarioCreate(nome=name, email=email, nome_usuario=username, password=password, tipo_usuario="ADMINISTRADOR")
    with SessionLocal() as session:
        if session.query(Usuario).filter(Usuario.tipo_usuario == "ADMINISTRADOR", Usuario.ativo.is_(True)).first():
            raise SystemExit("Já existe um administrador ativo; use o gerenciamento autenticado de usuários.")
        try:
            if temporary_password:
                user = Usuario(nome=name, email=email, nome_usuario=username, senha_hash=hash_password(password), tipo_usuario="ADMINISTRADOR", ativo=True, troca_senha_obrigatoria=True)
                session.add(user)
                session.commit()
                session.refresh(user)
            else:
                user = create_user(session, payload)
        except IntegrityError as exc:
            raise SystemExit("Nome de usuário ou e-mail já cadastrado.") from exc
    print(f"Administrador criado: {user.nome_usuario}")


if __name__ == "__main__":
    main()
