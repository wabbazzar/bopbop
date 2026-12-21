import adapter from '@sveltejs/adapter-static';
import { sveltekit } from '@sveltejs/kit/vite';
import { defineConfig } from 'vite';

export default defineConfig({
  plugins: [sveltekit({
    files: { routes: process.env.HOUSEHOLD ? 'src/household' : 'src/routes' },
    adapter: adapter({fallback: 'index.html'}),
    version: {name: process.env.BOPBOP_WEB_VERSION || 'development'}
  })],
  server: {
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8090',
        changeOrigin: false
      }
    }
  }
});
