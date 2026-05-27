from __future__ import annotations

from web import sidecar_identity_context as identity


class _RequestLike:
    def __init__(self, headers: dict[str, str]) -> None:
        self.headers = headers


def test_current_request_user_prefers_forwarded_headers() -> None:
    request = _RequestLike(
        {
            "x-morpheuswire-user-id": " user-1 ",
            "x-morpheuswire-user-email": " person@example.com ",
        }
    )

    assert identity.current_request_user(request)["id"] == "user-1"
    assert identity.current_request_user(request)["email"] == "person@example.com"


def test_current_request_user_falls_back_to_spawn_owner(monkeypatch) -> None:
    monkeypatch.setattr(identity, "_SPAWN_OWNER_USER_ID", "owner-1")

    assert identity.current_request_user(_RequestLike({})) == {"id": "owner-1", "email": ""}


def test_current_request_user_ctx_returns_bound_copy() -> None:
    token = identity._request_user_var.set({"id": "user-2", "email": "u2@example.com"})
    try:
        user = identity.current_request_user_ctx()
        user["id"] = "mutated"
        assert identity.current_request_user_ctx() == {"id": "user-2", "email": "u2@example.com"}
    finally:
        identity._request_user_var.reset(token)
