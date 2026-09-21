"""One provenance mapping for clean accepted frames and their board cells."""
from pipeline.directing.prompts import DirectorInputError
from pipeline.directing.decision import _story_atom_frame_envelope, _sync_locked_shot_fields
from pipeline.directing.contract_version import type_for, require_same_version
from pipeline.production.board import digest
from pipeline.storyatom.contracts import contract_call


async def accepted_frame_metadata(*, board, project_id: str, user_id: str, slot: dict,
                                  intent: dict, catalog: dict) -> dict:
    acceptance = slot.get('acceptance')
    if not acceptance or slot.get('accepted_take_id') != acceptance['id']:
        raise DirectorInputError('Frame metadata requires a current accepted take')
    envelope = await board._json(project_id, user_id, acceptance['record']['direction'], 'observation')
    direction = envelope.get('result')
    if envelope.get('status') != 'ready' or envelope.get('agent_role') != 'image_director':
        raise DirectorInputError('Accepted frame is missing its validated direction')
    require_same_version(intent, direction)
    # Use the same Morpheus-to-Story-Atom boundary as original acceptance.
    # The stored envelope remains immutable, including its renderer prompt.
    # Assigned replies omit locked shot fields; compose writes those from the
    # authored baseline before FrameDirection accepts the shot. Project that
    # same baseline onto this copy. Do not rewrite the delivered reply.
    projected = _story_atom_frame_envelope(envelope)['result']
    _sync_locked_shot_fields(projected, intent)
    await contract_call({'operation': 'validate', 'type': type_for('FrameDirection', projected), 'value': projected})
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
