import asyncio

import pytest

from app.features.identity import CredentialsIn, IdentityService
from app.features.identity.errors import IdentityError
from app.infra.store import SessionsRepo, StoreClient, UsersRepo


def make() -> IdentityService:
    client = StoreClient()
    return IdentityService(UsersRepo(client), SessionsRepo(client))


def run(coro):
    return asyncio.run(coro)


def test_register_ok():
    svc = make()
    assert run(svc.register(CredentialsIn("a@x.io", "pw"))).email == "a@x.io"  # credentials.algorithm


def test_register_email_taken():
    svc = make()
    run(svc.register(CredentialsIn("a@x.io", "pw")))
    with pytest.raises(IdentityError) as exc:
        run(svc.register(CredentialsIn("a@x.io", "pw")))
    assert exc.value.code == "email_taken"


def test_login_ok():
    svc = make()
    run(svc.register(CredentialsIn("a@x.io", "pw")))
    assert run(svc.login(CredentialsIn("a@x.io", "pw"))).token  # credentials.token_digest


def test_login_bad_password():
    svc = make()
    run(svc.register(CredentialsIn("a@x.io", "pw")))
    with pytest.raises(IdentityError):
        run(svc.login(CredentialsIn("a@x.io", "nope")))


def test_logout_ok():
    svc = make()
    run(svc.register(CredentialsIn("a@x.io", "pw")))
    token = run(svc.login(CredentialsIn("a@x.io", "pw"))).token
    run(svc.logout(token))


def test_logout_unknown_token():
    with pytest.raises(IdentityError):
        run(make().logout("nope"))
