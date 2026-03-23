/**
 * VERB DICTIONARY MAPPER
 *
 * Maps prose verbs to the 56 canonical controlled verbs.
 * Structure: Record<ControlledVerb, Set<string>> for O(1) lookup per verb.
 *
 * Writers use thousands of verbs. This mapper funnels them to the canonical set.
 * The compiler always stores the CANONICAL verb; the IR preserves the ORIGINAL.
 */

import type { ControlledVerb, BeatType } from '../../types/v2/beats.js';
import { VERB_TO_TYPE } from '../../types/v2/beats.js';

// ============================================================
// SYNONYM SETS
// ============================================================

/**
 * Each canonical verb maps to a Set of synonyms for O(1) lookup.
 * When a prose verb matches a synonym, the canonical verb is used.
 */
export const VERB_SYNONYMS: Record<ControlledVerb, Set<string>> = {
  // --- ACTION (22) ---
  MOVE: new Set([
    'walk', 'walks', 'walked', 'walking',
    'run', 'runs', 'ran', 'running',
    'sprint', 'sprints', 'sprinted', 'sprinting',
    'dash', 'dashes', 'dashed', 'dashing',
    'crawl', 'crawls', 'crawled', 'crawling',
    'jump', 'jumps', 'jumped', 'jumping',
    'step', 'steps', 'stepped', 'stepping',
    'stumble', 'stumbles', 'stumbled', 'stumbling',
    'creep', 'creeps', 'crept', 'creeping',
    'stride', 'strides', 'strode', 'striding',
    'march', 'marches', 'marched', 'marching',
    'rush', 'rushes', 'rushed', 'rushing',
    'wander', 'wanders', 'wandered', 'wandering',
    'pace', 'paces', 'paced', 'pacing',
    'hurry', 'hurries', 'hurried', 'hurrying',
    'travel', 'travels', 'traveled', 'travelling',
    'go', 'goes', 'went', 'going',
    'come', 'comes', 'came', 'coming',
    'approach', 'approaches', 'approached', 'approaching',
    'advance', 'advances', 'advanced', 'advancing',
    'retreat', 'retreats', 'retreated', 'retreating',
    'climb', 'climbs', 'climbed', 'climbing',
    'descend', 'descends', 'descended', 'descending',
    'swim', 'swims', 'swam', 'swimming',
    'fly', 'flies', 'flew', 'flying',
    'ride', 'rides', 'rode', 'riding',
    'drive', 'drives', 'drove', 'driving',
    'move', 'moves', 'moved', 'moving',
  ]),

  TAKE: new Set([
    'take', 'takes', 'took', 'taking',
    'grab', 'grabs', 'grabbed', 'grabbing',
    'seize', 'seizes', 'seized', 'seizing',
    'snatch', 'snatches', 'snatched', 'snatching',
    'pick', 'picks', 'picked', 'picking',
    'claim', 'claims', 'claimed', 'claiming',
    'steal', 'steals', 'stole', 'stealing',
    'collect', 'collects', 'collected', 'collecting',
    'gather', 'gathers', 'gathered', 'gathering',
    'retrieve', 'retrieves', 'retrieved', 'retrieving',
    'acquire', 'acquires', 'acquired', 'acquiring',
  ]),

  GIVE: new Set([
    'give', 'gives', 'gave', 'giving',
    'hand', 'hands', 'handed', 'handing',
    'offer', 'offers', 'offered', 'offering',
    'pass', 'passes', 'passed', 'passing',
    'present', 'presents', 'presented', 'presenting',
    'deliver', 'delivers', 'delivered', 'delivering',
    'bestow', 'bestows', 'bestowed', 'bestowing',
    'toss', 'tosses', 'tossed', 'tossing',
    'throw', 'throws', 'threw', 'throwing',
    'lend', 'lends', 'lent', 'lending',
    'share', 'shares', 'shared', 'sharing',
  ]),

  USE: new Set([
    'use', 'uses', 'used', 'using',
    'draw', 'draws', 'drew', 'drawing',
    'wield', 'wields', 'wielded', 'wielding',
    'activate', 'activates', 'activated', 'activating',
    'operate', 'operates', 'operated', 'operating',
    'employ', 'employs', 'employed', 'employing',
    'utilize', 'utilizes', 'utilized', 'utilizing',
    'brandish', 'brandishes', 'brandished', 'brandishing',
    'swing', 'swings', 'swung', 'swinging',
    'aim', 'aims', 'aimed', 'aiming',
    'fire', 'fires', 'fired', 'firing',
    'pull', 'pulls', 'pulled', 'pulling',
    'push', 'pushes', 'pushed', 'pushing',
    'lift', 'lifts', 'lifted', 'lifting',
    'carry', 'carries', 'carried', 'carrying',
    'hold', 'holds', 'held', 'holding',
    'grip', 'grips', 'gripped', 'gripping',
    'clutch', 'clutches', 'clutched', 'clutching',
  ]),

  ATTACK: new Set([
    'attack', 'attacks', 'attacked', 'attacking',
    'hit', 'hits', 'hitting',
    'strike', 'strikes', 'struck', 'striking',
    'slash', 'slashes', 'slashed', 'slashing',
    'punch', 'punches', 'punched', 'punching',
    'stab', 'stabs', 'stabbed', 'stabbing',
    'kick', 'kicks', 'kicked', 'kicking',
    'shove', 'shoves', 'shoved', 'shoving',
    'fight', 'fights', 'fought', 'fighting',
    'shoot', 'shoots', 'shot', 'shooting',
    'bite', 'bites', 'bit', 'biting',
    'claw', 'claws', 'clawed', 'clawing',
    'charge', 'charges', 'charged', 'charging',
    'slam', 'slams', 'slammed', 'slamming',
    'smash', 'smashes', 'smashed', 'smashing',
    'tackle', 'tackles', 'tackled', 'tackling',
    'lunge', 'lunges', 'lunged', 'lunging',
    'ambush', 'ambushes', 'ambushed', 'ambushing',
    'wound', 'wounds', 'wounded', 'wounding',
  ]),

  DEFEND: new Set([
    'defend', 'defends', 'defended', 'defending',
    'block', 'blocks', 'blocked', 'blocking',
    'parry', 'parries', 'parried', 'parrying',
    'shield', 'shields', 'shielded', 'shielding',
    'dodge', 'dodges', 'dodged', 'dodging',
    'protect', 'protects', 'protected', 'protecting',
    'guard', 'guards', 'guarded', 'guarding',
    'resist', 'resists', 'resisted', 'resisting',
    'deflect', 'deflects', 'deflected', 'deflecting',
    'evade', 'evades', 'evaded', 'evading',
    'duck', 'ducks', 'ducked', 'ducking',
  ]),

  CREATE: new Set([
    'create', 'creates', 'created', 'creating',
    'make', 'makes', 'made', 'making',
    'craft', 'crafts', 'crafted', 'crafting',
    'forge', 'forges', 'forged', 'forging',
    'construct', 'constructs', 'constructed', 'constructing',
    'assemble', 'assembles', 'assembled', 'assembling',
    'compose', 'composes', 'composed', 'composing',
    'invent', 'invents', 'invented', 'inventing',
    'design', 'designs', 'designed', 'designing',
    'produce', 'produces', 'produced', 'producing',
    'write', 'writes', 'wrote', 'writing',
    'paint', 'paints', 'painted', 'painting',
    'cook', 'cooks', 'cooked', 'cooking',
    'brew', 'brews', 'brewed', 'brewing',
  ]),

  DESTROY: new Set([
    'destroy', 'destroys', 'destroyed', 'destroying',
    'demolish', 'demolishes', 'demolished', 'demolishing',
    'shatter', 'shatters', 'shattered', 'shattering',
    'crush', 'crushes', 'crushed', 'crushing',
    'wreck', 'wrecks', 'wrecked', 'wrecking',
    'ruin', 'ruins', 'ruined', 'ruining',
    'tear', 'tears', 'tore', 'tearing',
    'rip', 'rips', 'ripped', 'ripping',
    'burn', 'burns', 'burned', 'burning',
    'explode', 'explodes', 'exploded', 'exploding',
    'annihilate', 'annihilates', 'annihilated', 'annihilating',
    'erase', 'erases', 'erased', 'erasing',
    'obliterate', 'obliterates', 'obliterated', 'obliterating',
  ]),

  OBSERVE: new Set([
    'observe', 'observes', 'observed', 'observing',
    'watch', 'watches', 'watched', 'watching',
    'see', 'sees', 'saw', 'seeing',
    'notice', 'notices', 'noticed', 'noticing',
    'hear', 'hears', 'heard', 'hearing',
    'smell', 'smells', 'smelled', 'smelling',
    'sense', 'senses', 'sensed', 'sensing',
    'glimpse', 'glimpses', 'glimpsed', 'glimpsing',
    'spot', 'spots', 'spotted', 'spotting',
    'perceive', 'perceives', 'perceived', 'perceiving',
    'scan', 'scans', 'scanned', 'scanning',
    'gaze', 'gazes', 'gazed', 'gazing',
    'stare', 'stares', 'stared', 'staring',
    'peer', 'peers', 'peered', 'peering',
    'glance', 'glances', 'glanced', 'glancing',
    'examine', 'examines', 'examined', 'examining',
    'inspect', 'inspects', 'inspected', 'inspecting',
    'look', 'looks', 'looked', 'looking',
    'eye', 'eyes', 'eyed', 'eyeing',
    'listen', 'listens', 'listened', 'listening',
    'overhear', 'overhears', 'overheard', 'overhearing',
  ]),

  ENTER: new Set([
    'enter', 'enters', 'entered', 'entering',
    'arrive', 'arrives', 'arrived', 'arriving',
    'appear', 'appears', 'appeared', 'appearing',
    'join', 'joins', 'joined', 'joining',
    'return', 'returns', 'returned', 'returning',
    'emerge', 'emerges', 'emerged', 'emerging',
  ]),

  EXIT: new Set([
    'exit', 'exits', 'exited', 'exiting',
    'leave', 'leaves', 'left', 'leaving',
    'depart', 'departs', 'departed', 'departing',
    'disappear', 'disappears', 'disappeared', 'disappearing',
    'vanish', 'vanishes', 'vanished', 'vanishing',
    'withdraw', 'withdraws', 'withdrew', 'withdrawing',
    'storm', 'storms', 'stormed', 'storming',
  ]),

  REVEAL: new Set([
    'reveal', 'reveals', 'revealed', 'revealing',
    'uncover', 'uncovers', 'uncovered', 'uncovering',
    'expose', 'exposes', 'exposed', 'exposing',
    'show', 'shows', 'showed', 'showing',
    'display', 'displays', 'displayed', 'displaying',
    'disclose', 'discloses', 'disclosed', 'disclosing',
    'unveil', 'unveils', 'unveiled', 'unveiling',
    'discover', 'discovers', 'discovered', 'discovering',
    'find', 'finds', 'found', 'finding',
    'open', 'opens', 'opened', 'opening',
  ]),

  CONCEAL: new Set([
    'conceal', 'conceals', 'concealed', 'concealing',
    'hide', 'hides', 'hid', 'hiding',
    'cover', 'covers', 'covered', 'covering',
    'mask', 'masks', 'masked', 'masking',
    'disguise', 'disguises', 'disguised', 'disguising',
    'bury', 'buries', 'buried', 'burying',
    'suppress', 'suppresses', 'suppressed', 'suppressing',
    'cloak', 'cloaks', 'cloaked', 'cloaking',
  ]),

  PURSUE: new Set([
    'pursue', 'pursues', 'pursued', 'pursuing',
    'chase', 'chases', 'chased', 'chasing',
    'follow', 'follows', 'followed', 'following',
    'track', 'tracks', 'tracked', 'tracking',
    'hunt', 'hunts', 'hunted', 'hunting',
    'stalk', 'stalks', 'stalked', 'stalking',
    'tail', 'tails', 'tailed', 'tailing',
    'seek', 'seeks', 'sought', 'seeking',
  ]),

  FLEE: new Set([
    'flee', 'flees', 'fled', 'fleeing',
    'escape', 'escapes', 'escaped', 'escaping',
    'run away', 'bolt', 'bolts', 'bolted', 'bolting',
    'scatter', 'scatters', 'scattered', 'scattering',
    'panic', 'panics', 'panicked', 'panicking',
    'cower', 'cowers', 'cowered', 'cowering',
    'scramble', 'scrambles', 'scrambled', 'scrambling',
  ]),

  TOUCH: new Set([
    'touch', 'touches', 'touched', 'touching',
    'caress', 'caresses', 'caressed', 'caressing',
    'stroke', 'strokes', 'stroked', 'stroking',
    'embrace', 'embraces', 'embraced', 'embracing',
    'hug', 'hugs', 'hugged', 'hugging',
    'kiss', 'kisses', 'kissed', 'kissing',
    'pat', 'pats', 'patted', 'patting',
    'squeeze', 'squeezes', 'squeezed', 'squeezing',
    'grasp', 'grasps', 'grasped', 'grasping',
    'feel', 'feels', 'felt', 'feeling', // physical feel (touch context)
  ]),

  BREAK: new Set([
    'break', 'breaks', 'broke', 'breaking',
    'snap', 'snaps', 'snapped', 'snapping',
    'crack', 'cracks', 'cracked', 'cracking',
    'split', 'splits', 'splitting',
    'fracture', 'fractures', 'fractured', 'fracturing',
    'bend', 'bends', 'bent', 'bending',
    'damage', 'damages', 'damaged', 'damaging',
    'sever', 'severs', 'severed', 'severing',
    'cut', 'cuts', 'cutting',
  ]),

  BUILD: new Set([
    'build', 'builds', 'built', 'building',
    'repair', 'repairs', 'repaired', 'repairing',
    'fix', 'fixes', 'fixed', 'fixing',
    'restore', 'restores', 'restored', 'restoring',
    'reconstruct', 'reconstructs', 'reconstructed', 'reconstructing',
    'mend', 'mends', 'mended', 'mending',
    'erect', 'erects', 'erected', 'erecting',
    'set up', 'sets up', 'setting up',
    'install', 'installs', 'installed', 'installing',
  ]),

  SEARCH: new Set([
    'search', 'searches', 'searched', 'searching',
    'explore', 'explores', 'explored', 'exploring',
    'investigate', 'investigates', 'investigated', 'investigating',
    'probe', 'probes', 'probed', 'probing',
    'dig', 'digs', 'dug', 'digging',
    'rummage', 'rummages', 'rummaged', 'rummaging',
    'ransack', 'ransacks', 'ransacked', 'ransacking',
    'scour', 'scours', 'scoured', 'scouring',
  ]),

  WAIT: new Set([
    'wait', 'waits', 'waited', 'waiting',
    'pause', 'pauses', 'paused', 'pausing',
    'hesitate', 'hesitates', 'hesitated', 'hesitating',
    'linger', 'lingers', 'lingered', 'lingering',
    'stand', 'stands', 'stood', 'standing',
    'remain', 'remains', 'remained', 'remaining',
    'sit', 'sits', 'sat', 'sitting',
    'rest', 'rests', 'rested', 'resting',
    'freeze', 'freezes', 'froze', 'freezing',
    'halt', 'halts', 'halted', 'halting',
    'stop', 'stops', 'stopped', 'stopping',
  ]),

  EXPRESS: new Set([
    'express', 'expresses', 'expressed', 'expressing',
    'glare', 'glares', 'glared', 'glaring',
    'nod', 'nods', 'nodded', 'nodding',
    'sigh', 'sighs', 'sighed', 'sighing',
    'smirk', 'smirks', 'smirked', 'smirking',
    'gesture', 'gestures', 'gestured', 'gesturing',
    'shrug', 'shrugs', 'shrugged', 'shrugging',
    'wince', 'winces', 'winced', 'wincing',
    'flinch', 'flinches', 'flinched', 'flinching',
    'grin', 'grins', 'grinned', 'grinning',
    'scoff', 'scoffs', 'scoffed', 'scoffing',
    'smile', 'smiles', 'smiled', 'smiling',
    'frown', 'frowns', 'frowned', 'frowning',
    'grimace', 'grimaces', 'grimaced', 'grimacing',
    'sneer', 'sneers', 'sneered', 'sneering',
    'wave', 'waves', 'waved', 'waving',
    'point', 'points', 'pointed', 'pointing',
    'beckon', 'beckons', 'beckoned', 'beckoning',
    'bow', 'bows', 'bowed', 'bowing',
    'salute', 'salutes', 'saluted', 'saluting',
    'laugh', 'laughs', 'laughed', 'laughing',
    'cry', 'cries', 'cried', 'crying',
    'weep', 'weeps', 'wept', 'weeping',
    'scream', 'screams', 'screamed', 'screaming',
    'growl', 'growls', 'growled', 'growling',
    'groan', 'groans', 'groaned', 'groaning',
    'moan', 'moans', 'moaned', 'moaning',
    'gasp', 'gasps', 'gasped', 'gasping',
    'sob', 'sobs', 'sobbed', 'sobbing',
    'chuckle', 'chuckles', 'chuckled', 'chuckling',
    'snort', 'snorts', 'snorted', 'snorting',
  ]),

  LOSE: new Set([
    'lose', 'loses', 'lost', 'losing',
    'drop', 'drops', 'dropped', 'dropping',
    'discard', 'discards', 'discarded', 'discarding',
    'misplace', 'misplaces', 'misplaced', 'misplacing',
    'shed', 'sheds', 'shedding',
    'release', 'releases', 'released', 'releasing',
    'dump', 'dumps', 'dumped', 'dumping',
    'abandon', 'abandons', 'abandoned', 'abandoning',
    'forfeit', 'forfeits', 'forfeited', 'forfeiting',
    'surrender', 'surrenders', 'surrendered', 'surrendering',
  ]),

  // --- DIALOGUE (10) ---
  SAY: new Set([
    'say', 'says', 'said', 'saying',
    'tell', 'tells', 'told', 'telling',
    'speak', 'speaks', 'spoke', 'speaking',
    'state', 'states', 'stated', 'stating',
    'reply', 'replies', 'replied', 'replying',
    'respond', 'responds', 'responded', 'responding',
    'answer', 'answers', 'answered', 'answering',
    'remark', 'remarks', 'remarked', 'remarking',
    'comment', 'comments', 'commented', 'commenting',
    'declare', 'declares', 'declared', 'declaring',
    'announce', 'announces', 'announced', 'announcing',
    'explain', 'explains', 'explained', 'explaining',
    'add', 'adds', 'added', 'adding',
    'continue', 'continues', 'continued', 'continuing',
    'note', 'notes', 'noted', 'noting',
    'mention', 'mentions', 'mentioned', 'mentioning',
    'begin', 'begins', 'began', 'beginning',
    'interject', 'interjects', 'interjected', 'interjecting',
    'retort', 'retorts', 'retorted', 'retorting',
  ]),

  ASK: new Set([
    'ask', 'asks', 'asked', 'asking',
    'question', 'questions', 'questioned', 'questioning',
    'inquire', 'inquires', 'inquired', 'inquiring',
    'wonder', 'wonders', 'wondered', 'wondering',
    'demand', 'demands', 'demanded', 'demanding',
    'probe', 'probes', 'probed', 'probing',
    'query', 'queries', 'queried', 'querying',
  ]),

  COMMAND: new Set([
    'command', 'commands', 'commanded', 'commanding',
    'order', 'orders', 'ordered', 'ordering',
    'instruct', 'instructs', 'instructed', 'instructing',
    'direct', 'directs', 'directed', 'directing',
    'decree', 'decrees', 'decreed', 'decreeing',
    'dictate', 'dictates', 'dictated', 'dictating',
    'bark', 'barks', 'barked', 'barking',
    'snap', 'snaps', 'snapped', 'snapping',
  ]),

  WHISPER: new Set([
    'whisper', 'whispers', 'whispered', 'whispering',
    'mutter', 'mutters', 'muttered', 'muttering',
    'murmur', 'murmurs', 'murmured', 'murmuring',
    'breathe', 'breathes', 'breathed', 'breathing',
    'hiss', 'hisses', 'hissed', 'hissing',
    'mumble', 'mumbles', 'mumbled', 'mumbling',
  ]),

  SHOUT: new Set([
    'shout', 'shouts', 'shouted', 'shouting',
    'yell', 'yells', 'yelled', 'yelling',
    'scream', 'screams', 'screamed', 'screaming',
    'roar', 'roars', 'roared', 'roaring',
    'bellow', 'bellows', 'bellowed', 'bellowing',
    'cry out', 'cries out', 'cried out',
    'exclaim', 'exclaims', 'exclaimed', 'exclaiming',
    'holler', 'hollers', 'hollered', 'hollering',
    'shriek', 'shrieks', 'shrieked', 'shrieking',
  ]),

  PLEAD: new Set([
    'plead', 'pleads', 'pleaded', 'pleading',
    'beg', 'begs', 'begged', 'begging',
    'implore', 'implores', 'implored', 'imploring',
    'entreat', 'entreats', 'entreated', 'entreating',
    'beseech', 'beseeches', 'beseeched', 'beseeching',
    'supplicate', 'supplicates', 'supplicated', 'supplicating',
  ]),

  THREATEN: new Set([
    'threaten', 'threatens', 'threatened', 'threatening',
    'warn', 'warns', 'warned', 'warning',
    'intimidate', 'intimidates', 'intimidated', 'intimidating',
    'menace', 'menaces', 'menaced', 'menacing',
    'snarl', 'snarls', 'snarled', 'snarling',
  ]),

  CONFESS: new Set([
    'confess', 'confesses', 'confessed', 'confessing',
    'admit', 'admits', 'admitted', 'admitting',
    'acknowledge', 'acknowledges', 'acknowledged', 'acknowledging',
    'concede', 'concedes', 'conceded', 'conceding',
    'reveal', 'reveals', 'revealed', 'revealing',
  ]),

  LIE: new Set([
    'lie', 'lies', 'lied', 'lying',
    'deceive', 'deceives', 'deceived', 'deceiving',
    'mislead', 'misleads', 'misled', 'misleading',
    'bluff', 'bluffs', 'bluffed', 'bluffing',
    'fabricate', 'fabricates', 'fabricated', 'fabricating',
    'deny', 'denies', 'denied', 'denying',
    'pretend', 'pretends', 'pretended', 'pretending',
  ]),

  NARRATE: new Set([
    'narrate', 'narrates', 'narrated', 'narrating',
    'recount', 'recounts', 'recounted', 'recounting',
    'describe', 'describes', 'described', 'describing',
    'relate', 'relates', 'related', 'relating',
    'monologue', 'monologues', 'monologued',
    'recap', 'recaps', 'recapped', 'recapping',
  ]),

  // --- SETTING (5) ---
  DESCRIBE: new Set([
    // Note: only for setting context (location as subject)
    'stretch', 'stretches', 'stretched',
    'loom', 'looms', 'loomed', 'looming',
    'sprawl', 'sprawls', 'sprawled', 'sprawling',
    'tower', 'towers', 'towered', 'towering',
    'rise', 'rises', 'rose', 'rising',
    'glow', 'glows', 'glowed', 'glowing',
    'shimmer', 'shimmers', 'shimmered', 'shimmering',
    'radiate', 'radiates', 'radiated', 'radiating',
  ]),

  SHIFT: new Set([
    'shift', 'shifts', 'shifted', 'shifting',
    'change', 'changes', 'changed', 'changing',
    'transform', 'transforms', 'transformed', 'transforming',
    'morph', 'morphs', 'morphed', 'morphing',
    'darken', 'darkens', 'darkened', 'darkening',
    'brighten', 'brightens', 'brightened', 'brightening',
    'fade', 'fades', 'faded', 'fading',
    'intensify', 'intensifies', 'intensified', 'intensifying',
  ]),

  WEATHER: new Set([
    'rain', 'rains', 'rained', 'raining',
    'snow', 'snows', 'snowed', 'snowing',
    'storm', 'storms', 'stormed', 'storming',
    'blow', 'blows', 'blew', 'blowing',
    'thunder', 'thunders', 'thundered', 'thundering',
    'lightning', 'flash', 'flashes', 'flashed',
    'clear', 'clears', 'cleared', 'clearing',
    'cloud', 'clouds', 'clouded', 'clouding',
    'freeze', 'freezes', 'froze', 'freezing',
  ]),

  TIME: new Set([
    'dawn', 'dawns', 'dawned', 'dawning',
    'dusk', 'set', 'sets', 'setting',
    'pass', 'passes', 'passed', 'passing',
    'elapse', 'elapses', 'elapsed', 'elapsing',
    'tick', 'ticks', 'ticked', 'ticking',
  ]),

  // --- RELATION (10) ---
  ALLY: new Set([
    'ally', 'allies', 'allied', 'allying',
    'befriend', 'befriends', 'befriended', 'befriending',
    'unite', 'unites', 'united', 'uniting',
    'side', 'sides', 'sided', 'siding',
    'team', 'teams', 'teamed', 'teaming',
    'bond', 'bonds', 'bonded', 'bonding',
    'cooperate', 'cooperates', 'cooperated', 'cooperating',
  ]),

  BETRAY: new Set([
    'betray', 'betrays', 'betrayed', 'betraying',
    'backstab', 'backstabs', 'backstabbed',
    'double-cross', 'double-crosses', 'double-crossed',
    'deceive', 'deceives', 'deceived', 'deceiving',
    'sell out', 'sells out', 'sold out',
    'turn on', 'turns on', 'turned on',
  ]),

  LOVE: new Set([
    'love', 'loves', 'loved', 'loving',
    'adore', 'adores', 'adored', 'adoring',
    'cherish', 'cherishes', 'cherished', 'cherishing',
    'desire', 'desires', 'desired', 'desiring',
    'admire', 'admires', 'admired', 'admiring',
    'worship', 'worships', 'worshipped', 'worshipping',
    'care', 'cares', 'cared', 'caring',
  ]),

  FEAR: new Set([
    'fear', 'fears', 'feared', 'fearing',
    'dread', 'dreads', 'dreaded', 'dreading',
    'terrify', 'terrifies', 'terrified', 'terrifying',
    'frighten', 'frightens', 'frightened', 'frightening',
    'scare', 'scares', 'scared', 'scaring',
    'horror', 'horrors',
  ]),

  TRUST: new Set([
    'trust', 'trusts', 'trusted', 'trusting',
    'confide', 'confides', 'confided', 'confiding',
    'rely', 'relies', 'relied', 'relying',
    'depend', 'depends', 'depended', 'depending',
    'believe', 'believes', 'believed', 'believing',
    'faith',
  ]),

  DISTRUST: new Set([
    'distrust', 'distrusts', 'distrusted', 'distrusting',
    'suspect', 'suspects', 'suspected', 'suspecting',
    'doubt', 'doubts', 'doubted', 'doubting',
    'mistrust', 'mistrusts', 'mistrusted', 'mistrusting',
    'question', 'questions', 'questioned', 'questioning',
  ]),

  SUBMIT: new Set([
    'submit', 'submits', 'submitted', 'submitting',
    'yield', 'yields', 'yielded', 'yielding',
    'obey', 'obeys', 'obeyed', 'obeying',
    'kneel', 'kneels', 'knelt', 'kneeling',
    'surrender', 'surrenders', 'surrendered', 'surrendering',
    'defer', 'defers', 'deferred', 'deferring',
    'comply', 'complies', 'complied', 'complying',
    'bow', 'bows', 'bowed', 'bowing',
    'accept', 'accepts', 'accepted', 'accepting',
  ]),

  DOMINATE: new Set([
    'dominate', 'dominates', 'dominated', 'dominating',
    'control', 'controls', 'controlled', 'controlling',
    'overpower', 'overpowers', 'overpowered', 'overpowering',
    'subjugate', 'subjugates', 'subjugated', 'subjugating',
    'intimidate', 'intimidates', 'intimidated', 'intimidating',
    'command', 'commands', 'commanded', 'commanding',
    'rule', 'rules', 'ruled', 'ruling',
    'suppress', 'suppresses', 'suppressed', 'suppressing',
  ]),

  FORGIVE: new Set([
    'forgive', 'forgives', 'forgave', 'forgiving',
    'pardon', 'pardons', 'pardoned', 'pardoning',
    'absolve', 'absolves', 'absolved', 'absolving',
    'reconcile', 'reconciles', 'reconciled', 'reconciling',
    'excuse', 'excuses', 'excused', 'excusing',
    'make peace', 'makes peace', 'made peace',
  ]),

  ABANDON: new Set([
    'abandon', 'abandons', 'abandoned', 'abandoning',
    'forsake', 'forsakes', 'forsook', 'forsaking',
    'desert', 'deserts', 'deserted', 'deserting',
    'reject', 'rejects', 'rejected', 'rejecting',
    'disown', 'disowns', 'disowned', 'disowning',
    'cast out', 'casts out', 'cast out',
    'exile', 'exiles', 'exiled', 'exiling',
    'banish', 'banishes', 'banished', 'banishing',
  ]),

  // --- STATE (9) ---
  FEEL: new Set([
    'feel', 'feels', 'felt', 'feeling',
    'experience', 'experiences', 'experienced', 'experiencing',
    'ache', 'aches', 'ached', 'aching',
    'suffer', 'suffers', 'suffered', 'suffering',
    'enjoy', 'enjoys', 'enjoyed', 'enjoying',
    'dread', 'dreads', 'dreaded', 'dreading',
    'long', 'longs', 'longed', 'longing',
    'yearn', 'yearns', 'yearned', 'yearning',
    'mourn', 'mourns', 'mourned', 'mourning',
    'grieve', 'grieves', 'grieved', 'grieving',
    'miss', 'misses', 'missed', 'missing',
  ]),

  REALIZE: new Set([
    'realize', 'realizes', 'realized', 'realizing',
    'understand', 'understands', 'understood', 'understanding',
    'comprehend', 'comprehends', 'comprehended', 'comprehending',
    'grasp', 'grasps', 'grasped', 'grasping',
    'recognise', 'recognises', 'recognised', 'recognising',
    'recognize', 'recognizes', 'recognized', 'recognizing',
    'fathom', 'fathoms', 'fathomed', 'fathoming',
    'know', 'knows', 'knew', 'knowing',
    'dawn on',
  ]),

  DECIDE: new Set([
    'decide', 'decides', 'decided', 'deciding',
    'choose', 'chooses', 'chose', 'choosing',
    'determine', 'determines', 'determined', 'determining',
    'resolve', 'resolves', 'resolved', 'resolving',
    'commit', 'commits', 'committed', 'committing',
    'settle', 'settles', 'settled', 'settling',
    'elect', 'elects', 'elected', 'electing',
    'opt', 'opts', 'opted', 'opting',
    'vow', 'vows', 'vowed', 'vowing',
    'swear', 'swears', 'swore', 'swearing',
  ]),

  REMEMBER: new Set([
    'remember', 'remembers', 'remembered', 'remembering',
    'recall', 'recalls', 'recalled', 'recalling',
    'recollect', 'recollects', 'recollected', 'recollecting',
    'reminisce', 'reminisces', 'reminisced', 'reminiscing',
    'flash back', 'flashes back', 'flashed back',
    'think back', 'thinks back', 'thought back',
  ]),

  FORGET: new Set([
    'forget', 'forgets', 'forgot', 'forgetting',
    'overlook', 'overlooks', 'overlooked', 'overlooking',
    'neglect', 'neglects', 'neglected', 'neglecting',
    'dismiss', 'dismisses', 'dismissed', 'dismissing',
    'blank', 'blanks', 'blanked', 'blanking',
    'repress', 'represses', 'repressed', 'repressing',
    'suppress', 'suppresses', 'suppressed', 'suppressing',
  ]),

  TRANSFORM: new Set([
    'transform', 'transforms', 'transformed', 'transforming',
    'become', 'becomes', 'became', 'becoming',
    'evolve', 'evolves', 'evolved', 'evolving',
    'change', 'changes', 'changed', 'changing',
    'shift', 'shifts', 'shifted', 'shifting',
    'morph', 'morphs', 'morphed', 'morphing',
    'turn into', 'turns into', 'turned into',
    'transition', 'transitions', 'transitioned', 'transitioning',
    'grow', 'grows', 'grew', 'growing',
    'mature', 'matures', 'matured', 'maturing',
    'awaken', 'awakens', 'awakened', 'awakening',
  ]),

  DOUBT: new Set([
    'doubt', 'doubts', 'doubted', 'doubting',
    'question', 'questions', 'questioned', 'questioning',
    'waver', 'wavers', 'wavered', 'wavering',
    'hesitate', 'hesitates', 'hesitated', 'hesitating',
    'second-guess', 'second-guesses', 'second-guessed',
    'worry', 'worries', 'worried', 'worrying',
    'fret', 'frets', 'fretted', 'fretting',
    'agonize', 'agonizes', 'agonized', 'agonizing',
    'vacillate', 'vacillates', 'vacillated', 'vacillating',
  ]),

  RESOLVE: new Set([
    'resolve', 'resolves', 'resolved', 'resolving',
    'steel', 'steels', 'steeled', 'steeling',
    'brace', 'braces', 'braced', 'bracing',
    'fortify', 'fortifies', 'fortified', 'fortifying',
    'strengthen', 'strengthens', 'strengthened', 'strengthening',
    'accept', 'accepts', 'accepted', 'accepting',
    'resign', 'resigns', 'resigned', 'resigning',
    'compose', 'composes', 'composed', 'composing',
    'summon', 'summons', 'summoned', 'summoning',
    'muster', 'musters', 'mustered', 'mustering',
    'rally', 'rallies', 'rallied', 'rallying',
  ]),

  ENDURE: new Set([
    'endure', 'endures', 'endured', 'enduring',
    'fall', 'falls', 'fell', 'falling',
    'collapse', 'collapses', 'collapsed', 'collapsing',
    'bleed', 'bleeds', 'bled', 'bleeding',
    'faint', 'faints', 'fainted', 'fainting',
    'tremble', 'trembles', 'trembled', 'trembling',
    'stagger', 'staggers', 'staggered', 'staggering',
    'writhe', 'writhes', 'writhed', 'writhing',
    'choke', 'chokes', 'choked', 'choking',
    'convulse', 'convulses', 'convulsed', 'convulsing',
    'wither', 'withers', 'withered', 'withering',
    'weaken', 'weakens', 'weakened', 'weakening',
    'succumb', 'succumbs', 'succumbed', 'succumbing',
    'swoon', 'swoons', 'swooned', 'swooning',
    'reel', 'reels', 'reeled', 'reeling',
    'sink', 'sinks', 'sank', 'sinking',
    'slump', 'slumps', 'slumped', 'slumping',
  ]),
};

// ============================================================
// REVERSE LOOKUP — O(1) verb → canonical mapping
// ============================================================

/** Pre-computed reverse map: prose verb → canonical verb */
const _reverseLookup = new Map<string, ControlledVerb>();

// Build reverse lookup on module load
for (const [canonical, synonyms] of Object.entries(VERB_SYNONYMS)) {
  // Include the canonical verb itself (lowercased)
  _reverseLookup.set(canonical.toLowerCase(), canonical as ControlledVerb);
  for (const synonym of synonyms) {
    // First match wins — if a verb appears in multiple sets,
    // the first one registered takes precedence
    if (!_reverseLookup.has(synonym.toLowerCase())) {
      _reverseLookup.set(synonym.toLowerCase(), canonical as ControlledVerb);
    }
  }
}

/**
 * Look up the canonical verb for a prose verb.
 * Returns null if no match found (verb not in dictionary).
 *
 * O(1) lookup time via pre-computed Map.
 */
export function lookupVerb(proseVerb: string): ControlledVerb | null {
  return _reverseLookup.get(proseVerb.toLowerCase()) ?? null;
}

/**
 * Look up both canonical verb AND beat type for a prose verb.
 * Returns null if no match found.
 */
export function lookupVerbWithType(proseVerb: string): { verb: ControlledVerb; type: BeatType } | null {
  const canonical = lookupVerb(proseVerb);
  if (!canonical) return null;
  return { verb: canonical, type: VERB_TO_TYPE[canonical] };
}

/**
 * Get all synonyms for a canonical verb.
 */
export function getSynonyms(canonical: ControlledVerb): Set<string> {
  return VERB_SYNONYMS[canonical] ?? new Set();
}
