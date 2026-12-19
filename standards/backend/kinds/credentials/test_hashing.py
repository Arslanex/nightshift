from app.lib.credentials import digest_api_key, digest_token, hash_password, verify_password


def test_hash_and_verify():
    digest = hash_password("secret")  # credentials.algorithm
    assert digest != "secret"
    assert verify_password("secret", digest)
    assert not verify_password("other", digest)


def test_digest_token_and_api_key():
    token = "session-token"  # credentials.token_digest
    assert digest_token(token) == digest_token(token)
    assert digest_token(token) != token
    assert digest_api_key("api-key") == digest_token("api-key")
    assert digest_token("a") != digest_token("b")
