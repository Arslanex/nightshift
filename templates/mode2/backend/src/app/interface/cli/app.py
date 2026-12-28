"""Komut listesi. `python -m app.main <komut>`; komut veritabanına kendisi yazmaz, use case çağırır."""

import argparse
import getpass
import sys

from pydantic import ValidationError

from app.core.errors import AppError
from app.infra.database.uow import UnitOfWork
from app.interface.cli import jobs, users
from app.ports import PasswordHasher


def read_password() -> str:
    """Parola argüman olarak alınmaz; kabuk geçmişinde ve süreç listesinde görünürdü."""
    if sys.stdin.isatty():
        return getpass.getpass("Parola (en az 12 karakter): ")
    return sys.stdin.readline().rstrip("\r\n")


async def run(argv: list[str], uow: UnitOfWork, hasher: PasswordHasher) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.main")
    commands = parser.add_subparsers(dest="command", required=True)
    users.add_parsers(commands)
    jobs.add_parsers(commands)
    args = parser.parse_args(argv)
    try:
        await args.handler(args, uow, hasher, read_password)
    except AppError as exc:
        print(f"HATA: {exc.message}", file=sys.stderr)
        return 1
    except ValidationError as exc:  # hatanın kendisi yazılmaz; içinde girilen parola olabilir
        for error in exc.errors():
            print(f"HATA: {'.'.join(map(str, error['loc']))}: {error['msg']}", file=sys.stderr)
        return 1
    return 0
