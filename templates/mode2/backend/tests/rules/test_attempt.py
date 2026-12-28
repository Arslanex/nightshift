from app.domain import attempt


def test_her_sinir_ayri_sayilir():
    limits = [v for v in vars(attempt).values() if isinstance(v, attempt.Limit)]
    assert len({limit.name for limit in limits}) == len(limits) >= 3
