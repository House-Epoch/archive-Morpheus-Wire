'use strict';
const { pathToFileURL } = require('node:url');

/** Fixed application sources. Navigation never expands this authority. */
function rendererBoundary({ devUrl, distHtml }) {
  const dev = new URL(devUrl);
  if (!['http:', 'https:'].includes(dev.protocol) || dev.username || dev.password) {
    throw new Error('The renderer development URL must use HTTP or HTTPS.');
  }
  const packaged = pathToFileURL(distHtml);
  const allowedUrl = (value) => {
    try {
      const parsed = new URL(value);
      if (parsed.username || parsed.password) return false;
      if (parsed.protocol === 'file:') {
        parsed.search = '';
        parsed.hash = '';
        return parsed.href === packaged.href;
      }
      return ['http:', 'https:'].includes(parsed.protocol) && parsed.origin === dev.origin;
    } catch { return false; }
  };
  const allowedFrame = (frame, contents) => {
    if (!frame || !contents || frame !== contents.mainFrame || !allowedUrl(frame.url)) return false;
    const parsed = new URL(frame.url);
    // A top-level packaged file has opaque/file origin. Its exact file URL and
    // main-frame identity are required; other file pages are never allowed.
    return parsed.protocol === 'file:' || frame.origin === dev.origin;
  };
  return { allowedUrl, allowedFrame };
}
module.exports = { rendererBoundary };
