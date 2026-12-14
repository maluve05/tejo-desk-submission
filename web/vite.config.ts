import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { mockApi } from "./mock/plugin.ts";

// The mock plugin is only added for `vite` (dev server). `vite build` never loads it,
// so no mock code or sample data can reach tejo_desk/static/.
export default defineConfig(({ command }) => ({
  base: "/static/",
  plugins: [react(), ...(command === "serve" ? [mockApi()] : [])],
  build: {
    outDir: "../tejo_desk/static",
    emptyOutDir: true,
    sourcemap: false, // S22: never publish source maps
    assetsInlineLimit: 0, // no data: scripts or inlined assets
  },
}));
