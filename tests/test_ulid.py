from core.ulid import deterministic_ulid, new_ulid


def test_deterministic_ulid_is_stable_valid_shape_and_seed_scoped() -> None:
    first = deterministic_ulid("owner-a:request-a")
    assert first == deterministic_ulid("owner-a:request-a")
    assert first != deterministic_ulid("owner-b:request-a")
    assert len(first) == 26
    assert set(first) <= set("0123456789ABCDEFGHJKMNPQRSTVWXYZ")


def test_new_ulid_keeps_valid_shape() -> None:
    value = new_ulid()
    assert len(value) == 26
    assert set(value) <= set("0123456789ABCDEFGHJKMNPQRSTVWXYZ")
