import { GraphNavigator } from '../src/index';
import type { Graph } from '../src/types';
declare global { interface Window { openai?: {toolOutput?:unknown;toolResponseMetadata?:{graph?:Graph};setWidgetState?:(s:unknown)=>void;notifyIntrinsicHeight?:(h:number)=>void}; } }
const root=document.getElementById('graph')!;
const status=document.getElementById('status')!;
let nav:GraphNavigator|undefined,project:string|undefined,chain=Promise.resolve();
function hydrate() {
  const graph=window.openai?.toolResponseMetadata?.graph;
  if(!graph)return;
  chain=chain.then(async()=>{
    if(!nav)nav=new GraphNavigator(root,{onSelect:n=>window.openai?.setWidgetState?.({project_id:project,selected_node:n?.id??null})});
    if(project===graph.project?.id)await nav.sync(graph);else await nav.load(graph);
    project=graph.project?.id;
    status.hidden=true;root.hidden=false;
    window.openai?.notifyIntrinsicHeight?.(640);
  }).catch(()=>{status.textContent='The graph could not be displayed. Reopen the workspace to retry.';status.hidden=false;});
}
window.addEventListener('openai:set_globals',hydrate);
hydrate();
