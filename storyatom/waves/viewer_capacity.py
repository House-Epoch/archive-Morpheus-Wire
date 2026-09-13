"""Measured planning evidence, never semantic authority or permission to replay."""
import hashlib
import json
import math
from pathlib import Path


def reviewed_compact_capacity(proof: dict, *, expected_events: int, ceiling: int,
                              receipt_hash: str, shared_prefix_hash: str) -> dict:
    """Validate host-reviewed tokenizer evidence for one exact compact request.

    Evidence is authenticated by the hosting journal. This checks its binding and
    arithmetic; it never treats caller-provided token counts as authorization.
    """
    import re
    from storyatom.agents.viewer_delta import FORMAT
    if (not isinstance(proof, dict) or proof.get('format') != FORMAT or
        proof.get('expected_events') != expected_events or type(expected_events) is not int or expected_events <= 0 or
        proof.get('output_ceiling') != ceiling or type(ceiling) is not int or ceiling <= 0 or
        proof.get('receipt_hash') != receipt_hash or proof.get('shared_prefix_hash') != shared_prefix_hash or
        proof.get('provider') != 'xai' or proof.get('model') != 'grok-4.3' or
        proof.get('measurement') != 'xai.tokenize-text'):
        raise ValueError('Compact Viewer capacity evidence does not match this exact request')
    samples = proof.get('samples')
    if not isinstance(samples, list) or len(samples) < 2:
        raise ValueError('Compact Viewer capacity requires two independently measured samples')
    seen = set()
    rates = []
    for sample in samples:
        if not isinstance(sample, dict):
            raise ValueError('Malformed compact Viewer capacity sample')
        for key in ('original_sha256', 'compact_sha256'):
            if not isinstance(sample.get(key), str) or not re.fullmatch('[0-9a-f]{64}', sample[key]):
                raise ValueError('Capacity sample lacks an exact artifact hash')
        if sample['original_sha256'] in seen:
            raise ValueError('Capacity samples must be independent')
        seen.add(sample['original_sha256'])
        if (type(sample.get('events')) is not int or sample['events'] <= 0 or
            type(sample.get('output_tokens')) is not int or sample['output_tokens'] <= 0 or
            sample.get('lossless') is not True):
            raise ValueError('Capacity sample must preserve all semantic fields and have measured tokens')
        rates.append(sample['output_tokens'] / sample['events'])
    high = math.ceil(max(rates) * expected_events)
    safety = math.floor(ceiling * .8)
    if high > safety:
        raise ValueError('Compact Viewer estimated output exceeds the safety budget')
    return {'expected_events': expected_events, 'output_ceiling': ceiling, 'safety_threshold': safety,
            'observed_rate_high_estimate': high, 'fits_observed_rates': True,
            'kind': 'reviewed_compact_tokenizer_rate_estimate_not_guarantee'}


def estimate_viewer_output(directory: Path, expected_events: int, ceiling: int) -> dict:
    samples = []
    for usage_path in sorted(directory.glob('*.usage.json')):
        output_path = usage_path.with_name(usage_path.name.replace('.usage.json', '.output.json'))
        try:
            usage_raw, output_raw = usage_path.read_bytes(), output_path.read_bytes()
            usage, output = json.loads(usage_raw), json.loads(output_raw)
            if not isinstance(usage,dict) or not isinstance(output,dict):
                continue
            nodes = output['nodes']
            valid = (isinstance(nodes,list) and usage.get('agent') == 'viewer_agent' and usage.get('parsed') is True
                     and not usage.get('blocking_problems') and not usage.get('has_more')
                     and usage.get('finish_reason') == 'stop' and nodes
                     and all(isinstance(n,dict) and str(n.get('cid','')).startswith('vw_') for n in nodes)
                     and len({n['cid'] for n in nodes}) == len(nodes))
            if valid and type(usage.get('output_tokens')) is int and usage['output_tokens'] > 0:
                samples.append({'events': len(nodes), 'output_tokens': usage['output_tokens'],
                                'usage_sha256': hashlib.sha256(usage_raw).hexdigest(),
                                'output_sha256': hashlib.sha256(output_raw).hexdigest()})
        except (OSError, ValueError, KeyError, TypeError):
            continue  # Unparseable/unfinished historic output is not capacity evidence.
    low = math.ceil(min(s['output_tokens']/s['events'] for s in samples)*expected_events) if samples else None
    high = math.ceil(max(s['output_tokens']/s['events'] for s in samples)*expected_events) if samples else None
    safety = math.floor(ceiling*0.8)
    return {'expected_events': expected_events, 'output_ceiling': ceiling, 'safety_threshold': safety,
            'observed_rate_low_estimate': low, 'observed_rate_high_estimate': high,
            'fits_observed_rates': None if low is None else high <= safety, 'samples': samples,
            'kind': 'historical_rate_estimate_not_prediction'}
