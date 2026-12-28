from app.domain.user import token_hash


def test_belirtec_ozeti_belirtecin_kendisi_degildir_ve_sabittir():
    assert token_hash("abc") != "abc" and token_hash("abc") == token_hash("abc") and len(token_hash("abc")) == 64
