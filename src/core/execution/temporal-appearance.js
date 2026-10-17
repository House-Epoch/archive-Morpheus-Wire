import { atomClass } from '../vault/kinds.js';
const list=v=>Array.isArray(v)?v.filter(x=>typeof x==='string'):typeof v==='string'?[v]:[];
const stamped = (node,point,span) => list(node.fields?.at).includes(point)||list(node.fields?.during).includes(span);
export function resolveMomentAppearances(vault,pointId){
 const nodes=new Map(vault.nodes.map(n=>[n.cid,n]));
 const point=nodes.get(pointId);
 if(!point || atomClass(point.type)!=='point')throw new Error('moment_point_required');
 const spans=list(point.fields?.during);
 const attached=vault.nodes.filter(n=>list(n.fields?.at).includes(pointId) || spans.some(s=>list(n.fields?.during).includes(s)));
 const participants=new Set(attached.filter(n=>atomClass(n.type)==='character' && list(n.fields?.at).includes(pointId)).map(n=>n.cid));
 const states=attached.filter(n=>atomClass(n.type)==='wardrobe');
 for(const s of states)if(list(s.fields?.at).includes(pointId))for(const owner of list(s.fields?.depends_on))if(atomClass(nodes.get(owner)?.type)==='character')participants.add(owner);
 const cast=[...participants].map(cid=>{
    const character=nodes.get(cid);
    const specific=states.filter(s=>list(s.fields?.depends_on).includes(cid));
    const precise=specific.filter(s=>list(s.fields?.at).includes(pointId));
    const chosen=precise.length===1?precise[0]:precise.length===0&&specific.length===1?specific[0]:null;
    const ages=Array.isArray(character?.fields?.ages)?character.fields.ages.filter(a=>a && typeof a.slug==='string'):[];
    const preciseAges=ages.filter(a=>list(a.at).includes(pointId));
    const scopedAges=ages.filter(a=>spans.some(span=>list(a.during).includes(span)));
    const eligibleAges=preciseAges.length?preciseAges:scopedAges.length?scopedAges:ages.length===1?ages:[];
    const age=eligibleAges.length===1?eligibleAges[0]:null;
    const ageAmbiguous=eligibleAges.length>1 || (ages.length>1&&!age);
    const wardrobeAge=chosen?.fields?.age;
    const ageMismatch=!!(wardrobeAge&&age&&wardrobeAge!==age.slug);
    return {cid,character,appearance:chosen?.cid??null,age_slug:age?.slug??null,
      age_ambiguous:ageAmbiguous,age_mismatch:ageMismatch,
      ambiguous:precise.length>1||(!precise.length&&specific.length>1)||ageAmbiguous||ageMismatch,
      candidates:(precise.length?precise:specific).map(s=>s.cid)};
 });
 return {point_id:pointId,spans,cast,related:attached.map(n=>n.cid)};
}
export function resolveBlockAppearances(vault,cids){
 const moments=cids.map(cid=>resolveMomentAppearances(vault,cid));
 const by=new Map();
 for(const m of moments)for(const c of m.cast){
   const prev=by.get(c.cid)||{cid:c.cid,appearances:[],age_slugs:[],moments:[],ambiguous:false};
   if(c.appearance&&!prev.appearances.includes(c.appearance))prev.appearances.push(c.appearance);
   if(c.age_slug&&!prev.age_slugs.includes(c.age_slug))prev.age_slugs.push(c.age_slug);
   prev.moments.push({point:m.point_id,appearance:c.appearance,age_slug:c.age_slug,age_ambiguous:c.age_ambiguous,age_mismatch:c.age_mismatch,ambiguous:c.ambiguous});
   prev.ambiguous ||=c.ambiguous;
   by.set(c.cid,prev);
 }
 return {moments,cast:[...by.values()]};
}
