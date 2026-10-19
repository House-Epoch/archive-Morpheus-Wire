import hashlib
import json
import subprocess
import sys
from copy import deepcopy

import pytest

from storyatom.contracts import ContractError, digest
from storyatom.contracts.source_repair import propose_dialogue_extent_repairs
from storyatom.intake.grid import Grid
from storyatom.intake.normalize import reflow
from storyatom.intake.span import parse_span

TEXT = '''THE BRASS KEY
A short cinematic sequence. Preserve all dialogue verbatim and keep visible identities, wardrobe, geography, and the key continuous.

At dusk, Mara, an adult woman in a blue coat, stands at the left end of a wooden harbor counter. Ivo, an adult man in a red scarf, stands behind its right end. A clerk in a cream apron stacks cups behind Ivo. Six distant dockworkers cross the quay beyond the window; they remain background people, not additional speakers. Warm light from one brass lamp falls across the counter.

Mara places a small brass key with a round blue tag on the counter between them. She says, "Keep this until morning."

Ivo looks down at the key, then meets Mara's eyes. He says, "I will be here." He takes the key in his right hand. The clerk continues stacking cups, and the dockworkers continue along the quay.

Mara turns and exits through the door on the left. Ivo stays behind the counter, holding the same brass key with its blue tag. End on the key in his hand. No new characters, locations, props, dialogue, or story events. No titles or subtitles painted into the images.
'''


def inputs(text=TEXT):
    graph = {'nodes': [{'cid': 'dlg_000' + str(index), 'scope': None, 'version': 1,
        'authored_by': 'dialogue_agent', 'fields': {'mode': 'quoted', 'line': line, 'extent': extent, 'speaker': speaker}}
        for index, line, extent, speaker in [(1, 'Keep this until morning.', [413, 413], 'cast_mara'),
            (2, 'I will be here.', [415, 416], 'cast_ivo')]]}
    return {'projected_graph': graph, 'source_files': [{'name': 'pitch.md', 'text': text,
        'source_sha256': hashlib.sha256(text.encode()).hexdigest()}],
        'source_grid': Grid(rows=reflow(text, 'pitch.md'), files=['pitch.md']).to_dict(),
        'targets': [{'cid': row['cid'], 'scope': None} for row in graph['nodes']], 'expected_graph_digest': digest(graph)}


def test_original_brass_key_repairs_only_two_coordinates_and_preserves_full_evidence():
    args = inputs()
    original = deepcopy(args)
    result = propose_dialogue_extent_repairs(**args)
    assert args == original
    assert result['status'] == 'proposed' and result['dependency_impact'] == 'not_computed'
    patches = result['patchset']['patches']
    assert [(p['cid'], p['scope'], p['field'], p['before'], p['after']) for p in patches] == [
        ('dlg_0001', None, 'extent', [413, 413], [13, 13]),
        ('dlg_0002', None, 'extent', [415, 416], [15, 16])]
    assert result['preconditions']['source_sha256'] == 'a4d6f71b5eb47a1344f40f81a1535be407b419c9dc79df47515c6e4e859ca5d2'
    grid = Grid.from_dict(args['source_grid'])
    for proof in result['evidence']:
        span = proof['source_span']
        assert TEXT.encode()[span['start_offset']:span['end_offset']].decode() == proof['line']
        assert ' '.join(grid.text_at(parse_span(proof['grid_span'])).split()) == proof['line']
        assert proof['authored_by'] == 'dialogue_agent'


def test_valid_extent_is_retained_without_new_patch_or_claim():
    args = inputs()
    for node, extent in zip(args['projected_graph']['nodes'], [[13, 13], [15, 16]], strict=True):
        node['fields']['extent'] = extent
    args['expected_graph_digest'] = digest(args['projected_graph'])
    result = propose_dialogue_extent_repairs(**args)
    assert result['status'] == 'unchanged' and result['patchset']['patches'] == []
    assert result['evidence'] == []


@pytest.mark.parametrize('fault,code', [('duplicate', 'SOURCE_MATCH_NOT_UNIQUE'), ('missing', 'SOURCE_MATCH_NOT_UNIQUE'),
    ('case', 'SOURCE_MATCH_NOT_UNIQUE'), ('graph', 'SOURCE_GRAPH_CHANGED'), ('grid', 'SOURCE_GRID_MISMATCH'),
    ('hash', 'SOURCE_HASH'), ('locked', 'SOURCE_EXTENT_LOCKED'), ('scope', 'SOURCE_REPAIR_TARGET'),
    ('targets', 'SOURCE_REPAIR_TARGET'), ('owner', 'SOURCE_OWNER_REQUIRED'), ('shape', 'SOURCE_OWNER_REQUIRED')])
def test_repair_never_guesses_or_overrides_unrelated_authority(fault, code):
    text = TEXT + '\nKeep this until morning.' if fault == 'duplicate' else TEXT
    if fault == 'missing':
        text = text.replace('Keep this until morning.', 'A different line.')
    if fault == 'case':
        text = text.replace('Keep this until morning.', 'keep this until morning.')
    args = inputs(text)
    if fault == 'grid':
        args['source_grid']['rows'][0]['text'] = 'different'.ljust(72)
    elif fault == 'hash':
        args['source_files'][0]['source_sha256'] = 'a'*64
    elif fault == 'locked':
        args['projected_graph']['nodes'][0]['locked'] = ['extent']
    elif fault == 'scope':
        args['targets'][0]['scope'] = 'feature-length'
    elif fault == 'targets':
        args['targets'].append(deepcopy(args['targets'][0]))
    elif fault == 'owner':
        args['projected_graph']['nodes'][0]['authored_by'] = 'other_agent'
    elif fault == 'shape':
        args['projected_graph']['nodes'][0]['fields']['extent'] = 'unclear'
    args['expected_graph_digest'] = 'a'*64 if fault == 'graph' else digest(args['projected_graph'])
    original = deepcopy(args)
    with pytest.raises(ContractError, match=code):
        propose_dialogue_extent_repairs(**args)
    assert args == original


def test_original_offsets_are_utf8_bytes_and_grid_coordinates_stay_character_based():
    args = inputs('Écho says, "Keep this until morning."\nIvo says, "I will be here."')
    proof = propose_dialogue_extent_repairs(**args)['evidence'][0]
    assert proof['source_span']['start_offset'] == 13
    assert proof['grid_span'] == '(r0001c13-r0001c36)'


def test_cli_boundary_returns_the_exact_proposal():
    request = {'operation': 'propose_dialogue_extent_repairs', 'context': inputs()}
    result = subprocess.run([sys.executable, '-m', 'storyatom.contracts'], input=json.dumps(request),
        capture_output=True, text=True, check=True)
    assert json.loads(result.stdout)['result'] == propose_dialogue_extent_repairs(**request['context'])
