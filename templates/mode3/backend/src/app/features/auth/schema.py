from pydantic import Field

from app.core.schema import Email, InModel, NewPassword, OutModel, Password


class EmailIn(InModel):
    """Hesap açma ve parola yenileme isteği: yalnız adres."""

    email: Email


class LoginIn(InModel):
    email: Email
    password: Password


class CompleteSignupIn(InModel):
    token: str = Field(min_length=1, max_length=100, repr=False)
    name: str = Field(min_length=1, max_length=120)
    password: NewPassword


class ResetByLinkIn(InModel):
    token: str = Field(min_length=1, max_length=100, repr=False)
    password: NewPassword


class ChangePasswordIn(InModel):
    current_password: Password
    new_password: NewPassword


class SwitchTenantIn(InModel):
    """İstemcinin kurum belirttiği tek yer. Üyelik kontrol edilir."""

    tenant_id: str = Field(min_length=1, max_length=32)


class CurrentTenantOut(OutModel):
    id: str
    name: str
    role: str
    can_manage_members: bool  # ön yüz rolü yorumlamaz; neyin gösterileceğini buradan okur
    can_archive_contacts: bool


class SessionOut(OutModel):
    user_id: str
    name: str
    email: str
    tenant: CurrentTenantOut | None  # seçili ve çalışan kurum yoksa boş
