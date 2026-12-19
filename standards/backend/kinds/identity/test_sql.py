from datetime import datetime, timedelta, timezone

import pytest

from app.features.identity import CredentialsIn, IdentityService
from app.features.identity import service as identity_service
from app.features.identity.errors import IdentityError


class Clock:
    def __init__(self) -> None:
        self.at = datetime(2026, 1, 1, tzinfo=timezone.utc)

    def now(self) -> datetime:
        return self.at


class Users:
    def __init__(self) -> None:
        self.rows: dict[str, object] = {}

    def find(self, user_id: str):
        return self.rows.get(user_id)

    def find_by_email(self, email: str):
        return next((r for r in self.rows.values() if r.email == email), None)

    def insert(self, user):
        self.rows[user.id] = user
        return user


class Sessions:
    def __init__(self) -> None:
        self.rows: list = []

    def find_by_hash(self, token_hash: str):
        return next((r for r in self.rows if r.token_hash == token_hash), None)

    def insert(self, session):
        self.rows.append(session)
        return session

    def delete_by_hash(self, token_hash: str) -> bool:
        before = len(self.rows)
        self.rows[:] = [r for r in self.rows if r.token_hash != token_hash]
        return len(self.rows) < before


class MemoryUow:
    users = None
    sessions = None

    def __init__(self, factory, tenant_id=None, *, read_only: bool = False, publisher: bool = False) -> None:
        self.users = MemoryUow.users
        self.sessions = MemoryUow.sessions

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        return None

    def commit(self) -> None:
        return None


def make(monkeypatch):
    MemoryUow.users, MemoryUow.sessions = Users(), Sessions()
    monkeypatch.setattr(identity_service, "UnitOfWork", MemoryUow)
    clock = Clock()
    return IdentityService(object(), clock), clock


def test_register_ok(monkeypatch):
    svc, _ = make(monkeypatch)
    assert svc.register(CredentialsIn(email="a@x.io", password="pw")).email == "a@x.io"  # credentials.algorithm


def test_register_email_taken(monkeypatch):
    svc, _ = make(monkeypatch)
    svc.register(CredentialsIn(email="a@x.io", password="pw"))
    with pytest.raises(IdentityError) as exc:
        svc.register(CredentialsIn(email="a@x.io", password="pw"))
    assert exc.value.code == "email_taken"


def test_login_ok(monkeypatch):
    svc, _ = make(monkeypatch)
    svc.register(CredentialsIn(email="a@x.io", password="pw"))
    assert svc.login(CredentialsIn(email="a@x.io", password="pw")).token  # credentials.token_digest


def test_login_bad_password(monkeypatch):
    svc, _ = make(monkeypatch)
    svc.register(CredentialsIn(email="a@x.io", password="pw"))
    with pytest.raises(IdentityError):
        svc.login(CredentialsIn(email="a@x.io", password="nope"))


def test_logout_ok(monkeypatch):
    svc, _ = make(monkeypatch)
    svc.register(CredentialsIn(email="a@x.io", password="pw"))
    token = svc.login(CredentialsIn(email="a@x.io", password="pw")).token
    svc.logout(token)


def test_logout_unknown_token(monkeypatch):
    svc, _ = make(monkeypatch)
    with pytest.raises(IdentityError):
        svc.logout("nope")


def test_authenticate_ok(monkeypatch):
    svc, _ = make(monkeypatch)
    svc.register(CredentialsIn(email="a@x.io", password="pw"))
    token = svc.login(CredentialsIn(email="a@x.io", password="pw")).token
    assert svc.authenticate(token).id


def test_authenticate_missing(monkeypatch):
    svc, clock = make(monkeypatch)
    svc.register(CredentialsIn(email="a@x.io", password="pw"))
    token = svc.login(CredentialsIn(email="a@x.io", password="pw")).token
    clock.at = clock.at + timedelta(days=15)
    with pytest.raises(IdentityError) as exc:
        svc.authenticate(token)
    assert exc.value.code == "unauthenticated"
