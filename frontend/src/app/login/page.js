"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import AppShell from "@/components/AppShell";
import { useAuth } from "@/components/AuthContext";
import { apiFetch } from "@/lib/api";

function LoginFormInner() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { user, refresh } = useAuth();
  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const nextUrl = searchParams.get("next") || "/";
  const safeNext = nextUrl.startsWith("/") && !nextUrl.startsWith("//") ? nextUrl : "/";

  useEffect(() => {
    if (user) router.replace(safeNext);
  }, [user, safeNext, router]);

  async function handleSubmit(e) {
    e.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      const res = await apiFetch("/api/auth/login/", {
        method: "POST",
        body: JSON.stringify({ identifier, password }),
      });
      if (!res.ok) {
        setError(res.data?.error || "Unable to sign in.");
        return;
      }
      if (res.data?.requires_login_verification) {
        if (typeof window !== "undefined") {
          window.sessionStorage.setItem(
            "bb_login_challenge",
            JSON.stringify({
              masked_email: res.data.masked_email || "",
              masked_phone: res.data.masked_phone || "",
              delivery_warning: res.data.delivery_warning || "",
            })
          );
        }
        router.replace(`/verify-email?mode=login&next=${encodeURIComponent(safeNext)}`);
        return;
      }
      await refresh();
      if (res.data?.requires_email_verification) {
        router.replace("/verify-email");
        return;
      }
      router.replace(safeNext);
    } catch (_err) {
      setError("Network error while signing in.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <AppShell title="Sign in">
      <section className="auth-wrap">
        <div className="card">
          <p className="eyebrow">ACCOUNT ACCESS</p>
          <h2 className="card-title" style={{ fontSize: "24px" }}>
            Welcome back to BuildBack
          </h2>
          <p className="label-muted" style={{ margin: "0.35rem 0 1.25rem" }}>
            Sign in with your registered email or phone number to browse, calculate transport savings, or sell leftover stock.
          </p>

          {error && (
            <div className="alert-inline" role="alert" style={{ marginBottom: "1rem" }}>
              {error}
            </div>
          )}

          <form onSubmit={handleSubmit} className="form-grid" noValidate>
            <div>
              <label htmlFor="login-ident">Email or Phone Number</label>
              <input
                id="login-ident"
                type="text"
                autoComplete="username"
                autoFocus
                placeholder="you@example.com or 9876543210"
                value={identifier}
                onChange={(e) => setIdentifier(e.target.value)}
                required
              />
              <span className="field-hint">Enter your email address or 10-digit mobile number.</span>
            </div>

            <div>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", gap: "0.5rem" }}>
                <label htmlFor="login-password">Password</label>
                <Link href="/forgot-password" style={{ fontSize: "12px", color: "var(--muted)", fontWeight: 500 }}>
                  Forgot password?
                </Link>
              </div>
              <input
                id="login-password"
                type="password"
                autoComplete="current-password"
                placeholder="Your password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
              />
            </div>

            <button type="submit" className="btn btn-primary btn-block" disabled={submitting}>
              {submitting ? "Signing in..." : "Sign In"}
            </button>
          </form>

          <p className="label-muted" style={{ margin: "1.15rem 0 0", textAlign: "center" }}>
            New to BuildBack?{" "}
            <Link href="/register" style={{ color: "var(--text)", fontWeight: 500 }}>
              Create an account
            </Link>
          </p>
        </div>
      </section>
    </AppShell>
  );
}

export default function LoginPage() {
  return (
    <Suspense fallback={<div className="nova-outer"><div className="card">Loading...</div></div>}>
      <LoginFormInner />
    </Suspense>
  );
}
