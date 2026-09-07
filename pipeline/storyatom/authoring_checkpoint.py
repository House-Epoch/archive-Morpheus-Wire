"""Read exact stage-three completion from a hydrated vendor checkpoint."""
from pathlib import Path
import sqlite3


def stage3_authorship_complete(sandbox: Path, scope: str) -> bool:
    """Never infer a complete fan-out from the presence of a single output.

    Legacy stores without an execution ledger cannot establish this recovery
    shortcut. SQLite here is the vendor's disposable, cloud-hydrated checkpoint.
    """
    plans = {
        'comic': ('page_agent', 'panel_agent', 'page_'),
        'feature-length': ('scene_agent', 'beat_agent', 'scene_'),
        'trailer': ('cuts_agent', None, 'cut_'),
    }
    if scope not in plans:
        return False
    path = sandbox/'store.db'
    if not path.is_file():
        return False
    with path.open('rb') as stream:
        if stream.read(16) != b'SQLite format 3\x00':
            return False
    first, second, prefix = plans[scope]
    con = sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True)
    con.row_factory = sqlite3.Row
    try:
        if not con.execute("select 1 from sqlite_master where type='table' and name='authoring_calls'").fetchone():
            return False
        rows = con.execute('''select c.* from authoring_calls c
            where c.project=? and c.scope in ('',?) and c.sequence=(
              select max(n.sequence) from authoring_calls n where n.project=c.project
                and n.agent=c.agent and n.scope=c.scope and n.target=c.target)''',
            (sandbox.name,scope)).fetchall()
        if not rows or any(row['status'] != 'complete' for row in rows):
            return False
        if con.execute('''select 1 from nodes where project=? and is_current=1
            and (scope is null or scope=?) and stale<>0 limit 1''',(sandbox.name,scope)).fetchone():
            return False
        containers = {row['cid'] for row in con.execute('''select cid from nodes
            where project=? and scope=? and is_current=1 and authored_by=?''',
            (sandbox.name,scope,first)) if row['cid'].startswith(prefix)}
        if not containers:
            return False
        main = [row for row in rows if row['agent']==first and row['scope']==scope]
        if len(main)!=1 or main[0]['target']!='':
            return False
        if second:
            calls = [row for row in rows if row['agent']==second and row['scope']==scope]
            if {row['target'] for row in calls} != containers:
                return False
        return True
    finally:
        con.close()
