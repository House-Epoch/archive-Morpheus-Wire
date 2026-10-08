"""Durable OAuth records. This security store is never part of project sync."""
from __future__ import annotations

import asyncio
from contextlib import closing
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import time
from typing import Any, Protocol

import httpx

from morpheus_chatgpt.auth import AuthenticationUnavailable

RecordKey = tuple[str, str]
_KINDS = {"client", "request", "grant", "code", "access", "refresh"}


def record_key(kind: str, identity: str) -> RecordKey:
    key = kind, hashlib.sha256(identity.encode("utf-8")).hexdigest()
    _validate_key(key)
    return key


def _validate_key(key: RecordKey) -> None:
    if (not isinstance(key, tuple) or len(key) != 2 or key[0] not in _KINDS
            or not isinstance(key[1], str) or not re.fullmatch("[0-9a-f]{64}", key[1])):
        raise ValueError("Invalid authentication record identity")


def _json(value: Any) -> str:
    # Reject NaN/Infinity, unsupported objects, and lone surrogate code points.
    encoded = json.dumps(value, ensure_ascii=False, allow_nan=False)
    encoded.encode("utf-8")
    return encoded


def _validate_payload(key: RecordKey, payload: dict[str, Any]) -> None:
    if (not isinstance(payload, dict)
            or type(payload.get("schema_version")) is not int
            or payload["schema_version"] != 1
            or len(_json(payload).encode("utf-8")) > 32768):
        raise ValueError("Invalid authentication payload")
    if key[0] == "request":
        client_id = payload.get("client_id")
        if not isinstance(client_id, str) or not 1 <= len(client_id.strip()) <= 512:
            raise ValueError("Invalid request client")


def _transaction(expected, writes, require_unexpired=frozenset()) -> dict[str, list]:
    if (not isinstance(expected, dict) or not isinstance(writes, dict)
            or not 1 <= len(expected) <= 16 or not 1 <= len(writes) <= 16
            or not set(writes).issubset(expected)):
        raise ValueError("Every bounded write requires an observed revision")
    for key, revision in expected.items():
        _validate_key(key)
        if revision is not None and (type(revision) is not int
                                     or not 1 <= revision <= 9223372036854775807):
            raise ValueError("Invalid authentication revision")
    for key, payload in writes.items():
        _validate_payload(key, payload)
    if (not isinstance(require_unexpired, (set, frozenset))
            or not require_unexpired.issubset(expected)
            or any(expected[k] is None for k in require_unexpired)):
        raise ValueError("Expiry predicates require observed existing records")
    body = {
        "p_require_unexpired": [{"kind": k[0], "key": k[1]} for k in sorted(require_unexpired)],
        "p_expected": [{"kind": k[0], "key": k[1], "revision": v}
                       for k, v in sorted(expected.items())],
        "p_writes": [{"kind": k[0], "key": k[1], "payload": v}
                     for k, v in sorted(writes.items())],
    }
    if sum(len(_json(v).encode("utf-8")) for v in body.values()) > 131072:
        raise ValueError("Authentication transaction too large")
    return body


@dataclass(frozen=True, slots=True)
class AuthRecord:
    revision: int
    payload: dict[str, Any]


def _record(key: RecordKey, value: Any) -> AuthRecord | None:
    if value is None:
        return None
    try:
        if (not isinstance(value, dict) or type(value.get("revision")) is not int
                or not 1 <= value["revision"] <= 9223372036854775807):
            raise ValueError("Invalid revision")
        _validate_payload(key, value.get("payload"))
        return AuthRecord(value["revision"], value["payload"])
    except (ValueError, TypeError, KeyError, UnicodeError):
        raise AuthenticationUnavailable("authentication_backend_unavailable") from None


class AuthStore(Protocol):
    async def get(self, key: RecordKey) -> AuthRecord | None: ...
    async def commit(self, expected: dict[RecordKey, int | None],
                     writes: dict[RecordKey, dict[str, Any]], *,
                     require_unexpired: frozenset[RecordKey] = frozenset()) -> bool: ...


class RpcAuthStore:
    """Only service-role RPCs; no browser/table grants and no local fallback."""

    def __init__(self, url: str, service_key: str, http: httpx.AsyncClient):
        self.url = url.rstrip("/")
        self._key = service_key
        self.http = http

    async def _rpc(self, name: str, body: dict) -> Any:
        try:
            async with self.http.stream(
                "POST", f"{self.url}/rest/v1/rpc/{name}", json=body,
                headers=({"apikey": self._key} if self._key.startswith("sb_secret_")
                         else {"apikey": self._key, "Authorization": f"Bearer {self._key}"}),
                timeout=10, follow_redirects=False,
            ) as response:
                if response.status_code != 200:
                    raise AuthenticationUnavailable("authentication_backend_unavailable")
                raw = bytearray()
                async for chunk in response.aiter_bytes():
                    if len(raw) + len(chunk) > 256 * 1024:
                        raise AuthenticationUnavailable("authentication_backend_unavailable")
                    raw.extend(chunk)
            return json.loads(raw)
        except (httpx.HTTPError, ValueError) as exc:
            raise AuthenticationUnavailable("authentication_backend_unavailable") from exc

    async def get(self, key: RecordKey) -> AuthRecord | None:
        _validate_key(key)
        value = await self._rpc("morpheus_oauth_record_read",
                                {"p_kind": key[0], "p_key": key[1]})
        return _record(key, value)

    async def commit(self, expected: dict[RecordKey, int | None],
                     writes: dict[RecordKey, dict[str, Any]], *,
                     require_unexpired: frozenset[RecordKey] = frozenset()) -> bool:
        result = await self._rpc("morpheus_oauth_record_commit", _transaction(expected, writes, require_unexpired))
        if type(result) is not bool:
            raise AuthenticationUnavailable("authentication_backend_unavailable")
        return result


class SQLiteAuthStore:
    """Isolated test adapter for validation, CAS and fresh-process recovery.

    Hosted bootstrap never selects this implementation. Postgres privileges,
    advisory locks and JSONB admission still have their own SQL acceptance tests.
    """

    def __init__(self, path: Path):
        self.path = Path(path)
        with closing(self._connect()) as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute("""CREATE TABLE IF NOT EXISTS oauth_records (
                kind TEXT NOT NULL, key TEXT NOT NULL, revision INTEGER NOT NULL,
                payload TEXT NOT NULL, created_at INTEGER NOT NULL,
                PRIMARY KEY(kind, key))""")

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        connection.execute("PRAGMA synchronous=FULL")
        return connection

    def _get(self, key: RecordKey) -> AuthRecord | None:
        _validate_key(key)
        with closing(self._connect()) as connection:
            row = connection.execute(
                "SELECT revision,payload FROM oauth_records WHERE kind=? AND key=?", key
            ).fetchone()
            if row is None:
                return None
            try:
                value = {"revision": row[0], "payload": json.loads(row[1])}
            except ValueError:
                raise AuthenticationUnavailable("authentication_backend_unavailable") from None
            return _record(key, value)

    async def get(self, key: RecordKey) -> AuthRecord | None:
        return await asyncio.to_thread(self._get, key)

    @staticmethod
    def _capacity(connection, key, payload, now):
        def count(sql, params=()):
            return connection.execute(sql, params).fetchone()[0]

        if key[0] == "client" and (
            count("SELECT count(*) FROM oauth_records WHERE kind='client'") >= 5000
            or count("SELECT count(*) FROM oauth_records WHERE kind='client' AND created_at>?",
                     (now - 3600,)) >= 200
        ):
            raise AuthenticationUnavailable("oauth_registration_capacity")
        if key[0] == "request" and (
            count("SELECT count(*) FROM oauth_records WHERE kind='request'") >= 50000
            or count("""SELECT count(*) FROM oauth_records WHERE kind='request'
                        AND json_extract(payload,'$.client_id')=? AND created_at>?""",
                     (payload["client_id"], now - 600)) >= 40
        ):
            raise AuthenticationUnavailable("oauth_request_capacity")

    def _commit(self, expected, writes, require_unexpired) -> bool:
        _transaction(expected, writes, require_unexpired)
        with closing(self._connect()) as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                for key, revision in expected.items():
                    row = connection.execute(
                        "SELECT revision FROM oauth_records WHERE kind=? AND key=?", key
                    ).fetchone()
                    if (row[0] if row else None) != revision:
                        connection.rollback()
                        return False
                new_count = sum(expected[k] is None for k in writes)
                current_count = connection.execute("SELECT count(*) FROM oauth_records").fetchone()[0]
                if current_count + new_count > 200000:
                    raise AuthenticationUnavailable("oauth_record_capacity")
                now = int(time.time())
                for key in require_unexpired:
                    row = connection.execute(
                        "SELECT json_extract(payload,'$.expires_at') FROM oauth_records WHERE kind=? AND key=?", key
                    ).fetchone()
                    if row is None or type(row[0]) is not int or row[0] <= time.time():
                        connection.rollback()
                        return False
                for key, payload in writes.items():
                    if expected[key] is None:
                        self._capacity(connection, key, payload, now)
                    connection.execute(
                        """INSERT INTO oauth_records VALUES(?,?,1,?,?)
                        ON CONFLICT(kind,key) DO UPDATE SET
                        revision=oauth_records.revision+1,payload=excluded.payload""",
                        (*key, _json(payload), now),
                    )
                connection.commit()
                return True
            except BaseException:
                connection.rollback()
                raise

    async def commit(self, expected, writes, *, require_unexpired=frozenset()) -> bool:
        return await asyncio.to_thread(self._commit, expected, writes, require_unexpired)