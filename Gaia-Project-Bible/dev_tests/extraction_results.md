# Extraction Results - Dev Documentation

**Model:** grok-4-1-fast  
**Date:** 2025-12-30  
**Input:** The Virtuous Courtesan (Orchids Story)  
**Richness Score:** 0.82

---

## Richness Breakdown

| Category | Score | Description |
|----------|-------|-------------|
| CHR | 1.00 | Characters |
| OBJ | 0.95 | Objects |
| LOC | 0.90 | Locations |
| CNC | 0.70 | Concepts |

---

## Extracted Entities (17 total)

### Characters (CHR) - 3 entities

| Tag | Name | Source Quote |
|-----|------|--------------|
| CHR_Mei | Mei | "Mei (courtesan protagonist)" |
| CHR_Lin | Lin | "Lin (florist love interest)" |
| CHR_GeneralZhoa | General Zhoa | "General Zhoa (antagonist)" |

### Locations (LOC) - 5 entities

| Tag | Name | Source Quote |
|-----|------|--------------|
| LOC_FeudalChina | feudal China | "feudal China" |
| LOC_MerchantDistrict | merchant district | "overlooking the merchant district" |
| LOC_LiXuanBrothel | Li Xuan Brothel | "Li Xuan Brothel" |
| LOC_MeisPrivateChamber | Mei's private chamber | "Mei's private chamber" |
| LOC_LinsFlowerShop | Lin's Flower Shop | "Lin's Flower Shop" |

### Objects (OBJ) - 8 entities

| Tag | Name | Source Quote |
|-----|------|--------------|
| OBJ_GoBoard | Go board | "Go board" |
| OBJ_Orchids | orchids | "orchids" |
| OBJ_JadeComb | jade comb | "jade comb" |
| OBJ_BronzeMirrors | bronze mirrors | "ornate bronze mirrors" |
| OBJ_SilkTapestries | silk tapestries | "silk tapestries" |
| OBJ_CeramicPots | ceramic pots | "ceramic pots housing orchids" |
| OBJ_LacqueredTable | low lacquered table | "low lacquered table" |
| OBJ_Vanity | vanity | "her vanity" |

### Concepts (CNC) - 1 entity

| Tag | Name | Source Quote |
|-----|------|--------------|
| CNC_Go | Go | "strategic game of Go" |

---

## Accuracy Verification

All 17 entities were verified against the source text:

- ✅ **100% accuracy** - Every entity exists in the source
- ✅ **No hallucinations** - No invented entities
- ✅ **All explicit** - Every entity has `confidence_tier: "explicit"`
- ✅ **Source quotes provided** - Each entity includes the text that identified it

---

## Test Input

```text
A virtuous courtesan in feudal China stakes her freedom on a strategic game 
of Go against a military general, using wit and allure to escape her gilded 
cage and find true love with a humble florist.

Scene 1: Mei's private chamber overlooking the merchant district
The first light of dawn filters through the latticed windows of Mei's chamber, 
casting delicate shadows across the silk tapestries that adorn the walls of 
the Li Xuan Brothel. She kneels at her vanity, her reflection caught between 
ornate bronze mirrors.

Scene 2: Interior workspace behind the main display area
The interior of Lin's Flower Shop breathes with humid warmth, shelves lined 
with ceramic pots housing orchids in various stages of bloom. Lin moves 
between his charges with methodical precision, checking soil dampness with 
his fingertips.

Scene 3: Mei's private chamber, late afternoon
The afternoon sun slants through the latticed windows of Mei's chamber, 
casting geometric patterns across the low lacquered table where she has 
arranged the Go board with meticulous care. General Zhoa enters with 
measured military stride.

Characters: Mei (courtesan protagonist), Lin (florist love interest), 
General Zhoa (antagonist)
Locations: Li Xuan Brothel, Lin's Flower Shop, Merchant District
Objects: Go board, orchids, jade comb, bronze mirrors, silk tapestries
```

---

## API Response

- **Endpoint:** `POST /api/v1/extraction/extract`
- **Status:** 200 OK
- **Full JSON:** See `extraction_full_results.json`

