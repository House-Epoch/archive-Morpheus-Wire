"""Regression tests against the actual existing object-key producer."""
from __future__ import annotations

from copy import deepcopy
import pytest
from core.project_recall import ProjectRecallService, RecallError
from persistence.assets.core import _storage_safe_object_path
from test_project_recall import Repository, principal, MEDIA_SHA, OWNER


def cloud_fixture(project="the_brass_key__proof"):
    repo = Repository()
    repo.project["id"] = project
    repo.project["storage_prefix"] = f"{OWNER}/{project}"
    for row in repo.rows.values():
        row["project_id"] = project
    repo.rows["media-one"]["storage_object_path"] = _storage_safe_object_path(
        f"{project}/.objects/frame_image/{MEDIA_SHA}.png")
    return repo, ProjectRecallService(repo, storage_path_encoder=_storage_safe_object_path)


async def test_read_uses_the_publishers_real_normalization_without_moving_media():
    repo, service = cloud_fixture()
    assert repo.rows["media-one"]["storage_object_path"].startswith("the_brass_key_proof/objects/")
    before = deepcopy(repo.rows)
    result = await service.deliver_media(principal(), repo.project["id"], "media-one", MEDIA_SHA)
    assert result["asset"]["sha256"] == MEDIA_SHA
    assert result["url"].endswith(repo.rows["media-one"]["storage_object_path"] + "?token=fixture")
    assert before == repo.rows


@pytest.mark.parametrize("prefix", ["other_project", "the_brass_key_proof_extra", "the_brass_key"])
async def test_similar_or_foreign_normalized_namespaces_are_rejected(prefix):
    repo, service = cloud_fixture()
    repo.rows["media-one"]["storage_object_path"] = f"{prefix}/objects/frame_image/{MEDIA_SHA}.png"
    with pytest.raises(RecallError, match="asset_storage_namespace_mismatch"):
        await service.deliver_media(principal(), repo.project["id"], "media-one", MEDIA_SHA)
    assert not any(isinstance(c, tuple) for c in repo.calls)


async def test_missing_publisher_codec_does_not_guess_a_matching_alias():
    repo, _ = cloud_fixture()
    with pytest.raises(RecallError, match="asset_storage_namespace_mismatch"):
        await ProjectRecallService(repo).deliver_media(principal(), repo.project["id"], "media-one", MEDIA_SHA)


async def test_source_reads_allow_raw_namespace_without_reencoding_stored_reference():
    repo, service = cloud_fixture()
    project = repo.project["id"]
    repo.rows["story-one"]["storage_object_path"] = f"{project}/ms/checkpoint/graph/hash"
    from test_project_recall import STORY_SHA
    result = await service.read_story_snapshot(principal(), project, "story-one", STORY_SHA)
    assert result["authority"] == "projection_not_authoring_source"


async def test_marker_in_unrelated_directory_is_not_an_immutable_receipt():
    repo, service = cloud_fixture()
    project = repo.project["id"]
    repo.rows["media-one"]["storage_object_path"] = _storage_safe_object_path(
        f"{project}/.objects/frame_image/nested/another/{MEDIA_SHA}.png")
    with pytest.raises(RecallError, match="immutable_media_reference_required"):
        await service.deliver_media(principal(), project, "media-one", MEDIA_SHA)
