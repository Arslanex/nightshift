from pydantic import Field

from app.core.schema import Email, InModel, NewPassword, OutModel, Password


class LoginIn(InModel):
    email: Email
    password: Password


class ForgotPasswordIn(InModel):
    email: Email


class ResetByLinkIn(InModel):
    token: str = Field(min_length=1, max_length=100, repr=False)
    password: NewPassword


class ChangePasswordIn(InModel):
    current_password: Password
    new_password: NewPassword


class SessionOut(OutModel):
    user_id: str
    name: str
    email: str
    role: str
    can_manage_users: bool  # ön yüz rolü yorumlamaz; neyin gösterileceğini buradan okur
    can_archive_contacts: bool
