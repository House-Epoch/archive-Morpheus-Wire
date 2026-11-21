import {describe,it,expect} from 'vitest';
import {buildXaiReferenceRequest,xaiReportedCost,downloadXaiVideo} from './video-provider.js';
describe('documented exact xAI reference-only request (no paid calls)',()=>{
 const request={model:'grok-imagine-video-1.5',prompt:'Approved source-grounded prompt.',reference_images:[{url:'data:image/png;base64,YWJj'}],duration:8,resolution:'720p',aspect_ratio:'16:9'};
 it('does not let references pretend to include animatic or predecessor video',()=>{
  expect(buildXaiReferenceRequest(request).model).toBe('grok-imagine-video-1.5');expect(()=>buildXaiReferenceRequest({...request,model:'grok-imagine-video'})).toThrow();expect(()=>buildXaiReferenceRequest({...request,video:{url:'https://example.com/animatic.mp4'}})).toThrow();expect(()=>buildXaiReferenceRequest({...request,predecessor_video:'arbitrary'})).toThrow();expect(()=>buildXaiReferenceRequest({...request,reference_images:Array.from({length:8},()=>request.reference_images[0])})).toThrow();
 });
 it('converts actual provider USD ticks and leaves missing cost unknown',()=>{
  expect(xaiReportedCost({cost_in_usd_ticks:500000000})).toBe(0.05);expect(xaiReportedCost(undefined)).toBe(null);expect(xaiReportedCost({cost_in_usd_ticks:-1})).toBe(null);expect(xaiReportedCost({cost_in_usd_ticks:0})).toBe(0);
 });
 it('refuses non-provider output locations without requesting their content',async()=>{
  await expect(downloadXaiVideo('https://example.com/result.mp4')).rejects.toThrow('xai_output_host_invalid');await expect(downloadXaiVideo('http://vidgen.x.ai/result.mp4')).rejects.toThrow('xai_output_host_invalid');
 });
});
