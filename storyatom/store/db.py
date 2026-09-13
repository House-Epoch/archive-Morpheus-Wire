"""The store. SQLite is the source of truth; markdown is a projection of it.

Everything here moves and nothing here judges. `fields` holds the agent's JSON
exactly as it was returned — no key coercion, no filled defaults, no corrected
ids, no dedupe, no sorting of the agent's own lists. If an agent wrote a
malformed cid, this store holds the malformed cid and `query.dangling` reports
it. That is the whole of v1's deleted `normalize.py` replaced by two rules:
write what you were given, and report what does not line up.

Three behaviours in this file are load-bearing far past their size.

**Locked fields survive a re-run.** `write_node` on an existing cid supersedes
it with a new version, and every field named in the superseded version's
`locked[]` is carried forward unchanged, over the top of whatever the re-running
agent wrote for it. The agent is not blocked; it is informed. Without this,
conversational editing is theatre — patch a node, re-run its wave, and the edit
is gone. Nobody edits a document that forgets.

**A lookup follows `cid_history`.** Rename Ren to Wren and every pointer in the
graph still says `cast_ren`, because agents wrote it into forty payloads and
prose bodies before anyone renamed anything. Resolving the old handle is what
stops the assistant's first edit from breaking the graph. Nothing is rewritten
to make that work: the edges still say `cast_ren`, and the read resolves.

**Versions, not overwrites.** A re-run appends; the previous version stays on
the table with `is_current = 0`. Reads follow `is_current`.

**Identity is (project, cid, scope).** One project holds every medium, and a
comic, a trailer and a feature each mint `scene_0001` off their own local
counter. Those are three nodes. Reading them as three versions of one node —
which is what an identity of (project, cid) does — retires the first two, and a
live run lost four feature scenes and every node under them with nothing to say
so. So the versioning path, the uniqueness index and every lookup take the scope
into account, and a lookup that was not told which medium it means **refuses**
rather than picks: see `node`. A scope-independent node keeps `scope = None` and
behaves exactly as it always has.

The one thing this module does that looks like a judgment is `write_node`
resolving through `cid_history`. It is the same rule as locked fields: a human
renamed the node, and a re-running agent that still writes the old handle
supersedes the renamed node rather than forking a second one beside it. Forking
would silently undo the rename *and* bypass the locked carry-forward, which is
the failure the whole module exists to prevent.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
import threading
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from storyatom import canon

__all__ = [
    "ANY_SCOPE",
    "BODY_FIELD",
    "SCHEMA_PATH",
    "AmbiguousScopeError",
    "Edge",
    "LockedFieldError",
    "Node",
    "Patch",
    "Scope",
    "Store",
]

# The one field name the store reserves. `patch_field(cid, "body", …)` writes the
# prose column, which is what makes a human's rewrite of a description lockable
# and therefore survivable across a re-run — the most likely edit anyone makes.
# A "body" key inside an agent's `fields` is still stored verbatim and is never
# touched by this; locking "body" locks the prose.
BODY_FIELD = "body"

SCHEMA_PATH = Path(__file__).with_name("schema.sql")

# patches.kind, from the schema comment. Not enforced — a caller naming a kind
# outside this list gets it recorded, because refusing a write to protect a
# vocabulary is the store deciding what the caller meant.
WRITE = "write"
EDIT = "edit"
LOCK = "lock"
UNLOCK = "unlock"
RENAME = "rename"
STALE = "stale"


class LockedFieldError(RuntimeError):
    """A locked field was written by something other than a human edit."""


class AmbiguousScopeError(RuntimeError):
    """One cid, two media, and nothing said which one was meant.

    Deliberately **not** a `KeyError`. Half the callers in the system wrap a
    lookup in `except KeyError` to mean "no node is declared at that id", and an
    ambiguity swallowed by one of those would be the silent wrong answer this
    whole exception exists to make impossible.
    """


class _AnyScope:
    """"I did not say which medium" — which `None` cannot say.

    `None` is itself an answer: it is the scope-independent node, the one waves
    0-3.5 write and every medium reads. So "unspecified" needs a value of its
    own, or `node(cid)` and `node(cid, scope=None)` would be the same question
    and one of the two answers would be wrong.
    """

    __slots__ = ()

    def __repr__(self) -> str:  # pragma: no cover - debugging affordance
        return "<any scope>"


ANY_SCOPE = _AnyScope()

#: What every scope-taking parameter accepts: a medium, the scope-independent
#: node, or "I have not said".
Scope = str | None | _AnyScope


class _Absent:
    """"The field was not there" — which `None` cannot say.

    An agent may legitimately write `null`, so a patch row distinguishes a field
    that did not exist (SQL NULL) from one whose value was JSON null.
    """

    __slots__ = ()

    def __repr__(self) -> str:  # pragma: no cover - debugging affordance
        return "<absent>"


ABSENT = _Absent()


@dataclass(frozen=True)
class Node:
    guid: str
    cid: str
    type: str
    wave: str
    scope: str | None
    authored_by: str
    run: str
    version: int
    fields: dict
    body: str
    locked: list[str]
    stale: bool
    stale_reason: str
    cid_history: list[str]

    @property
    def handles(self) -> list[str]:
        """Every id this node answers to — the current one first, then history."""
        return [self.cid, *self.cid_history]


@dataclass(frozen=True)
class Edge:
    id: int
    from_cid: str
    to_cid: str
    type: str
    evidence: str
    span_from: int | None
    span_to: int | None
    authored_by: str
    run: str

    @property
    def span(self) -> tuple[int, int] | None:
        if self.span_from is None or self.span_to is None:
            return None
        return (self.span_from, self.span_to)


@dataclass(frozen=True)
class Patch:
    id: int
    node_cid: str
    field: str
    before: Any
    after: Any
    author: str
    kind: str
    run: str
    at: str


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _dumps(value: Any) -> str:
    """JSON, with key order left exactly as the agent wrote it."""
    return json.dumps(value, ensure_ascii=False, sort_keys=False)


def _loads(text: str | None, fallback: Any) -> Any:
    """Decode a stored JSON column, and say so rather than crash if it is not.

    A column this module wrote is always valid JSON. A column a human edited by
    hand may not be, and a store that refuses to open is worse than one that
    reports an empty list for the field nobody could read.
    """
    if text is None or text == "":
        return fallback
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return fallback


def _author(authored_by: str) -> str:
    """`patches.author` reads `agent:<name>` or `human:<id>`.

    An agent name arrives bare from `AgentSpec.name`, so it is qualified here
    rather than at twenty call sites. A string that already carries a qualifier
    is left alone — including one nobody anticipated, since inventing a scheme
    for it would lose what the caller actually said.
    """
    return authored_by if ":" in authored_by else f"agent:{authored_by}"


def _is_human(author: str) -> bool:
    return author.startswith("human:")


class Store:
    """One project's graph. Open it, write to it, close it.

    A single connection guarded by a re-entrant lock, because sixteen agents
    write at once and SQLite serialises writers anyway. WAL is on so a reader
    never blocks the wave that is still running.
    """

    def __init__(self, path: Path, project: str) -> None:
        self.path = Path(path)
        self.project = project
        if str(self.path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._transaction_depth = 0
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA busy_timeout=5000")
        self._ensure_schema()
        self._ensure_authoring_calls()
        with self._conn:
            self._conn.execute('''CREATE TABLE IF NOT EXISTS authoring_publications (
                project TEXT NOT NULL, sequence INTEGER NOT NULL, publication_id TEXT NOT NULL,
                accepted_artifact TEXT NOT NULL, proof TEXT NOT NULL,
                PRIMARY KEY(project, sequence), UNIQUE(project, publication_id))''')
            if 'is_current' not in {r['name'] for r in self._conn.execute('PRAGMA table_info(edges)')}:
                self._conn.execute('ALTER TABLE edges ADD COLUMN is_current INTEGER NOT NULL DEFAULT 1')

    @contextmanager
    def transaction(self):
        """One synchronous accepted batch; nested Store writes cannot commit early."""
        with self._lock:
            outer = self._transaction_depth == 0
            self._transaction_depth += 1
            try:
                if outer:
                    with self._conn:
                        yield
                else:
                    yield
            finally:
                self._transaction_depth -= 1

    def publish_wave_snapshot(self, *, run, wave, scope, artifacts):
        """Execution metadata persisted in the cloud checkpoint, never graph nodes."""
        import hashlib
        value = {'format': 'storyatom.wave_snapshot/v1', 'wave': wave,
                 'scope': scope, 'artifacts': artifacts}
        value['revision'] = hashlib.sha256(json.dumps(value, sort_keys=True,
            separators=(',', ':')).encode()).hexdigest()
        with self.transaction():
            self._conn.execute('''CREATE TABLE IF NOT EXISTS wave_snapshots (
                sequence INTEGER PRIMARY KEY AUTOINCREMENT, project TEXT NOT NULL,
                run TEXT NOT NULL, wave TEXT NOT NULL, scope TEXT, snapshot TEXT NOT NULL)''')
            self._conn.execute('INSERT INTO wave_snapshots(project,run,wave,scope,snapshot) VALUES (?,?,?,?,?)',
                (self.project,run,wave,scope,json.dumps(value,sort_keys=True)))
        return value

    def _ensure_authoring_calls(self) -> None:
        # Execution facts travel inside the authoring checkpoint. Hosted callers
        # must persist this SQLite artifact to Storage before advancing a job.
        # Do not create story nodes or rewrite any historical authored content.
        with self.transaction():
            self._conn.execute("""
                CREATE TABLE IF NOT EXISTS authoring_calls (
                    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                    project TEXT NOT NULL, run TEXT NOT NULL,
                    agent TEXT NOT NULL, wave TEXT NOT NULL,
                    scope TEXT NOT NULL, target TEXT NOT NULL,
                    status TEXT NOT NULL CHECK(status IN
                        ('started', 'complete', 'incomplete', 'unparsed'))
                )
            """)
            self._conn.execute("""
                CREATE INDEX IF NOT EXISTS authoring_calls_identity
                ON authoring_calls(project, scope, agent, target, sequence)
            """)
            columns = {row['name'] for row in self._conn.execute('PRAGMA table_info(authoring_calls)')}
            if 'blocking_problems' not in columns:
                self._conn.execute("ALTER TABLE authoring_calls ADD COLUMN blocking_problems TEXT NOT NULL DEFAULT '[]'")
            if 'receipt_hash' not in columns:
                self._conn.execute("ALTER TABLE authoring_calls ADD COLUMN receipt_hash TEXT NOT NULL DEFAULT ''")
            if 'prefix_hash' not in columns:
                self._conn.execute("ALTER TABLE authoring_calls ADD COLUMN prefix_hash TEXT NOT NULL DEFAULT ''")
            if 'superseded_by' not in columns:
                self._conn.execute("ALTER TABLE authoring_calls ADD COLUMN superseded_by TEXT NOT NULL DEFAULT ''")
            for name, declaration in {
                'source_revision': "TEXT NOT NULL DEFAULT ''",
                'dependency_revision': "TEXT NOT NULL DEFAULT ''",
                'attempt_count': 'INTEGER NOT NULL DEFAULT 0',
                'accepted_artifact': "TEXT NOT NULL DEFAULT ''",
                'actual_cost': 'REAL',
                'reason_for_retry': "TEXT NOT NULL DEFAULT ''",
                'usage_evidence': "TEXT NOT NULL DEFAULT '{}'",
                'response_text': "TEXT NOT NULL DEFAULT ''",
            }.items():
                if name not in columns:
                    self._conn.execute(f'ALTER TABLE authoring_calls ADD COLUMN {name} {declaration}')

    def begin_authoring_call(self, *, run: str, agent: str, wave: str,
                             scope: str | None, target: str | None,
                             receipt_hash: str = '', prefix_hash: str = '',
                             source_revision: str = '', replacement_grant: dict | None = None) -> int:
        from storyatom.contracts.graph_authority import RETIRED_AGENTS
        if agent in RETIRED_AGENTS or replacement_grant is not None:
            from storyatom.contracts import ContractError
            raise ContractError('RETIRED_AUTHORING_CONTRACT', '/agent',
                                'Historical derived-context calls cannot create semantic work')
        with self.transaction():
            from storyatom.llm.submissions import journal_enabled
            journaled = journal_enabled()
            if journaled:
                self._conn.execute('''CREATE TABLE IF NOT EXISTS submission_intents (
                    project TEXT NOT NULL, sequence INTEGER NOT NULL, id TEXT NOT NULL UNIQUE,
                    PRIMARY KEY(project,sequence))''')
                pending = self._conn.execute('''SELECT * FROM authoring_calls WHERE project=?
                    AND agent=? AND scope=? AND (target=? OR ?=1) AND status='started' ORDER BY sequence DESC''',
                    (self.project,agent,scope or '',target or '',int(bool(source_revision)))).fetchall()
                if pending:
                    from storyatom.contracts import ContractError
                    marker = self._conn.execute('SELECT id FROM submission_intents WHERE project=? AND sequence=?',
                        (self.project,pending[0]['sequence'])).fetchone()
                    if (len(pending) == 1 and marker is not None and pending[0]['target'] == (target or '') and pending[0]['receipt_hash'] == receipt_hash
                            and pending[0]['source_revision'] == source_revision):
                        return int(pending[0]['sequence'])
                    raise ContractError('SEMANTIC_OUTCOME_UNKNOWN', f'/agents/{agent}',
                        'Existing submission has no matching recoverable intent; replacement is prohibited')
            attempt, reason = 0, ''
            if source_revision:
                from storyatom.contracts import ContractError
                prior = self._conn.execute('''SELECT * FROM authoring_calls WHERE
                    project=? AND agent=? AND scope=? AND source_revision=?
                    ORDER BY sequence DESC''', (self.project, agent, scope or '', source_revision)).fetchall()
                matching = [row for row in prior if row['dependency_revision'] == receipt_hash]
                attempt = len(matching) + 1
                if any(row['status'] == 'started' for row in prior):
                    raise ContractError('SEMANTIC_OUTCOME_UNKNOWN', f'/agents/{agent}',
                        'A preserved semantic submission has no terminal receipt; reconcile it before replacement')
                if attempt > 3 or len(prior) >= 6:
                    raise ContractError('SEMANTIC_REPAIR_LIMIT', f'/agents/{agent}',
                        'Semantic repair budget exhausted: at most 3 attempts per dependency revision and 6 per source revision')
                reason = ('initial_authoring' if not prior else 'dependencies_changed' if not matching
                          else 'accepted_artifact_changed' if matching[0]['status'] == 'complete'
                          else 'contract_repair')
            cursor = self._conn.execute("""
                INSERT INTO authoring_calls(
                    project, run, agent, wave, scope, target, status, receipt_hash, prefix_hash,
                    source_revision, dependency_revision, attempt_count, reason_for_retry
                )
                VALUES (?, ?, ?, ?, ?, ?, 'started', ?, ?, ?, ?, ?, ?)
            """, (self.project, run, agent, wave, scope or '', target or '',
                  receipt_hash or '', prefix_hash or '', source_revision,
                  receipt_hash if source_revision else '', attempt, reason))
            sequence = int(cursor.lastrowid)
            if journaled:
                from uuid import uuid4
                self._conn.execute('INSERT INTO submission_intents(project,sequence,id) VALUES (?,?,?)',
                                   (self.project,sequence,str(uuid4())))
            return sequence

    def publish_preserved_chrono(self, **request) -> dict:
        """Publish an exact delivered replacement without altering paid history."""
        from storyatom.store.chrono_publication import publish
        return publish(self, **request)

    def record_authoring_delivery(self, sequence: int, *, response_text: str, usage: dict) -> None:
        """Preserve paid bytes before parsing/graph validation can fail."""
        with self.transaction():
            cursor = self._conn.execute("""UPDATE authoring_calls SET response_text=?, usage_evidence=?
                WHERE sequence=? AND project=? AND status='started'""",
                (response_text, json.dumps(usage, ensure_ascii=False), sequence, self.project))
            if cursor.rowcount != 1:
                raise ValueError('Authoring delivery has no active submission receipt')

    def finish_authoring_call(self, sequence: int, *, parsed: bool, has_more: bool,
                              blocking_problems: list[str] | None = None,
                              accepted_artifact: str = '', usage: dict | None = None,
                              response_text: str = '') -> None:
        blockers = list(blocking_problems or [])
        status = 'unparsed' if not parsed else 'incomplete' if has_more or blockers else 'complete'
        evidence = dict(usage or {})
        actual_cost = None
        if evidence.get('provider') in {'openai', 'xai', 'deepseek'}:
            # Use the same meter/pricing calculation as the existing usage
            # ledger, never a reservation or a fabricated zero on missing data.
            from storyatom.usage.calculator import enrich_call_record, ledger_call_from_usage
            try:
                priced = enrich_call_record(**ledger_call_from_usage(evidence))
                evidence['cost_evidence'] = priced
                if priced.get('rates') and (evidence.get('raw') or
                    (evidence.get('input_tokens') is not None and evidence.get('output_tokens') is not None)):
                    actual_cost = priced['total_cost_usd']
            except (ValueError, KeyError, TypeError) as error:
                evidence['cost_reconciliation_required'] = type(error).__name__
        with self.transaction():
            cursor = self._conn.execute("""
                UPDATE authoring_calls SET status = ?, blocking_problems = ?,
                    accepted_artifact = ?, usage_evidence = ?, response_text = ?, actual_cost = ?
                WHERE sequence = ? AND project = ? AND status = 'started'
            """, (status, json.dumps(blockers, ensure_ascii=False),
                  accepted_artifact if status == 'complete' else '',
                  json.dumps(evidence, ensure_ascii=False), response_text, actual_cost, sequence, self.project))
            if cursor.rowcount != 1:
                raise ValueError('Authoring call is absent or already finished')
            if status == 'complete' and accepted_artifact:
                current = self._conn.execute('SELECT * FROM authoring_calls WHERE sequence=?', (sequence,)).fetchone()
                from storyatom.store.legacy_outcome import mapping
                if current['source_revision'] and not current['target'] and mapping(self, sequence) is None:
                    # A complete global artifact replaces historical partition
                    # obligations only after validation, preserving their audit.
                    self._conn.execute('''UPDATE authoring_calls SET superseded_by=?
                        WHERE project=? AND agent=? AND scope=? AND target<>'' AND sequence<?''',
                        (f'global:{sequence}', self.project, current['agent'], current['scope'], sequence))

    def supersede_authoring_call(self, sequence: int, *, replacements: list[str]) -> None:
        """Retire a truncated packet whose split children completed the assignment."""
        label = ",".join(replacements)
        with self.transaction():
            cursor = self._conn.execute("""
                UPDATE authoring_calls SET superseded_by = ?
                WHERE sequence = ? AND project = ?
            """, (label, sequence, self.project))
            if cursor.rowcount != 1:
                raise ValueError('Authoring call is absent')

    def complete_authoring_receipt(self, *, agent: str, scope: str | None,
                                   target: str | None, receipt_hash: str) -> dict | None:
        """Latest complete call for this exact work receipt, or None."""
        if not receipt_hash:
            return None
        with self._lock:
            published = self._published_authoring_receipt(agent=agent, scope=scope, target=target,
                                                         receipt_hash=receipt_hash)
            if published is not None:
                return published
            row = self._conn.execute("""
                SELECT * FROM authoring_calls
                WHERE project = ? AND agent = ? AND scope = ? AND target = ?
                  AND receipt_hash = ? AND status = 'complete' AND superseded_by = ''
                ORDER BY sequence DESC LIMIT 1
            """, (self.project, agent, scope or '', target or '', receipt_hash)).fetchone()
            if row is None:
                return None
            if self._invalidated_by_publication(row):
                return None
            return dict(row, blocking_problems=json.loads(row['blocking_problems']))

    def _invalidated_by_publication(self, call):
        for row in self._conn.execute('''SELECT p.proof,c.scope FROM authoring_publications p
                JOIN authoring_calls c ON c.project=p.project AND c.sequence=p.sequence
                WHERE p.project=? AND p.sequence>?''', (self.project, call['sequence'])):
            if call['scope'] in ('', row['scope']) and call['agent'] in json.loads(row['proof'])['invalidated_agents']:
                return True
        return False

    def _published_authoring_receipt(self, *, agent, scope, target, receipt_hash):
        if agent != 'chrono_agent' or target:
            return None
        row = self._conn.execute('''SELECT c.*, p.accepted_artifact AS publication_artifact
            FROM authoring_calls c JOIN authoring_publications p
            ON p.project=c.project AND p.sequence=c.sequence
            WHERE c.project=? AND c.agent=? AND c.scope=? AND c.target=''
            AND c.receipt_hash=? AND c.superseded_by=''
            AND NOT EXISTS (SELECT 1 FROM authoring_calls n WHERE n.project=c.project
                AND n.agent=c.agent AND n.scope=c.scope AND n.target=c.target AND n.sequence>c.sequence)
            ORDER BY c.sequence DESC LIMIT 1''', (self.project, agent, scope or '', receipt_hash)).fetchone()
        if row is None:
            return None
        from storyatom.waves.receipt import accepted_semantic_artifact
        from storyatom.waves.spec import AGENTS
        if row['publication_artifact'] != accepted_semantic_artifact(self, AGENTS[agent], scope):
            return None
        return dict(row, accepted_artifact=row['publication_artifact'], blocking_problems=[],
                    acceptance_kind='preserved_response_publication')

    def record_authoring_preflight_failure(self, *, run: str, agent: str, wave: str,
                                           scope: str | None, target: str | None,
                                           problem: str) -> int:
        """Persist a blocked subject before any provider submission, atomically.

        This is execution evidence, not an authored model result. It follows
        the same exact-subject supersession and checkpoint rules as failures
        after submission, so manual packaging cannot bypass missing context.
        """
        if not isinstance(problem, str) or not problem.startswith('context_preflight:'):
            raise ValueError('An explicit context preflight failure is required')
        with self.transaction():
            cursor = self._conn.execute("""
                INSERT INTO authoring_calls(project, run, agent, wave, scope, target, status, blocking_problems)
                VALUES (?, ?, ?, ?, ?, ?, 'incomplete', ?)
            """, (self.project, run, agent, wave, scope or '', target or '', json.dumps([problem], ensure_ascii=False)))
            return int(cursor.lastrowid)

    def completed_chrono_sibling_for_recovery(self, *, agent: str, scope: str | None) -> bool:
        """Reuse an independent wave-3 subject only across an unchanged frontier.

        Chrono's siblings do not consume its concurrent output. Any intervening
        upstream authoring or stale input invalidates this narrow recovery proof.
        This is not a general success cache or permission to skip missing calls.
        """
        if agent not in {'relation_agent', 'faction_agent', 'lore_agent'}:
            return False
        with self._lock:
            rows = self._conn.execute('''SELECT c.* FROM authoring_calls c
                WHERE c.project=? AND c.scope IN ('',?) AND c.sequence=(
                    SELECT MAX(n.sequence) FROM authoring_calls n
                    WHERE n.project=c.project AND n.agent=c.agent
                    AND n.scope=c.scope AND n.target=c.target)''',
                (self.project, scope or '')).fetchall()
            failed = [r for r in rows if r['agent']=='chrono_agent' and r['status']!='complete']
            completed = [r for r in rows if r['agent']==agent and r['target']=='' and r['status']=='complete']
            if not failed or not completed:
                return False
            # A sibling's inputs are frozen when that sibling ran, not when a
            # later Chrono attempt failed. Intervening upstream work invalidates
            # the sibling even if it predates the Chrono failure.
            boundary = min(r['sequence'] for r in completed)
            if any(float(r['wave']) < 3 and (r['status']!='complete' or r['sequence'] > boundary) for r in rows):
                return False
            return not self._conn.execute('''SELECT 1 FROM nodes WHERE project=?
                AND is_current=1 AND stale<>0 AND (scope IS NULL OR scope=?)
                AND CAST(wave AS REAL)<=3 LIMIT 1''', (self.project, scope)).fetchone()

    def unfinished_authoring_calls(self, *, scope: str | None = None) -> list[dict]:
        """Latest result for each exact subject, including interrupted calls.

        A scoped package includes shared authorship; another medium's failures
        do not contaminate it. Empty scope means the whole-project export.
        Older checkpoints without this ledger remain explicitly legacy: absence
        is not evidence of source coverage, and this method does not invent it.
        """
        with self._lock:
            from storyatom.contracts.graph_authority import RETIRED_AGENTS
            rows = self._conn.execute("""
                SELECT c.* FROM authoring_calls c
                WHERE c.project = ? AND (? IS NULL OR c.scope IN ('', ?))
                  AND c.sequence = (
                    SELECT max(newer.sequence) FROM authoring_calls newer
                    WHERE newer.project = c.project AND newer.agent = c.agent
                      AND newer.scope = c.scope AND newer.target = c.target
                  )
                  AND COALESCE(c.superseded_by, '') = ''
                ORDER BY c.sequence
            """, (self.project, scope, scope)).fetchall()
            return [dict(row, blocking_problems=(['Chrono publication changed semantic dependencies']
                        if self._invalidated_by_publication(row) else json.loads(row['blocking_problems']))) for row in rows
                    if row['agent'] not in RETIRED_AGENTS
                    if (row['status'] != 'complete' or self._invalidated_by_publication(row))
                    if self._published_authoring_receipt(agent=row['agent'], scope=row['scope'] or None,
                        target=row['target'], receipt_hash=row['receipt_hash']) is None]

    @classmethod
    def open(cls, sandbox: Path, project: str) -> "Store":
        """`<sandbox>/store.db` — contract §11, where `sandbox` is the project's own directory."""
        return cls(Path(sandbox) / "store.db", project)

    # ---- lifecycle ------------------------------------------------------
    # `close` is not in the contract and is not optional: an open SQLite handle
    # on Windows keeps the file locked, so a test that cannot close its store
    # cannot remove its temp directory.

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def __enter__(self) -> "Store":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _ensure_schema(self) -> None:
        existing = self._conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='nodes'"
        ).fetchone()
        if existing is None:
            with self.transaction():
                self._conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
            return
        self._widen_identity_index()

    def _widen_identity_index(self) -> None:
        """Take the scope into the indexes of a store written before identity had it.

        An older store carries `nodes_current` on `(project, cid, version)`. Left
        alone, the first write of a second medium's `scene_0001` would hit that
        index and raise, because both media legitimately hold a version 1.

        **Indexes only.** No row is read, rewritten, merged or unretired. A store
        that already holds one medium's nodes superseded by another's keeps every
        row exactly as it is — `scripts/check_scope_collisions.py` is the thing
        that says what is in there, and un-superseding a node would be this layer
        deciding which medium a person meant. The new index is strictly weaker
        than the old one (one more column), so it cannot fail on data the old one
        already accepted.

        The two additive indexes are ensured on **every** open, not only when the
        unique index is being rebuilt. `_answering` names `nodes_renamed` in an
        `INDEXED BY`, so a store that has half of this migration is a store where
        every read raises `no such index` — and half-migrated is exactly what a
        store opened by an interim version of this code is.
        """
        with self.transaction():
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS nodes_identity"
                " ON nodes(project, cid, ifnull(scope, ''), is_current)"
            )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS nodes_renamed"
                " ON nodes(project, is_current) WHERE cid_history <> '[]'"
            )
        row = self._conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='index' AND name='nodes_current'"
        ).fetchone()
        if row is not None and row["sql"] and "scope" in row["sql"]:
            return
        with self.transaction():
            self._conn.execute("DROP INDEX IF EXISTS nodes_current")
            self._conn.execute(
                "CREATE UNIQUE INDEX nodes_current"
                " ON nodes(project, cid, ifnull(scope, ''), version)"
            )

    # ------------------------------------------------------------------ #
    # Writes
    # ------------------------------------------------------------------ #

    def write_node(
        self,
        *,
        cid: str,
        type: str,
        wave: str,
        authored_by: str,
        run: str,
        fields: dict,
        body: str = "",
        scope: str | None = None,
        tags: dict[str, str] | None = None,
    ) -> str:
        """Write a node, or supersede the one already at this cid **in this scope**.
        Returns its guid.

        A supersede is a new version, not an overwrite: the previous row stays on
        the table with `is_current = 0`, every field named in its `locked[]` is
        carried forward over the top of what the agent just wrote, and a `write`
        patch row records each field that actually changed.

        **What it supersedes is (project, cid, scope).** The comic's `scene_0001`
        and the feature's `scene_0001` are two nodes with two version chains, and
        a re-run of the comic touches neither the feature's node nor the shared
        spine. Reading them as one node with two versions is what silently cost
        the feature its first four scenes; see the module docstring.

        Staleness does not carry forward. A flag that says "this was written
        before its upstream changed" is answered by a version written after it,
        and a flag that can never clear is noise a person learns to ignore.
        """
        with self.transaction():
            cur = self._conn.cursor()
            previous = self._identity_row(cur, cid, scope)
            now = _now()
            author = _author(authored_by)

            if previous is None:
                guid = canon.new_guid()
                cur.execute(
                    "INSERT INTO nodes (guid, cid, project, run, type, wave, scope,"
                    " authored_by, version, is_current, fields, body, locked, stale,"
                    " stale_reason, cid_history, created_at)"
                    " VALUES (?,?,?,?,?,?,?,?,1,1,?,?,'[]',0,'','[]',?)",
                    (guid, cid, self.project, run, type, wave, scope, authored_by,
                     _dumps(fields), body, now),
                )
                for name, value in fields.items():
                    self._patch(cur, cid, name, ABSENT, value, author=author, run=run,
                                kind=WRITE, at=now)
                if body:
                    self._patch(cur, cid, BODY_FIELD, ABSENT, body, author=author,
                                run=run, kind=WRITE, at=now)
                self._write_tags(cur, cid, tags)
                return guid

            stored_cid = previous["cid"]
            guid = previous["guid"]
            locked = list(_loads(previous["locked"], []))
            old_fields = dict(_loads(previous["fields"], {}))

            # The carry-forward. `dict(fields)` first so the agent's own key order
            # survives and the caller's dict is never mutated under it.
            new_fields = dict(fields)
            for name in locked:
                if name == BODY_FIELD:
                    continue
                if name in old_fields:
                    new_fields[name] = old_fields[name]
                # A locked name the previous version did not carry has nothing to
                # carry forward. It stays locked, so the next write of it is
                # still refused, and the agent's value stands until a human sets one.
            new_body = previous["body"] if BODY_FIELD in locked else body

            version = int(previous["version"]) + 1
            # SQLite's primary key will not hold two rows on one guid, and canon
            # §1 says a node's guid never changes — so the living row keeps the
            # guid and the row being archived takes a fresh stamp. Nothing points
            # at a superseded version by guid; everything points at the node.
            cur.execute(
                "UPDATE nodes SET is_current = 0, guid = ? WHERE guid = ?",
                (canon.new_guid(), guid),
            )
            cur.execute(
                "INSERT INTO nodes (guid, cid, project, run, type, wave, scope,"
                " authored_by, version, is_current, fields, body, locked, stale,"
                " stale_reason, cid_history, created_at)"
                " VALUES (?,?,?,?,?,?,?,?,?,1,?,?,?,0,'',?,?)",
                (guid, stored_cid, self.project, run, type, wave, scope, authored_by,
                 version, _dumps(new_fields), new_body, _dumps(locked),
                 previous["cid_history"], now),
            )

            for name in _key_union(old_fields, new_fields):
                before = old_fields.get(name, ABSENT)
                after = new_fields.get(name, ABSENT)
                if _same(before, after):
                    continue
                self._patch(cur, stored_cid, name, before, after, author=author,
                            run=run, kind=WRITE, at=now)
            if new_body != previous["body"]:
                self._patch(cur, stored_cid, BODY_FIELD, previous["body"], new_body,
                            author=author, run=run, kind=WRITE, at=now)
            if previous["stale"]:
                self._patch(cur, stored_cid, "stale", True, False, author=author,
                            run=run, kind=STALE, at=now)
            self._write_tags(cur, stored_cid, tags)
            return guid

    def retire_source_dialogue(self, cid: str, *, expected_fields: dict,
                               authority_proof: dict, run: str) -> None:
        """Apply an explicitly reviewed source-alias retirement without deleting history.

        The caller owns source/grid proof and cloud fencing. Exact field binding
        prevents a stale proposal from retiring a subsequently edited record.
        This operation never creates an accepted semantic/provider receipt.
        """
        if (not isinstance(authority_proof, dict)
                or authority_proof.get('format') != 'storyatom.source_alias_retirement/v1'
                or authority_proof.get('cid') != cid
                or authority_proof.get('reason') not in {'derived_wrapper', 'duplicate_source_alias'}
                or not isinstance(authority_proof.get('canonical_source_sha256'), str)
                or len(authority_proof['canonical_source_sha256']) != 64
                or any(char not in '0123456789abcdef' for char in authority_proof['canonical_source_sha256'])):
            raise ValueError('Reviewed canonical source authority proof required')
        with self.transaction():
            cur = self._conn.cursor()
            row = self._require_row(cur, cid, None)
            if (not cid.startswith('dlg_')
                    or row['authored_by'] not in {'dialogue_agent', 'dialogue_extract_agent'}
                    or json.loads(row['fields']) != expected_fields):
                raise ValueError('Source dialogue retirement differs from reviewed current record')
            if json.loads(row['locked']):
                raise LockedFieldError(f'{cid}: locked dialogue requires an explicit owner revision')
            cur.execute('UPDATE nodes SET is_current=0 WHERE guid=?', (row['guid'],))
            self._patch(cur, cid, 'is_current', True, False, author='store:source_authority',
                        run=run, kind=WRITE, at=_now())
            self._patch(cur, cid, 'source_authority_retirement', ABSENT, authority_proof,
                        author='store:source_authority', run=run, kind=WRITE, at=_now())

    def retire_speech_tag(self, cid: str, *, run: str) -> bool:
        """Retire an obsolete mechanical child while retaining its version and audit."""
        with self.transaction():
            cur = self._conn.cursor()
            row = self._identity_row(cur, cid, None)
            if row is None:
                return False
            if not cid.startswith("spk_") or row["authored_by"] != "speech_tags":
                raise ValueError("Only mechanically authored speech tags may be retired")
            if json.loads(row["locked"]):
                raise LockedFieldError(f"{cid}: locked speech tag requires explicit reconciliation")
            cur.execute("UPDATE nodes SET is_current = 0 WHERE guid = ?", (row["guid"],))
            self._patch(cur, cid, "is_current", True, False, author="store:speech_tags",
                        run=run, kind=WRITE, at=_now())
            return True

    def write_edge(
        self,
        *,
        from_cid: str,
        to_cid: str,
        type: str,
        authored_by: str,
        run: str,
        evidence: str = "",
        span: tuple[int, int] | None = None,
    ) -> None:
        """Record an edge exactly as written, pointing wherever it points.

        Nothing checks that either end exists. An edge at an undeclared entity is
        the single most informative thing in the graph — it is `relation_agent`
        naming somebody `cast_agent` never declared — and `query.dangling`
        surfaces it. Refusing the write would delete the evidence.
        """
        span_from, span_to = (None, None) if span is None else (span[0], span[1])
        with self.transaction():
            self._conn.execute(
                "INSERT INTO edges (project, from_cid, to_cid, type, evidence,"
                " span_from, span_to, authored_by, run) VALUES (?,?,?,?,?,?,?,?,?)",
                (self.project, from_cid, to_cid, type, evidence, span_from, span_to,
                 authored_by, run),
            )

    def patch_field(
        self,
        cid: str,
        field: str,
        after: Any,
        *,
        author: str,
        run: str,
        kind: str = EDIT,
        scope: Scope = ANY_SCOPE,
    ) -> None:
        """Write one field of the current version, and leave a patches row.

        A locked field is refused unless this is a human edit. An agent that
        wants the field wants it because it is re-deriving something a person
        already decided, and that is exactly the write the lock exists to stop.

        `scope` picks which medium's node is meant, and is read the same way
        `node` reads it — including the refusal when it was not said and two
        media hold the cid. A wave-7 lens patching `frame_scene_0001_0003` in a
        three-medium project has to say which one, because writing the wrong
        medium's frame is a change nobody would ever see.
        """
        with self.transaction():
            cur = self._conn.cursor()
            row = self._require_row(cur, cid, scope)
            locked = list(_loads(row["locked"], []))
            if field in locked and not (_is_human(author) and kind == EDIT):
                raise LockedFieldError(
                    f"{row['cid']}.{field} is locked by a human edit; "
                    f"{author} may not write it as a {kind}. Read it as given and write around it."
                )
            if field == BODY_FIELD:
                if not isinstance(after, str):
                    raise TypeError(
                        f"{row['cid']}.body is the prose column and takes a string, got {type(after).__name__}"
                    )
                before: Any = row["body"]
                cur.execute("UPDATE nodes SET body = ? WHERE guid = ?", (after, row["guid"]))
            else:
                fields = dict(_loads(row["fields"], {}))
                before = fields.get(field, ABSENT)
                fields[field] = after
                cur.execute("UPDATE nodes SET fields = ? WHERE guid = ?",
                            (_dumps(fields), row["guid"]))
            self._patch(cur, row["cid"], field, before, after, author=author, run=run,
                        kind=kind, at=_now())

    def lock(
        self, cid: str, field: str, *, author: str, run: str, scope: Scope = ANY_SCOPE
    ) -> None:
        """Mark a field human-owned. Every later write of it carries it forward."""
        self._set_lock(cid, field, locked=True, author=author, run=run, scope=scope)

    def unlock(
        self, cid: str, field: str, *, author: str, run: str, scope: Scope = ANY_SCOPE
    ) -> None:
        """Hand a field back to the pipeline. Explicit, and the person's call."""
        self._set_lock(cid, field, locked=False, author=author, run=run, scope=scope)

    def _set_lock(
        self,
        cid: str,
        field: str,
        *,
        locked: bool,
        author: str,
        run: str,
        scope: Scope = ANY_SCOPE,
    ) -> None:
        with self.transaction():
            cur = self._conn.cursor()
            row = self._require_row(cur, cid, scope)
            names = list(_loads(row["locked"], []))
            if locked == (field in names):
                return          # already in that state; a row here would record nothing
            if locked:
                names.append(field)
            else:
                names = [n for n in names if n != field]
            cur.execute("UPDATE nodes SET locked = ? WHERE guid = ?",
                        (_dumps(names), row["guid"]))
            self._patch(cur, row["cid"], field, not locked, locked, author=author,
                        run=run, kind=LOCK if locked else UNLOCK, at=_now())

    def is_locked(self, cid: str, field: str, *, scope: Scope = ANY_SCOPE) -> bool:
        node = self.node(cid, scope=scope)
        return bool(node is not None and field in node.locked)

    def locked_fields(self, cid: str, *, scope: Scope = ANY_SCOPE) -> list[str]:
        node = self.node(cid, scope=scope)
        return list(node.locked) if node is not None else []

    def rename(
        self, cid: str, new_name: str, *, author: str, run: str, scope: Scope = ANY_SCOPE
    ) -> str:
        """Re-slug the cid, hold the guid, append the old handle to cid_history.

        Every version of the node moves together, so the history is coherent
        whichever version you read. Nothing else moves: edges keep pointing at the
        old handle and prose keeps saying it, because rewriting an agent's stored
        text is migrating an alias, which this layer does not do. Reads resolve
        through the history instead, which is why the old handle still works.

        The `name` field is not touched. Renaming the handle and rewording the
        node are two different edits, and the SDK makes the second one explicitly.

        **One medium's node moves, not every node wearing the handle.** Both the
        node being renamed and the handle being renamed onto are resolved inside
        the scope, so renaming the comic's `scene_0001` leaves the feature's
        alone, and a name the comic has free is free even where the feature has
        it taken. `tags` is the exception and it is a limit of the schema rather
        than a decision here: that table is keyed on cid with no scope column, so
        two media's tags on one handle are one set and this moves all of them.
        """
        with self.transaction():
            cur = self._conn.cursor()
            row = self._require_row(cur, cid, scope)
            old_cid = row["cid"]
            new_cid = self._reslug(old_cid, new_name)
            if new_cid == old_cid:
                return old_cid
            taken = self._identity_row(cur, new_cid, row["scope"])
            if taken is not None:
                raise ValueError(
                    f"{new_cid} already answers for {taken['cid']} at scope {row['scope']!r}; "
                    f"renaming {old_cid} onto it would merge two nodes. Reported, not repaired."
                )
            history = list(_loads(row["cid_history"], []))
            history.append(old_cid)
            where, params = _scope_clause(row["scope"])
            cur.execute(
                "UPDATE nodes SET cid = ?, cid_history = ? WHERE project = ? AND cid = ?"
                f" AND {where}",
                (new_cid, _dumps(history), self.project, old_cid, *params),
            )
            self._patch(cur, old_cid, "cid", old_cid, new_cid, author=author, run=run,
                        kind=RENAME, at=_now())
            cur.execute("UPDATE tags SET node_cid = ? WHERE project = ? AND node_cid = ?",
                        (new_cid, self.project, old_cid))
            return new_cid

    @staticmethod
    def _reslug(old_cid: str, new_name: str) -> str:
        """The new handle for a renamed node, minted through canon.

        A caller that hands over a whole cid in the node's own namespace is taken
        at its word — `cast_wren` is not a name anybody has, so reading it as one
        and minting `cast_cast_wren` would be a trap rather than a service.
        """
        ns = canon.namespace_for(old_cid)
        if ns is None:
            raise ValueError(f"{old_cid} is in no namespace canon §6 owns, so there is no slug to re-mint")
        if ns.form == canon.ORDINAL or ns.owned_sequence:
            # An owned sequence is the same case one level in: the slug of a
            # `frame_scene_0002_0001` is its place inside `scene_0002`, and a
            # position has no name to re-slug either.
            raise ValueError(
                f"{old_cid} is a position in a sequence and carries no name to re-slug"
            )
        if isinstance(new_name, str) and new_name.startswith(ns.prefix) and not canon.validate(new_name):
            return new_name
        if ns.form == canon.OWNED:
            parsed = canon.parse(old_cid)
            if parsed is None or parsed.owner_cid is None:
                raise ValueError(f"{old_cid} does not read as an owned id, so its owner cannot be held")
            return canon.mint_owned(ns.prefix, parsed.owner_cid, new_name)
        return canon.mint_named(ns.prefix, new_name)

    def flag_stale(
        self,
        notes: Sequence[tuple[str, str]],
        *,
        author: str,
        run: str,
        scope: Scope = ANY_SCOPE,
    ) -> list[str]:
        """Set `stale` on each `(cid, reason)`, in one transaction. Returns the cids flagged.

        The write half of `stale.mark_stale`, which owns the walk that decides
        which cids arrive here. Split because the store owns its rows and nothing
        else should be reaching into a cursor to set two columns.

        Content is untouched — `stale` and `stale_reason`, plus a patches row so
        the flag is as auditable as any other change.

        **A cid held by two media is flagged in both, and that is not the store
        picking one.** `edges` carries no scope column, so the walk that produced
        these notes cannot know which medium a dependent belongs to — it followed
        a pointer written as a bare cid. Given that, flagging every node wearing
        the cid is the conservative report and narrowing to one would be the
        guess: a flag says "this was written before something above it changed"
        and costs a person a second look, where a *missing* flag costs them a
        shipped inconsistency. Nothing here is destructive, which is exactly why
        the refusal that guards `node` does not belong here.

        `scope` narrows which media are flagged where the caller does know:
        unsaid, every scope answering to the cid; a medium, that medium and the
        shared spine; `None`, the shared spine alone.
        """
        flagged: list[str] = []
        with self.transaction():
            cur = self._conn.cursor()
            at = _now()
            for cid, reason in notes:
                rows = _within(self._answering(cur, cid), scope)
                if not rows:
                    # A dependent nothing declares. `query.dangling` reports it;
                    # there is no row to flag and minting one would be a repair.
                    continue
                for row in rows:
                    before = (bool(row["stale"]), row["stale_reason"])
                    cur.execute("UPDATE nodes SET stale = 1, stale_reason = ? WHERE guid = ?",
                                (reason, row["guid"]))
                    self._patch(cur, row["cid"], "stale", before, (True, reason),
                                author=author, run=run, kind=STALE, at=at)
                    if row["cid"] not in flagged:
                        flagged.append(row["cid"])
        return flagged

    def review_stale(self, reviewed: Node, *, author: str, run: str,
                     evidence: str) -> None:
        """Record a review of an exact stale snapshot without rewriting authorship.

        The caller supplies its review evidence; this store enforces that the
        scoped node, content and stale reason still match what was reviewed.
        Original author, paid run, version and locks are retained.
        """
        if not evidence.strip() or not author.strip() or not run.strip():
            raise ValueError("Stale review requires evidence, actor and run")
        with self.transaction():
            current = self.node(reviewed.cid, scope=reviewed.scope)
            if current != reviewed or not reviewed.stale:
                raise ValueError("Reviewed stale snapshot changed")
            cur = self._conn.cursor()
            cur.execute("UPDATE nodes SET stale=0, stale_reason='' WHERE guid=? AND is_current=1",
                        (reviewed.guid,))
            self._patch(cur, reviewed.cid, "stale",
                        (True, reviewed.stale_reason),
                        {"stale": False, "scope": reviewed.scope,
                         "version": reviewed.version, "evidence": evidence},
                        author=author, run=run, kind="stale_review", at=_now())

    # ---- tags -----------------------------------------------------------

    def _write_tags(self, cur: sqlite3.Cursor, cid: str, tags: dict[str, str] | None) -> None:
        """Replace this node's tags, or leave them where none were supplied.

        `None` means the caller said nothing about tags, which is not the same as
        saying it has none — so the rows stand. A dict, empty or not, is the
        node's whole tag set as of this write.
        """
        if tags is None:
            return
        cur.execute("DELETE FROM tags WHERE project = ? AND node_cid = ?", (self.project, cid))
        for namespace, value in tags.items():
            cur.execute(
                "INSERT INTO tags (project, node_cid, namespace, value) VALUES (?,?,?,?)",
                (self.project, cid, namespace, value),
            )

    def tags_for(self, cid: str) -> list[tuple[str, str]]:
        """`(namespace, value)` for one node, in the order written.

        Takes no scope, because `tags` carries none: the table is keyed on cid
        alone, so where two media hold one handle their tags are one set and this
        returns it whole. Reported here rather than split, since inventing an
        owner for a row that never recorded one would be a guess.
        """
        handles = self._handles(cid)
        rows = self._select(
            "SELECT namespace, value FROM tags WHERE project = ? AND node_cid IN "
            + _placeholders(handles) + " ORDER BY rowid",
            (self.project, *handles),
        )
        return [(row["namespace"], row["value"]) for row in rows]

    def cids_with_tag(self, namespace: str, value: str) -> list[str]:
        rows = self._select(
            "SELECT DISTINCT node_cid FROM tags WHERE project = ? AND namespace = ?"
            " AND value = ? ORDER BY node_cid",
            (self.project, namespace, value),
        )
        return [row["node_cid"] for row in rows]

    # ---- the patches table ----------------------------------------------

    def _patch(
        self,
        cur: sqlite3.Cursor,
        node_cid: str,
        field: str,
        before: Any,
        after: Any,
        *,
        author: str,
        run: str,
        kind: str,
        at: str,
    ) -> None:
        cur.execute(
            "INSERT INTO patches (project, node_cid, field, before, after, author,"
            " kind, run, at) VALUES (?,?,?,?,?,?,?,?,?)",
            (self.project, node_cid, field,
             None if before is ABSENT else _dumps(before),
             None if after is ABSENT else _dumps(after),
             author, kind, run, at),
        )

    # ------------------------------------------------------------------ #
    # Reads
    # ------------------------------------------------------------------ #

    def _select(self, sql: str, params: Sequence[Any]) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, tuple(params)).fetchall()

    def _answering(self, cur: sqlite3.Cursor, cid: str) -> list[sqlite3.Row]:
        """Every current row that answers to this handle — at most one per scope.

        The exact cid wins outright **within its own scope**. Only a scope that
        does not currently carry the handle consults `cid_history`, so a handle
        freed by a rename and then minted again resolves to the live node rather
        than to the one that left it — and it does so per medium, because the
        comic re-minting a handle says nothing about whether the feature did.
        """
        found: dict[str | None, sqlite3.Row] = {}
        for row in cur.execute(
            "SELECT * FROM nodes WHERE project = ? AND cid = ? AND is_current = 1",
            (self.project, cid),
        ).fetchall():
            found[row["scope"]] = row
        # instr() is a literal search; LIKE is not, and every cid is full of the
        # underscores LIKE reads as wildcards.
        #
        # `INDEXED BY nodes_renamed`, and `cid_history <> '[]'` spelled out so
        # the partial index is usable at all — SQLite will only take a partial
        # index where the query's own WHERE implies the index's.
        #
        # It is worth forcing rather than leaving to the planner, which prefers
        # `nodes_identity` on `project = ?` and then scans every node in the
        # project. History has to be consulted **per scope** now — the comic
        # re-minting a handle says nothing about whether the feature did — so an
        # exact hit no longer ends the lookup the way it used to, and on a real
        # 2,700-node store that turned every read in the system into a full scan:
        # 6ms a lookup, about a hundred times what it costs through an index.
        candidates = cur.execute(
            "SELECT * FROM nodes INDEXED BY nodes_renamed"
            " WHERE project = ? AND is_current = 1 AND cid_history <> '[]'"
            " AND instr(cid_history, ?) > 0 ORDER BY created_at DESC, guid DESC",
            (self.project, _dumps(cid)),
        ).fetchall()
        for candidate in candidates:
            if candidate["scope"] in found:
                continue
            if cid in _loads(candidate["cid_history"], []):
                found[candidate["scope"]] = candidate
        # Scope-independent first, then the media in a stable order, so a caller
        # that reports the ambiguity prints the same sentence twice running.
        return [found[key] for key in sorted(found, key=lambda s: (s is not None, s or ""))]

    def _identity_row(
        self, cur: sqlite3.Cursor, cid: str, scope: str | None
    ) -> sqlite3.Row | None:
        """The row this write would supersede: an exact (project, cid, scope) match.

        No fallback to the scope-independent node, deliberately. A scoped write of
        a handle a shared node already holds is a second node wearing that id, and
        superseding the shared one would delete a wave-2 entity every other medium
        reads. `query.dangling` is where a duplicate handle gets reported.
        """
        for row in self._answering(cur, cid):
            if row["scope"] == scope:
                return row
        return None

    def _current_row(
        self, cur: sqlite3.Cursor, cid: str, scope: Scope = ANY_SCOPE
    ) -> sqlite3.Row | None:
        """The current version at this handle in this medium. See `node`."""
        rows = self._answering(cur, cid)
        if not rows:
            return None
        if isinstance(scope, _AnyScope):
            if len(rows) > 1:
                raise AmbiguousScopeError(_ambiguous(self.project, cid, rows))
            return rows[0]
        if scope is None:
            return next((row for row in rows if row["scope"] is None), None)
        exact = next((row for row in rows if row["scope"] == scope), None)
        if exact is not None:
            return exact
        # The rule `query.registry` already applies: a scoped read sees its own
        # medium plus the shared spine. Never another medium's — a comic asking
        # for `scene_0001` gets the comic's, or the shared one, or nothing.
        return next((row for row in rows if row["scope"] is None), None)

    def _require_row(
        self, cur: sqlite3.Cursor, cid: str, scope: Scope = ANY_SCOPE
    ) -> sqlite3.Row:
        row = self._current_row(cur, cid, scope)
        if row is None:
            where = "" if isinstance(scope, _AnyScope) else f" at scope {scope!r}"
            raise KeyError(f"no node at {cid}{where} in project {self.project}")
        return row

    def node(self, cid: str, *, scope: Scope = ANY_SCOPE) -> Node | None:
        """The current version at this handle, or None. Follows cid_history.

        **Three questions, not one, because identity is (project, cid, scope).**

        `scope="comic"` — this medium's node, falling back to the scope-independent
        one where the medium declares none. That is the reading `query.registry`
        already applies, and it has to be: waves 0-3.5 write `scope=None` and
        every medium reads them, so a comic asking for `cast_ren` must get her.
        It never returns another medium's node. This is the answer any caller
        inside a run wants, and the run always knows its scope.

        `scope=None` — the scope-independent node and only that. The shared spine,
        asked for by name.

        `scope` unsaid (`ANY_SCOPE`) — resolve across every medium, and **raise
        `AmbiguousScopeError` if more than one holds the handle.** This is the
        decision worth stating: a comic, a trailer and a feature each mint
        `scene_0001` off their own counter, so a bare `node("scene_0001")` in a
        three-medium project has two or three correct answers. Returning the
        first, the newest or the highest-versioned would make "a comic call read
        a feature's scene and nothing said so" a thing that can happen quietly,
        and that failure already cost four scenes and everything under them. It
        does not raise where there is nothing to be ambiguous about — a
        single-medium project, or any handle only one scope holds, answers
        exactly as it always did — so the refusal only ever fires where a guess
        would have been wrong.

        A caller that genuinely wants every reading asks `nodes_at`.
        """
        with self._lock:
            row = self._current_row(self._conn.cursor(), cid, scope)
        return None if row is None else _to_node(row)

    def nodes_at(self, cid: str) -> list[Node]:
        """Every current node answering to this handle — one per scope, or [].

        The plural form of `node`, for a caller that wants to *see* the ambiguity
        rather than be stopped by it: a search that returns a list has somewhere
        to put three scenes, and a report has something to print.
        """
        with self._lock:
            rows = self._answering(self._conn.cursor(), cid)
        return [_to_node(row) for row in rows]

    def scopes_holding(self, cid: str) -> list[str | None]:
        """Which media currently answer to this handle. One entry means no ambiguity."""
        return [node.scope for node in self.nodes_at(cid)]

    def nodes(
        self,
        *,
        type: str | None = None,
        wave: str | None = None,
        scope: str | None = None,
        prefix: str | None = None,
    ) -> list[Node]:
        """Current nodes, filtered on exactly what was asked and nothing else.

        `scope=None` filters nothing. `registry` is the caller that knows a
        scoped run also reads every scope-independent node; a filter that decided
        that for itself would be a filter with an opinion.

        Unfiltered, two media's `scene_0001` both come back — they are two nodes
        and this returns nodes. A caller that keys the result by cid collapses
        them, which is why `projection.project_all` disambiguates its filenames
        and why anything rendering one medium goes through `registry` or
        `ScopedStore`.
        """
        sql = "SELECT * FROM nodes WHERE project = ? AND is_current = 1"
        params: list[Any] = [self.project]
        if type is not None:
            sql += " AND type = ?"
            params.append(type)
        if wave is not None:
            sql += " AND wave = ?"
            params.append(wave)
        if scope is not None:
            sql += " AND scope = ?"
            params.append(scope)
        if prefix is not None:
            # substr rather than LIKE: a prefix is full of underscores and LIKE
            # would read every one of them as "any character".
            sql += " AND substr(cid, 1, ?) = ?"
            params.extend([len(prefix), prefix])
        sql += " ORDER BY cid"
        return [_to_node(row) for row in self._select(sql, params)]

    def edges(self) -> list[Edge]:
        """Every edge in the project, in the order written.

        Not in the contract and needed by it: `dangling` has to see an edge whose
        *source* nobody declared, and no per-node walk can reach one.
        """
        return [_to_edge(row) for row in self._select(
            "SELECT * FROM edges WHERE project = ? AND is_current=1 ORDER BY id", (self.project,)
        )]

    def edges_from(self, cid: str) -> list[Edge]:
        return self._edges_on("from_cid", cid)

    def edges_to(self, cid: str) -> list[Edge]:
        return self._edges_on("to_cid", cid)

    def _edges_on(self, column: str, cid: str) -> list[Edge]:
        """Edges at any handle this node answers to.

        An edge written before a rename still says the old cid, and it is not
        rewritten. Resolving the read is what keeps it attached.
        """
        handles = self._handles(cid)
        rows = self._select(
            f"SELECT * FROM edges WHERE project = ? AND is_current=1 AND {column} IN "
            + _placeholders(handles) + " ORDER BY id",
            (self.project, *handles),
        )
        return [_to_edge(row) for row in rows]

    def patches_for(self, cid: str) -> list[Patch]:
        """The audit trail, including the rows written under an earlier handle."""
        handles = self._handles(cid)
        rows = self._select(
            "SELECT * FROM patches WHERE project = ? AND node_cid IN "
            + _placeholders(handles) + " ORDER BY id",
            (self.project, *handles),
        )
        return [_to_patch(row) for row in rows]

    def all_cids(self) -> set[str]:
        """Every cid a current node declares, in any scope.

        A set of handles, not of nodes: two media's `scene_0001` contribute one
        entry. That is what its readers want — `dangling` asks whether a pointer
        lands anywhere at all, and an id declared in one medium is declared.
        """
        return {row["cid"] for row in self._select(
            "SELECT cid FROM nodes WHERE project = ? AND is_current = 1", (self.project,)
        )}

    def known_handles(self) -> set[str]:
        """Every id that resolves — current cids plus the handles they were renamed from.

        This is the set `dangling` measures against, and it is deliberately wider
        than `all_cids`: a pointer at a handle a rename retired is not dangling,
        it is the reason cid_history exists.
        """
        handles: set[str] = set()
        for row in self._select(
            "SELECT cid, cid_history FROM nodes WHERE project = ? AND is_current = 1",
            (self.project,),
        ):
            handles.add(row["cid"])
            handles.update(_loads(row["cid_history"], []))
        return handles

    def _handles(self, cid: str) -> list[str]:
        """Every id that reaches this handle, across every scope holding it.

        The union rather than one medium's, and it never raises on an ambiguity.
        The three cid-keyed tables — `edges`, `patches`, `tags` — carry no scope
        column, so a row in them is genuinely attached to the handle and not to
        one medium's node. Refusing to answer here would refuse a question the
        data cannot make ambiguous; `node` is where the refusal belongs, because
        that is where a wrong answer is a wrong *node*.
        """
        seen: list[str] = []
        for node in self.nodes_at(cid):
            for handle in node.handles:
                if handle not in seen:
                    seen.append(handle)
        return seen or [cid]


# --------------------------------------------------------------------------- #
# Row -> dataclass
# --------------------------------------------------------------------------- #

def _to_node(row: sqlite3.Row) -> Node:
    return Node(
        guid=row["guid"],
        cid=row["cid"],
        type=row["type"],
        wave=row["wave"],
        scope=row["scope"],
        authored_by=row["authored_by"],
        run=row["run"],
        version=int(row["version"]),
        fields=_loads(row["fields"], {}),
        body=row["body"],
        locked=list(_loads(row["locked"], [])),
        stale=bool(row["stale"]),
        stale_reason=row["stale_reason"],
        cid_history=list(_loads(row["cid_history"], [])),
    )


def _to_edge(row: sqlite3.Row) -> Edge:
    return Edge(
        id=int(row["id"]),
        from_cid=row["from_cid"],
        to_cid=row["to_cid"],
        type=row["type"],
        evidence=row["evidence"],
        span_from=None if row["span_from"] is None else int(row["span_from"]),
        span_to=None if row["span_to"] is None else int(row["span_to"]),
        authored_by=row["authored_by"],
        run=row["run"],
    )


def _to_patch(row: sqlite3.Row) -> Patch:
    return Patch(
        id=int(row["id"]),
        node_cid=row["node_cid"],
        field=row["field"],
        before=_loads(row["before"], None),
        after=_loads(row["after"], None),
        author=row["author"],
        kind=row["kind"],
        run=row["run"],
        at=row["at"],
    )


def _placeholders(values: Sequence[Any]) -> str:
    return "(" + ",".join("?" for _ in values) + ")"


def _within(rows: Sequence[sqlite3.Row], scope: Scope) -> list[sqlite3.Row]:
    """The rows a caller at this scope may act on — every one of them, not the best.

    The reading `query.registry` applies, kept as a filter rather than a
    resolution: a medium sees its own nodes and the shared spine, and a caller
    that said nothing sees everything. Used where acting on all the matches is
    the honest answer — flagging — never where one node has to come back.
    """
    if isinstance(scope, _AnyScope):
        return list(rows)
    if scope is None:
        return [row for row in rows if row["scope"] is None]
    return [row for row in rows if row["scope"] in (scope, None)]


def _scope_clause(scope: str | None) -> tuple[str, tuple[Any, ...]]:
    """A WHERE fragment matching exactly this scope. `NULL = NULL` is not true in
    SQL, so the scope-independent bucket has to be spelled `IS NULL`."""
    return ("scope IS NULL", ()) if scope is None else ("scope = ?", (scope,))


def _ambiguous(project: str, cid: str, rows: Sequence[sqlite3.Row]) -> str:
    """The sentence a refused lookup carries. It names every reading it found.

    Written out rather than "ambiguous cid" because the person reading it has to
    choose, and the choice is between media they can only pick from if they are
    listed.
    """
    held = ", ".join(
        "scope-independent" if row["scope"] is None else repr(row["scope"]) for row in rows
    )
    return (
        f"{cid} is held by {len(rows)} scopes in project {project} — {held} — and this "
        f"lookup did not say which one it meant. Two media minting one cid off their own "
        f"counters are two nodes, not two versions of one, so there is no single answer "
        f"here and picking one would be a comic call silently reading a feature's node. "
        f"Pass `scope=` to say which medium, or `nodes_at({cid!r})` to read all of them."
    )


def _key_union(old: dict, new: dict) -> list[str]:
    """Both key sets, in the order they were written. Never sorted."""
    keys = list(old)
    keys.extend(k for k in new if k not in old)
    return keys


def _same(before: Any, after: Any) -> bool:
    """Whether a field moved, for the purpose of writing a patch row.

    `True == 1` in Python and `0 == False`, and a field that went from `1` to
    `True` did change — the JSON says something different afterwards — so the
    comparison is on the serialised form, which is what the store actually holds.
    """
    if before is ABSENT or after is ABSENT:
        return before is after
    return _dumps(before) == _dumps(after)


def iter_strings(value: Any, path: str = "") -> Iterable[tuple[str, str]]:
    """Every string inside a decoded JSON value, with a dotted path to it.

    Dict keys are walked as well as values: an agent that keys a map by cid —
    `states: {state_ren_dry: …}` — has written a pointer, and a scan that only
    read values would never see it.
    """
    if isinstance(value, str):
        yield (path, value)
    elif isinstance(value, dict):
        for key, item in value.items():
            here = f"{path}.{key}" if path else str(key)
            if isinstance(key, str):
                yield (here, key)
            yield from iter_strings(item, here)
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            yield from iter_strings(item, f"{path}[{index}]")
