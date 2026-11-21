"""Explicit publication of a delivered Chrono replacement; no provider lane.

This operation accepts an already written, exact response. It does not repair
model output, rewrite paid attempts, or infer an answer from partial nodes.
Cloud callers must additionally fence their checkpoint and source receipt.
"""
from __future__ import annotations

import hashlib
import json
from copy import deepcopy


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                    separators=(',', ':')).encode()).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError('Preserved Chrono publication: ' + message)


def publish_for_runner(runner, *, sequence, response_sha256, publication_id, authority_proof):
    """Recompute the real semantic request before the Store publication."""
    from storyatom.waves.spec import AGENTS
    from storyatom.waves.receipt import work_receipt_hash, digest_text
    spec = AGENTS['chrono_agent']
    payload = runner._payload(spec, None, runner._ask(spec, None))
    return publish(runner.store, sequence=sequence, response_sha256=response_sha256,
                   receipt_hash=work_receipt_hash(spec=spec, payload=payload,
                       scope=runner.policy.scope.name, target=None),
                   source_revision=digest_text(runner.grid.render()),
                   publication_id=publication_id, authority_proof=authority_proof)


def publish(store, *, sequence, response_sha256, receipt_hash, source_revision,
            publication_id, authority_proof):
    from storyatom.package.speech_emit import chrono_speech_problems
    from storyatom.waves.receipt import accepted_semantic_artifact
    from storyatom.waves.spec import AGENTS
    from storyatom.store.db import WRITE, _now

    require(isinstance(publication_id, str) and publication_id.strip(), 'publication identity required')
    require(isinstance(authority_proof, dict) and
            all(isinstance(authority_proof.get(k), str) and authority_proof[k]
                for k in ('checkpoint_sha256', 'source_repair_receipt', 'build_revision', 'story_atom_pin')),
            'checkpoint, source receipt, build and pin proof required')
    require(all(isinstance(v, str) and len(v) == 64 and all(c in '0123456789abcdef' for c in v)
                for v in (response_sha256, receipt_hash, source_revision, authority_proof['checkpoint_sha256'])),
            'exact SHA256 identities required')
    with store._lock, store._conn:
        cur = store._conn.cursor()
        require(not store._conn.in_transaction, 'publication requires its own transaction')
        cur.execute('BEGIN IMMEDIATE')
        call = cur.execute('SELECT * FROM authoring_calls WHERE project=? AND sequence=?',
                           (store.project, sequence)).fetchone()
        require(call is not None, 'paid delivery absent')
        require(call['agent'] == 'chrono_agent' and call['wave'] == '3' and not call['target'],
                'whole-graph Chrono delivery required')
        require(call['status'] == 'incomplete' and not call['superseded_by'] and not call['accepted_artifact'],
                'exact unresolved terminal delivery required')
        require(call['receipt_hash'] == receipt_hash == call['dependency_revision'] and
                call['source_revision'] == source_revision, 'semantic dependency identity changed')
        require(hashlib.sha256(call['response_text'].encode()).hexdigest() == response_sha256,
                'response hash mismatch')
        require(json.loads(call['usage_evidence']).get('finish_reason') == 'stop', 'complete provider delivery required')
        require(not cur.execute('SELECT 1 FROM authoring_calls WHERE project=? AND sequence>?',
                                (store.project, sequence)).fetchone(), 'checkpoint advanced after delivery')
        existing = cur.execute('SELECT * FROM authoring_publications WHERE project=? AND sequence=?',
                               (store.project, sequence)).fetchone()
        if existing:
            require(existing['publication_id'] == publication_id and json.loads(existing['proof'])['authority'] == authority_proof,
                    'publication replay identity changed')
            require(existing['accepted_artifact'] == accepted_semantic_artifact(store, AGENTS['chrono_agent'], call['scope'] or None),
                    'published artifact changed')
            return json.loads(existing['proof'])
        history = [tuple(r) for r in cur.execute('SELECT * FROM authoring_calls WHERE project=? ORDER BY sequence', (store.project,))]
        scope = call['scope'] or None
        raw = json.loads(call['response_text'])
        require(isinstance(raw, dict) and 'has_more' not in raw and raw.get('edges') in (None, []), 'complete envelope required')
        nodes = raw.get('nodes')
        require(isinstance(nodes, list) and nodes and all(isinstance(n, dict) and
                isinstance(n.get('cid'), str) and n['cid'].startswith(('chr_', 'lane_')) for n in nodes), 'Chrono-only registry required')
        require(len({n['cid'] for n in nodes}) == len(nodes), 'duplicate response identities')
        counts = {}
        require(not chrono_speech_problems(raw, store, scope=scope, counts=counts), 'response speech ownership invalid')
        current = {n.cid: n for n in store.nodes(scope=scope) if n.cid.startswith(('chr_', 'lane_'))}
        expected_edges = []
        for item in nodes:
            fields = deepcopy(item)
            participants, dialogue = fields.get('participants', []), fields.get('dialogue', [])
            require(isinstance(participants, list) and all(isinstance(x, str) for x in participants), 'invalid participants')
            if item['cid'].startswith('chr_'):
                fields['edges'] = [{'to': x, 'type': 'delivers'} for x in dialogue] + [
                    {'to': x, 'type': 'participates_in'} for x in participants if not x.startswith('mode_')]
            node = current.get(item['cid'])
            require(node is not None and node.run == call['run'] and node.authored_by == 'chrono_agent'
                    and not node.locked and not node.stale and node.fields == fields,
                    'current node differs from exact delivered response: ' + item['cid'])
            require(node.body == (item.get('body') if isinstance(item.get('body'), str) else ''), 'body differs from delivery')
            expected_edges.extend((item['cid'], edge['to'], edge['type']) for edge in fields.get('edges', []))
        extras = [n for cid, n in current.items() if cid not in {v['cid'] for v in nodes}]
        require(all(n.authored_by == 'chrono_agent' and n.run != call['run'] and not n.locked for n in extras),
                'obsolete tail has an owner edit or ambiguous provenance')
        changed, dependent_agents = set(AGENTS['chrono_agent'].namespaces), set()
        while True:
            added = {s.name for s in AGENTS.values() if float(s.wave) > 3
                     and changed.intersection(s.load_bearing)} - dependent_agents
            if not added:
                break
            dependent_agents.update(added)
            for name in added:
                changed.update(AGENTS[name].namespaces)
        edges = [dict(r) for r in cur.execute('SELECT * FROM edges WHERE project=? AND is_current=1', (store.project,))
                 if r['from_cid'] in current]
        require(all(e['authored_by'] == 'chrono_agent' for e in edges), 'foreign relationship requires review')
        delivered = [e for e in edges if e['run'] == call['run']]
        require(sorted((e['from_cid'], e['to_cid'], e['type']) for e in delivered) == sorted(expected_edges)
                and all(not e['evidence'] and e['span_from'] is None and e['span_to'] is None for e in delivered),
                'delivered relationship set differs from response')
        retired_edges = [e for e in edges if e['run'] != call['run']]
        for node in extras:
            cur.execute('UPDATE nodes SET is_current=0 WHERE guid=?', (node.guid,))
            store._patch(cur, node.cid, 'is_current', True, False, author='store:chrono_publication',
                         run=publication_id, kind=WRITE, at=_now())
        for edge in retired_edges:
            cur.execute('UPDATE edges SET is_current=0 WHERE id=?', (edge['id'],))
        invalidated_nodes = []
        for node in store.nodes():
            if node.scope not in (None, scope) or node.authored_by not in dependent_agents:
                continue
            invalidated_nodes.append(node.cid)
            cur.execute('UPDATE nodes SET stale=1, stale_reason=? WHERE guid=?',
                        ('Chrono authority replaced by ' + publication_id, node.guid))
            store._patch(cur, node.cid, 'stale', node.stale, True, author='store:chrono_publication',
                         run=publication_id, kind=WRITE, at=_now())
        effective = {'nodes': [n.fields for n in store.nodes(scope=scope, prefix='chr_')]}
        require(not chrono_speech_problems(effective, store, scope=scope), 'effective graph speech ownership invalid')
        artifact = accepted_semantic_artifact(store, AGENTS['chrono_agent'], scope)
        proof = {'format': 'storyatom.chrono_publication/v1', 'publication_id': publication_id,
                 'sequence': sequence, 'response_sha256': response_sha256, 'receipt_hash': receipt_hash,
                 'source_revision': source_revision, 'authority': authority_proof,
                 'accepted_artifact': artifact, 'paid_history_sha256': digest(history),
                 'retired_nodes': [n.cid for n in extras], 'retired_edges': retired_edges,
                 'invalidated_agents': sorted(dependent_agents), 'invalidated_nodes': invalidated_nodes,
                 'ownership': counts, 'total_chr': sum(n['cid'].startswith('chr_') for n in nodes), 'provider_submissions': 0}
        cur.execute('INSERT INTO authoring_publications(project,sequence,publication_id,accepted_artifact,proof) VALUES (?,?,?,?,?)',
                    (store.project, sequence, publication_id, artifact, json.dumps(proof, ensure_ascii=False)))
        require(history == [tuple(r) for r in cur.execute('SELECT * FROM authoring_calls WHERE project=? ORDER BY sequence',
                                                        (store.project,))], 'paid history changed')
        return proof
