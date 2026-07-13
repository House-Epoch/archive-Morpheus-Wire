# Agent eval report

Generated: 2026-07-13T22:58:23.695Z

Results: 0/10 generated · match pass 0 · partial 0 · fail 0

## 01-kitchen-dusk

**Prompt:** A compact kitchen at dusk with a sink, stove, fridge, a table, and two chairs. Named cook: Mira.

**Status:** ERROR `ERR_INVALID_ARG_TYPE` — The "data" argument must be of type string or an instance of Buffer, TypedArray, or DataView. Received undefined

## 02-reading-nook

**Prompt:** A quiet reading room with a chair, table, bookshelf, floor lamp, and a named reader called Beth.

**Status:** ERROR `ERR_INVALID_ARG_TYPE` — The "data" argument must be of type string or an instance of Buffer, TypedArray, or DataView. Received undefined

## 03-two-story-house

**Prompt:** A two-story house with a kitchen, living room, and bathroom. Put Ada in the kitchen and Mark in the living room.

**Status:** ERROR `ERR_INVALID_ARG_TYPE` — The "data" argument must be of type string or an instance of Buffer, TypedArray, or DataView. Received undefined

## 04-gas-station-night

**Prompt:** A gas station at night with a named attendant Kai and eight background travelers.

**Status:** ERROR `ERR_INVALID_ARG_TYPE` — The "data" argument must be of type string or an instance of Buffer, TypedArray, or DataView. Received undefined

## 05-bedroom-set

**Prompt:** A bedroom with a bed, two end tables, a wardrobe, and a window. Resident: Nora.

**Status:** ERROR `MCG100` — R requires a rule call at 3:1

Source head: `W seed=555 u=m tod=day scope=building | R rom(type=bedroom) bedroom1 * | R bed bedroom1.bedset * | P wr bedroom1.wardrobe @bedroom1 | P wd bedroom1.window @bedroom1 | C nora @bedroom1`

## 06-city-plaza

**Prompt:** A small town plaza for about 150 people with a central plaza and some crowd extras.

**Status:** ERROR `ERR_INVALID_ARG_TYPE` — The "data" argument must be of type string or an instance of Buffer, TypedArray, or DataView. Received undefined

## 07-office-desk

**Prompt:** A simple office with a desk, office chair, monitor, and laptop. Worker named Sam.

**Status:** ERROR `ERR_INVALID_ARG_TYPE` — The "data" argument must be of type string or an instance of Buffer, TypedArray, or DataView. Received undefined

## 08-park-trees

**Prompt:** An outdoor lot at dawn with three trees, a bench, a lamp post, and a short fence.

**Status:** ERROR `ERR_INVALID_ARG_TYPE` — The "data" argument must be of type string or an instance of Buffer, TypedArray, or DataView. Received undefined

## 09-dining-scene

**Prompt:** A dining arrangement with a table and four chairs. Host named Leo sits at the table.

**Status:** ERROR `ERR_INVALID_ARG_TYPE` — The "data" argument must be of type string or an instance of Buffer, TypedArray, or DataView. Received undefined

## 10-village-tower

**Prompt:** A small village for 200 people with one unusually tall tower that must stay where it is placed.

**Status:** ERROR `ERR_INVALID_ARG_TYPE` — The "data" argument must be of type string or an instance of Buffer, TypedArray, or DataView. Received undefined
