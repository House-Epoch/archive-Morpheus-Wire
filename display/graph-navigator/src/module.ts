// The navigator as one browser module for host pages (vite.module.config.ts, served at /sdk/navigator/). pixi.js's no-eval
// renderer loads first, so the graph draws under a Content-Security-Policy without 'unsafe-eval' (Morpheus Studio's).
import 'pixi.js/unsafe-eval';
export * from './index';
