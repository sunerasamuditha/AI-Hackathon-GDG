import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { VitePWA } from "vite-plugin-pwa";

export default defineConfig({
  plugins: [
    react(),
    VitePWA({
      registerType: "autoUpdate",
      includeAssets: ["icon.svg", "icon-maskable.svg", "apple-touch-icon.png", "icon-192.png", "icon-512.png", "icon-maskable-512.png"],
      manifest: {
        name: "Ellanga · Village tank cascades",
        short_name: "Ellanga",
        description: "Flood warnings and fair water sharing for Sri Lanka's village tank cascades.",
        theme_color: "#0c6b76",
        background_color: "#0a1416",
        display: "standalone",
        start_url: "/field",
        icons: [
          { src: "/icon.svg", sizes: "any", type: "image/svg+xml", purpose: "any" },
          { src: "/icon-192.png", sizes: "192x192", type: "image/png", purpose: "any" },
          { src: "/icon-512.png", sizes: "512x512", type: "image/png", purpose: "any" },
          { src: "/icon-maskable.svg", sizes: "any", type: "image/svg+xml", purpose: "maskable" },
          { src: "/icon-maskable-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
        ],
      },
      workbox: {
        navigateFallback: "/index.html",
        navigateFallbackDenylist: [/^\/api\//, /^\/mcp/, /^\/a2a/, /^\/\.well-known\//],
        globPatterns: ["**/*.{js,css,html,svg,woff2}"],
        runtimeCaching: [
          {
            // Fixed data (tanks, outlines, drainage, the two replays): show the saved copy, refresh in the background
            urlPattern: ({ url }) =>
              ["/api/registry", "/api/geometry", "/api/flows"].includes(url.pathname) || /^\/api\/scenarios\/(ditwah_2025|yala_2026)$/.test(url.pathname),
            handler: "StaleWhileRevalidate",
            options: { cacheName: "ellanga-data", expiration: { maxEntries: 20 } },
          },
          {
            // Live mode and the scenario list change every few hours: always ask the server, use the saved copy offline
            urlPattern: ({ url }) => url.pathname === "/api/scenarios" || url.pathname === "/api/scenarios/live",
            handler: "NetworkFirst",
            options: { cacheName: "ellanga-live", networkTimeoutSeconds: 6, expiration: { maxEntries: 5 } },
          },
          {
            urlPattern: ({ url }) => url.origin === "https://fonts.googleapis.com" || url.origin === "https://fonts.gstatic.com",
            handler: "CacheFirst",
            options: { cacheName: "fonts", expiration: { maxEntries: 20 } },
          },
        ],
      },
    }),
  ],
  build: {
    target: "es2022",
    outDir: "dist",
    sourcemap: false,
    rollupOptions: {
      output: {
        manualChunks: {
          maps: ["@vis.gl/react-google-maps"],
          query: ["@tanstack/react-query", "zustand", "wouter"],
        },
      },
    },
  },
  server: {
    port: 5173,
    proxy: {
      "/api": { target: "http://127.0.0.1:8000", changeOrigin: true },
      "/mcp": { target: "http://127.0.0.1:8000", changeOrigin: true },
      "/a2a": { target: "http://127.0.0.1:8000", changeOrigin: true },
      "/.well-known": { target: "http://127.0.0.1:8000", changeOrigin: true },
    },
  },
});
