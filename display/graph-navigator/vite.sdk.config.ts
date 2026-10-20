import { defineConfig } from 'vite';
import tailwindcss from '@tailwindcss/vite';
export default defineConfig({
  plugins:[tailwindcss()],
  build:{outDir:'dist-sdk',emptyOutDir:true,
    lib:{entry:'sdk/widget.ts',name:'StoryAtomWidget',formats:['iife'],fileName:()=> 'widget.js',cssFileName:'widget'},
    rollupOptions:{output:{inlineDynamicImports:true}},
  },
});
