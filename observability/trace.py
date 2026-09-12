"""One server-owned execution identity, restored from durable run/job identity."""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass, replace
from uuid import UUID, uuid5


class TraceContextError(ValueError):
    code = 'execution_trace_context_invalid'


@dataclass(frozen=True)
class TraceContext:
    trace_id: str
    project_id: str
    owner_user_id: str
    span_id: str
    parent_span_id: str | None = None
    pipeline_job_id: str | None = None
    production_run_id: str | None = None
    stage: str = 'execution'
    correlation_id: str | None = None
    project_revision: str | None = None
    source_revision: str | None = None
    dispatch_revision: str | None = None
    worker_build_revision: str | None = None
    web_build_revision: str | None = None

    def __post_init__(self):
        for name in ('trace_id', 'span_id', 'owner_user_id', 'parent_span_id', 'pipeline_job_id', 'production_run_id'):
            value = getattr(self, name)
            if value is not None and str(UUID(value)) != value:
                raise TraceContextError('Execution identity requires canonical UUIDs')
        if not self.project_id or not self.stage:
            raise TraceContextError('Execution identity requires a project and stage')
        if self.production_run_id and self.trace_id != self.production_run_id:
            raise TraceContextError('A production run cannot change its trace identity')

    def child(self, span_id: str, *, stage: str | None = None) -> TraceContext:
        return replace(self, span_id=str(UUID(span_id)), parent_span_id=self.span_id, stage=stage or self.stage)

    def record(self) -> dict:
        return asdict(self)

    @classmethod
    def for_run(cls, *, project_id: str, owner_user_id: str, run_id: str, **fields):
        trace_id = str(UUID(run_id))
        return cls(trace_id=trace_id, project_id=project_id, owner_user_id=str(UUID(owner_user_id)),
            production_run_id=trace_id, span_id=str(uuid5(UUID(trace_id), 'morpheus.execution.root/v1')), **fields)


_CURRENT: ContextVar[TraceContext | None] = ContextVar('morpheus_execution_trace', default=None)


def current_trace(*, required: bool = False) -> TraceContext | None:
    context = _CURRENT.get()
    if required and context is None:
        raise TraceContextError('A durable execution trace is required before this operation')
    return context


@contextmanager
def bind_trace(context: TraceContext):
    token = _CURRENT.set(context)
    try:
        yield context
    finally:
        _CURRENT.reset(token)


def runtime_trace(runtime) -> TraceContext:
    active = current_trace()
    identity = getattr(runtime, 'identity', {})
    context = getattr(runtime, 'context', {})
    project_id = identity.get('project_id') or context.get('project_id')
    run_id = identity.get('run_id') or context.get('run_id')
    if active:
        if project_id and active.project_id != project_id or run_id and active.production_run_id != run_id:
            raise TraceContextError('Child execution cannot cross project or run identity')
        return active
    return TraceContext.for_run(project_id=project_id,
        owner_user_id=identity.get('user_id') or context.get('user_id'), run_id=run_id,
        pipeline_job_id=context.get('job_id'), stage=context.get('operation') or 'execution',
        source_revision=context.get('authoring_revision'),
        project_revision=context.get('revision_stamp', {}).get('board_revision'),
        dispatch_revision=context.get('dispatch_revision'),
        worker_build_revision=context.get('worker_build_revision'),
        web_build_revision=context.get('web_build_revision'), correlation_id=context.get('correlation_id'))
