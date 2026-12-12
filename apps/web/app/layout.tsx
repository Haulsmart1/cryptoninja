import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = { icons: { icon: '/crypto-ninja-32.png', apple: '/crypto-ninja-180.png' }, manifest: '/manifest.webmanifest',
  title: "CryptoNinja AI",
  description: "AI-powered crypto trading platform with subscriptions and paper trading."
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
