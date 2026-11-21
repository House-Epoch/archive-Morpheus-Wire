import { defineConfig } from 'vite';
import tailwindcss from '@tailwindcss/vite';
export default defineConfig({
  plugins:[tailwindcss()],
  define:{'process.env.NODE_ENV':JSON.stringify('production')},
  build:{outDir:'dist-sdk',emptyOutDir:true,
    lib:{entry:'sdk/widget.ts',name:'StoryAtomWidget',formats:['iife'],fileName:()=> 'widget.js',cssFileName:'widget'},
    rollupOptions:{output:{inlineDynamicImports:true}},
  },
});
