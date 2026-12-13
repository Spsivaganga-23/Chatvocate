import { defineConfig } from "vite";

export default defineConfig(({ command }) => ({
  root: "frontend",
  // Django serves production assets under /static/app/. Vite's dev server
  // serves the app from /, so it needs a different base path.
  base: command === "build" ? "/static/app/" : "/",
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
  },
  build: {
    outDir: "../backend/static/app",
    emptyOutDir: true,
    assetsDir: "assets",
  },
}));
