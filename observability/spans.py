"""Awaited cloud span writes: execution must never outrun its durable trace."""
from __future__ import annotations

from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from uuid import uuid4

from observability.redaction import redact_observability_payload
from observability.trace import TraceContext, bind_trace, runtime_trace

ACTORS = frozenset({'agent', 'provider', 'worker', 'validator', 'database', 'storage', 'studio', 'system'})
STATUSES = frozenset({'pending', 'running', 'waiting', 'complete', 'failed', 'blocked', 'canceled'})


class TracePersistenceError(RuntimeError):
    code = 'execution_trace_persist_failed'


@dataclass
class ExecutionSpan:
    client: object
    context: TraceContext
    operation: str
    status: str = 'complete'
    reason_code: str = 'operation_complete'
    fields: dict = field(default_factory=dict)

    def annotate(self, **metadata):
        self.fields.setdefault('metadata', {}).update(redact_observability_payload(metadata))

    def finish_as(self, status: str, reason_code: str, **fields):
        if status not in STATUSES or not reason_code:
            raise ValueError('A span outcome requires a known status and reason code')
        allowed = {'output_reference', 'diagnostic_reference', 'provider_request_id', 'attempt_id', 'error_code', 'error_class', 'error_message', 'metadata'}
        if fields.keys() - allowed:
            raise ValueError('Unsupported execution span outcome field')
        self.status, self.reason_code = status, reason_code
        self.fields.update(redact_observability_payload(fields))

    def result(self, result: dict):
        status = result.get('status')
        waiting = {'awaiting_provider', 'awaiting_same_response', 'awaiting_same_artifact', 'awaiting_terminal_status', 'awaiting_wallet_settlement'}
        blocked = {'needs_input', 'operator_reconciliation', 'pending_review', 'replacement_required', 'response_unavailable'}
        outcome = 'waiting' if status in waiting else 'blocked' if status in blocked else 'failed' if status in {'failed', 'error'} else 'complete'
        self.finish_as(outcome, result.get('reason') or result.get('error_code') or status or 'operation_complete',
            **{key: result[key] for key in ('output_reference', 'diagnostic_reference', 'provider_request_id', 'attempt_id') if result.get(key)})

    async def persist(self):
        try:
            return await self.client.rpc('morpheuswire_finish_execution_span', {
                'p_owner_user_id': self.context.owner_user_id,
                'p_span_id': self.context.span_id, 'p_status': self.status,
                'p_reason_code': self.reason_code, 'p_outcome': redact_observability_payload(self.fields)})
        except Exception as exc:
            raise TracePersistenceError('Execution span outcome could not be persisted') from exc


@asynccontextmanager
async def execution_span(runtime, *, operation: str, stage: str | None = None,
                         actor_type: str = 'system', actor_name: str | None = None,
                         span_id: str | None = None, parent: TraceContext | None = None, **fields):
    if actor_type not in ACTORS or not operation or len(operation) > 160:
        raise ValueError('A span requires a bounded operation and known actor type')
    allowed = {'attempt_id', 'provider_request_id', 'provider', 'model', 'input_reference', 'metadata'}
    if fields.keys() - allowed:
        raise ValueError('Unsupported execution span input field')
    context = (parent or runtime_trace(runtime)).child(span_id or str(uuid4()), stage=stage)
    client = runtime.client
    record = {**context.record(), 'operation': operation, 'actor_type': actor_type,
        'actor_name': actor_name, **redact_observability_payload(fields)}
    try:
        await client.rpc('morpheuswire_start_execution_span', {
            'p_owner_user_id': context.owner_user_id, 'p_span': record})
    except Exception as exc:
        raise TracePersistenceError('Execution cannot begin without its durable span') from exc
    handle = ExecutionSpan(client, context, operation)
    with bind_trace(context):
        try:
            yield handle
        except BaseException as exc:
            canceled = not isinstance(exc, Exception)
            handle.finish_as('canceled' if canceled else 'failed',
                'operation_canceled' if canceled else getattr(exc, 'code', 'operation_failed'),
                error_class=type(exc).__name__, error_code=getattr(exc, 'code', 'operation_failed'))
            await handle.persist()
            raise
        else:
            await handle.persist()
