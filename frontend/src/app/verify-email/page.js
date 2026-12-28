"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import AppShell from "@/components/AppShell";
import { useAuth } from "@/components/AuthContext";
import { apiFetch } from "@/lib/api";

function VerifyEmailInner() {
  const router = useRouter();
  const { user, loading, refresh } = useAuth();
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [statusMsg, setStatusMsg] = useState("");
  const [verifying, setVerifying] = useState(false);
  const [sending, setSending] = useState(false);

  const [nextPath] = useState(() => {
    if (typeof window === "undefined") return "";
    return new URLSearchParams(window.location.search).get("next") || "";
  });
  const [deliveryWarn, setDeliveryWarn] = useState(() => {
    if (typeof window === "undefined") return "";
    return (
      new URLSearchParams(window.location.search).get("warn") ||
      window.sessionStorage.getItem("bb_email_warn") ||
      ""
    );
  });

  useEffect(() => {
    if (!loading && user?.is_email_verified) {
      const dest = nextPath && nextPath.startsWith("/") && !nextPath.startsWith("//") ? nextPath : "/";
      router.replace(dest);
    }
  }, [loading, user, nextPath, router]);

  async function handleVerify(e) {
    e.preventDefault();
    setError("");
    setStatusMsg("");
    setVerifying(true);
    try {
      const res = await apiFetch("/api/auth/verify-email-otp/", {
        method: "POST",
        body: JSON.stringify({ code: code.trim() }),
      });
      if (!res.ok) {
        setError(res.data?.errors?.code?.[0] || res.data?.error || "Verification failed.");
        return;
      }
      await refresh();
      if (typeof window !== "undefined") {
        window.sessionStorage.removeItem("bb_email_warn");
      }
      const fallback = nextPath && nextPath.startsWith("/") && !nextPath.startsWith("//")
        ? nextPath
        : res.data?.next || "/choose-role";
      router.replace(fallback);
    } catch (_err) {
      setError("Network error while verifying email code.");
    } finally {
      setVerifying(false);
    }
  }

  async function handleResend() {
    setError("");
    setStatusMsg("");
    setSending(true);
    try {
      const res = await apiFetch("/api/auth/send-email-otp/", {
        method: "POST",
        body: JSON.stringify({}),
      });
      if (!res.ok) {
        setError(res.data?.error || "Could not send a new verification code.");
        return;
      }
      setStatusMsg(res.data?.delivery_warning ? "" : res.data?.message || "A fresh 6-digit verification code has been sent to your email.");
      if (res.data?.delivery_warning) {
        setError(res.data.delivery_warning);
        setDeliveryWarn(res.data.delivery_warning);
        if (typeof window !== "undefined") {
          window.sessionStorage.setItem("bb_email_warn", res.data.delivery_warning);
        }
      } else {
        setDeliveryWarn("");
        if (typeof window !== "undefined") {
          window.sessionStorage.removeItem("bb_email_warn");
        }
      }
    } catch (_err) {
      setError("Network error while requesting a new code.");
    } finally {
      setSending(false);
    }
  }

  if (loading || !user) {
    return (
      <AppShell title="Verify Email Address" greeting="Account security">
        <div className="state-box">Checking your session...</div>
      </AppShell>
    );
  }

  return (
    <AppShell title="Verify Email Address" greeting="Email ownership check">
      <section className="auth-wrap">
        <div className="card">
          <p className="eyebrow">REAL EMAIL VERIFICATION</p>
          <h2 className="card-title" style={{ fontSize: "24px" }}>
            Enter your 6-digit verification code
          </h2>
          <p className="label-muted" style={{ margin: "0.4rem 0 1.2rem" }}>
            We sent a 6-digit OTP to <strong>{user.email}</strong>. Enter it below to prove inbox access before
            publishing materials or registering protected construction sites.
          </p>

          {error || deliveryWarn ? (
            <div className="alert-inline" role="alert" style={{ marginBottom: "1rem" }}>
              {error || deliveryWarn}
            </div>
          ) : null}

          {statusMsg ? (
            <div
              className="inner-block"
              role="status"
              style={{
                marginBottom: "1rem",
                background: "#edf7ed",
                border: "1px solid var(--green)",
                color: "var(--green)",
              }}
            >
              {statusMsg}
            </div>
          ) : null}

          <form onSubmit={handleVerify} className="form-grid" noValidate>
            <div>
              <label htmlFor="otp-code">6-Digit Verification Code</label>
              <input
                id="otp-code"
                type="text"
                inputMode="numeric"
                maxLength={6}
                placeholder="e.g. 482910"
                value={code}
                onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
                required
              />
            </div>

            <button type="submit" className="btn btn-primary btn-block" disabled={verifying || code.trim().length !== 6}>
              {verifying ? "Verifying..." : "Verify Email & Continue"}
            </button>
          </form>

          <div
            style={{
              marginTop: "1rem",
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              gap: "0.5rem",
              flexWrap: "wrap",
            }}
          >
            <button type="button" className="btn btn-secondary btn-sm" onClick={handleResend} disabled={sending}>
              {sending ? "Sending..." : "Resend Verification Code"}
            </button>
            <Link href="/choose-role" className="label-muted" style={{ fontSize: "13px" }}>
              Continue later (Browse only) &rarr;
            </Link>
          </div>
        </div>
      </section>
    </AppShell>
  );
}

export default function VerifyEmailPage() {
  return (
    <Suspense
      fallback={
        <AppShell title="Verify Email Address" greeting="Account security">
          <div className="state-box">Loading verification...</div>
        </AppShell>
      }
    >
      <VerifyEmailInner />
    </Suspense>
  );
}
