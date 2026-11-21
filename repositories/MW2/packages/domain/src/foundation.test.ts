import { describe, expect, it } from "vitest";
import {
  CONTRACT_SCHEMA_VERSION,
  type CommandEnvelope,
} from "@morpheus-wire/contracts";
import { OperationService, PaymentEventInbox } from "./operations.js";
import { type Actor, resolvePermission } from "./permissions.js";

const memberA: Actor = {
  user_id: "usr_01J00000000000000000000020",
  account_id: "acct_01J00000000000000000000010",
  roles: ["member"],
};

const memberB: Actor = {
  user_id: "usr_01J00000000000000000000021",
  account_id: "acct_01J00000000000000000000011",
  roles: ["member"],
};

function reserveEnvelope(accountId: string, millicredits: number): CommandEnvelope {
  return {
    schema_version: CONTRACT_SCHEMA_VERSION,
    operation_type: "ledger.reserve",
    scope: { kind: "account", account_id: accountId },
    idempotency_key: "client_request_example",
    expected_revisions: [],
    input: { millicredits },
  };
}

describe("tenancy", () => {
  it("denies another account's scope", () => {
    const decision = resolvePermission({
      actor: memberA,
      operation_type: "account.get",
      scope_account_id: memberB.account_id,
    });
    expect(decision.allowed).toBe(false);
  });

  it("hides privileged grants from members", () => {
    const decision = resolvePermission({
      actor: memberA,
      operation_type: "ledger.grant",
      scope_account_id: memberA.account_id,
    });
    expect(decision.allowed).toBe(false);
  });
});

describe("operations", () => {
  it("reuses the same idempotency key and payload", () => {
    const svc = new OperationService();
    const first = svc.submit(memberA, reserveEnvelope(memberA.account_id, 1000));
    const second = svc.submit(memberA, reserveEnvelope(memberA.account_id, 1000));
    expect(second.id).toBe(first.id);
  });

  it("conflicts when the payload changes under the same key", () => {
    const svc = new OperationService();
    svc.submit(memberA, reserveEnvelope(memberA.account_id, 1000));
    expect(() =>
      svc.submit(memberA, reserveEnvelope(memberA.account_id, 2000)),
    ).toThrow(/idempotency conflict/);
  });

  it("does not let a succeeded operation restart", () => {
    const svc = new OperationService();
    const op = svc.submit(memberA, reserveEnvelope(memberA.account_id, 1000));
    svc.transition(op.id, "planning");
    svc.transition(op.id, "ready");
    svc.transition(op.id, "queued");
    svc.transition(op.id, "running");
    svc.transition(op.id, "collecting");
    svc.transition(op.id, "validating");
    svc.transition(op.id, "publishing");
    svc.transition(op.id, "succeeded");
    expect(() => svc.transition(op.id, "running")).toThrow(/illegal transition/);
  });
});

describe("payment inbox", () => {
  it("accepts a Stripe event once", () => {
    const inbox = new PaymentEventInbox();
    const event = {
      provider: "stripe" as const,
      event_id: "evt_test_1",
      type: "invoice.paid",
      payload_hash: "a".repeat(64),
    };
    expect(inbox.ingest(event).status).toBe("accepted");
    expect(inbox.ingest(event).status).toBe("duplicate");
  });
});
