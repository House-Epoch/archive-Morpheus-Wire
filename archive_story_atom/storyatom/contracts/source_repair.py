"""Propose exact source-coordinate repairs; never write or approve story data."""
from __future__ import annotations

import re
from copy import deepcopy

from storyatom.intake.grid import ROW_WIDTH, Grid
from storyatom.intake.span import Span
from storyatom.package.projected_store import ProjectedStore

from . import ContractError, digest, require
from .production_authoring import _check_source, production_source


def propose_dialogue_extent_repairs(*, projected_graph: dict, source_files: list,
        source_grid: dict, targets: list[dict], expected_graph_digest: str) -> dict:
    """Return a vendor patch proposal for unique, unchanged quoted dialogue.

    Scope and the complete current node are preconditions, not guessed owner
    assignments. Only legacy integer row extents are supported. The caller must
    recompute this proposal from the fresh fenced cloud checkpoint before using
    the ordinary owner-approved apply path; that path audits and marks stale.
    """
    require(digest(projected_graph) == expected_graph_digest, 'SOURCE_GRAPH_CHANGED',
            '/expected_graph_digest', 'fresh complete graph differs from the repair input')
    source = production_source(source_files=source_files, source_grid=source_grid)
    names = [item['name'] for item in source_files]
    require(len(names) == len(set(names)), 'AMBIGUOUS_SOURCE_FILE', '/source_files', 'source file names must be unique')
    require(isinstance(targets, list) and bool(targets)
        and all(isinstance(item, dict) and set(item) == {'cid', 'scope'}
            and isinstance(item['cid'], str) and item['cid'].startswith('dlg_')
            and (item['scope'] is None or isinstance(item['scope'], str)) for item in targets),
        'SOURCE_REPAIR_TARGET', '/targets', 'name each exact dialogue cid and canonical scope')
    identities = [(item['cid'], item['scope']) for item in targets]
    require(len(identities) == len(set(identities)), 'SOURCE_REPAIR_TARGET', '/targets', 'targets must be unique')
    store, grid = ProjectedStore(projected_graph), Grid.from_dict(source_grid)
    patches, evidence, preconditions = [], [], []
    for target in targets:
        matches = [node for node in store.nodes() if (node.cid, node.scope) == (target['cid'], target['scope'])]
        require(len(matches) == 1, 'SOURCE_REPAIR_TARGET', '/targets', 'target must resolve without aliases or scope fallback')
        node = matches[0]
        require(node.authored_by in {'dialogue_agent', 'dialogue_extract_agent'}
            and node.fields.get('mode') == 'quoted' and not node.stale
            and not store.unfinished_authoring_calls(scope=node.scope),
            'SOURCE_OWNER_REQUIRED', '/nodes/' + node.cid, 'finish the original quoted-dialogue owner first')
        extent, line = node.fields.get('extent'), node.fields.get('line')
        require(isinstance(extent, list) and len(extent) == 2 and all(type(value) is int for value in extent)
            and isinstance(line, str) and bool(line.strip()), 'SOURCE_OWNER_REQUIRED', '/nodes/' + node.cid,
            'this repair supports only existing verbatim lines with integer row-pair extents')
        try:
            _check_source([node], source['text'], source_grid)
            continue
        except ContractError as exc:
            require(exc.code in {'SOURCE_EXTENT_BOUNDS', 'SOURCE_DIALOGUE_MISMATCH'},
                'SOURCE_OWNER_REQUIRED', '/nodes/' + node.cid, 'this source error needs its original owner')
        require('extent' not in node.locked, 'SOURCE_EXTENT_LOCKED', '/nodes/' + node.cid + '/extent',
                'a locked source claim requires an explicit owner revision')
        originals = [(item, match.start()) for item in source_files
            for match in re.finditer('(?=' + re.escape(line) + ')', item['text'])]
        require(len(originals) == 1, 'SOURCE_MATCH_NOT_UNIQUE', '/nodes/' + node.cid + '/line',
                'unchanged dialogue must occur exactly once in the original extracted source')
        original, offset = originals[0]
        pattern = re.compile(r'\s+'.join(re.escape(word) for word in re.split(r'\s+', line)))
        rows = [row for row in grid.rows if row.file == original['name']]
        text = '\n'.join(row.text for row in rows)
        found = list(pattern.finditer(text))
        require(len(found) == 1, 'SOURCE_MATCH_NOT_UNIQUE', '/nodes/' + node.cid + '/extent',
                'verbatim dialogue must map to exactly one original grid span')
        first, last = found[0].start(), found[0].end() - 1
        stride = ROW_WIDTH + 1
        span = Span(rows[first//stride].r, first % stride + 1, rows[last//stride].r, last % stride + 1)
        after = [span.r_from, span.r_to]
        repaired = deepcopy(node)
        repaired.fields['extent'] = after
        _check_source([repaired], source['text'], source_grid)
        proof = {'cid': node.cid, 'scope': node.scope, 'authored_by': node.authored_by,
            'source_file': original['name'], 'source_sha256': original['source_sha256'], 'line': line,
            'source_span': {'start_offset': len(original['text'][:offset].encode('utf-8')),
                'end_offset': len(original['text'][:offset+len(line)].encode('utf-8')), 'unit': 'utf8_bytes'},
            'grid_span': span.render(), 'before': deepcopy(extent), 'after': after}
        evidence.append(proof)
        preconditions.append({'cid': node.cid, 'scope': node.scope, 'version': node.version,
            'fields_digest': digest(node.fields), 'body_digest': digest(node.body), 'locked': list(node.locked)})
        patches.append({'cid': node.cid, 'scope': node.scope, 'field': 'extent', 'before': deepcopy(extent),
            'after': after, 'why': 'Unique exact original dialogue at ' + span.render()
                + '; source SHA256 ' + original['source_sha256'] + '; dialogue wording and speaker unchanged.'})
    return {'format': 'storyatom.dialogue_extent_repair/v1', 'status': 'proposed' if patches else 'unchanged',
        'preconditions': {'projected_graph_digest': expected_graph_digest, 'source_sha256': source['source_sha256'],
            'source_grid_digest': digest(source_grid), 'nodes': preconditions},
        'evidence': evidence, 'dependency_impact': 'not_computed',
        'patchset': {'request': 'Repair only invalid dialogue source row coordinates using unique verbatim original evidence.',
            'patches': patches, 'alternatives': [], 'blast_radius': [],
            'recommendation': 'Review the exact source evidence and compute current dependency impact before owner apply. '
                'Recheck these preconditions under the cloud fence; retain reversible audit and downstream staleness.'}}
