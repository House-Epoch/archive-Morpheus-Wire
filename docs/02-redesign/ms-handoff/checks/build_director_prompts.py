#!/usr/bin/env python3
"""Build frozen director emit leaves and prompt-release metadata from canonical inputs."""
from pathlib import Path
import json, hashlib, argparse
SPEC=Path(__file__).resolve().parents[1]
ROOT=Path(__file__).resolve().parents[4]

def release_path(path):
 if path=='contracts/handoff-v1.schema.json': return ROOT/'vendors/story_atom/storyatom/contracts/handoff-v1.schema.json'
 if path.startswith('agent_prompts/'): return ROOT/path
 return SPEC/path
RELEASE='ms.directors/1.2.0'
# The shared output schema/emit leaves remain frozen at 1.0.0. The 1.2.0
# assembly retains the renderer-prompt leaf and current video routing guidance.
EMIT_RELEASE='ms.directors/1.0.0'
ROLES={
 'frame_director_agent':{'role':'image_director','result':'FrameDirection','example':'frame-ready.json','defs':['AgentEnvelope','FrameDirection','ShotDesign','RevisionStamp','ReferenceBinding','ContinuityInstruction','Issue']},
 'video_director_agent':{'role':'video_director','result':'VideoDirection','example':'video-ready.json','defs':['AgentEnvelope','VideoDirection','RevisionStamp','ReferenceBinding','DialogueTiming','ContinuityInstruction','Issue']}
}

def type_text(p):
 if '$ref' in p:return p['$ref'].rsplit('/',1)[1]
 if 'const' in p:return 'exactly '+json.dumps(p['const'])
 if 'enum' in p:return 'one of: '+', '.join('`'+str(x)+'`' for x in p['enum'])
 if 'anyOf' in p:return ' or '.join(type_text(x) for x in p['anyOf'])
 if p.get('type')=='array':
  return 'array of '+type_text(p['items'])+'; minimum '+str(p.get('minItems',0))+(' items; unique values' if p.get('uniqueItems') else ' items')
 r=p.get('type','schema-defined')
 if 'pattern' in p:r+='; pattern `'+p['pattern']+'`'
 if 'minLength' in p:r+='; minimum length '+str(p['minLength'])
 if 'minimum' in p:r+='; minimum '+str(p['minimum'])
 return r

def outputs():
 s=json.loads(release_path('contracts/handoff-v1.schema.json').read_text(encoding='utf-8'));out={}
 for agent,c in ROLES.items():
  prose=(SPEC/'prompts/emit-guidance'/f'{agent}.md').read_text(encoding='utf-8').rstrip()
  lines=[f'# {agent} — exact output contract',f'Prompt release: `{EMIT_RELEASE}`. Generated from the shared schema, authored field guidance and the checked reference example. Do not hand-edit this leaf.',prose,'## Status and repair routing',
  '| Status | Result | Required behavior |\n|---|---|---|\n| ready | Exact typed result | Empty missing IDs and errors. |\n| needs_context | null | Exact known missing object IDs plus a blocking error/pointer. |\n| needs_replan | null | Blocking semantic conflict and owning author. |\n| blocked | null | Blocking capability, authorization, revision or execution gate. |',
  'Use `context_service` for missing source/media; `observer` for required observation; `frame_agent` for image coverage/intent; `clip_planner_agent` for clip coverage/selection; `video_performance_agent` for acting/dialogue timing; `visuals_agent` for an authored look change; `budget_service` for funds/attempts; and `runtime` for stale/ambiguous input or route gating. These logical names route to services or existing owners; they do not create additional agents. Codes should describe the conflict, for example `MEDIA_REQUIRED`, `OBSERVATION_REQUIRED`, `INTENT_CONFLICT`, `TIMING_CONFLICT`, `LOOK_CONFLICT`, `BUDGET_EXHAUSTED`, `CAPABILITY_BLOCKED` or `STALE_CONTEXT`.',
  '## Generated field contract','Every listed field is required unless marked optional. Every listed object rejects additional properties. Null is allowed only where explicitly listed. Empty arrays retain their exact type. Use actual supplied values, not the example IDs.']
  for name in c['defs']:
   d=s['$defs'][name]; rows=[f'### {name}','| Field | Type / permitted values |\n|---|---|']
   for k,p in d['properties'].items():
    desc=type_text(p)
    if name=='AgentEnvelope' and k=='agent_role':desc='exactly `'+c['role']+'`'
    if name=='AgentEnvelope' and k=='result':desc=c['result']+' when ready; null otherwise'
    if k not in d.get('required',[]):desc+='; optional'
    rows.append('| `'+k+'` | '+desc.replace('|','\\|')+' |')
   lines.append('\n\n'.join(rows[:2])+'\n'+'\n'.join(rows[2:]))
  example=json.loads((SPEC/'prompts/examples'/c['example']).read_text(encoding='utf-8'))
  lines += ['## Reference example',
  'This is a fictional structural example under an isolated evaluation context. Its identifiers, media handles and capability revisions are illustrative; no media was generated or canary verified. It assumes the named media and records were supplied. Do not imitate its composition as a recipe, copy its IDs, or infer production authorization. In your actual response, return the JSON alone without fences.',
  '```json\n'+json.dumps(example,indent=2,ensure_ascii=False)+'\n```']
  out[f'agent_prompts/agents/{agent}/2_emit.md']='\n\n'.join(lines)+'\n'
 return out

def manifest():
 paths=['prompts/SHARED-CONTRACT.md','prompts/DIRECTOR-INPUTS.md','contracts/handoff-v1.schema.json']
 for agent in ROLES:
  paths += [f'agent_prompts/agents/{agent}/{n}.md' for n in ['1_role','2_emit','3_thinking']]
  if agent=='frame_director_agent': paths.append(f'agent_prompts/agents/{agent}/4_renderer_prompt.md')
 return {'prompt_release':RELEASE,'contract_schema_version':'1.0.0','status':'authored_and_structurally_checked_pending_model_evaluation',
 'assembly_order':['prompts/SHARED-CONTRACT.md','agent/1_role.md','agent/3_thinking.md','agent/2_emit.md','agent/4_renderer_prompt.md','pinned_task_data_and_media'],
 'agents':{a:{'envelope_role':x['role'],'result_definition':x['result']} for a,x in ROLES.items()},
 'files':[{'path':p,'sha256':hashlib.sha256(release_path(p).read_bytes().replace(b'\r\n', b'\n')).hexdigest()} for p in paths]}

if __name__=='__main__':
 parser=argparse.ArgumentParser();parser.add_argument('--check',action='store_true');args=parser.parse_args()
 generated=outputs();drift=[]
 for p,content in generated.items():
  path=ROOT/p
  if args.check:
   if not path.exists() or path.read_text(encoding='utf-8')!=content:drift.append(p)
  else:path.write_text(content, encoding='utf-8', newline='\n')
 if not args.check:
  (SPEC/'contracts/director-prompt-release.json').write_text(json.dumps(manifest(),indent=2)+'\n', encoding='utf-8', newline='\n')
 else:
  actual=json.loads((SPEC/'contracts/director-prompt-release.json').read_text(encoding='utf-8'))
  if actual!=manifest():drift.append('contracts/director-prompt-release.json')
 print(json.dumps({'prompt_release':RELEASE,'generated_emit_leaves':len(generated),'drift':drift}))
 raise SystemExit(bool(drift))
