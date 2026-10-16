/**
 * Read-only test oracle for a COMPLETE, single-project database snapshot.
 * Nodes/edges use mwcp_story_nodes / mwcp_story_edges column names.
 * atom_class must be selected via mwcp_atom_class(type), never guessed here.
 * This is NOT the write validator, a graph store, or a replacement classifier.
 */
const ENVELOPE_EDGES = new Map([
  ['depends_on', 'depends_on'], ['relates_to', 'relates_to'], ['during', 'belongs_to'],
]);
const AT_PARTICIPANTS = new Set(['character', 'location', 'prop', 'wardrobe']);
const MAX_POINTER_ENTRIES = 50_000;
const MAX_POINTER_CHARS = 4_000_000;
const key = (...parts) => JSON.stringify(parts);
const object = value => value !== null && typeof value === 'object' && !Array.isArray(value);
const nonempty = value => typeof value === 'string' && value.length > 0;
const vault = node => Number.isInteger(node.fields?.level) && node.fields.level >= 1 && node.fields.level <= 6;

export function auditVaultLinks(snapshot) {
  if (!object(snapshot) || !nonempty(snapshot.project_id)
      || snapshot.complete !== true || snapshot.truncated === true || snapshot.has_more === true
      || !Array.isArray(snapshot.nodes) || !Array.isArray(snapshot.edges)
      || snapshot.total_nodes !== snapshot.nodes.length || snapshot.total_edges !== snapshot.edges.length) {
    throw new TypeError('A complete, untruncated single-project snapshot with exact totals is required.');
  }
  if (snapshot.nodes.length > 10000 || snapshot.edges.length > 50000) {
    throw new RangeError('Verification budget exceeded; no partial success is reported.');
  }
  const issues = [], nodes = new Map(), identities = new Map();
  const incoming = new Map(), outgoing = new Map(), seenEdges = new Set(), expected = new Map();
  // Hand-off revisions differ on whether perspective at[] emits a participation
  // edge. An existing properly pointed edge is allowed, but not required, until
  // the authority is reconciled. All other envelope edges are exact-match.
  const optionalPerspectiveParticipation = new Set();
  let pointerEntries = 0, pointerChars = 0;
  const issue = (code, details = {}) => issues.push({ code, ...details });
  for (const n of snapshot.nodes) {
    if (!object(n) || !nonempty(n.node_id) || !nonempty(n.cid) || !object(n.fields)
        || !(n.scope === null || nonempty(n.scope))) {
      issue('INVALID_NODE_ROW'); continue;
    }
    if (n.project_id !== snapshot.project_id) {
      issue('CROSS_PROJECT_NODE', { node_id: n.node_id }); continue;
    }
    const identity = key(n.cid, n.scope);
    if (nodes.has(n.node_id) || identities.has(identity)) {
      issue('DUPLICATE_NODE_IDENTITY', { node_id: n.node_id, cid: n.cid, scope: n.scope }); continue;
    }
    nodes.set(n.node_id, n); identities.set(identity, n);
    incoming.set(n.node_id, []); outgoing.set(n.node_id, []);
    if (Object.hasOwn(n.fields, 'level') && !vault(n))
      issue('INVALID_VAULT_LEVEL', { node_id: n.node_id, level: n.fields.level });
    if (vault(n) && n.scope !== null) issue('SCOPED_VAULT_NOTE', { node_id: n.node_id });
    if (vault(n) && !nonempty(n.atom_class)) issue('MISSING_ATOM_CLASS', { node_id: n.node_id });
  }

  for (const n of nodes.values()) {
    if (!vault(n)) continue;
    for (const field of ['at', 'during', 'depends_on', 'relates_to']) {
      const pointers = n.fields[field] ?? [];
      if (!Array.isArray(pointers)) {
        issue('INVALID_POINTER_ARRAY', { node_id: n.node_id, field }); continue;
      }
      pointerEntries += pointers.length;
      if (pointerEntries > MAX_POINTER_ENTRIES)
        throw new RangeError('Verification pointer budget exceeded; no partial success is reported.');
      const seen = new Set();
      for (const cid of pointers) {
        if (typeof cid === 'string') {
          pointerChars += cid.length;
          if (pointerChars > MAX_POINTER_CHARS)
            throw new RangeError('Verification pointer budget exceeded; no partial success is reported.');
        }
        if (!nonempty(cid)) { issue('INVALID_POINTER', { node_id: n.node_id, field }); continue; }
        if (seen.has(cid)) issue('DUPLICATE_POINTER', { node_id: n.node_id, field, cid });
        seen.add(cid);
        // Vault ids name shared notes. Never guess another medium's node with the same cid.
        const target = identities.get(key(cid, null));
        if (!target) { issue('UNRESOLVED_POINTER', { node_id: n.node_id, field, cid }); continue; }
        if (field === 'at' && target.atom_class !== 'point')
          issue('AT_TARGET_NOT_POINT', { node_id: n.node_id, cid });
        if (field === 'during' && target.atom_class !== 'span')
          issue('DURING_TARGET_NOT_SPAN', { node_id: n.node_id, cid });
        if (field === 'depends_on') {
          if (!vault(target) || target.fields.level > n.fields.level || (n.fields.level === 6 && target.fields.level === 6))
            issue('INVALID_DEPENDENCY_LEVEL', { node_id: n.node_id, cid });
          if (target.fields.unresolved === true) issue('DEPENDENCY_ON_UNRESOLVED', { node_id: n.node_id, cid });
          if (Array.isArray(n.fields.relates_to) && n.fields.relates_to.includes(cid))
            issue('PEER_IS_DEPENDENCY', { node_id: n.node_id, cid });
        }
        const type = ENVELOPE_EDGES.get(field) ?? (field === 'at' && AT_PARTICIPANTS.has(n.atom_class) ? 'participates_in' : null);
        if (type) expected.set(key(n.node_id, target.node_id, type), { from: n.node_id, to: target.node_id, type });
        if (field === 'at' && n.atom_class === 'perspective' && target.atom_class === 'point')
          optionalPerspectiveParticipation.add(key(n.node_id, target.node_id, 'participates_in'));
      }
    }
  }

  for (const e of snapshot.edges) {
    if (!object(e) || !nonempty(e.from_node_id) || !nonempty(e.to_node_id) || !nonempty(e.type)
        || typeof e.derived !== 'boolean') { issue('INVALID_EDGE_ROW'); continue; }
    if (e.project_id !== snapshot.project_id) { issue('CROSS_PROJECT_EDGE', { edge_id: e.edge_id }); continue; }
    const source = nodes.get(e.from_node_id), target = nodes.get(e.to_node_id);
    if (!source || !target) { issue('DANGLING_EDGE', { edge_id: e.edge_id }); continue; }
    const identity = key(e.from_node_id, e.to_node_id, e.type);
    if (seenEdges.has(identity)) issue('DUPLICATE_EDGE', { edge_id: e.edge_id });
    seenEdges.add(identity);
    outgoing.get(e.from_node_id).push(e); incoming.get(e.to_node_id).push(e);
    if (e.derived && !nodes.has(e.derived_from)) issue('DANGLING_DERIVED_FROM', { edge_id: e.edge_id });
    if (!e.derived && e.derived_from != null) issue('AUTHORED_EDGE_HAS_DERIVED_FROM', { edge_id: e.edge_id });
    if (expected.has(identity)) {
      if (!e.derived || e.derived_from !== e.from_node_id)
        issue('ENVELOPE_EDGE_PROVENANCE', { edge_id: e.edge_id });
    } else if (vault(source) && (ENVELOPE_EDGES.has(e.type) || e.type === 'belongs_to')) {
      issue(e.derived ? 'OBSOLETE_ENVELOPE_EDGE' : 'UNDECLARED_ENVELOPE_EDGE', { edge_id: e.edge_id });
    } else if (optionalPerspectiveParticipation.has(identity)) {
      if (!e.derived || e.derived_from !== e.from_node_id)
        issue('ENVELOPE_EDGE_PROVENANCE', { edge_id: e.edge_id });
    } else if (vault(source) && e.type === 'participates_in') {
      // Catch unsolicited participation on dialogue, world notes, etc. too.
      issue(e.derived ? 'OBSOLETE_ENVELOPE_EDGE' : 'UNDECLARED_ENVELOPE_EDGE', { edge_id: e.edge_id });
    }
  }
  for (const [identity, edge] of expected) {
    if (!seenEdges.has(identity)) issue('MISSING_ENVELOPE_EDGE', edge);
  }

  // Kahn's algorithm avoids recursion depth failures. Backlinks are reads of the
  // same edge, not inserted reverse dependencies. Peer/time cycles are legal here.
  const degree = new Map([...nodes.keys()].map(id => [id, 0]));
  const adjacency = new Map([...nodes.keys()].map(id => [id, []]));
  for (const list of outgoing.values()) for (const e of list) {
    if (e.type === 'depends_on') {
      adjacency.get(e.from_node_id).push(e.to_node_id);
      degree.set(e.to_node_id, degree.get(e.to_node_id) + 1);
    }
  }
  const queue = [...degree.keys()].filter(id => degree.get(id) === 0);
  let visited = 0;
  for (let i = 0; i < queue.length; i++) {
    const id = queue[i]; visited++;
    for (const target of adjacency.get(id)) {
      degree.set(target, degree.get(target) - 1);
      if (degree.get(target) === 0) queue.push(target);
    }
  }
  if (visited !== nodes.size) issue('DEPENDENCY_CYCLE', { blocked_nodes: [...degree.keys()].filter(id => degree.get(id) > 0) });
  return { ok: issues.length === 0, issues, counts: { nodes: nodes.size, edges: seenEdges.size }, incoming, outgoing };
}
