import { describe,expect,it } from 'vitest';
import { AccountSettingsUpdateSchema,ConsentDecisionSchema,LibraryImportSchema,hasPlatformPermission } from './account-platform.js';
const id='20000000-0000-4000-8000-000000000001';
describe('account commands',()=>{
  it('does not accept role escalation disguised as settings',()=>{
    expect(AccountSettingsUpdateSchema.safeParse({expected_revision_id:id,display_name:'Member',preferences:{},roles:['admin']}).success).toBe(false);
  });
  it('allows withdrawal without demanding renewed consent',()=>{
    expect(ConsentDecisionSchema.safeParse({purpose:'training',decision:'withdrawn'}).success).toBe(true);
    expect(ConsentDecisionSchema.safeParse({purpose:'training',decision:'granted'}).success).toBe(false);
  });
  it('does not let a resource import smuggle story canon',()=>{
    expect(LibraryImportSchema.safeParse({resource_id:id,expected_revision_id:id,display_name:'Local character',fields:['appearance']}).success).toBe(true);
    for(const field of ['relationships','psychology','dialogue','events']) expect(LibraryImportSchema.safeParse({resource_id:id,expected_revision_id:id,display_name:'Local character',fields:[field]}).success).toBe(false);
  });
  it('keeps plan membership and restricted operational permissions separate',()=>{
    expect(hasPlatformPermission(['member','beta'],'admin')).toBe(false);
    expect(hasPlatformPermission(['promoter'],'operations')).toBe(false);
    expect(hasPlatformPermission(['it'],'admin')).toBe(false);
    expect(hasPlatformPermission(['it'],'operations')).toBe(true);
    expect(hasPlatformPermission(['admin'],'admin')).toBe(true);
  });
});
