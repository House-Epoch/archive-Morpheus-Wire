import test from 'node:test';
import assert from 'node:assert/strict';
import {decorateGraphMedia} from '../../service/sdk/graph-media.mjs';

test('the chosen cast icon, wardrobe and encountered storyboard frames stay on their canonical nodes',()=>{
 const graph={nodes:[
  {id:'character_ren',type:'L4.CAST',label:'Ren'},
  {id:'wardrobe_navy_coat',type:'L6.WARDROBE',label:'navy coat'},
  {id:'media_style_painted_cinema',type:'L6.MEDIA_STYLE',label:'Painted Cinema'}
 ],timepoints:[
  {id:'time_point_0001',index:0,label:'Entering'},
  {id:'time_point_0002',index:1,label:'In the lantern room'}
 ],edges:[]};
 const nodes=[
  {id:'character_ren',kind:'characters',time_points:['time_point_0001','time_point_0002'],fields:{}},
  {id:'wardrobe_navy_coat',kind:'wardrobe',name:'navy coat',time_points:['time_point_0002'],fields:{worn_by:'character_ren'}},
  {id:'media_style_painted_cinema',kind:'media_style',time_points:[],fields:{}}
 ];
 const tps=[{id:'time_point_0001',cast:['character_ren']},{id:'time_point_0002',cast:['character_ren']}];
 const media=['portrait','old','wardrobe','shot1','shot2','style','tagged'].map((id,i)=>({media_id:'media_'+id,status:'ready',variant:id==='tagged'?'tagged':'clean',mime_type:'image/png',width:id==='portrait'?512:1200,height:id==='portrait'?768:675}));
 const images={};for(const m of media)images[m.media_id]='https://cdn.invalid/'+m.media_id+'.webp';
 const mk=(id,node,role,time_point=null)=>({media_id:'media_'+id,node,role,slot:role,variant:id==='tagged'?'tagged':'clean',time_point});
 const links=[
  mk('portrait','character_ren','icon'),
  {...mk('old','character_ren','reference'),is_current:false},
  mk('wardrobe','wardrobe_navy_coat','reference'),
  mk('shot1','time_point_0001','frame','time_point_0001'),
  mk('shot2','time_point_0002','frame','time_point_0002'),
  mk('style','workspace_film','style_ref'),
  mk('tagged','character_ren','icon')
 ];
 const data=decorateGraphMedia(graph,{media,links,previews:images},
  [{id:'workspace_film',media_style:'media_style_painted_cinema'}],nodes,tps);
 const ren=data.nodes.find(x=>x.id==='character_ren'),tp=data.timepoints[1],style=data.nodes[2];
 assert.match(ren.thumbnail_url,/portrait/);
 assert.equal(ren.thumbnail_ratio,512/768);
 assert.equal(ren.media.length,4,'one selected profile, appearance, two chronological encountered frames');
 assert.deepEqual(ren.media.filter(x=>x.section==='storyboard').map(x=>x.time_point),['time_point_0001','time_point_0002']);
 assert.match(tp.thumbnail_url,/shot2/);
 assert.ok(tp.media.some(x=>x.media_id==='media_wardrobe'&&x.section==='appearance'));
 assert.ok(tp.media.some(x=>x.media_id==='media_portrait'&&x.section==='appearance'));
 assert.match(style.thumbnail_url,/style/,'workspace style reference maps to canonical L6 style node');
 assert.ok(!ren.media.some(x=>/old|tagged/.test(x.media_id)));
});
test('invalid or missing previews cannot enter graph metadata',()=>{
 const graph={nodes:[{id:'character_test',label:'Test',type:'L4.CAST'}],timepoints:[],edges:[]};
 decorateGraphMedia(graph,{media:[{media_id:'media_x',mime_type:'image/png',status:'ready',variant:'clean'}],
   links:[{media_id:'media_x',node:'character_test',role:'icon'}],previews:{'media_x':'javascript:alert(1)'}},[],[{id:'character_test',kind:'characters',fields:{}}],[]);
 assert.equal(graph.nodes[0].thumbnail_url,undefined);assert.deepEqual(graph.nodes[0].media,[]);
});
test('comic_page links showcase thumbnails on time point nodes and character galleries',()=>{
 const graph={nodes:[{id:'character_ren',type:'L4.CAST',label:'Ren'}],timepoints:[{id:'time_point_0001',index:0,label:'Page 1'}],edges:[]};
 const nodes=[{id:'character_ren',kind:'characters',time_points:['time_point_0001'],fields:{}}];
 const tps=[{id:'time_point_0001',cast:['character_ren']}];
 const media=[{media_id:'media_page1',status:'ready',variant:'clean',mime_type:'image/png',width:800,height:1200}];
 const links=[{media_id:'media_page1',node:'time_point_0001',role:'comic_page',slot:'comic_page',variant:'clean',time_point:'time_point_0001'}];
 const previews={media_page1:'https://cdn.invalid/media_page1.webp'};
 const data=decorateGraphMedia(graph,{media,links,previews},[],nodes,tps);
 assert.equal(data.timepoints[0].thumbnail_url,'https://cdn.invalid/media_page1.webp');
 assert.equal(data.timepoints[0].thumbnail_ratio,800/1200);
 assert.ok(data.nodes[0].media.some(x=>x.media_id==='media_page1'&&x.section==='storyboard'));
 // unused tail
});
