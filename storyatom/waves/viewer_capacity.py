"""Measured planning evidence, never semantic authority or permission to replay."""
import hashlib
import json
import math
from pathlib import Path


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
