import { defineConfig } from "@playwright/test";

const baseURL = "http://127.0.0.1:15173";
const fakeProvider = "http://127.0.0.1:15174";

export default defineConfig({
  testDir: "./e2e",
  use: { baseURL },
  webServer: [
    { command: "node e2e/provider.mjs", url: fakeProvider },
    {
      command: "uv run --project apps/api --locked lecturepilot serve --no-browser --port 15173",
      url: baseURL + "/api/ready",
      env: {
        LECTUREPILOT_ENV: "test",
        LECTUREPILOT_WORKSPACE_ROOT: "test-results/workspace",
        LECTUREPILOT_MODEL: "openai/gpt-4.1",
        OPENAI_API_KEY: "playwright",
        OPENAI_BASE_URL: fakeProvider + "/v1",
      },
    },
  ],
});
