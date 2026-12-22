import { defineConfig } from "vite";

const api = "http://127.0.0.1:8092";

export default defineConfig({
    build: { assetsInlineLimit: 0 },
    server: { host: "127.0.0.1", proxy: { "/v1": api, "/site.json": api } },
});
