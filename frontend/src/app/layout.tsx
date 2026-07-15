import "./globals.css";
import type { Metadata } from "next";
import { Inter, Space_Grotesk } from "next/font/google";
import { Providers } from "../components/layout/Providers";

// Body copy. Exposed as a CSS variable so Tailwind's font-sans resolves to it.
const inter = Inter({ subsets: ["latin"], weight: ["400", "500", "600"], variable: "--font-body" });

// Display face for headings, nav labels, buttons, card titles (font-display).
const spaceGrotesk = Space_Grotesk({
  subsets: ["latin"],
  weight: ["400", "500", "600", "700"],
  variable: "--font-display",
});

export const metadata: Metadata = {
  title: "StudioAI",
  description: "Professional short-form video generation from title and script.",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en">
      <body
        className={`${inter.variable} ${spaceGrotesk.variable} font-sans bg-background text-text-primary min-h-screen antialiased`}
      >
        <Providers>
          {children}
        </Providers>
      </body>
    </html>
  );
}
