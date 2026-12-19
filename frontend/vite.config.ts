import path from "node:path"
import tailwindcss from "@tailwindcss/vite"
import react from "@vitejs/plugin-react"
import { defineConfig } from "vitest/config"

// Built files land in dashboard/web/react, which FastAPI already serves under /assets (so /assets/react/...).
export default defineConfig({
  plugins: [react(), tailwindcss()],
  base: "/assets/react/",
  css: {},
  resolve: { alias: { "@": path.resolve(__dirname, "./src") } },
  build: {
    outDir: path.resolve(__dirname, "../dashboard/web/react"),
    emptyOutDir: true,
    manifest: false,
    rollupOptions: { input: { bridge: path.resolve(__dirname, "src/main.tsx"), app: path.resolve(__dirname, "app.html") }, output: { entryFileNames: "[name].js", chunkFileNames: "chunks/[name]-[hash].js", assetFileNames: "[name][extname]" } },
    cssCodeSplit: false,
  },
  server: { proxy: { "/api": "http://127.0.0.1:8051" } },
  test: { environment: "jsdom", globals: true, setupFiles: ["./src/test-setup.ts"] },
})
