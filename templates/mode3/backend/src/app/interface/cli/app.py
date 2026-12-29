"""Platformu işleten kişinin komutları. `python -m app.main <komut>`; komut veritabanına kendisi yazmaz, use case çağırır."""

import argparse
import logging
import sys

from app.core.errors import AppError
from app.infra.database.uow import PlatformUnitOfWork
from app.interface.cli import jobs, tenants

log = logging.getLogger("cli")


async def run(argv: list[str], uow: PlatformUnitOfWork) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.main")
    commands = parser.add_subparsers(dest="command", required=True)
    tenants.add_parsers(commands)
    jobs.add_parsers(commands)
    args = parser.parse_args(argv)
    log.info("komut: %s", " ".join(argv))
    try:
        await args.handler(args, uow)
    except AppError as exc:
        print(f"HATA: {exc.message}", file=sys.stderr)
        return 1
    return 0
