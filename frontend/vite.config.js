import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

const proxy = { '/api': { target: 'http://127.0.0.1:8000', changeOrigin: true } };

export default defineConfig(({ mode }) => {
  const value = loadEnv(mode, process.cwd(), 'VITE_').VITE_API_BASE_URL?.trim();
  if (process.env.VERCEL && !value) throw new Error('Set VITE_API_BASE_URL to the HTTPS Render service origin.');
  if (value) {
    const origin = new URL(value);
    if (origin.protocol !== 'https:' || origin.origin !== value.replace(/\/+$/, '')) {
      throw new Error('VITE_API_BASE_URL must be a bare HTTPS origin.');
    }
  }
  return {
    plugins: [react(), tailwindcss()],
    server: { host: '127.0.0.1', port: 5173, strictPort: true, proxy },
    preview: { host: '127.0.0.1', port: 5173, strictPort: true, proxy },
  };
});

