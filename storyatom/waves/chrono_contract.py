"""Pre-purchase Chrono output estimates and bounded replacement diagnostics."""
from __future__ import annotations
import json
import math


def previous_chrono_response(store, scope):
    row = store._conn.execute(
        "SELECT response_text,usage_evidence FROM authoring_calls WHERE project=? AND agent='chrono_agent' "
        "AND scope=? AND response_text != '' ORDER BY sequence DESC LIMIT 1",
        (store.project, scope or ''),
    ).fetchone()
    if row is None:
        return None
    try:
        raw, usage = json.loads(row[0]), json.loads(row[1])
    except (ValueError, TypeError):
        return None
    return (raw, usage) if isinstance(raw, dict) and isinstance(usage, dict) else None


def estimate_chrono_output(required_speech, ceiling, previous=None):
    """Conservative empirical estimate, not a mathematical output-size bound.

    Keep 20% of provider capacity unused by the estimate, apply 15% variability
    to an observed story's compact representation, and add envelope headroom.
    Without an observed response, use a conservative per-event planning value.
    """
    per_speech = 220.0
    basis = 'conservative_default'
    if previous:
        raw, usage = previous
        nodes = raw.get('nodes', [])
        if isinstance(nodes, list):
            events = [n for n in nodes if isinstance(n, dict) and str(n.get('cid','')).startswith('chr_')]
            speech = sum(bool(n.get('dialogue')) for n in events)
            tokens = usage.get('output_tokens', 0)
            if speech and isinstance(tokens, (int,float)) and tokens > 0:
                compact = {k:v for k,v in raw.items() if k != 'has_more'}
                compact['nodes'] = [{k:v for k,v in n.items() if k not in {'tags','grain','sweep_close','edges'}} if isinstance(n,dict) else n for n in nodes]
                size = lambda x: len(json.dumps(x, ensure_ascii=False, separators=(',',':')))
                per_speech = tokens * size(compact) / max(1,size(raw)) / speech
                basis = 'preserved_response_character_ratio'
    estimate = math.ceil(required_speech * per_speech * 1.15 + 4096)
    return {'required_speech':required_speech,'estimated_output_tokens':estimate,
            'output_ceiling':ceiling,'usable_output_tokens':math.floor(ceiling*.8),
            'basis':basis,'fits':estimate <= math.floor(ceiling*.8)}


def replacement_diagnostic(previous, required_speech):
    if not previous:
        return ''
    raw,usage = previous
    counts=usage.get('chrono_speech_ownership',{})
    if not isinstance(counts,dict):
        counts={}
    nodes=raw.get('nodes',[])
    if not isinstance(nodes,list):
        nodes=[]
    events=sum(isinstance(n,dict) and str(n.get('cid','')).startswith('chr_') for n in nodes)
    return (
        '\n\n## Preserved prior response diagnostic\n'
        f'The previous response contained {events} events and placed {counts.get("claimed", "unknown")} '
        f'of {counts.get("expected", "unknown")} then-required speech units. '
        f'The current canonical registry requires {required_speech} speech units. '
        'The previous partial answer is diagnostic evidence, not accepted chronology. '
        'Return a complete replacement chronology in one response; do not continue its tail, '
        'copy its obsolete registry, or stop at a round-number subset. '
        'There is no continuation field. Preserve global ordering and place every current speech unit exactly once.'
    )
