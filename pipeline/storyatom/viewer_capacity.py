"""Measured compact Viewer preflight, including projects with no paid history."""
import hashlib
import json
import math
import re


# Exact lossless samples measured with xAI tokenize-text/grok-4.3. These are
# planning measurements, not a promise about the next semantic response.
SAMPLES = (
    {'events': 24, 'output_tokens': 3772,
     'original_sha256': 'f0794ac8f99a508884eccf7513ce4ed83cea0840c10bbda4be19cdaae0aef398',
     'compact_sha256': 'e905b685a369faae99b0878c78bad184b23ef68ed92b60915e82ec997ec8046f'},
    {'events': 24, 'output_tokens': 2079,
     'original_sha256': 'f9946b0479d394a94dbcb5218c9056b187eaffdcbc3d9209eecb503d91d6da57',
     'compact_sha256': 'b92e64d98908c61ff772095cd2d67b404210e582457119efe201b72ead5c0ba8'},
)
INLINE_SAMPLES = (
    {'events': 24, 'output_tokens': 4362,
     'original_sha256': 'f0794ac8f99a508884eccf7513ce4ed83cea0840c10bbda4be19cdaae0aef398',
     'compact_sha256': 'ee3330dc54d3c043d9edf1a8e0d62f934326be9b00b3552659895b80ab7cbccc'},
    {'events': 24, 'output_tokens': 2284,
     'original_sha256': 'f9946b0479d394a94dbcb5218c9056b187eaffdcbc3d9209eecb503d91d6da57',
     'compact_sha256': '9178006b85d797879d52a31060b4bd91a96449c244a840f24cea0c5fc08b71d3'},
)


def preflight(identity, request, capability, events, *, output_contract):
    """Refuse unsafe or unmeasured new Viewer purchases before journal prepare."""
    from storyatom.contracts import ContractError
    def require(ok, message):
        if not ok:
            raise ContractError('VIEWER_OUTPUT_CAPACITY', '/agents/viewer_agent', message)
    body = request.get('body', {})
    ceiling = body.get('max_tokens')
    require(request.get('provider') == 'xai' and request.get('model') == 'grok-4.3'
            and body.get('model') == 'grok-4.3', 'Viewer model has no reviewed compact capacity measurements')
    require(capability.get('protocol') == 'xai.deferred_chat/v1' and body.get('deferred') is True,
            'Viewer requires durable deferred transport')
    require(not identity.get('target'), 'Viewer capacity is for one whole-chronology request')
    require(type(ceiling) is int and 0 < ceiling <= 131072, 'Viewer output ceiling is outside measured provider capability')
    require(events and len(events) == len(set(events)), 'Viewer requires a nonempty unique authored chronology')
    messages = body.get('messages', [])
    require(any(isinstance(m, dict) and m.get('role') in {'system', 'user'} and
                isinstance(m.get('content'), str) and m['content'] for m in messages),
            'Viewer request has no authored context')
    # The installed SDK mandate is execution authority. Story/chronology prose
    # in request messages cannot choose or contradict its wire format.
    declarations = re.findall(r'^Return exactly one JSON object with format="([^"]+)"', output_contract, re.M)
    require(len(declarations) == 1 and declarations[0] in ('viewer.delta.v1', 'viewer.inline_delta.v1'),
            'Viewer request does not declare the reviewed compact wire contract')
    wire_format = declarations[0]
    samples = INLINE_SAMPLES if wire_format == 'viewer.inline_delta.v1' else SAMPLES
    high = math.ceil(max(s['output_tokens']/s['events'] for s in samples) * len(events))
    safety = math.floor(ceiling * .8)
    require(high <= safety, f'Viewer needs capacity review before purchase: {len(events)} events estimate '
            f'{high} output tokens against {safety} safety threshold')
    return {'kind': 'measured_compact_rate_estimate_not_guarantee', 'format': wire_format,
            'provider': 'xai', 'model': 'grok-4.3', 'measurement': 'xai.tokenize-text',
            'expected_events': len(events), 'output_ceiling': ceiling, 'safety_threshold': safety,
            'estimated_output_tokens': high, 'request_fingerprint': request['request_fingerprint'],
            'format_authority': 'installed_sdk_output_mandate',
            'output_contract_sha256': hashlib.sha256(output_contract.encode()).hexdigest(),
            'receipt_hash': identity['receipt_hash'], 'source_revision': identity['source_revision'],
            'event_order_sha256': hashlib.sha256(json.dumps(events, separators=(',', ':')).encode()).hexdigest(),
            'samples': list(samples), 'fits': True}
