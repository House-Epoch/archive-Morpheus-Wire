# Agent eval report

Generated: 2026-07-14T21:44:41.897Z

Results: 10/10 generated · match pass 7 · partial 3 · fail 0 · score avg 97.6 min 92

## 01-kitchen-dusk

**Prompt:** A compact kitchen at dusk with a sink, stove, fridge, a table, and two chairs. Named cook: Mira.

**Title:** Compact Kitchen at Dusk

**Summary:** A compact kitchen at dusk with sink, stove, fridge, table, two chairs, and named cook Mira.

**Match:** partial · score 92 · primitives 63 · labels 14 · attempts 1 · 11038ms

**Checks:**
- PASS `starts-with-W` — ok
- PASS `expected-codes` — ok
- PASS `cast` — ok
- PASS `tod` — tod=dusk
- PASS `min-primitives` — count=63
- PASS `description-overlap` — ratio=1.00 hits=compact,kitchen,dusk,with,sink,stove,fridge,table,chairs,named,cook,mira
- PASS `render-coverage` — ok
- PASS `render-notices` — ok
- PASS `camera-variety` — ops=wide+close+orbit
- FAIL `materials` — M-lines=1/2

**Source:**
```
W seed=72941 u=m tod=dusk scope=building
R rom(type=kit) kitchen1 *
P sk kitchen1.sink @-1.5,0,-1
P sv kitchen1.stove @1.5,0,-1
P fr kitchen1.fridge @-1.5,0,1.5
P tb kitchen1.table @0,0,0
P ch kitchen1.chair1 @0.8,0,0.5
P ch kitchen1.chair2 @-0.8,0,0.5
C mira @kitchen1.table
M kitchen1 wd
K @t=0 wide(kitchen1)
K @t=0 auto(int)
K @t=0 orbit(kitchen1,a=30)
K @t=0 close(mira)
```

**PNGs:** `01-kitchen-dusk-01-wide-kitchen1.png`, `01-kitchen-dusk-02-close-kitchen1.png`, `01-kitchen-dusk-03-orbit-kitchen1.png`, `01-kitchen-dusk-04-close-mira.png`

## 02-reading-nook

**Prompt:** A quiet reading room with a chair, table, bookshelf, floor lamp, and a named reader called Beth.

**Title:** Quiet Reading Room

**Summary:** SpatialLang build for a quiet reading room with chair, table, bookshelf, floor lamp, and named reader Beth.

**Match:** pass · score 100 · primitives 52 · labels 11 · attempts 2 · 41896ms

**Checks:**
- PASS `starts-with-W` — ok
- PASS `expected-codes` — ok
- PASS `cast` — ok
- PASS `min-primitives` — count=52
- PASS `description-overlap` — ratio=0.92 hits=quiet,reading,room,with,chair,table,bookshelf,floor,lamp,named,reader,beth
- PASS `render-coverage` — ok
- PASS `render-notices` — ok
- PASS `camera-variety` — ops=high+orbit+close+wide
- PASS `materials` — M-lines=3/1

**Source:**
```
W seed=31415 u=m tod=day scope=building
R rom(type=rm) reading1 *
P ch reading1.chair @-1,0,0
P tb reading1.table @0,0,1
P sh reading1.bookshelf @-2,0,2
P fl reading1.floorlamp @1.5,0,-1.5
C beth @reading1.chair
M reading1 wd
M reading1.bookshelf br
M reading1.floorlamp mt
K @t=0 high(reading1)
K @t=0 orbit(reading1,a=30)
K @t=0 close(beth)
K @t=0 wide(reading1)
```

**PNGs:** `02-reading-nook-01-high-reading1.png`, `02-reading-nook-02-orbit-reading1.png`, `02-reading-nook-03-close-beth.png`, `02-reading-nook-04-wide-reading1.png`

## 03-two-story-house

**Prompt:** A two-story house with a kitchen, living room, and bathroom. Put Ada in the kitchen and Mark in the living room.

**Title:** Two-Story House with Ada and Mark

**Summary:** Two-story house with kitchen, living room, bathroom; Ada in kitchen and Mark in living room.

**Match:** pass · score 100 · primitives 460 · labels 177 · attempts 1 · 13002ms

**Checks:**
- PASS `starts-with-W` — ok
- PASS `assembly` — ok
- PASS `cast` — ok
- PASS `min-primitives` — count=460
- PASS `description-overlap` — ratio=1.00 hits=story,house,with,kitchen,living,room,bathroom,kitchen,mark,living,room
- PASS `render-coverage` — ok
- PASS `render-notices` — ok
- PASS `camera-variety` — ops=wide+close+orbit+high

**Source:**
```
W seed=45678 u=m tod=day scope=lot
R stl(pop=400,dn=2,fill=0,morph=suburban) house_context
R hs(rm=1,kit=1,liv=1,bth=1)^2 house_context.house1 *
C ada @house_context.house1.kit
C mark @house_context.house1.liv
M house_context.house1 wd
K @t=0 wide(house_context)
K @t=0 auto(int)
K @t=0 orbit(house_context.house1,a=38)
K @t=0 high(house_context.house1)
```

**PNGs:** `03-two-story-house-01-wide-house_context.png`, `03-two-story-house-02-close-house_context.house1.kit.png`, `03-two-story-house-03-close-house_context.house1.liv.png`, `03-two-story-house-04-close-house_context.house1.bth.png`, `03-two-story-house-05-orbit-house_context.house1.png`, `03-two-story-house-06-high-house_context.house1.png`

## 04-gas-station-night

**Prompt:** A gas station at night with a named attendant Kai and eight background travelers.

**Title:** Gas Station at Night

**Summary:** Camera-ready SpatialLang scene of a gas station at night with attendant Kai and eight background travelers in suburban PCG context, including supporting fixtures and multiple camera views.

**Match:** pass · score 100 · primitives 340 · labels 134 · attempts 1 · 22492ms

**Checks:**
- PASS `starts-with-W` — ok
- PASS `expected-codes` — ok
- PASS `cast` — ok
- PASS `extras` — ok
- PASS `tod` — tod=night
- PASS `description-overlap` — ratio=0.88 hits=station,night,with,attendant,eight,background,travelers
- PASS `render-coverage` — ok
- PASS `render-notices` — ok
- PASS `camera-variety` — ops=wide+high+orbit+close
- PASS `night-lighting` — lights=16
- PASS `extras-count` — extras=8/8

**Source:**
```
W seed=88231 u=m tod=night scope=lot
R stl(pop=1200,dn=4,fill=0,morph=suburban) service_context
P gs service_context.station1 @0,0,0
P lot service_context.parking1 @0,0,9
P aw service_context.station1.awning @0,2,2
P lp service_context.forecourt_lights @0,0,5 n=4
P tc service_context.waste_bins @5,0,3 n=2
C kai @-2,0,2
X 8 @service_context.station1
M service_context.station1 cc
M service_context.station1.awning mt
K @t=0 wide(service_context)
K @t=0 high(service_context.station1)
K @t=0 orbit(service_context.station1,a=30)
K @t=0 close(kai)
```

**PNGs:** `04-gas-station-night-01-wide-service_context.png`, `04-gas-station-night-02-high-service_context.station1.png`, `04-gas-station-night-03-orbit-service_context.station1.png`, `04-gas-station-night-04-close-kai.png`

## 05-bedroom-set

**Prompt:** A bedroom with a bed, two end tables, a wardrobe, and a window. Resident: Nora.

**Title:** Nora's Bedroom

**Summary:** Bedroom interior with bed arrangement including two end tables, wardrobe, window, and resident Nora.

**Match:** pass · score 100 · primitives 56 · labels 12 · attempts 1 · 34978ms

**Checks:**
- PASS `starts-with-W` — ok
- PASS `expected-codes` — ok
- PASS `cast` — ok
- PASS `min-primitives` — count=56
- PASS `description-overlap` — ratio=1.00 hits=bedroom,with,tables,wardrobe,window,resident,nora
- PASS `render-coverage` — ok
- PASS `render-notices` — ok
- PASS `camera-variety` — ops=wide+close+orbit
- PASS `materials` — M-lines=1/1

**Source:**
```
W seed=38192 u=m tod=day scope=building
R rom(type=rm) bedroom1 *
R bed() bedroom1.bed *
P wr bedroom1.wardrobe @-2,0,1
P wd bedroom1.window @0,0,-2.5
C nora @bedroom1
M bedroom1 wd
K @t=0 wide(bedroom1)
K @t=0 auto(int)
K @t=0 orbit(bedroom1,a=30)
K @t=0 close(nora)
```

**PNGs:** `05-bedroom-set-01-wide-bedroom1.png`, `05-bedroom-set-02-close-bedroom1.png`, `05-bedroom-set-03-orbit-bedroom1.png`, `05-bedroom-set-04-close-nora.png`

## 06-city-plaza

**Prompt:** A small town plaza for about 150 people with a central plaza and some crowd extras.

**Title:** Small Town Plaza

**Summary:** A small town plaza for about 150 people with central gathering area and crowd extras.

**Match:** partial · score 92 · primitives 273 · labels 112 · attempts 1 · 14846ms

**Checks:**
- PASS `starts-with-W` — ok
- PASS `expected-codes` — ok
- PASS `assembly` — ok
- PASS `extras` — ok
- PASS `min-primitives` — count=273
- PASS `description-overlap` — ratio=0.91 hits=small,town,plaza,about,people,with,central,plaza,crowd,extras
- PASS `render-coverage` — ok
- PASS `render-notices` — ok
- FAIL `camera-variety` — ops=wide+high+orbit
- PASS `extras-count` — extras=8/2

**Source:**
```
W seed=31572 u=m tod=day scope=region
R stl(pop=150,dn=3) town_plaza
P lp town_plaza.square_lights @0,0,3 n=6
P bn town_plaza.seating @0,0,5 n=4
P fbd town_plaza.planters @0,0,7 n=4
X 8 @town_plaza
M town_plaza.square_lights mt
K @t=0 wide(town_plaza)
K @t=0 high(town_plaza)
K @t=0 orbit(town_plaza.square_lights,a=36)
```

**PNGs:** `06-city-plaza-01-wide-town_plaza.png`, `06-city-plaza-02-high-town_plaza.png`, `06-city-plaza-03-orbit-town_plaza.square_lights.1.png`

## 07-office-desk

**Prompt:** A simple office with a desk, office chair, monitor, and laptop. Worker named Sam.

**Title:** Simple Office

**Summary:** A simple office with desk, office chair, monitor, laptop and worker named Sam.

**Match:** pass · score 100 · primitives 54 · labels 11 · attempts 1 · 29981ms

**Checks:**
- PASS `starts-with-W` — ok
- PASS `expected-codes` — ok
- PASS `cast` — ok
- PASS `min-primitives` — count=54
- PASS `description-overlap` — ratio=1.00 hits=simple,office,with,desk,office,chair,monitor,laptop,worker,named
- PASS `render-coverage` — ok
- PASS `render-notices` — ok
- PASS `camera-variety` — ops=high+orbit+close
- PASS `materials` — M-lines=1/1

**Source:**
```
W seed=31416 u=m tod=day scope=building
R rom(type=off) office1 *
P dk office1.desk @0,0,0
P ch office1.chair @0.8,0,-0.7
P mn office1.monitor @-0.3,0.8,0.2
P lt office1.laptop @0.4,0.8,0.6
C sam @office1.chair face=office1.monitor
M office1 wd
K @t=0 high(office1)
K @t=0 orbit(office1,a=28)
K @t=0 close(sam)
K @t=0 auto(int)
```

**PNGs:** `07-office-desk-01-high-office1.png`, `07-office-desk-02-orbit-office1.png`, `07-office-desk-03-close-sam.png`, `07-office-desk-04-close-office1.png`

## 08-park-trees

**Prompt:** An outdoor lot at dawn with three trees, a bench, a lamp post, and a short fence.

**Title:** Dawn Outdoor Lot

**Summary:** An outdoor lot at dawn with three trees, a bench, a lamp post, and a short fence.

**Match:** pass · score 100 · primitives 226 · labels 88 · attempts 1 · 10226ms

**Checks:**
- PASS `starts-with-W` — ok
- PASS `expected-codes` — ok
- PASS `tod` — tod=dawn
- PASS `min-primitives` — count=226
- PASS `description-overlap` — ratio=1.00 hits=outdoor,dawn,with,three,trees,bench,lamp,post,short,fence
- PASS `render-coverage` — ok
- PASS `render-notices` — ok
- PASS `camera-variety` — ops=wide+high+orbit+close

**Source:**
```
W seed=47281 u=m tod=dawn scope=lot
R stl(pop=50,dn=1,fill=0,morph=rural) lot_context
P tr lot_context.trees @0,0,0 n=3
P bn lot_context.bench @4,0,2
P lp lot_context.lamp_post @-4,0,3
P fn lot_context.fence @0,0,8 ~(@-5,0,10 @5,0,10 @5,0,6 @-5,0,6 @-5,0,10)
K @t=0 wide(lot_context)
K @t=0 high(lot_context)
K @t=0 orbit(lot_context.trees,a=30)
K @t=0 close(lot_context.bench)
```

**PNGs:** `08-park-trees-01-wide-lot_context.png`, `08-park-trees-02-high-lot_context.png`, `08-park-trees-03-orbit-lot_context.trees.1.png`, `08-park-trees-04-close-lot_context.bench.png`

## 09-dining-scene

**Prompt:** A dining arrangement with a table and four chairs. Host named Leo sits at the table.

**Title:** Dining Arrangement with Leo

**Summary:** A dining table with four chairs and host Leo seated at the table.

**Match:** pass · score 100 · primitives 35 · labels 6 · attempts 1 · 21400ms

**Checks:**
- PASS `starts-with-W` — ok
- PASS `expected-codes` — ok
- PASS `cast` — ok
- PASS `min-primitives` — count=35
- PASS `description-overlap` — ratio=0.80 hits=dining,arrangement,with,table,four,chairs,host,table
- PASS `render-coverage` — ok
- PASS `render-notices` — ok
- PASS `camera-variety` — ops=wide+orbit+close
- PASS `materials` — M-lines=1/1

**Source:**
```
W seed=67234 u=m tod=day scope=room
R din() dining_arr *
C leo @dining_arr
M dining_arr wd
K @t=0 wide(dining_arr)
K @t=0 orbit(dining_arr,a=32)
K @t=0 close(leo)
```

**PNGs:** `09-dining-scene-01-wide-dining_arr.png`, `09-dining-scene-02-orbit-dining_arr.png`, `09-dining-scene-03-close-leo.png`

## 10-village-tower

**Prompt:** A small village for 200 people with one unusually tall tower that must stay where it is placed.

**Title:** Small Village with Tall Tower

**Summary:** A small rural village for 200 people with an unusually tall tower explicitly placed and protected in the settlement context.

**Match:** partial · score 92 · primitives 183 · labels 85 · attempts 1 · 35360ms

**Checks:**
- PASS `starts-with-W` — ok
- PASS `expected-codes` — ok
- PASS `assembly` — ok
- PASS `min-primitives` — count=183
- PASS `description-overlap` — ratio=0.67 hits=small,village,people,with,unusually,tall,tower,placed
- PASS `render-coverage` — ok
- PASS `render-notices` — ok
- FAIL `camera-variety` — ops=wide+high+orbit

**Source:**
```
W seed=55020 u=m tod=day scope=region
R stl(pop=200,dn=2,fill=0,morph=rural) village_context
P sy village_context.tower @0,0,0 s!=10,10,60
M village_context.tower mt
K @t=0 wide(village_context)
K @t=0 high(village_context.tower)
K @t=0 orbit(village_context.tower,a=36)
K @t=0 wide(village_context.tower)
```

**PNGs:** `10-village-tower-01-wide-village_context.png`, `10-village-tower-02-high-village_context.tower.png`, `10-village-tower-03-orbit-village_context.tower.png`, `10-village-tower-04-wide-village_context.tower.png`
