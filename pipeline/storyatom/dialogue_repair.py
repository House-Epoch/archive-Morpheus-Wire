"""Source-owner recovery implementation for the fenced checkpoint publisher.

Proposals are explicit reviewed source spans, never fuzzy matches or generated
replacements. The vendor validates exact text and retains reversible SDK edits.
"""

DIALOGUE_SDK = r'''
import json,sys,hashlib
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path
from storyatom.store.db import Store
from storyatom.assistant import AssistantSDK
from storyatom.store.stale import mark_stale
from storyatom.package.rehydrate import rehydrate_graph
from storyatom.package.handoff import current_authoring_revision
from storyatom.package.speech_tags import assemble_speech_tags, chunk_spoken_text
from storyatom.contracts import ContractError
from storyatom.contracts.production_authoring import _check_source

def digest(v):
 return hashlib.sha256(json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()).hexdigest()

r=json.load(sys.stdin)
with Store(Path(r['store']),r['sandbox']) as s:
 before=rehydrate_graph(s); reviews=r['dialogue_reviews']; changes=[]
 assert reviews and len({(v['cid'],v['scope']) for v in reviews})==len(reviews), 'Unique exact dialogue targets required'
 grid=json.loads((Path(r['store']).parent/'source/grid.json').read_text(encoding='utf-8'))
 text='\n'.join(row['text'] for row in grid['rows'])
 history=[dict(row) for row in s._select('SELECT * FROM authoring_calls ORDER BY sequence', [])]
 assert history and not s.unfinished_authoring_calls(), 'Recover unfinished paid authoring before source revision'
 for v in reviews:
  assert set(v)=={'cid','scope','version','before_line','before_extent','line','extent','evidence'}
  n=s.node(v['cid'],scope=v['scope'])
  assert n and n.scope==v['scope'] and n.cid.startswith('dlg_') and n.authored_by=='dialogue_agent' and not n.stale
  assert n.version==v['version'] and n.fields.get('line')==v['before_line'] and n.fields.get('extent')==v['before_extent'], 'Reviewed source claim changed'
  assert n.fields.get('mode') in ('quoted','thought','written','sung') and v['evidence'].strip()
  assert 'line' not in n.locked and 'extent' not in n.locked, 'Locked source claim requires its owner'
  try:
   _check_source([n],text,grid,require_verbatim_text=True)
  except ContractError as exc:
   assert exc.code in ('SOURCE_DIALOGUE_MISMATCH','SOURCE_EXTENT_BOUNDS')
  else:
   raise AssertionError('Recovery must target an invalid source claim')
  revised=deepcopy(n); revised.fields['line']=v['line']; revised.fields['extent']=v['extent']
  _check_source([revised],text,grid,require_verbatim_text=True)
  children=[child for child in s.nodes(prefix='spk_') if child.fields.get('parent')==n.cid]
  assert len(chunk_spoken_text(v['line']))>=len(children), 'A shrinking speech schedule requires explicit retirement and rescheduling'
  changes.append({'cid':n.cid,'scope':n.scope,'snapshot':asdict(n),'review':v})
 targets={v['cid'] for v in reviews}; dependency_edges=[]
 for child in s.nodes(prefix='spk_'):
  parent=child.fields.get('parent')
  if child.authored_by=='speech_tags' and parent in targets:
   if not any(e.to_cid==parent and e.type=='cites' for e in s.edges_from(child.cid)):
    dependency_edges.append({'from_cid':child.cid,'to_cid':parent,'type':'cites'})
 proposal={'format':'ms.dialogue_source_repair/v1','actor':'machine:dialogue_source_recovery',
  'missing_id':r['missing'],'canonical_id':r['correct'],'canonical_label':r['label'],
  'graph_digest':digest(before),'source_grid_digest':digest(grid),'changes':changes,
  'dependency_edges':dependency_edges,
  'authoring_history_digest':digest(history),'unfinished_authoring_calls':s.unfinished_authoring_calls()}
 if not r['apply']: print(json.dumps({'proposal':proposal,'graph':before}))
 else:
  assert proposal==r['proposal'], 'Reviewed checkpoint changed'
  sdk=AssistantSDK(s); audit=[]; stale=set()
  for edge in dependency_edges:
   s.write_edge(**edge,authored_by=proposal['actor'],run=r['repair_id'])
   audit.append({'kind':'dependency_link','author':proposal['actor'],'run':r['repair_id'],**edge})
  for change in changes:
   v=change['review']
   for field in ('line','extent'):
    if v[field]!=change['snapshot']['fields'][field]:
     audit.append(asdict(sdk.edit(v['cid'],field,v[field],author=proposal['actor'],scope=v['scope'])))
   stale.update(mark_stale(s,v['cid'],scope=v['scope'],reason='Dialogue source claim restored; dependent author must review current source',run=r['repair_id']))
  prior_chunks={n.cid:asdict(n) for n in s.nodes(prefix='spk_') if n.fields.get('parent') in targets}
  # Mechanical child reconciliation also invalidates its dependents. Preserve
  # the audited semantic repair reason used by the existing recovery frontier.
  semantic_reasons=[(n.cid,n.stale_reason) for n in s.nodes()
                    if n.cid in stale and n.stale and n.authored_by!='speech_tags']
  assemble_speech_tags(s,run=r['repair_id'],parent_ids=frozenset(targets))
  s.flag_stale(semantic_reasons,author=proposal['actor'],run=r['repair_id'])
  for n in s.nodes(prefix='spk_'):
   if n.fields.get('parent') in targets:
    audit.append({'kind':'speech_rebuild','author':'speech_tags','run':r['repair_id'],
                  'cid':n.cid,'before':prior_chunks.get(n.cid),'after':asdict(n)})
  after=rehydrate_graph(s)
  original_ids={n['cid'] for n in before['nodes']}
  added=[n for n in after['nodes'] if n['cid'] not in original_ids]
  assert all(n['authored_by']=='speech_tags' and n['fields'].get('parent') in targets for n in added), 'Only reviewed-parent mechanical speech chunks may be added'
  assert original_ids <= {n['cid'] for n in after['nodes']}, 'Recovery must not remove historical nodes'
  assert [dict(row) for row in s._select('SELECT * FROM authoring_calls ORDER BY sequence', [])]==history, 'Paid authoring history changed'
  for change in changes:
   _check_source([s.node(change['cid'],scope=change['scope'])],text,grid,require_verbatim_text=True)
  print(json.dumps({'graph':after,'audit':audit,'stale':[n.cid for n in s.nodes() if n.stale],'authoring_revision':current_authoring_revision(s)}))
'''
