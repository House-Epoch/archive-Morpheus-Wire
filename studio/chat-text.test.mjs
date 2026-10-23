import test from 'node:test';
import assert from 'node:assert/strict';
import { parseMarkdown, scrubIds, dropCardStatus, layoutNeutral, nextSteps, imageLead, imageFailReason } from '../src/studio/chat-text.ts';

const inl = text => parseMarkdown(text)[0].inlines;

test('bold, italic, code and links', () => {
  assert.deepEqual(inl('a **b** c'), [{ t: 'text', v: 'a ' }, { t: 'b', c: [{ t: 'text', v: 'b' }] }, { t: 'text', v: ' c' }]);
  assert.deepEqual(inl('__b__'), [{ t: 'b', c: [{ t: 'text', v: 'b' }] }]);
  assert.deepEqual(inl('*i* and _j_'), [{ t: 'i', c: [{ t: 'text', v: 'i' }] }, { t: 'text', v: ' and ' }, { t: 'i', c: [{ t: 'text', v: 'j' }] }]);
  assert.deepEqual(inl('use `x*y`'), [{ t: 'text', v: 'use ' }, { t: 'code', v: 'x*y' }]);
  assert.deepEqual(inl('[Morpheus](https://morpheuswire.com/a)'), [{ t: 'a', href: 'https://morpheuswire.com/a', c: [{ t: 'text', v: 'Morpheus' }] }]);
});

test('a javascript: link stays plain text', () => {
  const r = inl('[click](javascript:alert(1))');
  assert.ok(r.every(x => x.t === 'text'));
  assert.ok(!r.some(x => x.t === 'a'));
  assert.ok(inl('[x](data:text/html,hi)').every(x => x.t === 'text'));
});

test('snake_case is not italic', () => {
  assert.deepEqual(inl('use snake_case_name here'), [{ t: 'text', v: 'use snake_case_name here' }]);
});

test('lists and headings', () => {
  const b = parseMarkdown('# Title\n\n- one\n* two\n\n1. first\n2. second\n\nend');
  assert.equal(b[0].type, 'h');
  assert.equal(b[1].type, 'ul');
  assert.equal(b[1].items.length, 2);
  assert.equal(b[2].type, 'ol');
  assert.equal(b[2].items.length, 2);
  assert.deepEqual(b[2].items[1], [{ t: 'text', v: 'second' }]);
  assert.equal(b[3].type, 'p');
});

test('paragraphs and single newlines', () => {
  const b = parseMarkdown('one\ntwo\n\nthree');
  assert.equal(b.length, 2);
  assert.deepEqual(b[0].inlines, [{ t: 'text', v: 'one' }, { t: 'text', v: '\n' }, { t: 'text', v: 'two' }]);
});

test('unclosed markers stay literal', () => {
  assert.deepEqual(inl('a **b'), [{ t: 'text', v: 'a **b' }]);
  assert.deepEqual(inl('a `b'), [{ t: 'text', v: 'a `b' }]);
});

test('HTML stays a text inline', () => {
  assert.deepEqual(inl('<script>alert(1)</script>'), [{ t: 'text', v: '<script>alert(1)</script>' }]);
});

test('scrubIds: project id becomes the name', () => {
  assert.equal(scrubIds('Opened project_julie_opening now.', { projectId: 'project_julie_opening', projectName: 'Julie Opening' }), 'Opened Julie Opening now.');
  assert.equal(scrubIds('**project_julie_opening** is ready', { projectId: 'project_julie_opening', projectName: 'Julie' }), '**Julie** is ready');
});

test('scrubIds: parentheticals holding only an id', () => {
  assert.equal(scrubIds('Julie (project_x1234) is ready.', {}), 'Julie is ready.');
  assert.equal(scrubIds('The image (id: img_12345) is done.', {}), 'The image is done.');
  assert.equal(scrubIds('The run (`pg_9abcd`) started.', {}), 'The run started.');
});

test('scrubIds: inline code and bare ids', () => {
  assert.equal(scrubIds('Run `pg_9abcd` started.', {}), 'Run started.');
  assert.equal(scrubIds('Run pg_9abcd, then wave_ab12cd.', {}), 'Run, then.');
  assert.equal(scrubIds('Keep `build_graph` and snake_case.', {}), 'Keep `build_graph` and snake_case.');
});

test('scrubIds: tidy', () => {
  assert.equal(scrubIds('A  B ( ) , C', {}), 'A B, C');
  assert.equal(scrubIds('- one\n  - nested', {}), '- one\n  - nested');
});

test('dropCardStatus: removes stale approval sentences', () => {
  assert.equal(dropCardStatus("I'm waiting on the card for your Approve."), '');
  assert.equal(dropCardStatus("Press Approve on the card below when you're ready."), '');
  assert.equal(dropCardStatus('Once you approve, the image will be generated.'), '');
  assert.equal(dropCardStatus("Here is the plan. I'm waiting for your go."), 'Here is the plan.');
});

test('dropCardStatus: drops reassurance sentences', () => {
  assert.equal(dropCardStatus('Nothing is made until you press it.'), '');
  assert.equal(dropCardStatus('The lighthouse image is waiting on the card for your **Approve**. Nothing is made until you press it.'), '');
  assert.equal(dropCardStatus('Two scenes. Nothing is charged yet.'), 'Two scenes.');
});

test('dropCardStatus: multi-sentence lines keep the rest', () => {
  assert.equal(dropCardStatus('Two scenes. Press Approve below! The cost is 5 credits.'), 'Two scenes. The cost is 5 credits.');
  assert.equal(dropCardStatus('**Ready.** Tap approve on the card.'), '**Ready.**');
});

test('dropCardStatus: lists, newlines and empty lines', () => {
  assert.equal(dropCardStatus('Plan:\n- one image\n- Click Approve above.\n1. second\n2. Once you approve it runs.'), 'Plan:\n- one image\n1. second');
  assert.equal(dropCardStatus('A\n\nWhen you approve, it starts.\n\nB'), 'A\n\nB');
  assert.equal(dropCardStatus('A\n\n\n\nB'), 'A\n\nB');
  assert.equal(dropCardStatus('- keep **this** item\n  - nested'), '- keep **this** item\n  - nested');
});

test('dropCardStatus: negative, approved budget stays', () => {
  assert.equal(dropCardStatus('The approved budget covers two scenes.'), 'The approved budget covers two scenes.');
  assert.equal(dropCardStatus('See the card for the cost.'), 'See the card for the cost.');
});

test('a raw tool-name prefix at the start of text is hidden', () => {
  assert.equal(scrubIds('generate_image: Here is your picture'), 'Here is your picture');
  assert.equal(scrubIds('  graph_window:\nHello'), 'Hello');
  assert.equal(scrubIds('Note: keep snake_case_name: as is'), 'Note: keep snake_case_name: as is');
  assert.equal(scrubIds('Hello: world'), 'Hello: world');
});

test('layoutNeutral points graph sentences at the Graph view, leaves other uses alone', () => {
  assert.equal(layoutNeutral("You'll see characters and lines of dialogue appear on the right as it is read."), "You'll see characters and lines of dialogue appear in the Graph view as it is read.");
  assert.equal(layoutNeutral('The graph grows on the right-hand side of the screen.'), 'The graph grows in the Graph view.');
  assert.equal(layoutNeutral('You are on the right track.'), 'You are on the right track.');
  assert.equal(layoutNeutral('Plain text.'), 'Plain text.');
});

test('nextSteps turns a closing offer into short action labels', () => {
  const reply = 'The opening is fully mapped.\n\n**Dialogue:** 16 lines.\n\nNext, I can make a picture of the opening scene or start a short video.';
  assert.deepEqual(nextSteps(reply), ['Make a picture of the opening scene', 'Start a short video']);
  assert.deepEqual(nextSteps('Done. Want me to plan comic pages, make a picture of Julie, or start a short video?'), ['Plan comic pages', 'Make a picture of Julie', 'Start a short video']);
  assert.deepEqual(nextSteps('The opening is fully mapped.'), []);
  assert.deepEqual(nextSteps('Next steps:\n\n- I can do this\n- or that'), []);
  assert.deepEqual(nextSteps(''), []);
});

test('imageLead never speaks of a picture that is not there', () => {
  const said = 'Here is the opening scene: Julie on the platform at dusk, the city behind her.';
  assert.equal(imageLead(said, 'running'), 'Making a picture of the opening scene.');
  assert.equal(imageLead(said, 'failed'), "I couldn't make that picture.");
  assert.equal(imageLead(said, 'stopped'), 'I stopped waiting for that picture.');
  assert.equal(imageLead(said, 'done'), said);
  assert.equal(imageLead("Done! It's ready.", 'running'), 'Making your picture…');
  assert.equal(imageLead('Sure, one moment.', 'running'), 'Sure, one moment.');
});

test('imageFailReason gives one plain reason and never the raw error', () => {
  assert.equal(imageFailReason(null), 'The picture service ran into a problem on its side. No credits were used.');
  assert.equal(imageFailReason('The image was blocked by the content filter. Your credits were returned.'), 'The description was blocked by the content filter. Try plainer wording. No credits were used.');
  assert.equal(imageFailReason('The image service refused the request.'), 'The picture service turned this description down. Try simpler wording. No credits were used.');
  assert.equal(imageFailReason('A reference image could not be read.'), 'A reference picture could not be read. No credits were used.');
});
