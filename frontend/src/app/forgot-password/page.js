"use client";

import Link from "next/link";
import { useState } from "react";
import AppShell from "@/components/AppShell";
import { apiFetch } from "@/lib/api";

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e) {
    e.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      const res = await apiFetch("/api/auth/forgot-password/", {
        method: "POST",
        body: JSON.stringify({ email }),
      });
      if (!res.ok) {
        setError(res.data?.error || "Could not process reset request.");
        return;
      }
      setSent(true);
    } catch (_err) {
      setError("Network error.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <AppShell title={sent ? "Check your email" : "Reset password"}>
      <section className="auth-wrap">
        <div className="card">
          {sent ? (
            <>
              <p className="eyebrow">RESET LINK SENT</p>
              <h2 className="card-title" style={{ fontSize: "24px" }}>
                Check your inbox
              </h2>
              <p className="label-muted" style={{ margin: "0.45rem 0 1.25rem" }}>
                If an account exists for that email address, we have sent a password reset link. The link expires in 1 hour.
              </p>
              <div className="inner-block" style={{ marginBottom: "1.25rem" }}>
                <p className="label-muted" style={{ margin: 0 }}>
                  Didn&apos;t see it right away? Check your Spam or Promotions folder, or retry after verifying email
                  delivery settings.
                </p>
              </div>
              <Link href="/login" className="btn btn-primary btn-block">
                Return to Sign In
              </Link>
            </>
          ) : (
            <>
              <p className="eyebrow">ACCOUNT RECOVERY</p>
              <h2 className="card-title" style={{ fontSize: "24px" }}>
                Forgot your password?
              </h2>
              <p className="label-muted" style={{ margin: "0.35rem 0 1.25rem" }}>
                Enter the email address registered with your BuildBack account and we will send you a 1-hour reset link.
              </p>

              {error && (
                <div className="alert-inline" role="alert" style={{ marginBottom: "1rem" }}>
                  {error}
                </div>
              )}

              <form onSubmit={handleSubmit} className="form-grid" noValidate>
                <div>
                  <label htmlFor="fp-email">Email Address</label>
                  <input
                    id="fp-email"
                    type="email"
                    placeholder="you@example.com"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    required
                  />
                </div>
                <button type="submit" className="btn btn-primary btn-block" disabled={submitting}>
                  {submitting ? "Sending..." : "Send Reset Link"}
                </button>
              </form>

              <p className="label-muted" style={{ margin: "1.15rem 0 0", textAlign: "center" }}>
                Remembered your password?{" "}
                <Link href="/login" style={{ color: "var(--text)", fontWeight: 500 }}>
                  Back to Sign In
                </Link>
              </p>
            </>
          )}
        </div>
      </section>
    </AppShell>
  );
}
