import { fileURLToPath } from 'node:url';
import { defineConfig, searchForWorkspaceRoot } from 'vite';

export default defineConfig({
  server: {
    host: '127.0.0.1',
    strictPort: true,
    fs: { allow: [searchForWorkspaceRoot(process.cwd()), fileURLToPath(new URL('../locales', import.meta.url))] },
    proxy: { '/api': 'http://127.0.0.1:8000' },
  },
});
