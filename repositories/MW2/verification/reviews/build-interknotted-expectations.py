"""Independent read-only source audit. Writes review files only, never platform data."""
import hashlib, json, re
from pathlib import Path
from collections import Counter

out=Path(__file__).parent
doc=json.loads((out/'interknotted-source-paragraphs.json').read_text(encoding='utf-8'))
paragraphs={p['anchor']:p for p in doc['paragraphs']}
quotes=json.loads((out/'interknotted-quoted-spans.json').read_text(encoding='utf-8'))
def ev(number,quote):
    anchor=f'P{number:04d}'
    assert quote in paragraphs[anchor]['text'],(anchor,quote)
    return {'paragraph':anchor,'quote':quote}
def fact(key,label,expected,*evidence,**extra):
    return {'key':key,'label':label,'expected':expected,'evidence':list(evidence),**extra}

cast=[
 fact('lyra','Lyra','Central protagonist, daughter of Commander Lyron Alsire and the unnamed mother. Lives on Lyr and has never left it before this departure. Curious, energetic, food-loving and reckless; she chooses exploration despite attachment to home. The ending introduces fear of vast empty space. The episode supplies no numeric age, exact biological species, fur palette or eye color.',ev(55,"Commander Alsire's daughter"),ev(457,"I've never even left Lyr."),ev(1014,'Lyra did not know the word kenophobia.'),aliases=['Lyra','Commander Alsire’s daughter','the heiress (Kirya’s teasing description)'],identity_caution='Do not merge Lyra with the world Lyr or her father Lyron. Do not invent a royal title from “heiress”.'),
 fact('lyron','Commander Lyron Alsire','Lyra’s father and an interstellar commander. Repeatedly absent on assignments, returns home, and is assigned to the civilian founding expedition for an unnamed planet in the Maglo system. Offers Lyra passage and guides her departure. His exact age and species are not supplied.',ev(245,'Commander Lyron Alsire'),ev(248,'Her father remained.'),ev(318,"I have been assigned to the colony's founding expedition."),aliases=['Commander Lyron Alsire','Lyron','Commander Alsire','the commander','Dad','father'],identity_caution='Commander Alsire, Lyron and Dad denote one person, not three cast entries.'),
 fact('kirya','Kirya','Lyra’s best friend, playful and physically capable. Leads the farewell excursion, notices Bok’s feelings, supports Lyra’s choice, and later promises to train and earn her own passage. She remains on Lyr when Lyra leaves.',ev(510,"her best friend's expression"),ev(872,"I'll train. I'll earn passage. I'll find a ship."),ev(980,'Kirya still balanced above everyone'),aliases=['Kirya'],identity_caution='Her promise to follow does not mean she joins this shuttle departure.'),
 fact('bok','Bok','Longtime friend with romantic love for Lyra since childhood. Cautious, prepared and knowledgeable about trails and local nature; carves her wooden shuttle and repairs her climbing-bag strap. Confesses at the falls and decides to follow later. He remains on Lyr at departure.',ev(821,'I love you. I think I always have. Since we were pups.'),ev(540,'A tiny wooden shuttle Bok had carved for her'),ev(844,"Then I'll follow."),ev(980,'Bok standing quietly beside her'),aliases=['Bok'],identity_caution='Lyra expresses care without promising romance or asking him to wait. He is shown at a bakery, but his job and family connection to the baker are not stated.'),
 fact('mother','Lyra’s mother','A principal speaking character whose personal name is never supplied. Lyra’s mother and Lyron’s co-parent; supports the opportunity but explains the emotional cost of waiting at home. She says she will inherit the role of High Priestess of Ohe after speaking with the council.',ev(257,"Lyra's mother watched from the inner room"),ev(321,'I will be inheriting the role of High Priestess of Ohe.'),ev(938,'By remembering that distance is not abandonment.'),aliases=['Lyra’s mother','her mother','Mom'],identity_caution='Do not invent her name, identify her as Ohe, assert that she already holds the office, or infer divorce/death from “loved him”.'),
]
supporting=[
 fact('elder_dancer','Unnamed elderly dancer','A woman half Lyra’s height, dances skillfully and answers Lyra. Distinct from the cook and hunter.',ev(39,'an elderly woman half her height'),ev(45,'After you learn the first one!')),
 fact('cook','Unnamed cook','Male cook at the food terrace who jokes about Lyra eating the fish. Other cooks appear collectively later; individual identity across every cook mention is not guaranteed.',ev(52,"Don't eat all the smoked river fish!")),
 fact('older_hunter','Unnamed older hunter','Comments on Commander Alsire’s daughter at the party; explicitly returns as “the hunter from the party” and later gives a trail token.',ev(55,'An older hunter passed'),ev(888,'The hunter from the party clasped her shoulder'),ev(954,'The older hunter pressed a small trail token into her hand.')),
 fact('hunter_companion','Unnamed hunter’s companion','Two quoted remarks about Lyra only slowing while eating. Separate from the older hunter.',ev(56,'His companion considered Lyra'),ev(59,'Only while eating.')),
 fact('bridge_workers','Two unnamed young bridge workers','Tease Bok at the party. One speaks at P0076; one appears again at P0114 and P0116. The text does not say whether this is the same worker. Preserve the ambiguity instead of inventing names or merging both individuals.',ev(75,'Two young bridge workers noticed.'),ev(114,'One of the bridge workers appeared beside him.')),
 fact('background_roles','Other unnamed background roles and groups','Party musicians, organizers, hosts, dancers, families, hunters, healers, orchard keepers, bridge builders, children and elders; carpenter, seamstress, shopkeeper, neighbor’s child, neighbors, baker, council, off-world miners and mission passengers. Keep useful role/group records and event participation without making every generic plural a named cast member.',ev(37,'healers from the root district'),ev(66,'A carpenter and a seamstress argued amiably'),ev(290,"a neighbor's child"),ev(954,'The baker promised to keep Bok too busy to brood.')),
]
locations=[
 fact('lyr','Lyr','Inhabited home world, nearest inhabited world to the approved settlement planet. Forest villages, glowing oceans and two moons. “Lyrans” is a resident/demonym term; exact biological species is unspecified.',ev(318,'Lyr is the nearest inhabited world'),ev(596,'generations of Lyrans'),ev(996,'the forests gathered like dark green continents beneath the twin moons')),
 fact('high_forest','High Forest','A named forest territory/celebration area on Lyr, not the entire planet. Living branches form party balconies, dance floors, food terraces and lantern walks. The friends cross from its territory toward their home village.',ev(14,'braided into balconies, dance floors, food terraces, and lantern walks'),ev(122,'crossed from High Forest territory into the older paths toward home')),
 fact('home_village','Home village and Alsire family home','Village has layered bridges and tree-hollow homes; the Alsire home lies on a high shelf by central trunks. Home includes central room, Lyra’s bedroom, open wall/balcony and nearby landing shelf. No separate proper village name is supplied.',ev(204,'where her family home sat on a high shelf of living wood'),ev(281,'The central room curved with the tree, warm and amber'),ev(540,'The wall beside her bed held crude star maps from childhood.')),
 fact('kirya_route','Kirya’s home route','Branching path descends to homes among broad silver leaves. Her precise house appearance is not described.',ev(204,"Kirya's route descended toward a cluster of homes tucked among broad silver leaves.")),
 fact('observation_limb','Observation limb','Natural platform beyond the village over rivers and luminous moss; nighttime decision conversation with Kirya.',ev(431,'an observation limb beyond the last row of homes')),
 fact('east_bridge_bakery','East bridge and bakery','Morning meeting point. Small bakery built into the next trunk; Bok emerges from its upper window and door. Do not infer bakery ownership or employment.',ev(551,'Kirya was waiting at the east bridge'),ev(561,'a small bakery built into the next trunk'),ev(565,'Bok appeared')),
 fact('coastal_trail','Eastern coastal trail and sublocations','Route passes orchard district, warning cairn, living-root chamber, fallen-trunk ravine crossing, wet crystal descent, pollen flowers, clear pool, narrow cliff path, numbing-fruit grove, rope bridge and mist crystals. These are distinct spatial beats, not unnamed planets.',ev(596,'The maintained bridge ended after the orchard district.'),ev(610,'a chamber of living wood'),ev(655,'The crystal descent began beneath an arch of roots.'),ev(739,'a suspended rope bridge')),
 fact('sunroot','Sunroot Shelf','Named midday lunch ledge with golden supporting roots, black-sand coast and luminous ocean view.',ev(700,'At midday, they reached Sunroot Shelf.'),ev(701,'supported by golden roots gripping the cliff')),
 fact('twin_moon_falls','Twin Moon Falls','Same destination called “the Fall” and “the Last Fall”. Two rivers braid then fall in separate pale/red columns into the sea by a black coast. Contains overlook, spray shelves, chute, red-fall cave and upper quiet pool.',ev(579,'seeing the Fall.'),ev(583,'Twin Moon Falls?'),ev(780,'Why is it called the Last Fall?'),ev(781,'the last fresh water to leave the high forest before the sea.'),aliases=['Twin Moon Falls','the Fall','the Last Fall']),
 fact('maglo','Maglo system and unnamed settlement planet','Maglo is a system. A newly approved, unnamed settlement planet lies within it. Its founding expedition and future colony are plans, not a location visited in this episode.',ev(318,'A new planet has been approved for settlement in the Maglo system.')),
 fact('daya','Daya','Mentioned only through rings beyond Daya in narrated answers about Lyron’s travels. Entity kind and precise geography are not established; no separate scene occurs there.',ev(294,'the rings beyond Daya were visible without instruments.')),
 fact('lyr_orbit','Lyr atmosphere and orbit','Shuttle crosses the canopy and clouds, then enters orbit. The final location is its cabin looking into vast empty space; the cruiser is not reached.',ev(995,'The shuttle climbed beyond the clouds.'),ev(998,'the shuttle entered orbit.')),
]
objects=[
 fact('shuttle','Lyron’s shuttle','Actual vessel lands near the village, has a dark hull and interstellar-command insignia, then takes Lyra and Lyron into orbit. Includes ramp, cabin, window, seats and harnesses. It is distinct from the colony cruiser.',ev(234,'the dark hull between the trunks'),ev(234,'the insignia of the interstellar command'),ev(984,'the seat beside Lyron and fastened the harness')),
 fact('cruiser','Colony cruiser','Separate civilian-sustained ship with families and training facilities, to be met beyond the atmosphere. Six-year route through outer systems before return to Lyr is expected; route change and early return remain uncertain. Not a military deployment.',ev(330,'It is not a military deployment.'),ev(357,'to the colony cruiser when its course crossed their sector.'),ev(358,'navigation school, medical wing, and small academy'),ev(387,"It's a six-year journey")),
 fact('green_jacket','Green jacket','Originally Lyra’s, frequently borrowed by Kirya and treated as hers in family banter. Remains on the chair while packing. Later ownership threat is a recurring joke, not a new costume color fact for both characters.',ev(474,'a green jacket Kirya had borrowed so often'),ev(533,'He left the green jacket folded on her chair.'),ev(536,'It used to be mine.')),
 fact('wooden_shuttle','Carved wooden shuttle','Bok’s handmade gift on Lyra’s bedroom shelf, with one uneven wing; separate from the actual transport shuttle.',ev(540,'A tiny wooden shuttle Bok had carved for her sat on the shelf, one wing slightly uneven.')),
 fact('climbing_gear','Climbing equipment and personal case','Kirya brings two packs and rope; Bok anchors/uses rope and provides a protective thick leaf for the crystal slide. Lyra is allowed one personal case; field notebook, weather layer, boots and keepsake box are packed.',ev(551,'two packs and a coil of climbing rope'),ev(633,'Bok anchored the rope around a branch.'),ev(665,'a thick leaf from his bag'),ev(533,'Field notebook. Weather layer. Boots. A small keepsake box.')),
 fact('ciep','Ciep plums and tea','Named food ingredient, not a person or place. Lyra recalls two Ciep plums for her father; mother and daughter later share Ciep plum tea.',ev(303,'Two Ciep plums, right?'),ev(910,'Two cups of Ciep plum tea')),
 fact('fish','Smoked river fish parcel','Comic motif with continuous prop state: leftovers carried, dropped at the humming bridge, retrieved damp, eaten with family; a final parcel is sent at departure. The final parcel need not be the original one.',ev(123,'a paper parcel of leftover fish'),ev(218,"The river fish parcel slipped from Lyra's arm"),ev(290,'The parcel returned damp at one corner'),ev(950,'a final parcel of smoked river fish.')),
 fact('ohe','Ohe','Appears only in the office “High Priestess of Ohe”. Whether Ohe is a deity, faith, order, place or something else is not established. Council is mentioned without a formal proper name.',ev(321,'High Priestess of Ohe')),
 fact('ecology','Lyr ecology and natural phenomena','Glowing tree veins/mushrooms/ocean; Bok attributes ocean light to light-spores from deep reefs. Unnamed enormous silver-backed sea creature; flowers expel pollen; red soft-spined fruit allegedly numbs speech. Avoid invented species names, magical taxonomy or an event in which the fruit was eaten.',ev(706,'The current carries light-spores from the deep reefs.'),ev(716,'A silver back rose, curved, and disappeared.'),ev(719,'No local name'),ev(738,'no fruit eaten.')),
]
scenes=[
 (1,13,117,'Night 0','High Forest party','Lyra and Kirya dance, eat and enjoy home; Bok repeatedly fails to ask Lyra out.',ev(93,'He did not ask.')),
 (2,121,199,'Night 0','Lantern paths toward home','Friends tease about Bok and Lyron; Lyra describes her exploration dream and Kirya supports it.',ev(199,"If you go, you know I'll follow you.")),
 (3,203,241,'Night 0','Path fork and village approach','Kirya leaves down her path; Lyra recognizes her father’s shuttle engine, drops the food and runs home.',ev(221,'She knew that engine note.')),
 (4,245,285,'Night 0','Alsire doorway and central room','Lyra reunites and embraces Lyron; mother watches; father’s damaged travel gear and family warmth are established.',ev(252,'His arms closed around her immediately.')),
 (5,289,421,'Night 0','Family meal and assignment discussion','Recovered fish and tea lead into Maglo assignment, mother’s prospective office, invitation, training conditions, six-year shock and dawn-after-next deadline.',ev(414,'We leave at dawn the day after.')),
 (6,425,522,'Later Night 0','Observation limb and walk home','Lyra commits to going despite fear; Kirya learns the departure timing, plans a final day and hugs her.',ev(453,'I have to.')),
 (7,526,547,'Night 0 before morning','Lyra’s room','Lyron helps pack one case. Green jacket and carved shuttle carry friendship history; Lyra distinguishes certainty about going from certainty about leaving.',ev(543,"I'm certain about going.")),
 (8,551,604,'Day 1 morning','East bridge and bakery to eastern trail','Kirya brings packs/rope, wakes Bok and announces Lyra’s departure; trio sets out for the falls.',ev(568,'Lyra is leaving for six years.')),
 (9,608,650,'Day 1 morning','Root chamber and fallen-trunk ravine','Trio explores; Lyra jumps a gap and self-rescues while Bok uses rope. First glimpse of ocean.',ev(638,'hauled herself up before he reached her.')),
 (10,655,696,'Day 1 morning','Crystal descent and clear pool','Kirya and Lyra slide; Bok protects clothing and follows; pollen coats all three, then they wash and play.',ev(684,'A cloud of golden dust exploded over all three of them.')),
 (11,700,721,'Day 1 midday','Sunroot Shelf','Lunch overlooking sea; Bok explains light-spores; Lyra sees an unnamed enormous sea creature.',ev(700,'At midday, they reached Sunroot Shelf.')),
 (12,725,768,'Day 1 after midday','Cliff trail, fruit grove, rope bridge and mist crystals','Careful traverse, joke about numbing fruit with none eaten, crossing gorge and reflections of the trio.',ev(738,'no fruit eaten.')),
 (13,772,799,'Day 1 continuing for hours','Twin Moon Falls shelves and cave','Falls revealed and named; friends play, find red-fall cave and make a washing-away handprint.',ev(791,'a cave behind the red fall')),
 (14,800,849,'Day 1 before return','Falls overlook','Bok confesses love; Lyra expresses care but no promise. Bok decides to follow; Kirya hears and Lyra does not.',ev(843,'too quiet for Lyra beneath the falls'),ev(845,'Kirya heard.')),
 (15,850,883,'Day 1 sunset and rising moons','Return trail and village bridge','Bok catches up, laughter resumes; Kirya makes an explicit plan to earn passage; trio embraces.',ev(872,"I'll train. I'll earn passage. I'll find a ship.")),
 (16,886,905,'Night 1','Village and home door','Neighbors offer gifts/advice; friends say goodnight; Lyron runs launch checks; mother repairs the travel coat.',ev(901,'Lyron had gone to complete launch checks.')),
 (17,909,945,'Night 1','Home balcony','Mother describes the cost of staying, supports growth and asks for honest return and more messages.',ev(938,'By returning honestly.')),
 (18,949,990,'Day 2 blue dawn','Landing shelf and shuttle ascent','Village farewell; mother, Bok and Kirya stay; Lyra boards with Lyron and delights in flying.',ev(950,'lanterns against the blue dawn'),ev(988,"We're flying!")),
 (19,995,1018,'Day 2 ascent into orbit','Shuttle cabin in orbit','Wonder turns into fear of vast emptiness; narrator names kenophobia while Lyra lacks the word; Lyron takes her hand; cut to black.',ev(1014,'Lyra did not know the word kenophobia.'),ev(1018,'Cut to black.')),
]
scenes=[{'key':f'scene_{n:02d}','range':{'from':f'P{start:04d}','to':f'P{end:04d}'},'time':time,'location':loc,'expected':expected,'evidence':list(evidence)} for n,start,end,time,loc,expected,*evidence in scenes]
relationships=[
 fact('parentage','Lyra and parents','Lyron is Lyra’s father; the unnamed mother is her mother. Both participate in the travel decision. No source support for inventing more family members or numeric ages.',ev(248,'Her father remained.'),ev(257,"Lyra's mother")),
 fact('best_friends','Lyra and Kirya','Explicit best friends with childhood familiarity, teasing, shared clothing, affection and future separation; not explicitly a romantic couple.',ev(510,"her best friend's expression"),ev(864,'I hate missing my best friend more.')),
 fact('love','Bok and Lyra','Bok’s love is explicit. Lyra cares and is emotionally moved, but refuses a promise or request that he wait. Preserve asymmetric commitment.',ev(821,'I love you.'),ev(826,"I can't ask you to wait six years.")),
 fact('follow_knowledge','Bok and Kirya','Kirya understands Bok’s feelings, gives the confession space and hears his following decision. Lyra does not hear it at the falls; do not give her that knowledge.',ev(836,'Kirya returned slowly enough to give them time.'),ev(843,'too quiet for Lyra'),ev(845,'Kirya heard.')),
 fact('parents_history','Mother and Lyron','Shared parenthood and history of love, repeated departures and waiting. Current legal marital status is not specified; past-tense “loved” is not evidence of death or estrangement.',ev(921,'That is one of the reasons I loved him.'),ev(932,'For your father, the months fill themselves. For us, we feel the shape of what is missing.')),
]
appearance=[
 fact('lyra_body','Lyra persistent observed features','Expressive ears, hair, tail and claws; bare feet during the nighttime sprint. No assigned body color, eye color, height measurement or numeric age.',ev(16,'Her ears rose so sharply'),ev(198,"Lyra's tail curled with pleasure."),ev(230,'bare feet striking the boards'),ev(1006,'Her claws pressed into the seat.')),
 fact('lyra_states','Lyra occasion and emotion states','Ears redden during teasing; wears trail shoes on excursion; wet and gold pollen-streaked on return; wears repaired travel coat and personal case at departure; shortened breath and lowered ears at end.',ev(148,"Lyra's ears flared red."),ev(558,'Lyra adjusted her trail shoes'),ev(860,'exhausted, damp, and streaked with pollen'),ev(951,'Lyra wore her travel coat and one personal case across her back.'),ev(1006,'Her breath shortened.')),
 fact('lyron_body','Lyron appearance and travel condition','Large stature, golden mane longer than last visit, black-and-white uniform dulled by dust, fresh bracer mark and torn travel cloak. Tired on arrival. These details do not define exact species or old/new numeric age.',ev(245,'too large for the doorway'),ev(246,'His golden mane was longer'),ev(246,'his black-and-white uniform'),ev(273,'the torn edge of his travel cloak')),
 fact('kirya_body','Kirya appearance and movement','Tail explicitly curls around observation branch; expressive eyebrows, close physical affection, graceful dance/jump; grief and restrained tears. No reliable exact palette or clothing outfit assigned.',ev(144,"Kirya's eyebrows climbed."),ev(465,"Kirya's tail curled around the branch"),ev(640,'with far more control'),ev(970,'Kirya refused to cry')),
 fact('bok_body','Bok appearance and changing condition','Tall relative to crowd. At waking, disordered hair and flattened ear; mismatched wrist guards and one boot carried while dressing. Yellow pollen covers arms; later wet/exhausted with friends. No exact species or stable fur color.',ev(74,'tall enough to see Lyra over most of the crowd'),ev(565,'hair disordered, one ear flattened from sleep'),ev(572,'two different wrist guards and carried one boot'),ev(685,'yellow-covered arms')),
 fact('mother_appearance','Mother appearance information is limited','Expressions, hand gestures and ceremonial sash are described, but no named species, age, body color or full costume. The sash is being folded; it is not established as worn in every scene.',ev(257,'Relief softened her entire face.'),ev(426,"Lyra's mother folded a ceremonial sash")),
 fact('reflected_colors','Group reflection palette remains unassigned','Green, black and earth-toned shapes describe the trio collectively in a crystal reflection. The source does not map each color to an individual or specify whether it is clothing, body color or refracted light.',ev(758,'green, black, and earth-toned shapes stretched across violet surfaces.')),
]
uncertainties=[
 fact('no_hard_conflict','No incontrovertible plot contradiction found','The full episode is internally coherent at its main causal/timing level. Preserve the specific ambiguities below rather than inventing a contradiction for coverage.',ev(412,'The shuttle departs the morning after next.'),ev(642,'leave Lyr tomorrow'),ev(838,'My shuttle leaves at first light.')),
 fact('time_experience','Trip duration and subjective time','Six Lyr years is explicitly confirmed. Route changes, communication and early return are uncertain. Lyron’s hesitant “Mostly” leaves whether onboard experienced time differs unresolved. Mother’s waiting metaphor must not become a precise relativity mechanism.',ev(395,'Those are all the same six years'),ev(404,'Lyron hesitated'),ev(405,'Mostly'),ev(930,'time moves differently for the one who stays.')),
 fact('biology','Age and biological identity','No numeric ages, exact species/race or precise body-color assignments. “Pups”, ears, tails, claws, purr and mane support animal-like features, but not a formally named species. Lyrans describes inhabitants.',ev(142,'since we were pups'),ev(149,'The mane. The shoulders.'),ev(596,'generations of Lyrans')),
 fact('ohe_type','Ohe and heiress status','Ohe’s entity type and the inheritance attached to “heiress” remain unresolved. Do not invent a deity, kingdom, crown, temple architecture or hereditary office for Lyra.',ev(190,'being the heiress'),ev(321,'High Priestess of Ohe')),
 fact('family_time','Mother’s “loved him”','The wording can describe when she fell in love or a past feeling; it does not establish separation, death or a new partner. Record family/romantic history without filling this gap.',ev(921,'That is one of the reasons I loved him.')),
 fact('moon_timing','Moon and daylight staging precision','Both moons are visible at night, remain faint at the falls and fade later; Sunroot lunch is explicitly midday. Exact celestial periods, clock times and season are not supplied. Do not “correct” the order or assign Earth orbital rules.',ev(169,'One moon burned white. The other hung lower and red'),ev(700,'At midday'),ev(774,'both moons still hovered faintly above the horizon.'),ev(798,'Eventually the white moon faded from the sky. The red followed.')),
 fact('tea_blocking','Tea and room blocking ambiguity','Mother initially prepares tea, then says she could not find Lyra’s tea, and Lyra asks her to take a pot out. This is mild staging ambiguity, not enough evidence of a duplicate mother or contradictory family facts.',ev(285,'Her mother began setting out tea.'),ev(301,"I couldn't find your tea."),ev(303,'Here, Mom, take this out.')),
 fact('reported_claims','Attributed explanations and jokes','Bok’s light-spore explanation is an attributed knowledgeable claim, not a narrated laboratory result; Kirya’s comments about crowds and numb fruit jokes are not tested cosmic laws. No fruit is eaten. “Space might do this” is a hug joke, not an actual vacuum exposure event.',ev(706,'The current carries light-spores'),ev(738,'no fruit eaten.'),ev(517,'Practical safety test. Space might do this.')),
 fact('follow_not_completed','Promises are not completed actions','Bok and Kirya intend later travel; no training, license, departure or successful reunion has yet happened. Lyra only boards the shuttle with Lyron and does not arrive at the colony or cruiser.',ev(844,"Then I'll follow."),ev(872,"I'll train."),ev(998,'the shuttle entered orbit.')),
]

speaker_numbers={
 'lyra':'18 24 26 34 44 53 62 64 82 85 90 102 105 111 125 127 131 141 143 145 148 150 152 157 162 164 166 168 171 173 175 178 183 185 187 189 191 196 198 206 215 223 251 266 268 271 273 275 277 291 298 300 302 303 305 314 316 319 323 337 339 342 344 346 348 350 360 364 366 377 382 390 394 396 411 413 417 442 444 450 453 457 460 462 464 470 472 477 480 487 489 491 498 504 506 508 511 514 516 530 532 534 536 541 543 546 552 554 556 559 570 574 576 589 591 593 611 613 615 621 623 625 643 645 664 666 674 690 692 703 705 707 709 711 718 721 727 751 753 767 780 784 794 804 806 818 823 826 828 831 838 863 865 869 871 889 893 896 898 904 912 914 916 920 933 936 941 958 961 963 973 975 988 990 1011',
 'kirya':'17 20 25 33 35 61 63 84 101 104 106 124 126 132 140 142 146 149 151 155 161 163 167 170 172 177 188 190 193 195 197 199 205 438 443 447 449 451 455 459 461 463 466 471 473 476 479 483 488 492 497 499 501 503 505 507 509 512 515 517 519 553 555 557 560 566 568 571 579 584 586 588 595 600 602 624 626 646 658 661 669 704 713 728 732 735 743 765 782 862 864 866 868 870 872 876 881 895 897 899 972 974 976',
 'bok':'79 115 565 567 573 575 583 585 587 590 592 594 599 601 612 614 620 622 633 635 642 644 657 659 663 665 667 675 689 691 706 708 710 712 719 731 733 750 752 754 781 793 805 808 813 819 821 827 829 839 844 867 880 892 960 962 964',
 'lyron':'249 256 265 267 270 272 274 276 278 292 299 304 311 318 320 328 330 332 338 343 345 349 351 359 361 363 365 367 369 375 379 383 387 395 405 412 414 529 531 535 537 538 545 547 989',
 'mother':'279 301 315 321 341 409 419 903 905 913 915 917 919 921 923 925 930 932 934 938 940 942 957',
 'elder_dancer':'45','cook':'52','older_hunter':'55 890','hunter_companion':'57 59','bridge_worker_unresolved':'76 114 116'
}
speaker_map={}
for speaker,numbers in speaker_numbers.items():
    for number in numbers.split():
        anchor=f'P{int(number):04d}';assert anchor not in speaker_map,anchor;speaker_map[anchor]=speaker
for quote in quotes:
    quote['kind']='title' if quote['paragraph']=='P0005' else 'reported_prior_speech_fragment' if quote['paragraph']=='P0090' else 'direct_speech'
    quote['speaker_key']=None if quote['kind']=='title' else speaker_map.get(quote['paragraph'])
    if quote['kind']!='title': assert quote['speaker_key'],quote
    quote.pop('context',None)
direct=[q for q in quotes if q['kind']=='direct_speech']
assert len(direct)==450 and len({q['paragraph'] for q in direct})==411

page=0;act=''
for para in doc['paragraphs']:
    match=re.fullmatch(r'STORY PAGE (\d+)',para['text'])
    if match: page=int(match.group(1))
    if para['text'].startswith('ACT '):act=para['text']
    para['story_page']=page or None;para['act']=act or None
for quote in quotes:
    quote['story_page']=paragraphs[quote['paragraph']]['story_page']
    quote['act']=paragraphs[quote['paragraph']]['act']
    index=int(quote['paragraph'][1:])
    quote['scene_key']=next((s['key'] for s in scenes if int(s['range']['from'][1:])<=index<=int(s['range']['to'][1:])),None)
    if quote['kind']=='direct_speech':assert quote['scene_key'],quote

metrics={k:doc[k] for k in ['byte_length','paragraph_count','nonempty_paragraph_count','tables','drawings','insertions','deletions','comments']}
metrics.update({'empty_or_break_only_paragraph_count':46,'story_pages':44,'distinct_acts':7,'act_label_occurrences':44,'quoted_spans_total':452,'quote_characters':904,'quoted_paragraphs_total':413,'direct_speech_quote_spans':450,'direct_speech_paragraphs':411,'title_quote_spans':1,'reported_prior_speech_fragments':1,'named_principal_cast':4,'principal_cast_including_unnamed_mother':5,'review_scene_groups':19,'direct_spans_by_speaker':dict(Counter(q['speaker_key'] for q in direct)),'direct_paragraphs_by_speaker':dict(Counter(speaker_map[p] for p in {q['paragraph'] for q in direct})),'direct_spans_by_act':dict(Counter(q['act'] for q in direct))})
checks=[
 'Account for all five principal cast identities and their aliases without invented mother names, numeric ages, precise species or unsupported palette assignments.',
 'Preserve the 44 source story-page labels and seven acts as source structure; 19 scene groups here are an audit convenience, not a mandated compiler scene count.',
 'Recover direct dialogue literally, with speaker and scene/event association. Do not confuse 450 lexical quote spans with 450 semantic turns. Preserve narrative interruptions and source order.',
 'Exclude the quoted title from dialogue; classify P0090’s reported earlier phrase explicitly. Do not fabricate literal quotations for narrated exchanges P0294–P0297 or P0401–P0404.',
 'Preserve parentage, best friendship and asymmetric romantic commitment. Bok’s following decision at P0844 is heard by Kirya, not Lyra.',
 'Pin plans and uncertain future claims as plans: colony founding, six-year route, travel license, mother’s office, and both friends’ later passage.',
 'Separate world Lyr, territory High Forest, the home village, named coastal sites, Maglo system and its unnamed target planet. Retain Ohe/Daya type uncertainty.',
 'Distinguish transport shuttle, future colony cruiser and carved wooden shuttle. Preserve the episodic changing state of clothing, fish parcels, pollen, water and travel gear.',
 'Keep party Night 0, farewell excursion Day 1 and dawn departure Day 2 in order. Do not change six years to six months or imply six years pass during this episode.',
 'End coverage at orbital fear and paternal comfort. Do not invent a cruiser arrival, alien attack, colony landing, romance resolution or actual follow-up journey.'
]
audit={'schema_version':'1.0','audit_kind':'independent_source_expectations','source':{'path':doc['source_path'],'sha256':doc['sha256'],'preserved_original':True,'anchor_definition':'P0001 is the first w:p in word/document.xml body, 1-based, including empty/break-only paragraphs. No tables or text boxes exist. Story page numbers are literal document labels, not verified physical Word pagination.','read_scope':'Full body P0001–P1019 plus header/footer and tracked-change/comment/media structure. No provider or database calls.','layout_limit':'Bundled dependency directory contains Poppler but no LibreOffice executable; no physical-page layout certification is claimed.'},'metrics':metrics,'cast':cast,'supporting_roles':supporting,'locations':locations,'objects_and_world_terms':objects,'scenes':scenes,'relationships':relationships,'appearance_and_states':appearance,'uncertainties':uncertainties,'acceptance_checks':checks,'literal_quoted_spans':quotes}
(out/'interknotted-source-expectations.json').write_text(json.dumps(audit,indent=2,ensure_ascii=False),encoding='utf-8')

def escape(value):return str(value).replace('|','\\|').replace('\n',' ')
def evidence(record):return '; '.join(f"{e['paragraph']}: “{e['quote']}”" for e in record['evidence'])
def table(records):
    rows=['| Subject | Expected source content | Exact short evidence |','| --- | --- | --- |']
    for r in records:
        detail=r['expected']
        if r.get('aliases'):detail+=' Aliases: '+', '.join(r['aliases'])+'.'
        if r.get('identity_caution'):detail+=' '+r['identity_caution']
        rows.append('| '+escape(r['label'])+' | '+escape(detail)+' | '+escape(evidence(r))+' |')
    return '\n'.join(rows)
parts=['# InterKnotted Episode One source acceptance inventory',
 'This independent inventory records what the supplied full episode supports before any Bible extraction is judged. It is an acceptance reference, not generated platform canon. Every evidence quotation below was checked as an exact substring of its cited source paragraph. The original DOCX was only read; no provider, database or storage mutation was performed.',
 '## Source and anchors',
 f"Source: `{doc['source_path']}`. SHA-256: `{doc['sha256']}`. Size: {doc['byte_length']:,} bytes.",
 audit['source']['anchor_definition'],
 'The complete body P0001–P1019 was read. The header is `INTER/KNOTTED    |    EPISODE ONE: THE LAST FALL`; the footer’s cached text is `STORY PAGE 1`. Header/footer text is not dialogue. There are no tables, embedded drawings/media, tracked insertions/deletions, or comments. Most body paragraphs use the default style; the title and subtitle are the only explicitly named paragraph styles.',
 audit['source']['layout_limit'],
 '## Literal counts and dialogue contract',
 '| Measure | Count |\n| --- | ---: |\n'+ '\n'.join(f'| {label} | {value} |' for label,value in [('Body paragraphs including empty and breaks',1019),('Nonempty body paragraphs',973),('Empty or break-only paragraphs',46),('Labeled story pages',44),('Distinct acts',7),('Act label occurrences',44),('All literal double-quoted spans',452),('All paragraphs containing literal double quotes',413),('Direct-speech quote spans excluding title and recalled fragment',450),('Direct-speech source paragraphs',411),('Quoted title spans',1),('Reported earlier speech fragment',1),('Named principal characters',4),('Principal characters including unnamed mother',5)]),
 'The 450 count is lexical quote spans, not semantic turns, sentences or required database rows. Thirty-nine speech paragraphs contain two quoted spans separated by a narrative attribution; a faithful turn can retain both source spans. Some speeches continue over multiple paragraphs. P0005 is the title “The Last Fall”, not dialogue. P0090 quotes Lyra’s earlier phrase “almost figured out the hard part.” inside retrospective narration; preserve it as recalled speech if imported, rather than a new live exchange. Including that recalled phrase gives 451 speech-like quoted spans across 412 paragraphs. Narrated Q/A at P0294–P0297 and P0401–P0404 has no literal quotation and must not acquire invented verbatim text.',
 '| Speaker grouping | Direct quote spans | Direct-speech paragraphs |\n| --- | ---: | ---: |\n'+'\n'.join(f'| {key} | {metrics["direct_spans_by_speaker"][key]} | {metrics["direct_paragraphs_by_speaker"][key]} |' for key in metrics['direct_spans_by_speaker']),
 'Speaker assignments in the JSON are independent source reading using explicit narration and local conversational turns. `bridge_worker_unresolved` deliberately groups an unresolved choice between the two bridge workers; it is not a personal name. Exact dialogue bytes and ordering remain the primary check.',
 '| Act | Story pages | Direct quote spans |\n| --- | --- | ---: |\n'+'\n'.join(f'| {label} | {pages} | {metrics["direct_spans_by_act"][label]} |' for label,pages in [('ACT ONE - THE PARTY','01–06'),('ACT TWO - THE LIGHTS IN THE FOREST','07–12'),('ACT THREE - THE ASK','13–19'),('ACT FOUR - THE DECISION','20–24'),('ACT FIVE - ONE LAST MEMORY','25–37'),('ACT SIX - THE ONES WHO STAY','38–41'),('ACT SEVEN - THE FIRST LEAVING','42–44')]),
 '## Principal cast and identity distinctions',table(cast),
 '## Supporting roles without fabricated names',table(supporting),
 '## Locations and containment',table(locations),
 '## Important objects and world terms',table(objects),
 '## Chronology and major scene coverage',
 'The relative episode clock is party/return/decision/packing on Night 0, the all-day excursion and final evening on Day/Night 1, then departure at dawn on Day 2. These 19 groups cover the full dramatic progression and may be represented as parent scenes with finer events. They are not a demand to create exactly 19 Event rows.',
 '| Group and paragraph range | Time and setting | Required dramatic coverage | Exact short evidence |\n| --- | --- | --- | --- |\n'+'\n'.join('| '+escape(s['key']+' '+s['range']['from']+'–'+s['range']['to'])+' | '+escape(s['time']+' — '+s['location'])+' | '+escape(s['expected'])+' | '+escape(evidence(s))+' |' for s in scenes),
 '## Relationships and knowledge boundaries',table(relationships),
 '## Appearance and occurrence states',table(appearance),
 '## Real uncertainty and apparent contradictions',table(uncertainties),
 '## Acceptance checklist','\n'.join(f'{i}. {check}' for i,check in enumerate(checks,1)),
 '## Audit files',
 '- `interknotted-source-expectations.json` contains this inventory, source metrics and all 452 quoted spans with classification, speaker grouping, story page, act and scene group.\n- `interknotted-source-paragraphs.json` and `.txt` preserve full anchored body text for review.\n- `extract-interknotted.py`, `scan-interknotted-dialogue.py` and `build-interknotted-expectations.py` reproduce the read-only extraction and exact-quote checks. These review files are not seed data and must not be imported into the platform as generated canon.',
]
(out/'interknotted-source-expectations.md').write_text('\n\n'.join(parts)+'\n',encoding='utf-8')
assert hashlib.sha256(Path(doc['source_path']).read_bytes()).hexdigest()==doc['sha256'],'Original source changed'
print(json.dumps({'source_unchanged':True,'cast':len(cast),'scenes':len(scenes),'exact_evidence_quotes':sum(len(r['evidence']) for group in [cast,supporting,locations,objects,scenes,relationships,appearance,uncertainties] for r in group),'metrics':metrics},indent=2))
