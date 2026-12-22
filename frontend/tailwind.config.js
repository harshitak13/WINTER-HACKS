/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        // Brand (contract 11.5)
        maroon: { DEFAULT: "#7A1F3D", dark: "#5C1630", light: "#9B2C52" },
        marigold: { DEFAULT: "#F2A541", dark: "#D98A1F", light: "#F8C987" },
        cream: { DEFAULT: "#FFF8EE", dark: "#F6EAD6" },
        // Warmth scale: <10 °C cold, 10-14 mild, >14 warm
        "warm-cold": "#3B82F6",
        "warm-mild": "#FACC15",
        "warm-hot": "#F97316",
        // Noise scale: <70 dB, 70-80, >80
        "noise-low": "#22C55E",
        "noise-mid": "#FACC15",
        "noise-high": "#EF4444",
        smoke: "#6B7280",
        bride: "#E11D48",
        groom: "#2563EB",
      },
      fontFamily: {
        // Headings. Body text stays on the system UI font; Devanagari and Telugu fall through to Noto.
        display: ["Poppins", "Noto Sans Devanagari", "Noto Sans Telugu", "system-ui", "sans-serif"],
        sans: ["system-ui", "-apple-system", "Segoe UI", "Roboto", "Noto Sans Devanagari", "Noto Sans Telugu", "sans-serif"],
        hindi: ["Noto Sans Devanagari", "system-ui", "sans-serif"],
        telugu: ["Noto Sans Telugu", "system-ui", "sans-serif"],
      },
      keyframes: {
        "pulse-ring": {
          "0%": { transform: "scale(0.9)", opacity: "0.9" },
          "70%": { transform: "scale(1.9)", opacity: "0" },
          "100%": { transform: "scale(1.9)", opacity: "0" },
        },
        // Something new arrived on screen: a banner, an alert, a late guest.
        enter: { from: { opacity: "0", transform: "translateY(-8px)" }, to: { opacity: "1", transform: "translateY(0)" } },
        // The answer to a tap: checked in, report sent.
        pop: { "0%": { opacity: "0", transform: "scale(0.94)" }, "60%": { transform: "scale(1.02)" }, "100%": { opacity: "1", transform: "scale(1)" } },
      },
      animation: {
        "pulse-ring": "pulse-ring 1.6s cubic-bezier(0.2, 0.6, 0.3, 1) infinite",
        enter: "enter 260ms cubic-bezier(0.2, 0.7, 0.3, 1) both",
        pop: "pop 240ms cubic-bezier(0.2, 0.7, 0.3, 1) both",
      },
    },
  },
  plugins: [],
};
