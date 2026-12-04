import { fileURLToPath } from 'node:url';
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

const repoRoot = fileURLToPath(new URL('..', import.meta.url));
const bridge = process.env.P11_DASHBOARD_API ?? 'http://127.0.0.1:8011';

export default defineConfig({
  plugins: [react()],
  server: {
    // The simulation fallback bundles config/ and results/ files from the repository root.
    fs: { allow: [repoRoot] },
    // tools/dashboard_api.py serves /api; the browser talks to Vite only.
    proxy: { '/api': { target: bridge, changeOrigin: false } },
  },
  preview: { proxy: { '/api': { target: bridge } } },
});
