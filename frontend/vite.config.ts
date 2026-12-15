import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

const backendHttp = process.env.ONYX_BACKEND_URL ?? "http://127.0.0.1:8000";
const backendWs = backendHttp.replace(/^http/, "ws");

export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    proxy: {
      "/api": {
        target: backendHttp,
        changeOrigin: false,
      },
      "/ws": {
        target: backendWs,
        ws: true,
      },
    },
  },
  build: {
    rolldownOptions: {
      output: {
        codeSplitting: {
          groups: [
            { name: "recharts", test: /node_modules[\\/]recharts/ },
            { name: "xyflow", test: /node_modules[\\/]@xyflow/ },
            { name: "three", test: /node_modules[\\/](three|@react-three)/ },
          ],
        },
      },
    },
  },
  test: {
    globals: true,
    environment: "jsdom",
    setupFiles: "./src/test/setup.ts",
  },
});
