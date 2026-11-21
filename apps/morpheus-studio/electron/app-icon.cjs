const path = require('path');
const fs = require('fs');

/**
 * Resolves the canonical branding application icon for Electron.
 *
 * On Windows, Electron and the Windows taskbar/titlebar prefer a multi-resolution
 * .ico file (16x16 up to 256x256). On Linux and macOS, a high-resolution PNG is preferred.
 *
 * Checks:
 * 1. electron/assets/ (packaged and local dev asset directory)
 * 2. public/ (Vite static root in dev)
 * 3. dist/ (Vite production bundle output)
 */
function resolveAppIcon(options = {}) {
  const platform = options.platform || process.platform;
  const baseDir = options.baseDir || __dirname;

  const preferredExts = platform === 'win32' ? ['.ico', '.png'] : ['.png', '.ico'];

  const candidateDirs = [
    path.join(baseDir, 'assets'),
    baseDir,
    path.join(baseDir, '../public'),
    path.join(baseDir, '../dist'),
  ];

  const candidateNames = ['icon', 'favicon-512', 'favicon'];

  for (const ext of preferredExts) {
    for (const dir of candidateDirs) {
      for (const name of candidateNames) {
        const fullPath = path.join(dir, `${name}${ext}`);
        if (fs.existsSync(fullPath)) {
          return fullPath;
        }
      }
    }
  }

  for (const dir of candidateDirs) {
    for (const file of ['icon.ico', 'icon.png', 'favicon.ico', 'favicon-512.png', 'favicon-192.png']) {
      const fullPath = path.join(dir, file);
      if (fs.existsSync(fullPath)) {
        return fullPath;
      }
    }
  }

  return null;
}

module.exports = { resolveAppIcon };
