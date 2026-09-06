"""Reviewed, append-only provider-cost corrections; never wallet settlement.

Preparation only reads. Persisting a proposal writes immutable cloud evidence.
Applying rehydrates that exact evidence and invokes a separate atomic append.
Original attempts, receipts, usage, budget holds and warnings stay untouched.
"""
from __future__ import annotations

import base64
import hashlib
import json
from decimal import ROUND_CEILING, Decimal
from uuid import NAMESPACE_URL, UUID, uuid5

from core.financials import unit_credits_billed
from pipeline.production.artifacts import CloudArtifacts

FORMAT = 'ms.provider_cost_adjustment/v1'
MODEL = 'bytedance/seedance-2.5'
METRIC = 'video_output_duration_seconds'
MAXIMUM_EVIDENCE_BYTES = 4 * 1024 * 1024


def canonical(value: dict) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False,
        allow_nan=False).encode('utf-8')


def _sha(value: dict) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


def _number(value, name: str) -> Decimal:
    if isinstance(value, bool) or value is None:
        raise ValueError(f'{name} must be an explicit nonnegative number')
    number = Decimal(str(value))
    if not number.is_finite() or number < 0:
        raise ValueError(f'{name} must be an explicit nonnegative number')
    return number


def _integer(value, name: str) -> int:
    number = _number(value, name)
    if number != number.to_integral_value() or number > 9_223_372_036_854_775_807:
        raise ValueError(f'{name} must be a supported integer')
    return int(number)


def _input_binding(request: dict, response: dict) -> str:
    if _sha({k: v for k, v in request.items() if k != 'request_digest'}) != request.get('request_digest'):
        raise ValueError('Original compiled request bytes differ from the paid digest')
    sent = (request.get('payload') or {}).get('input') or {}
    echoed = response.get('input')
    if sent == echoed:
        return 'exact_input_echo'
    if not isinstance(echoed, dict) or set(sent) != set(echoed):
        raise ValueError('Provider input identity differs from the original request')
    differences = [key for key in sent if sent[key] != echoed[key]]
    image = sent.get('image')
    refs = request.get('references') or []
    # Replicate's real receipt echoes this exact redaction for a large data
    # URI. It is not proof of its pixels: the original request retains those.
    if (differences != ['image'] or not isinstance(image, str) or not image.startswith('data:image/')
            or ';base64,' not in image or echoed['image'] != image.split(',', 1)[0]+',...'
            or len(refs) != 1 or refs[0].get('uri') != image):
        raise ValueError('Only the exact observed data-image redaction may differ')
    try:
        pixels = base64.b64decode(image.split(',', 1)[1], validate=True)
    except ValueError as exc:
        raise ValueError('Original data image is malformed') from exc
    if not pixels or hashlib.sha256(pixels).hexdigest() != refs[0].get('sha256'):
        raise ValueError('Original image differs from the selected reference hash')
    return 'observed_redacted_data_uri_original_request_bytes_verified'


def derive_correction(*, project_id: str, user_id: str, run_id: str, attempt: dict,
                      wallet: dict, usage: dict, request: dict, response: dict,
                      proof: dict, proof_reference: dict) -> dict:
    """Narrow v1: provider metric at the same authorized fee-inclusive tariff.

    A different invoice, model, fee structure, price or credit rounding needs a
    separately reviewed reconciliation operation; this function cannot apply it.
    """
    original = _integer(attempt.get('actual_micro_usd'), 'Original cost')
    tariff = attempt.get('tariff_snapshot') or {}
    provider_id = attempt.get('provider_request_id')
    input_value = (request.get('payload') or {}).get('input') or {}
    metrics = response.get('metrics') or {}
    input_binding = _input_binding(request, response)
    if (attempt.get('run_id') != run_id or attempt.get('status') != 'complete'
            or attempt.get('category') != 'video' or attempt.get('outcome') != 'delivered'
            or tariff.get('provider') != 'replicate' or tariff.get('model') != MODEL
            or not provider_id or response.get('id') != provider_id
            or response.get('model') != MODEL or response.get('status') != 'succeeded'
            or request.get('request_digest') != attempt.get('request_digest')):
        raise ValueError('Exact completed Seedance request and receipt required')
    if (response.get('usage') or response.get('cost') is not None
            or usage.get('provider_cost_ticks') is not None
            or usage.get('provider_reported_cost_usd') is not None
            or (usage.get('metadata') or {}).get('cost_basis')
                != 'observed_units_at_authorized_fee_inclusive_tariff'):
        raise ValueError('A provider invoice cannot be replaced by a tariff projection')
    if (proof.get('format') != 'ms.seedance_billing_metric_proof/v1'
            or proof.get('http_status') != 200
            or proof.get('primary_url') != 'https://replicate.com/'+MODEL
            or proof.get('provider_response_reference') != attempt.get('response_manifest')):
        raise ValueError('Exact primary billing proof and response identity required')
    if (metrics.get('model_variant') != 'non_video_in' or metrics.get('resolution_target') != '480p'
            or input_value.get('resolution') != '480p' or input_value.get('reference_videos')
            or input_value.get('video') or input_value.get('video_input')):
        raise ValueError('Only the evidenced 480p non-video-input tier is supported')
    config = proof.get('billing_config') or {}
    tiers = [tier for tier in config.get('current_tiers', []) if
        {(row.get('title'), row.get('type'), row.get('value')) for row in tier.get('criteria', [])}
        == {('model variant', 'equals', 'non_video_in'), ('target resolution', 'equals', '480p')}]
    if len(tiers) != 1 or len(tiers[0].get('prices', [])) != 1:
        raise ValueError('One exact billing tier and one price required')
    price = tiers[0]['prices'][0]
    if price.get('type') != 'per-unit' or price.get('metric') != METRIC:
        raise ValueError('Provider price must use the exact reported duration metric')
    raw_price = price.get('price')
    if not isinstance(raw_price, str) or not raw_price.startswith('$'):
        raise ValueError('Explicit USD per-unit price required')
    unit = _integer(_number(raw_price[1:], 'USD price') * 1_000_000, 'Unit micro-USD')
    quantity = _number(metrics.get(METRIC), 'Provider duration metric')
    if not quantity or not unit:
        raise ValueError('Positive provider quantity and price required')
    meters = tariff.get('meters') or []
    duration_meters = [row for row in meters if row.get('name') == 'generated_ms']
    other_meters = [row for row in meters if row.get('name') != 'generated_ms']
    if (len(duration_meters) != 1 or len(other_meters) > 1
            or any(row.get('name') != 'input_images' or row.get('micro_usd_per_unit') != 0
                or row.get('units_per_price') != 1 for row in other_meters)):
        raise ValueError('Only the duration meter and an exact zero-priced image meter are supported')
    duration_meter = duration_meters[0]
    if (tariff.get('fees_and_taxes_included') is not True
            or tariff.get('additional_max_micro_usd') not in (None, 0)
            or tariff.get('fixed_micro_usd') != 0 or tariff.get('surcharge_basis_points') != 0
            or _number(duration_meter.get('units_per_price'), 'Authorized meter denominator') <= 0
            or _number(duration_meter.get('micro_usd_per_unit'), 'Authorized meter price') * 1000
                != unit * _number(duration_meter.get('units_per_price'), 'Authorized meter denominator')):
        raise ValueError('Published price must equal the original complete authorized tariff')
    corrected = _integer((quantity * unit).to_integral_value(rounding=ROUND_CEILING), 'Corrected cost')
    if not 0 < corrected < original:
        raise ValueError('Only a proven downward provider-cost correction is supported')
    credits = _integer(wallet.get('settled_credits'), 'Settled credits')
    # This v1 operation never moves credits. Both costs must remain in the
    # original integer credit bucket under the installed conversion policy.
    if unit_credits_billed(original / 1_000_000) != credits or unit_credits_billed(corrected / 1_000_000) != credits:
        raise ValueError('Credit-changing corrections require a separate wallet reconciliation')
    if (wallet.get('id') != (attempt.get('media_wallet') or {}).get('item_charge_id')
            or wallet.get('user_id') != user_id or wallet.get('project_id') != project_id
            or wallet.get('status') != 'settled' or wallet.get('provider_request_id') != provider_id
            or wallet.get('input_hash') != attempt.get('request_digest')
            or wallet.get('item_id') != attempt.get('target_id') or wallet.get('stage') != 'clips'
            or wallet.get('provider') != 'replicate' or wallet.get('model') != MODEL
            or _number(wallet.get('actual_cost_usd'), 'Wallet original cost') * 1_000_000 != original
            or usage.get('id') != attempt.get('id') or usage.get('billing_item_id') != wallet.get('id')
            or usage.get('usage_job_id') != wallet.get('usage_job_id')
            or usage.get('user_id') != user_id or usage.get('project_id') != project_id
            or usage.get('request_id') != provider_id
            or _number(usage.get('estimated_cost_usd'), 'Usage original cost') * 1_000_000 != original):
        raise ValueError('Original settled wallet and usage must bind this exact owned attempt')
    config_sha = _sha(config)
    identity = str(uuid5(NAMESPACE_URL,
        f"ms:provider-cost-correction:{attempt['id']}:{attempt['response_manifest']['sha256']}:{config_sha}"))
    return {'format': FORMAT, 'adjustment_id': identity, 'project_id': project_id,
        'owner_user_id': user_id, 'run_id': run_id, 'attempt_id': attempt['id'],
        'provider_request_id': provider_id, 'response_reference': attempt['response_manifest'],
        'request_reference': attempt['input_manifest'], 'billing_proof_reference': proof_reference,
        'billing_config_sha256': config_sha, 'billing_config': config,
        'billing_metric': METRIC, 'provider_quantity': str(quantity), 'unit_micro_usd': unit,
        'receipt_input_binding': input_binding,
        'original_micro_usd': original, 'corrected_micro_usd': corrected,
        'adjustment_micro_usd': corrected-original, 'settled_credits': credits,
        'wallet_credit_adjustment': 0,
        'basis': 'provider_metric_at_original_authorized_fee_inclusive_tariff',
        'preserve_media_discrepancy': True,
        'original': {'attempt': attempt, 'wallet': wallet, 'usage': usage}}


class ProviderCostAdjustments:
    def __init__(self, persistence):
        self.client = persistence
        self.cloud = CloudArtifacts(persistence, namespace='production')

    async def _read(self, project_id, user_id, reference, role):
        artifact, raw = await self.cloud.read(project_id=project_id, user_id=user_id,
            artifact_id=reference['artifact_id'], maximum_bytes=MAXIMUM_EVIDENCE_BYTES)
        if artifact.reference() != reference or artifact.role != role or artifact.media_type != 'application/json':
            raise ValueError('Correction evidence differs from exact cloud identity')
        return json.loads(raw)

    async def _row(self, table, **values):
        rows = await self.client.select_rows(table, filters={**{k: 'eq.'+v for k, v in values.items()}, 'limit': '2'})
        if len(rows) != 1:
            raise ValueError('One exact original settlement row required')
        return rows[0]

    async def prepare(self, *, project_id: str, user_id: str, run_id: str,
                      attempt_id: str, billing_proof_reference: dict) -> dict:
        user_id, run_id, attempt_id = (str(UUID(value)) for value in (user_id, run_id, attempt_id))
        await self.cloud.authorize(project_id, user_id)
        await self._row('morpheuswire_production_budgets', id=run_id, project_id=project_id, owner_user_id=user_id)
        attempt = await self._row('morpheuswire_production_attempts', id=attempt_id, run_id=run_id)
        wallet = await self._row('morpheuswire_media_item_charges',
            id=(attempt.get('media_wallet') or {}).get('item_charge_id', ''), project_id=project_id, user_id=user_id)
        usage = await self._row('morpheuswire_token_usage', id=attempt_id, project_id=project_id, user_id=user_id)
        request = await self._read(project_id, user_id, attempt['input_manifest'], 'manifest')
        response = await self._read(project_id, user_id, attempt['response_manifest'], 'observation')
        proof = await self._read(project_id, user_id, billing_proof_reference, 'manifest')
        return derive_correction(project_id=project_id, user_id=user_id, run_id=run_id,
            attempt=attempt, wallet=wallet, usage=usage, request=request, response=response,
            proof=proof, proof_reference=billing_proof_reference)

    async def persist_proposal(self, **arguments) -> dict:
        proposal = await self.prepare(**arguments)
        artifact = await self.cloud.put(project_id=arguments['project_id'], user_id=arguments['user_id'],
            content=canonical(proposal), media_type='application/json', role='manifest')
        return {'proposal': proposal, 'proposal_reference': artifact.reference()}

    async def apply(self, *, project_id: str, user_id: str, proposal_reference: dict) -> dict:
        """Explicit operator action after review, never called by generation."""
        proposal = await self._read(project_id, user_id, proposal_reference, 'manifest')
        if proposal.get('format') != FORMAT or proposal.get('project_id') != project_id or proposal.get('owner_user_id') != user_id:
            raise PermissionError('Correction proposal belongs to a different owner or project')
        current = await self.prepare(project_id=project_id, user_id=user_id,
            run_id=proposal['run_id'], attempt_id=proposal['attempt_id'],
            billing_proof_reference=proposal['billing_proof_reference'])
        if canonical(current) != canonical(proposal):
            raise ValueError('Original settlement or correction evidence changed after review')
        return await self.client.rpc('morpheuswire_append_provider_cost_adjustment', {
            'p_owner_user_id': user_id, 'p_proposal_reference': proposal_reference,
            'p_proposal_canonical': canonical(proposal).decode('utf-8')})

    async def effective_costs(self, *, project_id: str, user_id: str, run_id: str) -> dict:
        """Accounting read only; it does not expand any run's spending authority."""
        await self.cloud.authorize(project_id, user_id)
        await self._row('morpheuswire_production_budgets', id=str(UUID(run_id)),
            project_id=project_id, owner_user_id=str(UUID(user_id)))
        return await self.client.rpc('morpheuswire_provider_cost_totals',
            {'p_run_id': str(UUID(run_id)), 'p_owner_user_id': str(UUID(user_id))})
