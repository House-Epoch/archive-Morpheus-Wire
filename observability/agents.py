"""Agent lifecycle linked to the canonical execution span, without stdout parsing."""
from contextlib import asynccontextmanager
from hashlib import sha256

from observability.redaction import redact_observability_payload
from observability.spans import execution_span


@asynccontextmanager
async def agent_span(runtime, *, agent_name: str, agent_role: str, provider: str, model: str,
                     operation: str | None = None, prompt_release: str | None = None,
                     prompt: bytes | None = None, context: bytes | None = None,
                     input_reference: dict | None = None, attempt_id: str | None = None, **fields):
    async with execution_span(runtime, operation=operation or agent_name, actor_type='agent', actor_name=agent_name,
            provider=provider, model=model, input_reference=input_reference, attempt_id=attempt_id, **fields) as span:
        record = {**span.context.record(), 'id': span.context.span_id, 'agent_name': agent_name,
            'agent_role': agent_role, 'operation': operation or agent_name, 'provider': provider,
            'model': model, 'prompt_release': prompt_release, 'input_reference': input_reference,
            'attempt_id': attempt_id, 'status': 'running'}
        for name, content in (('prompt', prompt), ('context', context)):
            if content is not None:
                # Only sanitized telemetry copies; original paid inputs remain immutable.
                import json
                safe = json.dumps(redact_observability_payload({'text': content.decode('utf-8')}, text_limit=None),
                    ensure_ascii=False, sort_keys=True).encode('utf-8')
                artifact = await runtime.cloud.put(project_id=span.context.project_id,
                    user_id=span.context.owner_user_id, role='manifest', media_type='application/json', content=safe)
                record[name + '_reference'] = artifact.reference()
                record[name + '_sha256'] = sha256(content).hexdigest()
        await runtime.client.rpc('morpheuswire_record_traced_agent', {
            'p_owner_user_id': span.context.owner_user_id, 'p_agent': redact_observability_payload(record)})
        # The span transaction determines final agent status. Provider receipts
        # and token counters are attached by the paid adapter.
        yield span
