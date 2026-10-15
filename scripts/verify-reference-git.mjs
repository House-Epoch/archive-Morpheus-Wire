import {readFile} from 'node:fs/promises';
import {execFileSync} from 'node:child_process';
import {createHash} from 'node:crypto';
export async function verifyReferenceGit(){
 const indexPath=execFileSync('git',['rev-parse','--git-path','index'],{encoding:'utf8'}).trim();
 const before=await readFile(indexPath).catch(()=>null);
 const manifest=JSON.parse(await readFile('reference/manifest.json','utf8'));
 const format=execFileSync('git',['rev-parse','--show-object-format'],{encoding:'utf8'}).trim();
 for(const file of manifest.files){
  const path='reference/electron/'+file.path,bytes=await readFile(path);
  const expected=createHash(format).update(Buffer.from('blob '+bytes.length+'\0')).update(bytes).digest('hex');
  // hash-object without -w neither writes objects nor touches the index. Force autocrlf to exercise Windows filtering.
  const filtered=execFileSync('git',['-c','core.autocrlf=true','hash-object','--path='+path,'--stdin'],{input:bytes,encoding:'utf8'}).trim();
  if(filtered!==expected)throw Error('Git would transform reference bytes: '+path);
 }
 const after=await readFile(indexPath).catch(()=>null);
 if(before===null?after!==null:!after||!before.equals(after))throw Error('Git index changed during integrity check');
 return {index_unchanged:true,verified:manifest.files.length,git_filters_preserve_bytes:true,forced_autocrlf:true,staged:false};
}
if(process.argv[1]?.replaceAll('\\','/').endsWith('/verify-reference-git.mjs'))console.log(JSON.stringify(await verifyReferenceGit()));
