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

  const [mode] = useState(() => {
    if (typeof window === "undefined") return "account";
    return new URLSearchParams(window.location.search).get("mode") || "account";
  });
  const [nextPath] = useState(() => {
    if (typeof window === "undefined") return "";
    return new URLSearchParams(window.location.search).get("next") || "";
  });
  const safeNext = nextPath && nextPath.startsWith("/") && !nextPath.startsWith("//") ? nextPath : "/";

  // Login 2FA state
  const [loginInfo] = useState(() => {
    if (typeof window === "undefined") return {};
    try {
      const raw = window.sessionStorage.getItem("bb_login_challenge");
      return raw ? JSON.parse(raw) : {};
    } catch {
      return {};
    }
  });
  const [loginCode, setLoginCode] = useState("");
  const [loginError, setLoginError] = useState(() => loginInfo.delivery_warning || "");
  const [loginMsg, setLoginMsg] = useState("");
  const [loginBusy, setLoginBusy] = useState(false);

  // Email verification state
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [statusMsg, setStatusMsg] = useState("");
  const [verifying, setVerifying] = useState(false);
  const [sending, setSending] = useState(false);
  const [deliveryWarn, setDeliveryWarn] = useState(() => {
    if (typeof window === "undefined") return "";
    return (
      new URLSearchParams(window.location.search).get("warn") ||
      window.sessionStorage.getItem("bb_email_warn") ||
      ""
    );
  });

  // Phone verification state
  const [phoneCode, setPhoneCode] = useState("");
  const [phoneError, setPhoneError] = useState("");
  const [phoneMsg, setPhoneMsg] = useState("");
  const [phoneVerifying, setPhoneVerifying] = useState(false);
  const [phoneSending, setPhoneSending] = useState(false);

  useEffect(() => {
    if (mode !== "login" && !loading && user?.is_email_verified && user?.is_phone_verified) {
      const dest = nextPath ? safeNext : "/";
      router.replace(dest);
    }
  }, [mode, loading, user, nextPath, safeNext, router]);

  async function handleVerifyLoginOtp(e) {
    e.preventDefault();
    setLoginError("");
    setLoginMsg("");
    setLoginBusy(true);
    try {
      const res = await apiFetch("/api/auth/verify-login-otp/", {
        method: "POST",
        body: JSON.stringify({ code: loginCode.trim() }),
      });
      if (!res.ok) {
        setLoginError(res.data?.error || "Invalid login verification code.");
        return;
      }
      if (typeof window !== "undefined") {
        window.sessionStorage.removeItem("bb_login_challenge");
      }
      await refresh();
      router.replace(safeNext);
    } catch {
      setLoginError("Network error while verifying login code.");
    } finally {
      setLoginBusy(false);
    }
  }

  async function handleResendLoginOtp() {
    setLoginError("");
    setLoginMsg("");
    setLoginBusy(true);
    try {
      const res = await apiFetch("/api/auth/resend-login-otp/", {
        method: "POST",
        body: JSON.stringify({}),
      });
      if (!res.ok) {
        setLoginError(res.data?.error || "Could not resend login code.");
        return;
      }
      if (res.data?.delivery_warning) {
        setLoginError(res.data.delivery_warning);
      } else {
        setLoginMsg(res.data?.message || "Login verification code sent.");
      }
    } catch {
      setLoginError("Network error while resending login code.");
    } finally {
      setLoginBusy(false);
    }
  }

  async function handleVerifyEmail(e) {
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
      if (typeof window !== "undefined") {
        window.sessionStorage.removeItem("bb_email_warn");
      }
      setDeliveryWarn("");
      setStatusMsg("Email address verified successfully.");
      await refresh();
      if (res.data?.user?.is_phone_verified) {
        const fallback = nextPath ? safeNext : res.data?.next || "/choose-role";
        router.replace(fallback);
      }
    } catch {
      setError("Network error while verifying email code.");
    } finally {
      setVerifying(false);
    }
  }

  async function handleResendEmail() {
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
        setStatusMsg(res.data?.message || "A fresh 6-digit verification code has been sent to your email.");
      }
    } catch {
      setError("Network error while requesting a new code.");
    } finally {
      setSending(false);
    }
  }

  async function handleSendPhoneOtp() {
    setPhoneError("");
    setPhoneMsg("");
    setPhoneSending(true);
    try {
      const res = await apiFetch("/api/auth/send-phone-otp/", {
        method: "POST",
        body: JSON.stringify({}),
      });
      if (!res.ok) {
        setPhoneError(res.data?.error || "Could not send SMS code.");
        return;
      }
      if (res.data?.delivery_warning) {
        setPhoneError(res.data.delivery_warning);
      } else {
        setPhoneMsg(res.data?.message || "6-digit SMS code sent to your mobile number.");
      }
    } catch {
      setPhoneError("Network error while sending SMS code.");
    } finally {
      setPhoneSending(false);
    }
  }

  async function handleVerifyPhone(e) {
    e.preventDefault();
    setPhoneError("");
    setPhoneMsg("");
    setPhoneVerifying(true);
    try {
      const res = await apiFetch("/api/auth/verify-phone-otp/", {
        method: "POST",
        body: JSON.stringify({ code: phoneCode.trim() }),
      });
      if (!res.ok) {
        setPhoneError(res.data?.error || "Mobile verification failed.");
        return;
      }
      setPhoneMsg("Mobile number verified successfully.");
      await refresh();
      if (res.data?.user?.is_email_verified) {
        const fallback = nextPath ? safeNext : "/choose-role";
        router.replace(fallback);
      }
    } catch {
      setPhoneError("Network error while verifying mobile code.");
    } finally {
      setPhoneVerifying(false);
    }
  }

  if (mode === "login") {
    return (
      <AppShell title="Verify Sign-In" greeting="Two-step login check">
        <section className="auth-wrap">
          <div className="card">
            <p className="eyebrow">LOGIN VERIFICATION</p>
            <h2 className="card-title" style={{ fontSize: "24px" }}>
              Enter your 6-digit sign-in code
            </h2>
            <p className="label-muted" style={{ margin: "0.4rem 0 1.2rem" }}>
              We sent a 6-digit login verification OTP to{" "}
              <strong>{loginInfo.masked_email || "your registered email"}</strong>
              {loginInfo.masked_phone ? ` and SMS to ${loginInfo.masked_phone} (when active)` : ""}.
            </p>

            {loginError ? (
              <div className="alert-inline" role="alert" style={{ marginBottom: "1rem" }}>
                {loginError}
              </div>
            ) : null}
            {loginMsg ? (
              <div
                className="inner-block"
                role="status"
                style={{ marginBottom: "1rem", background: "#edf7ed", border: "1px solid var(--green)", color: "var(--green)" }}
              >
                {loginMsg}
              </div>
            ) : null}

            <form onSubmit={handleVerifyLoginOtp} className="form-grid" noValidate>
              <div>
                <label htmlFor="login-otp-code">6-Digit Login Verification Code</label>
                <input
                  id="login-otp-code"
                  type="text"
                  inputMode="numeric"
                  maxLength={6}
                  placeholder="e.g. 482910"
                  value={loginCode}
                  onChange={(e) => setLoginCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
                  required
                />
              </div>
              <button type="submit" className="btn btn-primary btn-block" disabled={loginBusy || loginCode.trim().length !== 6}>
                {loginBusy ? "Verifying..." : "Verify & Sign In"}
              </button>
            </form>

            <div style={{ marginTop: "1rem", display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: "0.5rem" }}>
              <button type="button" className="btn btn-secondary btn-sm" onClick={handleResendLoginOtp} disabled={loginBusy}>
                Resend Login Code
              </button>
              <Link href="/login" className="label-muted" style={{ fontSize: "13px" }}>
                &larr; Back to Sign In
              </Link>
            </div>
          </div>
        </section>
      </AppShell>
    );
  }

  if (loading) {
    return (
      <AppShell title="Verify Email & Number" greeting="Account security">
        <div className="state-box">Checking your session...</div>
      </AppShell>
    );
  }

  if (!user) {
    return (
      <AppShell title="Verify Email & Number" greeting="Account security">
        <section className="auth-wrap">
          <div className="card" style={{ textAlign: "center" }}>
            <h2 className="card-title">Sign in to verify your account</h2>
            <p className="label-muted" style={{ margin: "0.4rem 0 1rem" }}>
              Please sign in first to verify your email address or mobile number.
            </p>
            <Link href="/login?next=/verify-email" className="btn btn-primary btn-sm">
              Sign In
            </Link>
          </div>
        </section>
      </AppShell>
    );
  }

  return (
    <AppShell title="Verify Email & Number" greeting="Account ownership check">
      <section className="auth-wrap" style={{ maxWidth: "620px", display: "grid", gap: "1rem" }}>
        <div className="card">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.5rem", flexWrap: "wrap" }}>
            <div>
              <p className="eyebrow">1. EMAIL VERIFICATION</p>
              <h2 className="card-title" style={{ fontSize: "22px", margin: 0 }}>
                {user.email}
              </h2>
            </div>
            {user.is_email_verified ? (
              <span className="delta-pill delta-pill--green">Verified</span>
            ) : (
              <span className="delta-pill delta-pill--ochre">Pending OTP</span>
            )}
          </div>

          {!user.is_email_verified ? (
            <>
              <p className="label-muted" style={{ margin: "0.5rem 0 1rem" }}>
                Enter the 6-digit OTP sent to your email address to prove ownership before publishing listings.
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
                  style={{ marginBottom: "1rem", background: "#edf7ed", border: "1px solid var(--green)", color: "var(--green)" }}
                >
                  {statusMsg}
                </div>
              ) : null}

              <form onSubmit={handleVerifyEmail} className="form-grid" noValidate>
                <div>
                  <label htmlFor="otp-code">6-Digit Email Code</label>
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
                <div style={{ display: "flex", gap: "0.6rem", flexWrap: "wrap" }}>
                  <button type="submit" className="btn btn-primary" disabled={verifying || code.trim().length !== 6}>
                    {verifying ? "Verifying..." : "Verify Email Code"}
                  </button>
                  <button type="button" className="btn btn-secondary" onClick={handleResendEmail} disabled={sending}>
                    {sending ? "Sending..." : "Resend Email Code"}
                  </button>
                </div>
              </form>
            </>
          ) : (
            <p className="label-muted" style={{ margin: "0.5rem 0 0" }}>
              Your email address is verified for OTP login and password recovery.
            </p>
          )}
        </div>

        <div className="card">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.5rem", flexWrap: "wrap" }}>
            <div>
              <p className="eyebrow">2. MOBILE NUMBER VERIFICATION</p>
              <h2 className="card-title" style={{ fontSize: "22px", margin: 0 }}>
                {user.phone}
              </h2>
            </div>
            {user.is_phone_verified ? (
              <span className="delta-pill delta-pill--green">Verified</span>
            ) : (
              <span className="delta-pill delta-pill--ochre">Pending SMS OTP</span>
            )}
          </div>

          {!user.is_phone_verified ? (
            <>
              <p className="label-muted" style={{ margin: "0.5rem 0 1rem" }}>
                Request a 6-digit SMS code on your mobile number to confirm active WhatsApp / call contact.
              </p>

              {phoneError ? (
                <div className="alert-inline" role="alert" style={{ marginBottom: "1rem" }}>
                  {phoneError}
                </div>
              ) : null}

              {phoneMsg ? (
                <div
                  className="inner-block"
                  role="status"
                  style={{ marginBottom: "1rem", background: "#edf7ed", border: "1px solid var(--green)", color: "var(--green)" }}
                >
                  {phoneMsg}
                </div>
              ) : null}

              <form onSubmit={handleVerifyPhone} className="form-grid" noValidate>
                <div>
                  <label htmlFor="phone-otp-code">6-Digit Mobile SMS Code</label>
                  <input
                    id="phone-otp-code"
                    type="text"
                    inputMode="numeric"
                    maxLength={6}
                    placeholder="e.g. 619204"
                    value={phoneCode}
                    onChange={(e) => setPhoneCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
                    required
                  />
                </div>
                <div style={{ display: "flex", gap: "0.6rem", flexWrap: "wrap" }}>
                  <button type="submit" className="btn btn-primary" disabled={phoneVerifying || phoneCode.trim().length !== 6}>
                    {phoneVerifying ? "Verifying..." : "Verify Mobile Code"}
                  </button>
                  <button type="button" className="btn btn-secondary" onClick={handleSendPhoneOtp} disabled={phoneSending}>
                    {phoneSending ? "Sending SMS..." : "Send SMS Code"}
                  </button>
                </div>
              </form>
            </>
          ) : (
            <p className="label-muted" style={{ margin: "0.5rem 0 0" }}>
              Your mobile number is verified.
            </p>
          )}
        </div>

        <div style={{ textAlign: "center" }}>
          <Link href={nextPath ? safeNext : "/choose-role"} className="btn btn-secondary btn-sm">
            Continue to BuildBack &rarr;
          </Link>
        </div>
      </section>
    </AppShell>
  );
}

export default function VerifyEmailPage() {
  return (
    <Suspense
      fallback={
        <AppShell title="Verify Email & Number" greeting="Account security">
          <div className="state-box">Loading verification...</div>
        </AppShell>
      }
    >
      <VerifyEmailInner />
    </Suspense>
  );
}
