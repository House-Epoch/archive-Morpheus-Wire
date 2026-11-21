"""Read exact stage-three completion from a hydrated vendor checkpoint."""
from pathlib import Path
import sqlite3
from core.windows_path import path_for_io, path_is_file
from pipeline.storyatom.publication_receipts import effective_calls, publication_frontier

def _active_call(con: sqlite3.Connection) -> str:
    """Old checkpoints have no supersession field; retain all their obligations."""
    columns = {row[1] for row in con.execute('PRAGMA table_info(authoring_calls)')}
    return "COALESCE(c.superseded_by, '') = ''" if 'superseded_by' in columns else '1=1'


# Same set as ``adapter.STAGE1_WAVES``. Keep this copy here so readiness can
# fence outline completion without importing the runner. Later media waves
# must not invalidate a finished outline.
OUTLINE_WAVES: tuple[str, ...] = (
    "1", "2", "2.2", "2.5", "2.7", "3", "3.2", "3.4", "3.5",
)


def incomplete_authoring_frontier(
    sandbox: Path, waves: tuple[str, ...], scope: str | None = None,
    *, freedom: str | None = None,
) -> tuple[str, ...] | None:
    """Recover from the ledger in cloud-hydrated scratch, never file timestamps.

    Reaching an incomplete later wave proves the runner passed earlier wave
    barriers. Any newer incomplete call or stale earlier output moves/invalidates
    that frontier. Legacy checkpoints cannot authorize skipping paid work.
    """
    if not path_is_file(sandbox / 'store.db'):
        return None
    try:
        con = _readonly_checkpoint(sandbox / 'store.db')
        try:
            rows = [(r['wave'],r['status']) for r in effective_calls(con, sandbox.name, scope)]
            failed = {str(wave) for wave, status in rows if status != 'complete'} & set(waves)
            if not failed:
                return None
            first = min(waves.index(wave) for wave in failed)
            prior = set(waves[:first])
            # STRICT never dispatches DLGX. Its empty wave has no paid receipt;
            # requiring one drops a later repair back to the entire outline.
            # Existing failed calls still determine `first` above, and unknown
            # policy or any other missing wave remains fail-closed.
            inactive = {'3.2'} if freedom == 'strict' else set()
            if not prior.issubset({str(wave) for wave, status in rows if status == 'complete'} | inactive):
                return None
            stale = con.execute('''SELECT wave FROM nodes WHERE project=?
                AND is_current=1 AND stale<>0 AND (? IS NULL OR scope IS NULL OR scope=?)''',
                (sandbox.name, scope, scope)).fetchall()
            if any(str(row[0]) in prior for row in stale):
                return None
            return waves[first:]
        finally:
            con.close()
    except sqlite3.DatabaseError:
        return None


def source_repair_frontier(sandbox: Path, waves: tuple[str, ...], scope: str | None = None) -> tuple[str, ...] | None:
    """Resume the exact suffix invalidated by an audited dialogue repair.

    Never use this shortcut to skip an unfinished paid prefix. Older checkpoint
    schemas simply cannot establish this recovery authority.
    """
    if not path_is_file(sandbox/'store.db'):
        return None
    try:
        con = _readonly_checkpoint(sandbox/'store.db')
        try:
            stale = con.execute('''SELECT wave FROM nodes WHERE project=? AND is_current=1
                AND stale<>0 AND stale_reason LIKE 'Dialogue source claim restored;%'
                AND (? IS NULL OR scope IS NULL OR scope=?)''', (sandbox.name, scope, scope)).fetchall()
            affected = {str(row[0]) for row in stale} & set(waves)
            if not affected:
                return None
            first = min(waves.index(wave) for wave in affected)
            calls = [(r['wave'],r['status']) for r in effective_calls(con, sandbox.name, scope)]
            if not calls or any(status != 'complete' for wave,status in calls if wave in waves[:first]):
                return None
            return waves[first:]
        finally:
            con.close()
    except sqlite3.DatabaseError:
        return None


def _readonly_checkpoint(path: Path):
    # Windows hydrated scratch uses the extended-path prefix. It is a filesystem
    # prefix, not a URI authority; sqlite rejects file://%3F/... .
    # SQLite URI parsing treats the Win32 extended prefix as URI syntax. Use a
    # short file URI only when it remains addressable; otherwise open the
    # extended path directly and apply read-only/query-only mode on the handle.
    absolute = path.resolve()
    extended = path_for_io(absolute, force=True)
    raw = str(extended)
    if raw.startswith('\\\\?\\'):
        if not path_is_file(extended):
            raise sqlite3.OperationalError('Story Atom checkpoint is unavailable')
        connection = sqlite3.connect(raw, uri=False)
        connection.execute('PRAGMA query_only=ON')
        return connection
    return sqlite3.connect(absolute.as_uri()+'?mode=ro', uri=True)


def preserved_chrono_frontier(sandbox: Path, waves: tuple[str, ...], scope: str | None):
    if not path_is_file(sandbox/'store.db') or '3' not in waves:
        return None
    with path_for_io(sandbox/'store.db').open('rb') as stream:
        if stream.read(16) != b'SQLite format 3\x00':
            return None  # Non-Store artifacts cannot establish a publication shortcut.
    con = _readonly_checkpoint(sandbox/'store.db')
    try:
        return publication_frontier(con, sandbox.name, scope, waves)
    finally:
        con.close()


def stage3_authorship_complete(sandbox: Path, scope: str) -> bool:
    """Never infer a complete fan-out from the presence of a single output.

    Legacy stores without an execution ledger cannot establish this recovery
    shortcut. SQLite here is the vendor's disposable, cloud-hydrated checkpoint.
    """
    plans = {
        'comic': ('page_agent', 'panel_agent', 'page_'),
        'feature-length': ('scene_agent', 'beat_agent', 'scene_'),
        'short-film': ('scene_agent', 'beat_agent', 'scene_'),
        'full-feature': ('scene_agent', 'beat_agent', 'scene_'),
        'trailer': ('cuts_agent', None, 'cut_'),
    }
    if scope not in plans:
        return False
    path = sandbox/'store.db'
    if not path_is_file(path):
        return False
    with path_for_io(path).open('rb') as stream:
        if stream.read(16) != b'SQLite format 3\x00':
            return False
    first, second, prefix = plans[scope]
    con = _readonly_checkpoint(path)
    con.row_factory = sqlite3.Row
    try:
        if not con.execute("select 1 from sqlite_master where type='table' and name='authoring_calls'").fetchone():
            return False
        rows = effective_calls(con, sandbox.name, scope)
        # Morpheus has zero Viewer obligation (handoff §6 / consumer=morpheus).
        # Unfinished viewer_agent must not poison stage-three recovery or
        # script_tail_resume_ready the way required outline agents still do.
        stage_rows = [
            row for row in rows
            if row['wave'] not in {'6','7','8','9','10','11'}
            and row['agent'] != 'viewer_agent'
        ]
        if not stage_rows or any(row['status'] != 'complete' for row in stage_rows):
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


def later_authorship_started(sandbox: Path, scope: str) -> bool:
    """A later-wave failure does not invalidate complete stage-three authorship."""
    con = _readonly_checkpoint(sandbox/'store.db')
    try:
        return bool(con.execute("SELECT 1 FROM authoring_calls WHERE project=? AND scope=? AND wave IN ('6','7','8','9','10','11') LIMIT 1",
                                (sandbox.name,scope)).fetchone())
    finally:
        con.close()


def has_unfinished_authorship(sandbox: Path, scope: str) -> bool:
    """Current paid-call state outranks the presence of projected image leaves."""
    return bool(unfinished_authorship(sandbox, scope, exclude_agents=frozenset({"viewer_agent"})))


def unfinished_authorship(
    sandbox: Path, scope: str | None, waves: tuple[str, ...] | None = None,
    *, exclude_agents: frozenset[str] = frozenset(),
) -> tuple[str, ...]:
    """Name unfinished latest calls from the cloud-hydrated vendor checkpoint.

    Filter by wave only after selecting the latest call for each owner/target.
    Later media failures must not invalidate a completed outline.
    """
    path = sandbox/'store.db'
    if not path_is_file(path):
        return ()
    with path_for_io(path).open('rb') as stream:
        if stream.read(16) != b'SQLite format 3\x00':
            return ()
    try:
        con = _readonly_checkpoint(path)
    except sqlite3.DatabaseError:
        return ()
    try:
        if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='authoring_calls'").fetchone():
            return ()
        rows = effective_calls(con, sandbox.name, scope)
        return tuple(
            f"{r['agent']}:{r['target'] or 'main'}" for r in rows
            if r['status'] != 'complete'
            and r['agent'] not in exclude_agents
            and (waves is None or str(r['wave']) in waves)
        )
    except sqlite3.DatabaseError:
        return ()
    finally:
        con.close()


def frame_authorship_complete(sandbox: Path, scope: str) -> bool:
    """Require a complete frame-owner result for every current authored scene."""
    if scope != 'feature-length' or not stage3_authorship_complete(sandbox, scope):
        return False
    con = _readonly_checkpoint(sandbox/'store.db')
    con.row_factory = sqlite3.Row
    try:
        scenes = {r['cid'] for r in con.execute("SELECT cid FROM nodes WHERE project=? AND scope=? AND is_current=1 AND authored_by='scene_agent'",
                                                (sandbox.name,scope)) if r['cid'].startswith('scene_')}
        calls = con.execute(f"""SELECT c.* FROM authoring_calls c WHERE {_active_call(con)} AND c.project=? AND c.scope=? AND c.agent='frame_agent'
            AND c.sequence=(SELECT max(n.sequence) FROM authoring_calls n WHERE n.project=c.project AND n.scope=c.scope AND n.agent=c.agent AND n.target=c.target)""",
                            (sandbox.name,scope)).fetchall()
        if not scenes or {r['target'] for r in calls} != scenes or any(r['status']!='complete' for r in calls):
            return False
        pictures = con.execute("SELECT cid,run FROM nodes WHERE project=? AND scope=? AND is_current=1 AND authored_by='frame_agent'",
                               (sandbox.name,scope)).fetchall()
        for call in calls:
            owned = [n for n in pictures if n['cid'].startswith('frame_' + call['target'] + '_')]
            if not owned or any(n['run'] != call['run'] for n in owned):
                return False
        return True
    finally:
        con.close()
