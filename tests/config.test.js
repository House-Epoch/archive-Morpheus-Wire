import {test} from 'node:test';
import assert from 'node:assert/strict';
import {chatgptConfig} from '../../homepage/chatgpt-config.mjs';
import {schemas,origin,callback} from '../src/contracts.js';
test('homepage optional configuration has canonical honest defaults and rejects origin/install injection',()=>{
 const c=chatgptConfig({});assert.equal(c.installUrl,null);assert.equal(c.mcpUrl,c.pluginOrigin+'/mcp');
 assert.equal(chatgptConfig({CHATGPT_INSTALL_URL:'https://chatgpt.com/g/example'}).installUrl,'https://chatgpt.com/g/example');
 for(const value of ['http://evil.test','https://user@host.test','https://host.test/path','https://host.test/#x','javascript:alert(1)']){
  assert.throws(()=>chatgptConfig({CHATGPT_PLUGIN_ORIGIN:value}));assert.throws(()=>origin(value));
 }
 for(const value of ['https://chatgpt.com.evil.test/x','http://chatgpt.com/x','https://user@chatgpt.com/x','https://chatgpt.com:444/x','javascript:alert(1)'])
  assert.throws(()=>chatgptConfig({CHATGPT_INSTALL_URL:value}));
 assert.throws(()=>callback('https://chatgpt.com/x#fragment'));
});
test('tool inputs reject forged owner, invalid logical paths and unsafe/oversized media',()=>{
 assert.equal(schemas.create_project.parse({name:'project',idempotency_key:'create-0001'}).creativeFreedom,'balanced');
 assert.throws(()=>schemas.list_projects.parse({owner_user_id:'forged'}));
 const p={project_id:'11111111-1111-4111-8111-111111111111',idempotency_key:'media-0001',filename:'image.png',mime_type:'image/png',size:20};
 for(const filename of ['../secret','.env','bad\\path','a..png','C:evil.png'])assert.throws(()=>schemas.reserve_media_upload.parse({...p,filename}));
 assert.throws(()=>schemas.reserve_media_upload.parse({...p,size:52428801}));
 assert.throws(()=>schemas.reserve_media_upload.parse({...p,mime_type:'text/html'}));
});
