import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";
import { VitePWA } from "vite-plugin-pwa";

export default defineConfig({
  plugins: [
    react(),
    VitePWA({
      registerType: "autoUpdate",
      // Registered from src/main.tsx so the app can reload itself when an update lands.
      injectRegister: false,
      includeAssets: ["favicon.svg", "apple-touch-icon-180x180.png"],
      // Push handling lives in a plain script the generated service worker imports.
      workbox: {
        importScripts: ["push-handler.js"],
        navigateFallbackDenylist: [/^\/api\//, /^\/guide/],
        // A new version takes over open pages right away; main.tsx then reloads.
        skipWaiting: true,
        clientsClaim: true,
      },
      manifest: {
        name: "Vie",
        short_name: "Vie",
        description: "A whole life, and you on it.",
        theme_color: "#F4F1F0",
        background_color: "#F4F1F0",
        display: "standalone",
        orientation: "portrait",
        start_url: "/",
        icons: [
          { src: "pwa-64x64.png", sizes: "64x64", type: "image/png" },
          { src: "pwa-192x192.png", sizes: "192x192", type: "image/png" },
          { src: "pwa-512x512.png", sizes: "512x512", type: "image/png" },
          { src: "maskable-icon-512x512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
        ],
      },
    }),
  ],
});
