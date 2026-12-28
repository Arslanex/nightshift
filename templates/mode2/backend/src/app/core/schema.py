from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field, StringConstraints


class InModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)


class OutModel(BaseModel):
    model_config = ConfigDict(frozen=True, from_attributes=True)


class VersionIn(InModel):
    """Başka girdisi olmayan değişiklik: yalnız istemcinin gördüğü sürüm."""

    version: int = Field(ge=1)


class PageIn(InModel):
    """Liste süzgeçlerinin tabanı."""

    limit: int = Field(20, ge=1, le=100)
    offset: int = Field(0, ge=0)


# Parola kırpılmaz (boşluk parolanın parçasıdır) ve nesnenin yazılı halinde görünmez.
Password = Annotated[str, StringConstraints(strip_whitespace=False, min_length=1, max_length=128), Field(repr=False)]
NewPassword = Annotated[str, StringConstraints(strip_whitespace=False, min_length=12, max_length=128), Field(repr=False)]

# Adres küçük harfle saklanır ve aranır.
Email = Annotated[EmailStr, Field(max_length=254), AfterValidator(str.lower)]
