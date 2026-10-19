"""Canonical reference compositions without approving or manufacturing media."""
from __future__ import annotations

import json

from storyatom.package.compiler import _age_ids_for_cast, _mode_owner
from storyatom.package.director_context import _explicit_ids

from . import require, validate

KINDS = {'cast': 'cast', 'xtr': 'extra', 'crd': 'crowd', 'loc': 'location',
         'subloc': 'sublocation', 'prop': 'prop', 'spc': 'species',
         'cul': 'culture', 'vis': 'style', 'aes': 'style', 'syn': 'context', 'exp': 'context',
         'state_trigger': 'context',
         'culture': 'culture', 'style': 'style', 'context': 'context'}


def catalog_scaffold(nodes, runtime, *, edges=()):
    """Use authored ownership fields and the existing canonical owner parser.

    A state is its exact cast/age/state composition. Extras and crowds retain
    their own IDs; no age, state, identity description or approval is invented.
    """
    by_id = {node.cid: node for node in nodes}
    rows = {cid: {**node.fields, 'cid': cid} for cid, node in by_id.items()}
    for edge in edges:
        require(isinstance(edge, dict), 'CATALOG_EDGE_INVALID', '/edges', 'authored relationship must be an object')
        if edge.get('from_cid') in rows:
            row = rows[edge['from_cid']]
            row['edges'] = [*row.get('edges', []), {'to': edge.get('to_cid'), 'type': edge.get('type')}]
    ages = {cid: row for cid, row in rows.items() if cid.startswith('age_')}
    states = {cid: row for cid, row in rows.items() if cid.startswith('state_') and not cid.startswith('state_trigger_')}
    props = {cid for cid in rows if cid.startswith('prop_')}
    owned, compositions = {}, {}

    def claim(component, entity, parts):
        require(component in rows and all(part in rows for part in parts),
                'CATALOG_SOURCE_MISSING', '/catalog/' + component, 'all composed source records must exist')
        require(component not in owned or owned[component] == entity, 'CATALOG_OWNER_AMBIGUOUS',
                '/catalog/' + component, 'a canonical variant cannot have two owners')
        owned[component] = entity
        compositions.setdefault(entity, {})[component] = list(dict.fromkeys(parts))

    for cid, row in rows.items():
        if cid.startswith('cast_'):
            require(isinstance(row.get('ages', []), list) and set(row.get('ages', [])) <= set(ages),
                    'CATALOG_AGE_MISSING', '/catalog/' + cid, 'every declared age must resolve')
            related = [state for state in states.values() if state.get('cast_id') == cid]
            for age in _age_ids_for_cast(cid, row, ages, related):
                claim(age, cid, [cid, age])
            for state in related:
                age = state.get('age_id')
                require(age in ages and owned.get(age) == cid, 'CATALOG_STATE_AGE_MISSING',
                        '/catalog/' + state['cid'], 'state needs its exact authored owner and age')
                claim(state['cid'], cid, [cid, age, state['cid']])
        if cid in props:
            declared = row.get('modes', [])
            require(isinstance(declared, list), 'CATALOG_MODE_INVALID', '/catalog/' + cid, 'authored mode list required')
            for mode in declared:
                require(isinstance(mode, str) and mode.startswith('mode_'), 'CATALOG_MODE_INVALID', '/catalog/' + cid,
                        'a prop mode must identify a canonical mode record')
                claim(mode, cid, [cid, mode])
            for mode, fields in rows.items():
                if mode.startswith('mode_') and _mode_owner(mode, fields, props) == cid:
                    claim(mode, cid, [cid, mode])
    for cid in ages.keys() | states.keys() | {cid for cid in rows if cid.startswith('mode_')}:
        require(cid in owned, 'CATALOG_OWNER_MISSING', '/catalog/' + cid, 'variant needs one exact authored owner')
        owner_prefixes = ('cast_', 'age_') if cid in states else ('cast_',) if cid in ages else ('prop_',)
        for edge in rows[cid].get('edges', []):
            require(isinstance(edge, dict), 'CATALOG_EDGE_INVALID', '/catalog/' + cid, 'authored relationship must be an object')
            parent = edge.get('to')
            if edge.get('type') == 'belongs_to' and isinstance(parent, str) and parent.startswith(owner_prefixes):
                require(parent in compositions[owned[cid]][cid], 'CATALOG_OWNER_AMBIGUOUS', '/catalog/' + cid,
                        'declared composition contradicts an authored ownership relationship')

    entries, names = [], {}
    for cid, node in by_id.items():
        prefix = 'state_trigger' if cid.startswith('state_trigger_') else cid.partition('_')[0]
        if prefix not in KINDS:
            continue
        fields = node.fields
        name = fields.get('name') or fields.get('label') or cid
        require(isinstance(name, str) and bool(name.strip()), 'CATALOG_NAME_INVALID', '/catalog/' + cid, 'canonical display name must be text')
        names[cid] = name
        variants = {cid: [cid], **compositions.get(cid, {})}
        if prefix == 'subloc':
            parents = {parent for parent, row in rows.items() if parent.startswith('loc_')
                       and cid in row.get('sub_locations', [])}
            parents.update(edge.get('to') for edge in fields.get('edges', [])
                if isinstance(edge, dict) and edge.get('type') == 'belongs_to')
            parents.update(edge.get('to_cid') for edge in edges
                if edge.get('from_cid') == cid and edge.get('type') == 'belongs_to')
            require(bool(parents), 'CATALOG_OWNER_MISSING', '/catalog/' + cid, 'sublocation must retain its exact authored parent')
            require(len(parents) == 1, 'CATALOG_OWNER_AMBIGUOUS', '/catalog/' + cid, 'sublocation has competing authored parents')
            require(all(parent in by_id and parent.startswith('loc_') for parent in parents),
                    'CATALOG_SOURCE_MISSING', '/catalog/' + cid, 'sublocation parent must resolve to an authored location')
            variants[cid] = [*sorted(parents), cid]
        source_ids = list(dict.fromkeys([cid, *[part for parts in variants.values() for part in parts]]))
        context_ids = [value for value in dict.fromkeys(_explicit_ids(fields)) if value not in source_ids]
        require(set(context_ids) <= set(by_id), 'CATALOG_SOURCE_MISSING', '/catalog/' + cid, 'catalog links must resolve')
        description = json.dumps({'fields': fields, 'body': node.body}, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
        entries.append({'entity_id': cid, 'kind': KINDS[prefix], 'display_name': name,
            'description': description, 'source_ids': source_ids, 'context_ids': context_ids,
            'variants': [{'variant_id': variant, 'component_ids': parts, 'scene_ids': [],
                'lane_ids': [], 'checkpoint_ids': [],
                'identity_locks': [json.dumps({'source_id': part, 'locked': by_id[part].locked}, ensure_ascii=False, sort_keys=True)
                                   for part in parts if by_id[part].locked],
                'availability': 'reference_pending' if KINDS[prefix] in {'cast', 'extra', 'crowd', 'location', 'sublocation', 'prop'} else 'text_only',
                'assets': []} for variant, parts in variants.items()]})
    for cid in owned:
        names[cid] = rows[cid].get('name') or rows[cid].get('label') or cid
        require(isinstance(names[cid], str) and bool(names[cid].strip()), 'CATALOG_NAME_INVALID', '/catalog/' + cid, 'canonical component label must be text')
    revision = runtime['revision_stamp']
    catalog = {'schema_version': '1.0.0', 'project_id': runtime['project_id'],
        'catalog_revision': revision['catalog_revision'], 'story_revision': revision['story_revision'],
        'look_revision': revision['look_revision'], 'entries': entries}
    validate('EntityCatalog', catalog)
    return catalog, names
