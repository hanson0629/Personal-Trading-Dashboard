import type { Metadata } from "next";
import { IBM_Plex_Sans, JetBrains_Mono } from "next/font/google";
import "./globals.css";
import { TerminalProvider } from "@/components/TerminalContext";
import { AppShell } from "@/components/AppShell";

const ibmPlexSans = IBM_Plex_Sans({
  subsets: ["latin"],
  weight: ["400", "500", "600", "700"],
  variable: "--font-sans",
  display: "swap",
});

const jetBrainsMono = JetBrains_Mono({
  subsets: ["latin"],
  weight: ["400", "500", "600"],
  variable: "--font-mono",
  display: "swap",
});

export const metadata: Metadata = {
  title: "Meridian Terminal — Personal Multi-Market Trading & Quant Dashboard",
  description:
    "Track multi-currency portfolio P&L across US Stocks, HKEX Equities, and Crypto with real-time quotes, TradingView charts, quantitative Buy/Hold/Sell models, bullish opportunity discovery, and condensed market briefings.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${ibmPlexSans.variable} ${jetBrainsMono.variable}`} data-theme="dark">
      <body>
        <TerminalProvider>
          <AppShell>{children}</AppShell>
        </TerminalProvider>
      </body>
    </html>
  );
}
