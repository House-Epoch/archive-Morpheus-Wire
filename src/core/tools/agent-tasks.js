import { z } from 'zod';
import { SKILL_NAMES } from '../orchestration-skills.js';

const project = { project_id:z.uuid() };
const taskId=z.uuid();
const skill=z.enum(SKILL_NAMES);
const read={bucket:'reasoning',scope:'projects:read',readOnly:true,render:'receipt'};
const write={bucket:'reasoning',scope:'projects:write',mutation:true,render:'receipt'};
const publicTask=t=>({id:t.id,project_id:t.project_id,skill:t.skill,state:t.state,progress:t.progress,
  dependencies:t.dependency_ids,output:t.output,error_code:t.error_code,attempts:t.attempts,created_at:t.created_at,updated_at:t.updated_at});
export const agentTaskTools=[
  {...read,name:'get_agent_runner_status',title:'Background agent runner status',
    description:'Report whether autonomous agent execution is configured, separate from persistent task storage.',
    input:z.object({}).strict(),
    run:async(ctx)=>({data:{ready:ctx.config.agentRunnerReady===true,persistent_queue:true,worker_leases:true,
      blocker:ctx.config.agentRunnerReady===true?null:'No authorized AI worker executor installed.'},
      summary:ctx.config.agentRunnerReady===true?'Background agents are available.':'Persistent task queue installed; autonomous agent execution not connected.'})},

  {...write,name:'start_agent_task',title:'Queue an asynchronous skill task',
    description:'Persist one project-scoped specialist task for an authorized background worker. Queued does not mean an agent is running. Use read_agent_task for current status; do not claim results until completed. Dependent skills require their predecessor task IDs.',
    input:z.object({...project,skill,input:z.record(z.string(),z.unknown()).default({}),dependency_ids:z.array(taskId).max(40).default([])}).strict(),
    run:async(ctx,p)=>{if(ctx.config.agentRunnerReady!==true)throw Object.assign(Error('agent_runner_unavailable'),{status:503});
      const t=await ctx.repo.agentTask(ctx.token,ctx.resource,'start',p);
      return {data:publicTask(t),summary:'Queued '+p.skill+' as task '+t.id+'. Execution has not been confirmed.'};}
  },
  {...read,name:'read_agent_task',title:'Read skill task progress',
    description:'Read durable state, dependencies and output for one asynchronous specialist task.',
    input:z.object({...project,task_id:taskId}).strict(),
    run:async(ctx,p)=>{const t=await ctx.repo.agentTask(ctx.token,ctx.resource,'read',p);
      return {data:publicTask(t),summary:p.task_id+' is '+t.state+' ('+t.progress+'%).'};}
  },
  {...read,name:'list_agent_tasks',title:'List background skill tasks',
    description:'List persistent skill tasks in the current Morpheus project.',
    input:z.object(project).strict(),
    run:async(ctx,p)=>{const data=await ctx.repo.agentTask(ctx.token,ctx.resource,'list',p);
      return {data:{tasks:data.tasks.map(publicTask)},summary:data.tasks.length+' background tasks.'};}
  },
  {...write,name:'cancel_agent_task',title:'Cancel background skill task',
    description:'Request cancellation of a queued or running task. A running worker must honor cancellation before recording any new result.',
    input:z.object({...project,task_id:taskId}).strict(),
    run:async(ctx,p)=>{const t=await ctx.repo.agentTask(ctx.token,ctx.resource,'cancel',p);
      return {data:publicTask(t),summary:'Task '+t.id+' is '+t.state+'.'};}
  }
];
