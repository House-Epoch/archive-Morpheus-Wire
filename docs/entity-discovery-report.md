# Entity Discovery Diagnostic Report

**Source**: Inter Knotted Season 1 (`inter-knotted-s1.linted.txt`)
**Generated**: 2026-03-15T03:47:28.115Z

## Ground Truth

| Category | Entities |
|---|---|
| Characters (10) | Lyra, Petey, Lucy, Suzu, Hitoshi, Guillian, Masles, Lyron, Dr. Wanatabe, Saber |
| Locations (6) | Japan, Earth, Niagara Falls, tailor shop, remote island, yacht |
| Factions (2) | Saber Industries, Magla Coalition |

---

## Sampling Point Comparison

| Point | Description | Total | Chars Found | Locs Found | Factions | False Pos | Type Acc |
|---|---|---|---|---|---|---|---|
| **SP1** | characters_present from parseScriptAuto across all scenes | 33 | 10/10 | 3/6 | 2/2 | 13 | N/A — no type scoring yet |
| **SP2** | extractAllEntities(text, gtCharNames, gtLocNames) — seeded w | 16 | 10/10 | 6/6 | 1/2 | 0 | 16/16 |
| **SP3** | EntityCandidate[] pre-scoring — raw name extraction before a | 520 | 10/10 | 4/6 | 2/2 | 445 | N/A — pre-scoring |
| **SP4** | After scoreEntityTypes — type assigned, split into confirmed | 168 | 10/10 | 3/6 | 2/2 | 131 | 28/37 |
| **SP5** | After filterNoise — noise and low-confidence removed | 158 | 10/10 | 3/6 | 2/2 | 121 | 28/37 |
| **SP6** | After alias detection — full runResolve pipeline complete | 158 | 10/10 | 3/6 | 2/2 | 121 | 28/37 |
| **SP7** | Raw regex capitalized proper names (≥2 occurrences), bypassi | 168 | 10/10 | 3/6 | 2/2 | 131 | N/A — no type scoring |
| **SP8** | Python enricher simulation — scene parse + raw mentions → ca | 139 | 10/10 | 4/6 | 2/2 | 110 | 22/29 |

---

## Detailed Scorecards

### SP1 — characters_present from parseScriptAuto across all scenes

- **Total entities**: 33
- **Characters found**: 10/10
- **Characters missed**: none
- **Locations found**: 3/6
- **Locations missed**: tailor shop, remote island, yacht
- **Factions found**: 2/2
- **False positives**: 13
- **Type accuracy**: N/A — no type scoring yet

**Notes:**
- Format detected: document
- Total scenes parsed: 6
- All names found: Magla, Lyrans, Earth, Lyre, Lyron, Alsire, Birth, Wanatabe, Saber, Japan, Relay, Captain, Niagara, Dr. Wanatabe, Captain Lyron, Lyra, Aqua, Topia, Guillian, Inter, Knotted, Outline, Petey, Lucy, Hitoshi, Masles, Suzu, Lyran, Don, Grammar, Sabers, Repair, May

**Entities (first 30):**

| Name | Type | Conf | Mentions | GT Key | FP? |
|---|---|---|---|---|---|
| Magla | character | 1.00 | - | Magla Coalition | ✓ |
| Lyrans | character | 1.00 | - | Lyra | ✓ |
| Earth | character | 1.00 | - | Earth | ✓ |
| Lyre | character | 1.00 | - |  | ✗ |
| Lyron | character | 1.00 | - | Lyron | ✓ |
| Alsire | character | 1.00 | - |  | ✗ |
| Birth | character | 1.00 | - |  | ✗ |
| Wanatabe | character | 1.00 | - | Dr. Wanatabe | ✓ |
| Saber | character | 1.00 | - | Hitoshi | ✓ |
| Japan | character | 1.00 | - | Japan | ✓ |
| Relay | character | 1.00 | - |  | ✗ |
| Captain | character | 1.00 | - | Lyron | ✓ |
| Niagara | character | 1.00 | - | Niagara Falls | ✓ |
| Dr. Wanatabe | character | 1.00 | - | Dr. Wanatabe | ✓ |
| Captain Lyron | character | 1.00 | - | Lyron | ✓ |
| Lyra | character | 1.00 | - | Lyra | ✓ |
| Aqua | character | 1.00 | - |  | ✗ |
| Topia | character | 1.00 | - |  | ✗ |
| Guillian | character | 1.00 | - | Guillian | ✓ |
| Inter | character | 1.00 | - |  | ✗ |
| Knotted | character | 1.00 | - |  | ✗ |
| Outline | character | 1.00 | - |  | ✗ |
| Petey | character | 1.00 | - | Petey | ✓ |
| Lucy | character | 1.00 | - | Lucy | ✓ |
| Hitoshi | character | 1.00 | - | Hitoshi | ✓ |
| Masles | character | 1.00 | - | Masles | ✓ |
| Suzu | character | 1.00 | - | Suzu | ✓ |
| Lyran | character | 1.00 | - | Lyra | ✓ |
| Don | character | 1.00 | - |  | ✗ |
| Grammar | character | 1.00 | - |  | ✗ |
| ... | *3 more* | | | | |

---

### SP2 — extractAllEntities(text, gtCharNames, gtLocNames) — seeded with GT names

- **Total entities**: 16
- **Characters found**: 10/10
- **Characters missed**: none
- **Locations found**: 6/6
- **Locations missed**: none
- **Factions found**: 1/2
- **False positives**: 0
- **Type accuracy**: 16/16

**Notes:**
- Input seeded with ground-truth names — measures field extraction quality, not discovery
- Entity extractor only extracts FIELDS for names you give it — not an entity discoverer

**Entities (first 30):**

| Name | Type | Conf | Mentions | GT Key | FP? |
|---|---|---|---|---|---|
| Lyra | character | 1.00 | - | Lyra | ✓ |
| Petey | character | 1.00 | - | Petey | ✓ |
| Lucy | character | 1.00 | - | Lucy | ✓ |
| Suzu | character | 1.00 | - | Suzu | ✓ |
| Hitoshi | character | 1.00 | - | Hitoshi | ✓ |
| Guillian | character | 1.00 | - | Guillian | ✓ |
| Masles | character | 1.00 | - | Masles | ✓ |
| Lyron | character | 1.00 | - | Lyron | ✓ |
| Dr. Wanatabe | character | 1.00 | - | Dr. Wanatabe | ✓ |
| Saber | character | 1.00 | - | Hitoshi | ✓ |
| Japan | location | 1.00 | - | Japan | ✓ |
| Earth | location | 1.00 | - | Earth | ✓ |
| Niagara Falls | location | 1.00 | - | Niagara Falls | ✓ |
| tailor shop | location | 1.00 | - | tailor shop | ✓ |
| remote island | location | 1.00 | - | remote island | ✓ |
| yacht | location | 1.00 | - | yacht | ✓ |

---

### SP3 — EntityCandidate[] pre-scoring — raw name extraction before any type scoring

- **Total entities**: 520
- **Characters found**: 10/10
- **Characters missed**: none
- **Locations found**: 4/6
- **Locations missed**: remote island, yacht
- **Factions found**: 2/2
- **False positives**: 445
- **Type accuracy**: N/A — pre-scoring

**Notes:**
- Total pre-scoring candidates: 520
- Includes ≥1 mention names
- Top mentions: Lyra(261), Petey(148), Earth(70), Lucy(59), Season(48), Episode(43), Knotted(41), Inter(41), Outline(32), Lyron(31)

**Entities (first 30):**

| Name | Type | Conf | Mentions | GT Key | FP? |
|---|---|---|---|---|---|
| Season | unknown | 0.00 | 48 |  | ✗ |
| Outline
Inter | unknown | 0.00 | 2 |  | ✗ |
| Knotted | unknown | 0.00 | 41 |  | ✗ |
| Lyra | unknown | 0.00 | 261 | Lyra | ✓ |
| Lyran | unknown | 0.00 | 15 | Lyra | ✓ |
| Petey | unknown | 0.00 | 148 | Petey | ✓ |
| Earth | unknown | 0.00 | 70 | Earth | ✓ |
| Throughout | unknown | 0.00 | 1 |  | ✗ |
| Wanatabe | unknown | 0.00 | 12 | Dr. Wanatabe | ✓ |
| Saber Industries | unknown | 0.00 | 8 | Saber | ✓ |
| Magla Coalition | unknown | 0.00 | 7 | Magla Coalition | ✓ |
| Captain Lyron | unknown | 0.00 | 4 | Lyron | ✓ |
| Immediately | unknown | 0.00 | 1 |  | ✗ |
| Japan | unknown | 0.00 | 5 | Japan | ✓ |
| Because | unknown | 0.00 | 4 |  | ✗ |
| Saber | unknown | 0.00 | 10 | Hitoshi | ✓ |
| Niagara Falls | unknown | 0.00 | 4 | Niagara Falls | ✓ |
| Hitoshi Saber | unknown | 0.00 | 4 | Hitoshi | ✓ |
| Lucy | unknown | 0.00 | 59 | Lucy | ✓ |
| Hitoshi | unknown | 0.00 | 16 | Hitoshi | ✓ |
| Suzu Li Huan | unknown | 0.00 | 3 | Suzu | ✓ |
| For Suzu | unknown | 0.00 | 1 | Suzu | ✓ |
| Suzu | unknown | 0.00 | 24 | Suzu | ✓ |
| Next | unknown | 0.00 | 2 |  | ✗ |
| Guillian Wanismo | unknown | 0.00 | 2 | Guillian | ✓ |
| Guillian | unknown | 0.00 | 12 | Guillian | ✓ |
| Meanwhile | unknown | 0.00 | 1 |  | ✗ |
| Masles | unknown | 0.00 | 27 | Masles | ✓ |
| However | unknown | 0.00 | 4 |  | ✗ |
| During | unknown | 0.00 | 7 |  | ✗ |
| ... | *490 more* | | | | |

---

### SP4 — After scoreEntityTypes — type assigned, split into confirmed/ambiguous

- **Total entities**: 168
- **Characters found**: 10/10
- **Characters missed**: none
- **Locations found**: 3/6
- **Locations missed**: tailor shop, remote island, yacht
- **Factions found**: 2/2
- **False positives**: 131
- **Type accuracy**: 28/37

**Notes:**
- Confirmed (≥0.7): 54, Ambiguous: 114
- Misclassified GT chars: Lyra: typed as location (conf=0.85) — scores: {"dialogue":0,"caps_cue":0,"scene_header":0.2,"action_verbs":0,"prepositions":0,"noise":0,"structure":{}} | Petey: typed as location (conf=0.60) — scores: {"dialogue":0,"caps_cue":0,"scene_header":0,"action_verbs":0,"prepositions":0.1,"noise":0,"structure":{}} | Hitoshi Industries: typed as faction (conf=0.90) — scores: {"dialogue":0,"caps_cue":0,"scene_header":0,"action_verbs":0,"prepositions":0,"noise":0,"structure":{"faction_keyword":0.2}} | Saber Industries: typed as faction (conf=0.90) — scores: {"dialogue":0,"caps_cue":0,"scene_header":0,"action_verbs":0,"prepositions":0.2,"noise":0,"structure":{"faction_keyword":0.2}}
- Lyra: typed as location (conf=0.85) — scores: {"dialogue":0,"caps_cue":0,"scene_header":0.2,"action_verbs":0,"prepositions":0,"noise":0,"structure":{}}
- Petey: typed as location (conf=0.60) — scores: {"dialogue":0,"caps_cue":0,"scene_header":0,"action_verbs":0,"prepositions":0.1,"noise":0,"structure":{}}
- Hitoshi Industries: typed as faction (conf=0.90) — scores: {"dialogue":0,"caps_cue":0,"scene_header":0,"action_verbs":0,"prepositions":0,"noise":0,"structure":{"faction_keyword":0.2}}
- Saber Industries: typed as faction (conf=0.90) — scores: {"dialogue":0,"caps_cue":0,"scene_header":0,"action_verbs":0,"prepositions":0.2,"noise":0,"structure":{"faction_keyword":0.2}}

**Entities (first 30):**

| Name | Type | Conf | Mentions | GT Key | FP? |
|---|---|---|---|---|---|
| Saber Industries | faction | 0.90 | 8 | Saber | ✓ |
| Magla Coalition | faction | 0.90 | 7 | Magla Coalition | ✓ |
| Hitoshi Industries | faction | 0.90 | 3 | Hitoshi | ✓ |
| Lyra | location | 0.85 | 261 | Lyra | ✓ |
| Earth | location | 0.85 | 70 | Earth | ✓ |
| Thank | noise | 0.85 | 8 |  | ✗ |
| Yes | noise | 0.85 | 4 |  | ✗ |
| Halfway | location | 0.85 | 3 |  | ✗ |
| Slowly | noise | 0.85 | 3 |  | ✗ |
| Together | noise | 0.85 | 2 |  | ✗ |
| Better | noise | 0.85 | 2 |  | ✗ |
| Though | noise | 0.85 | 2 |  | ✗ |
| Someone | noise | 0.85 | 2 |  | ✗ |
| Hello | noise | 0.85 | 2 |  | ✗ |
| Son | location | 0.85 | 2 |  | ✗ |
| Officer | noise | 0.85 | 2 |  | ✗ |
| Saber | location | 0.80 | 10 | Hitoshi | ✓ |
| Japan | location | 0.80 | 5 | Japan | ✓ |
| Captain Lyron | character | 0.80 | 4 | Lyron | ✓ |
| Niagara Falls | location | 0.80 | 4 | Niagara Falls | ✓ |
| Hitoshi Saber | location | 0.80 | 4 | Hitoshi | ✓ |
| Hokkaid | location | 0.80 | 4 |  | ✗ |
| Tokyo | location | 0.80 | 3 |  | ✗ |
| Thirty | location | 0.80 | 2 |  | ✗ |
| Commander Lyron Alsire | character | 0.80 | 2 | Lyron | ✓ |
| Himawri | character | 0.75 | 18 |  | ✗ |
| Sabre | character | 0.75 | 12 |  | ✗ |
| Three | character | 0.75 | 9 |  | ✗ |
| Does | character | 0.75 | 4 |  | ✗ |
| Day | character | 0.75 | 4 |  | ✗ |
| ... | *138 more* | | | | |

---

### SP5 — After filterNoise — noise and low-confidence removed

- **Total entities**: 158
- **Characters found**: 10/10
- **Characters missed**: none
- **Locations found**: 3/6
- **Locations missed**: tailor shop, remote island, yacht
- **Factions found**: 2/2
- **False positives**: 121
- **Type accuracy**: 28/37

**Notes:**
- Kept: 158, Removed as noise: 10
- GT entities lost to noise filter: none
- Removed names: Thank, Yes, Slowly, Together, Better, Though, Someone, Hello, Officer, Episode

**Entities (first 30):**

| Name | Type | Conf | Mentions | GT Key | FP? |
|---|---|---|---|---|---|
| Saber Industries | faction | 0.90 | 8 | Saber | ✓ |
| Magla Coalition | faction | 0.90 | 7 | Magla Coalition | ✓ |
| Hitoshi Industries | faction | 0.90 | 3 | Hitoshi | ✓ |
| Lyra | location | 0.85 | 261 | Lyra | ✓ |
| Earth | location | 0.85 | 70 | Earth | ✓ |
| Halfway | location | 0.85 | 3 |  | ✗ |
| Son | location | 0.85 | 2 |  | ✗ |
| Saber | location | 0.80 | 10 | Hitoshi | ✓ |
| Japan | location | 0.80 | 5 | Japan | ✓ |
| Captain Lyron | character | 0.80 | 4 | Lyron | ✓ |
| Niagara Falls | location | 0.80 | 4 | Niagara Falls | ✓ |
| Hitoshi Saber | location | 0.80 | 4 | Hitoshi | ✓ |
| Hokkaid | location | 0.80 | 4 |  | ✗ |
| Tokyo | location | 0.80 | 3 |  | ✗ |
| Thirty | location | 0.80 | 2 |  | ✗ |
| Commander Lyron Alsire | character | 0.80 | 2 | Lyron | ✓ |
| Himawri | character | 0.75 | 18 |  | ✗ |
| Sabre | character | 0.75 | 12 |  | ✗ |
| Three | character | 0.75 | 9 |  | ✗ |
| Does | character | 0.75 | 4 |  | ✗ |
| Day | character | 0.75 | 4 |  | ✗ |
| Magla | character | 0.75 | 4 | Magla Coalition | ✓ |
| Suzu Li Huan | character | 0.75 | 3 | Suzu | ✓ |
| The Magla | character | 0.75 | 3 | Magla Coalition | ✓ |
| May | character | 0.75 | 3 |  | ✗ |
| Fear | character | 0.75 | 3 |  | ✗ |
| Repair | character | 0.75 | 3 |  | ✗ |
| Next | character | 0.75 | 2 |  | ✗ |
| With Guillian | character | 0.75 | 2 | Guillian | ✓ |
| Planetary | character | 0.75 | 2 |  | ✗ |
| ... | *128 more* | | | | |

---

### SP6 — After alias detection — full runResolve pipeline complete

- **Total entities**: 158
- **Characters found**: 10/10
- **Characters missed**: none
- **Locations found**: 3/6
- **Locations missed**: tailor shop, remote island, yacht
- **Factions found**: 2/2
- **False positives**: 121
- **Type accuracy**: 28/37

**Notes:**
- Alias groups confirmed (≥0.7): 14
- Alias candidates (<0.7): 6
- Hitoshi/Saber merged: false
- Suzu/Suzu Li Huan merged: true
- All alias groups: Lyra→[With Lyra]; Inter→[Outline
Inter]; Outline→[Outline

Strengths]; Lyron→[Captain Lyron,Lyron Alsire,Commander Lyron Alsire]; Masles→[Security Masles]; Suzu→[Suzu Li Huan]; Hitoshi→[Hitoshi Saber,Hitoshi Industries]; Watanabe→[Dr. Watanabe,Watanabe Watanabe,Dr. Watanabe Watanabe]; Lyran→[Female Lyran]; Wanatabe→[Dr. Wanatabe]; Guillian→[With Guillian,Guillian Wanismo]; Saber→[Saber Industries]; Magla→[The Magla]; Great→[Great Lyre,Great Birth]; Season→[Son]; Japanese→[Japan]; Magla Coalition→[Magla,The Magla]; Because→[Use]; Another→[Other]; Fears→[Ears]

**Entities (first 30):**

| Name | Type | Conf | Mentions | GT Key | FP? |
|---|---|---|---|---|---|
| Saber Industries | faction | 0.90 | 8 | Saber | ✓ |
| Magla Coalition | faction | 0.90 | 7 | Magla Coalition | ✓ |
| Hitoshi Industries | faction | 0.90 | 3 | Hitoshi | ✓ |
| Lyra | location | 0.85 | 261 | Lyra | ✓ |
| Earth | location | 0.85 | 70 | Earth | ✓ |
| Halfway | location | 0.85 | 3 |  | ✗ |
| Son | location | 0.85 | 2 |  | ✗ |
| Saber | location | 0.80 | 10 | Hitoshi | ✓ |
| Japan | location | 0.80 | 5 | Japan | ✓ |
| Captain Lyron | character | 0.80 | 4 | Lyron | ✓ |
| Niagara Falls | location | 0.80 | 4 | Niagara Falls | ✓ |
| Hitoshi Saber | location | 0.80 | 4 | Hitoshi | ✓ |
| Hokkaid | location | 0.80 | 4 |  | ✗ |
| Tokyo | location | 0.80 | 3 |  | ✗ |
| Thirty | location | 0.80 | 2 |  | ✗ |
| Commander Lyron Alsire | character | 0.80 | 2 | Lyron | ✓ |
| Himawri | character | 0.75 | 18 |  | ✗ |
| Sabre | character | 0.75 | 12 |  | ✗ |
| Three | character | 0.75 | 9 |  | ✗ |
| Does | character | 0.75 | 4 |  | ✗ |
| Day | character | 0.75 | 4 |  | ✗ |
| Magla | character | 0.75 | 4 | Magla Coalition | ✓ |
| Suzu Li Huan | character | 0.75 | 3 | Suzu | ✓ |
| The Magla | character | 0.75 | 3 | Magla Coalition | ✓ |
| May | character | 0.75 | 3 |  | ✗ |
| Fear | character | 0.75 | 3 |  | ✗ |
| Repair | character | 0.75 | 3 |  | ✗ |
| Next | character | 0.75 | 2 |  | ✗ |
| With Guillian | character | 0.75 | 2 | Guillian | ✓ |
| Planetary | character | 0.75 | 2 |  | ✗ |
| ... | *128 more* | | | | |

---

### SP7 — Raw regex capitalized proper names (≥2 occurrences), bypassing all pipeline

- **Total entities**: 168
- **Characters found**: 10/10
- **Characters missed**: none
- **Locations found**: 3/6
- **Locations missed**: tailor shop, remote island, yacht
- **Factions found**: 2/2
- **False positives**: 131
- **Type accuracy**: N/A — no type scoring

**Notes:**
- Pure text signal — no parsing, no scoring
- Top 20: Lyra, Petey, Earth, Lucy, Season, Episode, Knotted, Inter, Outline, Lyron, Masles, Suzu, Ssiwo, Himawri, Hitoshi, Watanabe, Lyran, Dr. Watanabe, Wanatabe, Guillian

**Entities (first 30):**

| Name | Type | Conf | Mentions | GT Key | FP? |
|---|---|---|---|---|---|
| Lyra | unknown | 0.00 | - | Lyra | ✓ |
| Petey | unknown | 0.00 | - | Petey | ✓ |
| Earth | unknown | 0.00 | - | Earth | ✓ |
| Lucy | unknown | 0.00 | - | Lucy | ✓ |
| Season | unknown | 0.00 | - |  | ✗ |
| Episode | unknown | 0.00 | - |  | ✗ |
| Knotted | unknown | 0.00 | - |  | ✗ |
| Inter | unknown | 0.00 | - |  | ✗ |
| Outline | unknown | 0.00 | - |  | ✗ |
| Lyron | unknown | 0.00 | - | Lyron | ✓ |
| Masles | unknown | 0.00 | - | Masles | ✓ |
| Suzu | unknown | 0.00 | - | Suzu | ✓ |
| Ssiwo | unknown | 0.00 | - |  | ✗ |
| Himawri | unknown | 0.00 | - |  | ✗ |
| Hitoshi | unknown | 0.00 | - | Hitoshi | ✓ |
| Watanabe | unknown | 0.00 | - | Dr. Wanatabe | ✓ |
| Lyran | unknown | 0.00 | - | Lyra | ✓ |
| Dr. Watanabe | unknown | 0.00 | - | Dr. Wanatabe | ✓ |
| Wanatabe | unknown | 0.00 | - | Dr. Wanatabe | ✓ |
| Guillian | unknown | 0.00 | - | Guillian | ✓ |
| Sabre | unknown | 0.00 | - |  | ✗ |
| Let | unknown | 0.00 | - |  | ✗ |
| Saber | unknown | 0.00 | - | Hitoshi | ✓ |
| Three | unknown | 0.00 | - |  | ✗ |
| Saber Industries | unknown | 0.00 | - | Saber | ✓ |
| Japanese | unknown | 0.00 | - | Japan | ✓ |
| Thank | unknown | 0.00 | - |  | ✗ |
| Magla Coalition | unknown | 0.00 | - | Magla Coalition | ✓ |
| During | unknown | 0.00 | - |  | ✗ |
| Sabers | unknown | 0.00 | - | Saber | ✓ |
| ... | *138 more* | | | | |

---

### SP8 — Python enricher simulation — scene parse + raw mentions → candidate list for Grok

- **Total entities**: 139
- **Characters found**: 10/10
- **Characters missed**: none
- **Locations found**: 4/6
- **Locations missed**: tailor shop, yacht
- **Factions found**: 2/2
- **False positives**: 110
- **Type accuracy**: 22/29

**Notes:**
- Simulates what enricher sends to Grok — Grok step itself skipped
- Characters from scene parser: 133
- Locations from scene parser: 6
- Scene-parsed chars: Magla, Lyrans, Earth, Lyre, Lyron, Alsire, Birth, Wanatabe, Saber, Japan, Relay, Captain, Niagara, Dr. Wanatabe, Captain Lyron, Lyra, Aqua, Topia, Guillian, Inter, Knotted, Outline, Petey, Lucy, Hitoshi, Masles, Suzu, Lyran, Don, Grammar, Sabers, Repair, May, Season, The, Industries, After, Coalition, Because, Falls, His, Huan, For, Her, Next, She, However, During, With, Though, They, Ssiwo, Episode, Chapter, Inside, Hokkaid, Watanabe, Three, But, This, Then, Each, First, And, What, There, Japanese, From, Every, Tokyo, Would, Nothing, Now, Above, More, Magna, Commander, Dad, Wait, Let, Six, Starlight, Weaver, Nmeemba, How, All, Just, Are, You, Come, Day, Does, One, Back, Not, Thank, Halfway, Quick, Really, Our, That, Red, Through, Slowly, Their, Your, Can, Yes, Where, Hello, When, Show, Being, Sabre, Himawri, Tech, Highest, Unsure, Fish, Kenji, Core, Lore, Great, Upon, Noticing, Human, Female, Strengths, Growth, Character, Fear, Use, Consent
- Scene-parsed locs: 1. Major Factions & Political Entities, 2. Species & Physiology, 3. Earth and Human Society, 4. Advanced Technology & Key Constructs, 5. Major Locations, 6. Main Characters & Arcs

**Entities (first 30):**

| Name | Type | Conf | Mentions | GT Key | FP? |
|---|---|---|---|---|---|
| The | character | 1.00 | 167 |  | ✗ |
| She | character | 1.00 | 108 |  | ✗ |
| Her | character | 1.00 | 49 |  | ✗ |
| Season | character | 1.00 | 48 |  | ✗ |
| Episode | character | 1.00 | 45 |  | ✗ |
| But | character | 1.00 | 32 |  | ✗ |
| You | character | 1.00 | 25 |  | ✗ |
| And | character | 1.00 | 24 | remote island | ✓ |
| They | character | 1.00 | 22 |  | ✗ |
| His | character | 1.00 | 21 |  | ✗ |
| Watanabe | character | 1.00 | 21 | Dr. Wanatabe | ✓ |
| Ssiwo | character | 1.00 | 19 |  | ✗ |
| Himawri | character | 1.00 | 18 |  | ✗ |
| This | character | 1.00 | 17 |  | ✗ |
| For | character | 1.00 | 16 |  | ✗ |
| Just | character | 1.00 | 14 |  | ✗ |
| That | character | 1.00 | 13 |  | ✗ |
| Sabre | character | 1.00 | 12 |  | ✗ |
| Industries | character | 1.00 | 11 | Saber Industries | ✓ |
| Coalition | character | 1.00 | 11 | Magla Coalition | ✓ |
| What | character | 1.00 | 11 |  | ✗ |
| Let | character | 1.00 | 11 |  | ✗ |
| With | character | 1.00 | 10 |  | ✗ |
| Then | character | 1.00 | 10 |  | ✗ |
| There | character | 1.00 | 10 |  | ✗ |
| Three | character | 1.00 | 9 |  | ✗ |
| Japanese | character | 1.00 | 8 | Japan | ✓ |
| Not | character | 1.00 | 8 |  | ✗ |
| Thank | character | 1.00 | 8 |  | ✗ |
| During | character | 1.00 | 7 |  | ✗ |
| ... | *109 more* | | | | |

---

## Recommendation

### Best point for entity roster cutoff: **SP2**

**Reasoning**: SP2 achieves 10/10 characters and 6/6 locations with 0 false positives.

### Key Findings

1. **Raw text signal (SP3/SP7) vs pipeline**: SP3 pre-scoring finds 10/10 chars, SP7 regex finds 10/10 chars.
2. **Type scoring (SP4)**: 10/10 chars survive with types assigned, 131 false positives.
3. **Noise filtering (SP5)**: Reduces to 158 entities (10/10 chars, 3/6 locs).

### What Needs to Change

1. **Scene parser character detection**: If SP1 misses GT characters, the `characters_present` extraction from prose needs improvement — the parser needs to look beyond dialogue speakers to narrative mentions.
2. **Minimum mentions threshold**: Characters like Masles or Dr. Wanatabe may appear fewer than 2 times in certain sections — lower `minMentions` to 1 for the candidate pool, apply stricter scoring later.
3. **Title-prefix names**: "Dr. Wanatabe" and "Captain Lyron" need title-aware regex in the candidate builder to not be split into fragments.
4. **Alias/fragment merging**: "Saber" as a standalone should be an alias for "Hitoshi Saber" — the alias detection needs co-occurrence evidence from the text to confirm this.
5. **Faction detection**: "Saber Industries" and "Magla Coalition" are multi-word noun phrases — these need dedicated org-name detection (FACTION_KEYWORDS regex) separate from the person-name pipeline.