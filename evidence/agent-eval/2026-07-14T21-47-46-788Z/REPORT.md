# Agent eval report

Generated: 2026-07-14T21:48:37.056Z

Results: 3/3 generated · match pass 1 · partial 2 · fail 0 · score avg 94.7 min 92

## 01-kitchen-dusk

**Prompt:** A compact kitchen at dusk with a sink, stove, fridge, a table, and two chairs. Named cook: Mira.

**Title:** Compact Kitchen at Dusk

**Summary:** A compact kitchen at dusk with sink, stove, fridge, table, two chairs, and cook Mira.

**Match:** pass · score 100 · primitives 63 · labels 14 · attempts 1 · 13867ms

**Checks:**
- PASS `starts-with-W` — ok
- PASS `expected-codes` — ok
- PASS `cast` — ok
- PASS `tod` — tod=dusk
- PASS `min-primitives` — count=63
- PASS `description-overlap` — ratio=0.92 hits=compact,kitchen,dusk,with,sink,stove,fridge,table,chairs,cook,mira
- PASS `render-coverage` — ok
- PASS `render-notices` — ok
- PASS `camera-variety` — ops=wide+close+orbit
- PASS `materials` — M-lines=3/2

**Source:**
```
W seed=29184 u=m tod=dusk scope=building
R rom(type=kit) kitchen1 *
P sk kitchen1.sink @-1.5,0,1.5
P sv kitchen1.stove @1.5,0,1.5
P fr kitchen1.fridge @-1.5,0,-1.5
P tb kitchen1.table @0,0,0
P ch kitchen1.chair1 @-0.7,0,-0.6
P ch kitchen1.chair2 @0.7,0,-0.6
C mira @kitchen1
M kitchen1 wd
M kitchen1.sink mt
M kitchen1.table cc
K @t=0 wide(kitchen1)
K @t=0 auto(int)
K @t=0 orbit(kitchen1,a=32)
K @t=0 close(mira)
```

**PNGs:** `01-kitchen-dusk-01-wide-kitchen1.png`, `01-kitchen-dusk-02-close-kitchen1.png`, `01-kitchen-dusk-03-orbit-kitchen1.png`, `01-kitchen-dusk-04-close-mira.png`

## 06-city-plaza

**Prompt:** A small town plaza for about 150 people with a central plaza and some crowd extras.

**Title:** Small Town Plaza

**Summary:** A small town plaza for about 150 people with a central plaza and crowd extras.

**Match:** partial · score 92 · primitives 281 · labels 116 · attempts 1 · 18214ms

**Checks:**
- PASS `starts-with-W` — ok
- PASS `expected-codes` — ok
- PASS `assembly` — ok
- PASS `extras` — ok
- PASS `min-primitives` — count=281
- PASS `description-overlap` — ratio=0.91 hits=small,town,plaza,about,people,with,central,plaza,crowd,extras
- PASS `render-coverage` — ok
- PASS `render-notices` — ok
- FAIL `camera-variety` — ops=wide+high+orbit
- PASS `extras-count` — extras=8/2

**Source:**
```
W seed=28491 u=m tod=day scope=region
R stl(pop=150,dn=3) town_plaza
P pz town_plaza.central_plaza @0,0,0
P bn town_plaza.central_plaza.benches @0,0,5 n=4
P lp town_plaza.central_plaza.lights @0,0,3 n=6
P fbd town_plaza.central_plaza.planters @0,0,7 n=4
X 8 @town_plaza.central_plaza
M town_plaza.central_plaza cc
M town_plaza.central_plaza.lights mt
K @t=0 wide(town_plaza)
K @t=0 high(town_plaza.central_plaza)
K @t=0 orbit(town_plaza.central_plaza,a=36)
K @t=0 orbit(town_plaza,a=42)
```

**PNGs:** `06-city-plaza-01-wide-town_plaza.png`, `06-city-plaza-02-high-town_plaza.central_plaza.png`, `06-city-plaza-03-orbit-town_plaza.central_plaza.png`, `06-city-plaza-04-orbit-town_plaza.png`

## 10-village-tower

**Prompt:** A small village for 200 people with one unusually tall tower that must stay where it is placed.

**Title:** Small Village with Tall Tower

**Summary:** A rural settlement of 200 people with an unusually tall tower disclosed at the origin for stability.

**Match:** partial · score 92 · primitives 187 · labels 87 · attempts 1 · 18187ms

**Checks:**
- PASS `starts-with-W` — ok
- PASS `expected-codes` — ok
- PASS `assembly` — ok
- PASS `min-primitives` — count=187
- PASS `description-overlap` — ratio=0.58 hits=small,village,people,with,unusually,tall,tower
- PASS `render-coverage` — ok
- PASS `render-notices` — ok
- FAIL `camera-variety` — ops=wide+high+orbit

**Source:**
```
W seed=54231 u=m tod=day scope=region
R stl(pop=200,dn=2,fill=0,morph=rural) village1
P sy village1.tower @0,0,0 s!=10,10,40
M village1 cc
M village1.tower mt
K @t=0 wide(village1)
K @t=0 high(village1.tower)
K @t=0 orbit(village1.tower,a=36)
K @t=0 orbit(village1,a=45)
```

**PNGs:** `10-village-tower-01-wide-village1.png`, `10-village-tower-02-high-village1.tower.png`, `10-village-tower-03-orbit-village1.tower.png`, `10-village-tower-04-orbit-village1.png`
