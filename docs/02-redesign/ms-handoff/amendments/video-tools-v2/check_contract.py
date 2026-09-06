"""Illustrative proposed-boundary checks; not the application validator."""
import copy
import json
from pathlib import Path
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent
SCHEMA = json.loads((ROOT / 'video-tool-decision.schema.json').read_text())
Draft202012Validator.check_schema(SCHEMA)
VALIDATOR = Draft202012Validator(SCHEMA)

def check(value, options):
    VALIDATOR.validate(value)
    env = value['envelope']
    if env['status'] != 'ready':
        return
    result, selection = env['result'], value['selection']
    if env['decision_summary'] != result['decision_summary']:
        raise ValueError('SUMMARY_MISMATCH')
    identities = [(o['route_id'], o['request_profile_id']) for o in options]
    if len(identities) != len(set(identities)):
        raise ValueError('DUPLICATE_PROFILE')
    matches = [o for o in options if (o['route_id'], o['request_profile_id']) ==
               (selection['route_id'], selection['request_profile_id'])]
    if len(matches) != 1:
        raise ValueError('UNKNOWN_PROFILE')
    option = matches[0]
    if not option['enabled'] or option['eligibility'] != 'eligible':
        raise ValueError('INELIGIBLE_PROFILE')
    if result['operation'] != option['capability']['operation']:
        raise ValueError('OPERATION_MISMATCH')
    if selection['visual_input_mode'] not in option['permitted_visual_modes']:
        raise ValueError('UNSUPPORTED_VISUAL_MODE')
    if selection['visual_input_mode'] == 'storyboard':
        if option['capability']['first_frame_conditioning']:
            raise ValueError('BOARD_AS_OPENING_FRAME')
        if not any(r['artifact_id'] == selection['board_artifact_id'] and
                   r['role'] == 'storyboard' for r in result['references']):
            raise ValueError('BOARD_BINDING_MISSING')

def main():
    ready = json.loads((ROOT / 'example-ready.json').read_text())
    option = {'route_id': ready['selection']['route_id'],
              'request_profile_id': ready['selection']['request_profile_id'],
              'enabled': True, 'eligibility': 'eligible',
              'capability': {'operation': 'image_to_video', 'first_frame_conditioning': True},
              'permitted_visual_modes': ['single_frame', 'storyboard']}
    cases = []
    def run(name, value, options, valid):
        try:
            check(value, options)
            accepted = True
        except Exception:
            accepted = False
        cases.append({'case': name, 'expected_valid': valid, 'accepted': accepted, 'pass': accepted == valid})
    run('single opening image', ready, [option], True)
    other = copy.deepcopy(option); other.update(route_id='route_xai_i2v',request_profile_id='profile_xai_i2v')
    run('two providers same operation', ready, [option, other], True)
    x = copy.deepcopy(ready); x['selection']['route_id'] = 'unknown'
    run('unknown profile', x, [option], False)
    disabled = copy.deepcopy(option); disabled['enabled'] = False
    run('disabled preferred provider', ready, [disabled], False)
    run('duplicate option identity', ready, [option, option], False)
    x = copy.deepcopy(ready); x['envelope']['result']['operation'] = 'extend'
    run('operation mismatch', x, [option], False)
    board = copy.deepcopy(ready); board['selection'].update(visual_input_mode='storyboard',board_artifact_id='board_example',visual_guidance='Realize these ordered events as one full-frame scene; no panels or labels in output.')
    run('board as opening image', board, [option], False)
    r2v = copy.deepcopy(option); r2v['capability'].update(operation='storyboard_interpretation',first_frame_conditioning=False)
    board['envelope']['result']['operation'] = 'storyboard_interpretation'
    run('missing actual board binding', board, [r2v], False)
    board['envelope']['result']['references'].append({'binding_id':'binding_board','artifact_id':'board_example','variant_id':None,'role':'storyboard','reason':'Ordered event guidance'})
    run('reference board boundary', board, [r2v], True)
    x = copy.deepcopy(ready); x['selection']['board_artifact_id'] = 'unexpected'
    run('board id on single frame', x, [option], False)
    x = copy.deepcopy(ready); x['extra'] = 'unknown'
    run('unknown outer key', x, [option], False)
    x = copy.deepcopy(ready); x['envelope']['result']['model'] = 'invented'
    run('provider hidden inside direction', x, [option], False)
    x = copy.deepcopy(ready); x['envelope']['status'] = 'blocked'; x['envelope']['result'] = None
    x['envelope']['errors'] = [{'code':'BUDGET_BLOCKED','object_id':'run_fixture','pointer':'','message':'No authorized attempt remains.','owner':'budget_service','severity':'blocking'}]
    run('blocked executable selection', x, [option], False)
    x['selection'] = None
    run('blocked null selection', x, [option], True)
    report = {'scope':'Schema and selected route/board boundaries only; no APIs, model quality, full application or complete semantic validation.', 'cases': cases, 'passed':sum(c['pass'] for c in cases),'total':len(cases)}
    print(json.dumps(report, indent=2))
    if not all(c['pass'] for c in cases):
        raise SystemExit(1)

if __name__ == '__main__':
    main()
