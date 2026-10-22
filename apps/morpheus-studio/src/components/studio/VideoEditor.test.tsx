// Component-only IPC/player fixtures. Real media rendering is proven by phase6-clickthrough.cjs.
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, afterEach, expect, it, vi } from 'vitest';
import { VideoEditor } from './VideoEditor';
import type { NavigatorData } from './navigatorData';
import type { Timeline } from '../../video/types';
vi.mock('@remotion/player',()=>({Player:()=> <div>Player fixture</div>}));
const initial: Timeline={version:1,revision:0,width:1280,height:720,fps:30,tracks:[{id:'v1',kind:'video',name:'Video 1',muted:false}],clips:[{id:'c',trackId:'v1',kind:'image',path:'media/test.png',name:'Test image',start:0,trim:0,duration:90,volume:1}]};
const data:NavigatorData={projectId:'fixture',revision:1,status:'ready',nodes:[],timePoints:[],edges:[],media:[],links:[],sources:[],flags:[]};
beforeEach(cleanup);afterEach(()=>{cleanup();vi.unstubAllGlobals();});
it('edits, saves, then undoes and saves against the actual disk revision',async()=>{
  let disk=structuredClone(initial);
  const save=vi.fn(async(_root:string,t:Timeline,expected:number)=>{if(expected!==disk.revision)throw new Error('stale');disk={...t,revision:expected+1};return disk;});
  window.electronAPI={videoRead:async()=>disk,videoSave:save,videoTasks:async()=>[]} as unknown as ElectronAPI;
  render(<VideoEditor projectDir="fixture" projectId="fixture" data={data}/>);
  fireEvent.click(await screen.findByRole('button',{name:'Test image'}));
  fireEvent.change(screen.getByLabelText('Clip duration'),{target:{value:'60'}});
  fireEvent.click(screen.getByRole('button',{name:'Save edit'}));
  await waitFor(()=>expect(disk.revision).toBe(1));
  fireEvent.click(screen.getByRole('button',{name:'Undo'}));
  fireEvent.click(screen.getByRole('button',{name:'Save edit'}));
  await waitFor(()=>expect(disk.revision).toBe(2));
  expect(disk.clips[0].duration).toBe(90);
});
