"""Agent D adversarial boundary checks with real PNG bytes and Storage doubles.

This is not proof that production builds CatalogReferenceInputs or submits these
images to a provider. It checks the cloud-artifact and catalog boundaries together
without treating source ancestry or a local file as durable authority.
"""
from copy import deepcopy
import hashlib
from io import BytesIO
from uuid import uuid4

from PIL import Image
import pytest

from pipeline.directing.reference_inputs import (
    CatalogReferenceError, CatalogReferenceInputs, validate_catalog_selection,
)
from pipeline.production.artifacts import ArtifactError, CloudArtifacts
from tests.test_ms_cloud_artifacts import StorageDouble


class TwoProjects(StorageDouble):
    def __init__(self):
        super().__init__()
        self.other_user = str(uuid4())

    async def select_rows(self, table, *, filters, columns=None):
        if table == 'user_projects':
            owners = {'test-project': self.user, 'other-project': self.other_user}
            project = filters['id'].removeprefix('eq.')
            return [{'id': project}] if filters['owner_user_id'] == 'eq.' + owners.get(project, '') else []
        return await super().select_rows(table, filters=filters, columns=columns)


def png(color):
    out = BytesIO()
    Image.new('RGB', (160, 90), color).save(out, format='PNG')
    return out.getvalue()


async def inputs():
    db = TwoProjects()
    cloud = CloudArtifacts(db, namespace='independent-catalog-test')
    catalog = {'look_revision': 7, 'entries': []}
    bindings, attached, originals = [], {}, {}
    for cast, color in [('ren', 'red'), ('ada', 'blue')]:
        raw = png(color)
        artifact = await cloud.put(project_id='test-project', user_id=db.user, content=raw,
                                   media_type='image/png', role='state')
        # Rehydrate through the real CloudArtifacts implementation, checking the
        # complete Storage bytes and the authenticated project before constructing
        # the ephemeral catalog view. Do not copy ancestry into appearance fields.
        hydrated, content = await cloud.read(project_id='test-project', user_id=db.user,
                                             artifact_id=artifact.artifact_id)
        assert content == raw
        attached[artifact.artifact_id] = hydrated.reference()
        originals[cast] = (artifact, raw)
        variant = f'state_{cast}_work'
        catalog['entries'].append({'entity_id': f'cast_{cast}', 'kind': 'cast', 'variants': [{
            'variant_id': variant, 'component_ids': [f'cast_{cast}', f'age_{cast}_adult', variant,
                                                    f'state_{cast}_wet'],
            'availability': 'ready', 'assets': [{'artifact': deepcopy(hydrated.reference()),
                'role': 'state', 'approval': 'approved', 'look_revision': 7}]}]})
        bindings.append({'artifact_id': artifact.artifact_id, 'role': 'state', 'variant_id': variant})
    return db, cloud, CatalogReferenceInputs(catalog, attached), bindings, originals


@pytest.mark.asyncio
async def test_real_composite_plates_need_no_previous_frame_or_new_component_image():
    _, _, context, bindings, originals = await inputs()
    result = validate_catalog_selection(bindings, inputs=context,
        required_state_ids=['state_ren_work', 'state_ren_wet', 'state_ada_work'], required_variant_ids=[])
    assert set(result.values()) == {'cast_plate'}
    assert len(result) == 2
    assert not context.frame_artifacts
    for artifact, raw in originals.values():
        assert context.attached_artifacts[artifact.artifact_id]['sha256'] == hashlib.sha256(raw).hexdigest()


@pytest.mark.asyncio
async def test_real_late_entrant_plate_in_catalog_and_attachments_still_must_be_selected():
    _, _, context, bindings, _ = await inputs()
    with pytest.raises(CatalogReferenceError, match='state_ada_work'):
        validate_catalog_selection(bindings[:1], inputs=context,
            required_state_ids=['state_ren_work', 'state_ada_work'], required_variant_ids=[])


@pytest.mark.asyncio
async def test_optional_frame_cannot_cover_required_cast_through_ancestry():
    db, cloud, context, bindings, _ = await inputs()
    prior = await cloud.put(project_id='test-project', user_id=db.user, content=png('green'),
                            media_type='image/png', role='frame')
    attached = {**context.attached_artifacts, prior.artifact_id: prior.reference()}
    context = CatalogReferenceInputs(context.catalog, attached, {prior.artifact_id: prior.reference()})
    frame = {'artifact_id': prior.artifact_id, 'role': 'previous_frame', 'variant_id': None,
             'source_ids': ['state_ada_work']}
    with pytest.raises(CatalogReferenceError, match='state_ada_work'):
        validate_catalog_selection([bindings[0], frame], inputs=context,
            required_state_ids=['state_ada_work'], required_variant_ids=[])


@pytest.mark.asyncio
async def test_catalog_hash_mutation_cannot_rebind_verified_image():
    _, _, context, bindings, _ = await inputs()
    context.catalog['entries'][0]['variants'][0]['assets'][0]['artifact']['sha256'] = '0' * 64
    with pytest.raises(CatalogReferenceError, match='Plate bytes'):
        validate_catalog_selection(bindings, inputs=context, required_state_ids=[], required_variant_ids=[])


@pytest.mark.asyncio
async def test_storage_corruption_fails_before_catalog_context_can_be_hydrated():
    db, cloud, _, _, originals = await inputs()
    artifact, _ = originals['ren']
    db.corrupt = True
    with pytest.raises(ArtifactError, match='checksum/size'):
        await cloud.read(project_id='test-project', user_id=db.user, artifact_id=artifact.artifact_id)


@pytest.mark.asyncio
async def test_other_project_plate_cannot_be_read_as_authorized_project_plate():
    db, cloud, _, _, _ = await inputs()
    foreign = await cloud.put(project_id='other-project', user_id=db.other_user, content=png('purple'),
                              media_type='image/png', role='state')
    with pytest.raises(FileNotFoundError, match='unavailable in this project'):
        await cloud.read(project_id='test-project', user_id=db.user, artifact_id=foreign.artifact_id)


@pytest.mark.asyncio
async def test_other_account_cannot_hydrate_plate_even_with_known_exact_id():
    db, cloud, _, _, originals = await inputs()
    with pytest.raises(PermissionError, match='not available'):
        await cloud.read(project_id='test-project', user_id=db.other_user,
                         artifact_id=originals['ren'][0].artifact_id)


@pytest.mark.asyncio
async def test_replacement_client_rehydrates_after_scratch_is_discarded(tmp_path):
    db, cloud, _, _, originals = await inputs()
    artifact, raw = originals['ren']
    scratch = tmp_path / 'plate.png'
    scratch.write_bytes(raw)
    scratch.unlink()
    del cloud
    replacement = CloudArtifacts(db, namespace='independent-catalog-test')
    restored, content = await replacement.read(project_id='test-project', user_id=db.user,
                                               artifact_id=artifact.artifact_id)
    assert restored == artifact and content == raw
    assert not scratch.exists()
