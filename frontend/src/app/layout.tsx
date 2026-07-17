import "./globals.css";
import type { Metadata } from "next";
import { Big_Shoulders_Display, Instrument_Sans, Martian_Mono } from "next/font/google";
import { Providers } from "../components/layout/Providers";

// Body copy. Exposed as a CSS variable so Tailwind's font-sans resolves to it.
const instrumentSans = Instrument_Sans({
  subsets: ["latin"],
  weight: ["400", "500", "600"],
  variable: "--font-body",
});

// Condensed uppercase display face — headings, nav wordmark, buttons.
const bigShoulders = Big_Shoulders_Display({
  subsets: ["latin"],
  weight: ["400", "600", "800", "900"],
  variable: "--font-display",
});

// Mono for eyebrows, metadata, timecode, table headers.
const martianMono = Martian_Mono({
  subsets: ["latin"],
  weight: ["300", "400", "600"],
  variable: "--font-mono",
});

export const metadata: Metadata = {
  title: "StudioAI — AI Video Production",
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
        className={`${instrumentSans.variable} ${bigShoulders.variable} ${martianMono.variable} font-sans bg-background text-text-primary min-h-screen antialiased`}
      >
        <Providers>
          {children}
        </Providers>
      </body>
    </html>
  );
}
