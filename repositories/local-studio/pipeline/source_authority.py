"""Canonical source selection; project material does not acquire authority by copying text."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from pipeline.source_normalization import NON_TEXT_SOURCE_SUFFIXES, normalize_source_text, read_source_document_text


class SourceAuthorityError(ValueError):
    """Source identity must be repaired before any authoring purchase."""


def source_authority_report(root: Path, candidates: list[Path]) -> dict:
    root = root.resolve()
    index_path = root / 'source_files/source_index.json'
    try:
        index = json.loads(index_path.read_text(encoding='utf-8')) if index_path.is_file() else {}
    except (OSError, ValueError) as exc:
        raise SourceAuthorityError('Source index cannot establish document authority') from exc
    documents = index.get('documents', {}) if isinstance(index, dict) else None
    if not isinstance(documents, dict) or any(not isinstance(item, dict) for item in documents.values()):
        raise SourceAuthorityError('Source index has malformed document authority')
    records = {}
    for item in documents.values():
        path = item.get('sourcePath')
        if path in records:
            raise SourceAuthorityError('Source path has multiple document identities')
        records[path] = item
    uploaded_text = any(path.name != 'pitch.md' and path.suffix.lower() not in NON_TEXT_SOURCE_SUFFIXES
                        and records.get(path.relative_to(root).as_posix(), {}).get('authority', 'canonical') == 'canonical'
                        for path in candidates)
    result = []
    texts = {}
    for path in candidates:
        relative = path.relative_to(root).as_posix()
        record = records.get(relative, {})
        # Legacy pitch was a generated composite whenever manuscript uploads existed.
        # This is a provenance rule, independent of whether its text happens to match.
        authority = record.get('authority')
        if authority is None:
            authority = 'derived' if path.name == 'pitch.md' and uploaded_text else 'canonical'
        if authority not in {'canonical', 'derived'}:
            raise SourceAuthorityError(f'Unknown source authority for {relative}')
        raw = path.read_bytes()
        text = '' if path.suffix.lower() in NON_TEXT_SOURCE_SUFFIXES else read_source_document_text(path)
        texts[relative] = normalize_source_text(text).strip()
        result.append({'path': relative, 'authority': authority,
                       'sha256': hashlib.sha256(raw).hexdigest(),
                       'document_id': record.get('document_id'),
                       'normalized_sha256': record.get('normalized_sha256')})
    duplicates = []
    for i, left in enumerate(result):
        for right in result[i + 1:]:
            a, b = texts[left['path']], texts[right['path']]
            if not a or not b:
                continue
            if a in b or b in a:
                duplicates.append({'documents': [left['path'], right['path']],
                                   'relationship': 'equal' if a == b else 'complete_body_containment',
                                   'both_authoritative': left['authority'] == right['authority'] == 'canonical'})
    return {'format': 'morpheus.source_authority/v1', 'documents': result,
            'duplicate_content': duplicates,
            'canonical_documents': [r['path'] for r in result if r['authority'] == 'canonical'],
            'derived_documents': [r['path'] for r in result if r['authority'] == 'derived']}


def require_unique_source_authority(report: dict) -> None:
    if any(item['both_authoritative'] for item in report['duplicate_content']):
        raise SourceAuthorityError('Duplicate complete source body has multiple authoritative documents; repair source authority before authoring')


def require_checkpoint_source_authority(root: Path, sandbox: Path, candidates: list[Path]) -> dict:
    report = source_authority_report(root, candidates)
    require_unique_source_authority(report)
    grid_path = sandbox / 'source/grid.json'
    if grid_path.is_file():
        grid = json.loads(grid_path.read_text(encoding='utf-8'))
        derived_names = {Path(path).name for path in report['derived_documents']}
        invalid = derived_names.intersection(grid.get('files', []))
        report['authoritative_row_count'] = sum(
            1 for row in grid.get('rows', []) if row.get('file') not in derived_names
        )
        if invalid:
            raise SourceAuthorityError(
                'Preserved checkpoint contains derived project material as source authority: '
                + ', '.join(sorted(invalid)) + '; reconcile the cloud checkpoint before authoring'
            )
    return report
