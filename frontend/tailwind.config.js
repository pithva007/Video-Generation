/** @type {import('tailwindcss').Config} */
module.exports = {
  content: [
    "./src/pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        // Warm-dark editorial palette carried over from the marketing site.
        background: "#0e0d0b",
        "bg-alt": "#141310",
        surface: "#18160f",
        "surface-raised": "#201d14",
        border: "#28251e",
        accent: {
          DEFAULT: "#c9a869",
          hover: "#dcbb84",
          dim: "#5a4c2f",
        },
        text: {
          primary: "#f4f1e8",
          secondary: "#8c8779",
          muted: "#5c584c",
        },
        success: "#10B981",
        warning: "#F59E0B",
        error: "#EF4444",
      },
      fontFamily: {
        // Space Grotesk (display) for headings/nav/buttons/card titles; Inter for body.
        // Loaded as CSS vars in layout.tsx. Never mix — display face never used for paragraph copy.
        sans: ["var(--font-body)", "Inter", "system-ui", "sans-serif"],
        display: ["var(--font-display)", "Space Grotesk", "system-ui", "sans-serif"],
      },
      borderRadius: {
        // Spec radii: 7px nav chips, 12px cards, 999px pills (rounded-full is built in).
        chip: "7px",
        card: "12px",
      },
      boxShadow: {
        // Card hover: deep drop + soft accent-tinted glow.
        "card-hover":
          "0 24px 50px -20px rgba(0,0,0,.6), 0 0 40px -18px rgba(201,168,105,.35)",
        // Button hover: gold glow lift.
        "btn-glow": "0 8px 24px -8px rgba(201,168,105,.5)",
      },
    },
  },
  plugins: [],
}
