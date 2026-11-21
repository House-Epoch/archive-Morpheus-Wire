import {readFile,writeFile} from 'node:fs/promises';
const root=new URL('../',import.meta.url);
const path=new URL('verification/creative-proof/acceptance.json',root);
const data=JSON.parse(await readFile(path,'utf8'));
const inter=data.projects.find(p=>p.id==='interknotted');
const prefix=(await readFile(new URL('.verification-log-prefix',root),'utf8')).trim().replaceAll('\\','/');
inter.status='Original and retained text verified in the live app; Bible generation awaiting repaired long-source pipeline';
inter.scores.originals={score:3,evidence:'Private original download matches the supplied 67,804-byte DOCX SHA-256 3cfdd5c4514fc767ac45e3383ac813c0498bed9f85ff89180ad5798a182d583b. Independent OOXML parsing compared all 1,019 body paragraphs exactly and in order against the live source; all 1,021 anchors resolve. Header/footer fields are separately retained and informational. Native source reader finds “Her father remained.” at line 506, characters 16640–16660, beside Lyron’s black-and-white uniform and golden mane. Upload/extraction request 5450c3a4-fbe5-4a89-a3ba-93e763a1b141; extraction operation 6520e626-cbb6-4657-9dd4-d9f8f0e617ee. Original and source persist after reload.'};
inter.defects=['No actual Bible output for this source has been inspected yet. Bible criteria remain 0/missing until the repaired long-source pipeline is run and reviewed.'];
const evidence=[
 {name:'Live source, original integrity and operation evidence',kind:'Actual live database / private storage evidence',path:'C:/Users/Nikoles/Documents/MW2/verification/creative-proof/interknotted-bible-evidence.json',operation_id:'6520e626-cbb6-4657-9dd4-d9f8f0e617ee',inspection:'Source extraction succeeded and original bytes match. No Bible entities, events, claims or dialogue exist yet.'},
 {name:'Independent original-to-database text fidelity audit',kind:'Read-only reviewer evidence against actual DOCX and retained source',path:'C:/Users/Nikoles/Documents/MW2/verification/reviews/interknotted-retained-source-fidelity.md',inspection:'PASS: 1,019/1,019 body paragraphs in order; 1,021/1,021 retained anchors resolve. Exact private original and retained text hashes match. Physical Word pagination unreviewed.'},
 ...['desktop','tablet','mobile'].map(size=>({name:`Live retained-source reader · ${size}`,kind:'Native browser inspection of actual DB-connected source',path:`${prefix}_interknotted-source-${size}.png`,preview:'image',inspection:'Literal source search, highlighted quotation and provenance inspected. This is source intake evidence, not generated Bible acceptance.'}))
];
for(const item of evidence){const index=inter.outputs.findIndex(o=>o.name===item.name);if(index<0)inter.outputs.push(item);else inter.outputs[index]=item;}
for(const item of [
 {name:'Last Train Bible and source evidence',kind:'Actual earlier verification story; not either supplied script',path:'C:/Users/Nikoles/Documents/MW2/verification/creative-proof/last-train-bible-evidence.json',inspection:'18 entities, 12 events, 7 relationships, 11 claims, 2 findings and 6 dialogue records retained. Contains records still needing creative review.'},
 {name:'Earlier Bible native navigation review',kind:'Read-only native UI check on actual DB-connected earlier story',path:'C:/Users/Nikoles/Documents/MW2/verification/reviews/prior-bible-navigation-verify-summary.md',inspection:'Entity → dialogue → event → source evidence and existing revision history inspected; deep link reload preserved state. Not acceptance of either supplied script.'},
 {name:'Earlier Bible source-evidence navigation',kind:'Native screenshot of earlier actual verification Bible',path:`${prefix}_prior-bible-evidence-navigation.png`,preview:'image',inspection:'The exact Spanish quotation opens at the correct retained source passage.'},
 {name:'Earlier Bible event revision history',kind:'Native screenshot of earlier actual verification Bible',path:`${prefix}_prior-bible-event-history.png`,preview:'image',inspection:'Existing event, location/participants and persisted revision snapshot inspected.'}
]){const index=data.prior_evidence.findIndex(o=>o.name===item.name);if(index<0)data.prior_evidence.push(item);else data.prior_evidence[index]=item;}
data.updated_at=new Date().toISOString();
await writeFile(path,JSON.stringify(data,null,2));
const builder=new URL('scripts/build-creative-proof-index.mjs',root);
const text=await readFile(builder,'utf8');
await writeFile(builder,text.replace("link(new URL('acceptance.json',base).pathname.replace(/^\\/(C:)/,'$1'),'Machine-readable acceptance record')","link('acceptance.json','Machine-readable acceptance record')"));
console.log('Recorded InterKnotted source review; all generated Bible criteria remain unaccepted.');
