import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { buildTimePointId } from '../service/level_contract.mjs';
import { buildPipeline, instructionsForStage, reinforceResponse } from '../service/pipeline.mjs';
import { ROLE_REINFORCEMENT, WORKSPACE_REINFORCEMENT } from '../service/schema_mode.mjs';

const points = count => Array.from({ length: count }, (_, index) => ({ id: buildTimePointId(index + 1) }));

test('61 source points extract individually and use paired 30-point cleanup/development windows', () => {
  const source = points(61), pipeline = buildPipeline({ kind: 'initial_source', time_points: source });
  assert.equal(pipeline.jobs.length, 70);
  assert.deepEqual(pipeline.jobs.slice(0, 61), source.map(point => ({ stage: 'extract', time_points: [point.id] })));
  assert.deepEqual(pipeline.jobs.slice(61).map(job => [job.stage, job.time_points.length]), [
    ['cleanup', 30], ['development', 30], ['cleanup', 30], ['development', 30], ['cleanup', 1], ['development', 1],
    ['validation', 61], ['living', 61], ['completion_validation', 61],
  ]);
  assert.deepEqual(pipeline.jobs[61].time_points, pipeline.jobs[62].time_points);
  assert.deepEqual(pipeline.jobs[63].time_points, pipeline.jobs[64].time_points);
  assert.deepEqual(pipeline.jobs[65].time_points, ['time_point_0061']);
});

test('additional source runs the same window passes then rehydrates before completion validation', () => {
  const pipeline = buildPipeline({ kind: 'additional_source', time_points: [{ id: 'time_point_0042' }] });
  assert.deepEqual(pipeline.jobs.map(job => job.stage), ['extract', 'cleanup', 'development', 'validation', 'rehydrate', 'completion_validation']);
  assert.ok(pipeline.jobs.every(job => job.time_points[0] === 'time_point_0042'));
  assert.throws(() => buildPipeline({ kind: 'initial_source', time_points: [{ id: 'T_0001' }] }), { message: 'INVALID_TIME_POINTS' });
  assert.throws(() => buildPipeline({ kind: 'initial_source', time_points: points(1).concat(points(1)) }), { message: 'INVALID_TIME_POINTS' });
});

test('served ingest skills preserve exact master bodies and append required reinforcement', () => {
  const master = readFileSync(new URL('../docs/samo/10-skills-verbatim.md', import.meta.url), 'utf8');
  const slots = [['2','extract','stage_extract.md'],['3','cleanup','stage_cleanup.md'],['3B','development','stage_development.md'],['4','living','living_stage.md'],['5','rehydrate','rehydrate.md']];
  for (const [slot,stage,file] of slots) {
    const section = master.split(new RegExp('^## SLOT ' + slot + ' [^\\r\\n]+\\r?\\n\\r?\\n', 'm'))[1];
    assert.ok(section, 'master section ' + slot);
    const body = section.split(/\r?\nBUILD NOTES/)[0];
    const skill = readFileSync(new URL('../skill/' + file, import.meta.url), 'utf8');
    assert.equal(skill, body, file + ' must preserve the complete body exactly');
    assert.equal(instructionsForStage(stage), body + '\n\n' + ROLE_REINFORCEMENT + '\n\n' + WORKSPACE_REINFORCEMENT);
  }
  const agentSection = master.split(/^## SLOT 1 [^\r\n]+\r?\n\r?\n/m)[1].split(/\r?\nBUILD NOTES/)[0];
  assert.equal(readFileSync(new URL('../skill/AGENT.md', import.meta.url), 'utf8'), agentSection);
  const roleSection = master.slice(master.indexOf('### ROLE + SOUL REINFORCEMENT'));
  assert.equal(ROLE_REINFORCEMENT, roleSection.split('"')[1]);
  const workspaceStart = master.indexOf('WORKSPACES: a project holds');
  assert.equal(WORKSPACE_REINFORCEMENT, master.slice(workspaceStart, master.indexOf('OPENING A WORKSPACE', workspaceStart)).replace(/\r?\n$/, ''));
  assert.match(reinforceResponse({ run: 'run_1700000000000_0001' }).reinforcement, /WORKSPACES:.*\r?\nSEAMS:/);
});
