import type { Metadata } from "next";
import Link from "next/link";

export const metadata: Metadata = {
  title: "Privacy | CryptoNinja Paper Beta",
  description:
    "Privacy notice for the CryptoNinja paper-trading beta operated by Silver Lady Holdings Limited.",
};

export default function PrivacyPage() {
  return (
    <main className="min-h-screen bg-[#020617] px-6 py-12 text-white">
      <article className="mx-auto max-w-3xl">
        <p className="text-xs font-bold tracking-[0.35em] text-cyan-300">
          CRYPTONINJA AI
        </p>
        <h1 className="mt-4 text-4xl font-black">Privacy notice</h1>
        <p className="mt-4 text-slate-300">
          This paper-trading beta is operated by Silver Lady Holdings Limited,
          Church View, Newton Arlosh, Wigton, CA7 5ET, UK. Contact:{" "}
          <a className="font-bold text-cyan-300" href="mailto:stuartdargue@msn.com">
            stuartdargue@msn.com
          </a>
          .
        </p>

        <section className="mt-10 space-y-4 text-slate-300">
          <h2 className="text-2xl font-black text-white">What we collect</h2>
          <p>
            We collect the email address you use to sign in, your account ID, and
            your paper trade history. Paper trades are simulated. The beta does
            not take real money, exchange keys, or live orders.
          </p>
        </section>

        <section className="mt-10 space-y-4 text-slate-300">
          <h2 className="text-2xl font-black text-white">How we use it</h2>
          <p>
            We use this data to sign you in, keep your paper account, and show
            your simulated trade history. We do not track you for advertising,
            and we do not sell your data.
          </p>
        </section>

        <section className="mt-10 space-y-4 text-slate-300">
          <h2 className="text-2xl font-black text-white">Processors</h2>
          <p>
            Supabase provides authentication and the paper ledger. Vercel hosts
            this web app. They process data only to run the paper-trading beta.
          </p>
        </section>

        <section className="mt-10 space-y-4 text-slate-300">
          <h2 className="text-2xl font-black text-white">Deletion</h2>
          <p>
            Signed-in users can delete their account from the Account page. That
            removes the paper ledger and the auth user. You can also ask for
            deletion by emailing{" "}
            <a className="font-bold text-cyan-300" href="mailto:stuartdargue@msn.com">
              stuartdargue@msn.com
            </a>
            .
          </p>
        </section>

        <p className="mt-12 text-sm text-slate-400">
          <Link href="/support" className="font-bold text-cyan-300">
            Support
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
