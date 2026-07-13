# Agent eval report

Generated: 2026-07-13T23:00:41.363Z

Results: 9/10 generated · match pass 9 · partial 0 · fail 0

## 01-kitchen-dusk

**Prompt:** A compact kitchen at dusk with a sink, stove, fridge, a table, and two chairs. Named cook: Mira.

**Title:** Compact Kitchen

**Summary:** A compact kitchen at dusk with sink, stove, fridge, table, two chairs, and named cook Mira.

**Match:** pass · primitives 11 · labels 10 · attempts 1 · 4732ms

**Checks:**
- PASS `starts-with-W` — ok
- PASS `expected-codes` — ok
- PASS `cast` — ok
- PASS `tod` — tod=dusk
- PASS `min-primitives` — count=11
- PASS `description-overlap` — ratio=1.00 hits=compact,kitchen,dusk,with,sink,stove,fridge,table,chairs,named,cook,mira

**Source:**
```
W seed=42 u=m tod=dusk scope=building
R rom(type=kitchen) kitchen1 *
P sk kitchen1.sink @kitchen1
P sv kitchen1.stove @kitchen1
P fr kitchen1.fridge @kitchen1
P tb kitchen1.table @kitchen1
P ch kitchen1.chair1 @kitchen1
P ch kitchen1.chair2 @kitchen1
C mira @kitchen1
```

**PNG:** `01-kitchen-dusk.png`

## 02-reading-nook

**Prompt:** A quiet reading room with a chair, table, bookshelf, floor lamp, and a named reader called Beth.

**Title:** Quiet Reading Room

**Summary:** A reading room with chair, table, bookshelf, floor lamp, and named reader Beth.

**Match:** pass · primitives 9 · labels 8 · attempts 1 · 7104ms

**Checks:**
- PASS `starts-with-W` — ok
- PASS `expected-codes` — ok
- PASS `cast` — ok
- PASS `min-primitives` — count=9
- PASS `description-overlap` — ratio=0.92 hits=quiet,reading,room,with,chair,table,bookshelf,floor,lamp,named,reader,beth

**Source:**
```
W seed=42 u=m tod=day scope=building
R rom(type=reading,decor=4) reading1 *
P ch reading1.chair @reading1
P tb reading1.table @reading1
P sh reading1.shelf @reading1
P fl reading1.lamp @reading1
C beth @reading1
```

**PNG:** `02-reading-nook.png`

## 03-two-story-house

**Prompt:** A two-story house with a kitchen, living room, and bathroom. Put Ada in the kitchen and Mark in the living room.

**Title:** Two-Story House Scene

**Summary:** Generates a two-story house with kitchen, living room, bathroom, Ada in kitchen and Mark in living room.

**Match:** pass · primitives 48 · labels 46 · attempts 1 · 6920ms

**Checks:**
- PASS `starts-with-W` — ok
- PASS `assembly` — ok
- PASS `cast` — ok
- PASS `min-primitives` — count=48
- PASS `description-overlap` — ratio=1.00 hits=story,house,with,kitchen,living,room,bathroom,kitchen,mark,living,room

**Source:**
```
W seed=7731 u=m tod=dusk scope=lot
R hs(rm=1,kit=1,liv=1,bth=1)^2 home1 *
C ada @home1.kit
C mark @home1.liv
```

**PNG:** `03-two-story-house.png`

## 04-gas-station-night

**Prompt:** A gas station at night with a named attendant Kai and eight background travelers.

**Title:** Night Gas Station Scene

**Summary:** Gas station at night with attendant Kai and eight background travelers.

**Match:** pass · primitives 19 · labels 10 · attempts 1 · 4716ms

**Checks:**
- PASS `starts-with-W` — ok
- PASS `expected-codes` — ok
- PASS `cast` — ok
- PASS `extras` — ok
- PASS `tod` — tod=night
- PASS `description-overlap` — ratio=0.88 hits=station,night,with,attendant,eight,background,travelers

**Source:**
```
W seed=118 u=m tod=night scope=lot
P gs station1 @0,0,0
C kai @station1
X 8 @station1
```

**PNG:** `04-gas-station-night.png`

## 05-bedroom-set

**Prompt:** A bedroom with a bed, two end tables, a wardrobe, and a window. Resident: Nora.

**Status:** ERROR `MCG100` — R requires a rule call at 3:1

Source head: `W seed=55 u=m tod=day scope=building | R rom(type=bedroom) bedroom1 * | R bed bedroom1.bedset @bedroom1 | P wr bedroom1.wardrobe @bedroom1 | P wd bedroom1.window @bedroom1 | C nora @bedroom1`

## 06-city-plaza

**Prompt:** A small town plaza for about 150 people with a central plaza and some crowd extras.

**Title:** Small Town Plaza

**Summary:** A small town plaza sized for ~150 people with central plaza and limited crowd extras.

**Match:** pass · primitives 39 · labels 29 · attempts 2 · 8125ms

**Checks:**
- PASS `starts-with-W` — ok
- PASS `expected-codes` — ok
- PASS `assembly` — ok
- PASS `extras` — ok
- PASS `min-primitives` — count=39
- PASS `description-overlap` — ratio=0.82 hits=small,town,plaza,people,with,central,plaza,crowd,extras

**Source:**
```
W seed=55 u=m tod=day scope=region
R stl(pop=150) town1
P pz town1.center @town1
X 10 @town1.center
```

**PNG:** `06-city-plaza.png`

## 07-office-desk

**Prompt:** A simple office with a desk, office chair, monitor, and laptop. Worker named Sam.

**Title:** Simple Office Scene

**Summary:** A simple office with desk, office chair, monitor, laptop and named worker Sam.

**Match:** pass · primitives 9 · labels 8 · attempts 1 · 6913ms

**Checks:**
- PASS `starts-with-W` — ok
- PASS `expected-codes` — ok
- PASS `cast` — ok
- PASS `min-primitives` — count=9
- PASS `description-overlap` — ratio=1.00 hits=simple,office,with,desk,office,chair,monitor,laptop,worker,named

**Source:**
```
W seed=100 u=m tod=day scope=building
R rom(type=office) office1 *
P dk office1.desk @office1
P ch office1.chair @office1
P mn office1.monitor @office1
P lt office1.laptop @office1
C sam @office1
```

**PNG:** `07-office-desk.png`

## 08-park-trees

**Prompt:** An outdoor lot at dawn with three trees, a bench, a lamp post, and a short fence.

**Title:** Outdoor Lot at Dawn

**Summary:** A simple outdoor lot scene at dawn containing three trees, a bench, a lamp post, and a fence.

**Match:** pass · primitives 10 · labels 7 · attempts 3 · 25118ms

**Checks:**
- PASS `starts-with-W` — ok
- PASS `expected-codes` — ok
- PASS `tod` — tod=dawn
- PASS `min-primitives` — count=10
- PASS `description-overlap` — ratio=0.80 hits=outdoor,dawn,three,trees,bench,lamp,post,fence

**Source:**
```
W seed=123 u=m tod=dawn scope=lot
P lot lot1 @0,0,0
P tr tr1 @lot1
P tr tr2 @lot1
P tr tr3 @lot1
P bn bench1 @lot1
P lp lamp1 @lot1
P fn fence1 @lot1
```

**PNG:** `08-park-trees.png`

## 09-dining-scene

**Prompt:** A dining arrangement with a table and four chairs. Host named Leo sits at the table.

**Title:** Dining Arrangement with Leo

**Summary:** A dining table setup with four chairs and named host Leo at the table.

**Match:** pass · primitives 7 · labels 6 · attempts 3 · 23712ms

**Checks:**
- PASS `starts-with-W` — ok
- PASS `expected-codes` — ok
- PASS `cast` — ok
- PASS `min-primitives` — count=7
- PASS `description-overlap` — ratio=0.90 hits=dining,arrangement,with,table,four,chairs,host,named,table

**Source:**
```
W seed=123 u=m tod=day scope=room
R din() dining1 *
C leo @dining1
```

**PNG:** `09-dining-scene.png`

## 10-village-tower

**Prompt:** A small village for 200 people with one unusually tall tower that must stay where it is placed.

**Title:** Village with Tall Tower

**Summary:** A 200-person settlement preserving one unusually tall tower via explicit placement.

**Match:** pass · primitives 21 · labels 21 · attempts 1 · 8098ms

**Checks:**
- PASS `starts-with-W` — ok
- PASS `expected-codes` — ok
- PASS `assembly` — ok
- PASS `min-primitives` — count=21
- PASS `description-overlap` — ratio=0.42 hits=village,with,unusually,tall,tower

**Source:**
```
W seed=901 u=m tod=dawn scope=region
R stl(pop=200) village1
P sy village1.tower @120,0,80 s!=12,48,12
```

**PNG:** `10-village-tower.png`
