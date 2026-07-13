import test from 'node:test';
import assert from 'node:assert/strict';
import {
  MapcogSyntaxError,
  parseMapcog,
  serializeMapcog,
} from '../src/mtl/parser.mjs';

const HEADER = 'W seed=73 u=m tod=dusk';

test('parses the corrected ASCII statement surface', () => {
  const source = [
    '# corrected Mapcog 3.1',
    HEADER,
    'R bld(rm=1,kit=1)^2 *',
    'P ch seat1 @1,0,-2 r=90 label="Window Seat"',
    'C beth @seat1 pose=idle label="Beth Carter"',
    'X 2 @seat1',
    'L beth face=Xt1',
    'A @t=4.5 beth sit=seat1 face=Xt1 ~wp(@2,0,-1) ; Xt1 pose=idle',
    'K orbit(seat1,a=15) @t=4.5',
    'M seat1 wd',
    'D mov seat1 @2,0,-2',
    'Q dist(beth,seat1)',
  ].join('\n');
  const ast = parseMapcog(source);
  assert.equal(ast.dialect, 'mapcog-line-0.1.1');
  assert.equal(ast.header.s, 73);
  assert.equal(ast.header.tod, 'dusk');
  assert.equal(ast.statements.length, 11);
  assert.equal(ast.statements.find((item) => item.type === 'place').label, 'Window Seat');
  assert.equal(ast.statements.find((item) => item.type === 'act').clauses.length, 2);
});

test('canonical serialization is byte-idempotent', () => {
  const source = [
    '  W   tod=dusk   seed=73 u=m # fields normalize',
    'P tr grove n=3 @4,0,2 label="Tree"',
    'P ch c1 label="Chair" @0,0,0',
    'K wide(c1) @t=0',
  ].join('\r\n');
  const first = serializeMapcog(parseMapcog(source));
  const second = serializeMapcog(parseMapcog(first));
  assert.equal(first, second);
  assert.match(first, /^W seed=73 u=m tod=dusk\n/u);
  assert.ok(first.indexOf('P ch c1') < first.indexOf('P tr grove'));
});

test('requires W as the first executable line', () => {
  assert.throws(() => parseMapcog('P ch c1\n' + HEADER), MapcogSyntaxError);
});

test('rejects Unicode or uppercase object codes', () => {
  assert.throws(() => parseMapcog(HEADER + '\nP △ thing'), /Invalid object code/);
  assert.throws(() => parseMapcog(HEADER + '\nP CH thing'), /Invalid object code/);
});

test('requires unified key=value act syntax', () => {
  assert.throws(() => parseMapcog(HEADER + '\nA @t=0 beth sit chair1'), /Expected key=value/);
});

test('labels must be quoted strings', () => {
  assert.throws(() => parseMapcog(HEADER + '\nP ch c1 label=Chair'), /label must be a quoted string/);
});

test('syntax errors include a bounded E repair line', () => {
  assert.throws(
    () => parseMapcog(HEADER + '\nP ch'),
    (error) => {
      assert.equal(error.code, 'MCG100');
      assert.match(error.repairLine, /^E P:2 syntax msg=/);
      return true;
    },
  );
});
