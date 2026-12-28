import argparse
from collections.abc import Callable

from app.core.actor import Actor
from app.features.users import service
from app.features.users.schema import CreateUserIn
from app.infra.database.uow import UnitOfWork
from app.ports import PasswordHasher


def add_parsers(commands: argparse._SubParsersAction) -> None:
    create = commands.add_parser("create-user", help="kullanıcı açar; ilk yönetici böyle oluşur")
    create.add_argument("--email", required=True)
    create.add_argument("--name", required=True)
    create.add_argument("--role", required=True, help="sales, manager veya admin")
    create.set_defaults(handler=create_user)


async def create_user(
    args: argparse.Namespace, uow: UnitOfWork, hasher: PasswordHasher, read_password: Callable[[], str]
) -> None:
    data = CreateUserIn.model_validate(
        {"email": args.email, "name": args.name, "role": args.role, "password": read_password()}
    )
    user = await service.create(data, Actor.system(), uow, hasher)
    print(f"kullanıcı açıldı: {user.email} ({user.role})")
