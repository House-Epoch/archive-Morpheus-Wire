"""Build ephemeral reference authority from the saved run and durable board.

No model output can populate this view. Every restoration repeats the cloud
checks; the view itself is never serialized as a replacement for authority.
"""
from __future__ import annotations

import json
from uuid import UUID

from pipeline.directing.prompts import DirectorInputError
from pipeline.directing.reference_inputs import CATALOG_REFERENCE_POLICY, CatalogReferenceInputs


async def prepare_catalog_inputs(*, cloud, project_id: str, user_id: str,
                                 task: dict, attachments, maximum_bytes: int, restoring: bool = False):
    if task['CALL'].get('reference_policy') != CATALOG_REFERENCE_POLICY:
        return None
    from pipeline.directing.contract_version import DIRECTOR_V2
    if task['CALL'].get('director_contract_version') != DIRECTOR_V2:
        raise DirectorInputError('Catalog reference policy requires the v2 Director contract')
    try:
        run_id = str(UUID(task['PROJECT']['production_run_id']))
    except (KeyError, ValueError, TypeError, AttributeError) as exc:
        raise DirectorInputError('Catalog references require an exact saved production run') from exc
    await cloud.authorize(project_id, user_id)
    runs = await cloud.client.select_rows('morpheuswire_production_runs', filters={
        'run_id': 'eq.' + run_id, 'project_id': 'eq.' + project_id,
        'owner_user_id': 'eq.' + str(UUID(user_id)), 'limit': '1'})
    reference = task.get('CATALOG', {}).get('reference')
    revision = task['CALL']['context_manifest']['revision']
    from pipeline.production.board_history import stable_revision
    if (len(runs) != 1 or runs[0]['context'].get('refs', {}).get('catalog') != reference
            or stable_revision(runs[0]['context'].get('revision_stamp', {})) != stable_revision(revision)):
        raise DirectorInputError('Catalog reference does not belong to the saved run revision')
    if not isinstance(reference, dict):
        raise DirectorInputError('Exact frozen catalog reference required')
    artifact, content = await cloud.read(project_id=project_id, user_id=user_id,
        artifact_id=reference.get('artifact_id'), maximum_bytes=maximum_bytes)
    if (artifact.reference() != reference or artifact.role != 'catalog'
            or artifact.media_type != 'application/json'):
        raise DirectorInputError('Catalog differs from its authorized cloud artifact')
    catalog = json.loads(content)
    if (catalog != task['CATALOG'].get('snapshot')
            or catalog.get('catalog_revision') != revision['catalog_revision']
            or catalog.get('look_revision') != revision['look_revision']):
        raise DirectorInputError('Catalog snapshot differs from the saved cloud revision')
    attached = {image.artifact.artifact_id: image.artifact.reference() for image in attachments}
    # Rejected takes remain useful observation evidence during repair. They
    # carry no selectable reference roles and must never enter frame authority.
    frames = [image for image in attachments if image.artifact.role == 'frame'
              and image.allowed_reference_roles]
    eligible = {}
    if frames:
        board = await cloud.client.rpc('morpheuswire_production_board_snapshot', {
            'p_run_id': run_id, 'p_owner_user_id': str(UUID(user_id))})
        if board.get('run_id') != run_id or board.get('project_id') != project_id:
            raise DirectorInputError('Accepted frame board differs from the saved run revision')
        if restoring:
            from pipeline.production.board_history import restore_boards
            board, _ = await restore_boards(cloud.client, frames=board, revision=revision)
        if (board.get('run_id') != run_id or board.get('project_id') != project_id
                or board.get('revision_stamp') != revision):
            raise DirectorInputError('Accepted frame board differs from the saved run revision')
        slots = board.get('slots', [])
        if task['CALL']['agent_role'] == 'image_director':
            target = task['TARGET_FRAME']['intent']['frame_id']
            positions = [index for index, slot in enumerate(slots) if slot.get('frame_id') == target]
            if len(positions) != 1:
                raise DirectorInputError('Current frame position is absent from the durable board')
            slots = slots[:positions[0]]
        for slot in slots:
            if not slot.get('accepted_take_id'):
                continue
            accepted = (slot.get('acceptance') or {}).get('record', {}).get('artifact')
            if isinstance(accepted, dict) and accepted.get('artifact_id') in attached:
                if attached[accepted['artifact_id']] != accepted:
                    raise DirectorInputError('Attached frame differs from its exact accepted bytes')
                eligible[accepted['artifact_id']] = accepted
        if any(image.artifact.artifact_id not in eligible for image in frames):
            raise DirectorInputError('A frame reference is unaccepted, current, or temporally ineligible')
    return CatalogReferenceInputs(catalog, attached, eligible)
