PROCEDURE: TIME OF DAY (Round 1)

Goal: one time of day reading per time point, and which time of day nodes are one reading. Run Steps 1, 3 and 5.
Input: the time points that already carry a time of day, and the time of day nodes.

Walk the time points in order. A reading starts at a time point when, tests in order (first hit decides):
1. HEADING: a scene heading carries a time (- NIGHT, - MORNING).
2. STATED: the text states a time (at dawn, hours later, the next morning).
3. LIGHT: the text shows a clear change of light.
Otherwise the reading carries forward. Before the first signal it is unknown: leave those time points out.
Readings: dawn, morning, midday, afternoon, late_afternoon, dusk, evening, night.
SAME READING: time of day nodes that mean the same time of day (NIGHT, night, LATER THAT NIGHT) are one.

ANSWER: "changes" = one entry per time point where a reading starts (from, reading, evidence). "groups" = the SAME READING merges. The code fills every time point from one change up to the next.
