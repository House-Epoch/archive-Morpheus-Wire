import { AsyncLocalStorage } from 'node:async_hooks';

const sessions = new AsyncLocalStorage();
export function currentVerifiedPrincipal() { return sessions.getStore()?.principal ?? null; }
export function studioRequestScope(_req, _res, next) { return sessions.run({}, next); }
export function currentStudioPrincipal() {
  const owner=sessions.getStore()?.principal;
  if (!owner) throw Object.assign(new Error('Verified Studio owner required'), {status:401});
  return owner;
}
export function rememberVerifiedPrincipal(principal) {
  const session = sessions.getStore();
  if (!session) return;
  if (session.principal && session.principal !== principal) throw new Error('Studio request identity changed');
  session.principal = principal;
}

export function createWorkspaceViews(sql) {
  const revisions = new WeakMap();
  async function run(fn) {
    const owner = currentStudioPrincipal();
    return sql.begin(async tx => {
      await tx.unsafe('SET LOCAL ROLE role_studio_app');
      await tx`SELECT set_config('request.jwt.claims',${JSON.stringify({sub:owner,role:'authenticated'})},true)`;
      return fn(tx,owner);
    });
  }
  function remember(row) {
    if (!row) return null;
    revisions.set(row.document, row.revision);
    return row.document;
  }
  return {
    async read(id) {
      return run(async (tx,owner) => remember((await tx`SELECT revision,document FROM studio_private.workspace_views
        WHERE owner_auth_id=${owner}::uuid AND project_id=${id}`)[0]));
    },
    async list() {
      return run(async (tx,owner) => (await tx`SELECT revision, document FROM studio_private.workspace_views
        WHERE owner_auth_id=${owner}::uuid ORDER BY document->>'created_at' DESC`).map(remember));
    },
    async save(doc) {
      const expected=revisions.get(doc);
      // The Story owner provides these fields on each read. Persist Studio's preferences and references only.
      const data={...doc};
      if (doc.story) {
        const {entities,characters,locations,props,timePoints,...preferences}=doc.story;
        data.story=preferences;
      }
      return run(async (tx,owner) => {
        const rows=expected===undefined
          ? await tx`INSERT INTO studio_private.workspace_views(owner_auth_id,project_id,document)
              VALUES(${owner}::uuid,${doc.project_id},${tx.json(data)}) ON CONFLICT DO NOTHING RETURNING revision`
          : await tx`UPDATE studio_private.workspace_views SET document=${tx.json(data)}, revision=revision+1
              WHERE owner_auth_id=${owner}::uuid AND project_id=${doc.project_id} AND revision=${expected} RETURNING revision`;
        if (!rows.length) throw Object.assign(new Error('Workspace changed. Reload it before applying this edit.'), {status:409,code:'workspace_revision_conflict'});
        revisions.set(doc,rows[0].revision);
        return doc;
      });
    },
  };
}
