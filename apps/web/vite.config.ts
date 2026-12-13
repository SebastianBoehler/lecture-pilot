import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";
import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const repoRoot = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const buildId = process.env.LECTUREPILOT_COMMIT_SHA?.trim() || "development";
const appVersion = JSON.parse(readFileSync(resolve(repoRoot, "package.json"), "utf8")).version;

export default defineConfig({
  define: {
    __LECTUREPILOT_APP_VERSION__: JSON.stringify(appVersion),
    __LECTUREPILOT_BUILD_ID__: JSON.stringify(buildId),
  },
  envDir: repoRoot,
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (id.includes("commonjsHelpers")) return "helpers";
          if (id.includes("/node_modules/katex/")) return "katex";
          if (id.includes("/node_modules/highlight.js/")) return "highlight";
        },
      },
    },
  },
  server: {
    proxy: {
      "^/api(?:/|$)": {
        target: "http://127.0.0.1:8000",
        changeOrigin: false,
        rewrite: (path) => path.replace(/^\/api/, ""),
      },
    },
  },
  plugins: [
    react(),
    {
      // rehype-highlight statically imports lowlight's full default set even with languages set.
      name: "lecturepilot-highlight-languages",
      enforce: "pre",
      resolveId(source, importer) {
        if (importer?.endsWith("/lowlight/index.js") && source === "./lib/common.js")
          return resolve(repoRoot, "apps/web/src/canvas/highlightLanguages.ts");
      },
    },
    {
      name: "lecturepilot-version-manifest",
      generateBundle() {
        this.emitFile({
          type: "asset",
          fileName: "version.json",
          source: `${JSON.stringify({ buildId })}\n`,
        });
      },
    },
  ],
  test: {
    environment: "jsdom",
    setupFiles: "./src/test/setup.ts",
    // Full-app tests render lazy route chunks in parallel workers; 5 s flakes under load.
    testTimeout: 15_000,
    // Full-app jsdom tests are CPU-bound; one worker per core starves them and causes timeouts.
    maxWorkers: "50%",
  },
});
