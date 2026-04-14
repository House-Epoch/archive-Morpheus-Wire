if ((process.env.SERVICE_MODE ?? 'web') === 'worker') {
  const { startWorker } = await import('./worker.mjs');
  await startWorker();
} else {
  await import('./index.mjs');
}
