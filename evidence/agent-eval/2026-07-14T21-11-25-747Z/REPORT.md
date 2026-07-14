# Agent eval report

Generated: 2026-07-14T21:13:34.249Z

Results: 10/10 generated · match pass 10 · partial 0 · fail 0

## 01-kitchen-dusk

**Prompt:** A compact kitchen at dusk with a sink, stove, fridge, a table, and two chairs. Named cook: Mira.

**Title:** Compact Kitchen at Dusk

**Summary:** A compact kitchen interior at dusk with sink, stove, fridge, table and two chairs plus named cook Mira.

**Match:** pass · primitives 63 · labels 14 · attempts 1 · 13455ms

**Checks:**
- PASS `starts-with-W` — ok
- PASS `expected-codes` — ok
- PASS `cast` — ok
- PASS `tod` — tod=dusk
- PASS `min-primitives` — count=63
- PASS `description-overlap` — ratio=1.00 hits=compact,kitchen,dusk,with,sink,stove,fridge,table,chairs,named,cook,mira

**Source:**
```
W seed=56123 u=m tod=dusk scope=building
R rom(type=kit) kitchen1 *
P sk kitchen1.sink @-1.5,0,1.8
P sv kitchen1.stove @1.5,0,1.8
P fr kitchen1.fridge @-2.2,0,-1.2
P tb kitchen1.table @0,0,-1.2
P ch kitchen1.chair1 @-0.6,0,-2.0
P ch kitchen1.chair2 @0.6,0,-2.0
C mira @kitchen1
M kitchen1.sink mt
M kitchen1.stove mt
K @t=0 wide(kitchen1)
K @t=0 auto(int)
K @t=0 orbit(kitchen1,a=35)
K @t=0 close(mira)
```

**PNGs:** `01-kitchen-dusk-01-wide-kitchen1.png`, `01-kitchen-dusk-02-close-kitchen1.png`, `01-kitchen-dusk-03-orbit-kitchen1.png`, `01-kitchen-dusk-04-close-mira.png`

## 02-reading-nook

**Prompt:** A quiet reading room with a chair, table, bookshelf, floor lamp, and a named reader called Beth.

**Title:** Quiet Reading Room

**Summary:** Compact reading room with chair, table, bookshelf, floor lamp and reader Beth.

**Match:** pass · primitives 52 · labels 11 · attempts 1 · 12387ms

**Checks:**
- PASS `starts-with-W` — ok
- PASS `expected-codes` — ok
- PASS `cast` — ok
- PASS `min-primitives` — count=52
- PASS `description-overlap` — ratio=0.85 hits=quiet,reading,room,with,chair,table,bookshelf,floor,lamp,reader,beth

**Source:**
```
W seed=13579 u=m tod=day scope=building
R rom(type=rm) reading1 *
P ch reading1.chair @-1.2,0,0
P tb reading1.table @0,0,1.2
P sh reading1.bookshelf @1.8,0,0
P fl reading1.floorlamp @-1.5,0,-1.5
C beth @reading1
M reading1.bookshelf wd
K @t=0 high(reading1)
K @t=0 orbit(reading1,a=30)
K @t=0 close(beth)
```

**PNGs:** `02-reading-nook-01-high-reading1.png`, `02-reading-nook-02-orbit-reading1.png`, `02-reading-nook-03-close-beth.png`

## 03-two-story-house

**Prompt:** A two-story house with a kitchen, living room, and bathroom. Put Ada in the kitchen and Mark in the living room.

**Title:** Two-Story House with Ada and Mark

**Summary:** A two-story house with kitchen, living room, and bathroom. Ada is placed in the kitchen and Mark in the living room, surrounded by minimal suburban context.

**Match:** pass · primitives 452 · labels 173 · attempts 1 · 9908ms

**Checks:**
- PASS `starts-with-W` — ok
- PASS `assembly` — ok
- PASS `cast` — ok
- PASS `min-primitives` — count=452
- PASS `description-overlap` — ratio=1.00 hits=story,house,with,kitchen,living,room,bathroom,kitchen,mark,living,room

**Source:**
```
W seed=73129 u=m tod=day scope=lot
R stl(pop=420,dn=2,fill=0,morph=suburban) house_context
R hs(kit=1,liv=1,bth=1)^2 house_context.home1 *
C ada @house_context.home1.kit
C mark @house_context.home1.liv
K @t=0 wide(house_context)
K @t=0 auto(int)
K @t=0 orbit(house_context.home1,a=36)
```

**PNGs:** `03-two-story-house-01-wide-house_context.png`, `03-two-story-house-02-close-house_context.home1.kit.png`, `03-two-story-house-03-close-house_context.home1.liv.png`, `03-two-story-house-04-close-house_context.home1.bth.png`

## 04-gas-station-night

**Prompt:** A gas station at night with a named attendant Kai and eight background travelers.

**Title:** Night Gas Station

**Summary:** A gas station at night with attendant Kai and eight background travelers, built with settlement context and purposeful cameras.

**Match:** pass · primitives 299 · labels 119 · attempts 1 · 13125ms

**Checks:**
- PASS `starts-with-W` — ok
- PASS `expected-codes` — ok
- PASS `cast` — ok
- PASS `extras` — ok
- PASS `tod` — tod=night
- PASS `description-overlap` — ratio=0.88 hits=station,night,with,attendant,eight,background,travelers

**Source:**
```
W seed=44192 u=m tod=night scope=lot
R stl(pop=1200,dn=4,fill=0,morph=suburban) station_context
P gs station_context.station1 @0,0,0
C kai @station_context.station1
X 8 @station_context.station1
M station_context.station1 cc
K @t=0 wide(station_context)
K @t=0 high(station_context.station1)
K @t=0 orbit(station_context.station1,a=30)
```

**PNGs:** `04-gas-station-night-01-wide-station_context.png`, `04-gas-station-night-02-high-station_context.station1.png`, `04-gas-station-night-03-orbit-station_context.station1.png`

## 05-bedroom-set

**Prompt:** A bedroom with a bed, two end tables, a wardrobe, and a window. Resident: Nora.

**Title:** Nora's Bedroom

**Summary:** Camera-ready bedroom with bed arrangement, wardrobe, window, and resident Nora.

**Match:** pass · primitives 56 · labels 12 · attempts 1 · 19125ms

**Checks:**
- PASS `starts-with-W` — ok
- PASS `expected-codes` — ok
- PASS `cast` — ok
- PASS `min-primitives` — count=56
- PASS `description-overlap` — ratio=0.86 hits=bedroom,with,wardrobe,window,resident,nora

**Source:**
```
W seed=31415 u=m tod=day scope=building
R rom(type=rm) bedroom1 *
R bed() bedroom1.bed_set *
P wr bedroom1.wardrobe @2.5,0,2
P wd bedroom1.window @-2,0,0
C nora @bedroom1
M bedroom1 wd
K @t=0 high(bedroom1)
K @t=0 auto(int)
K @t=0 orbit(bedroom1,a=30)
```

**PNGs:** `05-bedroom-set-01-high-bedroom1.png`, `05-bedroom-set-02-close-bedroom1.png`, `05-bedroom-set-03-orbit-bedroom1.png`

## 06-city-plaza

**Prompt:** A small town plaza for about 150 people with a central plaza and some crowd extras.

**Title:** Small Town Plaza

**Summary:** A small town plaza for about 150 people featuring a central plaza and background crowd extras.

**Match:** pass · primitives 215 · labels 94 · attempts 1 · 5170ms

**Checks:**
- PASS `starts-with-W` — ok
- PASS `expected-codes` — ok
- PASS `assembly` — ok
- PASS `extras` — ok
- PASS `min-primitives` — count=215
- PASS `description-overlap` — ratio=0.82 hits=small,town,plaza,about,people,central,plaza,crowd,extras

**Source:**
```
W seed=31415 u=m tod=day scope=region
R stl(pop=150,dn=2) plaza_town
P pz plaza_town.central_plaza @0,0,0
X 8 @plaza_town.central_plaza
K @t=0 wide(plaza_town)
K @t=0 high(plaza_town.central_plaza)
K @t=0 orbit(plaza_town.central_plaza,a=30)
```

**PNGs:** `06-city-plaza-01-wide-plaza_town.png`, `06-city-plaza-02-high-plaza_town.central_plaza.png`, `06-city-plaza-03-orbit-plaza_town.central_plaza.png`

## 07-office-desk

**Prompt:** A simple office with a desk, office chair, monitor, and laptop. Worker named Sam.

**Title:** Simple Office

**Summary:** A basic office room with desk, chair, monitor, laptop and worker Sam.

**Match:** pass · primitives 54 · labels 11 · attempts 1 · 13317ms

**Checks:**
- PASS `starts-with-W` — ok
- PASS `expected-codes` — ok
- PASS `cast` — ok
- PASS `min-primitives` — count=54
- PASS `description-overlap` — ratio=0.90 hits=simple,office,with,desk,office,chair,monitor,laptop,worker

**Source:**
```
W seed=31415 u=m tod=day scope=building
R rom(type=off) office1 *
P dk office1.desk @0,0,0
P ch office1.chair @1.2,0,0
P mn office1.monitor @0,0.85,0.4
P lt office1.laptop @0.8,0.85,0.4
C sam @office1
K @t=0 high(office1)
K @t=0 orbit(office1,a=30)
K @t=0 close(sam)
```

**PNGs:** `07-office-desk-01-high-office1.png`, `07-office-desk-02-orbit-office1.png`, `07-office-desk-03-close-sam.png`

## 08-park-trees

**Prompt:** An outdoor lot at dawn with three trees, a bench, a lamp post, and a short fence.

**Title:** Dawn Outdoor Lot

**Summary:** Outdoor lot at dawn with three trees, bench, lamp post, and short fence.

**Match:** pass · primitives 203 · labels 89 · attempts 2 · 19003ms

**Checks:**
- PASS `starts-with-W` — ok
- PASS `expected-codes` — ok
- PASS `tod` — tod=dawn
- PASS `min-primitives` — count=203
- PASS `description-overlap` — ratio=1.00 hits=outdoor,dawn,with,three,trees,bench,lamp,post,short,fence

**Source:**
```
W seed=47291 u=m tod=dawn scope=lot
R stl(pop=80,dn=1) lot_context
P tr lot_context.trees @0,0,0 n=3
P bn lot_context.bench @4,0,2
P lp lot_context.lamp @-4,0,1
P fn lot_context.fence @0,0,-3 ~(@-5,0,-5 @5,0,-5)
K @t=0 wide(lot_context)
K @t=0 orbit(lot_context.bench,a=25)
K @t=0 close(lot_context.lamp)
```

**PNGs:** `08-park-trees-01-wide-lot_context.png`, `08-park-trees-02-orbit-lot_context.bench.png`, `08-park-trees-03-close-lot_context.lamp.png`

## 09-dining-scene

**Prompt:** A dining arrangement with a table and four chairs. Host named Leo sits at the table.

**Title:** Dining Arrangement with Leo

**Summary:** A dining table with four chairs where host Leo is seated.

**Match:** pass · primitives 35 · labels 6 · attempts 1 · 8970ms

**Checks:**
- PASS `starts-with-W` — ok
- PASS `expected-codes` — ok
- PASS `cast` — ok
- PASS `min-primitives` — count=35
- PASS `description-overlap` — ratio=0.80 hits=dining,arrangement,with,table,four,chairs,host,table

**Source:**
```
W seed=47291 u=m tod=day scope=room
R din() dining_arr *
C leo @dining_arr
K @t=0 wide(dining_arr)
K @t=0 auto(int)
K @t=0 orbit(dining_arr,a=30)
```

**PNGs:** `09-dining-scene-01-wide-dining_arr.png`, `09-dining-scene-02-close-leo.png`, `09-dining-scene-03-orbit-dining_arr.png`

## 10-village-tower

**Prompt:** A small village for 200 people with one unusually tall tower that must stay where it is placed.

**Title:** Small Village with Tall Tower

**Summary:** Rural settlement of 200 people with an explicitly placed unusually tall tower using s!= override.

**Match:** pass · primitives 185 · labels 86 · attempts 1 · 14041ms

**Checks:**
- PASS `starts-with-W` — ok
- PASS `expected-codes` — ok
- PASS `assembly` — ok
- PASS `min-primitives` — count=185
- PASS `description-overlap` — ratio=0.67 hits=small,village,people,with,unusually,tall,tower,placed

**Source:**
```
W seed=42618 u=m tod=day scope=region
R stl(pop=200,dn=2,fill=0,morph=rural) village1
P sy village1.tower @0,0,0 s!=10,10,48
M village1.tower mt
K @t=0 wide(village1)
K @t=0 high(village1.tower)
K @t=0 orbit(village1.tower,a=32)
```

**PNGs:** `10-village-tower-01-wide-village1.png`, `10-village-tower-02-high-village1.tower.png`, `10-village-tower-03-orbit-village1.tower.png`
