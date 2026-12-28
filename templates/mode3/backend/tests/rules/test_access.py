"""Yetki tablosu: access.py içindeki her fonksiyon, her rol için bir satır; kayıt alan her fonksiyon için başka kurum."""

import inspect

import pytest

from app.core.actor import Actor
from app.domain import access
from app.domain.contact import Contact
from app.domain.membership import Role

MINE = Contact(id="1", tenant_id="t", name="a", owner_id="me")
OTHERS = Contact(id="2", tenant_id="t", name="b", owner_id="other")
FOREIGN = Contact(id="3", tenant_id="baska", name="c", owner_id="me")  # aynı kişi, başka kurum

# fonksiyon, kayıt (yoksa None), izin verilen roller
TABLE = [
    (access.can_manage_members, None, {"admin"}),
    (access.can_run_system_jobs, None, {"system"}),
    (access.can_create_contact, None, {"sales", "manager", "admin"}),
    (access.can_view_contact, MINE, {"sales", "manager", "admin", "system"}),
    (access.can_view_contact, OTHERS, {"manager", "admin"}),
    (access.can_view_contact, FOREIGN, set()),
    (access.can_change_contact, MINE, {"sales", "manager", "admin", "system"}),
    (access.can_change_contact, OTHERS, {"manager", "admin"}),
    (access.can_change_contact, FOREIGN, set()),
    (access.can_archive_contact, None, {"manager", "admin"}),
]
ROLES = [*Role, Actor.system("t").role]


@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize(("rule", "record", "allowed"), TABLE)
def test_yetki_tablosu(rule, record, allowed, role):
    args = (Actor("me", "t", role),) if record is None else (Actor("me", "t", role), record)
    assert rule(*args) is (role in allowed)


@pytest.mark.parametrize(("role", "scope"), [("sales", "me"), ("manager", None), ("admin", None), ("system", "me")])
def test_liste_kapsami(role, scope):
    assert access.contact_scope(Actor("me", "t", role)) == scope


def test_her_yetki_fonksiyonu_tabloda_ve_kayit_alan_baska_kurumla_denenmis():
    rules = {f for n, f in inspect.getmembers(access, inspect.isfunction) if n.startswith("can_")}
    assert rules == {rule for rule, _, _ in TABLE}
    foreign = {rule for rule, record, allowed in TABLE if record and record.tenant_id != "t" and not allowed}
    assert foreign == {f for f in rules if len(inspect.signature(f).parameters) > 1}
