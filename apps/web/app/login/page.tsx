"use client";

import { useEffect, useState } from "react";
import { createClient } from "../../lib/supabase-browser";
import {
  getAuthErrorMessage,
  getAuthRedirectUrl,
  normalizeEmail,
} from "../../lib/auth-flow.mjs";

export default function LoginPage() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [passwordMode, setPasswordMode] = useState(false);
  const [message, setMessage] = useState("");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    const code = new URLSearchParams(window.location.search).get("auth_error")
      ?? new URLSearchParams(window.location.search).get("error");
    const friendlyMessage = getAuthErrorMessage(code);

    if (friendlyMessage) {
      setMessage(friendlyMessage);
    }
  }, []);

  async function signIn() {
    const normalizedEmail = normalizeEmail(email);

    if (!normalizedEmail) {
      setMessage("Enter your email address.");
      return;
    }

    setLoading(true);
    setMessage("");

    try {
      if (!passwordMode) {
        const statusResponse = await fetch("/api/auth/review-status", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ email: normalizedEmail }),
        });
        const status = await statusResponse.json().catch(() => ({ password: false }));
        if (status?.password) {
          setPasswordMode(true);
          setMessage("Enter the reviewer password to continue.");
          return;
        }
      }

      if (passwordMode) {
        if (!password) {
          setMessage("Enter the reviewer password.");
          return;
        }

        const response = await fetch("/api/auth/review-login", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ email: normalizedEmail, password }),
        });
        const result = await response.json().catch(() => ({}));
        if (!response.ok) {
          throw new Error(result.error || "Reviewer sign-in failed.");
        }
        window.location.assign("/dashboard");
        return;
      }

      const supabase = createClient();

      const { error } = await supabase.auth.signInWithOtp({
        email: normalizedEmail,
        options: {
          emailRedirectTo: getAuthRedirectUrl(
            "/auth/callback?next=/dashboard",
            window.location.origin,
          ),
          shouldCreateUser: false,
        },
      });

      if (error) {
        throw error;
      }

      setMessage("Magic link sent. Check your email.");
    } catch (error) {
      setMessage(
        error instanceof Error
          ? error.message
          : "Unable to send the magic link."
      );
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center bg-[#020617] px-6 text-white">
      <div className="w-full max-w-md rounded-3xl border border-white/10 bg-white/[0.04] p-8 shadow-2xl">
        <p className="text-xs font-bold tracking-[0.35em] text-cyan-300">
          CRYPTONINJA AI
        </p>

        <h1 className="mt-4 text-4xl font-black">Sign in</h1>

        <p className="mt-3 text-slate-400">
          Enter your email and we will send you a secure magic link.
        </p>

        <form
          onSubmit={(event) => {
            event.preventDefault();
            void signIn();
          }}
        >
        <label className="sr-only" htmlFor="login-email">Email address</label>
        <input
          id="login-email"
          className="mt-8 w-full rounded-xl border border-white/10 bg-black/30 px-4 py-3 text-white outline-none focus:border-cyan-300"
          type="email"
          autoComplete="email"
          required
          placeholder="you@example.com"
          value={email}
          onChange={(event) => {
            setEmail(event.target.value);
            setPasswordMode(false);
            setPassword("");
          }}
        />

        {passwordMode && (
          <>
            <label className="sr-only" htmlFor="login-password">Password</label>
            <input
              id="login-password"
              className="mt-4 w-full rounded-xl border border-white/10 bg-black/30 px-4 py-3 text-white outline-none focus:border-cyan-300"
              type="password"
              autoComplete="current-password"
              required
              placeholder="Reviewer password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
            />
          </>
        )}

        <button
          type="submit"
          disabled={loading || !email.trim() || (passwordMode && !password)}
          className="mt-4 w-full rounded-xl bg-cyan-300 px-4 py-3 font-black text-slate-950 disabled:opacity-50"
        >
          {loading ? "Please wait..." : passwordMode ? "Sign in" : "Continue"}
        </button>
        </form>

        {message && (
          <p role="status" aria-live="polite" className="mt-4 rounded-xl border border-white/10 bg-white/[0.04] p-3 text-sm text-slate-300">
            {message}
          </p>
        )}

        <p className="mt-6 text-center text-sm text-slate-400">
          <a
            href="/forgot-password"
            className="font-bold text-cyan-300"
          >
            Forgot password?
          </a>
        </p>
        <p className="mt-4 text-center text-sm text-slate-400">
          <a href="/privacy" className="font-bold text-cyan-300">Privacy</a>
          {" · "}
          <a href="/support" className="font-bold text-cyan-300">Support</a>
        </p>
      </div>
    </main>
  );
}
