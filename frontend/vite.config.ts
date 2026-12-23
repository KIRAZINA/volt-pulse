import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
  build: {
    rolldownOptions: {
      output: {
        codeSplitting: {
          groups: [
            {
              name: 'recharts',
              test: /node_modules[\\/](recharts|victory-vendor|d3-|internmap|decimal\.js)/,
              priority: 30,
              // Keep React and other eager dependencies out of the lazy chart
              // chunk so it is never imported by the initial Overview bundle.
              includeDependenciesRecursively: false,
            },
            {
              name: 'lucide',
              test: /node_modules[\\/]lucide-react/,
              priority: 20,
            },
            {
              name: 'react-vendor',
              test: /node_modules[\\/](react|react-dom|scheduler)/,
              priority: 10,
            },
          ],
        },
      },
    },
  },
})
