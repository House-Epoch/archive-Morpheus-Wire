"""Real HTTPX streaming contract checks; every response uses MockTransport.

No provider, database, OAuth server, or network request is made. AsyncByteStream
keeps responses unconsumed until send(stream=True), unlike content=/json= mocks.
"""
from __future__ import annotations

import json
import unittest
from types import SimpleNamespace

import httpx

from core.project_commands import ProjectCommandError, RenameProject, request_sha256
from persistence.project_commands import MAX_RESPONSE_BYTES, SupabaseProjectCommandRepository

OWNER = "c4f6ab08-3252-4d70-aa7e-49d09c2e82cb"
COMMAND = RenameProject("project_http_fixture", "424d6c81-5ec2-4fce-a8b7-ce2c3dfd8185", 0, "A title 🌙")


class RecordedStream(httpx.AsyncByteStream):
    def __init__(self, body: bytes, *, forbidden: bool = False):
        self.body, self.forbidden = body, forbidden
        self.entered = 0
        self.closed = False

    async def __aiter__(self):
        self.entered += 1
        if self.forbidden:
            raise AssertionError("Rejected response body must never be consumed")
        for start in range(0, len(self.body), 1024):
            yield self.body[start:start + 1024]

    async def aclose(self):
        self.closed = True


class FakePersistence:
    """Only the existing client's configured pool/key-header interface is faked."""
    def __init__(self, client: httpx.AsyncClient, key: str):
        self.client = client
        self.settings = SimpleNamespace(url="https://records.example.test", service_role_key=key)

    def _headers(self, extra: dict[str, str]) -> dict[str, str]:
        headers = {"apikey": self.settings.service_role_key, **extra}
        if not self.settings.service_role_key.startswith("sb_secret_"):
            headers["Authorization"] = "Bearer " + self.settings.service_role_key
        return headers


def envelope() -> dict:
    return {
        "envelope_schema_version": 1, "replayed": False,
        "receipt": {
            "schema_version": 1, "command_id": COMMAND.command_id,
            "project_id": COMMAND.project_id, "command_type": "project.rename",
            "request_sha256": request_sha256(OWNER, COMMAND),
            "expected_metadata_revision": 0, "applied_metadata_revision": 1,
            "name": COMMAND.name, "committed_at": "2026-10-08T22:00:00+00:00",
        },
        "current": {"project_id": COMMAND.project_id, "name": COMMAND.name,
                    "metadata_revision": 1, "updated_at": "2026-10-08T22:00:00+00:00"},
        "current_matches_receipt": True,
    }


def json_bytes(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


class ProjectCommandStreamingTests(unittest.IsolatedAsyncioTestCase):
    async def request(self, *, body: bytes | None = None, status: int = 200,
                      headers: list[tuple[str, str]] | None = None, forbidden: bool = False,
                      key: str = "sb_secret_fixture_only", read: bool = False):
        stream = RecordedStream(json_bytes(envelope()) if body is None else body, forbidden=forbidden)
        requests: list[httpx.Request] = []

        async def handler(request: httpx.Request):
            requests.append(request)
            return httpx.Response(status, headers=[("content-type", "application/json"), *(headers or [])], stream=stream)

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler),
                                     auth=("inherited-user", "inherited-password"),
                                     cookies={"inherited_cookie": "private-cookie"},
                                     headers={"Authorization": "Bearer inherited-token"}) as client:
            repository = SupabaseProjectCommandRepository(FakePersistence(client, key))
            try:
                if read:
                    result = await repository.get_owned_command(owner_id=OWNER,
                        project_id=COMMAND.project_id, command_id=COMMAND.command_id)
                else:
                    result = await repository.rename_owned_project(owner_id=OWNER, command=COMMAND)
                return result, None, stream, requests
            except ProjectCommandError as error:
                return None, error, stream, requests

    def assert_unknown(self, error: ProjectCommandError, code: str):
        self.assertIsInstance(error, ProjectCommandError)
        self.assertEqual(error.code, code)
        self.assertTrue(error.outcome_unknown)
        self.assertEqual(error.command_id, COMMAND.command_id)
        self.assertEqual(error.action, "retry_same_command")

    async def test_encoded_responses_are_rejected_before_body_or_decoder_entry(self):
        encodings = [[("content-encoding", value)] for value in
                     ("gzip", "br", "deflate", "identity,gzip", "", " ")]
        encodings += [[("content-encoding", "identity"), ("content-encoding", "gzip")]]
        for headers in encodings:
            with self.subTest(headers=headers):
                result, error, stream, requests = await self.request(headers=headers, forbidden=True)
                self.assertIsNone(result)
                self.assert_unknown(error, "project_record_response_invalid")
                self.assertEqual(stream.entered, 0)
                self.assertTrue(stream.closed)
                self.assertEqual(len(requests), 1)

    async def test_unencoded_or_explicit_identity_streams_are_accepted(self):
        for headers in [[], [("content-encoding", "identity")], [("content-encoding", " IDENTITY ")]]:
            with self.subTest(headers=headers):
                result, error, stream, requests = await self.request(headers=headers)
                self.assertIsNone(error)
                self.assertEqual(result, envelope())
                self.assertEqual(stream.entered, 1)
                self.assertTrue(stream.closed)
                self.assertEqual(len(requests), 1)

    async def test_raw_body_limit_accepts_exactly_64_kib_and_rejects_one_byte_more(self):
        base = json_bytes(envelope())
        for size in [MAX_RESPONSE_BYTES, MAX_RESPONSE_BYTES + 1]:
            with self.subTest(size=size):
                result, error, stream, requests = await self.request(body=base + b" " * (size - len(base)))
                if size == MAX_RESPONSE_BYTES:
                    self.assertEqual(result, envelope())
                    self.assertIsNone(error)
                else:
                    self.assert_unknown(error, "project_record_response_invalid")
                self.assertTrue(stream.closed)
                self.assertEqual(len(requests), 1)

    async def test_inherited_cookie_auth_and_client_auth_are_removed_for_both_server_key_types(self):
        for key in ["sb_secret_fixture_only", "legacy-fixture-key-only"]:
            with self.subTest(key=key):
                result, error, _, requests = await self.request(key=key)
                self.assertIsNone(error)
                self.assertEqual(result, envelope())
                request = requests[0]
                self.assertNotIn("cookie", request.headers)
                self.assertEqual(request.headers["apikey"], key)
                self.assertEqual(request.headers.get("authorization"), None if key.startswith("sb_secret_") else "Bearer " + key)
                self.assertEqual(request.headers["accept-encoding"], "identity")
                self.assertEqual(str(request.url), "https://records.example.test/rest/v1/rpc/morpheuswire_rename_project")
                self.assertEqual(json.loads(request.content)["p_command_id"], COMMAND.command_id)

    async def test_pre_activation_pt503_is_a_bounded_confirmed_refusal(self):
        body = json_bytes({"code": "PT503", "message": "project_metadata_contract_unavailable", "details": None, "hint": None})
        result, error, stream, requests = await self.request(status=503, body=body)
        self.assertIsNone(result)
        self.assertEqual(error.code, "project_metadata_contract_unavailable")
        self.assertFalse(error.outcome_unknown)
        self.assertEqual(error.command_id, COMMAND.command_id)
        self.assertTrue(stream.closed)
        self.assertEqual(len(requests), 1)

    async def test_unknown_upstream_error_is_bounded_without_response_text_or_retries(self):
        _, error, stream, requests = await self.request(status=503, body=json_bytes({"message": "private-token secret SQL"}))
        self.assert_unknown(error, "project_record_service_unavailable")
        self.assertNotIn("private-token", json.dumps(error.as_dict()))
        self.assertNotIn("secret SQL", str(error))
        self.assertTrue(stream.closed)
        self.assertEqual(len(requests), 1)

    async def test_redirects_are_not_followed_and_the_body_is_not_consumed(self):
        _, error, stream, requests = await self.request(status=307,
            headers=[("location", "https://foreign.example.test/steal")], forbidden=True)
        self.assertEqual(error.code, "project_metadata_contract_unavailable")
        self.assertTrue(error.outcome_unknown)
        self.assertEqual(error.command_id, COMMAND.command_id)
        self.assertEqual(stream.entered, 0)
        self.assertTrue(stream.closed)
        self.assertEqual(len(requests), 1)

    async def test_invalid_json_never_returns_success_or_discards_mutation_uncertainty(self):
        for body in [b'{"x":1,"x":2}', b'{"x":NaN}', b'{"x":1e999}', b'{"x":1.0}', b'[]', b'\xff']:
            with self.subTest(body=body):
                _, error, stream, requests = await self.request(body=body)
                self.assert_unknown(error, "project_record_response_invalid")
                self.assertTrue(stream.closed)
                self.assertEqual(len(requests), 1)

    async def test_rejected_encoded_read_has_no_mutation_uncertainty(self):
        _, error, stream, requests = await self.request(read=True,
            headers=[("content-encoding", "gzip")], forbidden=True)
        self.assertEqual(error.code, "project_record_response_invalid")
        self.assertFalse(error.outcome_unknown)
        self.assertEqual(stream.entered, 0)
        self.assertTrue(stream.closed)
        self.assertEqual(len(requests), 1)


if __name__ == "__main__":
    unittest.main()
