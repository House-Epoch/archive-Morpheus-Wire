import {
  type CommandEnvelope,
  type OperationLifecycle,
  canTransition,
  decideIdempotency,
  mintRecordId,
  requestFingerprint,
} from "@morpheus-wire/contracts";
import { type Actor, resolvePermission } from "./permissions.js";

export type StoredOperation = {
  id: string;
  envelope: CommandEnvelope;
  fingerprint: string;
  lifecycle: OperationLifecycle;
  account_id: string;
};

export class OperationService {
  private readonly byId = new Map<string, StoredOperation>();
  private readonly byKey = new Map<string, StoredOperation>();

  submit(actor: Actor, envelope: CommandEnvelope): StoredOperation {
    const accountId =
      envelope.scope.kind === "platform" ? actor.account_id : envelope.scope.account_id;
    const permission = resolvePermission({
      actor,
      operation_type: envelope.operation_type,
      scope_account_id: envelope.scope.kind === "platform" ? undefined : accountId,
    });
    if (!permission.allowed) {
      throw new Error(permission.reason);
    }
    const key = `${accountId}:${envelope.operation_type}:${envelope.idempotency_key}`;
    const fingerprint = requestFingerprint(envelope);
    const existing = this.byKey.get(key);
    const decision = decideIdempotency({
      existingKey: existing ? key : undefined,
      existingFingerprint: existing?.fingerprint,
      key,
      fingerprint,
    });
    if (decision.kind === "reuse" && existing) {
      return existing;
    }
    if (decision.kind === "conflict") {
      throw new Error("idempotency conflict: same key different payload");
    }
    const stored: StoredOperation = {
      id: mintRecordId("Operation"),
      envelope,
      fingerprint,
      lifecycle: "requested",
      account_id: accountId,
    };
    this.byId.set(stored.id, stored);
    this.byKey.set(key, stored);
    return stored;
  }

  transition(id: string, to: OperationLifecycle): StoredOperation {
    const op = this.byId.get(id);
    if (!op) throw new Error("operation not found");
    if (!canTransition(op.lifecycle, to)) {
      throw new Error(`illegal transition ${op.lifecycle} -> ${to}`);
    }
    op.lifecycle = to;
    return op;
  }

  get(id: string): StoredOperation | undefined {
    return this.byId.get(id);
  }
}

export type PaymentEvent = {
  provider: "stripe";
  event_id: string;
  type: string;
  payload_hash: string;
};

export class PaymentEventInbox {
  private readonly seen = new Map<string, PaymentEvent>();

  ingest(event: PaymentEvent): { status: "accepted" | "duplicate" } {
    const existing = this.seen.get(event.event_id);
    if (existing) {
      return { status: "duplicate" };
    }
    this.seen.set(event.event_id, event);
    return { status: "accepted" };
  }
}
