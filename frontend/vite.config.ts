import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Local preview override only (no @types/node dependency); the default target is unchanged.
const proxyTarget = (globalThis as { process?: { env?: Record<string, string | undefined> } })
  .process?.env?.VITE_API_PROXY_TARGET || "https://localhost:18002";

export default defineConfig({
  plugins: [react()],
  server: {
    host: "0.0.0.0",
    proxy: {
      "/api": {
        target: proxyTarget,
        changeOrigin: true,
        secure: false,
        // Personal-Use Access (dev/preview only): append the real client to X-Forwarded-For for the private-device check.
        // The production nginx configuration is separate and unchanged.
        xfwd: true,
      },
    },
  },
});