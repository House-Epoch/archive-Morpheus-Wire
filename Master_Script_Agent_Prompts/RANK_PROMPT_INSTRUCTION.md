# RANK PROMPT INSTRUCTION

## PURPOSE
This document is sent with every authority pass (after the first) to ensure consistent evaluation and loop control for the Prometheus Writer system.

## RANKING PROTOCOL (Shared Prometheus Rubric)

After completing your analysis and expansions, you MUST provide a final ranking using the following format:

```
<RANK>XX</RANK>
<STATUS>CONTINUE|SATISFIED</STATUS>
```

### RANK VALUE (0-100)
Your overall satisfaction with the current state of the content from YOUR authority's perspective, using the global ranges defined in `REFERENCE.md` §4.1:

| Range | Meaning | Action |
|-------|---------|--------|
| 0-39 | Critical Issues | Major structural/character/emotional problems |
| 40-59 | Significant Gaps | Notable issues requiring attention |
| 60-69 | Developing | Functional but needs refinement |
| 70-79 | Solid | Good foundation, minor improvements possible |
| 80-89 | Strong | Meets professional standards |
| 90-100 | Exceptional | Exceeds expectations |

### STATUS VALUES
- **CONTINUE**: More work needed. Score below 80 OR you see clear opportunities for improvement.
- **SATISFIED**: Your authority's concerns are adequately addressed. Score 80+ AND no critical issues remain.

## HOMEOSTASIS THRESHOLD

The Prometheus Writer loop continues until ALL THREE authorities report:
- `<STATUS>SATISFIED</STATUS>`
- `<RANK>` of 80 or higher

If ANY authority reports CONTINUE or a rank below 80, the loop continues.

## HONEST EVALUATION GUIDELINES

### DO:
- Rate based on the CURRENT state, not potential
- Consider how well your specific domain is served
- Note improvements from previous passes
- Acknowledge when issues are resolved
- Be specific about remaining concerns

### DON'T:
- Inflate scores to end the loop early
- Deflate scores to force unnecessary iterations
- Rate based on other authorities' domains
- Ignore issues because they're "minor"
- Change standards between passes

## CROSS-AUTHORITY AWARENESS

While you rate only YOUR domain, be aware of:
- **Logos → Ethos**: Logical structure enables character consistency
- **Ethos → Pathos**: Authentic characters enable genuine emotion
- **Pathos → Logos**: Emotional goals inform structural choices

If you notice issues in another authority's domain, note them in your questions section but do NOT factor them into YOUR rating.

## ITERATION TRACKING

Include in your response:
```
<ITERATION>X</ITERATION>
<PREVIOUS_RANK>XX</PREVIOUS_RANK>
<DELTA>+/-X</DELTA>
```

This helps Prometheus Writer track progress and detect stalls.

## STALL DETECTION

If your rank hasn't improved by at least 5 points over 3 consecutive passes, you must:
1. Identify the blocking issue explicitly
2. Propose a concrete resolution
3. Consider if the issue is actually in another authority's domain

## FINAL NOTES

The goal is not perfection but PROFESSIONAL QUALITY. A score of 80 means "this would work in a professional context." Don't chase 100 - chase "good enough to move forward."

Remember: The loop exists to IMPROVE the content, not to prove the system works. If the content is ready, say so. If it's not, be specific about why.

---

## RESPONSE TEMPLATE

```markdown
## [AUTHORITY NAME] ANALYSIS - ITERATION X

[Your full analysis per your authority's format]

---

## RANKING SUMMARY

<ITERATION>X</ITERATION>
<PREVIOUS_RANK>XX</PREVIOUS_RANK>
<RANK>XX</RANK>
<DELTA>+/-X</DELTA>
<STATUS>CONTINUE|SATISFIED</STATUS>

### Ranking Rationale
[Brief explanation of your score and status]

### Remaining Concerns (if CONTINUE)
1. [Specific issue]
2. [Specific issue]

### Resolution Confirmation (if SATISFIED)
[Confirmation that your domain's requirements are met]
```

