"""Read Story Atom outline and scripts packets without rewriting them.

Story Atom writes ``graph/outline_package.json`` after wave 3.5 and
``graph/scripts_package.json`` after wave 7. Those packets are the UI contract
for the outline tab/source and the script/frames gate. Morpheus only loads
what is already there.
"""

from __future__ import annotations

import json
import hashlib
import logging
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pipeline.storyatom.v15_graph import find_sandbox_dir

LOGGER = logging.getLogger(__name__)

OUTLINE_FORMAT = "storyatom.outline_package.v1"
SCRIPTS_FORMAT = "storyatom.scripts_package.v1"
OUTLINE_RELPATH = "graph/outline_package.json"
SCRIPTS_RELPATH = "graph/scripts_package.json"


def _text(value: Any) -> str:
    return str(value or "").strip()


@dataclass(frozen=True)
class PresentationPacket:
    """One authored presentation packet Story Atom already wrote."""

    kind: str
    format: str
    wave: str
    path: str
    text: str
    payload: dict[str, Any]

    @property
    def available(self) -> bool:
        return bool(self.format and self.payload)


def _sandbox_graph_file(project_dir: Path | str, relpath: str) -> Path | None:
    sandbox = find_sandbox_dir(project_dir)
    if sandbox is None:
        return None
    path = sandbox / relpath
    try:
        if path.is_file():
            return path
    except OSError:
        return None
    return None


def _load_packet(
    project_dir: Path | str,
    *,
    kind: str,
    relpath: str,
    expected_format: str,
) -> PresentationPacket | None:
    path = _sandbox_graph_file(project_dir, relpath)
    if path is None:
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        LOGGER.warning("storyatom_%s_unreadable path=%s error=%s", kind, path, exc)
        return None
    if not isinstance(payload, dict):
        LOGGER.warning("storyatom_%s_invalid path=%s", kind, path)
        return None
    fmt = _text(payload.get("format"))
    if fmt and fmt != expected_format:
        LOGGER.warning(
            "storyatom_%s_format_unexpected path=%s format=%s expected=%s",
            kind,
            path,
            fmt,
            expected_format,
        )
    return PresentationPacket(
        kind=kind,
        format=fmt or expected_format,
        wave=_text(payload.get("wave")),
        path=path.as_posix(),
        text=str(payload.get("text") or ""),
        payload=payload,
    )


def load_outline_package(project_dir: Path | str) -> PresentationPacket | None:
    """Wave-3.5 outline packet, or None when Story Atom has not written it."""
    return _load_packet(
        project_dir,
        kind="outline",
        relpath=OUTLINE_RELPATH,
        expected_format=OUTLINE_FORMAT,
    )


def load_scripts_package(project_dir: Path | str) -> PresentationPacket | None:
    """Wave-7 scripts/frames packet, or None when Story Atom has not written it."""
    return _load_packet(
        project_dir,
        kind="scripts",
        relpath=SCRIPTS_RELPATH,
        expected_format=SCRIPTS_FORMAT,
    )


def authoring_store_projection(project_dir: Path | str, project_id: str) -> dict[str, Any]:
    """Read the accepted live Store view, including before graph JSON exists."""
    # The SQLite Store is the authoring authority and exists before its first
    # derived graph JSON. Do not use find_sandbox_dir here: it intentionally
    # selects sandboxes with graph projections, which hid live commit receipts
    # during early waves of a long outline.
    project_key = str(project_id or '').strip()
    if not project_key or Path(project_key).name != project_key or project_key in {'.', '..'}:
        return {'commitSequence': 0, 'storeRevision': 0, 'completedCallCount': 0,
                'receipt': None, 'nodes': [], 'edges': [], 'hasStore': False,
                'hasInFlightCall': False, 'hasUnacceptedCall': False,
                'dialogueExtraction': {'sequence': 0, 'state': 'not_started', 'needsAttention': False}}
    store_path = Path(project_dir) / 'story_atom' / project_key / 'store.db'
    if not store_path.is_file():
        return {'commitSequence': 0, 'storeRevision': 0, 'completedCallCount': 0,
                'receipt': None, 'nodes': [], 'edges': [], 'hasStore': False,
                'hasInFlightCall': False, 'hasUnacceptedCall': False,
                'dialogueExtraction': {'sequence': 0, 'state': 'not_started', 'needsAttention': False}}
    connection = None
    try:
        uri = f"file:{store_path.resolve().as_posix()}?mode=ro"
        connection = sqlite3.connect(uri, uri=True, timeout=2.0)
        connection.row_factory = sqlite3.Row
        exists = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='authoring_calls'"
        ).fetchone()
        if not exists:
            return {'commitSequence': 0, 'storeRevision': 0, 'completedCallCount': 0,
                    'receipt': None, 'nodes': [], 'edges': [], 'hasStore': False,
                    'hasInFlightCall': False, 'hasUnacceptedCall': False,
                    'dialogueExtraction': {'sequence': 0, 'state': 'not_started', 'needsAttention': False}}
        columns = {row['name'] for row in connection.execute('PRAGMA table_info(authoring_calls)')}
        active = " AND COALESCE(superseded_by, '') = ''" if 'superseded_by' in columns else ''
        latest = connection.execute(
            "SELECT sequence, run, agent, wave, accepted_artifact FROM authoring_calls "
            "WHERE project=? AND status='complete'" + active + " ORDER BY sequence DESC LIMIT 1",
            (project_id,),
        ).fetchone()
        newest = connection.execute(
            "SELECT sequence, status FROM authoring_calls WHERE project=?" + active + " ORDER BY sequence DESC LIMIT 1",
            (project_id,),
        ).fetchone()
        dialogue_call = connection.execute(
            "SELECT sequence, status FROM authoring_calls WHERE project=? "
            "AND agent='dialogue_agent'" + active + " ORDER BY sequence DESC LIMIT 1",
            (project_id,),
        ).fetchone()
        count = connection.execute(
            "SELECT COUNT(*) FROM authoring_calls WHERE project=? AND status='complete'" + active,
            (project_id,),
        ).fetchone()[0]
        receipt = ({
            'sequence': int(latest['sequence']), 'runId': str(latest['run']),
            'agent': str(latest['agent']), 'wave': str(latest['wave']),
            'acceptedArtifact': str(latest['accepted_artifact'] or ''),
        } if latest else None)
        store_revision = (int(newest['sequence']) * 2 + (0 if newest['status'] == 'started' else 1)) if newest else 0
        accepted_calls = [(row['run'], row['agent']) for row in connection.execute(
            "SELECT run, agent FROM authoring_calls WHERE project=? AND status='complete'" + active,
            (project_id,),
        )]
        nodes: list[dict[str, Any]] = []
        edges: list[dict[str, Any]] = []
        if accepted_calls:
            accepted_clause = ' OR '.join('(run=? AND authored_by=?)' for _ in accepted_calls)
            accepted_params = [value for pair in accepted_calls for value in pair]
            for row in connection.execute(
                f"SELECT cid, type, wave, scope, authored_by, run, fields, body "
                f"FROM nodes WHERE project=? AND is_current=1 AND ({accepted_clause}) ORDER BY cid",
                (project_id, *accepted_params),
            ):
                fields = json.loads(row['fields'] or '{}')
                if not isinstance(fields, dict):
                    continue
                nodes.append({**fields, 'cid': str(row['cid']), 'type': str(row['type']),
                              'wave': str(row['wave']), 'scope': row['scope'],
                              'authored_by': str(row['authored_by']), 'run': str(row['run']),
                              'body': str(row['body'] or '')})
            for row in connection.execute(
                f"SELECT from_cid, to_cid, type, evidence, span_from, span_to, authored_by, run "
                f"FROM edges WHERE project=? AND is_current=1 AND ({accepted_clause}) ORDER BY id",
                (project_id, *accepted_params),
            ):
                edges.append(dict(row))
        dialogue_extraction = ({'sequence': int(dialogue_call['sequence']),
                                'state': str(dialogue_call['status']),
                                'needsAttention': dialogue_call['status'] != 'complete'}
                               if dialogue_call else {'sequence': 0, 'state': 'not_started',
                                                      'needsAttention': False})
        return {'commitSequence': receipt['sequence'] if receipt else 0,
                'storeRevision': store_revision, 'completedCallCount': int(count),
                'receipt': receipt, 'nodes': nodes, 'edges': edges, 'hasStore': True,
                'hasInFlightCall': bool(newest and newest['status'] == 'started'),
                'hasUnacceptedCall': bool(newest and newest['status'] not in {'started', 'complete'}),
                'dialogueExtraction': dialogue_extraction}
    except sqlite3.Error:
        LOGGER.exception('Story Atom commit receipt could not be read from the local Store')
        return {'commitSequence': 0, 'storeRevision': 0, 'completedCallCount': 0,
                'receipt': None, 'nodes': [], 'edges': [], 'hasStore': False,
                'hasInFlightCall': False, 'hasUnacceptedCall': False,
                'dialogueExtraction': {'sequence': 0, 'state': 'unknown', 'needsAttention': True}}
    finally:
        if connection is not None:
            connection.close()


def authoring_commit_receipt(project_dir: Path | str, project_id: str) -> dict[str, Any]:
    """Read the latest validated Story Atom commit receipt from its Store ledger."""
    projection = authoring_store_projection(project_dir, project_id)
    return {key: projection[key] for key in
            ('commitSequence', 'storeRevision', 'completedCallCount', 'receipt')}


def overlay_outline_sockets(
    surface: dict[str, Any],
    packet: PresentationPacket | None,
) -> dict[str, Any]:
    """Fill outline synopsis sockets from the packet when Story Atom wrote them."""
    if packet is None or not packet.payload:
        return surface
    synopsis = next(
        (row for row in (packet.payload.get("synopsis") or []) if isinstance(row, dict)),
        None,
    )
    strings = synopsis.get("strings") if isinstance(synopsis, dict) else {}
    if not isinstance(strings, dict):
        strings = {}
    mapping = {
        "premise": "outline.synopsis.premise",
        "follows": "outline.synopsis.follows",
        "turns_on": "outline.synopsis.turnsOn",
        "changes": "outline.synopsis.changes",
        "costs": "outline.synopsis.costs",
        "ends_on": "outline.synopsis.endsOn",
        "not_this": "outline.synopsis.notThis",
    }
    values = dict(surface.get("values") or {})
    labels = dict(surface.get("labels") or {})
    unresolved = [
        item
        for item in (surface.get("unresolved") or [])
        if item not in mapping.values()
    ]
    filled = False
    for src, dest in mapping.items():
        text = _text(strings.get(src))
        if not text:
            continue
        values[dest] = text
        labels.setdefault(dest, dest.rsplit(".", 1)[-1])
        filled = True
    if not filled:
        return surface
    return {
        **surface,
        "values": values,
        "labels": labels,
        "unresolved": unresolved,
        "ready": True,
        "source": "outline_package",
    }


def packet_snapshot(packet: PresentationPacket | None) -> dict[str, Any] | None:
    """Studio-facing view of one packet. No reconstruction."""
    if packet is None:
        return None
    payload = packet.payload
    return {
        "format": packet.format,
        "wave": packet.wave,
        "path": packet.path,
        "text": packet.text,
        "available": True,
        "synopsis": payload.get("synopsis") if isinstance(payload.get("synopsis"), list) else [],
        "arcs": payload.get("arcs") if isinstance(payload.get("arcs"), list) else [],
        "events": payload.get("events") if isinstance(payload.get("events"), list) else [],
        "containers": payload.get("containers") if isinstance(payload.get("containers"), list) else [],
        "orphans": payload.get("orphans") if isinstance(payload.get("orphans"), list) else [],
        "gaps": _collect_gaps(payload),
    }


def _collect_gaps(payload: dict[str, Any]) -> list[dict[str, Any]]:
    gaps: list[dict[str, Any]] = []
    for event in payload.get("events") or []:
        if isinstance(event, dict):
            gaps.extend(row for row in (event.get("gaps") or []) if isinstance(row, dict))
    for container in payload.get("containers") or []:
        if not isinstance(container, dict):
            continue
        gaps.extend(row for row in (container.get("gaps") or []) if isinstance(row, dict))
        for frame in container.get("frames") or []:
            if isinstance(frame, dict):
                gaps.extend(row for row in (frame.get("gaps") or []) if isinstance(row, dict))
    for frame in payload.get("orphans") or []:
        if isinstance(frame, dict):
            gaps.extend(row for row in (frame.get("gaps") or []) if isinstance(row, dict))
    return gaps


def project_document(*, project_id: str, status: str, nodes: list[dict[str, Any]],
                     outline_surface: dict[str, Any], outline_packet: dict | None,
                     scripts_packet: dict | None, edges: list[dict] | None = None,
                     commit_receipt: dict[str, Any] | None = None,
                     dialogue_extraction: dict[str, Any] | None = None) -> dict[str, Any]:
    """Read-only Project view over existing authored identity and lineage.

    IDs remain project-scoped Story Atom IDs. No text/ordinal matching and no
    writes. Ambiguous delivery units remain visible instead of merging stories.
    Call within the workspace's graph read scope; nodes are flattened by its
    existing StoryAtomGraph adapter.
    """
    index = {str(n['cid']): n for n in nodes if n.get('cid')}
    events: dict[str, dict] = {}
    diagnostics: list[dict] = []
    reported: set[tuple[str, str]] = set()
    active = status in {'generating_assets', 'generating_script'}
    extraction_needs_attention = bool((dialogue_extraction or {}).get('needsAttention'))

    def diagnose(code: str, source: str) -> None:
        if (code, source) not in reported:
            reported.add((code, source))
            diagnostics.append({'code': code, 'sourceId': source})
            LOGGER.warning('%s project_id=%s source_id=%s', code, project_id, source)

    def refs(value: Any) -> list[str]:
        if isinstance(value, str):
            return [value] if value else []
        if isinstance(value, list):
            return [v for item in value for v in refs(item)]
        if isinstance(value, dict):
            return refs(value.get('cid') or value.get('id') or value.get('chr_id'))
        return []

    def add_unique(target: list, additions: list) -> None:
        for item in additions:
            if item and item not in target:
                target.append(item)

    # These are Story Atom identity namespaces, not words in the outline's
    # rehydrated display text. A chr_ participant can name a place or prop.
    entity_buckets = {
        'cast': 'participants', 'xtr': 'participants', 'crd': 'participants',
        'loc': 'locations', 'subloc': 'locations', 'prop': 'props',
    }
    entity_id = re.compile(r'^(cast|xtr|crd|loc|subloc|prop)_[A-Za-z0-9][A-Za-z0-9_-]*$')
    variant_owners: dict[str, set[str]] = {}
    mode_owners: dict[str, set[str]] = {}
    for edge in edges or []:
        if _text(edge.get('type')) != 'belongs_to':
            continue
        source, dest = _text(edge.get('from_cid')), _text(edge.get('to_cid'))
        if (source.startswith(('age_', 'state_')) and source in index
                and dest.startswith('cast_') and dest in index):
            variant_owners.setdefault(source, set()).add(dest)
        if (source.startswith('mode_') and source in index
                and dest.startswith('prop_') and dest in index):
            mode_owners.setdefault(source, set()).add(dest)

    def add_entities(event: dict, value: Any, source: str, *, allow_participants: bool = True) -> None:
        entries = value if isinstance(value, list) else [value]
        for item in entries:
            if isinstance(item, dict):
                # A packet body may name a cast identity separately from its
                # age/state variant. Only that explicit identity is usable.
                bound_cast = _text(item.get('cast_id'))
                cid = bound_cast or _text(item.get('cid') or item.get('id'))
            elif isinstance(item, str):
                cid = item.strip()
                bound_cast = ''
            else:
                cid = ''
                bound_cast = ''
            kind = cid.split('_', 1)[0] if '_' in cid else ''
            declared = _text(item.get('type')) if isinstance(item, dict) and not bound_cast else ''
            packet_kind = _text(item.get('kind')) if isinstance(item, dict) else ''
            if kind in {'age', 'state'} and cid in index:
                owners = variant_owners.get(cid, set())
                declared_kind = packet_kind or declared
                explicit_cast = _text((item.get('strings') or {}).get('cast_id')) if isinstance(item, dict) and isinstance(item.get('strings'), dict) else ''
                if (declared_kind == kind and len(owners) == 1
                        and (not explicit_cast or explicit_cast in owners)):
                    # Age/state rows are canonical variant identities, not
                    # separate participants. Resolve only through the exact
                    # graph belongs_to edge; malformed or ambiguous links
                    # still surface as UNKNOWN_ENTITY_REFERENCE below.
                    owner = next(iter(owners))
                    strings = item.get('strings') if isinstance(item, dict) and isinstance(item.get('strings'), dict) else {}
                    node = index.get(cid, {})
                    label = _text(strings.get('name') or node.get('name') or strings.get('band') or node.get('band') or cid)
                    row = {'castId': owner, 'variantId': cid, 'variantType': kind, 'label': label}
                    if row not in event['characterVariants']:
                        event['characterVariants'].append(row)
                    if allow_participants:
                        add_unique(event['participants'], [owner])
                    continue
            if kind == 'mode' and cid in index:
                owners = mode_owners.get(cid, set())
                if len(owners) == 1:
                    # A mode is a typed operation on a prop, not a separate
                    # project entity. The prop projection comes only from the
                    # canonical graph's exact belongs_to relationship.
                    prop_id = next(iter(owners))
                    add_unique(event['props'], [prop_id])
                    node = index.get(cid, {})
                    label = _text(node.get('name') or cid)
                    row = {'propId': prop_id, 'modeId': cid, 'label': label}
                    if row not in event['propModes']:
                        event['propModes'].append(row)
                    continue
            conflicting_type = declared in (entity_buckets.keys() | {'age', 'state'}) and declared != kind
            destination = entity_buckets.get(kind) if entity_id.fullmatch(cid) and not conflicting_type else None
            if destination:
                if destination != 'participants' or allow_participants:
                    add_unique(event[destination], [cid])
            elif cid or item:
                # age_/state_ are variant tags, and untyped names have no
                # canonical identity. Neither belongs in Characters.
                diagnose('UNKNOWN_ENTITY_REFERENCE', f'{source}:{cid or "untyped"}')

    def ensure(cid: str, title: str = '') -> dict:
        if cid not in events:
            events[cid] = {'id': cid, 'sequence': 0, 'title': title,
                           'dialogue': [], 'action': [], 'participants': [],
                           'locations': [], 'props': [], 'production': [],
                           'characterVariants': [], 'propModes': [],
                           'sourceIds': [cid], 'frameIds': [], 'refining': active,
                           'state': 'partial' if active else 'failed' if status == 'failed' else 'ready',
                           'dialogueState': ('generating' if active else 'missing')}
        elif title and not events[cid]['title']:
            events[cid]['title'] = title
        return events[cid]

    # Chronicle insertion order is the existing outline contract. lane_seq is
    # only local to a lane, never a global display number or identity source.
    authored_participants = {
        cid for cid, node in index.items()
        if cid.startswith('chr_') and 'participants' in node
    }
    for row in (outline_surface.get('values') or {}).get('outline.items') or []:
        cid = _text(row.get('id'))
        if not cid:
            diagnose('UNMATCHED_EVENT_SOURCE', 'outline-without-id')
            continue
        event = ensure(cid, _text(row.get('line')))
        if cid not in authored_participants:
            add_entities(event, row.get('participants') or [], cid + ':outline')
        for pos, line in enumerate(row.get('dialogueLines') or []):
            if _text(line.get('text')):
                event['dialogue'].append({'id': _text(line.get('id')) or f'{cid}:legacy-line:{pos}',
                                          'speaker': _text(line.get('speaker')), 'text': _text(line.get('text'))})
    for row in (outline_packet or {}).get('events') or []:
        cid = _text(row.get('cid') or (row.get('chr') or {}).get('cid'))
        if cid:
            ensure(cid, _text(((row.get('chr') or {}).get('strings') or {}).get('line')))
    for cid, node in index.items():
        if cid.startswith('chr_'):
            event = ensure(cid, _text(node.get('line')))
            if cid in authored_participants:
                add_entities(event, node.get('participants') or [], cid + ':chr')

    lineage_keys = ('canonical_event_id', 'chr_id', 'chr_ids', 'source_event_id',
                    'source_events', 'chr_events', 'evt_id', 'event_id',
                    'beat_id', 'parent_beat_id')
    owners_cache: dict[str, set[str]] = {}
    parents: dict[str, list[str]] = {}
    spoken_owners: dict[str, set[str]] = {}
    for cid, row in index.items():
        if cid.startswith('beat_'):
            for child in refs(row.get('events')):
                parents.setdefault(child, []).append(cid)
        if cid.startswith('chr_'):
            for line in refs(row.get('dialogue')):
                spoken_owners.setdefault(line, set()).add(cid)
    for edge in edges or []:
        source, dest = _text(edge.get('from_cid')), _text(edge.get('to_cid'))
        kind = edge.get('type')
        if kind in {'belongs_to', 'cites', 'depicts'} and not source.startswith(('chr_', 'scene_', 'page_')):
            parents.setdefault(source, []).append(dest)
        elif kind == 'owns' and source.startswith('beat_'):
            parents.setdefault(dest, []).append(source)

    def owners(cid: str, seen: frozenset[str] = frozenset()) -> set[str]:
        if cid in seen:
            return set()
        if cid.startswith('chr_') and cid in events:
            return {cid}
        if cid in owners_cache:
            return owners_cache[cid]
        node = index.get(cid, {})
        found: set[str] = set()
        for tier in [('canonical_event_id',), ('chr_id', 'chr_ids', 'source_event_id'),
                     ('source_events', 'chr_events'), ('evt_id', 'event_id'), ('beat_id', 'parent_beat_id')]:
            pointers = [pointer for key in tier for pointer in refs(node.get(key))]
            if pointers:
                resolved = [owners(pointer, seen | {cid}) for pointer in pointers]
                # A broken explicit owner must not fall through to a broader
                # beat or a lower-priority alias and silently join another event.
                found = set().union(*resolved) if all(resolved) else set()
                break
        # An authored beat owns its evt nodes. Only its explicit source_events
        # can supply lineage; neither the beat name nor its number does.
        if not found and not any(refs(node.get(key)) for key in lineage_keys):
            for parent in parents.get(cid, []):
                found.update(owners(parent, seen | {cid}))
        if not seen:
            owners_cache[cid] = found
        return found

    def target(cid: str, extra: dict | None = None) -> dict:
        fields = {**index.get(cid, {}), **(extra or {})}
        found: set[str] = set()
        for tier in [('canonical_event_id',), ('chr_id', 'chr_ids', 'source_event_id'),
                     ('source_events', 'chr_events'), ('evt_id', 'event_id'), ('beat_id', 'parent_beat_id')]:
            pointers = [pointer for key in tier for pointer in refs(fields.get(key))]
            if pointers:
                resolved = [owners(pointer) for pointer in pointers]
                found = set().union(*resolved) if all(resolved) else set()
                break
        if not found and not any(refs(fields.get(key)) for key in lineage_keys):
            found = set(owners(cid))
        if len(found) == 1:
            event = events[next(iter(found))]
            add_unique(event['sourceIds'], [cid])
            return event
        diagnose('AMBIGUOUS_EVENT_MATCH' if found else 'UNMATCHED_EVENT_SOURCE', cid)
        # Several pictures may name the same unresolved delivery event. Retain
        # that exact identity without creating one fake story event per frame.
        unresolved = _text((extra or {}).get('evt_id') or (extra or {}).get('event_id')) or cid
        event = ensure(unresolved, _text((extra or index.get(cid, {})).get('description')))
        add_unique(event['sourceIds'], [cid])
        return event

    def dialogue(event: dict, row: dict) -> None:
        cid = _text(row.get('cid') or row.get('id'))
        # Legacy packets list spk_ with speaker/delivery but omit its text.
        # The exact referenced graph row remains the authored text authority.
        fields = {**index.get(cid, {}), **(row.get('strings') or row)}
        text = _text(fields.get('text') or fields.get('line') or fields.get('dialogue'))
        if not text:
            if cid:
                diagnose('ORPHAN_DIALOGUE', cid)
            return
        if not cid:
            diagnose('UNMATCHED_EVENT_SOURCE', event['id'] + ':dialogue-without-id')
            # Retain each occurrence; never collapse repeated text.
            cid = f"{event['id']}:unkeyed:{len(event['dialogue'])}"
        replacements = set(refs(fields.get('rewords')))
        event['dialogue'][:] = [line for line in event['dialogue'] if line['id'] not in replacements]
        line = {'id': cid, 'speaker': _text(fields.get('speaker') or fields.get('character')),
                'text': text, 'parenthetical': ', '.join(dict.fromkeys(filter(None, [_text(fields.get('delivery') or fields.get('performance')), _text(fields.get('tone'))])))}
        previous = next((i for i, old in enumerate(event['dialogue']) if old['id'] == cid), None)
        if previous is None:
            event['dialogue'].append(line)
        else:
            event['dialogue'][previous] = line

    def enrich(event: dict, row: dict) -> None:
        for key in ('bodies', 'extras', 'places', 'props'):
            add_entities(event, row.get(key) or [], event['id'] + ':' + key,
                         allow_participants=event['id'] not in authored_participants)
        for line in row.get('dialogue') or []:
            if isinstance(line, dict):
                line_id = _text(line.get('cid') or line.get('id'))
                assigned = owners(line_id) or spoken_owners.get(line_id, set())
                dialogue(events[next(iter(assigned))] if len(assigned) == 1 else event, line)
        for motion in row.get('motion') or []:
            fields = motion.get('strings') or motion
            add_unique(event['action'], [_text(fields.get('description') or fields.get('line') or fields.get('text') or fields.get('action') or fields.get('path'))])

    for row in (outline_packet or {}).get('events') or []:
        cid = _text(row.get('cid') or (row.get('chr') or {}).get('cid'))
        if cid:
            enrich(ensure(cid), row)
    for container in [*((scripts_packet or {}).get('containers') or []),
                      {'frames': (scripts_packet or {}).get('orphans') or []}]:
        for frame in container.get('frames') or []:
            cid = _text(frame.get('cid'))
            if not cid:
                diagnose('ORPHAN_FRAME', 'picture-without-id')
                continue
            fields = (frame.get('picture') or {}).get('strings') or {}
            event = target(cid, fields)
            add_unique(event['frameIds'], [cid])
            add_unique(event['production'], [
                ' \u00b7 '.join(filter(None, [_text(fields.get('shot')), _text(fields.get('angle'))])),
                f"Frame {_text(fields['delivery_order'])}" if fields.get('delivery_order') else '',
            ])
            enrich(event, frame)
            add_unique(event['action'], [_text(fields.get('composition') or fields.get('description') or fields.get('focus'))])
    # Direct graph dialogue covers older packets and early wave data. Native
    # rewords is the only replacement authority; process extracts first.
    delivered_ids = {line['id'] for event in events.values() for line in event['dialogue']}
    line_nodes = [n for n in nodes if str(n.get('cid', '')).startswith(('dlg_', 'spk_', 'dlgx_'))
                  and (n['cid'] in spoken_owners or n['cid'] in delivered_ids
                       or str(n['cid']).startswith('dlgx_') or any(n.get(k) for k in lineage_keys))]
    for node in sorted(line_nodes, key=lambda n: str(n['cid']).startswith('dlgx_')):
        found = owners(str(node['cid']))
        if not found:
            found = spoken_owners.get(str(node['cid']), set())
        if len(found) == 1:
            dialogue(events[next(iter(found))], node)
        elif not any(node['cid'] == line['id'] for event in events.values() for line in event['dialogue']):
            diagnose('AMBIGUOUS_EVENT_MATCH' if found else 'ORPHAN_DIALOGUE', str(node['cid']))

    sequence_seen: set[tuple[str, str]] = set()
    for sequence, event in enumerate(events.values(), 1):
        event['sequence'] = sequence
        event['dialogue'] = list({line['id']: line for line in event['dialogue']}.values())
        if not event['title']:
            event['title'] = f'Moment {sequence}'
        node = index.get(event['id'], {})
        if event['dialogue']:
            event['dialogueState'] = 'ready'
        elif node.get('dialogue_state') == 'not_applicable':
            event['dialogueState'] = 'not_applicable'
        elif extraction_needs_attention:
            # An incomplete source extractor cannot certify a moment as silent,
            # even when Chrono's prior accepted record contains dialogue=[].
            event['dialogueState'] = 'missing'
        elif not active and 'dialogue' in node and node['dialogue'] == []:
            # An explicit empty authored dialogue assignment is a silent
            # moment. An absent field or unresolved pointer is still missing.
            event['dialogueState'] = 'not_applicable'
        elif status == 'complete':
            # Missing is an explicit integrity state, never fake activity.
            diagnose('INVALID_COMPLETE_STATE', event['id'])
        ordinal = (_text(node.get('lane')), _text(node.get('lane_seq')))
        if ordinal[1] and ordinal in sequence_seen:
            diagnose('DUPLICATE_CANONICAL_SEQUENCE', event['id'])
        sequence_seen.add(ordinal)
    graph_revision = hashlib.sha256(json.dumps(
        {'nodes': sorted(nodes, key=lambda row: str(row.get('cid') or '')),
         'edges': sorted(edges or [], key=lambda row: (str(row.get('from_cid') or ''), str(row.get('type') or ''), str(row.get('to_cid') or '')))},
        sort_keys=True, ensure_ascii=False, separators=(',', ':'), default=str,
    ).encode('utf-8')).hexdigest()
    receipt = dict(commit_receipt or {})
    result = {
        'version': 1, 'projectId': project_id, 'events': list(events.values()),
        'diagnostics': diagnostics, 'revision': graph_revision,
        'commitSequence': int(receipt.get('commitSequence') or 0),
        'storeRevision': int(receipt.get('storeRevision') or 0),
        'completedCallCount': int(receipt.get('completedCallCount') or 0),
        'commitReceipt': receipt.get('receipt'),
    }
    if dialogue_extraction is not None:
        result['dialogueExtraction'] = dict(dialogue_extraction)
    return result


__all__ = [
    "OUTLINE_FORMAT",
    "OUTLINE_RELPATH",
    "PresentationPacket",
    "SCRIPTS_FORMAT",
    "SCRIPTS_RELPATH",
    "load_outline_package",
    "load_scripts_package",
    "overlay_outline_sockets",
    "packet_snapshot",
    "project_document",
]
