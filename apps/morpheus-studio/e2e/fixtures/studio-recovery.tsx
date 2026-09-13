// Offline API/Storage doubles; real Navigation, ProductionRunModal, DetailPanel and store.
import React from 'react';
import { createRoot } from 'react-dom/client';
import '../../src/App.css';
import { Navigation } from '../../src/components/Navigation';
import { DetailPanel } from '../../src/components/DetailPanel';
import type { Project, StoryboardFrame, WorkerStatus } from '../../src/types';
import type { ProductionRun } from '../../src/services/api';
import API from '../../src/services/api';
import { useMorpheusStore } from '../../src/store';
import { bridgeService } from '../../src/services';
const mode = new URLSearchParams(location.search).get('case') === 'exhausted' ? 'exhausted' : new URLSearchParams(location.search).get('case') === 'expired' ? 'expired' : 'stopped';
const counts = { close: 0, create: 0, resume: 0, unexpected: 0 };
Object.assign(window, { __recoveryCounts: counts });
const pause = () => new Promise(r => setTimeout(r, 200));
const project: Project = { id: 'offline-recovery', name: 'Saved lamp', description: 'Offline recovery fixture', creativityLevel: 'balanced', generationMode: 'assisted', status: 'generating_frames', progress: 60, createdAt: new Date(), updatedAt: new Date(), projectScopes: ['film'] };
const frame: StoryboardFrame = { shotType: 'medium', productionMediaStatus: 'accepted', id: 'frame-1', sceneId: 'scene-1', sequence: 1, prompt: 'Accepted lamp in warm light', description: 'Accepted lamp in warm light', status: 'complete', imageUrl: '/timeline-01.jpg', thumbnailUrl: '/timeline-01.jpg' };
const worker: WorkerStatus = { id: 'frame_generation', name: 'Frame generation', status: mode==='stopped'?'paused':'error', progress: 50, execution: { state: mode==='stopped'?'paused':'failed', action: mode==='stopped'?'resume':'retry', retryable: true, jobKey: 'frame_generation' } };
let run: ProductionRun | null = { run_id: 'old-plan', version: 2, status: 'ready', context_reference: {}, context: {format:'ms.director_runtime/v1', mode:'ms.director', project_id:project.id, authoring_revision:'story-1', revision_stamp:{board_revision:'board-1'}, review_policy:'automatic_clear', refs:{}, prerequisites:[] } };
let resumed = false;
const summary = () => ({ run, budget: { committed_micro_usd: 34000, held_micro_usd: 0 }, reviews: [], execution: { automatic:true, status:resumed?'generating':mode==='stopped'?'stopped':'blocked', stage:'frames', requires_user_action:false, message:resumed?'Continuing from saved media':'Production stopped; paid results are retained', lanes:{ frames:{accepted:1,total:2,next_target:'frame-2'}, clips:{accepted:0,total:0,next_target:null}} },
 ...(run?.run_id==='new-plan'? {diagnostic:{job_id:'saved-job',message:'Resume the saved continuation.',resolution:{action:'resume_saved_work',stage:'frames',attempt_ids:['saved-attempt']}}} : mode==='stopped'?{}:{diagnostic:{job_id:'blocked-job',message: mode==='exhausted' ? 'This production plan has used its approved response-repair or creative-replan call allowance. No new request was submitted. Review the existing results and approve a revised plan before requesting another repair.' : 'Review this production plan. Its provider evidence needs renewal; after renewal, end this plan and approve a new one. Saved results and charges remain recorded.', resolution:mode==='exhausted'?{action:'operator_attention'}:{action:'review_production_plan',stage:'frames'}}}) });
const workspace = () => ({project, creativeConcept:null,skeletonPlan:null,scriptText:'A lamp glows.',entities:[],storyboardFrames:[frame],timelineFrames:[],dialogueBlocks:[],workers:[worker],messages:[]});
Object.assign(API.productionRuns, {
 mode: async()=>({enabled:true}), current:async()=>({enabled:true,run}), get:async()=>summary(),
 bootstrap:async()=>({authoring_revision:'story-1',scenes:[{scene_id:'scene-1',title:'Lamp',scope:'short-film'}],scopes:['short-film'],prerequisites:[],tariff_revision:'fixture-tariff',capability_revision:'fixture-capability'}),
 close:async()=>{counts.close++;await pause();run=null;return{status:'closed'};},
 create:async()=>{counts.create++;await pause();run={run_id:'new-plan',version:1,status:'ready',context_reference:{},context:{format:'ms.director_runtime/v1',mode:'ms.director',project_id:project.id,authoring_revision:'story-1',revision_stamp:{board_revision:'board-1'},review_policy:'automatic_clear',refs:{},prerequisites:[]}};return run;},
 approveStage:async()=>{counts.resume++;await pause();resumed=true;return{status:'queued'};},
 startFromProject:async()=>{counts.unexpected++;throw Error('Unexpected bypass of saved plan review');},
});
Object.assign(API.workspace,{get:async()=>workspace()});
Object.assign(API.workers,{getStatus:async()=>[worker],retry:async()=>{counts.unexpected++;},cancelAll:async()=>({cancelled:[]})});
bridgeService.isAvailable=()=>false;
useMorpheusStore.setState({currentView:'project',currentProject:project,projects:[project],activeTab:'storyboard',mediaView:'image',workers:[worker],executionState:worker.execution ?? null,storyboardFrames:[frame],timelineFrames:[],entities:[],selectedFrameId:null,pipelineBlocked:null,reports:{},beatFrameSets:[],referenceUploads:[],openOverlays:[]});
createRoot(document.getElementById('e2e-root')!).render(<><p className="offline-note">Offline fixture — mocked API and saved media. No provider calls or live recovery.</p><Navigation/><DetailPanel/></>);
