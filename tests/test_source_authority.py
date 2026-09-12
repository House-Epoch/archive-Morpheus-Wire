from pathlib import Path

import pytest

from pipeline.source_authority import (
    SourceAuthorityError, require_unique_source_authority, source_authority_report,
    require_checkpoint_source_authority,
)
from pipeline.source_normalization import persist_normalized_source


def document(root: Path, name: str, text: str, authority: str | None = None) -> Path:
    path = root / 'source_files' / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')
    if authority:
        persist_normalized_source(root, path, text, authority=authority)
    return path


def test_legacy_composite_is_derived_without_relying_on_text_equality(tmp_path):
    story = document(tmp_path, 'manuscript.md', 'A real manuscript.')
    pitch = document(tmp_path, 'pitch.md', 'Adapt it faithfully.')
    report = source_authority_report(tmp_path, [story, pitch])
    assert report['canonical_documents'] == ['source_files/manuscript.md']
    assert report['derived_documents'] == ['source_files/pitch.md']


def test_prompt_only_project_has_canonical_pitch(tmp_path):
    pitch = document(tmp_path, 'pitch.md', 'A florist meets a stranger.')
    assert source_authority_report(tmp_path, [pitch])['canonical_documents'] == ['source_files/pitch.md']


def test_promoted_material_remains_explicitly_authoritative(tmp_path):
    source = document(tmp_path, 'story.md', 'Original story.', 'canonical')
    pitch = document(tmp_path, 'pitch.md', 'An explicitly approved additional scene.', 'canonical')
    assert len(source_authority_report(tmp_path, [source, pitch])['canonical_documents']) == 2


def test_copied_body_is_reported_but_does_not_promote_derived_material(tmp_path):
    source = document(tmp_path, 'story.md', 'Original complete story.', 'canonical')
    pitch = document(tmp_path, 'pitch.md', 'Brief\n\nOriginal complete story.', 'derived')
    report = source_authority_report(tmp_path, [source, pitch])
    require_unique_source_authority(report)
    assert report['duplicate_content'][0]['relationship'] == 'complete_body_containment'
    assert not report['duplicate_content'][0]['both_authoritative']


@pytest.mark.parametrize('second', ['Original complete story.', 'Brief\n\nOriginal complete story.'])
def test_duplicate_authoritative_body_refuses_before_authoring(tmp_path, second):
    source = document(tmp_path, 'story.md', 'Original complete story.', 'canonical')
    duplicate = document(tmp_path, 'second.md', second, 'canonical')
    with pytest.raises(SourceAuthorityError, match='multiple authoritative'):
        require_unique_source_authority(source_authority_report(tmp_path, [source, duplicate]))


def test_derived_notes_never_become_source_by_filename_or_missing_pitch(tmp_path):
    notes = document(tmp_path, 'notes.md', 'Copied or generated notes.', 'derived')
    assert source_authority_report(tmp_path, [notes])['canonical_documents'] == []


def test_preserved_duplicate_checkpoint_cannot_skip_guard_on_resume(tmp_path):
    import json
    source = document(tmp_path, 'story.md', 'Original complete story.', 'canonical')
    pitch = document(tmp_path, 'pitch.md', 'Brief\nOriginal complete story.', 'derived')
    sandbox = tmp_path / 'sandbox'
    grid = sandbox / 'source/grid.json'
    grid.parent.mkdir(parents=True)
    grid.write_text(json.dumps({'files': ['story.md', 'pitch.md'], 'rows': [
        {'r': 1, 'file': 'story.md', 'text': 'Original complete story.'},
        {'r': 2, 'file': 'pitch.md', 'text': 'Original complete story.'},
    ]}), encoding='utf-8')
    with pytest.raises(SourceAuthorityError, match='reconcile the cloud checkpoint'):
        require_checkpoint_source_authority(tmp_path, sandbox, [source, pitch])
