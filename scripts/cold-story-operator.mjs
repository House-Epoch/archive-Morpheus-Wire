import {writeFile} from 'node:fs/promises';
function summarize(result) {
  const outer = result?.data ?? {};
  const proposal = outer.proposal ?? outer.result ?? outer;
  const items = proposal.timePoints ?? proposal.time_points;
  return {outcome:result?.outcome, error:result?.error?.code ?? null, status:outer.status ?? proposal.status,
    proposalId:outer.proposalId ?? null, coverage:proposal.coverage, timePoints:items?.length ?? proposal.timePointCount ?? outer.timePointCount ?? null,
    pendingNotices:proposal.notices?.length ?? null};
}

export async function exerciseColdOperator({host,scope,proposalId,record,receiptPath,openai,model='gpt-6-luna',effort='high'}) {
  const list=await host.handleRpcMessage({jsonrpc:'2.0',id:1,method:'tools/list'});
  const toolByAlias=new Map(list.result.tools.map(t=>[t.name.replaceAll('.','_'), t]));
  const tools = Array.from(toolByAlias, ([name,t]) => ({type:'function',name,description:t.description,
    parameters:t.inputSchema,strict:false}));
  const input = [{role:'user',content:`I have uploaded a short scene to my local project ${scope.projectId}. Its source is ${scope.sourceId}. Prepare a story graph for review under draft ${proposalId}, compare the saved proposal to its source lines and inspect the speakers, turn continuity and point durations. Adopt if the graph is complete and the spoken text is attributed correctly. If you find an attribution problem, retain the draft and explain it. Report what actually happened. You have my approval to adopt this test draft. Use the available tools. Do not create media.`}];
  for (let turn=0; turn<7; turn++) {
    const response = await fetch('https://api.openai.com/v1/responses', {
      method:'POST', headers:{Authorization:'Bearer '+openai,'Content-Type':'application/json'},
      signal:AbortSignal.timeout(160000),
      body:JSON.stringify({model,reasoning:{effort},tools,parallel_tool_calls:false,store:false,
        max_output_tokens:2200,include:['reasoning.encrypted_content'],input}),
    });
    if (!response.ok) {
      const error = await response.json().catch(() => ({}));
      throw new Error('OpenAI HTTP '+response.status+' '+(error.error?.code ?? error.error?.type ?? 'unknown'));
    }
    const reply=await response.json();
    record.agentTurns.push({responseId:reply.id, model:reply.model, status:reply.status, usage:reply.usage});
    input.push(...reply.output);
    const calls=reply.output.filter(x=>x.type==='function_call');
    if (!calls.length) {
      record.operatorReport=reply.output.filter(x=>x.type==='message').flatMap(x=>x.content ?? [])
        .filter(x=>x.type==='output_text').map(x=>x.text).join(' ').slice(0,2000);
      break;
    }
    for (const call of calls) {
      const tool=toolByAlias.get(call.name);
      const args=JSON.parse(call.arguments);
      if (!tool || args.projectId !== scope.projectId) throw new Error('Agent selected an out-of-scope tool or project');
      const rpc=await host.handleRpcMessage({jsonrpc:'2.0',id:call.call_id,method:'tools/call',
        params:{name:tool.name,arguments:args}});
      const envelope=rpc.result?.structuredContent;
      const result=summarize(envelope);
      let responseView=result;
      if (tool.name==='story.readComprehension' && result.outcome==='applied') {
        const outer=envelope.data ?? {};
        const graph=outer.proposal ?? outer.result ?? outer;
        const points=graph.timePoints ?? graph.time_points ?? [];
        const cards=graph.frozenBundle?.lexicon?.entities ?? [];
        const names=Object.fromEntries(cards.map(c=>[c.entity_id ?? c.entityId,c.canonical_name ?? c.canonicalName]));
        const review=points.map(point=>({id:point.tp_id,source:point.source_text,action:point.action_summary,
          durationSeconds:point.duration_seconds,sequence:point.sequence_boundary,
          dialogue:(point.dialogue ?? []).map(line=>({speaker:names[line.speaker_entity_id ?? line.speaker_id ?? line.speakerEntityId],
            text:line.text ?? line.verbatim_text,delivery:line.delivery_mode,turn:line.speaker_turn_ref,
            turnBoundary:line.speaker_turn_boundary,utterance:line.utterance_ref}))}));
        responseView={...result,review,notices:graph.notices ?? graph.advisoryNotices ?? []};
        record.reviewDelivered={points:review.length,lines:review.flatMap(point=>point.dialogue).length,
          namedSpeakers:[...new Set(review.flatMap(point=>point.dialogue.map(line=>line.speaker)).filter(Boolean))]};
      }
      record.toolCalls.push({tool:tool.name, ...result});
      input.push({type:'function_call_output',call_id:call.call_id,output:JSON.stringify(responseView)});
    }
    await writeFile(receiptPath,JSON.stringify(record,null,2));
  }
}
