// Explicit component fixtures. The live proof uses native Harbor Light data.
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, afterEach, expect, it, vi } from 'vitest';
import { GraphNavigator } from './GraphNavigator';
import { layoutGraph, type NavigatorData } from './navigatorData';
const data: NavigatorData={projectId:'fixture',revision:2,status:'ready',nodes:[{id:'mara',kind:'characters',name:'Mara',description:'Keeper',time_points:['time_point_0001']}],timePoints:[{id:'time_point_0001',kind:'time_point',text:'Mara lights the lantern.'}],edges:[],media:[{media_id:'image',mime_type:'image/png',clean_path:'media/mara.png',available:true,width:1600,height:900}],links:[{link_id:'l',media_id:'image',node:'mara',role:'icon',is_current:true}],sources:[],flags:[]};
beforeEach(()=>{cleanup();vi.stubGlobal('ResizeObserver',class {observe(){}disconnect(){}});});
afterEach(()=>{cleanup();vi.unstubAllGlobals();});
it('navigates native nodes, slices, media, zoom and scope without a dead end',()=>{
  render(<GraphNavigator data={data} projectId="fixture"/>);
  fireEvent.click(screen.getByRole('button',{name:'characters: Mara'}));
  expect(screen.getByText('Mara lights the lantern.')).toBeTruthy();
  expect(screen.getByRole('img',{name:'icon'}).getAttribute('src')).toContain('media/mara.png');
  fireEvent.change(screen.getByLabelText('Graph zoom'),{target:{value:'120'}});
  expect(screen.getByText('120%')).toBeTruthy();
  fireEvent.change(screen.getByLabelText('Story scope'),{target:{value:'1'}});
  fireEvent.click(screen.getByRole('button',{name:'← Node track'}));
  expect(screen.getByRole('heading',{name:'Node track'})).toBeTruthy();
});
it('preserves old coordinates on addition and keeps rectangles separated',()=>{
  const a={id:'a',kind:'characters'},b={id:'b',kind:'time_point'},sizes=new Map([['a',{width:104,height:104}],['b',{width:210,height:120}]]);
  const first=layoutGraph([a],[],new Map(),700,sizes);
  const next=layoutGraph([a,b],[{parent_id:'a',child_id:'b'}],first,700,sizes);
  expect(next.get('a')).toEqual(first.get('a'));
  const x=next.get('a')!,y=next.get('b')!;
  expect(Math.abs(x.x-y.x)>=(x.width+y.width)/2+32||Math.abs(x.y-y.y)>=(x.height+y.height)/2+38).toBe(true);
});
