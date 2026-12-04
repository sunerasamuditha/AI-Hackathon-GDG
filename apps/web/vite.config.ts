import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  build: {
    target: "esnext",
    outDir: "dist",
    sourcemap: false,
  },
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
      "/.well-known": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
      "/agents": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
    },
  },
});
