"use client";

import Link from "next/link";
import { useState } from "react";
import AppShell from "@/components/AppShell";
import { apiFetch } from "@/lib/api";

export default function ForgotPasswordPage() {
  const [identifier, setIdentifier] = useState("");
  const [step, setStep] = useState("request"); // request | verify | done
  const [code, setCode] = useState("");
  const [p1, setP1] = useState("");
  const [p2, setP2] = useState("");
  const [warning, setWarning] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  async function handleRequestCode(e) {
    e.preventDefault();
    setError("");
    setWarning("");
    setSubmitting(true);
    try {
      const res = await apiFetch("/api/auth/forgot-password/", {
        method: "POST",
        body: JSON.stringify({ identifier: identifier.trim(), email: identifier.trim() }),
      });
      if (!res.ok) {
        setError(res.data?.error || "Could not process reset request.");
        return;
      }
      if (res.data?.delivery_warning) {
        setWarning(res.data.delivery_warning);
      }
      setStep("verify");
    } catch {
      setError("Network error.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleVerifyAndReset(e) {
    e.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      const res = await apiFetch("/api/auth/reset-password-otp/", {
        method: "POST",
        body: JSON.stringify({
          identifier: identifier.trim(),
          code: code.trim(),
          new_password1: p1,
          new_password2: p2,
        }),
      });
      if (!res.ok) {
        const firstFieldErr = Object.values(res.data?.errors || {})?.[0]?.[0];
        setError(firstFieldErr || res.data?.error || "Could not verify code or reset password.");
        return;
      }
      setStep("done");
    } catch {
      setError("Network error.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <AppShell title={step === "done" ? "Password updated" : "Verify & Reset Password"}>
      <section className="auth-wrap">
        <div className="card">
          {step === "done" ? (
            <>
              <p className="eyebrow">PASSWORD RESET COMPLETE</p>
              <h2 className="card-title" style={{ fontSize: "24px" }}>
                Your password has been updated
              </h2>
              <p className="label-muted" style={{ margin: "0.45rem 0 1.25rem" }}>
                Your account was verified and your password is updated. Sign in with your new password below.
              </p>
              <Link href="/login" className="btn btn-primary btn-block">
                Sign In Now
              </Link>
            </>
          ) : step === "verify" ? (
            <>
              <p className="eyebrow">STEP 2 &bull; VERIFY CODE &amp; RESET</p>
              <h2 className="card-title" style={{ fontSize: "24px" }}>
                Enter verification code
              </h2>
              <p className="label-muted" style={{ margin: "0.45rem 0 1rem" }}>
                If an account exists for <strong>{identifier}</strong>, we sent a <strong>6-digit verification code</strong>{" "}
                (valid 15 min) and a reset link to your email / SMS.
              </p>

              {warning ? (
                <div className="alert-inline" role="alert" style={{ marginBottom: "1rem" }}>
                  {warning}
                </div>
              ) : null}

              {error ? (
                <div className="alert-inline" role="alert" style={{ marginBottom: "1rem" }}>
                  {error}
                </div>
              ) : null}

              <form onSubmit={handleVerifyAndReset} className="form-grid" noValidate>
                <div>
                  <label htmlFor="fp-otp">6-Digit Verification Code</label>
                  <input
                    id="fp-otp"
                    type="text"
                    inputMode="numeric"
                    maxLength={6}
                    placeholder="e.g. 482910"
                    value={code}
                    onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
                    required
                  />
                </div>
                <div>
                  <label htmlFor="fp-p1">New Password</label>
                  <input
                    id="fp-p1"
                    type="password"
                    autoComplete="new-password"
                    placeholder="Create a strong password"
                    value={p1}
                    onChange={(e) => setP1(e.target.value)}
                    required
                  />
                </div>
                <div>
                  <label htmlFor="fp-p2">Confirm New Password</label>
                  <input
                    id="fp-p2"
                    type="password"
                    autoComplete="new-password"
                    placeholder="Repeat new password"
                    value={p2}
                    onChange={(e) => setP2(e.target.value)}
                    required
                  />
                </div>
                <button type="submit" className="btn btn-primary btn-block" disabled={submitting || code.trim().length !== 6}>
                  {submitting ? "Verifying & Resetting..." : "Verify Code & Reset Password"}
                </button>
              </form>

              <div style={{ marginTop: "1rem", display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: "0.5rem" }}>
                <button type="button" className="btn btn-secondary btn-sm" onClick={() => setStep("request")}>
                  &larr; Change Email / Number
                </button>
                <Link href="/login" className="label-muted" style={{ fontSize: "13px" }}>
                  Back to Sign In
                </Link>
              </div>
            </>
          ) : (
            <>
              <p className="eyebrow">ACCOUNT RECOVERY</p>
              <h2 className="card-title" style={{ fontSize: "24px" }}>
                Forgot your password?
              </h2>
              <p className="label-muted" style={{ margin: "0.35rem 0 1.25rem" }}>
                Enter your registered email address or mobile number. We&apos;ll send a 6-digit verification code so you
                can verify and reset your password.
              </p>

              {error ? (
                <div className="alert-inline" role="alert" style={{ marginBottom: "1rem" }}>
                  {error}
                </div>
              ) : null}

              <form onSubmit={handleRequestCode} className="form-grid" noValidate>
                <div>
                  <label htmlFor="fp-email">Registered Email or Phone Number</label>
                  <input
                    id="fp-email"
                    type="text"
                    placeholder="you@gmail.com or +91 98765 43210"
                    value={identifier}
                    onChange={(e) => setIdentifier(e.target.value)}
                    required
                  />
                </div>
                <button type="submit" className="btn btn-primary btn-block" disabled={submitting || !identifier.trim()}>
                  {submitting ? "Sending Verification Code..." : "Send Verification Code"}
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
