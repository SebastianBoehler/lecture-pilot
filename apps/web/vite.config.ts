import { defineConfig } from "vitest/config";
import sirv from "sirv";
import { publicDiscovery } from "./tooling/publicDiscovery";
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
    publicDiscovery(),
    {
      name: "lecturepilot-local-media",
      configureServer(server) {
        server.middlewares.use(
          "/media/onboarding",
          sirv(resolve(repoRoot, "docs/onboarding-media"), { dev: true }),
        );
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
