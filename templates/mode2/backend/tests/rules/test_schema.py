import pytest
from pydantic import TypeAdapter, ValidationError

from app.core.schema import InModel, NewPassword, UtcDatetime

moment = TypeAdapter(UtcDatetime)


class Form(InModel):
    password: NewPassword


@pytest.mark.parametrize("weak", ["on-dort-harfli", "passwordpassword", "PasswordPassword", "1q2w3e4r5t6y7u8i", "abababababababab"])
def test_kisa_yaygin_ve_tekrar_eden_parola_reddedilir(weak):
    with pytest.raises(ValidationError):
        Form(password=weak)


@pytest.mark.parametrize("good", ["dogru-at-pil-zimba", "  basta bosluk var", "çğıöşü çğıöşü çay", "x7" * 10 + "abcd" * 11])
def test_uzun_parolada_karakter_turu_kurali_yoktur_ve_metin_degismez(good):
    assert Form(password=good).password == good


def test_zaman_utcye_cevrilir_uctaki_yil_hata_verir():
    assert moment.validate_python("2027-01-01T03:00:00+03:00").isoformat() == "2027-01-01T00:00:00+00:00"
    for wrong in ("9999-12-31T23:59:59-12:00", "0001-01-01T00:00:00+12:00", "2027-01-01T03:00:00"):
        with pytest.raises(ValidationError):
            moment.validate_python(wrong)
