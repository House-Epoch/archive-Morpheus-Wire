import { reserveQualificationCredits } from '../policy/index.mjs';
import { withDecryptedConnectionSecret } from '../security/byo-vault.mjs';

export function createVaultCredentialResolver({ sql, masterKey }) {
  if (!sql || !masterKey) {
    throw new Error('A SQL connection and vault key are required');
  }
  return ({ ownerAuthId, provider }, useCredential) => sql.begin(async (tx) => {
    await tx.unsafe('SET LOCAL ROLE role_studio_app');
    const claims = JSON.stringify({ sub: String(ownerAuthId), role: 'authenticated' });
    await tx`SELECT set_config('request.jwt.claims', ${claims}, true)`;
    return withDecryptedConnectionSecret(tx, { ownerAuthId, provider, masterKey }, useCredential);
  });
}

export function createRuntimeTestCreditGuard(sql) {
  if (!sql) throw new Error('A SQL connection is required for the qualification credit guard');
  return {
    reserveCredits({ guardId, projectId, ownerAuthId, credits }) {
      return reserveQualificationCredits(sql, {
        guardId,
        projectId,
        ownerAuthId,
        requestedCredits: credits,
      });
    },
  };
}
