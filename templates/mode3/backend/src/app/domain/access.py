"""Uygulamanın yetki tablosu: kim neyi görebilir, kim neyi yapabilir. Rol yalnız bu dosyada okunur.

Kayıt alan her fonksiyon önce kurumu karşılaştırır. Veritabanı da ayırır; ikisi birbirinin yerine geçmez.
Göremediği kayıt için servis "bulunamadı" der (404); görüp yapamadığı iş için Forbidden (403).
"""

from app.core.actor import Actor
from app.domain.contact import Contact
from app.domain.membership import Role

_SEES_ALL = {Role.MANAGER, Role.ADMIN}


def can_manage_members(actor: Actor) -> bool:
    return actor.role == Role.ADMIN


def can_run_system_jobs(actor: Actor) -> bool:
    return actor.role == "system"


def can_create_contact(actor: Actor) -> bool:
    return actor.role in set(Role)


def can_view_contact(actor: Actor, contact: Contact) -> bool:
    if contact.tenant_id != actor.tenant_id:
        return False
    return actor.role in _SEES_ALL or contact.owner_id == actor.user_id


def can_change_contact(actor: Actor, contact: Contact) -> bool:
    return can_view_contact(actor, contact)


def can_archive_contact(actor: Actor) -> bool:
    return actor.role in _SEES_ALL


def contact_scope(actor: Actor) -> str | None:
    """Kurum içindeki sahip süzgeci. None: kurumun hepsi."""
    return None if actor.role in _SEES_ALL else actor.user_id
