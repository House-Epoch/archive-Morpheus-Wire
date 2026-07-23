import test from 'node:test';
import assert from 'node:assert/strict';
import {
  SpatialLangSyntaxError,
  parseSpatialLang,
  serializeSpatialLang,
} from '../src/mtl/parser.mjs';

const HEADER = 'W seed=73 u=m tod=dusk';

test('parses the corrected ASCII statement surface', () => {
  const source = [
    '# corrected SpatialLang 3.1',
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
  const ast = parseSpatialLang(source);
  assert.equal(ast.dialect, 'spatiallang-line-0.1.1');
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
  const first = serializeSpatialLang(parseSpatialLang(source));
  const second = serializeSpatialLang(parseSpatialLang(first));
  assert.equal(first, second);
  assert.match(first, /^W seed=73 u=m tod=dusk\n/u);
  assert.ok(first.indexOf('P ch c1') < first.indexOf('P tr grove'));
});

test('requires W as the first executable line', () => {
  assert.throws(() => parseSpatialLang('P ch c1\n' + HEADER), SpatialLangSyntaxError);
});

test('rejects Unicode or uppercase object codes', () => {
  assert.throws(() => parseSpatialLang(HEADER + '\nP △ thing'), /Invalid object code/);
  assert.throws(() => parseSpatialLang(HEADER + '\nP CH thing'), /Invalid object code/);
});

test('requires unified key=value act syntax', () => {
  assert.throws(() => parseSpatialLang(HEADER + '\nA @t=0 beth sit chair1'), /Expected key=value/);
});

test('labels must be quoted strings', () => {
  assert.throws(() => parseSpatialLang(HEADER + '\nP ch c1 label=Chair'), /label must be a quoted string/);
});

test('syntax errors include a bounded E repair line', () => {
  assert.throws(
    () => parseSpatialLang(HEADER + '\nP ch'),
    (error) => {
      assert.equal(error.code, 'MCG100');
      assert.match(error.repairLine, /^E! P:2 syntax msg=/);
      return true;
    },
  );
});
