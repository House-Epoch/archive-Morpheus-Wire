import {readFile,writeFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';
const path='C:/Users/Nikoles/Dropbox/01.Nik/Power Rangers/POWER_RANGERS_RISE_OF_SOLSTICE_FORMATTED.txt';
const bytes=await readFile(path),text=bytes.toString('utf8');const lines=text.split(/\r?\n/);if(lines.at(-1)==='')lines.pop();
const cues=[];const scenes=[];for(const[index,line]of lines.entries()){
 const match=line.match(/^ {20}([A-Z][A-Z0-9 /&'.()’-]*?)\s*$/);if(match){const cue=match[1];const spoken=[];const directions=[];let parenthetical=false,end=index+1;for(let j=index+1;j<lines.length;j++){
  const value=lines[j];if(!value.trim())break;if(!value.startsWith('          '))break;
  const stripped=value.trim();if(stripped.startsWith('('))parenthetical=true;
  if(parenthetical){directions.push({line:j+1,text:stripped});if(stripped.endsWith(')'))parenthetical=false;}else spoken.push({line:j+1,text:value.slice(10)});end=j+1;
 }
 if(spoken.length)cues.push({cue,cue_line:index+1,end_line:end,normalized_cue:cue.replace(/ \((?:CONT'D|V\.O\.|O\.S\.)\)/g,''),delivery:cue.includes('(V.O.)')?'voice_over':cue.includes('(O.S.)')?'off_screen':'onscreen_or_unspecified',directions,spoken_lines:spoken,text:spoken.map(s=>s.text).join('\n')});
 }
 if(/^(?:INT\.|EXT\.|INT\/EXT\.)/.test(line))scenes.push({id:`scene_${String(scenes.length+1).padStart(3,'0')}`,line:index+1,heading:line});
}
scenes.forEach((scene,index)=>scene.end_line=(scenes[index+1]?.line??lines.length+1)-1);
const grouped={};for(const cue of cues){const item=grouped[cue.normalized_cue]??={blocks:0,spoken_lines:0,cue_lines:[]};item.blocks++;item.spoken_lines+=cue.spoken_lines.length;item.cue_lines.push(cue.cue_line);}
const out={source:{path,sha256:createHash('sha256').update(bytes).digest('hex'),bytes:bytes.length,lines:lines.length,word_count:text.trim().split(/\s+/u).length},method:'Cue-led blocks use exact 20-space uppercase speaker headers followed by 10-space dialogue. Parenthetical delivery directions are retained separately. CONT\'D/V.O./O.S. suffixes normalize to cue identity. These are structural source counts, not generated Bible output counts.',stats:{scene_headings:scenes.length,dialogue_blocks:cues.length,spoken_physical_lines:cues.reduce((n,c)=>n+c.spoken_lines.length,0),distinct_normalized_cues:Object.keys(grouped).length},speakers:grouped,scenes,dialogue_blocks:cues};
await writeFile('verification/reviews/power-rangers-source-structure.json',JSON.stringify(out,null,2)+'\n');console.log(JSON.stringify({source:out.source,stats:out.stats,speakers:grouped,scenes},null,2));
