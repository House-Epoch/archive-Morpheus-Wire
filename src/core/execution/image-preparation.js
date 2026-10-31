import sharp from 'sharp';
import { createHash } from 'node:crypto';

const digest = parts => createHash('sha256').update(parts.join('|')).digest('hex');
const safe = str => String(str ?? '').replace(/[&<>"']/g, s => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&apos;'}[s]));
const labelOf = value => {
  const s = String(value || '').trim().replace(/\s+/g,' ');
  if (!s || s.length > 100 || /[\x00-\x1f]/.test(s)) throw new Error('invalid_identity_label');
  return s;
};
const meta = async bytes => {
  const result = await sharp(bytes,{failOn:'error',limitInputPixels:80_000_000}).metadata();
  if (!result.width || !result.height || !['jpeg','png','webp'].includes(result.format)) throw new Error('invalid_reference_image');
  return result;
};
export async function tagReference(bytes,{label,cid,sourceRevision}){
  const name=labelOf(label);
  if (!cid || !sourceRevision) throw new Error('reference_provenance_required');
  const m=await meta(bytes);
  if(m.width<160 || m.height<120) throw new Error('image_too_small_for_label');
  const font=Math.max(14,Math.min(48,Math.round(m.height*.036)));
  const pad=Math.ceil(font*.6), margin=Math.max(8,Math.round(Math.min(m.width,m.height)*.018));
  const boxWidth=Math.min(m.width-margin*2,Math.ceil(name.length*font*.70+pad*2));
  const boxHeight=Math.ceil(font*1.55+pad);
  const svg=Buffer.from('<svg xmlns="http://www.w3.org/2000/svg" width="'+boxWidth+'" height="'+boxHeight+'"><rect width="100%" height="100%" fill="#000"/><text x="50%" y="50%" text-anchor="middle" dominant-baseline="central" font-family="Arial,DejaVu Sans,sans-serif" font-size="'+font+'" font-weight="bold" fill="#fff" textLength="'+Math.min(boxWidth-2*pad,name.length*font*.65)+'" lengthAdjust="spacingAndGlyphs">'+safe(name)+'</text></svg>');
  const output=await sharp(bytes).rotate().composite([{input:svg,left:m.width-margin-boxWidth,top:margin}]).png().toBuffer();
  return {bytes:output,mime_type:'image/png',label:name,subject_cid:cid,source_revision:sourceRevision,sha256:createHash('sha256').update(output).digest('hex'),derivative_key:digest([cid,sourceRevision,name,'tag/v1'])};
}
export async function buildIngredientSheet(kind,rows,{height=768,gap=18,maxSide=7680}={}){
  if(!['cast','props','locations'].includes(kind) || !Array.isArray(rows) || !rows.length)throw new Error('invalid_ingredient_sheet');
  const strips=[];const manifest=[];
  for(const row of rows){
    if(!row.cid||!Array.isArray(row.plates)||!row.plates.length)throw new Error('invalid_sheet_row');
    const plates=[];let w=0;
    for(const p of row.plates){
      if(!p.bytes||!p.source_revision||!p.subject_cid)throw new Error('untagged_ingredient');
      if(p.subject_cid!==row.cid)throw new Error('ingredient_identity_mismatch');
      const m=await meta(p.bytes);
      const width=Math.max(1,Math.round(m.width*height/m.height));
      const b=await sharp(p.bytes).resize(width,height).png().toBuffer();
      plates.push({input:b,left:w,top:0});w+=width+gap;
      manifest.push({cid:row.cid,source_revision:p.source_revision,sha256:createHash('sha256').update(p.bytes).digest('hex')});
    }
    const rowWidth=w-gap;
    const canvas=await sharp({create:{width:rowWidth,height,channels:3,background:'#121418'}}).composite(plates).png().toBuffer();
    strips.push({width:rowWidth,bytes:canvas});
  }
  const width=Math.max(...strips.map(s=>s.width))+gap*2;
  const totalHeight=strips.length*(height+gap)+gap;
  const composite=strips.map((s,i)=>({input:s.bytes,left:gap,top:gap+i*(height+gap)}));
  let image=sharp({create:{width,height:totalHeight,channels:3,background:'#121418'}}).composite(composite);
  if(Math.max(width,totalHeight)>maxSide)image=image.resize({width:Math.round(width*maxSide/Math.max(width,totalHeight)),height:Math.round(totalHeight*maxSide/Math.max(width,totalHeight))});
  const bytes=await image.png().toBuffer();
  return {bytes,mime_type:'image/png',kind,manifest,sha256:createHash('sha256').update(bytes).digest('hex'),derivative_key:digest([kind,...manifest.map(m=>m.cid+':'+m.source_revision+':'+m.sha256)])};
}
// The style reference's own tag: a straight, full-width yellow banner across the TOP edge reading STYLE REFERENCE ONLY (04 Media rules), never a name label.
export async function tagStyleReference(bytes){
  const original=await meta(bytes);
  // rotate() below applies EXIF orientation before compositing. The overlay must
  // use that same canvas, including the width/height swap for orientations 5–8.
  const m=[5,6,7,8].includes(original.orientation)?{...original,width:original.height,height:original.width}:original;
  if(m.width<160 || m.height<120) throw new Error('image_too_small_for_label');
  const label='STYLE REFERENCE ONLY', band=Math.max(28,Math.round(Math.min(m.width,m.height)*.09));
  // bold sans text is about 0.62 em per character: start at 55% of the band, shrink until the text fits 94% of the width
  const font=Math.max(8,Math.min(Math.round(band*.55),Math.floor(m.width*.94/(label.length*.62))));
  const svg=Buffer.from('<svg xmlns="http://www.w3.org/2000/svg" width="'+m.width+'" height="'+m.height+'">'+
    '<rect x="0" y="0" width="'+m.width+'" height="'+band+'" fill="#ffd400"/>'+
    '<text x="'+m.width/2+'" y="'+band/2+'" text-anchor="middle" dominant-baseline="central" font-family="Arial,DejaVu Sans,sans-serif" font-size="'+font+'" font-weight="bold" fill="#000">'+label+'</text></svg>');
  const output=await sharp(bytes).rotate().composite([{input:svg,left:0,top:0}]).png().toBuffer();
  return {bytes:output,mime_type:'image/png',label:'STYLE REFERENCE ONLY',sha256:createHash('sha256').update(output).digest('hex')};
}
