import type { Metadata } from "next";
import Link from "next/link";

export const metadata: Metadata = {
  title: "Support | CryptoNinja Paper Beta",
  description:
    "Support for the CryptoNinja paper-trading beta operated by Silver Lady Holdings Limited.",
};

export default function SupportPage() {
  return (
    <main className="min-h-screen bg-[#020617] px-6 py-12 text-white">
      <article className="mx-auto max-w-3xl">
        <p className="text-xs font-bold tracking-[0.35em] text-cyan-300">
          CRYPTONINJA AI
        </p>
        <h1 className="mt-4 text-4xl font-black">Support</h1>
        <p className="mt-4 text-slate-300">
          CryptoNinja is a paper-trading beta. It uses a £10 virtual bankroll.
          There is no real money, no exchange connection, and no billing.
        </p>

        <section className="mt-10 space-y-4 text-slate-300">
          <h2 className="text-2xl font-black text-white">Contact</h2>
          <p>
            Silver Lady Holdings Limited
            <br />
            Church View, Newton Arlosh, Wigton, CA7 5ET, UK
            <br />
            Email:{" "}
            <a className="font-bold text-cyan-300" href="mailto:stuartdargue@msn.com">
              stuartdargue@msn.com
            </a>
          </p>
        </section>

        <section className="mt-10 space-y-4 text-slate-300">
          <h2 className="text-2xl font-black text-white">Account help</h2>
          <p>
            Sign in with the magic link sent to your email. If you are signed
            in, open Account to review the paper-only status or delete the
            account. Deletion removes the paper trade history and the auth user.
          </p>
        </section>

        <p className="mt-12 text-sm text-slate-400">
          <Link href="/privacy" className="font-bold text-cyan-300">
            Privacy
          </Link>
          {" · "}
          <Link href="/login" className="font-bold text-cyan-300">
            Sign in
          </Link>
          {" · "}
          <Link href="/" className="font-bold text-cyan-300">
            Home
          </Link>
        </p>
      </article>
    </main>
  );
}
