"""Optional text projection. No graph writes, semantic receipts, or retries.

The embedding host supplies durable cache storage and a one-submission text
provider. Hosted deployments must use their cloud artifact/journal interfaces;
there is deliberately no local-file persistence fallback here.
"""
from __future__ import annotations

import asyncio
from contextlib import nullcontext
from copy import deepcopy
from dataclasses import asdict, dataclass
import hashlib
import json
import logging
from pathlib import Path
from typing import Protocol

from storyatom.store.query import registry

FORMAT = 'storyatom.audience_context/v1'
PREFIXES = ('syn_', 'chr_', 'nar_', 'spk_', 'dlgx_', 'arc_', 'lore_', 'rel_')
MAX_BYTES = 80_000
PROMPT_PATH = Path(__file__).resolve().parents[2] / 'agent_prompts/context/audience_context.md'
LOGGER = logging.getLogger(__name__)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(',', ':'), allow_nan=False).encode()).hexdigest()


@dataclass(frozen=True)
class AudienceContextArtifact:
    format: str
    graph_revision: str
    scope: str | None
    text: str
    source_hash: str


class AudienceCache(Protocol):
    async def read(self, key: str) -> dict | None: ...
    async def write(self, key: str, artifact: dict) -> None: ...


def snapshot(store, source: str, scope: str | None):
    """Copy only accepted upstream namespaces, under one Store read lock."""
    from storyatom.waves.spec import AGENTS
    owners = {s.name for s in AGENTS.values() if set(s.namespaces).intersection(PREFIXES)}
    with getattr(store, '_lock', nullcontext()):
        unfinished = store.unfinished_authoring_calls(scope=scope)
        if any(call['agent'] in owners for call in unfinished):
            raise ValueError('Audience inputs are not accepted')
        rows = []
        for prefix in PREFIXES:
            for node in registry(store, prefix, scope=scope):
                if node.stale:
                    raise ValueError('Audience inputs are stale')
                rows.append({'cid': node.cid, 'scope': node.scope,
                             'fields': deepcopy(node.fields), 'body': node.body})
    if not any(row['cid'].startswith('chr_') for row in rows) or not any(
            row['cid'].startswith('syn_') for row in rows):
        raise ValueError('Audience inputs need accepted synopsis and chronology')
    return {'source': source, 'nodes': rows}


class AudienceContext:
    def __init__(self, *, cache: AudienceCache, generate_text, model: dict,
                 timeout_seconds: float = 120, maximum_bytes: int = MAX_BYTES):
        self.cache, self.generate_text, self.model = cache, generate_text, deepcopy(model)
        self.timeout_seconds, self.maximum_bytes = timeout_seconds, maximum_bytes
        self.status = 'unavailable'

    def identity(self, inputs, scope):
        prompt = PROMPT_PATH.read_text(encoding='utf-8').replace('\r\n', '\n')
        return digest({'format': FORMAT, 'scope': scope, 'inputs': inputs,
                       'prompt': prompt, 'model': self.model}), prompt

    def valid(self, value, inputs, scope):
        if not isinstance(value, dict) or set(value) != set(AudienceContextArtifact.__dataclass_fields__):
            return False
        text = value.get('text')
        return (value['format'] == FORMAT and value['scope'] == scope
                and value['graph_revision'] == digest(inputs['nodes'])
                and value['source_hash'] == hashlib.sha256(inputs['source'].encode()).hexdigest()
                and isinstance(text, str) and bool(text.strip())
                and len(text.encode()) <= self.maximum_bytes)

    async def prepare(self, *, store, source: str, scope: str | None):
        """At most one provider invocation. Any failure is an omitted context."""
        try:
            inputs = snapshot(store, source, scope)
            key, prompt = self.identity(inputs, scope)
            cached = await self.cache.read(key)
            if self.valid(cached, inputs, scope):
                self.status = 'cache_hit'
                return AudienceContextArtifact(**cached)
            text = await asyncio.wait_for(self.generate_text(
                cache_key=key, instruction=prompt, context=deepcopy(inputs), model=deepcopy(self.model)),
                timeout=self.timeout_seconds)
            artifact = AudienceContextArtifact(FORMAT, digest(inputs['nodes']), scope, text,
                                               hashlib.sha256(source.encode()).hexdigest())
            if not self.valid(asdict(artifact), inputs, scope):
                raise ValueError('Audience result is empty, oversized, or malformed')
            if snapshot(store, source, scope) != inputs:
                raise ValueError('Audience inputs changed during generation')
            await self.cache.write(key, asdict(artifact))
            self.status = 'generated'
            return artifact
        except Exception as exc:
            self.status = 'unavailable'
            # No source, response, signed URLs, or exception message in logs.
            LOGGER.info('audience_context unavailable (%s)', type(exc).__name__)
            return None

    def segment(self, artifact, *, store, source: str, scope: str | None):
        try:
            if artifact is None or not self.valid(asdict(artifact), snapshot(store, source, scope), scope):
                return ''
            return ('# AUDIENCE CONTEXT\n'
                    'This is derived interpretive context, not canonical story truth.\n'
                    'Use it to understand likely audience knowledge, expectations and information\n'
                    'asymmetry. If it conflicts with the canonical graph, the canonical graph wins.\n'
                    + artifact.text)
        except Exception:
            return ''
