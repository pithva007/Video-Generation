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
        // Broadcast "viewer grey" ground — ported from the Frame Engine design.
        background: "#17191C",
        "bg-alt": "#0E0F11", // ink
        surface: "#202329", // panel
        "surface-raised": "#282C33", // panel-2
        border: "#33373F", // line
        accent: {
          // The one green that means "go": primary actions only.
          DEFAULT: "#25D366",
          hover: "#3BE07A",
          dim: "#14532D",
          ink: "#07301A", // text color on green fills
        },
        text: {
          primary: "#E8E9EC",
          secondary: "#959BA5",
          muted: "#6B717B",
        },
        // SMPTE 75% colour bars — the palette's accent system.
        bar: {
          white: "#D9DCE1",
          yellow: "#E0C400",
          cyan: "#00BFC8",
          green: "#00B050",
          magenta: "#C4009B",
          red: "#D42A1E",
          blue: "#3D4FE6",
        },
        success: "#00B050",
        warning: "#E0C400",
        error: "#D42A1E",
      },
      fontFamily: {
        // Instrument Sans (body), Big Shoulders Display (condensed uppercase display),
        // Martian Mono (labels, metadata, timecode). Loaded as CSS vars in layout.tsx.
        sans: ["var(--font-body)", "system-ui", "-apple-system", "sans-serif"],
        display: ["var(--font-display)", "Arial Narrow", "Impact", "system-ui", "sans-serif"],
        mono: ["var(--font-mono)", "ui-monospace", "SF Mono", "Menlo", "monospace"],
      },
      borderRadius: {
        // Broadcast chrome is nearly square: 4px cards, 2px chips.
        chip: "2px",
        card: "4px",
      },
      boxShadow: {
        // Flat broadcast chrome — lifts are subtle and colorless.
        "card-hover": "0 14px 30px -18px rgba(0,0,0,.7)",
        "btn-glow": "0 8px 20px -10px rgba(37,211,102,.45)",
      },
      letterSpacing: {
        eyebrow: ".16em",
      },
    },
  },
  plugins: [],
}
