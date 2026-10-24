// Pure preflight for a host-authored Story Atom identification proposal.
// This is NOT a semantic classifier, a graph writer, or a replacement for the SQL gateway.
// No content is normalized, merged, inferred, or stored here.
export const IDENTIFICATION_KIND = 'morpheus.identification_proposal/v1';
export const PREFLIGHT_KIND = 'morpheus.identification_preflight/v1';

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const CID = /^[A-Za-z0-9][A-Za-z0-9_.:-]{0,159}$/;
const SHA = /^[0-9a-f]{64}$/;
const BASIS = new Set(['extracted', 'inferred', 'authored']);
const MEDIUM = new Set(['full-feature', 'feature-length', 'short-film', 'comic', 'trailer']);

export function preflightIdentificationProposal(input) {
  const diagnostics = [];
  const problem = (code, path, message) => diagnostics.push({ code, path, message });
  if (!input || typeof input !== 'object' || Array.isArray(input))
    return { kind: PREFLIGHT_KIND, ok: false, diagnostics: [{ code: 'INVALID_PROPOSAL', path: '$', message: 'Expected an object.' }] };

  if (input.kind !== IDENTIFICATION_KIND) problem('INVALID_KIND', 'kind', 'Expected ' + IDENTIFICATION_KIND + '.');
  if (typeof input.project_id !== 'string' || !UUID.test(input.project_id))
    problem('INVALID_PROJECT_ID', 'project_id', 'Expected a project UUID.');
  if (!Number.isSafeInteger(input.expected_story_revision) || input.expected_story_revision < 0)
    problem('INVALID_REVISION', 'expected_story_revision', 'Expected the revision read from the project.');
  if (typeof input.idempotency_key !== 'string' || input.idempotency_key.length < 8 || input.idempotency_key.length > 100)
    problem('INVALID_IDEMPOTENCY_KEY', 'idempotency_key', 'Expected 8–100 characters.');

  const sources = new Map();
  if (!Array.isArray(input.sources) || !input.sources.length || input.sources.length > 20)
    problem('INVALID_SOURCES', 'sources', 'Expected 1–20 immutable source snapshots.');
  else input.sources.forEach((s, i) => {
    const path = 'sources[' + i + ']';
    if (!s || typeof s.source_id !== 'string' || !s.source_id || s.source_id.length > 256 ||
        typeof s.sha256 !== 'string' || !SHA.test(s.sha256) ||
        !Number.isSafeInteger(s.rows) || s.rows < 1) {
      problem('INVALID_SOURCE', path, 'Expected source_id, SHA-256 digest and positive grid row count.');
      return;
    }
    if (sources.has(s.source_id)) problem('DUPLICATE_SOURCE', path, 'Source ids must be unique.');
    else sources.set(s.source_id, s);
  });

  const identities = new Set();
  if (!Array.isArray(input.candidates) || !input.candidates.length || input.candidates.length > 100)
    problem('INVALID_CANDIDATES', 'candidates', 'Expected 1–100 candidates.');
  else input.candidates.forEach((c, i) => {
    const p = 'candidates[' + i + ']';
    if (!c || typeof c !== 'object' || Array.isArray(c)) {
      problem('INVALID_CANDIDATE', p, 'Candidate must be an object.'); return;
    }
    if (typeof c.cid !== 'string' || !CID.test(c.cid))
      problem('INVALID_CID', p + '.cid', 'CID must match the existing Story Atom identity grammar.');
    if (typeof c.type !== 'string' || !c.type.trim() || c.type.length > 100)
      problem('INVALID_TYPE', p + '.type', 'Explicit Story Atom type is required; this helper does not guess.');
    if (c.scope !== null && (typeof c.scope !== 'string' || !MEDIUM.has(c.scope)))
      problem('INVALID_SCOPE', p + '.scope', 'Declare null for shared identity or a recognized medium scope.');
    if (typeof c.cid === 'string' && CID.test(c.cid) && (c.scope === null || MEDIUM.has(c.scope))) {
      const key = JSON.stringify([input.project_id, c.cid, c.scope]);
      if (identities.has(key)) problem('DUPLICATE_IDENTITY', p + '.cid', 'A batch cannot claim the same (project,cid,scope) twice.');
      identities.add(key);
    }
    if (!BASIS.has(c.basis)) problem('INVALID_BASIS', p + '.basis', 'Explicit extracted, inferred, or authored basis required.');
    if (!Array.isArray(c.anchors) || !c.anchors.length || c.anchors.length > 16) {
      problem('INVALID_ANCHORS', p + '.anchors', 'Every candidate must cite 1–16 source anchors.');
      return;
    }
    let extentCount = 0, evidenceCount = 0;
    c.anchors.forEach((a, j) => {
      const q = p + '.anchors[' + j + ']';
      if (!a || !['extent', 'evidence'].includes(a.role)) { problem('INVALID_ANCHOR_ROLE', q + '.role', 'Use extent or evidence.'); return; }
      if (a.role === 'extent') extentCount++; else evidenceCount++;
      const source = sources.get(a.source_id);
      if (!source) { problem('UNKNOWN_SOURCE', q + '.source_id', 'Anchor source must appear in immutable sources.'); return; }
      if (a.sha256 !== source.sha256) problem('SOURCE_REVISION_MISMATCH', q + '.sha256', 'Anchor refers to a different source snapshot.');
      const nums = ['start_row', 'start_col', 'end_row', 'end_col'];
      if (nums.some(k => !Number.isSafeInteger(a[k]))) {
        problem('INVALID_SPAN', q, 'Grid coordinates must be integers.'); return;
      }
      const valid = a.start_row >= 1 && a.start_row <= source.rows && a.end_row >= 1 && a.end_row <= source.rows &&
        a.start_col >= 0 && a.start_col < 72 && a.end_col >= 0 && a.end_col < 72 &&
        (a.end_row > a.start_row || (a.end_row === a.start_row && a.end_col >= a.start_col));
      if (!valid) problem('INVALID_SPAN', q, 'Coordinates must be an ordered range within the pinned 72-column source grid.');
    });
    if (c.basis === 'extracted' && !extentCount)
      problem('EXTENT_REQUIRED', p + '.anchors', 'Literal source extraction needs a source extent.');
    if (c.basis === 'inferred' && !evidenceCount)
      problem('EVIDENCE_REQUIRED', p + '.anchors', 'Inferences need evidence, not an invented source extent.');
    if (c.basis === 'authored' && extentCount)
      problem('AUTHORED_EXTENT_FORBIDDEN', p + '.anchors', 'Authored material cannot claim to be a verbatim source extent.');
  });

  // This helper intentionally does not correct names, merge aliases, decide identity,
  // compare SQL revisions, overwrite locked fields, or persist any candidate.
  return {
    kind: PREFLIGHT_KIND,
    ok: diagnostics.length === 0,
    candidates_checked: Array.isArray(input.candidates) ? input.candidates.length : 0,
    diagnostics,
  };
}
