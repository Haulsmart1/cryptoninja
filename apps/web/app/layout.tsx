import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "CryptoNinja AI",
  description: "Paper-only crypto simulator with a £10 virtual bankroll. Billing and exchange trading are disabled."
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
