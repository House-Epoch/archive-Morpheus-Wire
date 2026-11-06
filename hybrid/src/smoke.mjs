const KEY = process.env.OPENAI_API_KEY || process.env.OPENAI_API;
const r = await fetch('https://api.openai.com/v1/chat/completions', { method: 'POST', headers: { Authorization: 'Bearer ' + KEY, 'Content-Type': 'application/json' },
  body: JSON.stringify({ model: 'gpt-6-luna', reasoning_effort: 'low', messages: [{ role: 'system', content: 'Answer as JSON.' }, { role: 'user', content: 'Say {"ok":true}' }],
    response_format: { type: 'json_schema', json_schema: { name: 'ok', strict: true, schema: { type: 'object', properties: { ok: { type: 'boolean' } }, required: ['ok'], additionalProperties: false } } } }) });
const j = await r.json(); delete j.choices?.[0]?.message?.refusal;
console.log(r.status, JSON.stringify({ model: j.model, usage: j.usage, service_tier: j.service_tier, content: j.choices?.[0]?.message?.content, err: j.error }, null, 1));
for (const [k, v] of r.headers) if (/ratelimit|openai|processing/i.test(k)) console.log(k, v);
