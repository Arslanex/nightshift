from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, EmailStr, Field, StringConstraints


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


_COMMON = frozenset((Path(__file__).parent / "common_passwords.txt").read_text().splitlines())


def _not_common(password: str) -> str:
    """Sızan parola listelerinde sık geçen veya bir iki karakterin tekrarı olan parola kabul edilmez."""
    if password.lower() in _COMMON or len(set(password)) < 5:
        raise ValueError("Bu parola çok yaygın; başka bir parola seçin.")
    return password


def _to_utc(value: datetime) -> datetime:
    try:
        return value.astimezone(UTC)
    except OverflowError:  # yıl 1 veya 9999'un ucunda saat dilimi çevrilemez
        raise ValueError("Tarih geçerli aralıkta değil.") from None


# Dışarıdan gelen zaman: saat dilimi zorunludur, UTC'ye çevrilir.
UtcDatetime = Annotated[AwareDatetime, AfterValidator(_to_utc)]

# Uzunluk tek başına parola kullanan sistemler için NIST SP 800-63B-4 alt sınırıdır; karakter türü kuralı konmaz.
# Parola kırpılmaz (boşluk parolanın parçasıdır) ve nesnenin yazılı halinde görünmez.
Password = Annotated[str, StringConstraints(strip_whitespace=False, min_length=1, max_length=128), Field(repr=False)]
NewPassword = Annotated[
    str, StringConstraints(strip_whitespace=False, min_length=15, max_length=128),
    AfterValidator(_not_common), Field(repr=False),
]

# Adres küçük harfle saklanır ve aranır.
Email = Annotated[EmailStr, Field(max_length=254), AfterValidator(str.lower)]
