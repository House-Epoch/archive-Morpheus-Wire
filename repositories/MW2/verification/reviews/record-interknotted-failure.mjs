import {readFile,writeFile} from 'node:fs/promises';
const path=new URL('../creative-proof/acceptance.json',import.meta.url),data=JSON.parse(await readFile(path,'utf8'));
const project=data.projects.find(p=>p.id==='interknotted');
data.status='Stage 1 failed identity review — exact-source evidence fix and bounded rerun in progress';
data.stages[0].status='failed — exact-source identity rerun required';
project.status='FAILED: rejected identity drafts contain altered quotations and attribution defects; no canon published';
Object.assign(project.scores,{
 identity:{score:1,evidence:'The actual rejected repair draft contains 47 identities but omits the distinct speaking hunter companion and unnamed settlement planet. No identities were published; validation blocked the run. See the retained failed-payload review.'},
 fidelity:{score:1,evidence:'Inspected actual first identity emit: 10 invalid evidence items; repaired emit: 8 invalid items. Defects include smartened apostrophes, joining Twin Moon Falls?/Today? across narration, and punctuation drift. Strict source validation rejected both; no invented evidence was accepted into canon.'},
 appearance:{score:1,evidence:'The rejected draft places the interstellar command insignia on the uniform of Lyron. The source attaches it to the shuttle (P0234); uniform description P0246 does not establish it. This attribution must be corrected in the next real output.'}
});
project.defects=[
 'Identity emit and its single repair both failed exact-source quotation validation. Actual reported-token cost estimate $0.619460; all six briefs retained, zero canon published.',
 'Global identity input provided summaries without exact source text, leaving the repair unable to reliably recover verbatim evidence. The fix supplies original anchors and specific failed evidence paths.',
 'The rejected draft also transfers shuttle insignia to Lyron and omits a speaking role/destination. These remain explicit semantic checks for the rerun.'
];
for(const output of [
 {name:'Rejected identity outputs and exact-source failure review',kind:'Actual provider outputs reviewed against retained source; NOT canonical Bible',path:'C:/Users/Nikoles/Documents/MW2/verification/reviews/interknotted-v3-identity-evidence-failure.json',operation_id:'7a07e0cc-1252-4253-ad6f-150431130f3a',inspection:'FAILED. Initial 39-entity draft and repaired 47-entity draft inspected; repair still has eight invalid quotations plus misattributed appearance and missing meaningful identities. No canon publication occurred.'},
 {name:'Independent actual-run semantic review',kind:'Reviewer scores and concrete defects from the real provider run',path:'C:/Users/Nikoles/Documents/MW2/verification/reviews/interknotted-v3-semantic-review.md',inspection:'Earliest unmet gate remains Stage 1. Rejected drafts score 1 for identity, fidelity and appearance; source retention remains 3. Missing canonical outputs and downstream artifacts remain 0/unreviewed.'}
]){const i=project.outputs.findIndex(o=>o.name===output.name);if(i<0)project.outputs.push(output);else project.outputs[i]=output;}
data.updated_at=new Date().toISOString();await writeFile(path,JSON.stringify(data,null,2));
console.log('Recorded actual failed InterKnotted identity review. No acceptance advanced.');
