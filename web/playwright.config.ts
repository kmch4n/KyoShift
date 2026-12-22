import { resolve } from "node:path";
import { defineConfig } from "@playwright/test";

// Several checkouts may be tested at once. Workers inherit the port chosen first.
const PORT = (process.env["KYOSHIFT_TEST_PORT"] ??= String(
    20_000 + Math.floor(Math.random() * 10_000),
));
const root = resolve(import.meta.dirname, "..");
const python = resolve(root, ".venv/bin/python");

export default defineConfig({
    testDir: "tests",
    fullyParallel: true,
    workers: 4,
    retries: 0,
    timeout: 15_000,
    expect: { timeout: 5_000 },
    forbidOnly: true,
    reporter: "list",
    use: {
        baseURL: `http://127.0.0.1:${PORT}`,
        // The installed browser, so that nothing has to be downloaded.
        channel: "chrome",
        locale: "ja-JP",
        // Far from Japan on purpose: shown times must not depend on the device.
        timezoneId: "America/Los_Angeles",
        viewport: { width: 360, height: 740 },
        trace: "retain-on-failure",
    },
    webServer: {
        command: `exec ${python} ${root}/tests/web_server.py ${PORT}`,
        url: `http://127.0.0.1:${PORT}/health`,
        reuseExistingServer: false,
    },
});
