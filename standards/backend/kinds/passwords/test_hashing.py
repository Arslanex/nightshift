from app.lib.passwords import hash_password, verify_password


def test_hash_and_verify():
    digest = hash_password("secret")
    assert digest != "secret"
    assert verify_password("secret", digest)
    assert not verify_password("other", digest)
