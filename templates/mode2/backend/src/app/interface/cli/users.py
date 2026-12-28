import argparse
from collections.abc import Callable

from app.core.actor import Actor
from app.features.users import service
from app.features.users.schema import CreateUserIn, RecoverPasswordIn
from app.infra.database.uow import UnitOfWork
from app.ports import PasswordHasher


def add_parsers(commands: argparse._SubParsersAction) -> None:
    create = commands.add_parser("create-user", help="kullanıcı açar; ilk yönetici böyle oluşur")
    create.add_argument("--email", required=True)
    create.add_argument("--name", required=True)
    create.add_argument("--role", required=True, help="sales, manager veya admin")
    create.set_defaults(handler=create_user)
    reset = commands.add_parser("reset-password", help="parolasını unutan kullanıcıya yeni parola verir")
    reset.add_argument("--email", required=True)
    reset.set_defaults(handler=reset_password)


async def create_user(
    args: argparse.Namespace, uow: UnitOfWork, hasher: PasswordHasher, read_password: Callable[[], str]
) -> None:
    data = CreateUserIn.model_validate(
        {"email": args.email, "name": args.name, "role": args.role, "password": read_password()}
    )
    user = await service.create(data, Actor.system(), uow, hasher)
    print(f"kullanıcı açıldı: {user.email} ({user.role})")


async def reset_password(
    args: argparse.Namespace, uow: UnitOfWork, hasher: PasswordHasher, read_password: Callable[[], str]
) -> None:
    data = RecoverPasswordIn.model_validate({"email": args.email, "password": read_password()})
    user = await service.recover_password(data, Actor.system(), uow, hasher)
    print(f"parola değişti, açık oturumlar kapandı: {user.email}" + ("" if user.active else " (hesap devre dışı)"))
