/**
 * Cached few-shot SpatialLang examples for the generation agent (Gate H).
 * Five diverse briefs: room, building, city, acts/cameras, repair-style delta.
 */

export const AGENT_EXAMPLES = [
  {
    id: 'room',
    brief: 'A small reading nook with a chair, end table, and floor lamp near a window seat.',
    source: [
      'W seed=73 u=m tod=day',
      'P ch seat @0,0,0 label="Reading Chair"',
      'P et table @1.1,0,0.2 label="End Table"',
      'P fl lamp @-0.8,0,-0.4 label="Floor Lamp"',
      'C beth @seat pose=idle label="Beth Carter"',
      'K @t=0 close(beth)',
    ].join('\n'),
  },
  {
    id: 'building',
    brief: 'A two-story house with kitchen and living room, auto bathroom, furnished.',
    source: [
      'W seed=73 u=m tod=dusk',
      'R hs(rm=1,kit=1,liv=1,bath=auto)^2 *',
      'C ada @kit label="Dr Ada Reyes"',
      'C omar @liv label="Omar Chen"',
      'A @t=0 ada pose=idle face=omar ; omar pose=lean',
      'K @t=0 auto(int)',
      'K @t=0 auto(ext)',
    ].join('\n'),
  },
  {
    id: 'city',
    brief: 'A compact settlement of six houses, one tower, and a plaza with dense streets.',
    source: [
      'W seed=91 u=m tod=day',
      'R city(hs=6,sy=1,pz=1,dn=7)',
      'K @t=0 auto(orb)',
      'K @t=0 wide(city.sy1)',
    ].join('\n'),
  },
  {
    id: 'acts-cameras',
    brief: 'Two researchers by a lab building: one sits, one leans; close and orbit cameras.',
    source: [
      'W seed=73 u=m tod=dusk',
      'P hs lab @0,0,0 s=10,8,4 label="Research Laboratory"',
      'P ch stool @-1.5,0,-3 label="Stool"',
      'C ada @stool pose=sit label="Dr Ada Reyes"',
      'C omar @-0.2,0,-3 pose=lean label="Omar Chen"',
      'A @t=0 ada sit=stool face=omar ; omar pose=lean face=ada',
      'K @t=0 close(ada)',
      'K @t=0 orbit(lab,a=40)',
      'K @t=1 wide(lab)',
    ].join('\n'),
  },
  {
    id: 'repair-delta',
    brief: 'After a first pass, move the truck and delete an extra; keep the lab.',
    source: [
      'W seed=73 u=m tod=day',
      'P hs lab @0,0,0 s=10,8,4 label="Lab"',
      'P tk truck @-6,0,3 label="Utility Truck"',
      'X 2 @lab',
      'D mov truck @-4,0,4',
      'D del Xt2',
      'K @t=0 wide(lab)',
    ].join('\n'),
  },
];

/** Format examples into a system-prompt block. */
export function formatExamplesForPrompt(examples = AGENT_EXAMPLES) {
  const lines = ['Worked examples (copy the statement style, not the labels verbatim):'];
  for (const ex of examples) {
    lines.push('// ' + ex.id + ': ' + ex.brief);
    lines.push(ex.source);
    lines.push('');
  }
  return lines.join('\n').trim();
}

export function exampleIds() {
  return AGENT_EXAMPLES.map((e) => e.id);
}
