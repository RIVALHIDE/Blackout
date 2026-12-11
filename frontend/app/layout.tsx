import "@fontsource/space-grotesk/latin-700.css";
import "@fontsource/ibm-plex-sans/latin-400.css";
import "@fontsource/ibm-plex-sans/latin-600.css";
import "@fontsource/ibm-plex-mono/latin-400.css";
import "@fontsource/ibm-plex-mono/latin-500.css";
import "@fontsource/ibm-plex-mono/latin-700.css";
import type { Metadata } from "next";
import "./globals.css";
import { ThemePreference } from "../components/workspace-theme";

export const metadata: Metadata = {
  title: "Blackout Shield",
  description: "A privacy assessment and anonymization workstation.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en"><body><ThemePreference />{children}</body></html>;
}
