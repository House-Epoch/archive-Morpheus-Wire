// Imported first by tests that make images: the process image gate (image-gate.mjs) reads its spacing at load, and its own
// fake-clock tests cover the 10 s spacing; here images start back to back so suites do not wait real seconds.
process.env.IMAGE_MIN_START_MS ??= '0';
