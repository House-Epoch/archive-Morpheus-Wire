# Handoff: PNG app icons in the shared core (morpheus-cloud-mcp)

ChatGPT shows a blank plugin tile for Morpheus Wire because the only icon the server advertises is an SVG. This
repository now serves PNG tiles and a favicon (`src/brand.js`, built by `scripts/brand.mjs` from the one silhouette in
`src/brand/morpheus-mark-white.svg`):

- `/brand/png/morpheus-icon-512.png`, `-256`, `-192`, `-180`, `-128`, `-64`, `-48`, `-32`, `-16` (navy tile, gradient mark)
- `/brand/png/morpheus-mark-white-{64,192,512}.png`, `/brand/png/morpheus-mark-gradient-{64,192,512}.png`
- `/favicon.ico` (16, 32, 48)

The icon list that hosts read (`serverInfo.icons` and each entrypoint tool's `icons`) is built in the shared core, which
this repository must not edit (`tests/core-sync.test.js`). The change belongs in `morpheus-cloud-mcp`, then
`npm run sync-core` here.

## Change in morpheus-cloud-mcp `src/core/app.js`

Replace the single SVG icon:

```js
const icon = { src: config.issuer + '/brand/morpheus-mark.svg', mimeType: 'image/svg+xml', sizes: ['any'] };
```

with a list, PNG first, and pass the list where `[icon]` is used today (`new Server({ ..., icons })` and
`descriptor(t, profile, { icons, uiUri })`, which spreads it as `icons`):

```js
const icons = [
  { src: config.issuer + '/brand/png/morpheus-icon-512.png', mimeType: 'image/png', sizes: ['512x512'] },
  { src: config.issuer + '/brand/png/morpheus-icon-192.png', mimeType: 'image/png', sizes: ['192x192'] },
  { src: config.issuer + '/brand/morpheus-mark.svg', mimeType: 'image/svg+xml', sizes: ['any'] },
];
```

`morpheus-cloud-mcp` must also serve those PNG paths (copy `src/brand.js`, `src/brand/png/` and `src/brand/favicon.ico`
from this repository, or move `src/brand.js` into the core). Update the two icon assertions in `tests/mcp.test.js`
(`open.icons[0].src` and `init.serverInfo.icons[0].src`) to the PNG address.

After deploying, click **Refresh tools** on the ChatGPT app so it reads the new icons.
