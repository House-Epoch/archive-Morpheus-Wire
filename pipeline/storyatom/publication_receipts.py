"""Read Story Atom's separate publication acceptance from hydrated checkpoints.

The fingerprint is the published `accepted_semantic_artifact` JSON contract:
current owner nodes (cid/scope/fields/body/stale) and owner edges. Paid rows are
never rewritten. This reader does not import the vendor or invoke its runner.
"""
import hashlib
import json
import sqlite3
from pipeline.storyatom.graph_authority import RETIRED_AGENTS


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()


def publications(con, project):
    if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='authoring_publications'").fetchone():
        return []
    cur = con.cursor()
    cur.row_factory = sqlite3.Row
    return [dict(row) for row in cur.execute('''SELECT p.*,c.scope,c.agent,c.receipt_hash,c.source_revision,c.response_text
        FROM authoring_publications p JOIN authoring_calls c ON c.project=p.project AND c.sequence=p.sequence
        WHERE p.project=?''', (project,))]


def valid_publication(con, record):
    try:
        proof = json.loads(record['proof'])
        if not (record['agent'] == 'chrono_agent' and proof['format'] == 'storyatom.chrono_publication/v1'
                and proof['sequence'] == record['sequence'] and proof['publication_id'] == record['publication_id']
                and proof['accepted_artifact'] == record['accepted_artifact']
                and proof['receipt_hash'] == record['receipt_hash'] and proof['source_revision'] == record['source_revision']
                and proof['response_sha256'] == hashlib.sha256(record['response_text'].encode()).hexdigest()):
            return False
        cur = con.cursor()
        cur.row_factory = sqlite3.Row
        nodes = [{'cid': r['cid'], 'scope': r['scope'], 'fields': json.loads(r['fields']), 'body': r['body'], 'stale': bool(r['stale'])}
                 for r in cur.execute('''SELECT * FROM nodes WHERE project=? AND is_current=1 AND authored_by='chrono_agent'
                     AND (scope IS NULL OR scope=?)''', (record['project'], record['scope']))
                 if r['cid'].startswith(('chr_', 'lane_'))]
        edges = [{'from': r['from_cid'], 'to': r['to_cid'], 'type': r['type'], 'evidence': r['evidence'],
                  'span': None if r['span_from'] is None else [r['span_from'], r['span_to']]}
                 for r in cur.execute("SELECT * FROM edges WHERE project=? AND authored_by='chrono_agent' AND is_current=1", (record['project'],))]
        return digest({'nodes': sorted(nodes, key=lambda n: (n['cid'], n['scope'] or '')),
                       'edges': sorted(edges, key=lambda e: json.dumps(e, sort_keys=True))}) == record['accepted_artifact']
    except (KeyError, ValueError, TypeError, sqlite3.DatabaseError):
        return False


def effective_calls(con, project, scope):
    cur = con.cursor()
    cur.row_factory = sqlite3.Row
    columns = {r[1] for r in con.execute('PRAGMA table_info(authoring_calls)')}
    active = "COALESCE(c.superseded_by,'')=''" if 'superseded_by' in columns else '1=1'
    rows = [dict(r) for r in cur.execute(f'''SELECT c.* FROM authoring_calls c WHERE {active}
        AND c.project=? AND (? IS NULL OR c.scope IN ('',?)) AND c.sequence=(
            SELECT MAX(n.sequence) FROM authoring_calls n WHERE n.project=c.project AND n.agent=c.agent
                AND n.scope=c.scope AND n.target=c.target) ORDER BY c.sequence''', (project, scope, scope))]
    for publication in publications(con, project):
        proof = json.loads(publication['proof'])
        valid = valid_publication(con, publication)
        for row in rows:
            if row['sequence'] == publication['sequence'] and valid:
                row['status'] = 'complete'
            elif (row['sequence'] < publication['sequence'] and row['scope'] in ('', publication['scope'])
                  and row['agent'] in proof.get('invalidated_agents', [])):
                row['status'] = 'incomplete'
    return [row for row in rows if row['agent'] not in RETIRED_AGENTS]


def publication_frontier(con, project, scope, waves):
    records = [r for r in publications(con, project) if r['scope'] == scope]
    if not records:
        return None
    if len(records) != 1 or not valid_publication(con, records[0]):
        raise ValueError('Preserved Chrono publication changed; provider retry is prohibited')
    prefix = set(waves[:waves.index('3')+1])
    rows = effective_calls(con, project, scope)
    if any(r['wave'] in prefix and r['status'] != 'complete' for r in rows):
        raise ValueError('Preserved Chrono prefix needs repair; provider retry is prohibited')
    stale = con.execute('''SELECT wave FROM nodes WHERE project=? AND is_current=1 AND stale<>0 AND substr(cid,1,3) <> 'vw_'
        AND (scope IS NULL OR scope=?)''', (project, scope)).fetchall()
    if any(r[0] in prefix for r in stale):
        raise ValueError('Preserved Chrono inputs are stale; provider retry is prohibited')
    return waves[waves.index('3')+1:]
