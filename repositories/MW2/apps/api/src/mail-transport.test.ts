import {describe,expect,it} from 'vitest';
import type {NotificationPrefs} from '@morpheus-wire/contracts';
import {classifyResendFailure,mailTransportStatus,notificationMailBody,processQueuedMailCopy,resolveFromAddress} from './mail-transport.js';

const prefs=(over:Partial<NotificationPrefs>={}):NotificationPrefs=>({
  production_completed:true,operation_failed:true,product_updates:false,
  approvals_requested:true,change_propagation_done:true,budget_thresholds:true,
  email_enabled:true,quiet_hours:{enabled:false,start:'22:00',end:'08:00'},batching:'immediate',...over,
});

describe('Resend mail transport gates',()=>{
  it('treats RESEND_API as the same presence signal as RESEND_API_KEY',()=>{
    expect(mailTransportStatus({}).status).toBe('unavailable');
    expect(mailTransportStatus({RESEND_API:'re_test'}).status).toBe('resend');
    expect(mailTransportStatus({RESEND_API_KEY:'re_test'}).from_configured).toBe(false);
    expect(resolveFromAddress({RESEND_FROM:'Morpheus Wire <notices@example.com>'})).toContain('example.com');
  });
  it('does not invent a from-address',()=>{
    expect(resolveFromAddress({RESEND_API_KEY:'re_test',RESEND_FROM:'  '})).toBeNull();
  });
  it('classifies domain and auth failures without treating them as delivery',()=>{
    expect(classifyResendFailure(403,undefined,'The domain is not verified')).toBe('domain_unverified');
    expect(classifyResendFailure(401,'restricted_api_key','restricted')).toBe('auth');
  });
  it('holds copies during quiet hours and skips when email is off',async()=>{
    const row={id:'11111111-1111-4111-8111-111111111111',kind:'approval_requested',title:'Approval requested',detail:'Decide.',recipient:'user@example.com',prefs:prefs({quiet_hours:{enabled:true,start:'00:00',end:'23:59'}}),timeZone:'UTC'};
    const quiet=await processQueuedMailCopy(row,new Date('2026-09-20T12:00:00Z'),{RESEND_API_KEY:'re_test',RESEND_FROM:'MW <a@example.com>'},async()=>({ok:true,id:'should-not-send'}));
    expect(quiet.email_status).toBe('queued');
    const off=await processQueuedMailCopy({...row,prefs:prefs({email_enabled:false,quiet_hours:{enabled:false,start:'22:00',end:'08:00'}})},new Date('2026-09-20T12:00:00Z'),{RESEND_API_KEY:'re_test',RESEND_FROM:'MW <a@example.com>'},async()=>({ok:true,id:'should-not-send'}));
    expect(off.email_status).toBe('not_applicable');
  });
  it('records honest from-address and provider failures instead of stubbing success',async()=>{
    const row={id:'22222222-2222-4222-8222-222222222222',kind:'budget_threshold',title:'Budget threshold',detail:'80%.',recipient:'user@example.com',prefs:prefs(),timeZone:'UTC'};
    const missingFrom=await processQueuedMailCopy(row,new Date('2026-09-20T12:00:00Z'),{RESEND_API_KEY:'re_test'},async()=>({ok:true,id:'nope'}));
    expect(missingFrom).toMatchObject({email_status:'failed',email_error:'from_unconfigured'});
    const provider=await processQueuedMailCopy(row,new Date('2026-09-20T12:00:00Z'),{RESEND_API_KEY:'re_test',RESEND_FROM:'MW <a@example.com>'},async()=>({ok:false,class:'domain_unverified',message:'not verified'}));
    expect(provider.email_status).toBe('failed');
    expect(provider.email_error).toMatch(/^domain_unverified:/);
    const sent=await processQueuedMailCopy(row,new Date('2026-09-20T12:00:00Z'),{RESEND_API_KEY:'re_test',RESEND_FROM:'MW <a@example.com>'},async()=>({ok:true,id:'msg_unit'}));
    expect(sent).toMatchObject({email_status:'sent',email_provider_id:'msg_unit'});
  });
  it('builds transactional copy without a live provider call',()=>{
    const body=notificationMailBody('Change applied','An approved edit finished.');
    expect(body.subject).toBe('Change applied');
    expect(body.text).toContain('approved edit');
    expect(body.html).toContain('lang="en"');
  });
});
