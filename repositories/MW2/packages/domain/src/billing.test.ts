import { expect, it } from 'vitest';
import { StripeSandboxStub } from './billing.js';

it('cannot turn a stub checkout or webhook into payment evidence or a credit grant', () => {
  const stub = new StripeSandboxStub();
  const result = stub.createCheckoutSession({price_id:'price_contract_test',quantity:1,mode:'payment',success_url:'https://example.com/success',cancel_url:'https://example.com/cancel'});
  expect(result.checkout_session_id).toBeNull();
  expect(result.checkout_url).toBeNull();
  expect(result.payment_verified).toBe(false);
  expect(result.can_grant_credits).toBe(false);
  expect(stub.receiveWebhook()).toMatchObject({accepted:false,can_grant_credits:false,status:'not_verified'});
});
