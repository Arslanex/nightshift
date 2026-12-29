"""Uygulamanın yetki tablosu: kim neyi görebilir, kim neyi yapabilir. Rol yalnız bu dosyada okunur.

Göremediği kayıt için servis "bulunamadı" der (404); görüp yapamadığı iş için Forbidden (403).
"""

from app.core.actor import Actor
from app.domain.contact import Contact
from app.domain.user import Role

_SEES_ALL = {Role.MANAGER, Role.ADMIN}


def can_manage_users(actor: Actor) -> bool:
    return actor.role in {Role.ADMIN, Actor.system().role}  # ilk yöneticiyi komut satırı açar


def can_run_system_jobs(actor: Actor) -> bool:
    return actor.role == Actor.system().role


def can_create_contact(actor: Actor) -> bool:
    return actor.role in set(Role)


def can_view_contact(actor: Actor, contact: Contact) -> bool:
    return actor.role in _SEES_ALL or contact.owner_id == actor.user_id


def can_change_contact(actor: Actor, contact: Contact) -> bool:
    return can_view_contact(actor, contact)


def can_archive_contact(actor: Actor) -> bool:
    return actor.role in _SEES_ALL


def contact_scope(actor: Actor) -> str | None:
    """Liste sorgusunun sahip süzgeci. None: hepsi."""
    return None if actor.role in _SEES_ALL else actor.user_id
