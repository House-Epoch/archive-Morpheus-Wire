"""Pure source-owner look checks, bound to the exact unmodified draft."""
from __future__ import annotations

from pipeline.directing.prompts import DirectorInputError
from pipeline.production.board import digest
from pipeline.storyatom.contracts import contract_call


async def preflight_visual_bible(bible: dict) -> dict:
    checked = (await contract_call({'operation': 'preflight_look', 'context': {'bible': bible}}))['result']
    if (checked.get('format') != 'storyatom.look_preflight/v1'
            or checked.get('bible_id') != bible.get('bible_id')
            or checked.get('look_revision') != bible.get('look_revision')
            or checked.get('bible_sha256') != digest(bible)
            or type(checked.get('valid')) is not bool or not isinstance(checked.get('issues'), list)
            or checked['valid'] != (not checked['issues']) or checked.get('automatic_acceptance') is not False):
        raise DirectorInputError('Visual preflight differs from the exact unmodified draft')
    return checked
