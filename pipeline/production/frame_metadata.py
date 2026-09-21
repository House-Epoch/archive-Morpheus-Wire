"""One provenance mapping for clean accepted frames and their board cells."""
from pipeline.directing.prompts import DirectorInputError
from pipeline.directing.contract_version import require_same_version
from pipeline.production.board import digest


async def accepted_frame_metadata(*, board, project_id: str, user_id: str, slot: dict,
                                  intent: dict, catalog: dict) -> dict:
    acceptance = slot.get('acceptance')
    if not acceptance or slot.get('accepted_take_id') != acceptance['id']:
        raise DirectorInputError('Frame metadata requires a current accepted take')
    record = acceptance.get('record') or {}
    if not isinstance(record.get('input'), dict) or not isinstance(record.get('direction'), dict):
        raise DirectorInputError('Accepted frame is missing its validated direction')
    envelope = await board._json(project_id, user_id, record['direction'], 'observation')
    if envelope.get('status') != 'ready' or envelope.get('agent_role') != 'image_director':
        raise DirectorInputError('Accepted frame is missing its validated direction')
    require_same_version(intent, envelope.get('result') if isinstance(envelope.get('result'), dict) else {})
    # The stored reply stays the delivered model envelope. Assigned fields and
    # locked shot design are composed by the same Story Atom check that accepted
    # the take. Do not write those fields back onto the reply.
    from pipeline.directing.decision import validate_image_direction
    from pipeline.directing.media import restore_image_director
    prepared = await restore_image_director(cloud=board.cloud, project_id=project_id, user_id=user_id,
        input_reference=record['input'], limits=board.limits)
    direction = await validate_image_direction(prepared, envelope)
    if direction['frame_id'] != intent['frame_id'] or direction['intent_sha256'] != digest(intent):
        raise DirectorInputError('Accepted frame direction differs from its exact authored intent')
    variants = {variant['variant_id']: (entry, variant) for entry in catalog['entries'] for variant in entry['variants']}
    visible = direction['visible_variant_ids']
    if not set(visible).issubset(variants):
        raise DirectorInputError('Accepted visible variant is missing from the canonical catalog')
    components = list(dict.fromkeys(component for identity in visible for component in variants[identity][1]['component_ids']))
    return {'chr_ids': intent['chr_ids'], 'variant_ids': visible, 'component_ids': components,
        'entity_ids': list(dict.fromkeys(variants[identity][0]['entity_id'] for identity in visible)),
        'state_ids': [component for component in components if component.startswith('state_')]}
