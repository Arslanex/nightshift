from datetime import datetime, timedelta, timezone

import pytest

from app.features.identity import CredentialsIn, IdentityService
from app.features.identity.errors import IdentityError
from app.infra.store import SessionsRepo, StoreClient, UsersRepo


class Clock:
    def __init__(self) -> None:
        self.at = datetime(2026, 1, 1, tzinfo=timezone.utc)

    def now(self) -> datetime:
        return self.at


def make():
    client = StoreClient()
    clock = Clock()
    return IdentityService(UsersRepo(client), SessionsRepo(client), clock), clock


def test_register_ok():
    svc, _ = make()
    assert svc.register(CredentialsIn(email="a@x.io", password="pw")).email == "a@x.io"  # credentials.algorithm


def test_register_email_taken():
    svc, _ = make()
    svc.register(CredentialsIn(email="a@x.io", password="pw"))
    with pytest.raises(IdentityError) as exc:
        svc.register(CredentialsIn(email="a@x.io", password="pw"))
    assert exc.value.code == "email_taken"


def test_login_ok():
    svc, _ = make()
    svc.register(CredentialsIn(email="a@x.io", password="pw"))
    assert svc.login(CredentialsIn(email="a@x.io", password="pw")).token  # credentials.token_digest


def test_login_bad_password():
    svc, _ = make()
    svc.register(CredentialsIn(email="a@x.io", password="pw"))
    with pytest.raises(IdentityError):
        svc.login(CredentialsIn(email="a@x.io", password="nope"))


def test_logout_ok():
    svc, _ = make()
    svc.register(CredentialsIn(email="a@x.io", password="pw"))
    token = svc.login(CredentialsIn(email="a@x.io", password="pw")).token
    svc.logout(token)


def test_logout_unknown_token():
    svc, _ = make()
    with pytest.raises(IdentityError):
        svc.logout("nope")


def test_authenticate_ok():
    svc, _ = make()
    svc.register(CredentialsIn(email="a@x.io", password="pw"))
    token = svc.login(CredentialsIn(email="a@x.io", password="pw")).token
    assert svc.authenticate(token).id


def test_authenticate_missing():
    svc, clock = make()
    svc.register(CredentialsIn(email="a@x.io", password="pw"))
    token = svc.login(CredentialsIn(email="a@x.io", password="pw")).token
    clock.at = clock.at + timedelta(days=15)
    with pytest.raises(IdentityError) as exc:
        svc.authenticate(token)
    assert exc.value.code == "unauthenticated"
