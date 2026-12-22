import type { Metadata } from "next";
import localFont from "next/font/local";
import "./globals.css";
import { Water } from "@/components/Water";
import { AuthProvider } from "@/lib/AuthContext";

const newsreader = localFont({
  variable: "--font-newsreader",
  src: [
    { path: "./fonts/newsreader-roman.woff2", weight: "300 600", style: "normal" },
    { path: "./fonts/newsreader-italic.woff2", weight: "300 600", style: "italic" },
  ],
});

const plexMono = localFont({
  variable: "--font-plex-mono",
  src: [
    { path: "./fonts/plex-mono-400.woff2", weight: "400" },
    { path: "./fonts/plex-mono-500.woff2", weight: "500" },
  ],
});

export const metadata: Metadata = {
  title: "SongBox: turn your recording into a karaoke track",
  description:
    "Upload a song you made. SongBox takes the vocals out, times every word, and scores your singing.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    // Browser extensions add their own attributes to these two tags before React starts, which
    // React would otherwise report as an error. This covers the tags only, not what is inside.
    <html
      lang="en"
      className={`${newsreader.variable} ${plexMono.variable}`}
      suppressHydrationWarning
    >
      <body suppressHydrationWarning>
        <Water />
        <a className="skip" href="#main">
          Skip to content
        </a>
        <AuthProvider>{children}</AuthProvider>
      </body>
    </html>
  );
}
