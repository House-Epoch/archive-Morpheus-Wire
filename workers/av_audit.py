"""Recognized bounded AV operation on the existing cloud queue and project fence."""
from __future__ import annotations

import logging
import os
from uuid import UUID

from pipeline.directing.av_transport import ReplicateAVTransport
from pipeline.production.av_multivideo_observation import ReplicateMultivideoAVTransport
from pipeline.production.av_multivideo_operator import (
    CAPABILITY as MULTIVIDEO_CAPABILITY,
)
from pipeline.production.av_multivideo_operator import (
    DISPATCH_FORMAT as MULTIVIDEO_DISPATCH,
)
from pipeline.production.av_multivideo_operator import (
    SELECTION_FORMAT as MULTIVIDEO_SELECTION,
)
from pipeline.production.av_multivideo_operator import (
    MultivideoAVOperator,
)
from pipeline.production.av_operator import (
    CAPABILITY,
    JOB_KEY,
    AVOperator,
    OperatorError,
    require,
)

LOGGER = logging.getLogger(__name__)


def av_worker_capabilities(worker_origin: str) -> list[str] | None:
    """Local workers keep the legacy claim API, which excludes AV jobs."""
    return [CAPABILITY, MULTIVIDEO_CAPABILITY] if (worker_origin == 'railway-prod' and os.environ.get('RAILWAY_ENVIRONMENT_ID')
        and os.environ.get('RAILWAY_SERVICE_ID')) else None


async def run_claimed_av_audit(persistence, job: dict, *, worker_name: str, worker_origin: str) -> None:
    # Never add a local CLI execution fallback. The operator CLI only dispatches
    # cloud state; actual decoding/transport runs in this recognized worker.
    require(av_worker_capabilities(worker_origin), 'AV execution requires the real Railway production worker')
    require(job.get('job_key') == JOB_KEY and job.get('status') == 'running'
        and job.get('worker_name') == worker_name, 'Exact recognized AV worker claim required')
    operation = (job.get('payload') or {}).get('operator_av_audit') or {}
    require(operation.get('format') in {'ms.operator_av_dispatch/v1', MULTIVIDEO_DISPATCH}, 'Exact durable AV operation required')
    run_id = str(UUID(operation['run_id']))
    binding = {'job_id': str(UUID(job['id'])), 'fence_token': str(UUID(job['project_fence_token'])),
        'fence_version': job['project_fence_version'], 'worker_name': worker_name}
    require(type(binding['fence_version']) is int and binding['fence_version'] > 0, 'Actual positive fence version required')
    is_multivideo = operation['format'] == MULTIVIDEO_DISPATCH
    operator = MultivideoAVOperator(persistence) if is_multivideo else AVOperator(persistence)
    transport_type = ReplicateMultivideoAVTransport if is_multivideo else ReplicateAVTransport
    rows = await operator.rows('morpheuswire_av_audit_dispatches', {'run_id': 'eq.'+run_id,
        'project_id': 'eq.'+job['project_id'], 'owner_user_id': 'eq.'+job['owner_user_id'], 'job_id': 'eq.'+job['id']})
    require(len(rows) == 1, 'Exact durable operator dispatch required')
    dispatch = {**rows[0], 'user_id': job['owner_user_id'], 'job_key': JOB_KEY}
    require(dispatch['selection']['format'] == (MULTIVIDEO_SELECTION if is_multivideo else 'ms.operator_av_selection/v1'),
        'Queue operation must match the exact immutable dispatch variant')
    transport = None
    async with operator.heartbeat(dispatch, binding) as guard:
        try:
            await guard()
            reference = dispatch.get('control_reference')
            stops = await operator.rows('morpheuswire_av_audit_stops', {'run_id': 'eq.'+run_id})
            if stops:
                await operator.one('morpheuswire_av_audit_stop_reconciliations', {'run_id': 'eq.'+run_id})
                from pipeline.production.av_operator import stable
                minimal = {'run_id': run_id, 'attempts': {p: stable(run_id, p) for p in operator.profile_ids}}
                if await operator.needs_provider_transport(minimal, stopped=True):
                    transport = transport_type(api_key=os.environ.get('REPLICATE_API_TOKEN') or os.environ.get('REPLICATE_API_KEY'))
                operator.transport = transport
                await operator.advance_stopped(dispatch=dispatch, binding=binding, guard=guard)
                return
            if reference is None:
                reference = await operator.prepare(dispatch=dispatch, binding=binding)
            # Known paid recovery goes directly to the copied, immutable audit
            # inputs. It does not reread mutable source-authoring prerequisites.
            control = await operator.load_control(dispatch['project_id'], dispatch['user_id'], reference)
            require(control['selection'] == dispatch['selection']
                and control['selection_reference'] == dispatch['selection_reference']
                and control['run_id'] == run_id and control['job_id'] == job['id'],
                'Prepared AV control differs from this exact operator dispatch')
            await guard()
            if await operator.needs_provider_transport(control):
                transport = transport_type(api_key=os.environ.get('REPLICATE_API_TOKEN') or os.environ.get('REPLICATE_API_KEY'))
            operator.transport = transport
            await operator.advance(project_id=dispatch['project_id'], user_id=dispatch['user_id'],
                control_reference=reference, binding=binding, guard=guard)
        except Exception as exc:  # noqa: BLE001 - bare-except-ok: preserve paid identities, redact diagnostic, fence every transition
            LOGGER.error('AV audit stopped run=%s error_type=%s', run_id, type(exc).__name__)
            # Fail closed, without classifying unknown provider cost as zero or
            # manufacturing a replacement. A lost claim cannot mutate queue state.
            await guard()
            diagnostic = await operator.put(dispatch, {'format': 'ms.operator_av_worker_diagnostic/v1',
                'run_id': run_id, 'error_type': type(exc).__name__,
                'message': str(exc) if isinstance(exc, OperatorError) else
                    'Operator must inspect the retained request and receipt; existing identities and holds remain.',
                'automatic_acceptance': False})
            await guard()
            changed = await persistence.transition_pipeline_job_if_owned(project_id=dispatch['project_id'],
                job_key=JOB_KEY, worker_name=worker_name, project_fence_token=binding['fence_token'],
                project_fence_version=binding['fence_version'], status='error', progress=0,
                message='Advisory audit needs operator review; existing provider identities and holds are retained',
                result={'operator_av_diagnostic': diagnostic})
            require(changed, 'AV claim lost before diagnostic publication')
        finally:
            if transport is not None:
                await transport.aclose()
