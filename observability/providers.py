"""Provider spans attach to existing financial attempts; they never authorize spend."""
from contextlib import asynccontextmanager

from observability.spans import execution_span


@asynccontextmanager
async def provider_span(runtime, *, provider: str, operation: str, attempt_id: str,
                        provider_request_id: str | None = None, model: str | None = None, **fields):
    if not attempt_id:
        raise ValueError('Provider execution requires an existing attempt identity')
    async with execution_span(runtime, operation=operation, actor_type='provider', actor_name=provider,
            attempt_id=attempt_id, provider_request_id=provider_request_id, provider=provider, model=model, **fields) as span:
        yield span
