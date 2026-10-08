"""Shared project-command authorization and strict record-contract boundaries.

Provider/database-free tests. Persistence, SQL roles, transaction rollback and
actual replay are exercised separately by the PostgreSQL harness; these tests
verify the shared service refuses unsafe inputs/results before exposing them.
"""
from __future__ import annotations

import asyncio
from copy import deepcopy
from dataclasses import replace
import time
from uuid import UUID

import pytest

from core.project_commands import (
    MAX_METADATA_REVISION, RECEIPT_FIELDS, ProjectCommandError,
    ProjectCommandService, RenameProject, canonical_command_id, canonical_owner_id,
    normalized_name, project_identifier, request_sha256, validate_command_receipt,
    validate_rename, validate_rename_result,
)
from core.project_recall import RecallPrincipal

OWNER = "c4f6ab08-3252-4d70-aa7e-49d09c2e82cb"
OTHER_OWNER = "12bfb9da-94ca-4a39-824c-875bcb7e2e92"
COMMAND = RenameProject("project_contract_fixture", "424d6c81-5ec2-4fce-a8b7-ce2c3dfd8185", 0, "Café 🌙 e\u0301")
OTHER_COMMAND = "e9ba948a-9887-4f63-ae9c-d0c7e34e9851"
TIMESTAMP = "2026-10-08T22:00:00.123456+00:00"


def principal(*, scopes=frozenset({"morpheus:read", "morpheus:write"}), owner=OWNER, expires=None):
    return RecallPrincipal(owner, scopes, int(time.time()) + 3600 if expires is None else expires)


def receipt(command=COMMAND):
    return {
        "schema_version": 1, "command_id": command.command_id, "project_id": command.project_id,
        "command_type": "project.rename", "request_sha256": request_sha256(OWNER, command),
        "expected_metadata_revision": command.expected_metadata_revision,
        "applied_metadata_revision": command.expected_metadata_revision + 1,
        "name": command.name, "committed_at": TIMESTAMP,
    }


def result(command=COMMAND):
    return {
        "envelope_schema_version": 1, "replayed": False, "receipt": receipt(command),
        "current": {"project_id": command.project_id, "name": command.name,
                    "metadata_revision": command.expected_metadata_revision + 1, "updated_at": TIMESTAMP},
        "current_matches_receipt": True,
    }


def assert_error(code, operation, *, unknown=False, command=None):
    with pytest.raises(ProjectCommandError) as caught:
        operation()
    error = caught.value
    assert error.code == code
    assert error.outcome_unknown is unknown
    assert error.command_id == command
    return error


@pytest.mark.parametrize("value", [None, True, 1, "", UUID(OWNER), OWNER.upper(), OWNER.replace("-", ""), " " + OWNER])
@pytest.mark.parametrize("validator,code", [(canonical_owner_id, "authentication_required"),
                                           (canonical_command_id, "invalid_command_id")])
def test_account_and_command_ids_require_canonical_uuid_strings(value, validator, code):
    assert_error(code, lambda: validator(value))


@pytest.mark.parametrize("value", [None, True, 1, "", "../project", "/project", "a/b", "a\\b", "a%2fb", "雪", "name\n", "x" * 201])
def test_project_identifiers_cannot_be_paths_or_noncanonical_values(value):
    assert_error("invalid_identifier", lambda: project_identifier(value))


@pytest.mark.parametrize("codepoint", [*range(32), 127])
def test_every_ascii_control_is_rejected_in_authored_names(codepoint):
    assert_error("invalid_project_name", lambda: normalized_name("before" + chr(codepoint) + "after"))


@pytest.mark.parametrize("value", [None, True, 3, {}, "", "   ", "x" * 257, "😀" * 257, "\ud800", "\udfff"])
def test_empty_oversized_or_invalid_utf8_names_are_rejected(value):
    assert_error("invalid_project_name", lambda: normalized_name(value))


def test_name_normalization_matches_sql_ascii_space_and_unicode_scalar_contract():
    assert normalized_name("  " + COMMAND.name + "  ") == COMMAND.name
    assert normalized_name("\u00a0title\u00a0") == "\u00a0title\u00a0"
    assert normalized_name("\u2003title\u2003") == "\u2003title\u2003"
    assert normalized_name("😀" * 256) == "😀" * 256
    assert normalized_name("é") != normalized_name("e\u0301")
    assert validate_rename(replace(COMMAND, name="  " + COMMAND.name + " ")) == COMMAND


@pytest.mark.parametrize("revision", [None, True, False, -1, 1.0, "1", [], {}, MAX_METADATA_REVISION, MAX_METADATA_REVISION + 1])
def test_write_revisions_are_observed_safe_integers_with_room_for_one_increment(revision):
    assert_error("invalid_metadata_revision", lambda: validate_rename(replace(COMMAND, expected_metadata_revision=revision)))


def test_write_revision_upper_boundary_remains_exact():
    command = replace(COMMAND, expected_metadata_revision=MAX_METADATA_REVISION - 1)
    assert validate_rename(command) == command
    assert validate_rename_result(result(command), owner_id=OWNER, command=command)["current"]["metadata_revision"] == MAX_METADATA_REVISION


@pytest.mark.parametrize("value", [None, {}, {"project_id": COMMAND.project_id}, "rename", True])
def test_raw_untyped_commands_are_not_treated_as_validated_domain_commands(value):
    assert_error("project_metadata_command_invalid", lambda: validate_rename(value))


def test_request_hash_has_a_pinned_cross_language_utf8_vector_and_binds_every_identity():
    # Independently calculated with Node createHash('sha256') over the specified
    # U+001F field framing. PGlite tests compare the real PostgreSQL SHA256 too.
    expected = "43cbac53d643d4e15cc118dd1930f3971879a3f163e71c578456487e5554ec91"
    assert request_sha256(OWNER, COMMAND) == expected
    assert request_sha256(OWNER, replace(COMMAND, name=" " + COMMAND.name + " ")) == expected
    assert request_sha256(OTHER_OWNER, COMMAND) != expected
    for change in [replace(COMMAND, project_id="project_other"), replace(COMMAND, command_id=OTHER_COMMAND),
                   replace(COMMAND, expected_metadata_revision=1), replace(COMMAND, name="Café 🌙 é")]:
        assert request_sha256(OWNER, change) != expected


BAD_RECEIPT_FIELDS = [
    ("schema_version", value) for value in [None, True, False, "1", 0, 2]
] + [
    ("command_id", OTHER_COMMAND), ("command_id", COMMAND.command_id.upper()),
    ("project_id", "project_other"), ("command_type", "story.write"), ("command_type", None),
    ("expected_metadata_revision", True), ("expected_metadata_revision", "0"), ("expected_metadata_revision", -1),
    ("applied_metadata_revision", True), ("applied_metadata_revision", "1"),
    ("applied_metadata_revision", 0), ("applied_metadata_revision", 2),
    ("request_sha256", "a" * 63), ("request_sha256", "a" * 65), ("request_sha256", "A" * 64),
    ("request_sha256", "g" * 64), ("request_sha256", "a" * 64), ("request_sha256", None),
    ("name", " " + COMMAND.name), ("name", COMMAND.name + " "), ("name", "other"),
    ("name", None), ("name", "x" * 257), ("name", "bad\nname"),
    ("committed_at", None), ("committed_at", 1), ("committed_at", "2026-10-08T22:00:00"),
    ("committed_at", "2026-02-30T22:00:00Z"), ("committed_at", "2026-10-08 22:00:00+00:00"),
    ("committed_at", "2026-10-08T22:00:00.1234567Z"), ("committed_at", "2026-10-08T22:00:00+25:00"),
]


@pytest.mark.parametrize("field,value", BAD_RECEIPT_FIELDS)
def test_mutated_receipts_fail_closed_and_mutation_acknowledgements_retain_uncertainty(field, value):
    malformed = receipt()
    malformed[field] = value
    assert_error("project_record_response_invalid", lambda: validate_command_receipt(malformed,
        owner_id=OWNER, project_id=COMMAND.project_id, command_id=COMMAND.command_id), command=COMMAND.command_id)
    response = result()
    response["receipt"] = malformed
    assert_error("project_record_response_invalid", lambda: validate_rename_result(response,
        owner_id=OWNER, command=COMMAND), unknown=True, command=COMMAND.command_id)


@pytest.mark.parametrize("field", sorted(RECEIPT_FIELDS))
def test_missing_receipt_fields_are_never_inferred(field):
    malformed = receipt()
    del malformed[field]
    assert_error("project_record_response_invalid", lambda: validate_command_receipt(malformed,
        owner_id=OWNER, project_id=COMMAND.project_id, command_id=COMMAND.command_id), command=COMMAND.command_id)


@pytest.mark.parametrize("field", ["previous_name", "owner_user_id", "debug", "private_provider_key"])
def test_unknown_or_private_receipt_fields_are_rejected_instead_of_echoed(field):
    malformed = {**receipt(), field: "private upstream data"}
    error = assert_error("project_record_response_invalid", lambda: validate_command_receipt(malformed,
        owner_id=OWNER, project_id=COMMAND.project_id, command_id=COMMAND.command_id), command=COMMAND.command_id)
    assert "private upstream data" not in str(error.as_dict())


@pytest.mark.parametrize("malformed", [None, [], True, "response", {}])
def test_wrong_envelope_shapes_are_unknown_mutation_outcomes(malformed):
    assert_error("project_record_response_invalid", lambda: validate_rename_result(malformed,
        owner_id=OWNER, command=COMMAND), unknown=True, command=COMMAND.command_id)


@pytest.mark.parametrize("field,value", [
    ("envelope_schema_version", True), ("envelope_schema_version", "1"), ("envelope_schema_version", 2),
    ("replayed", 1), ("replayed", "true"), ("current_matches_receipt", 1),
    ("current_matches_receipt", False), ("current_matches_receipt", None),
])
def test_envelope_versions_and_flags_are_exact_not_truthy(field, value):
    malformed = result()
    malformed[field] = value
    assert_error("project_record_response_invalid", lambda: validate_rename_result(malformed,
        owner_id=OWNER, command=COMMAND), unknown=True, command=COMMAND.command_id)


@pytest.mark.parametrize("field,value", [
    ("project_id", "project_other"), ("metadata_revision", True), ("metadata_revision", "1"),
    ("metadata_revision", 0), ("metadata_revision", MAX_METADATA_REVISION + 1),
    ("metadata_revision", 2), ("name", "Different name at the same revision"),
    ("name", " " + COMMAND.name), ("updated_at", "2026-10-08T22:00:00"),
])
def test_current_head_is_checked_against_the_receipt_and_request(field, value):
    malformed = result()
    malformed["current"][field] = value
    assert_error("project_record_response_invalid", lambda: validate_rename_result(malformed,
        owner_id=OWNER, command=COMMAND), unknown=True, command=COMMAND.command_id)


def test_replay_exposes_frozen_receipt_and_later_head_without_ordering_by_wall_clock():
    response = result()
    response.update(replayed=True, current_matches_receipt=False)
    response["current"].update(metadata_revision=7, name="Later title", updated_at="2020-01-01T00:00:00Z")
    validated = validate_rename_result(response, owner_id=OWNER, command=COMMAND)
    assert validated == response
    assert validated["receipt"] == receipt()
    assert validated["current"]["metadata_revision"] == 7


def test_receipt_digest_is_owner_scoped_even_when_project_and_command_match():
    assert_error("project_record_response_invalid", lambda: validate_command_receipt(receipt(),
        owner_id=OTHER_OWNER, project_id=COMMAND.project_id, command_id=COMMAND.command_id), command=COMMAND.command_id)


class Repository:
    def __init__(self, *, write=None, read=None, error=None):
        self.write = result() if write is None else write
        self.read, self.error, self.calls = read, error, []

    async def rename_owned_project(self, *, owner_id, command):
        self.calls.append(("write", owner_id, command))
        if self.error:
            raise self.error
        return deepcopy(self.write)

    async def get_owned_command(self, *, owner_id, project_id, command_id):
        self.calls.append(("read", owner_id, project_id, command_id))
        if self.error:
            raise self.error
        return deepcopy(self.read)


@pytest.mark.parametrize("subject,code", [
    (None, "authentication_required"),
    (principal(expires=1), "authentication_required"),
    (principal(expires=True), "authentication_required"),
    (principal(owner=OWNER.upper()), "authentication_required"),
    (principal(scopes={"morpheus:read", "morpheus:write"}), "authentication_required"),
    (principal(scopes=frozenset({"morpheus:read", 1})), "authentication_required"),
    (principal(scopes=frozenset()), "insufficient_scope"),
    (principal(scopes=frozenset({"morpheus:read"})), "insufficient_scope"),
    (principal(scopes=frozenset({"morpheus:write"})), "insufficient_scope"),
])
def test_invalid_or_insufficient_principals_never_reach_a_repository_write(subject, code):
    repository = Repository()
    service = ProjectCommandService(repository)
    assert_error(code, lambda: asyncio.run(service.rename_project(subject, COMMAND)))
    assert repository.calls == []


def test_service_passes_verified_owner_and_normalized_command_once():
    repository = Repository()
    service = ProjectCommandService(repository)
    actual = asyncio.run(service.rename_project(principal(), replace(COMMAND, name=" " + COMMAND.name + " ")))
    assert actual == result()
    assert repository.calls == [("write", OWNER, COMMAND)]


@pytest.mark.parametrize("write", [True, False])
def test_unexpected_repository_failure_is_bounded_and_only_a_write_is_uncertain(write):
    repository = Repository(error=RuntimeError("private credential /private/path internal SQL"))
    service = ProjectCommandService(repository)
    operation = (lambda: asyncio.run(service.rename_project(principal(), COMMAND))) if write else (
        lambda: asyncio.run(service.get_command(principal(), project_id=COMMAND.project_id, command_id=COMMAND.command_id)))
    error = assert_error("project_record_service_unavailable", operation, unknown=write, command=COMMAND.command_id)
    assert "private" not in str(error.as_dict())
    assert error.action == "retry_same_command"
    assert len(repository.calls) == 1


def test_verified_conflict_keeps_the_proposal_identity_and_bounded_current_revision():
    repository = Repository(error=ProjectCommandError("project_metadata_conflict", current_revision=8, command_id=OTHER_COMMAND))
    service = ProjectCommandService(repository)
    error = assert_error("project_metadata_conflict", lambda: asyncio.run(service.rename_project(principal(), COMMAND)), command=COMMAND.command_id)
    assert error.current_revision == 8
    assert error.as_dict()["current"] == {"metadata_revision": 8}
    assert error.action == "reconcile"


def test_service_checks_repository_acknowledgement_instead_of_trusting_transport_success():
    malformed = result()
    malformed["receipt"]["name"] = "Unverified changed input"
    repository = Repository(write=malformed)
    service = ProjectCommandService(repository)
    assert_error("project_record_response_invalid", lambda: asyncio.run(service.rename_project(principal(), COMMAND)),
        unknown=True, command=COMMAND.command_id)
    assert len(repository.calls) == 1


def test_read_scope_can_retrieve_a_valid_receipt_or_confirm_absence():
    for stored in [None, receipt()]:
        repository = Repository(read=stored)
        actual = asyncio.run(ProjectCommandService(repository).get_command(
            principal(scopes=frozenset({"morpheus:read"})), project_id=COMMAND.project_id, command_id=COMMAND.command_id))
        assert actual == {"envelope_schema_version": 1, "receipt": stored}
        assert repository.calls == [("read", OWNER, COMMAND.project_id, COMMAND.command_id)]


def test_invalid_receipt_lookup_is_not_reported_as_confirmed_absence():
    repository = Repository(read={})
    assert_error("project_record_response_invalid", lambda: asyncio.run(ProjectCommandService(repository).get_command(
        principal(), project_id=COMMAND.project_id, command_id=COMMAND.command_id)), command=COMMAND.command_id)


@pytest.mark.parametrize("revision", [True, "8", -1, MAX_METADATA_REVISION + 1, {}, None])
def test_error_details_do_not_promote_unverified_revisions(revision):
    error = ProjectCommandError("project_metadata_conflict", current_revision=revision)
    assert "current" not in error.as_dict()


def test_unknown_error_codes_and_noncanonical_recovery_ids_never_escape():
    error = ProjectCommandError("secret upstream SQL text", command_id="private path", current_revision=8)
    assert error.code == "project_record_response_invalid"
    assert "secret" not in str(error.as_dict())
    assert "command_id" not in error.as_dict()
    assert "current" not in error.as_dict()
