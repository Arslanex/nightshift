from pydantic import EmailStr, Field, field_validator

from app.core.schema import InModel, NewPassword, OutModel, Password


class LoginIn(InModel):
    email: EmailStr = Field(max_length=254)
    password: Password

    @field_validator("email")
    @classmethod
    def _lower(cls, value: str) -> str:
        return value.lower()


class ForgotPasswordIn(InModel):
    email: EmailStr = Field(max_length=254)

    @field_validator("email")
    @classmethod
    def _lower(cls, value: str) -> str:
        return value.lower()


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
