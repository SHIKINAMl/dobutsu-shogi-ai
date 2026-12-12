import { fileURLToPath, URL } from "node:url";
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const src = (p: string) => fileURLToPath(new URL(`./src/${p}`, import.meta.url));

// 2つの版を同じ画面のソースから作る。
//   ローカル版（既定）: npm run build       → python/dobutsu/web/static（FastAPI が配信）
//   ブラウザ版        : npm run build:pages → dist-pages（GitHub Pages。C++ エンジンを WebAssembly で動かす）
// 開発時: npm run dev（API は FastAPI :8000 に転送）／ npm run dev:pages（サーバー不要）
export default defineConfig(({ mode }) => {
  const pages = mode === "pages";
  return {
    plugins: [react()],
    base: "./",
    resolve: {
      alias: {
        "@backend": src(pages ? "backend/browser.ts" : "backend/server.ts"),
        "@engine-wasm": src("wasm/dobutsu.mjs"),
      },
    },
    worker: { format: "es" },
    build: {
      outDir: pages ? "dist-pages" : "../../python/dobutsu/web/static",
      emptyOutDir: true,
    },
    server: pages ? {
      // 強化学習AIの重み（リポジトリ直下の models/）を開発サーバーでも配信する
      fs: { allow: [fileURLToPath(new URL("../..", import.meta.url))] },
    } : {
      proxy: {
        "/api": "http://127.0.0.1:8000",
        "/ws": { target: "ws://127.0.0.1:8000", ws: true },
      },
    },
  };
});
