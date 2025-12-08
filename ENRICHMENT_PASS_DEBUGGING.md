# Enrichment Pass Debugging Guide
## Troubleshooting Prometheus Writer Deep Research Phase

---

## Overview

The Prometheus Writer deep research phase runs 7 enrichment passes:

1. **Tag Suggester** - Canonicalize entity tags
2. **Historical Context Miner** - Period-accurate location details
3. **Character Psychology** - Motivation & mannerisms
4. **Relationship Linker** - Character-location bonds
5. **Production Inventory** - Sets, props, costumes
6. **Continuity Validator** - Tag verification
7. **QA Rubric** - Quality scoring

Each pass is now wrapped in try-except, so failures don't crash the pipeline.

---

## Common Issues & Solutions

### Issue 1: JSON Extraction Fails
**Symptom:** `⚠ Failed to extract JSON for [pass_name]`

**Causes:**
- LLM returned non-JSON response
- Malformed JSON with syntax errors
- Missing expected key in response

**Solution:**
- Check LLM response format
- Verify prompt is clear about JSON format
- Check for missing closing braces/brackets

### Issue 2: Expected Key Not Found
**Symptom:** `⚠ Expected key '[key_name]' not found in response`

**Causes:**
- LLM returned different JSON structure
- Key name mismatch in prompt vs code
- Incomplete LLM response

**Solution:**
- Verify prompt specifies correct key names
- Check LLM response structure
- Add fallback keys if needed

### Issue 3: No Response from LLM
**Symptom:** `⚠ No response from LLM for [pass_name]`

**Causes:**
- API timeout
- API error
- Network issue

**Solution:**
- Check API connectivity
- Verify API key is valid
- Check rate limits
- Retry with smaller input

### Issue 4: Enrichment Pass Timeout
**Symptom:** Pass takes very long or hangs

**Causes:**
- Large world bible JSON
- Complex prompt
- API slowness

**Solution:**
- Reduce world bible size
- Simplify prompt
- Increase timeout
- Use faster LLM

---

## Debugging Steps

### Step 1: Enable Verbose Mode
```bash
python scripts/prometheus_writer.py my_project --verbose
```

This shows:
- Each enrichment pass starting
- JSON extraction attempts
- Error messages with details
- Number of results generated

### Step 2: Check World Bible JSON
```bash
# View the world bible being passed to enrichment
cat projects/my_project/inputs/script/WORLD_BIBLE.json | head -100
```

Look for:
- Valid JSON structure
- All required fields present
- No circular references
- Reasonable size (< 50KB)

### Step 3: Check Individual Pass Output
```bash
# After running, check what was generated
cat projects/my_project/inputs/script/WORLD_BIBLE.json | grep -A 5 "canonical_tags"
```

### Step 4: Review Error Messages
```bash
# Look for specific error patterns
# ⚠ = warning (pass skipped, pipeline continues)
# ❌ = error (pipeline failed)
```

---

## Enrichment Pass Details

### Pass 1: Tag Suggester
**Purpose:** Create canonical tags for all entities  
**Expected Output:** `canonical_tags` array with tag entries  
**Common Issues:** LLM creates invalid tag format

**Fix:** Ensure prompt shows correct format:
```json
{
  "canonical_tags": [
    {
      "id": "CHAR_MEI",
      "tag": "[CHAR_MEI]",
      "entity_type": "character",
      "display_name": "Mei Lin",
      "aliases": ["Mei", "Lin"]
    }
  ]
}
```

### Pass 2: Historical Context Miner
**Purpose:** Add period-accurate location details  
**Expected Output:** `location_context` object  
**Common Issues:** LLM returns narrative instead of structured data

**Fix:** Prompt should request JSON structure, not prose

### Pass 3: Character Psychology
**Purpose:** Deepen character definitions  
**Expected Output:** `character_psychology` object  
**Common Issues:** LLM adds too much narrative

**Fix:** Limit response to key fields: wound, want, need, mannerisms

### Pass 4: Relationship Linker
**Purpose:** Map character-location and character-character bonds  
**Expected Output:** `character_location_bonds` and `character_relationships`  
**Common Issues:** Missing one of the two expected keys

**Fix:** Prompt should clearly request both outputs

### Pass 5: Production Inventory
**Purpose:** List sets, props, costumes per sequence  
**Expected Output:** `production_inventory` object  
**Common Issues:** LLM returns narrative descriptions

**Fix:** Request structured inventory format

### Pass 6: Continuity Validator
**Purpose:** Verify tag consistency  
**Expected Output:** `validation_status`, `issues_found`, `fixes_applied`  
**Common Issues:** LLM doesn't validate, just summarizes

**Fix:** Prompt should be explicit about validation rules

### Pass 7: QA Rubric
**Purpose:** Score world bible quality  
**Expected Output:** `scores`, `overall_score`, `status`  
**Common Issues:** LLM returns narrative instead of scores

**Fix:** Request numeric scores (0-5) for each dimension

---

## Performance Tips

1. **Reduce World Bible Size**
   - Remove unnecessary details
   - Consolidate similar entities
   - Limit to essential information

2. **Use Faster LLM**
   - Gemini Flash is faster than Opus
   - Grok 3-Fast is faster than Grok 4
   - Trade-off: quality vs speed

3. **Parallel Processing**
   - Some passes could run in parallel
   - Currently sequential for safety
   - Consider parallelization if needed

4. **Caching**
   - Cache world bible JSON
   - Reuse enrichments across runs
   - Skip passes if already done

---

## Success Indicators

✅ All 7 passes complete (or skip gracefully)  
✅ World Bible quality score ≥ 4/5  
✅ No critical validation issues  
✅ All canonical tags present  
✅ Character psychology populated  
✅ Production inventory complete  

---

**Last Updated:** 2025-12-08  
**Status:** Production Ready

