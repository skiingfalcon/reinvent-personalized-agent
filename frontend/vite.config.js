import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  define: {
    global: 'globalThis',
  },
  // Build output lives outside the source tree, in a repo-root .build/ (Wylth pattern).
  build: {
    outDir: '../.build/frontend',
    emptyOutDir: true,
  },
});
