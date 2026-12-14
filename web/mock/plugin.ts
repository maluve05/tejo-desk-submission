// Dev-only mock API. `apply: "serve"` plus the `command === "serve"` check in vite.config.ts mean
// it never runs in, or ships with, `vite build`. The shared password comes only from the
// TEJO_MOCK_PASSWORD environment variable and is never written in the repo (S49).
import type { Plugin } from "vite";
import { createMockHandler } from "./handlers.ts";

export function mockApi(): Plugin {
  return {
    name: "tejo-desk-mock-api",
    apply: "serve",
    configureServer(server) {
      const password = (process.env.TEJO_MOCK_PASSWORD ?? "").trim();
      if (!password) {
        throw new Error("Set TEJO_MOCK_PASSWORD to run the mock");
      }
      const handle = createMockHandler(password);
      server.middlewares.use((req, res, next) => {
        if (!req.url || !(req.url === "/api" || req.url.startsWith("/api/"))) return next();
        handle(req, res).catch(() => {
          res.statusCode = 500;
          res.setHeader("Content-Type", "application/json");
          res.end(JSON.stringify({ error: "mock error" }));
        });
      });
    },
  };
}
