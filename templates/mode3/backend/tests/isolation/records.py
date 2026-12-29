"""İzolasyon testlerinin kayıtları. Yeni kurum tablosu veya kimlik taşıyan yeni uç eklenince burada bir satır açılır.

Testler tabloları veritabanından, uçları uygulamadan okur; burada eksik olan testi kırar.
"""

from app.core.ids import new_id
from app.domain.contact import Contact

# Kurum tablosu → o kurumda bir kayıt. `owner_id` o kurumun yöneticisidir. Sırayla yazılır; `ids` öncekilerin
# kimlikleridir: başka kayda bağlanan kayıt onu ids["contacts"] diye alır.
RECORDS = {
    "contacts": lambda tenant_id, owner_id, ids: Contact(
        id=new_id(), tenant_id=tenant_id, name="Gizli", owner_id=owner_id
    ),
}

# Yoldaki kimlik → hangi tablonun kaydı.
PATH_IDS = {"contact_id": "contacts", "member_id": "memberships", "invitation_id": "invitations"}

# Kimlik taşıyan uçların geçerli gövdesi. Gövde istemeyen uç yazılmaz.
BODIES = {
    ("PUT", "/contacts/{contact_id}"): {"name": "x", "email": None, "version": 1},
    ("POST", "/contacts/{contact_id}/archive"): {"version": 1},
    ("POST", "/members/{member_id}/role"): {"role": "manager", "version": 1},
    ("POST", "/members/{member_id}/remove"): {"version": 1},
}
