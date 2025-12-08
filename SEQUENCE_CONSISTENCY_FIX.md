# Sequence-Level Color & Style Consistency Fix

## Problem Identified

The storyboard prompt generation was creating dramatic color variations **within the same scene/sequence**. For example, in Sequence 1 (ACT ONE), shots would vary from:
- Shot 1.1: "Deep crimsons, antique golds, amber shadows"
- Shot 1.2: "Fire orange, deep blacks, hazy browns"
- Shot 1.3: "Black stones, warm wood, harsh shadows"

This broke visual coherence and made it impossible for image generation to maintain sequence identity.

## Root Cause

The `prompt_configurator.py` system prompt was instructing the LLM to generate **shot-level color palettes** independently, without guidance to maintain consistency within sequences.

## Solution Implemented

### 1. **Updated System Prompt** (prompt_configurator.py)

Added explicit sequence-level color consistency guidance:

```
## SEQUENCE-LEVEL COLOR & STYLE CONSISTENCY

CRITICAL: All shots within the SAME SEQUENCE must share a consistent visual identity:
- Sequence 1 (ACT ONE): Establish ONE dominant color palette and lighting approach
- Sequence 2 (ACT TWO): Establish a DIFFERENT color palette and lighting approach
- Each sequence gets its own distinct visual identity

DO NOT vary colors dramatically within a sequence.
```

### 2. **Updated Generation Loop** (generate_storyboard.py)

Restructured image generation to process **sequences sequentially**:

```
Sequence 1 (shots 1.1-1.X) → Process linearly
Sequence 2 (shots 2.1-2.X) → Process linearly
Sequence 3 (shots 3.1-3.X) → Process linearly
```

**Benefits:**
- Each sequence maintains visual identity
- Shots within a sequence are generated in order
- Sequences can be processed concurrently in future (currently sequential)
- Easy to resume from specific sequence if needed

### 3. **Added Sequence Grouping** (generate_storyboard.py)

New `group_shots_by_sequence()` function:
- Groups shots by sequence number (1.1, 1.2 → sequence 1)
- Maintains shot order within each sequence
- Enables sequence-level processing

## Files Modified

1. **scripts/prompt_configurator.py**
   - Added sequence-level color consistency guidance to system prompt
   - Updated user message with sequence color planning instructions
   - Updated quality requirements to include sequence consistency check

2. **scripts/generate_storyboard.py**
   - Added `group_shots_by_sequence()` function
   - Restructured main generation loop to process sequences sequentially
   - Added sequence-level progress reporting

## How It Works

### Prompt Generation Phase
1. LLM receives guidance to establish ONE color palette per sequence
2. LLM applies that palette consistently to all shots in the sequence
3. Different sequences get different palettes for visual variety

### Image Generation Phase
1. Shots are grouped by sequence (1.1-1.X, 2.1-2.X, etc.)
2. Each sequence processes linearly to maintain consistency
3. Progress is reported per sequence and overall

## Example Output

**Before:**
```
Sequence 1:
  1.1: Deep crimsons, antique golds, amber shadows
  1.2: Fire orange, deep blacks, hazy browns
  1.3: Black stones, warm wood, harsh shadows
```

**After:**
```
Sequence 1 (Warm, oppressive, candlelit):
  1.1: Warm amber light, deep red shadows, candlelit
  1.2: Warm amber light, deep red shadows, candlelit
  1.3: Warm amber light, deep red shadows, candlelit

Sequence 2 (Cool, open, moonlit):
  2.1: Cool blue moonlight, natural light, open spaces
  2.2: Cool blue moonlight, natural light, open spaces
  2.3: Cool blue moonlight, natural light, open spaces
```

## Testing

To test the fix:

```bash
# Generate storyboard with new sequence-aware logic
python scripts/prompt_configurator.py <project_name>

# Generate images with sequence-level processing
python scripts/generate_storyboard.py <project_name>
```

Watch for:
- Sequence headers in output: `[GEN] SEQUENCE 1: X shots`
- Consistent colors within each sequence in generated prompts
- Visual coherence in generated images per sequence

## Future Enhancements

1. **Concurrent Sequence Processing** - Process multiple sequences in parallel
2. **Sequence Color Presets** - Allow users to specify color palettes per sequence
3. **Cross-Sequence Transitions** - Smooth color transitions between sequences
4. **Sequence Mood Tracking** - Maintain emotional arc across sequences

## Backward Compatibility

✅ Fully backward compatible
- Existing projects work without changes
- Sequence grouping is automatic
- No API changes to Shot or other classes

