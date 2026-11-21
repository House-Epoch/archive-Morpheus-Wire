import tailwindcss from 'tailwindcss';
import autoprefixer from 'autoprefixer';

// Prebuilt vendor CSS poured from the cloud (src/cloud-studio/vendor/**) is already compiled by Tailwind v4.
// Running this app's Tailwind v3 over it fails on its `@layer utilities` blocks, so those files skip Tailwind.
// Vite loads this config once (not per file), so the skip is decided per file inside the plugin.
const PREBUILT_VENDOR = /[\\/]src[\\/]cloud-studio[\\/]vendor[\\/]/;

function tailwindExceptPrebuiltVendor() {
  const tw = tailwindcss();
  return {
    postcssPlugin: 'tailwindcss-except-prebuilt-vendor',
    plugins: [],
    async Once(root, helpers) {
      if (PREBUILT_VENDOR.test(helpers.result.opts.from ?? '')) return;
      const r = await helpers.postcss([tw]).process(root.clone(), { ...helpers.result.opts });
      root.removeAll();
      root.append(r.root.nodes);
      // Keep Tailwind's dependency messages so Vite still watches the content globs.
      for (const m of r.messages) helpers.result.messages.push(m);
    },
  };
}
tailwindExceptPrebuiltVendor.postcss = true;

export default {
  plugins: [tailwindExceptPrebuiltVendor(), autoprefixer()],
};
