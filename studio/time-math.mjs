// Time math: one time point (a 25-token window of the story) is 7.5 seconds of screen time (Nik's law: 25 tokens = 7.5 s; 4 time points = 30 s). Kept in its own module so attachments.mjs and the workspace chat share it without an import cycle.
export const SECONDS_PER_TIME_POINT = 7.5;
