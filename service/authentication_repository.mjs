// SAMO 08/09: product identity is sa_users.id, never an auth.users UUID.
import { randomBytes } from 'node:crypto';
const denied = (code, status) => Object.assign(new Error(code), { code, status });
const userId = value => typeof value === 'string' && /^user_[a-z0-9]+(?:_[a-z0-9]+)*$/.test(value);
export function createAuthenticationRepository({ rpc, verifyCredential, storage, verifyTerms }) {
  if (typeof rpc !== 'function' || typeof verifyCredential !== 'function' || !storage?.readUserBySubject || !storage?.createUser) throw denied('authentication_unavailable', 503);
  return {
    oauth: (action, p) => rpc('sa_oauth', { action, p }),
    context: (hash, resource, scope, project_id) => rpc('sa_token_context', {
      p_hash: hash, p_resource: resource, p_scope: scope ?? null, p_project_id: project_id ?? null,
    }),
    async identity(sessionToken, termsVersion) {
      // verifyCredential is Supabase auth.getUser(jwt), not getSession or decoded claims.
      let result;
      try { result = await verifyCredential(sessionToken); } catch { throw denied('authentication_unavailable', 503); }
      const user = result?.data?.user;
      if (result?.error || !user?.id || !user.email_confirmed_at || user.is_anonymous) throw denied('unauthorized', 401);
      if (termsVersion) {
        if (typeof verifyTerms !== 'function') throw denied('authentication_unavailable', 503);
        if (!await verifyTerms({ auth_subject: user.id, terms_version: termsVersion })) throw denied('terms_required', 403);
      }
      let productUser = await storage.readUserBySubject({ auth_subject: user.id });
      if (!productUser) productUser = await storage.createUser({ user_id: 'user_' + randomBytes(32).toString('hex'), auth_subject: user.id });
      if (!userId(productUser?.id)) throw denied('authentication_unavailable', 503);
      return productUser.id;
    },
    async assertProjectOwner({ owner_user_id, project_id }) {
      if (!userId(owner_user_id) || !/^project_[a-z0-9]+(?:_[a-z0-9]+)*$/.test(project_id || '')) throw denied('project_not_found', 404);
      try {
        const project = await storage.assertProjectOwner({ owner_user_id, project_id });
        if (project?.id !== project_id || project?.owner_user_id !== owner_user_id) throw denied('project_not_found', 404);
        return { owner_user_id, project_id };
      } catch (error) {
        if (['PROJECT_NOT_FOUND', 'FORBIDDEN', 'NOT_FOUND', 'project_not_found', 'not_found'].includes(error?.code || error?.message)) throw denied('project_not_found', 404);
        throw denied('authentication_unavailable', 503);
      }
    },
  };
}
