/**
 * Centralized Pattern Constants
 * ==============================
 * Single source of truth for all regex pattern lists used across
 * the wash, audit, and polish pipeline stages.
 *
 * Every pattern list lives HERE. Other files import from this module.
 * This ensures consistency when adding terms — one update propagates everywhere.
 *
 * Categories:
 *   - TITLE_PREFIXES: Name prefixes indicating a character (Dr., Captain, etc.)
 *   - ACTION_VERBS: Verbs indicating character agency
 *   - LOCATION_PREPOSITIONS: Prepositions indicating location context
 *   - DIRECTION_PREPOSITIONS: Directional preposition subset
 *   - LOCATION_KEYWORDS: Keywords in entity names indicating a place
 *   - FACTION_KEYWORDS: Keywords in entity names indicating an organization
 *   - GENERIC_DESCRIPTORS: Adjective+noun patterns that are noise (not proper names)
 *   - GENERIC_ROLES: Generic role names that are noise (not specific characters)
 */

// ─── TITLE PREFIXES ───────────────────────────────────────
// Name prefixes indicating a person/character.
// Used in: scoreStructure, deduceType, guessEntityType, extractProperNouns

export const TITLE_PREFIXES = [
  // Formal / honorific
  'Dr\\.', 'Mr\\.', 'Mrs\\.', 'Ms\\.', 'Miss', 'Madam', 'Madame',
  'Sir', 'Dame',
  'Prof\\.', 'Professor',
  // Military / rank
  'Captain', 'Capt\\.', 'Commander', 'General', 'Admiral',
  'Colonel', 'Col\\.', 'Lieutenant', 'Lt\\.',
  'Sergeant', 'Sgt\\.', 'Corporal', 'Cpl\\.', 'Private', 'Pvt\\.',
  'Major', 'Maj\\.', 'Marshal', 'Commodore', 'Ensign',
  // Law enforcement / intelligence
  'Commissioner', 'Chief', 'Sheriff', 'Deputy',
  'Detective', 'Det\\.', 'Inspector', 'Agent',
  'Officer', // when used as title: "Officer Gordon"
  // Nobility / royalty
  'King', 'Queen', 'Prince', 'Princess',
  'Lord', 'Lady', 'Baron', 'Baroness',
  'Duke', 'Duchess', 'Count', 'Countess',
  'Earl', 'Viscount', 'Marquis', 'Marquess',
  'Emperor', 'Empress', 'Sultan', 'Caliph', 'Pharaoh',
  // Religious / clerical
  'Father', 'Mother', 'Sister', 'Brother',
  'Bishop', 'Archbishop', 'Cardinal', 'Pope',
  'Rabbi', 'Imam', 'Reverend', 'Rev\\.',
  'Pastor', 'Deacon', 'Abbot', 'Abbess', 'Prior', 'Friar',
  // Political / civic
  'Mayor', 'Governor', 'President', 'Vice President',
  'Senator', 'Minister', 'Ambassador',
  'Councilor', 'Councillor', 'Chancellor', 'Premier',
  // Misc
  'Master', 'Mistress',
  'Elder', 'Chieftain',
  'Coach', 'Corpsman', 'Medic',
  'Warden', 'Headmaster', 'Headmistress', 'Dean',
] as const;

/** Regex matching any title prefix at the start of a name */
export const TITLE_PREFIX_REGEX = new RegExp(
  `^(?:${TITLE_PREFIXES.join('|')})\\s`,
  'i'
);

// ─── ACTION VERBS ─────────────────────────────────────────
// Verbs indicating character agency (entity + verb = entity is a character)
// Used in: scoreVerbs

export const ACTION_VERBS = [
  // Speech
  'said', 'asked', 'replied', 'spoke', 'shouted', 'whispered',
  'yelled', 'screamed', 'muttered', 'mumbled', 'declared',
  'announced', 'explained', 'insisted', 'demanded', 'begged',
  'warned', 'promised', 'argued', 'suggested', 'mentioned',
  'told', 'answered', 'called', 'cried', 'exclaimed', 'pleaded',
  'stammered', 'stuttered', 'snapped', 'growled', 'hissed', 'snarled',
  // Movement
  'walked', 'ran', 'stood', 'sat', 'jumped', 'turned', 'moved',
  'entered', 'left', 'arrived', 'returned', 'climbed', 'crawled',
  'flew', 'swam', 'leaped', 'stumbled', 'staggered', 'crept',
  'rushed', 'charged', 'retreated', 'fled', 'ducked', 'dodged',
  'sprinted', 'marched', 'paced', 'wandered', 'limped', 'dashed',
  'hurried', 'stepped', 'strode', 'strolled', 'raced', 'bolted',
  // Physical actions
  'grabbed', 'pulled', 'pushed', 'hit', 'kicked', 'reached',
  'held', 'took', 'gave', 'threw', 'caught', 'dropped',
  'picked', 'carried', 'fought', 'attacked', 'defended',
  'killed', 'saved', 'escaped', 'punched', 'struck', 'blocked',
  'slammed', 'smashed', 'slapped', 'shoved', 'yanked', 'dragged',
  'lifted', 'raised', 'swung', 'aimed', 'fired', 'shot', 'stabbed',
  'cut', 'sliced', 'gripped', 'squeezed', 'released', 'tossed',
  'pinned', 'wrestled', 'tackled', 'strangled', 'choked',
  // Perception / expression
  'looked', 'saw', 'watched', 'noticed', 'heard', 'stared',
  'gazed', 'glanced', 'examined', 'studied', 'observed',
  'smiled', 'nodded', 'shook', 'pointed', 'laughed', 'frowned',
  'sighed', 'groaned', 'gasped', 'sobbed', 'wept', 'grinned',
  'smirked', 'scowled', 'winced', 'flinched', 'blushed', 'trembled',
  'shivered', 'glared', 'sneered', 'blinked', 'squinted', 'waved',
  'shrugged', 'bowed', 'knelt', 'kneeled', 'saluted',
  // Mental / emotional
  'thought', 'felt', 'knew', 'decided', 'wanted', 'tried',
  'realized', 'understood', 'remembered', 'forgot', 'believed',
  'suspected', 'feared', 'hoped', 'wished', 'wondered', 'imagined',
  'dreamed', 'considered', 'recognized', 'recalled', 'sensed',
  'doubted', 'regretted', 'accepted', 'refused', 'agreed',
  // Action / state
  'made', 'began', 'started', 'stopped', 'continued', 'waited',
  'opened', 'closed', 'followed', 'led', 'commanded', 'ordered',
  'kissed', 'hugged', 'embraced', 'helped', 'hid', 'revealed',
  'searched', 'found', 'discovered', 'created', 'built', 'destroyed',
  'ate', 'drank', 'slept', 'woke', 'dressed', 'knelt',
  'collapsed', 'fainted', 'surrendered', 'resisted', 'obeyed',
  'betrayed', 'confessed', 'lied', 'pretended', 'disguised',
] as const;

/** Regex matching any action verb */
export const ACTION_VERB_REGEX = new RegExp(
  `\\b(?:${ACTION_VERBS.join('|')})\\b`,
  'i'
);

// ─── LOCATION PREPOSITIONS ────────────────────────────────
// Prepositions that precede location names.
// Used in: scorePreposition

export const LOCATION_PREPOSITIONS = [
  // Static position
  'in', 'at', 'on', 'near', 'by',
  'inside', 'outside', 'within', 'upon',
  'above', 'below', 'beneath', 'underneath',
  'beside', 'alongside', 'between', 'among', 'amid',
  'behind', 'beyond', 'opposite', 'facing',
  // Origin / relation
  'from', 'of',
  // Movement (also location signals)
  'across', 'through', 'around', 'along',
  'throughout', 'past', 'over', 'under',
] as const;

/** Regex matching location prepositions at end of a text window (with trailing space) */
export const LOCATION_PREP_REGEX = new RegExp(
  `\\b(?:${LOCATION_PREPOSITIONS.join('|')})\\s+$`,
  'i'
);

// ─── DIRECTION PREPOSITIONS ───────────────────────────────
// Directional prepositions (subset that strongly signals "going to place")
// Used in: scorePreposition

export const DIRECTION_PREPOSITIONS = [
  'to', 'toward', 'towards', 'into', 'onto',
] as const;

export const DIRECTION_PREP_REGEX = new RegExp(
  `\\b(?:${DIRECTION_PREPOSITIONS.join('|')})\\s+$`,
  'i'
);

// ─── LOCATION KEYWORDS ───────────────────────────────────
// Keywords appearing in entity names that indicate a physical place.
// Used in: scoreStructure, deduceType (location detection)

export const LOCATION_KEYWORDS = [
  // Buildings / structures
  'station', 'manor', 'tower', 'castle', 'palace', 'fortress', 'citadel',
  'temple', 'church', 'cathedral', 'monastery', 'abbey', 'chapel',
  'mosque', 'shrine', 'academy', 'university', 'college', 'school',
  'hospital', 'clinic', 'prison', 'jail', 'dungeon',
  'arena', 'colosseum', 'theater', 'theatre', 'stadium', 'museum',
  'library', 'tavern', 'inn', 'pub', 'bar', 'saloon',
  'hotel', 'motel', 'lodge', 'mansion', 'estate', 'villa',
  'cottage', 'cabin', 'warehouse', 'factory', 'mill', 'forge',
  'workshop', 'laboratory', 'lab', 'office', 'headquarters',
  'bunker', 'barracks', 'hangar', 'armory', 'observatory',
  // Infrastructure
  'bridge', 'tunnel', 'gate', 'wall', 'dam', 'dock', 'pier', 'wharf',
  'terminal', 'airport', 'port', 'subway', 'metro',
  // Geography
  'mountain', 'island', 'bay', 'harbor', 'harbour', 'river', 'lake',
  'ocean', 'sea', 'desert', 'forest', 'jungle', 'swamp', 'marsh',
  'valley', 'canyon', 'gorge', 'cliff', 'cave', 'cavern', 'crater',
  'volcano', 'hill', 'ridge', 'peak', 'summit',
  'plain', 'prairie', 'meadow', 'garden', 'park', 'grove', 'woods',
  'beach', 'shore', 'coast', 'reef', 'glacier', 'falls', 'springs',
  'oasis', 'peninsula', 'cape', 'delta',
  // Urban
  'city', 'town', 'village', 'hamlet', 'settlement', 'colony', 'outpost',
  'camp', 'base', 'square', 'plaza', 'market', 'marketplace', 'bazaar',
  'street', 'avenue', 'boulevard', 'alley', 'lane', 'road', 'highway',
  'district', 'quarter', 'sector', 'zone',
  // Regions
  'kingdom', 'empire', 'realm', 'domain', 'territory',
  'province', 'county', 'shire', 'prefecture', 'continent',
  // Space / sci-fi
  'planet', 'galaxy', 'moon', 'asteroid', 'nebula', 'starship',
  'system', 'orbit',
  // Rooms / interior
  'room', 'chamber', 'hall', 'court', 'study', 'cellar',
  'attic', 'basement', 'vault', 'crypt', 'tomb',
  'balcony', 'terrace', 'lobby', 'foyer', 'corridor', 'passage',
] as const;

/** Regex matching location keywords in entity names */
export const LOCATION_KEYWORD_REGEX = new RegExp(
  `\\b(?:${LOCATION_KEYWORDS.join('|')})\\b`,
  'i'
);

// ─── FACTION KEYWORDS ─────────────────────────────────────
// Keywords in entity names indicating an organization/group.
// Used in: scoreStructure, deduceType (faction detection)

export const FACTION_KEYWORDS = [
  // Corporate
  'industries', 'corporation', 'company', 'enterprise', 'enterprises',
  'conglomerate', 'consortium', 'syndicate', 'cartel',
  // Institutional
  'institute', 'agency', 'organization', 'foundation',
  'association', 'society', 'bureau', 'department',
  'commission', 'committee', 'board', 'authority',
  // Political / governmental
  'coalition', 'alliance', 'federation', 'confederation',
  'league', 'union', 'parliament', 'congress', 'senate',
  'assembly', 'council', 'ministry', 'administration',
  // Military / paramilitary
  'army', 'navy', 'fleet', 'legion', 'brigade', 'regiment',
  'battalion', 'squadron', 'platoon', 'force', 'guard',
  // Social / fraternal
  'order', 'guild', 'brotherhood', 'sisterhood',
  'clan', 'tribe', 'house', 'dynasty', 'family',
  'cult', 'sect', 'circle', 'cabal',
  // Generic group
  'team', 'crew', 'squad', 'unit', 'faction', 'party',
  'resistance', 'rebellion', 'insurgency', 'movement',
] as const;

/** Regex matching faction keywords in entity names */
export const FACTION_KEYWORD_REGEX = new RegExp(
  `\\b(?:${FACTION_KEYWORDS.join('|')})\\b`,
  'i'
);

// ─── GENERIC DESCRIPTORS ─────────────────────────────────
// Adjective/determiner + noun patterns that are noise, not proper names.
// Matches: "The Young Man", "Old Woman", "First Thug", "Another Guard"
// Used in: scoreFormatting

export const GENERIC_DESCRIPTORS = [
  // Physical
  'young', 'old', 'tall', 'short', 'large', 'enormous', 'huge',
  'small', 'big', 'little', 'thin', 'fat', 'heavy', 'slim',
  'muscular', 'frail', 'pale', 'dark', 'pretty', 'ugly',
  'beautiful', 'handsome', 'bald', 'bearded',
  // Emotional / behavioral
  'jumpy', 'angry', 'nervous', 'scared', 'frightened', 'terrified',
  'panicked', 'furious', 'mad', 'crazy', 'wild', 'calm', 'quiet',
  'loud', 'shy', 'bold', 'brave', 'desperate', 'confused',
  'suspicious', 'mysterious', 'strange',
  // Ordinal / positional
  'first', 'second', 'third', 'fourth', 'fifth', 'sixth',
  'last', 'next', 'other', 'another', 'main', 'new',
  // State
  'masked', 'armed', 'wounded', 'injured', 'dead', 'dying',
  'sleeping', 'fallen', 'lost', 'lone', 'single',
  'remaining', 'additional', 'certain', 'random', 'unknown',
] as const;

/** Regex matching generic descriptor prefix (optional "the ") */
export const GENERIC_DESCRIPTOR_REGEX = new RegExp(
  `^(the\\s+)?(${GENERIC_DESCRIPTORS.join('|')})\\s`,
  'i'
);

// ─── GENERIC ROLES ────────────────────────────────────────
// Generic role names that are noise when used alone as entity names.
// "Guard" is noise. "Commander Lyron" is a character (caught by title prefix).
// Used in: scoreFormatting

export const GENERIC_ROLES = [
  // Service / civilian
  'child', 'boy', 'girl', 'man', 'woman', 'teenager', 'teen',
  'youth', 'baby', 'infant', 'toddler', 'elder', 'maiden',
  // Profession (when used standalone, no proper name)
  'driver', 'guard', 'soldier', 'thug', 'cop', 'officer',
  'doctor', 'nurse', 'waiter', 'waitress', 'bartender',
  'clerk', 'vendor', 'worker', 'passenger', 'farmer',
  'mechanic', 'engineer', 'pilot', 'sailor', 'miner',
  'chef', 'cook', 'janitor', 'maid', 'butler', 'doorman',
  'receptionist', 'secretary', 'shopkeeper', 'innkeeper',
  // Law / military (generic, not as title)
  'detective', 'sheriff', 'deputy', 'marshal', 'ranger',
  'sniper', 'assassin', 'spy', 'warrior', 'archer', 'swordsman',
  // Social / generic
  'pedestrian', 'bystander', 'onlooker', 'spectator',
  'stranger', 'visitor', 'prisoner', 'captive', 'hostage',
  'servant', 'messenger', 'slave', 'beggar',
  'thief', 'bandit', 'pirate', 'rebel',
  // Fantasy / genre
  'monk', 'priest', 'knight', 'villain', 'hero',
  'wizard', 'witch', 'sorcerer', 'mage',
  // Collective (when entity name is just the group noun)
  'citizen', 'civilian', 'refugee', 'orphan', 'victim',
  'witness', 'survivor', 'patient', 'student', 'pupil',
  'apprentice', 'recruit', 'cadet', 'intern',
  'bodyguard', 'bouncer', 'enforcer', 'henchman', 'minion',
  'guide', 'scout', 'lookout', 'informant',
] as const;

/** Regex matching standalone generic role names (exact match, no prefix/suffix) */
export const GENERIC_ROLE_REGEX = new RegExp(
  `^(${GENERIC_ROLES.join('|')})$`,
  'i'
);
