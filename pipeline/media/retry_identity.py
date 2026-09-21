"""Workflow diagnostic markers never identify executable media."""
NON_MEDIA_RETRY_IDENTITIES = frozenset({
    'packages', 'package', 'handoff', 'stage', 'gate', 'authoring', 'spend', 'pipeline', 'manifest',
})


def is_media_retry_identity(value: str) -> bool:
    return bool(value.strip()) and value.strip().lower() not in NON_MEDIA_RETRY_IDENTITIES
