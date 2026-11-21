// Read-only probe of the owner-chosen synthetic video model on Replicate: bytedance/seedance-2.0-fast.
// Records the model, its latest version and the version's OpenAPI input/output schema. No prediction is created.
import {readFile,writeFile} from 'node:fs/promises';
import {parseEnv} from 'node:util';
import {fileURLToPath} from 'node:url';
const env=parseEnv(await readFile(fileURLToPath(new URL('../../.env',import.meta.url)),'utf8'));
if(!env.REPLICATE_API_TOKEN)throw new Error('REPLICATE_API_TOKEN not configured');
const headers={Authorization:`Bearer ${env.REPLICATE_API_TOKEN}`};
const slug=process.argv[2]??'bytedance/seedance-2.0-fast';
const model=await fetch(`https://api.replicate.com/v1/models/${slug}`,{headers});
if(!model.ok)throw new Error(`model probe failed: ${model.status}`);
const m=await model.json();
const version=m.latest_version;
const schema=version?.openapi_schema?.components?.schemas??{};
const input=schema.Input??{},output=schema.Output??{};
// Pricing is not part of the API response. The public model page embeds per-unit pricing tiers; capture them verbatim (read-only).
const page=await fetch(`https://replicate.com/${slug}`,{signal:AbortSignal.timeout(30000)});
const html=page.ok?(await page.text()).replace(/&quot;/g,'"'):'';
// "billingConfig": {"current_description": ..., "current_tiers": [ {criteria:[...], prices:[...]} ... ]}
let tiers=[];const start=html.indexOf('"current_tiers": [');
if(start!==-1){let depth=0,end=start+'"current_tiers": '.length;for(;end<html.length;end++){const ch=html[end];if(ch==='[')depth++;else if(ch===']'){depth--;if(depth===0){end++;break;}}}
 try{tiers=JSON.parse(html.slice(start+'"current_tiers": '.length,end)).map(t=>({criteria:t.criteria.map(c=>`${c.title}=${c.value}`),usd_per_output_second:Number(String(t.prices[0]?.price??'').replace('$','')),price_title:t.prices[0]?.title,metric:t.prices[0]?.metric}));}catch(error){tiers=[{raw:html.slice(start,Math.min(end,start+4000)),parse_error:String(error)}];}}
const record={checked_at:new Date().toISOString(),slug,model:{owner:m.owner,name:m.name,description:m.description,visibility:m.visibility,run_count:m.run_count,url:m.url,cover_image_url:m.cover_image_url},
 latest_version:{id:version?.id??null,created_at:version?.created_at??null,cog_version:version?.cog_version??null},
 input_properties:Object.fromEntries(Object.entries(input.properties??{}).map(([k,v])=>[k,{type:v.type,description:v.description,default:v.default,enum:v.enum??(v.allOf?.[0]?.$ref?schema[v.allOf[0].$ref.split('/').pop()]?.enum:undefined),minimum:v.minimum,maximum:v.maximum,format:v.format,items:v.items,'x-order':v['x-order']}])),
 required_inputs:input.required??[],output_schema:output,
 pricing:{source:`https://replicate.com/${slug}`,page_status:page.status,tiers,note:'The API response carries no pricing. Tiers are copied verbatim from the public model page at probe time; the adapter estimates with the matching tier (video_in when reference videos are sent) and settles on the provider-reported output seconds.'}};
const out=fileURLToPath(new URL('./seedance-2-0-fast-probe.json',import.meta.url));
await writeFile(out,JSON.stringify(record,null,2)+'\n');
console.log(JSON.stringify({saved:out,version:record.latest_version.id,inputs:Object.keys(record.input_properties),required:record.required_inputs},null,2));
