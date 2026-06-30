import "./globals.css";
import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "AuraVideo AI | Professional Video Synthesis Dashboard",
  description: "Generate professional short-form videos with custom audio narration, subtitles, and music overlays from a title and script.",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en">
      <head>
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link rel="preconnect" href="https://fonts.gstatic.com" crossOrigin="anonymous" />
        <link href="https://fonts.googleapis.com/css2?family=Outfit:wght@300;400;600;700&display=swap" rel="stylesheet" />
      </head>
      <body style={{ fontFamily: "'Outfit', sans-serif" }}>
        {children}
      </body>
    </html>
  );
}
