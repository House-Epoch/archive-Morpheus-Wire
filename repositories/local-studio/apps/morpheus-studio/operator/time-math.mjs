// Time math: one time point (a 25-token window of the story) is 8 seconds of screen time. Kept in its own module so attachments.mjs and the workspace chat share it without an import cycle.
export const SECONDS_PER_TIME_POINT = 8;
