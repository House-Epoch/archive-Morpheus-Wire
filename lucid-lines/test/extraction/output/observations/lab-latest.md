# Ingestion Observation Lab

Generated: 2026-07-09T23:01:23.131Z

## Summary

- Active materials: **13** (skipped 0)
- Average score: **79.3/100**
- Average F1: **60%**
- High-severity issues: **0**

## By material kind

| Kind | N | Avg F1 | Avg score | High issues |
|------|--:|-------:|----------:|------------:|
| fountain | 2 | 88% | 95 | 0 |
| pitch_md | 1 | 78% | 92 | 0 |
| season_outline | 1 | 75% | 91 | 0 |
| prose_chapter | 3 | 61% | 78 | 0 |
| lore_bible | 2 | 59% | 77 | 0 |
| screenplay_clean | 1 | 19% | 72 | 0 |
| character_bible | 2 | 52% | 70 | 0 |
| rough_notes | 1 | 26% | 60 | 0 |

## Scoreboard

| ID | Kind | Format | Scenes | Gated | F1 | Score | High |
|----|------|--------|-------:|------:|---:|------:|-----:|
| meridian-fountain | fountain | screenplay | 7 | 11 | 84% | 94 | 0 |
| night-bus-fountain | fountain | screenplay | 2 | 7 | 92% | 95 | 0 |
| flower-courtesan-pitch | pitch_md | document | 6 | 11 | 78% | 92 | 0 |
| inter-knotted-ep1 | prose_chapter | prose | 7 | 14 | 83% | 94 | 0 |
| inter-knotted-ep3 | prose_chapter | prose | 1 | 7 | 83% | 83 | 0 |
| inter-knotted-lore | lore_bible | document | 6 | 13 | 82% | 90 | 0 |
| lyra-bible | character_bible | document | 77 | 9 | 50% | 69 | 0 |
| petey-bible | character_bible | document | 60 | 8 | 55% | 70 | 0 |
| inter-knotted-s1-outline | season_outline | document | 6 | 20 | 75% | 91 | 0 |
| batman-begins-clean | screenplay_clean | screenplay | 325 | 214 | 19% | 72 | 0 |
| power-rangers-rough | rough_notes | prose | 6 | 20 | 26% | 60 | 0 |
| power-rangers-formatted | prose_chapter | screenplay | 94 | 75 | 17% | 57 | 0 |
| inter-knotted-short-lore | lore_bible | document | 77 | 9 | 36% | 64 | 0 |

## Issue tally

- **GATE_DROP_HIGH**: 8
- **TRUNCATED_NAME**: 2
- **TYPE_MISMATCH**: 2


## Priority fixes

- None

## Per-case observations

### meridian-fountain

> Structured sci-fi fountain; ALL-CAPS props common

- File: `master-seed-test.fountain` (9035 chars)
- Format: **screenplay** · scenes: **7** · elapsed: 35ms
- Pipeline: fast 16 → resolve 12 → gated **11** · edges 40 · threads 6
- Quality: F1 **84%** (P=73% R=100%) · score **94/100**
- Characters: Vasquez, Kessler, Rook, Tanaka, Osei
- Locations: found [Meridian Station, Underdeck, Southern Reach] missed [—]
- Entities: `NANA OSEI`[character], `ELENA VASQUEZ`[character], `MERIDIAN STATION`[location], `ROOK`[character], `DR. AUGUST KESSLER`[character], `YUKI TANAKA`[character], `THE UNDERDECK`[location], `Southern Reach`[location], `THE LATTICE`[character], `THE RESONANCE KEY`[prop], `PLASMA WRENCH`[prop]
- Top edges: MERIDIAN STATION↔ROOK(w=4) · NANA OSEI↔MERIDIAN STATION(w=4) · ELENA VASQUEZ↔MERIDIAN STATION(w=3) · MERIDIAN STATION↔YUKI TANAKA(w=3) · NANA OSEI↔ROOK(w=3) · NANA OSEI↔THE RESONANCE KEY(w=3) · MERIDIAN STATION↔THE RESONANCE KEY(w=3) · ROOK↔THE RESONANCE KEY(w=3) · ELENA VASQUEZ↔DR. AUGUST KESSLER(w=2) · ELENA VASQUEZ↔Southern Reach(w=2) · ELENA VASQUEZ↔THE LATTICE(w=2) · MERIDIAN STATION↔DR. AUGUST KESSLER(w=2)
- Story threads: THE RESONANCE KEY; NANA OSEI / ROOK; PLASMA WRENCH; DR. AUGUST KESSLER / ELENA VASQUEZ; ELENA VASQUEZ / THE LATTICE; ROOK / YUKI TANAKA

---

### night-bus-fountain

> Short film fountain; dialogue-only locations

- File: `short-night-bus.fountain` (1641 chars)
- Format: **screenplay** · scenes: **2** · elapsed: 7ms
- Pipeline: fast 7 → resolve 7 → gated **7** · edges 11 · threads 1
- Quality: F1 **92%** (P=86% R=100%) · score **95/100**
- Characters: Maya, Jordan, Alvarez, Holt
- Locations: found [Harbor Station, Pike] missed [—]
- Entities: `MAYA CHEN`[character], `JORDAN REEVES`[character], `SAMIRA HOLT`[character], `ALVAREZ`[character], `CITY BUS`[location], `Harbor Station`[location], `PIKE STREET`[location]
- Top edges: MAYA CHEN↔JORDAN REEVES(w=2) · MAYA CHEN↔ALVAREZ(w=1) · MAYA CHEN↔CITY BUS(w=1) · JORDAN REEVES↔ALVAREZ(w=1) · JORDAN REEVES↔CITY BUS(w=1) · ALVAREZ↔CITY BUS(w=1) · MAYA CHEN↔SAMIRA HOLT(w=1) · MAYA CHEN↔PIKE STREET(w=1) · JORDAN REEVES↔SAMIRA HOLT(w=1) · JORDAN REEVES↔PIKE STREET(w=1) · SAMIRA HOLT↔PIKE STREET(w=1)
- Story threads: JORDAN REEVES / MAYA CHEN

---

### flower-courtesan-pitch

> Markdown pitch with character/location lists

- File: `pitch-flower-courtesan.md` (4471 chars)
- Format: **document** · scenes: **6** · elapsed: 15ms
- Pipeline: fast 11 → resolve 11 → gated **11** · edges 48 · threads 6
- Quality: F1 **78%** (P=64% R=100%) · score **92/100**
- Characters: Mei, Lin, Chou, Zhao, Min Zhu
- Locations: found [Lu Xian, Flower Shop] missed [—]
- Entities: `Mei`[character], `Lu Xian Brothel`[location], `Lin`[character], `Min Zhu`[character], `Madame Chou`[character], `Board`[prop], `Kimono`[prop], `Lin's Flower Shop`[location], `Mats`[prop], `Ribbon`[prop], `Zhao`[character]
- Top edges: Mei↔Lin(w=4) · Mei↔Lu Xian Brothel(w=3) · Lu Xian Brothel↔Lin(w=3) · Mei↔Min Zhu(w=2) · Mei↔Madame Chou(w=2) · Mei↔Board(w=2) · Mei↔Kimono(w=2) · Mei↔Mats(w=2) · Mei↔Ribbon(w=2) · Mei↔Zhao(w=2) · Lu Xian Brothel↔Min Zhu(w=2) · Lu Xian Brothel↔Madame Chou(w=2)
- Story threads: Lu Xian Brothel; Lin / Mei; Board; Kimono; Mats; Ribbon

---

### inter-knotted-ep1

> Long prose chapter; primary quality fixture

- File: `ep1.txt` (93875 chars)
- Format: **prose** · scenes: **7** · elapsed: 75ms
- Pipeline: fast 24 → resolve 20 → gated **14** · edges 69 · threads 6
- Quality: F1 **83%** (P=71% R=100%) · score **94/100**
- Characters: Lyra, Petey, Lyron, Masles, Ssiwo, Watanabe
- Locations: found [Earth, Japan, Tokyo] missed [—]
- Entities: `Lyra`[character], `Petey`[character], `Earth`[location], `Dr. Watanabe`[character], `Commander Lyron Alsire`[character], `Masles`[character], `Ssiwo`[character], `Starlight Weaver`[location], `The Magla Coalition`[faction], `Hokkaid`[character], `Tokyo`[location], `Japan`[location], `Nmeemba`[character], `Observatory`[location]
- Top edges: Earth↔Dr. Watanabe(w=4) · Earth↔Japan(w=4) · Dr. Watanabe↔Japan(w=4) · Lyra↔Earth(w=4) · Petey↔Earth(w=3) · Petey↔Dr. Watanabe(w=3) · Petey↔Japan(w=3) · Earth↔Tokyo(w=3) · Dr. Watanabe↔Tokyo(w=3) · Tokyo↔Japan(w=3) · Lyra↔Commander Lyron Alsire(w=3) · Earth↔Commander Lyron Alsire(w=3)
- Story threads: Earth; Japan; Tokyo; Commander Lyron Alsire / Lyra; Dr. Watanabe / Petey; The Magla Coalition

Issues:
- `[low/TRUNCATED_NAME]` Possible truncation: Japan → Japanese

---

### inter-knotted-ep3

> Short prose episode fragment

- File: `Ep3.txt` (5496 chars)
- Format: **prose** · scenes: **1** · elapsed: 6ms
- Pipeline: fast 8 → resolve 7 → gated **7** · edges 21 · threads 0
- Quality: F1 **83%** (P=71% R=100%) · score **83/100**
- Characters: Lyra, Petey, Lucy, Saber, Himawri
- Type mismatches: Saber expected character, got location
- Entities: `Lyra`[character], `Petey`[character], `Lucy`[character], `Himawri`[character], `Sabre`[character], `Saber`[location], `Suzu`[character]
- Top edges: Lyra↔Petey(w=1) · Lyra↔Lucy(w=1) · Lyra↔Himawri(w=1) · Lyra↔Sabre(w=1) · Lyra↔Saber(w=1) · Lyra↔Suzu(w=1) · Petey↔Lucy(w=1) · Petey↔Himawri(w=1) · Petey↔Sabre(w=1) · Petey↔Saber(w=1) · Petey↔Suzu(w=1) · Lucy↔Himawri(w=1)
- Story threads: —

Issues:
- `[med/TYPE_MISMATCH]` Saber expected character, got location

---

### inter-knotted-lore

> World bible — expect many true extras vs sparse GT

- File: `lore.txt` (6192 chars)
- Format: **document** · scenes: **6** · elapsed: 17ms
- Pipeline: fast 19 → resolve 17 → gated **13** · edges 61 · threads 5
- Quality: F1 **82%** (P=69% R=100%) · score **90/100**
- Characters: Lyra, Petey
- Locations: found [Earth] missed [—]
- Type mismatches: Lyra expected character, got location
- Entities: `Lyra`[location], `Lyron Alsire`[character], `Earth`[location], `Magla Coalition`[faction], `Niagara Falls`[character], `Suzu Li Huan`[character], `Lucy`[character], `Saber Industries`[faction], `Dr. Wanatabe`[character], `Petey`[character], `Guillian`[character], `Hitoshi`[character], `Japan`[location]
- Top edges: Lyra↔Earth(w=3) · Earth↔Niagara Falls(w=3) · Earth↔Saber Industries(w=3) · Lyra↔Magla Coalition(w=2) · Earth↔Magla Coalition(w=2) · Lyra↔Lyron Alsire(w=2) · Lyron Alsire↔Magla Coalition(w=2) · Lyron Alsire↔Earth(w=2) · Lyron Alsire↔Saber Industries(w=2) · Earth↔Dr. Wanatabe(w=2) · Earth↔Japan(w=2) · Niagara Falls↔Saber Industries(w=2)
- Story threads: Earth; Lyra; Saber Industries; Magla Coalition; Dr. Wanatabe / Niagara Falls

Issues:
- `[med/TYPE_MISMATCH]` Lyra expected character, got location
- `[low/GATE_DROP_HIGH]` Gate dropped high-mention seed: Magla (m≈8) — Species/adjective label without personal agency

---

### lyra-bible

> Single-character deep bible

- File: `Lyra_bible.txt` (11720 chars)
- Format: **document** · scenes: **77** · elapsed: 52ms
- Pipeline: fast 29 → resolve 10 → gated **9** · edges 16 · threads 4
- Quality: F1 **50%** (P=33% R=100%) · score **69/100**
- Characters: Lyra
- Entities: `Lyra`[character], `Petey`[character], `Guillian`[character], `Lucy`[character], `Hitoshi`[character], `Masles`[character], `Suzu`[character], `Lyron`[character], `Ssiwo`[character]
- Top edges: Petey↔Guillian(w=3) · Lucy↔Hitoshi(w=2) · Petey↔Suzu(w=2) · Guillian↔Suzu(w=2) · Lyra↔Lucy(w=1) · Guillian↔Hitoshi(w=1) · Lyra↔Masles(w=1) · Petey↔Lucy(w=1) · Guillian↔Lucy(w=1) · Lucy↔Suzu(w=1) · Petey↔Masles(w=1) · Petey↔Ssiwo(w=1)
- Story threads: Guillian / Petey; Guillian / Suzu; Hitoshi / Lucy; Petey / Suzu

Issues:
- `[low/GATE_DROP_HIGH]` Gate dropped high-mention seed: Section 10 (m≈154) — Sanitized name is prose noise or garbage multi-word fragment

---

### petey-bible

> Single-character deep bible

- File: `Peteybible.txt` (8989 chars)
- Format: **document** · scenes: **60** · elapsed: 25ms
- Pipeline: fast 17 → resolve 9 → gated **8** · edges 16 · threads 5
- Quality: F1 **55%** (P=38% R=100%) · score **70/100**
- Characters: Petey
- Entities: `Lyra`[character], `PETEY`[character], `Hitoshi`[character], `Lucy`[character], `Masles`[character], `Sabers`[character], `Earth`[location], `Suzu`[character]
- Top edges: Hitoshi↔Lucy(w=4) · Masles↔Sabers(w=3) · Lyra↔Hitoshi(w=2) · Lyra↔Lucy(w=2) · Lyra↔Suzu(w=2) · Lyra↔Masles(w=1) · Lyra↔Sabers(w=1) · Hitoshi↔Masles(w=1) · Hitoshi↔Sabers(w=1) · Hitoshi↔Suzu(w=1) · Lucy↔Masles(w=1) · Lucy↔Sabers(w=1)
- Story threads: Hitoshi / Lucy; Masles / Sabers; Hitoshi / Lyra; Lucy / Lyra; Lyra / Suzu

Issues:
- `[low/GATE_DROP_HIGH]` Gate dropped high-mention seed: Section 10 (m≈120) — Sanitized name is prose noise or garbage multi-word fragment

---

### inter-knotted-s1-outline

> Full season outline (document format)

- File: `inter-knotted-s1.linted.txt` (156910 chars)
- Format: **document** · scenes: **6** · elapsed: 103ms
- Pipeline: fast 24 → resolve 24 → gated **20** · edges 113 · threads 6
- Quality: F1 **75%** (P=60% R=100%) · score **91/100**
- Characters: Lyra, Petey, Lucy, Suzu, Hitoshi, Guillian, Masles, Lyron
- Locations: found [Earth, Japan] missed [—]
- Entities: `Lyra`[character], `Petey`[character], `Earth`[location], `Lucy`[character], `Lyron Alsire`[character], `Saber Industries`[faction], `Masles`[character], `Suzu`[character], `Magla Coalition`[faction], `Hitoshi Industries`[faction], `Dr. Wanatabe`[character], `Guillian`[character], `Aqua Topia`[character], `Niagara Falls`[location], `Sabers`[character], `Japan`[location], `Huan`[character], `Lyre`[character], `Starlight Weaver`[location], `Great Birth`[character]
- Top edges: Lyra↔Earth(w=3) · Earth↔Saber Industries(w=3) · Earth↔Niagara Falls(w=3) · Lyra↔Magla Coalition(w=2) · Earth↔Magla Coalition(w=2) · Lyra↔Lyron Alsire(w=2) · Lyron Alsire↔Magla Coalition(w=2) · Earth↔Lyron Alsire(w=2) · Earth↔Dr. Wanatabe(w=2) · Earth↔Japan(w=2) · Lyron Alsire↔Saber Industries(w=2) · Saber Industries↔Niagara Falls(w=2)
- Story threads: Earth; Saber Industries; Magla Coalition; Niagara Falls; Aqua Topia / Guillian; Aqua Topia / Lyra

Issues:
- `[low/TRUNCATED_NAME]` Possible truncation: Japan → Japanese
- `[low/GATE_DROP_HIGH]` Gate dropped high-mention seed: Magla (m≈18) — Species/adjective label without personal agency

---

### batman-begins-clean

> Feature screenplay clean text — large

- File: `batman-begins.clean.txt` (166523 chars)
- Format: **screenplay** · scenes: **325** · elapsed: 4196ms
- Pipeline: fast 431 → resolve 220 → gated **214** · edges 1888 · threads 6
- Quality: F1 **19%** (P=10% R=100%) · score **72/100**
- Characters: Bruce, Wayne, Alfred, Gordon, Rachel, Ducard, Falcone
- Locations: found [Gotham] missed [—]
- Entities: `BRUCE WAYNE`[character], `YOUNG BRUCE`[character], `RACHEL GRABS HIS ARM-`[character], `STAMP RACHEL AND GORDON`[character], `ALFRED`[character], `DUCARD`[character], `MOUNTED POLICEMAN. CRANE TURNS`[character], `OLD ASIAN MAN`[character], `FALCONE`[character], `LUCIUS FOX`[character], `WAYNE MANOR DIES`[character], `FOGBOUND ARKHAM ASYLUM`[location], `EARLE`[character], `GOTHAM OPERA HOUSE`[faction], `BATMOBILE`[character], `THOMAS WAYNE`[character], `TRAIN DRIVER`[character], `FLASS`[character], `RA'S AL GHUL`[character], `UNIFORMED COP`[character], `FLAT ROOF`[character], `JUDGE PHELAN`[character], `SECOND TECHNICIAN`[character], `MONORAIL TRACK ABOVE FOGBOUND NARROWS`[character], `TRUCK OUTSIDE THE STACKS`[location], `CORRIDOR OUTSIDE INTERVIEW ROOM`[location], `SIDE ALLEY`[location], `WALL`[location], `Wayne Industries`[faction], `FACING DOCKS`[location], `FINCH`[character], `HIMALAYAS`[character], `BRUCE'S BEDROOM`[location], `WATER BOARD CONTROL ROOM`[prop], `ELEVATED FREEWAY`[character], `GREAT HALL`[location], `HOMELESS MAN`[character], `ENVELOPING THE SECOND THUG`[character], `LOEB`[character], `Assistant District`[character], `BREATHING FAST`[character], `INSERT CUT`[character], `LIMO`[character], `SAME`[character], `CELL`[character], `CRUSHED COP CAR`[location], `WROUGHT IRON SPIRAL STAIRCASE`[location], `DISUSED KITCHEN GARDEN`[location], `ELEVATED TRAIN (MONORAIL)`[location], `FLAMES ARE RISING. SMOKE`[character], `MARTHA`[character], `STAIRWELL`[character], `BATS EXPLODE FROM`[character], `CHINESE BOSS`[character], `COAST GUARD HELICOPTER`[character], `DERELICT BATH HOUSE`[location], `ELEVATOR`[character], `TWO BLONDES`[character], `UNDER THE ARCHES`[location], `BOUNCER`[character], `CAVERNS BENEATH WAYNE MANOR`[location], `EXECUTIVE`[character], `FIRST THUG`[character], `LIBRARY`[location], `TUMBLER ON TEST TRACK`[location], `BATCAVE`[character], `FALCONE'S BASEMENT CLUB`[location], `RIPPLES FROM THE MACHINE`[character], `UNMARKED POLICE SEDAN`[character], `WHITE FOG`[character], `BOARD MEMBER`[character], `DOUBLE-BLOOMED BLUE POPPY`[character], `HOTEL ROBES`[character], `PARKING GARAGE`[character], `PICKS UP`[character], `REPORTERS`[character], `ROOFTOP`[character], `SURFACE STREETS BELOW THE MONORAIL`[location], `WAREHOUSE`[character], `CLOSE ON`[location], `ELDERLY SOCIETY DAME`[character], `JUMPY THUG`[character], `THIRD THUG`[character], `BEHIND THE FACE OF`[character], `COURTHOUSE`[character], `CUSTOMS AGENT`[character], `DISUSED WELL SHAFT`[location], `DOCK AREA`[location], `ENORMOUS MAN`[character], `JESSICA`[character], `MICROWAVE EMITTER`[character], `OF THE WATERFALL`[character], `PRISON OFFICIAL`[location], `SOLITARY`[character], `TURNS BACK`[character], `ABANDONED REFECTORY`[character], `APPLIED SCIENCES DIVISION`[character], `BASEBALL BAT SMASHES`[character], `BRIDGE TO ARKHAM/NARROWS`[location], `CURTAIN OF WATER`[character], `DARKNESS ADVANCING TOWARDS`[character], `DOCK EMPLOYEE`[location], `GORDON'S APARTMENT`[location], `GREENHOUSE`[character], `GROUNDS`[character], `IN THE BACK`[character], `INMATE`[character], `MOUNTAIN`[character], `OLD WELL`[character], `PARKING LOT`[location], `PRISON COURTYARD`[location], `SIDE ENTRANCE`[location], `STEAM. FIRE`[character], `STUDY`[character], `THE HOOD`[character], `WAYNE PLAZA`[location], `ALUMINUM BARRELS`[character], `BLACK SHAPE LANDS ON`[character], `BULLPEN`[character], `CHAIRMAN`[character], `CLOSES HIS EYES`[character], `CLOSING IN`[character], `CRANE'S OFFICE`[location], `DARK CLOAKED FIGURE`[character], `DARK CREVICE`[character], `DERELICT CORRIDOR`[location], `DESERTED CARGO SHIP`[character], `DRAGGING HIM OFF INTO`[character], `EARLE'S OFFICE`[location], `ELDERLY MAN`[character], `ENGINE ROARS`[character], `FINISHES LOADING HIS GUN`[character], `FIRST TECHNICIAN`[character], `GARDENS`[character], `GATES`[character], `MASTER BEDROOM`[location], `MOVING IN`[character], `ROCKETS FORWARD`[character], `SCREAMS ECHO`[character], `SHANGHAI`[character], `SHOOT OUT- RIGID FINGER`[character], `STREET PERSON`[location], `THREE MEN`[character], `TIGHTLY-CURVING EXIT RAMP`[character], `AFRICAN PORT TOWN`[location], `AND CLOSER`[character], `ARCTIC OCEAN`[location], `BACK ALLEY`[location], `BAT SYMBOL`[character], `BAT'S WING`[character], `BHUTAN`[character], `BHUTANESE JAIL`[location], `BLINKING LIGHTS`[character], `CLIMBER'S BAR`[location], `COMING TO`[character], `CONCOURSE`[location], `COUNTY JAIL`[location], `COWERING SWATS`[location], `CROWDED MARKET`[location], `D.A.'S OFFICE`[location], `DESERTED WING`[location], `DISPATCHER`[character], `DISSOLVE TO`[character], `DISTRICT ATTORNEY'S OFFICE`[location], `DISUSED WING`[location], `DOOR SMASHES`[character], `DOWNTOWN GOTHAM`[location], `EASTERN EUROPE`[location], `FABRIC GLOVE`[character], `FALAFEL STAND`[location], `FINCH'S OFFICE`[location], `FREEWAY HEADING OUT OF GOTHAM`[location], `FRONT DOOR`[location], `FROZEN LAKE`[location], `GIANT BAT`[character], `Gotham City District`[location], `GRAPPLING HOOK`[character], `HOTEL RESTAURANT`[location], `INTO THE AIR`[character], `LOBBY`[location], `MAITRE' D`[character], `MASSIVE HOLE`[character], `MIST`[location], `OPENS FIRE`[character], `OUTER OFFICE`[location], `OVER GOTHAM`[character], `PANIC ATTACK GULPS AIR`[character], `PARKING GARAGE- TAKING OUT`[character], `PITCHED CHATEAU-STYLE TILE ROOF`[character], `PLAZA- DIGGING THROUGH THE`[location], `POLICE CARS`[character], `POLICE HEADQUARTERS`[location], `PRIVATE JET`[character], `PULLED UP`[character], `RACHEL'S APARTMENT`[location], `RACING ALONG`[character], `RAMPLESS JUMP`[character], `ROUNDHOUSE KICK`[character], `SHADOW DROPS`[character], `SHERPA'S HUT`[location], `SHIPPING CRATE`[character], `SIDE DOOR`[location], `SMALL TURNOFF`[location], `SMASHING ALONG THROUGH`[character], `STONE STAIRCASE`[location], `STRIKES DOWN`[character], `THERE HE IS`[character], `THIRD SWAT`[character], `THRONE ROOM`[location], `TINY HAMLET`[location], `UPSIDE DOWN`[character], `UPWARDS`[character], `WAYNE STATION PLATFORM`[location], `WOODED PATH`[location]
- Top edges: BRUCE WAYNE↔OLD ASIAN MAN(w=61) · BRUCE WAYNE↔WAYNE MANOR DIES(w=39) · OLD ASIAN MAN↔WAYNE MANOR DIES(w=39) · RACHEL GRABS HIS ARM-↔OLD ASIAN MAN(w=34) · BRUCE WAYNE↔YOUNG BRUCE(w=32) · BRUCE WAYNE↔ALFRED(w=31) · YOUNG BRUCE↔OLD ASIAN MAN(w=26) · ALFRED↔OLD ASIAN MAN(w=24) · BATMOBILE↔UNIFORMED COP(w=23) · BRUCE WAYNE↔THOMAS WAYNE(w=20) · OLD ASIAN MAN↔BATMOBILE(w=20) · ALFRED↔WAYNE MANOR DIES(w=19)
- Story threads: WALL; BRUCE WAYNE / OLD ASIAN MAN; OLD ASIAN MAN / RACHEL GRABS HIS ARM-; CRUSHED COP CAR; BATMOBILE / UNIFORMED COP; GOTHAM OPERA HOUSE

Issues:
- `[low/GATE_DROP_HIGH]` Gate dropped high-mention seed: /EXT. RACHEL'S CAR ON SURFACE STREETS (m≈42) — Sanitized name is prose noise or garbage multi-word fragment
- `[low/GATE_DROP_HIGH]` Gate dropped high-mention seed: /EXT. ROLLS ROYCE ON GOTHAM STREETS (m≈24) — Sanitized name is prose noise or garbage multi-word fragment

---

### power-rangers-rough

> Conversational brainstorm notes — stress test for noise

- File: `rough draft.txt` (64703 chars)
- Format: **prose** · scenes: **6** · elapsed: 81ms
- Pipeline: fast 22 → resolve 21 → gated **20** · edges 172 · threads 6
- Quality: F1 **26%** (P=15% R=100%) · score **60/100**
- Characters: Rita, Tommy
- Entities: `Yellow Ranger`[character], `Red Ranger`[character], `Rita`[character], `Pink Ranger`[character], `Blue Ranger`[character], `Black Ranger`[character], `Power Rangers`[character], `White Ranger`[character], `Tommy`[character], `Mighty Morphin`[character], `Zord`[character], `Green Ranger`[character], `Gregory`[character], `Koa`[character], `Greg`[character], `Kylo`[character], `Rocky`[character], `Earl`[character], `NASA`[location], `Rex`[character]
- Top edges: Yellow Ranger↔Power Rangers(w=6) · Yellow Ranger↔Red Ranger(w=4) · Yellow Ranger↔Rita(w=4) · Yellow Ranger↔Pink Ranger(w=4) · Yellow Ranger↔Blue Ranger(w=4) · Yellow Ranger↔Black Ranger(w=4) · Yellow Ranger↔Tommy(w=4) · Red Ranger↔Rita(w=4) · Red Ranger↔Pink Ranger(w=4) · Red Ranger↔Blue Ranger(w=4) · Red Ranger↔Black Ranger(w=4) · Red Ranger↔Power Rangers(w=4)
- Story threads: Power Rangers / Yellow Ranger; Black Ranger / Blue Ranger; Black Ranger / Pink Ranger; Black Ranger / Power Rangers; Black Ranger / Red Ranger; Black Ranger / Rita

Issues:
- `[low/GATE_DROP_HIGH]` Gate dropped high-mention seed: GPT (m≈9) — Sanitized name is prose noise or garbage multi-word fragment

---

### power-rangers-formatted

> Formatted treatment — better structure than rough draft

- File: `POWER_RANGERS_RISE_OF_SOLSTICE_FORMATTED.txt` (113414 chars)
- Format: **screenplay** · scenes: **94** · elapsed: 696ms
- Pipeline: fast 103 → resolve 74 → gated **75** · edges 615 · threads 6
- Quality: F1 **17%** (P=9% R=100%) · score **57/100**
- Characters: Zane, Rita, Tommy
- Entities: `ZOE IN WAREHOUSE`[character], `CUT TO BLACK`[character], `GREGORY ON BIKE`[character], `MARVIN CRANE`[character], `RITA REPULSA`[character], `KOA VILLET`[character], `TV. TOMMY OLIVER`[character], `AVA TAYLOR`[character], `ANDROS`[character], `TIME FORCE COMMAND CENTER`[location], `Command Center`[location], `RED POWER RANGER`[character], `SOLSTICE RANGER`[character], `CRYSTALLINE PYRAMID STRUCTURE`[character], `ZANE`[character], `EARTH`[location], `TRINI TAYLOR`[character], `ZAK TAYLOR`[character], `POWER COINS`[character], `WHITE RANGER`[character], `DAYS BEFORE CELESTIAL ALIGNMENT`[character], `ALPHA INTELLIGENCE`[character], `ABANDONED WAREHOUSE DISTRICT`[location], `BLACK POWER COIN`[character], `QUANTUM RESEARCH FACILITY`[location], `ALL SPACE RANGERS`[character], `BLACK RANGER`[character], `GREEN RANGER`[character], `TOMMY'S HIDDEN OFFICE`[location], `WHITE DRAGON ZORD`[character], `ANGEL GROVE HIGH SCHOOL`[location], `BRUTAL FIGHT SEQUENCE`[character], `CLIFF FACE`[location], `YELLOW RANGER`[character], `ARENA`[character], `BEHIND GAS STATION`[location], `BLUE RANGER`[character], `PRICE`[character], `ENERGY WALLS`[character], `INTENSE BATTLE SEQUENCE`[character], `PYRAMID CHAMBER`[location], `RED DAGGER`[character], `RITA'S VOICE`[character], `SABER-TOOTH TIGER`[character], `TAYLOR FAMILY HOME`[character], `TIME FORCE ATTENDANT`[character], `ALIGNMENT SITE`[character], `BRIEF FLASHES:`[location], `CLASSIC MORPHING SEQUENCE`[character], `CLIFF OVERLOOKING WATERFALL`[location], `COMBAT TRAINING AREA`[location], `CONDITIONING ROOM`[location], `DATACENTER TOWERS`[location], `FOREST APPROACH`[location], `FOREST CLEARING`[location], `FOREST EDGE`[location], `FOREST MAZE`[character], `FOREST PATH`[character], `INDUSTRIAL ROAD`[location], `LOCKER ROOM`[location], `MODEST SUBURBAN HOME`[location], `MOON BASE RUINS`[location], `MOUNTAIN SUMMIT`[character], `POWER RANGERS: RISE OF SOLSTICE`[character], `PYRAMID BASE`[location], `RAGING RIVER`[character], `RITA'S HIDDEN CAVE`[character], `SPARRING CHAMBER`[location], `SPORTS BAR`[location], `STORM SHADOW MINIONS`[character], `TECH LAB`[location], `TITLE CARD`[character], `TRAINING MONTAGE`[character], `TWO YEARS EARLIER`[character], `WEAPONS LAB`[location]
- Top edges: ZOE IN WAREHOUSE↔CUT TO BLACK(w=70) · ZOE IN WAREHOUSE↔GREGORY ON BIKE(w=42) · ZOE IN WAREHOUSE↔MARVIN CRANE(w=40) · CUT TO BLACK↔GREGORY ON BIKE(w=38) · ZOE IN WAREHOUSE↔AVA TAYLOR(w=35) · CUT TO BLACK↔MARVIN CRANE(w=32) · ZOE IN WAREHOUSE↔TIME FORCE COMMAND CENTER(w=32) · CUT TO BLACK↔AVA TAYLOR(w=31) · ZOE IN WAREHOUSE↔KOA VILLET(w=29) · TIME FORCE COMMAND CENTER↔Command Center(w=29) · ZOE IN WAREHOUSE↔Command Center(w=28) · MARVIN CRANE↔AVA TAYLOR(w=27)
- Story threads: CUT TO BLACK / ZOE IN WAREHOUSE; GREGORY ON BIKE / ZOE IN WAREHOUSE; CUT TO BLACK / GREGORY ON BIKE; MARVIN CRANE / ZOE IN WAREHOUSE; AVA TAYLOR / ZOE IN WAREHOUSE; KOA VILLET / ZOE IN WAREHOUSE

---

### inter-knotted-short-lore

> Short collab / lore fragment

- File: `Inter_Knotted (6).txt` (11726 chars)
- Format: **document** · scenes: **77** · elapsed: 60ms
- Pipeline: fast 29 → resolve 10 → gated **9** · edges 16 · threads 4
- Quality: F1 **36%** (P=22% R=100%) · score **64/100**
- Characters: Lyra, Petey
- Entities: `Lyra`[character], `Petey`[character], `Guillian`[character], `Lucy`[character], `Hitoshi`[character], `Masles`[character], `Suzu`[character], `Lyron`[character], `Ssiwo`[character]
- Top edges: Petey↔Guillian(w=3) · Lucy↔Hitoshi(w=2) · Petey↔Suzu(w=2) · Guillian↔Suzu(w=2) · Lyra↔Lucy(w=1) · Guillian↔Hitoshi(w=1) · Lyra↔Masles(w=1) · Petey↔Lucy(w=1) · Guillian↔Lucy(w=1) · Lucy↔Suzu(w=1) · Petey↔Masles(w=1) · Petey↔Ssiwo(w=1)
- Story threads: Guillian / Petey; Guillian / Suzu; Hitoshi / Lucy; Petey / Suzu

Issues:
- `[low/GATE_DROP_HIGH]` Gate dropped high-mention seed: Section 10 (m≈154) — Sanitized name is prose noise or garbage multi-word fragment

---

## Iterate protocol

1. Fix highest-severity issues first (CHAR_MISS, LOC_MISS, NOISE_LEAK).
2. Re-run: `npx tsx scripts/observe-ingestion-lab.ts`
3. Compare `lab-latest.json` summary.avgScore / issueTally.
4. Keep macro F1 stable across fountain + prose + pitch before chasing rough notes.
