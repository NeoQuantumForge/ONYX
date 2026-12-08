/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        onyx: {
          bg: "#090d16",
          panel: "#0f1624",
          surface: "#151e30",
          elevated: "#1b2740",
          border: "#22304a",
          accent: "#22d3ee",
          blue: "#38bdf8",
          muted: "#64748b",
          status: {
            defined: "#94a3b8",
            starting: "#38bdf8",
            running: "#34d399",
            degraded: "#fbbf24",
            isolated: "#c084fc",
            failed: "#fb7185",
          },
        },
      },
      fontFamily: {
        sans: ["Inter", "system-ui", "-apple-system", "sans-serif"],
        mono: ["JetBrains Mono", "Fira Code", "ui-monospace", "SFMono-Regular", "monospace"],
      },
    },
  },
  plugins: [],
};
