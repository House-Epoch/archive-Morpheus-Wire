# Agent eval report

Generated: 2026-07-14T21:49:52.345Z

Results: 2/2 generated · match pass 2 · partial 0 · fail 0 · score avg 100 min 100

## 06-city-plaza

**Prompt:** A small town plaza for about 150 people with a central plaza and some crowd extras.

**Title:** Small Town Plaza

**Summary:** A small town plaza for about 150 people with central plaza and crowd extras.

**Match:** pass · score 100 · primitives 280 · labels 116 · attempts 1 · 9858ms

**Checks:**
- PASS `starts-with-W` — ok
- PASS `expected-codes` — ok
- PASS `assembly` — ok
- PASS `extras` — ok
- PASS `min-primitives` — count=280
- PASS `description-overlap` — ratio=0.91 hits=small,town,plaza,about,people,with,central,plaza,crowd,extras
- PASS `render-coverage` — ok
- PASS `render-notices` — ok
- PASS `camera-variety` — ops=wide+high+orbit
- PASS `extras-count` — extras=8/2

**Source:**
```
W seed=57291 u=m tod=day scope=region
R stl(pop=150,dn=3) town_plaza
P pz town_plaza.central @0,0,0
P lp town_plaza.lights @0,0,5 n=4
P bn town_plaza.benches @0,0,8 n=6
P fbd town_plaza.planters @0,0,10 n=3
X 8 @town_plaza.central
M town_plaza.central cc
M town_plaza.lights mt
K @t=0 wide(town_plaza)
K @t=0 high(town_plaza)
K @t=0 orbit(town_plaza.central,a=36)
K @t=0 orbit(town_plaza.lights,a=28)
```

**PNGs:** `06-city-plaza-01-wide-town_plaza.png`, `06-city-plaza-02-high-town_plaza.png`, `06-city-plaza-03-orbit-town_plaza.central.png`, `06-city-plaza-04-orbit-town_plaza.lights.1.png`

## 10-village-tower

**Prompt:** A small village for 200 people with one unusually tall tower that must stay where it is placed.

**Title:** Village with Tall Tower

**Summary:** A small rural village for 200 people featuring one unusually tall tower placed explicitly at center.

**Match:** pass · score 100 · primitives 245 · labels 106 · attempts 1 · 16845ms

**Checks:**
- PASS `starts-with-W` — ok
- PASS `expected-codes` — ok
- PASS `assembly` — ok
- PASS `min-primitives` — count=245
- PASS `description-overlap` — ratio=0.67 hits=small,village,people,with,unusually,tall,tower,placed
- PASS `render-coverage` — ok
- PASS `render-notices` — ok
- PASS `camera-variety` — ops=wide+high+orbit

**Source:**
```
W seed=45678 u=m tod=day scope=region
R stl(pop=200,dn=2,fill=0,morph=rural) village_context
P sy village_context.tower @0,0,0 s!=10,10,50
P lp village_context.entry_lights @8,0,8 n=4
P tr village_context.trees @-8,0,8 n=6
X 8 @village_context
M village_context.tower mt
M village_context wd
K @t=0 wide(village_context)
K @t=0 high(village_context.tower)
K @t=0 orbit(village_context.tower,a=42)
K @t=0 orbit(village_context,a=28)
```

**PNGs:** `10-village-tower-01-wide-village_context.png`, `10-village-tower-02-high-village_context.tower.png`, `10-village-tower-03-orbit-village_context.tower.png`, `10-village-tower-04-orbit-village_context.png`
