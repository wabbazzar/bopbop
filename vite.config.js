import adapter from '@sveltejs/adapter-static';
import { sveltekit } from '@sveltejs/kit/vite';
import { defineConfig } from 'vite';

const household = process.env.HOUSEHOLD === '1';

export default defineConfig({
  plugins: [sveltekit({
    files: { routes: household ? 'src/household' : 'src/routes' },
    adapter: adapter({ pages: household ? 'server/household/build' : 'build', fallback: 'index.html' }),
    version: {name: process.env.BOPBOP_WEB_VERSION || 'development'}
  })],
  server: {
    proxy: household ? {} : {
      '/api': {
        target: 'http://127.0.0.1:8090',
        changeOrigin: false
      }
    }
  }
});
