"use client";

import { useEffect, useState } from "react";
import { createClient } from "../lib/supabase-browser";

export default function DeleteAccountButton() {
  const [signedIn, setSignedIn] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState("");

  useEffect(() => {
    let active = true;
    createClient()
      .auth.getUser()
      .then(({ data }) => {
        if (active) setSignedIn(Boolean(data.user));
      })
      .catch(() => {
        if (active) setSignedIn(false);
      });
    return () => {
      active = false;
    };
  }, []);

  async function deleteAccount() {
    setLoading(true);
    setMessage("");
    try {
      const response = await fetch("/api/account/delete", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) {
        throw new Error(result.error || "Unable to delete this account.");
      }
      window.location.assign("/login");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Unable to delete this account.");
    } finally {
      setLoading(false);
    }
  }

  if (!signedIn) {
    return null;
  }

  return (
    <div className="mt-8 rounded-2xl border border-red-400/30 bg-red-400/10 p-5">
      <h2 className="text-xl font-black text-red-200">Delete account</h2>
      <p className="mt-2 text-sm text-slate-300">
        This permanently deletes your paper trade history and sign-in account.
      </p>
      {!confirming ? (
        <button
          type="button"
          className="mt-4 rounded-xl border border-red-300/40 px-5 py-3 font-bold text-red-200"
          onClick={() => setConfirming(true)}
        >
          Delete account
        </button>
      ) : (
        <div className="mt-4 flex flex-wrap gap-3">
          <button
            type="button"
            disabled={loading}
            className="rounded-xl bg-red-300 px-5 py-3 font-black text-slate-950 disabled:opacity-50"
            onClick={() => void deleteAccount()}
          >
            {loading ? "Deleting..." : "Confirm deletion"}
          </button>
          <button
            type="button"
            className="rounded-xl border border-white/10 px-5 py-3 font-bold"
            onClick={() => setConfirming(false)}
          >
            Cancel
          </button>
        </div>
      )}
      {message && (
        <p role="alert" className="mt-3 text-sm text-red-200">
          {message}
        </p>
      )}
    </div>
  );
}
