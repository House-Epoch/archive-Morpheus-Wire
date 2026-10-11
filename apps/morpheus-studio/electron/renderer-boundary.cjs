'use strict';

/** The installed app serves its UI and project media from this origin. */
const APP_ORIGIN = 'app://studio';

/** Fixed application sources. Navigation never expands this authority. */
function rendererBoundary({ devUrl }) {
  const dev = new URL(devUrl);
  if (!['http:', 'https:'].includes(dev.protocol) || dev.username || dev.password) {
    throw new Error('The renderer development URL must use HTTP or HTTPS.');
  }
  const originOf = (parsed) => (parsed.protocol === 'app:' ? `app://${parsed.host}` : parsed.origin);
  const allowedUrl = (value) => {
    try {
      const parsed = new URL(value);
      if (parsed.username || parsed.password) return false;
      if (parsed.protocol === 'app:') return originOf(parsed) === APP_ORIGIN;
      return ['http:', 'https:'].includes(parsed.protocol) && parsed.origin === dev.origin;
    } catch { return false; }
  };
  const allowedFrame = (frame, contents) => {
    if (!frame || !contents || frame !== contents.mainFrame || !allowedUrl(frame.url)) return false;
    const expected = originOf(new URL(frame.url));
    return frame.origin === expected;
  };
  return { allowedUrl, allowedFrame };
}
module.exports = { rendererBoundary, APP_ORIGIN };
