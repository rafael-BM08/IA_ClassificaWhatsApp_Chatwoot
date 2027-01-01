from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Cliente, ConsentimentoContato


def locked_clients(session: Session) -> list[Cliente]:
    return list(session.scalars(select(Cliente).order_by(Cliente.id).with_for_update()))


def record_bulk_consent(session: Session, client: Cliente, origin: str, permitted: bool) -> None:
    session.add(ConsentimentoContato(cliente_id=client.id, permitido=permitted, origem=origin))
