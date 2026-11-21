import { it } from 'node:test';
import assert from 'node:assert/strict';
import { createHiggsfieldProviderPort } from '../src/v2/higgsfield-port.mjs';

const relayUrl = 'https://connector.test/mcp';
const apiUrl = 'https://api.test';
const uploadUrl = 'https://storage.test/reference.wav';
const ownerAuthId = 'fixture-owner';
const connector = { provider: 'higgsfield_connector' };
const apiKey = { provider: 'higgsfield_api_key' };
const ok = (body) => Response.json(body);

function recordingProvider({ changeResolution = false, effectPolicy = 'allow', paymentChoice = false } = {}) {
  const requests = [];
  const port = createHiggsfieldProviderPort({
    runProviderEffect: effectPolicy === 'missing' ? null : async (entry) => effectPolicy === 'deny'
      ? { allowed: false, denialCode: 'dark_launch' } : { allowed: true, response: await entry.send(), permitId: 'fixture-permit' },
    apiBaseUrl: apiUrl,
    connectorMcpUrl: relayUrl,
    async resolveCredential(ctx, fn) {
      assert.equal(ctx.ownerAuthId, ownerAuthId);
      return fn({ secret: 'fixture-grant' });
    },
    async fetchImpl(url, options) {
      const method = options.method;
      const headers = new Headers(options.headers);
      const target = String(url);
      if (target === uploadUrl) {
        requests.push({ method, headers, payload: options.body });
        return new Response(null);
      }
      assert.ok(target.startsWith(apiUrl) || target === relayUrl, 'unexpected destination');
      if (method === 'GET') return new Response(null, { status: 405 });
      const rpc = JSON.parse(options.body);
      if (target.startsWith(apiUrl)) {
        requests.push({ method, headers, payload: rpc, target });
        return ok({ request_id: 'rest-job', status: 'queued' });
      }
      const reply = (structuredContent) => ok({
        jsonrpc: '2.0', id: rpc.id, result: { content: [], structuredContent },
      });
      if (rpc.method === 'initialize') {
        return ok({
          jsonrpc: '2.0', id: rpc.id, result: {
            protocolVersion: '2025-06-18', capabilities: { tools: {} },
            serverInfo: { name: 'recorded-higgsfield', version: '1.0.0' },
          },
        });
      }
      if (rpc.method === 'notifications/initialized') return new Response(null, { status: 202 });
      assert.equal(rpc.method, 'tools/call');
      const { name, arguments: args } = rpc.params;
      requests.push({ name, args, headers });
      if (name === 'media_upload') {
        return reply({ uploads: [{
          media_id: 'staged-audio',
          upload_url: uploadUrl,
          method: 'PUT',
          content_type: 'audio/wav',
        }] });
      }
      if (name === 'media_confirm') {
        return reply({ results: [{ media_id: 'staged-audio', type: 'audio', status: 'confirmed' }] });
      }
      if (name === 'jobs_wait') {
        return reply({ jobs: [{
          job_id: 'connector-job', type: 'video', status: 'completed', result_url: 'https://storage.test/clip.mp4',
        }] });
      }
      if (name === 'list_voices') {
        return reply({
          voices: [{ voice_id: 'fixture-voice', voice_type: 'preset', name: 'Fixture voice', preview_url: 'https://storage.test/voice.mp3' }],
          has_more: true,
          next_cursor: 'next-page',
        });
      }
      assert.deepEqual(Object.keys(args), ['params']);
      for (const media of args.params.medias ?? []) {
        assert.ok(['image', 'start_image', 'end_image', 'video', 'audio', 'ref_element'].includes(media.role), 'installed public MCP media role');
        assert.equal(typeof media.value, 'string');
      }
      const { model, resolution, duration } = args.params;
      if(paymentChoice)return reply({unlim_choice:{message:'Choose the account balance explicitly',model}});
      return reply({ results: [{
        id: 'connector-job', model, status: 'queued',
        params: { resolution: changeResolution ? '1k' : resolution, duration },
      }] });
    },
  });
  return { port, requests };
}

it('stages immutable reference bytes and submits all three modalities through the owner connector', async () => {
  const { port, requests } = recordingProvider();
  const bytes = Buffer.from('known audio bytes');
  const staged = await port.uploadMedia({ ownerAuthId, connection: connector, bytes, contentType: 'audio/wav' });
  assert.equal(staged.mediaId, 'staged-audio');
  assert.deepEqual(requests[0].args, { filename: 'reference.wav', content_type: 'audio/wav', method: 'upload_url' });
  assert.equal(requests[1].method, 'PUT');
  assert.deepEqual(requests[1].payload, bytes);
  assert.equal(requests[1].headers.get('authorization'), null);
  assert.deepEqual(requests[2].args, { media_id: 'staged-audio', type: 'audio' });

  const prompt = `${'Stay with the source framing. '.repeat(100)} Final dialogue: We found it.`;
  const job = await port.submitJob({
    ownerAuthId, connection: connector, requestId: 'submit-a', modelId: 'seedance_2_5', kind: 'video',
    payload: {
      prompt, duration: 4, resolution: '1080p',
      image_references: ['staged-location', 'staged-style'],
      video_references: ['staged-previs'],
      audio_references: [staged.mediaId],
    },
  });
  assert.equal(job.status, 'submitted');
  assert.equal(job.providerJobId, 'connector-job');
  const submit = requests[3];
  assert.equal(submit.name, 'generate_video');
  assert.deepEqual(submit.args, { params: {
    model: 'seedance_2_5', mode: 'omni_reference', prompt, duration: 4,
    resolution: '1080p', aspect_ratio: '16:9', bitrate_mode: 'standard', generate_audio: true,
    medias: [
      { role: 'image', value: 'staged-location' },
      { role: 'image', value: 'staged-style' },
      { role: 'video', value: 'staged-previs' },
      { role: 'audio', value: 'staged-audio' },
    ],
  } });
  const readback = await port.pollJob({ ownerAuthId, connection: connector, providerJobId: job.providerJobId });
  assert.deepEqual(requests[4].args, { timeout_seconds: 0, jobs: [{ index: 0, job_id: 'connector-job' }] });
  assert.equal(readback.status, 'completed');
  assert.equal(readback.outputs[0].url, 'https://storage.test/clip.mp4');
});

it('uses the locked image and voice routes and rejects a changed provider resolution', async () => {
  const { port, requests } = recordingProvider({ changeResolution: true });
  const image = { ownerAuthId, requestId: 'submit-image', modelId: 'nano_banana_2_1', kind: 'image', payload: { prompt: 'Two figures at a table' } };
  const unsupported = await port.submitJob({ ...image, connection: apiKey });
  assert.equal(unsupported.code, 'model_requires_higgsfield_connector');
  assert.equal(requests.length, 0);
  const changed = await port.submitJob({ ...image, connection: connector });
  assert.equal(changed.code, 'higgsfield_request_changed');
  assert.equal(changed.providerJobId, 'connector-job');
  assert.equal(requests[0].name, 'generate_image');
  assert.equal(requests[0].args.params.resolution, '4k');

  const list = await port.listVoices({ ownerAuthId, connection: connector, cursor: 'page', size: 10 });
  assert.deepEqual(requests[1].args, { cursor: 'page', size: 10 });
  assert.deepEqual(list, {
    voices: [{ voice_id: 'fixture-voice', voice_type: 'preset', name: 'Fixture voice' }],
    has_more: true,
    next_cursor: 'next-page',
  });
  const voice = { ownerAuthId, requestId: 'submit-voice', modelId: 'text2speech_v2', kind: 'tts', connection: connector };
  await assert.rejects(port.submitJob({ ...voice, payload: { text: 'We found it' } }), { code: 'voice_selection_required' });
  await port.submitJob({ ...voice, payload: { text: 'We found it', voice_type: 'preset', voice_id: 'fixture-voice' } });
  assert.deepEqual(requests[2].args.params, {
    model: 'text2speech_v2', prompt: 'We found it', variant: 'elevenlabs', voice_type: 'preset', voice_id: 'fixture-voice',
  });
});

it('sends full prompts and exact arrays through REST, and fails before submission for unresolved or fractional input', async () => {
  const { port, requests } = recordingProvider();
  const video = { ownerAuthId, requestId: 'submit-rest', modelId: 'seedance_2_5', kind: 'video', connection: apiKey };
  const prompt = `${'Keep the blocking intact. '.repeat(100)} Include the exact final line.`;
  await assert.rejects(port.submitJob({ ...video, payload: { prompt, duration: 3.5 } }), { code: 'invalid_duration' });
  await assert.rejects(port.submitJob({ ...video, payload: {
    prompt, duration: 4, audio_references: ['asset://not-staged'],
  } }), { code: 'unresolved_media_reference' });
  assert.equal(requests.length, 0);

  await port.submitJob({ ...video, payload: {
    prompt, duration: 4, audio_references: ['https://storage.test/dialogue.wav'],
  } });
  assert.equal(requests[0].target, `${apiUrl}/bytedance/seedance-2.5/reference-to-video`);
  assert.equal(requests[0].payload.prompt, prompt);
  assert.deepEqual(requests[0].payload.audio_urls, ['https://storage.test/dialogue.wav']);
  assert.equal(requests[0].headers.get('idempotency-key'), 'submit-rest');
});

it('prepares exact transport without I/O and rejects changed prepared input before sending', async () => {
  const { port, requests } = recordingProvider();
  const command = { ownerAuthId, connection: connector, requestId: 'frozen-a', modelId: 'seedance_2_5', kind: 'video',
    payload: { prompt: '0s-2s: Maya speaks: "Stay." 2s-4s: Maya turns. Do not copy rehearsal labels.',
      duration: 4, image_references: ['location', 'style'], video_references: ['previs'], audio_references: ['dialogue'] } };
  const prepared = port.prepareJob(command);
  assert.equal(requests.length, 0);
  assert.deepEqual(prepared.arguments.params.medias.map(x => x.role), ['image', 'image', 'video', 'audio']);
  assert.equal(prepared.arguments.params.prompt, command.payload.prompt);
  assert.match(prepared.requestDigestSha256, /^[a-f0-9]{64}$/);
  await assert.rejects(port.submitJob({ ...command, expectedRequestDigestSha256: prepared.requestDigestSha256,
    payload: { ...command.payload, prompt: 'Changed words.' } }), { code: 'prepared_request_digest_mismatch' });
  assert.equal(requests.length, 0);
  const result = await port.submitJob({ ...command, expectedRequestDigestSha256: prepared.requestDigestSha256 });
  assert.equal(result.status, 'submitted');
  assert.deepEqual(requests[0].args, prepared.arguments);
});

it('requires a separate Runtime effect permit for generation and reference staging', async () => {
  for (const effectPolicy of ['deny', 'missing']) {
    const { port, requests } = recordingProvider({ effectPolicy });
    const code = effectPolicy === 'deny' ? 'dark_launch' : 'runtime_effect_gateway_unavailable';
    for(const request of [
      {modelId:'seedance_2_5',kind:'video',payload:{prompt:'No provider effect',duration:4}},
      {modelId:'nano_banana_2_1',kind:'image',payload:{prompt:'No provider effect'}},
      {modelId:'text2speech_v2',kind:'tts',payload:{prompt:'No provider effect',voice_type:'preset',voice_id:'chosen_fixture'}},
    ]){
      const result=await port.submitJob({ownerAuthId,connection:connector,requestId:'denied-'+request.kind,...request});
      assert.equal(result.code,code);
    }
    await assert.rejects(port.uploadMedia({ ownerAuthId, connection: connector, bytes: Buffer.from('fixture'), contentType: 'audio/wav' }), { code });
    assert.equal(requests.length, 0);
  }
});
it('rejects diagnostic generation bypasses and embedded connector credentials without sending', async () => {
  const { port, requests } = recordingProvider();
  assert.equal((await port.submitRestDiagnosticImage({})).code, 'diagnostic_model_not_in_registry');
  assert.equal(requests.length, 0);
  assert.throws(() => createHiggsfieldProviderPort({ resolveCredential: async () => {}, connectorMcpUrl: 'https://user:password@connector.test/mcp' }), { code: 'invalid_connector_endpoint' });
});


it('preserves an explicit provider payment choice as known no-job, without choosing or resubmitting',async()=>{
 const {port,requests}=recordingProvider({paymentChoice:true});
 const result=await port.submitJob({ownerAuthId,connection:connector,requestId:'choice_fixture',modelId:'nano_banana_2_1',kind:'image',payload:{prompt:'Direction fixture'}});
 assert.equal(result.status,'rejected');assert.equal(result.code,'higgsfield_payment_choice_required');assert.equal(result.providerJobId,undefined);
 assert.equal(requests.filter(x=>x.name==='generate_image').length,1);assert.equal(requests.find(x=>x.name==='generate_image').args.params.use_unlim,undefined);
});
