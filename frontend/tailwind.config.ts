import type { Config } from "tailwindcss";

export default {
  content: ["./app/**/*.{ts,tsx}"],
  theme: {
    extend: {
      boxShadow: {
        glow: "0 0 0 1px rgba(255,255,255,0.08), 0 10px 35px rgba(0,0,0,0.35)",
      },
    },
  },
  plugins: [],
} satisfies Config;

