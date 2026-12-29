"""Yetki tablosu: access.py içindeki her fonksiyon, her rol için bir satır."""

import inspect

import pytest

from app.core.actor import Actor
from app.domain import access
from app.domain.contact import Contact
from app.domain.user import Role

MINE = Contact(id="1", name="a", owner_id="me")
OTHERS = Contact(id="2", name="b", owner_id="other")

# fonksiyon, kayıt (yoksa None), izin verilen roller
TABLE = [
    (access.can_manage_users, None, {"admin", "system"}),
    (access.can_run_system_jobs, None, {"system"}),
    (access.can_create_contact, None, {"sales", "manager", "admin"}),
    (access.can_view_contact, MINE, {"sales", "manager", "admin", "system"}),
    (access.can_view_contact, OTHERS, {"manager", "admin"}),
    (access.can_change_contact, MINE, {"sales", "manager", "admin", "system"}),
    (access.can_change_contact, OTHERS, {"manager", "admin"}),
    (access.can_archive_contact, None, {"manager", "admin"}),
]
ROLES = [*Role, Actor.system().role]


@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize(("rule", "record", "allowed"), TABLE)
def test_yetki_tablosu(rule, record, allowed, role):
    args = (Actor("me", role),) if record is None else (Actor("me", role), record)
    assert rule(*args) is (role in allowed)


@pytest.mark.parametrize(("role", "scope"), [("sales", "me"), ("manager", None), ("admin", None), ("system", "me")])
def test_liste_kapsami(role, scope):
    assert access.contact_scope(Actor("me", role)) == scope


def test_her_yetki_fonksiyonu_tabloda():
    rules = {n for n, f in inspect.getmembers(access, inspect.isfunction) if n.startswith("can_")}
    assert rules == {rule.__name__ for rule, _, _ in TABLE}
