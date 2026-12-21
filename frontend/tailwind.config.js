export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: "var(--color-ink)",
        panel: "var(--color-panel)",
        line: "var(--color-line)",
        text: "var(--color-text)",
        muted: "var(--color-muted)",
        mint: "var(--color-mint)",
        amber: "var(--color-amber)",
        flare: "var(--color-flare)",
        cyan: "var(--color-cyan)",
      },
      fontFamily: {
        heading: ['"Bricolage Grotesque"', "sans-serif"],
        mono: ['"JetBrains Mono"', "monospace"],
      },
      borderRadius: {
        card: "var(--radius-card)",
      },
    },
  },
  plugins: [],
};