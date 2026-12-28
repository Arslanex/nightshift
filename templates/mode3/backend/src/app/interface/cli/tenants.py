import argparse

from app.features.tenants import service
from app.infra.database.uow import PlatformUnitOfWork


def add_parsers(commands: argparse._SubParsersAction) -> None:
    commands.add_parser("list-tenants", help="kurumları kimlikleriyle listeler").set_defaults(handler=list_all)
    for name, status, text in (
        ("suspend-tenant", "suspended", "kurumu durdurur: üyeleri giremez, işleri bekler, verisi durur"),
        ("resume-tenant", "active", "durdurulmuş kurumu yeniden açar"),
    ):
        command = commands.add_parser(name, help=text)
        command.add_argument("tenant_id")
        command.set_defaults(handler=set_status, status=status)


async def list_all(args: argparse.Namespace, uow: PlatformUnitOfWork) -> None:
    for tenant in (await service.list_all(uow)).items:
        print(f"{tenant.id}  {tenant.status}  {tenant.name}")


async def set_status(args: argparse.Namespace, uow: PlatformUnitOfWork) -> None:
    tenant = await service.set_status(args.tenant_id, args.status, uow)
    print(f"{tenant.name}: {tenant.status}")
