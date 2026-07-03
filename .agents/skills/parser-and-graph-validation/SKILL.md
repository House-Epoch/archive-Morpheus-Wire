# Parser + Graph State Validation (no fresh LLM run required)

## When to use
You need to prove that prose → graph parsing produced complete per-frame and per-scene state for "frame generation" — without waiting on a fresh end-to-end Phase 0→4 LLM run.

## Devin Secrets Needed
- `SUPABASE_URL`
- `SUPABASE_SERVICE_ROLE_KEY`

## Core idea

The `morpheuswire_project_graph_snapshots` table stores the NarrativeGraph that downstream phases (and the studio DetailPanel) read. If every frame in the snapshot has the fields the pipeline needs populated, AND `cast_frame_states[*].provenance.generated_by == 'cc_parser'`, you have end-to-end proof the parse-and-execute chain ran — no LLM credits required.

## Recipe

```bash
source venv/bin/activate && source .env.local
python - <<'PY'
import httpx, os, json
url = os.environ['SUPABASE_URL']; key = os.environ['SUPABASE_SERVICE_ROLE_KEY']
h = {'apikey': key, 'Authorization': f'Bearer {key}'}
pid = '<project_id>'            # e.g. the_orchids_gambit_1777193964337
r = httpx.get(f'{url}/rest/v1/morpheuswire_project_graph_snapshots',
              headers=h,
              params={'project_id': f'eq.{pid}',
                      'select': 'graph',
                      'order': 'created_at.desc',
                      'limit': 1},
              timeout=30)
g = r.json()[0]['graph']
if isinstance(g, str): g = json.loads(g)

from collections import Counter
missing = Counter()
frames = g.get('frames', {})
for fid, fr in frames.items():
    if not fr.get('location_id'):             missing['location_id']       += 1
    if not fr.get('scene_id'):                missing['scene_id']          += 1
    if not fr.get('narrative_beat'):          missing['narrative_beat']    += 1
    if not fr.get('action_summary'):          missing['action_summary']    += 1
    comp = fr.get('composition') or {}
    if not comp.get('shot'):                  missing['composition.shot']  += 1
    if not comp.get('angle'):                 missing['composition.angle'] += 1
print(f'frames: {len(frames)}   empty-field counts: {dict(missing)}')

# Provenance smoking gun
cfs = g.get('cast_frame_states', {})
if cfs:
    first_key = next(iter(cfs))
    gen_by = (cfs[first_key].get('provenance') or {}).get('generated_by')
    print(f'cast_frame_states[0].provenance.generated_by = {gen_by!r}')
PY
```

## Pass/fail criteria

- **PASS:** `empty-field counts: {}` on all frames, AND `provenance.generated_by == 'cc_parser'`.
- **FAIL:** any field has a non-zero count — that field did not parse for some frames. Cross-check the parser path in `pipeline/graph/parser/core.py` for that field.

## Signals per PR type

- **Per-frame `loc=` override (PR #27-style):** also compute `divergent = sum(1 for fr in frames.values() if fr['location_id'] != scenes[fr['scene_id']]['location_id'])`. Non-zero on a post-PR-#27 project → override landed. Zero on a pre-PR project → expected.
- **Phase 2 schema-REP cap changes (PR #26-style):** the graph snapshot doesn't record wave count. Use sidecar logs (`grep 'Phase 2 integrated creative/schema REP'`) or rely on the `TestSchemaRepRoundLimit` unit test. Do not try to use `pipeline_events.phase` — that column is `None` for many historical projects.

## Adversarial variants

For each PR, also run an in-process parser smoke against synthetic prose so you don't depend on the snapshot matching. Pattern:

```python
from pipeline.graph.parser import parse_creative_output, parse_skeleton
skeleton_text = "..."              # minimal LOCATION + SCENE rows
creative_text = "..."              # 3 frames; middle one has the feature under test
warnings: list[str] = []
name_map = parse_skeleton(skeleton_text, warnings)['name_map']
parsed = parse_creative_output(creative_text, skeleton_text, name_map, warnings)
# assert exact expected shape; at least 3 discriminable failure modes must give different output
```

Always phrase assertions so a broken impl produces **visibly different** output — "would this same sequence look identical if the change were broken?" If yes, redesign the test.
