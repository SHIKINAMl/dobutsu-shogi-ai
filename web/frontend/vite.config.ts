import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// 開発時: npm run dev（http://localhost:5173）。API は FastAPI（:8000）に転送する。
// ビルド: npm run build で python/dobutsu/web/static に出力し、FastAPI から配信する。
export default defineConfig({
  plugins: [react()],
  base: "./",
  build: {
    outDir: "../../python/dobutsu/web/static",
    emptyOutDir: true,
  },
  server: {
    proxy: {
      "/api": "http://127.0.0.1:8000",
      "/ws": { target: "ws://127.0.0.1:8000", ws: true },
    },
  },
});
