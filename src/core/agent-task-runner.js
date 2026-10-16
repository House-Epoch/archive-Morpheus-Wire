// Durable task runner: the only consumer of database-leased tasks.
// The executor must be an explicitly installed, authorized agent adapter.
// This module never fabricates completed work, submits paid jobs or calls an LLM by itself.
export function agentTaskRunner({claim,report,execute,workerId,logger=()=>{}}) {
  if(typeof claim!=='function'||typeof report!=='function'||typeof execute!=='function'||!workerId)throw Error('worker_contract_invalid');
  let active=false;
  const poll=async()=>{
    if(active)return {busy:true};
    active=true;
    try{
      const task=await claim(workerId);
      if(!task?.id)return {idle:true};
      try{
        const result=await execute(task,{progress:async(value,details={})=>report(workerId,task.id,'running',value,details)});
        await report(workerId,task.id,result?.requires_approval?'waiting_approval':'completed',100,result?.output||{});
        return {id:task.id,completed:!result?.requires_approval};
      }catch(error){
        logger({task_id:task.id,error:String(error?.message||error)});
        try{await report(workerId,task.id,'failed',task.progress||0,{},String(error?.code||'agent_execution_failed'));}catch(leaseError){
          logger({task_id:task.id,lease_lost:String(leaseError?.message||leaseError)});
        }
        return {id:task.id,failed:true};
      }
    }finally{active=false;}
  };
  return {poll};
}
