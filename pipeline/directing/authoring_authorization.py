"""Explicit owner policy for typed authoring; never renderer spend authority."""
from __future__ import annotations

import json

from jsonschema import Draft202012Validator

from pipeline.directing.prompts import ROOT, DirectorInputError
from pipeline.storyatom.contracts import contract_call


async def validate_authoring_authorization(value: dict, *, project_id: str, user_id: str, revision_stamp: dict) -> dict:
    keys = {'format', 'project_id', 'owner_user_id', 'revision_stamp', 'approval', 'scope', 'frame_policy', 'clip_policy',
            'approved_omission_chr_ids', 'permitted_treatments_by_chr', 'reason'}
    if (set(value) != keys or value['format'] != 'ms.authoring_authorization/v1'
            or value['project_id'] != project_id or value['owner_user_id'] != user_id
            or value['revision_stamp'] != revision_stamp or value['approval'] != 'approved'):
        raise DirectorInputError('Authoring policy requires this exact owner, project and authorized revision')
    if any(not isinstance(value[key], str) or not value[key].strip() for key in ('scope', 'reason')):
        raise DirectorInputError('Authoring policy requires an explicit scope and owner reason')
    await contract_call({'operation': 'validate', 'type': 'RevisionStamp', 'value': revision_stamp})
    contract = json.loads((ROOT / 'vendors/story_atom/storyatom/contracts/handoff-v1.schema.json').read_text(encoding='utf-8'))
    for key, kind in (('frame_policy', 'FrameIntent'), ('clip_policy', 'ClipIntent')):
        fields = contract['$defs'][kind]['properties']
        validator = Draft202012Validator({'type': 'object', 'additionalProperties': False,
            'required': ['allowed_changes', 'locks'], '$defs': contract['$defs'],
            'properties': {name: fields[name] for name in ('allowed_changes', 'locks')}})
        if list(validator.iter_errors(value[key])):
            raise DirectorInputError('Authoring policy contains unsupported permissions or locks: ' + key)
    omissions, treatments = value['approved_omission_chr_ids'], value['permitted_treatments_by_chr']
    if (not isinstance(omissions, list)
            or any(not isinstance(identity, str) or not identity.startswith('chr_') for identity in omissions)
            or len(set(omissions)) != len(omissions)
            or not isinstance(treatments, dict)):
        raise DirectorInputError('Authoring omission permission requires exact chronology identities')
    for identity, permitted in treatments.items():
        if (not isinstance(identity, str) or not identity.startswith('chr_') or not isinstance(permitted, list)
                or not permitted or any(not isinstance(item, str) for item in permitted)
                or len(set(permitted)) != len(permitted) or set(permitted) - {'audio', 'implied'}):
            raise DirectorInputError('Chronology treatment requires explicit supported owner permission')
    # The shared Story Atom producer checks every identity exists in the exact
    # source scope before any paid owner call. Syntax alone is no story claim.
    return value
