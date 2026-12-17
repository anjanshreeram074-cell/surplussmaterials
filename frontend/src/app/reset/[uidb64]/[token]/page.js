"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import AppShell from "@/components/AppShell";
import { apiFetch } from "@/lib/api";

export default function ResetPasswordConfirmPage() {
  const params = useParams();
  const [p1, setP1] = useState("");
  const [p2, setP2] = useState("");
  const [done, setDone] = useState(false);
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e) {
    e.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      const res = await apiFetch("/api/auth/reset-password/", {
        method: "POST",
        body: JSON.stringify({
          uidb64: params.uidb64,
          token: params.token,
          new_password1: p1,
          new_password2: p2,
        }),
      });
      if (!res.ok) {
        const firstFieldErr = Object.values(res.data?.errors || {})?.[0]?.[0];
        setError(firstFieldErr || res.data?.error || "Could not update password.");
        return;
      }
      setDone(true);
    } catch (_err) {
      setError("Network error.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <AppShell title={done ? "Password updated" : "Set new password"}>
      <section className="auth-wrap">
        <div className="card">
          {done ? (
            <>
              <p className="eyebrow">RECOVERY COMPLETE</p>
              <h2 className="card-title" style={{ fontSize: "24px" }}>
                Your password has been reset
              </h2>
              <p className="label-muted" style={{ margin: "0.45rem 0 1.25rem" }}>
                You can now sign in to BuildBack using your new password.
              </p>
              <Link href="/login" className="btn btn-primary btn-block">
                Sign In Now
              </Link>
            </>
          ) : (
            <>
              <p className="eyebrow">CHOOSE A STRONG PASSWORD</p>
              <h2 className="card-title" style={{ fontSize: "24px" }}>
                Create a new password
              </h2>
              <p className="label-muted" style={{ margin: "0.35rem 0 1.25rem" }}>
                Enter your new password twice to complete account recovery.
              </p>

              {error && (
                <div className="alert-inline" role="alert" style={{ marginBottom: "1rem" }}>
                  {error}
                </div>
              )}

              <form onSubmit={handleSubmit} className="form-grid" noValidate>
                <div>
                  <label htmlFor="rp-1">New Password</label>
                  <input id="rp-1" type="password" value={p1} onChange={(e) => setP1(e.target.value)} required />
                </div>
                <div>
                  <label htmlFor="rp-2">Confirm New Password</label>
                  <input id="rp-2" type="password" value={p2} onChange={(e) => setP2(e.target.value)} required />
                </div>
                <button type="submit" className="btn btn-primary btn-block" disabled={submitting}>
                  {submitting ? "Updating..." : "Update Password"}
                </button>
              </form>
            </>
          )}
        </div>
      </section>
    </AppShell>
  );
}
