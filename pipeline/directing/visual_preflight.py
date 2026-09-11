"""Pure source-owner look checks, bound to the exact unmodified draft."""
from __future__ import annotations

from pipeline.directing.prompts import DirectorInputError
from pipeline.production.board import digest
from pipeline.production.repair_policy import look_append_bible_issues
from pipeline.storyatom.contracts import HandoffContractError, contract_call


async def preflight_visual_bible(bible: dict) -> dict:
    try:
        checked = (await contract_call({'operation': 'preflight_look', 'context': {'bible': bible}}))['result']
    except HandoffContractError:
        extra = look_append_bible_issues(bible)
        if not extra:
            raise
        return {
            'format': 'storyatom.look_preflight/v1',
            'bible_id': bible.get('bible_id'),
            'look_revision': bible.get('look_revision'),
            'bible_sha256': digest(bible),
            'valid': False,
            'issues': extra,
            'automatic_acceptance': False,
        }
    if (checked.get('format') != 'storyatom.look_preflight/v1'
            or checked.get('bible_id') != bible.get('bible_id')
            or checked.get('look_revision') != bible.get('look_revision')
            or checked.get('bible_sha256') != digest(bible)
            or type(checked.get('valid')) is not bool or not isinstance(checked.get('issues'), list)
            or checked['valid'] != (not checked['issues']) or checked.get('automatic_acceptance') is not False):
        raise DirectorInputError('Visual preflight differs from the exact unmodified draft')
    extra = look_append_bible_issues(bible)
    seen = {(item.get('code'), item.get('pointer')) for item in checked['issues'] if isinstance(item, dict)}
    merged = list(checked['issues'])
    for item in extra:
        key = (item.get('code'), item.get('pointer'))
        if key not in seen:
            merged.append(item)
            seen.add(key)
    return {**checked, 'issues': merged, 'valid': not merged}
