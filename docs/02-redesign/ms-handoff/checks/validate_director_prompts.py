#!/usr/bin/env python3
"""Check prompt artifacts and selected deterministic contract rules, without model/media calls."""
from pathlib import Path
import json, copy, re
from jsonschema import Draft202012Validator
import build_director_prompts as build
R=build.ROOT
SPEC=build.SPEC
def read(p):
 path=R/'vendors/story_atom/tests'/p.replace('fixtures/','fixtures/ms_handoff/',1) if p.startswith('fixtures/') else build.release_path(p)
 return json.loads(path.read_text(encoding='utf-8'))
schema=read('contracts/handoff-v1.schema.json')
Draft202012Validator.check_schema(schema)
def typed(name):return Draft202012Validator({'$schema':schema['$schema'],'$defs':schema['$defs'],'$ref':'#/$defs/'+name})
envelope_validator=typed('AgentEnvelope')
fi=read('fixtures/valid-frame-intent.json');ci=read('fixtures/valid-clip-intent.json')
frame=read('prompts/examples/frame-ready.json');video=read('prompts/examples/video-ready.json')

def pointer_value(data,path):
 for key in path.strip('/').split('/'):
  key=key.replace('~1','/').replace('~0','~')
  data=data[int(key)] if isinstance(data,list) else data[key]
 return data

def check(e,intent,pinned_references=None):
 errors=[x.message for x in envelope_validator.iter_errors(e)]
 if errors:return errors
 if e['status']!='ready':
  if not e['errors']:errors.append('non-ready lacks concrete error')
  if e['status']=='needs_context' and not e['missing_ids']:errors.append('needs_context lacks known object IDs')
  return errors
 d=e['result']
 if e['context_id']!=d['context_manifest_id']:errors.append('context mismatch')
 if e['decision_summary']!=d['decision_summary']:errors.append('summary mismatch')
 if d['look_snapshot_id']!=intent['look_snapshot_id']:errors.append('look mismatch')
 if len({x['binding_id'] for x in d['references']})!=len(d['references']):errors.append('duplicate binding ID')
 if e['agent_role']=='image_director':
  if d['frame_id']!=intent['frame_id']:errors.append('wrong frame target')
  if 'reference_selection' not in intent['allowed_changes']:
   if pinned_references is None:errors.append('missing locked reference baseline')
   elif d['references']!=pinned_references:errors.append('locked references changed')
  if not set(intent['required_variant_ids'])<=set(d['visible_variant_ids'])<=set(intent['eligible_variant_ids']):errors.append('invalid visible variants')
  for k,v in intent['base_shot'].items():
   if k not in intent['allowed_changes'] and d['shot'][k]!=v:errors.append('locked frame field '+k)
  if d['operation']=='reuse' and d['change']:errors.append('reuse must be unchanged')
  if (d['operation']=='generate')!=(d['base_artifact_id'] is None):errors.append('wrong base semantics')
 else:
  if d['clip_id']!=intent['clip_id'] or d['chr_ids']!=intent['chr_ids']:errors.append('wrong clip target/chronology')
  base=intent['base_design']
  for k,v in base.items():
   if (k not in intent['allowed_changes'] or k=='dialogue_timing') and d[k]!=v:errors.append('locked clip field '+k)
  for lock in intent['locks']:
   pointer=lock['pointer']
   if pointer.startswith('/base_design/'):
    try:
     if pointer_value(d,pointer.removeprefix('/base_design'))!=pointer_value(intent,pointer):errors.append('explicit clip lock '+pointer)
    except (KeyError,IndexError,TypeError):errors.append('unresolvable tested lock '+pointer)
  selected=d['selected_frame_ids'];candidate=base['selected_frame_ids']
  if intent['selection_mode']=='exact' and selected!=candidate:errors.append('exact selection changed')
  if any(x not in candidate for x in selected):errors.append('unselected frame added')
  else:
   ranks=[candidate.index(x) for x in selected]
   if ranks!=sorted(ranks):errors.append('candidate order changed')
  if not set(intent['required_frame_ids'])<=set(selected):errors.append('required selected frame dropped')
  if intent['opening_frame_id'] and intent['opening_frame_id'] not in selected:errors.append('opening frame dropped')
  for t in d['dialogue_timing']:
   if not 0<=t['start_ms']<t['end_ms']<=d['target_duration_ms']:errors.append('out of range timing')
  if bool(d['previous_clip_artifact_id'])!=bool(d['previous_observation_id']):errors.append('unpaired predecessor')
 return errors

cases=[];failures=[]
def record(name,expected,issues):
 observed=not issues
 cases.append({'case':name,'expected_valid':expected,'observed_valid':observed,'issues':issues})
 if observed!=expected:failures.append(name)

for p in sorted((SPEC/'prompts/examples').glob('*.json')):
 e=json.loads(p.read_text(encoding='utf-8'));record('example:'+p.name,True,check(e,fi if e['agent_role']=='image_director' else ci))
for name,contents in build.outputs().items():
 p=R/name;record('generated:'+name,True,[] if p.read_text(encoding='utf-8')==contents else ['generated leaf drift'])
 for i,raw in enumerate(re.findall(r'```json\n(.*?)\n```',p.read_text(encoding='utf-8'),re.S)):
  e=json.loads(raw);record(f'embedded:{name}:{i}',True,check(e,fi if e['agent_role']=='image_director' else ci))
record('release content hashes',True,[] if read('contracts/director-prompt-release.json')==build.manifest() else ['release metadata drift'])
record('ClipIntent schema',True,[e.message for e in typed('ClipIntent').iter_errors(ci)])

# These tests exercise boundary rules; they do not test the model's interpretation of prose or pixels.
i=copy.deepcopy(fi);i['allowed_changes'].remove('reference_selection')
record('reject missing locked reference baseline',False,check(frame,i))
record('allow exact pinned reference baseline',True,check(frame,i,frame['result']['references']))
pinned=copy.deepcopy(frame['result']['references']);pinned.pop()
record('reject changed pinned reference baseline',False,check(frame,i,pinned))
e=copy.deepcopy(frame);e['result']['shot']['camera_axis']='Reverse the established screen geography.'
record('reject locked frame axis change',False,check(e,fi))
e=copy.deepcopy(frame);e['result']['visible_variant_ids']=[]
record('reject missing required visible variant',False,check(e,fi))
e=copy.deepcopy(frame);e['result']['operation']='reuse';e['result']['base_artifact_id']='asset_frame_0001'
record('reject reuse with a requested change',False,check(e,fi))
e=copy.deepcopy(video);e['result']['selected_frame_ids']=['frame_0001']
record('reject changed exact selection',False,check(e,ci))
e=copy.deepcopy(video);e['result']['dialogue_timing']=[{'utterance_id':'dlg_0001','start_ms':0,'end_ms':1000,'delivery':'New speech'}]
record('reject changed authored dialogue timing',False,check(e,ci))
e=copy.deepcopy(video);e['result']['previous_clip_artifact_id']='asset_clip_previous'
record('reject unpaired predecessor evidence',False,check(e,ci))
i=copy.deepcopy(ci);i['locks'].append({'pointer':'/base_design/camera_motion','source_id':'chr_0002','reason':'User locked this camera.'})
record('reject explicit clip lock even when field editable',False,check(video,i))
i=copy.deepcopy(ci);i['required_variant_ids']=[];i['eligible_variant_ids']=[];i['offscreen_entity_ids']=[]
i['required_start_facts']=['An empty room is shown.'];i['required_end_facts']=['The room remains empty.'];i['required_progression']=['The authored curtains move in the draft.']
e=copy.deepcopy(video)
for k,value in [('start_condition','An empty room.'),('end_condition','The room remains empty.'),('performance','Curtains move in the authored draft; no people or speech.')]:
 i['base_design'][k]=value;e['result'][k]=value
record('allow one opening image with no cast ending image or dialogue',True,check(e,i))
i=copy.deepcopy(ci);i['selection_mode']='subset_allowed';i['base_design']['selected_frame_ids']=['frame_0002','frame_0003','frame_0004'];i['allowed_changes'].append('selected_frame_ids')
e=copy.deepcopy(video);e['result']['selected_frame_ids']=['frame_0002','frame_0004']
record('allow ordered subset retaining required opening',True,check(e,i))
e['result']['selected_frame_ids']=['frame_0004','frame_0002']
record('reject reordered candidate subset',False,check(e,i))
e=copy.deepcopy(video);e['status']='blocked';e['errors']=[{'code':'BUDGET_EXHAUSTED','object_id':'budget_v1','pointer':'/','message':'No attempt remains.','owner':'budget_service','severity':'blocking'}]
record('reject executable result on blocked output',False,check(e,ci))
e=read('prompts/examples/frame-needs-context.json');e['missing_ids']=[]
record('reject needs-context without missing object IDs',False,check(e,fi))

report={'scope':'Prompt-file, generated-emit and selected contract checks only. No model, media, cost engine or production application was exercised.',
'prompt_release':build.RELEASE,'checks':len(cases),'expected_valid':sum(x['expected_valid'] for x in cases),'expected_rejected':sum(not x['expected_valid'] for x in cases),
'future_model_media_scenarios':len(set(re.findall(r'\| (P\d+) \|',(SPEC/'prompts/DIRECTOR-EVALUATION.md').read_text(encoding='utf-8')))),'model_media_scenarios_run':0,'failures':failures,'cases':cases}
print(json.dumps(report,indent=2));raise SystemExit(bool(failures))
