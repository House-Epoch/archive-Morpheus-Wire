export const ROLES = [
  "member",
  "beta",
  "promoter",
  "it",
  "admin",
  "super_admin",
] as const;

export type Role = (typeof ROLES)[number];

export type Actor = {
  user_id: string;
  account_id: string;
  roles: Role[];
};

export type PermissionDecision =
  | { allowed: true }
  | { allowed: false; code: "denied"; reason: string };

const ADMIN_OPS = new Set([
  "ledger.grant",
]);

export function resolvePermission(args: {
  actor: Actor;
  operation_type: string;
  scope_account_id?: string | undefined;
}): PermissionDecision {
  if (args.scope_account_id && args.actor.account_id !== args.scope_account_id) {
    return {
      allowed: false,
      code: "denied",
      reason: "cross-account access is denied",
    };
  }
  if (ADMIN_OPS.has(args.operation_type)) {
    const privileged = hasPlatformPermission(args.actor.roles, 'admin');
    if (!privileged) {
      return {
        allowed: false,
        code: "denied",
        reason: "privileged operation requires admin",
      };
    }
  }
  if (args.operation_type.startsWith("admin.") && !hasPlatformPermission(args.actor.roles, 'admin')) {
    return {
      allowed: false,
      code: "denied",
      reason: "admin surface is hidden without role",
    };
  }
  if (args.operation_type.startsWith('it.') && !hasPlatformPermission(args.actor.roles, 'operations')) {
    return { allowed: false, code: 'denied', reason: 'operations access requires an IT or administrator role' };
  }
  if (args.operation_type.startsWith('promoter.') && !hasPlatformPermission(args.actor.roles, 'promotions')) {
    return { allowed: false, code: 'denied', reason: 'promotions access requires a promoter or administrator role' };
  }
  return { allowed: true };
}
import { hasPlatformPermission } from '@morpheus-wire/contracts';
